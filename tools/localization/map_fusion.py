"""Supplement a reference point map with corroborated surfaces from a second map."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

from .scan_map import (Keyframe, key_poses, load_map, make_tile, mount_fields, read_metadata,
                       relative, rotate, save_map)

SUPPORT_CELL_M = .020
SHARED_SEARCH_M = .14
WALL_NEIGHBOR_M = .55
SURFACE_MARGIN_M = .035
DUPLICATE_MARGIN_M = .015
REFERENCE_SUPPORT_VIEWS = 3
FREE_CELL_M = .05
PARALLEL = np.cos(np.deg2rad(15))


def supported_points(keys):
    """Use a representative sample from each cell, and count distinct keyframes."""
    owners = np.repeat(np.arange(len(keys)), [len(key.points) for key in keys])
    points = np.concatenate([rotate(key.points, key.pose[2]) + key.pose[:2] for key in keys])
    normals = np.concatenate([rotate(key.normals, key.pose[2]) for key in keys])
    cells = np.floor(points / SUPPORT_CELL_M).astype(np.int64)
    _, first, inverse = np.unique(cells, axis=0, return_index=True, return_inverse=True)
    observations = np.unique(np.column_stack((inverse, owners)), axis=0)
    support = np.bincount(observations[:, 0], minlength=len(first))
    return points[first], normals[first], owners[first], support


def reference_free(keys, mount, points):
    """Count rays through query cells, excluding the last 12 cm of each ray."""
    query = np.floor(points / FREE_CELL_M).astype(np.int64)
    lower = query.min(axis=0)
    width, height = query.max(axis=0) - lower + 1
    count = np.zeros(width * height, dtype=np.int32)
    for key in keys:
        origin = key.pose[:2] + rotate(mount, key.pose[2])
        endpoints = rotate(key.points, key.pose[2]) + key.pose[:2]
        # Several adjacent beams can trace the same free cell. Count each
        # keyframe only once, including when multiple endpoints share a cell.
        _, first = np.unique(np.floor(endpoints / FREE_CELL_M), axis=0, return_index=True)
        rays = endpoints[first] - origin
        length = np.linalg.norm(rays, axis=1)
        active = length > .14
        rays, length = rays[active], length[active]
        if not len(rays):
            continue
        step = np.arange(0, float(length.max()), FREE_CELL_M / 2)
        beam, sample = np.nonzero(step[None, :] <= (length - .12)[:, None])
        xy = origin + (rays[beam] / length[beam, None]) * step[sample, None]
        col, row = (np.floor(xy / FREE_CELL_M).astype(np.int64) - lower).T
        inside = (col >= 0) & (col < width) & (row >= 0) & (row < height)
        count[np.unique(row[inside] * width + col[inside])] += 1
    col, row = (query - lower).T
    return count[row * width + col]


def fuse(reference, supplement, mount):
    """Keep the reference surface and extend only its corroborated gaps."""
    ref, ref_normals, ref_tree = make_tile(reference)
    ref_support_points, _, _, ref_support = supported_points(reference)
    stable_ref_tree = cKDTree(ref_support_points[ref_support >= REFERENCE_SUPPORT_VIEWS])
    old, normals, owners, support = supported_points(supplement)
    distance, nearest = ref_tree.query(old)
    target = ref[nearest]
    parallel = np.abs(np.einsum("ij,ij->i", normals, ref_normals[nearest])) >= PARALLEL
    shared = (support >= 2) & (distance <= SHARED_SEARCH_M) & parallel
    offsets = target[shared] - old[shared]
    shared_points, shared_normals = old[shared], normals[shared]
    tree = cKDTree(shared_points)
    stable_distance, _ = stable_ref_tree.query(old)
    candidate = np.flatnonzero((support >= 3) & (distance >= DUPLICATE_MARGIN_M)
                               & (stable_distance >= SURFACE_MARGIN_M))
    stats = dict(old_support_cells=len(old), shared_wall_cells=int(shared.sum()),
                 old_candidates=len(candidate), aligned=0, retained_unique=0,
                 duplicate_after_alignment=0, weak_or_conflicting=0, new_free_conflict=0)
    selected, aligned, offset_m = [], [], []
    reference_distances = []
    for i in candidate:
        point, normal = old[i], normals[i]
        ids = np.asarray(tree.query_ball_point(point, WALL_NEIGHBOR_M), dtype=int)
        same_face = ((np.abs(shared_normals[ids] @ normal) >= PARALLEL)
                     & (np.abs((shared_points[ids] - point) @ normal) <= .045))
        corrections = offsets[ids[same_face]] @ normal
        if len(corrections) >= 5:
            offset = float(np.median(corrections))
            spread = float(np.median(np.abs(corrections - offset)))
            if abs(offset) > .085 or spread > .018:
                stats["weak_or_conflicting"] += 1
                continue
        elif distance[i] > SHARED_SEARCH_M and support[i] >= 6:
            # No overlapping face nearby. Keep only old surfaces repeatedly
            # observed in places for which the new map provides no geometry.
            offset = 0.
        else:
            stats["weak_or_conflicting"] += 1
            continue
        moved = point + offset * normal
        reference_distance = ref_tree.query(moved)[0]
        if (reference_distance < DUPLICATE_MARGIN_M
                or stable_ref_tree.query(moved)[0] < SURFACE_MARGIN_M):
            stats["duplicate_after_alignment"] += 1
            continue
        selected.append(i)
        aligned.append(moved)
        offset_m.append(offset)
        reference_distances.append(reference_distance)
    if not selected:
        return list(reference), stats
    selected = np.asarray(selected)
    aligned = np.asarray(aligned)
    offset_m = np.asarray(offset_m)
    free = reference_free(reference, mount, aligned)
    # Near an actual reference return the two maps corroborate a surface.
    # Outside that band, repeated reference rays veto old-only geometry.
    keep = (free < 4) | (np.asarray(reference_distances) <= .040)
    stats["new_free_conflict"] = int((~keep).sum())
    selected, aligned, offset_m = selected[keep], aligned[keep], offset_m[keep]
    stats["aligned"] = int(np.count_nonzero(offset_m))
    stats["retained_unique"] = len(selected) - stats["aligned"]
    stats["abs_alignment_p95_mm"] = float(1000 * np.percentile(np.abs(offset_m), 95)) if len(offset_m) else 0.
    result = list(reference)
    owner_ids = owners[selected]
    for owner in np.unique(owner_ids):
        mask = owner_ids == owner
        pose = supplement[owner].pose
        coordinates = np.column_stack((aligned[mask], np.full(np.count_nonzero(mask), pose[2])))
        points = relative(pose, coordinates)[:, :2]
        local_normals = rotate(normals[selected[mask]], -pose[2])
        result.append(Keyframe(pose, points, local_normals))
    return result, stats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", required=True, type=Path)
    parser.add_argument("--supplement", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    new = read_metadata(args.reference)
    old = read_metadata(args.supplement)
    if mount_fields(new["mount"]) != mount_fields(old["mount"]):
        parser.error("both maps must use the same confirmed LiDAR mount")
    if any(Path(f"{args.out}.{suffix}").exists() for suffix in ("json", "npz")):
        parser.error("output already exists; choose a new prefix")
    reference = load_map(args.reference, new)
    supplement = load_map(args.supplement, old)
    combined, stats = fuse(reference, supplement, np.array(new["mount"]["translation_xy_m"]))
    poses = key_poses(combined)
    metadata = dict(new, num_keyframes=len(combined),
                    mapping_runs=list(dict.fromkeys(new["mapping_runs"] + old["mapping_runs"])),
                    x_min_m=float(poses[:, 0].min()), x_max_m=float(poses[:, 0].max()),
                    y_min_m=float(poses[:, 1].min()), y_max_m=float(poses[:, 1].max()),
                    fusion=dict(reference_keyframes=len(reference), added_keyframes=len(combined)-len(reference),
                                **stats))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    save_map(args.out, combined, metadata)
    print(json.dumps(metadata["fusion"], indent=2))


if __name__ == "__main__":
    main()
