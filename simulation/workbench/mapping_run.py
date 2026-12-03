"""Build a candidate point map from one supervised LiDAR/F405 recording."""

import argparse
import base64
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from motion_review import _observations, _records

# Use a stationary window spanning many F405 samples and several laser scans.
HOLD_S = .45
MAX_POSE_GAP_S = .065
VOXEL_M = .012


def rotate(points, yaw):
    cosine, sine = np.cos(yaw), np.sin(yaw)
    return points @ np.array([[cosine, sine], [-sine, cosine]])


def local_poses(records):
    observed, _, _, _ = _observations(records)
    samples = sorted(observed, key=lambda row: row[0])
    if len(samples) < 2 or len({generation for _, generation, _ in samples}) != 1:
        raise ValueError("地図取りには同一世代のF405姿勢が必要です")
    # A USB read can deliver multiple pose records with one receipt timestamp.
    by_receipt = {time: pose for time, _, pose in samples}
    if len(by_receipt) < 2:
        raise ValueError("F405姿勢の受信時刻が不足しています")
    times = np.array(list(by_receipt))
    values = np.array([pose if pose is not None else (np.nan,) * 3 for pose in by_receipt.values()])
    valid = np.isfinite(values).all(axis=1)
    if not valid.any():
        raise ValueError("有効なF405姿勢がありません")
    first = values[valid][0].copy()
    values[valid, :2] = rotate((values[valid, :2] - first[:2]) * .001, -np.deg2rad(first[2]))
    values[valid, 2] = np.unwrap(np.deg2rad(values[valid, 2] - first[2]))
    return times, values


def stationary_scans(lidar_rows, times, poses, mount):
    meta = next(lidar_rows, {})
    if (meta.get("ranges_frame") != "level_laser" or type(mount.get("mount_inverted")) is not bool
            or meta.get("mount_inverted") is not mount["mount_inverted"]):
        raise ValueError("LiDARログと取付プロファイルが一致しません")
    count = int(meta["n_ranges"])
    angles = meta["angle_min"] + np.arange(count) * meta["angle_increment"]
    bearings = angles + np.deg2rad(mount["leveled_yaw_deg"])
    xy = np.asarray(mount["translation_xy_m"], dtype=float)
    if xy.shape != (2,) or not np.isfinite(xy).all() or not np.isfinite(bearings).all():
        raise ValueError("LiDAR取付座標と方位が不正です")
    directions = np.column_stack((np.cos(bearings), np.sin(bearings)))
    stable_since = None
    previous = None
    collected = []
    last_saved = None
    for row in lidar_rows:
        if not row.get("ranges_mm"):
            continue
        stamp = row["t"]
        lo, hi = np.searchsorted(times, [stamp - HOLD_S, stamp], side="right")
        window = poses[max(lo - 1, 0):hi + 1]
        if (lo == 0 or hi == len(times) or not np.isfinite(window).all()
                or np.diff(times[lo - 1:hi + 1]).max() > MAX_POSE_GAP_S
                or np.linalg.norm(np.ptp(window[:, :2], axis=0)) > .004
                or np.ptp(window[:, 2]) > np.deg2rad(.5)):
            stable_since = previous = None
            collected.clear()
            continue
        pose = np.median(window, axis=0)
        if previous is None or stamp - previous > .15:
            stable_since = stamp
            collected.clear()
        previous = stamp
        if last_saved is not None and (np.linalg.norm(pose[:2] - last_saved[:2]) < .15
                                      and abs(pose[2] - last_saved[2]) < np.deg2rad(6)):
            collected.clear()
            continue
        frame = np.frombuffer(base64.b64decode(row["ranges_mm"], validate=True), dtype="<i2")
        if len(frame) != count:
            raise ValueError("LiDARの測距本数が変化しました")
        collected.append(frame)
        if len(collected) < 5 or stamp - stable_since < .20:
            continue
        ranges = np.median(collected, axis=0) * .001
        points = ranges[:, None] * directions + xy
        usable = (ranges >= .35) & (ranges <= 6)
        tangent = points[2:] - points[:-2]
        span = np.linalg.norm(tangent, axis=1)
        keep = usable[:-2] & usable[1:-1] & usable[2:] & (span > .001) & (span < .14)
        collected.clear()
        if keep.sum() < 24:
            continue
        normals = np.column_stack((-tangent[keep, 1], tangent[keep, 0])) / span[keep, None]
        last_saved = pose
        yield stamp, pose, points[1:-1][keep], normals


