"""Trench camera test. The estimator receives RGB, mount calibration, map and an odometry prior."""

import json

import camera_mount_study as c
import camera_timber_trials as t
import cv2
import numpy as np
import trimesh
from arm_collision import visual_triangles
from camp_deposit_bench import FIELD
from embreex.mesh_construction import TriangleMesh
from embreex.rtcore_scene import EmbreeScene
from pxr import Usd, UsdGeom

W, H = 672, 380
EYE = t.EYE
F = 0.5 * W / c.FOV[0]
CENTRE = np.array([(W - 1) / 2, (H - 1) / 2])


def basis(pitch):
    return c.pose(None, "fixed", (*EYE, pitch, 14, 0))[1]


def mesh(v, f):
    scene = EmbreeScene()
    data = TriangleMesh(
        scene, np.ascontiguousarray(v, np.float32), np.ascontiguousarray(f, np.int32)
    )
    return scene, data


class SyntheticCamera:
    def __init__(self, g, pitch):
        self.wood = g[0]
        stage = Usd.Stage.Open(str(FIELD))
        self.tape = mesh(
            *visual_triangles(stage.GetPrimAtPath("/Field/Tape"), UsdGeom.XformCache())
        )
        cyl = trimesh.creation.cylinder(radius=c.t.RIM, height=c.t.HEIGHT, sections=64)
        self.basket = mesh(cyl.vertices + [0.0, 0.0, c.t.HEIGHT / 2], cyl.faces)
        y, x = np.indices((H, W))
        xyz = (
            np.c_[x.ravel() - CENTRE[0], CENTRE[1] - y.ravel(), np.full(W * H, F)]
            @ basis(pitch).T
        )
        self.dirs = np.ascontiguousarray(
            xyz / np.linalg.norm(xyz, axis=1)[:, None], np.float32
        )
        self.cache = {}

    def render(self, pos, q, b, rng):
        ray = self.dirs
        key = tuple(q)
        if key not in self.cache:
            ball = c.B @ c.t.guard.motion.ball_local(q) + c.Z
            depth, obj = c.trace(
                np.broadcast_to(EYE, ray.shape), ray, c.configuration(q), ball
            )
            self.cache[key] = (depth, obj)
        depth, obj = self.cache[key]
        xyz = np.ascontiguousarray(np.broadcast_to(pos + EYE, ray.shape), np.float32)
        wood = self.wood[0].run(xyz, ray, output=1)
        tape = self.tape[0].run(xyz, ray, output=1)["tfar"]
        basket = self.basket[0].run(
            np.ascontiguousarray(xyz - b, np.float32), ray, output=1
        )["tfar"]
        floor = -EYE[2] / ray[:, 2]
        tag = np.argmin([floor, tape, wood["tfar"], basket, depth], axis=0)
        tag[(tag == 2) & (np.abs(wood["Ng"][:, 2]) < 1e-8)] = 5
        tag[(tag == 4) & (obj == 6)] = 6
        # Simple diffuse colours with separately shaded sides. No texture or real lighting.
        rgb = np.array(
            [
                [60, 117, 66],
                [239, 239, 234],
                [187, 146, 92],
                [171, 181, 192],
                [96, 123, 158],
                [117, 87, 57],
                [224, 59, 43],
            ],
            np.uint8,
        )[tag].reshape(H, W, 3)
        rgb = cv2.GaussianBlur(rgb, (5, 5), 0.85)
        return np.uint8(
            np.clip(rgb.astype(float) + rng.normal(0, 4, rgb.shape), 0, 255)
        )


def sampled_map(g):
    _, _names, groups, bounds, pts, _ = g
    points = []
    axes = []
    labels = []
    tape = []
    for i, kind in enumerate(groups):
        sampled = pts[bounds[i] : bounds[i + 1] : 2]
        points.extend(sampled)
        axes.extend([int(kind == "side")] * len(sampled))
        labels.extend([i] * len(sampled))
        tape.extend([kind == "tape"] * len(sampled))
    return tuple(map(np.asarray, (points, axes, labels, tape)))


def observe(rgb, prior, lines, pitch=40):
    # Search across each predicted stripe. No renderer labels or true camera poses.
    wood = cv2.inRange(rgb, (155, 110, 52), (223, 184, 130)) > 0
    white = cv2.inRange(rgb, (207, 207, 207), (255, 255, 255)) > 0
    pts, axis, ids, is_tape = lines
    R = c.t.yaw_matrix(prior[2])
    base = np.r_[prior[:2], 0.0]
    camera = base + R @ EYE
    A = R @ basis(pitch)
    uv = (pts - camera) @ A
    valid = (
        (uv[:, 2] > 0.18)
        & (uv[:, 2] < 2.6)
        & (np.abs(uv[:, :2]) <= uv[:, 2:] * c.FOV + 0.17).all(1)
    )
    uv = uv[valid]
    pts = pts[valid]
    axis = axis[valid]
    ids = ids[valid]
    is_tape = is_tape[valid]
    offsets = np.arange(-0.14, 0.141, 0.002)
    loc = uv[:, None, :] + A[axis, None, :] * offsets[None, :, None]
    ij = np.rint(CENTRE + loc[:, :, :2] * [F, -F] / loc[:, :, 2:]).astype(int)
    frame = ((ij >= 0) & (ij < [W, H])).all(2)
    x, y = ij[:, :, 0].clip(0, W - 1), ij[:, :, 1].clip(0, H - 1)
    hits = np.where(is_tape[:, None], white[y, x], wood[y, x]) & frame
    rising = np.diff(np.pad(hits.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    row, l = np.where(rising == 1)
    _, r = np.where(rising == -1)
    keep = (l > 0) & (r < len(offsets)) & ((r - l) >= 12) & ((r - l) <= 27)
    keep &= (
        frame[row, np.maximum(l - 1, 0)] & frame[row, np.minimum(r, len(offsets) - 1)]
    )
    row = row[keep]
    l = l[keep]
    r = r[keep] - 1
    # One unambiguous pair of edges per normal. Reject short and incoherent stripes.
    chosen = np.bincount(row, minlength=len(axis))[row] == 1
    err = (offsets[l] + offsets[r]) * 0.5
    for index in np.unique(ids[row]):
        k = chosen & (ids[row] == index)
        if not k.any():
            continue
        median = np.median(err[k])
        chosen[k] &= abs(err[k] - median) < 0.045
        k = chosen & (ids[row] == index)
        if k.sum() < 9 or np.linalg.norm(np.ptp(pts[row[k]], axis=0)) < 0.155:
            chosen[k] = False
    n = axis[row[chosen]]
    xy = pts[row[chosen], :2] - prior[:2]
    d = err[chosen]
    xy[np.arange(len(n)), n] += d
    return n, xy, d, is_tape[row[chosen]], ids[row[chosen]]


def solve(obs, tape):
    n, xy, err, ismark, ids = obs
    use = np.ones(len(n), bool) if tape else ~ismark
    n = n[use]
    xy = xy[use]
    err = err[use]
    ids = ids[use]
    # Require side timber for yaw. A transverse line is optional for longitudinal correction.
    if not (n == 1).any():
        return None
    longitudinal = (n == 0).any()
    jac = np.c_[n == 0, n == 1, np.where(n == 1, xy[:, 0], -xy[:, 1])].astype(float)
    active = slice(0 if longitudinal else 1, None)
    correction = np.zeros(3)
    for _ in range(4):
        residual = err + jac @ correction
        weight = np.minimum(1.0, 0.006 / np.maximum(abs(residual), 1e-8)) ** 0.5
        J = jac[:, active] * weight[:, None]
        if np.linalg.cond(J) > 28:
            return None
        correction[active] = np.linalg.lstsq(J, -err * weight, rcond=None)[0]
    residual = err + jac @ correction
    if (
        np.percentile(abs(residual), 90) > 0.012
        or abs(correction[2]) > np.deg2rad(6)
        or np.linalg.norm(correction[:2]) > 0.145
    ):
        return None
    return correction, bool(longitudinal), np.unique(ids).tolist()


def estimate_pitch(obs, prior, g):
    # Fit both top strip centrelines jointly. The fixed pitch assumption is
    # relaxed, but roll, intrinsic calibration and camera height remain fixed.
    from scipy.optimize import least_squares

    axis, xy, err, _, ids = obs
    side = axis == 1
    if len(np.unique(ids[side])) != 2:
        return None
    points = xy[side]
    expected = points[:, 1] - err[side]
    r0 = c.t.yaw_matrix(prior[2])
    h = g[4][g[3][ids[side]], 2] - EYE[2]
    img = np.column_stack([points - (r0 @ EYE)[:2], h]) @ r0 @ basis(40.0)

    def residual(u):
        y, dyaw, dp = u
        R = c.t.yaw_matrix(prior[2] + dyaw)
        dirs = img @ basis(40.0 + np.rad2deg(dp)).T @ R.T
        return y + (R @ EYE)[1] + dirs[:, 1] * h / dirs[:, 2] - expected

    res = least_squares(
        residual, [0.0, 0.0, 0.0], loss="soft_l1", f_scale=0.003, max_nfev=48
    )
    if (
        not res.success
        or abs(res.x[2]) > np.deg2rad(1.5)
        or np.linalg.cond(res.jac) > 25
        or np.percentile(abs(res.fun), 90) > 0.009
    ):
        return None
    return 40.0 + float(np.rad2deg(res.x[2]))


def evaluate():
    c.init(keep_wrist=True)
    g = t.geometry()
    lines = sampled_map(g)
    jobs = list(t.route())
    selected = sorted(
        {
            *range(0, len(jobs), 5),
            len(jobs) - 1,
            *[i for i in range(1, len(jobs)) if jobs[i][0] != jobs[i - 1][0]],
        }
    )
    rows = []
    t.OUT.mkdir(parents=True, exist_ok=True)
    for actual_pitch in [40.0, 40.5, 39.5]:
        rng = np.random.default_rng(1212)
        sensor = SyntheticCamera(g, actual_pitch)
        # Separate stationary calibration near the entry. Use different noise,
        # a nonzero pose error and a station not used for the evaluation.
        _, position, arm, basket = jobs[7]
        prior = position + np.array([0.015, -0.010, np.deg2rad(0.4)])
        cal_rng = np.random.default_rng(31057)
        estimates = []
        for _ in range(7):
            initial = sensor.render(position, arm, basket, cal_rng)
            est = estimate_pitch(observe(initial, prior, lines), prior, g)
            if est is not None:
                estimates.append(est)
        fixed = float(np.median(estimates)) if len(estimates) >= 4 else None
        print("calibration", actual_pitch, fixed, len(estimates), flush=True)
        for index in selected:
            label, pos, q, b = jobs[index]
            rgb = sensor.render(pos, q, b, rng)
            if actual_pitch == 40:
                cv2.imwrite(str(t.OUT / f"{index}.png"), rgb[:, :, ::-1])
            for j in (1, -1):
                prior = np.array(
                    [pos[0] + 0.04 * j, pos[1] - 0.03 * j, np.deg2rad(2 * j)]
                )
                obs = observe(rgb, prior, lines)
                fitted = estimate_pitch(obs, prior, g)
                adjusted = (
                    observe(rgb, prior, lines, fitted) if fitted is not None else None
                )
                at_start = (
                    observe(rgb, prior, lines, fixed) if fixed is not None else None
                )
                for allow_tape, auto in [
                    (False, False),
                    (True, False),
                    (False, True),
                    (True, True),
                    (True, "start"),
                ]:
                    if auto == "start":
                        adjusted = at_start
                    match = (
                        solve(obs, allow_tape)
                        if not auto
                        else (
                            solve(adjusted, allow_tape)
                            if adjusted is not None
                            else None
                        )
                    )
                    delta, full, ids = (
                        match if match is not None else (np.zeros(3), False, [])
                    )
                    error = (prior + delta - pos) * [1000, 1000, 180 / np.pi]
                    rows.append(
                        {
                            "pitch": actual_pitch,
                            "fitted": fitted,
                            "fixed": fixed,
                            "auto": auto,
                            "sample": index,
                            "x": pos[0],
                            "label": label,
                            "side": match is not None,
                            "full": full,
                            "tape": allow_tape,
                            "sign": j,
                            "error": error.tolist(),
                            "ids": [g[1][k] for k in ids],
                        }
                    )
        for flag, auto in [
            (False, False),
            (True, False),
            (False, True),
            (True, True),
            (True, "start"),
        ]:
            r = [
                a
                for a in rows
                if a["pitch"] == actual_pitch
                and a["tape"] == flag
                and a["auto"] == auto
            ]
            print(
                actual_pitch,
                flag,
                auto,
                len(r),
                sum(a["side"] for a in r),
                sum(a["full"] for a in r),
                flush=True,
            )
            for k in range(3):
                e = [abs(a["error"][k]) for a in r if a["full" if k == 0 else "side"]]
                print(k, np.percentile(e, [50, 95, 100]).round(3) if e else None)
    (t.OUT / "rgb.json").write_text(json.dumps(rows))


def stress():
    D = t.OUT

    d = json.loads((D / "rgb.json").read_text())
    g = t.geometry()
    lines = sampled_map(g)
    jobs = {
        a["sample"]: a
        for a in d
        if a["auto"] == "start" and a["pitch"] == 40 and a["sign"] == 1
    }
    with np.load(D / "lines.npz") as table:
        xy = table["positions"]

    allrows = []
    for i, a in jobs.items():
        rgb = cv2.imread(str(D / f"{i}.png"))[:, :, ::-1]
        base = np.r_[xy[i], 0]
        for kind in ["clear", "block", "alias"]:
            image = rgb.copy()
            if kind == "block":
                image[:, 216:456, :] = [72, 79, 95]
            for sign in [1, -1]:
                offset = (
                    np.array([0.04, -0.03, np.deg2rad(2)]) * sign
                    if kind != "alias"
                    else np.array([1.157 * sign, 0, 0])
                )
                prior = base + offset
                obs = observe(image, prior, lines, a["fixed"])
                match = solve(obs, True)
                delta, full, ids = (
                    match if match is not None else (np.zeros(3), False, [])
                )
                error = (prior + delta - base) * [1000, 1000, 180 / np.pi]
                allrows.append(
                    {
                        "kind": kind,
                        "i": i,
                        "side": bool(match),
                        "full": full,
                        "error": error.tolist(),
                        "ids": [g[1][k] for k in ids],
                        "sgn": sign,
                        "x": a["x"],
                    }
                )
    for k in ["clear", "block", "alias"]:
        seq = [r for r in allrows if r["kind"] == k]
        accepted = [r for r in seq if r["full"]]
        print(
            k,
            len(seq),
            sum(r["side"] for r in seq),
            len(accepted),
            np.percentile(
                abs(np.array([r["error"] for r in accepted])), [50, 95, 100], axis=0
            )
            if accepted
            else [],
            accepted[:1],
            flush=True,
        )
    (D / "stress.json").write_text(json.dumps(allrows))


if __name__ == "__main__":
    evaluate()
    stress()