def align(points, prior, reference, normals):
    """Bounded point-to-line alignment, rejecting weakly constrained poses."""
    tree = cKDTree(reference)
    pose = prior.copy()
    for _ in range(14):
        rotated = rotate(points, pose[2])
        distances, indexes = tree.query(rotated + pose[:2])
        keep = distances < .075
        if keep.sum() < max(24, .60 * len(points)):
            return prior, "low_overlap", None
        offsets = rotated[keep]
        indexes = indexes[keep]
        normal = normals[indexes]
        residual = np.sum(normal * (offsets + pose[:2] - reference[indexes]), axis=1)
        jacobian = np.column_stack((normal, normal[:, 1] * offsets[:, 0] - normal[:, 0] * offsets[:, 1]))
        weights = (1 + (residual / .008) ** 2) ** -.25
        update, _, _, strength = np.linalg.lstsq(jacobian * weights[:, None], -residual * weights, rcond=None)
        rms = float(np.sqrt(np.mean(residual ** 2)))
        if strength[-1] < .035 * strength[0]:
            return prior, "weak_geometry", rms
        if np.linalg.norm(update) < .0002:
            return (pose, "accepted", rms) if rms <= .020 else (prior, "high_residual", rms)
        pose += update
        if np.linalg.norm(pose[:2] - prior[:2]) > .060 or abs(pose[2] - prior[2]) > np.deg2rad(4):
            return prior, "outside_search", rms
    return prior, "no_convergence", rms


def build(lidar, odom, mount):
    if not isinstance(mount.get("id"), str) or not mount["id"].strip():
        raise ValueError("収録時のLiDAR取付版が必要です")
    times, poses = local_poses(odom)
    anchors, clouds, directions = [], [], []
    first_pose = None
    for stamp, prior, points, normals in stationary_scans(lidar, times, poses, mount):
        if first_pose is None:
            first_pose = prior.copy()
        prior = np.r_[rotate(prior[:2] - first_pose[:2], -first_pose[2]), prior[2] - first_pose[2]]
        if clouds:
            pose, status, rms = align(points, prior, np.concatenate(clouds), np.concatenate(directions))
        else:
            pose, status, rms = prior, "origin", None
        # Preserve provisional F405-only points separately from the aligned map.
        world = rotate(points, pose[2]) + pose[:2]
        anchors.append(dict(t_s=stamp, pose=pose.tolist(), f405=prior.tolist(), status=status,
                            rms_m=rms, points=world.tolist()))
        if status in {"accepted", "origin"}:
            clouds.append(world)
            directions.append(rotate(normals, pose[2]))
    if not clouds:
        raise ValueError("地図に使える静止スキャンがありません。停止時間とF405ログを確認してください")
    points = np.concatenate(clouds)
    _, unique = np.unique(np.floor(points / VOXEL_M), axis=0, return_index=True)
    return dict(mount=mount, status="candidate", anchors=anchors, points=points[unique].tolist())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="One recording directory")
    parser.add_argument("--mount", type=Path, help="Explicit mount record for a confirmed historical recording")
    args = parser.parse_args()
    odom = args.run / "manual.jsonl"
    if odom.is_file():
        if not (args.run / "capture-complete").is_file():
            parser.error("実機の停止を確認した地図取り収録を選んでください")
        if args.mount is not None:
            parser.error("地図取り収録では収録時のLiDAR取付記録を使用します")
    else:
        if args.mount is None:
            parser.error("過去の走行ログには収録時の取付を確認した記録が必要です")
        odom = args.run / "roundtrip.jsonl"
    mount = json.loads((args.mount or args.run / "mount.json").read_text())
    result = build(_records(args.run / "lidar.jsonl"), _records(odom), mount)
    output = args.run / "mapping-candidate.json"
    with output.open("x") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False)
    print(f"{output}: {len(result['anchors'])} stationary views, {len(result['points'])} aligned map points")


if __name__ == "__main__":
    main()
