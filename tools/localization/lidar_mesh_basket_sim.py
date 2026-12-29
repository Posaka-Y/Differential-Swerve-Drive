"""Seeded CPU benchmark of a low inverted LiDAR, with optional read-only replay.

Run python -m tools.localization.lidar_mesh_basket_sim --help. The aperture,
wire geometry, return selection and noise are explicit simulation assumptions,
not fitted Hokuyo firmware parameters. All geometry uses metres and radians.
"""
import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import time

import numpy as np

from tools.localization import lidar_objects as objects
from tools.localization.lidar_deskew import XYZ

N = 1081
START = math.radians(-135.)
STEP = math.radians(.25)
DT = .025 / 1440  # 40 revolutions/s, 270-degree field of view
HEIGHT = .0398
KINDS = ("basket", "ball")


@dataclass(frozen=True)
class Optics:
    height: float = HEIGHT
    bias: float = .02
    wire_diameter: float = .002
    wire_pitch: float = .012
    spot_sigma_rad: float = .002
    spot_sigma_m: float = .0015
    mix: float = .12
    range_noise_m: float = .0015


def _wire_returns(x, y, ux, uy, radius, phase, optics):
    """First forward ray/cylinder intersection among vertical mesh wires.

    x/y are local vectors from each sub-ray origin to the basket axis. Wires
    touch the outside radius. Rear hits use the *near* side of a rear wire.
    """
    count = round(math.tau * radius / optics.wire_pitch)
    phi = phase + np.arange(count) * math.tau / count
    rw = optics.wire_diameter / 2
    dx = x[..., None] + (radius - rw) * np.cos(phi)
    dy = y[..., None] + (radius - rw) * np.sin(phi)
    along = dx * ux[..., None] + dy * uy[..., None]
    offset = dx * uy[..., None] - dy * ux[..., None]
    disc = rw**2 - offset**2
    return np.min(np.where((along > 0.) & (disc >= 0.),
                           along - np.sqrt(np.maximum(disc, 0.)), np.inf), axis=-1)


def raycast(targets, radius, phase, speed, yaw_rate, rng, optics=Optics()):
    """Sweep in first-beam base coordinates. Return raw ranges, empty wall and counts.

    Accept a mapping for a single object of each type or an iterable of
    (kind, xy) pairs when several balls share the same mesh or sightline.
    """
    if (not 0. < optics.height < objects.BALL_D or optics.bias <= -1.
            or not 0. < optics.wire_diameter <= optics.wire_pitch < radius
            or not 0. <= optics.mix <= 1.):
        raise ValueError("Invalid section, mesh or sensor parameters")
    i = np.arange(N)
    t = i * DT
    yaw = t * yaw_rate
    c, s = np.cos(yaw), np.sin(yaw)
    if yaw_rate:
        tx, ty = speed / yaw_rate * s, speed / yaw_rate * (1. - c)
    else:
        tx, ty = speed * t, np.zeros_like(t)
    ox = tx + c * XYZ[0] - s * XYZ[1]
    oy = ty + s * XYZ[0] + c * XYZ[1]
    theta = yaw - (START + i * STEP)  # inverted native sensor
    ux, uy = np.cos(theta), np.sin(theta)
    # A cylindrical distant background avoids grazing singularities of a flat wall.
    a = ox * ux + oy * uy
    wall = np.sqrt(a*a + 4.**2 - ox**2 - oy**2) - a
    # Gaussian aperture quadrature. Include parallel source width at short range.
    z = np.linspace(-2., 2., 9)
    weight = np.exp(-.5 * z**2)
    weight /= weight.sum()
    sub_theta = theta[:, None] + z * optics.spot_sigma_rad
    sx, sy = np.cos(sub_theta), np.sin(sub_theta)
    px = ox[:, None] - uy[:, None] * z * optics.spot_sigma_m
    py = oy[:, None] + ux[:, None] * z * optics.spot_sigma_m
    depth = np.broadcast_to(wall[:, None], sx.shape).copy()
    labels = np.zeros_like(depth, dtype=np.uint8)  # wall, front, rear, ball
    for kind, (cx, cy) in (targets.items() if hasattr(targets, "items") else targets):
        if kind not in KINDS:
            raise ValueError(kind)
        r = radius if kind == "basket" else math.sqrt(optics.height * (objects.BALL_D - optics.height))
        x, y = cx - px, cy - py
        along = x * sx + y * sy
        across = x * sy - y * sx
        hit = (along > r) & (abs(across) <= r)
        if kind == "basket":
            d = _wire_returns(x[hit], y[hit], sx[hit], sy[hit], radius, phase, optics)
            label = np.where(d < along[hit], 1, 2)
        else:
            d = along[hit] - np.sqrt(np.maximum(0., r**2 - across[hit]**2))
            label = 3
        closer = d < depth[hit]
        labels[hit] = np.where(closer, label, labels[hit])
        depth[hit] = np.minimum(d, depth[hit])

    # Separate prompt and delayed echoes. A weak prompt return may be lost.
    # Accepted echoes are dragged toward later energy by a random fraction.
    powers = weight / depth**2
    powers[labels == 0] *= .25
    near = depth.min(axis=1)
    prompt = depth <= near[:, None] + .035
    p = powers * prompt
    fraction = p.sum(axis=1) / powers.sum(axis=1)
    first = (p * depth).sum(axis=1) / p.sum(axis=1)
    mean = (powers * depth).sum(axis=1) / powers.sum(axis=1)
    mix = rng.uniform(0., 2. * optics.mix, N)
    delayed = np.where(prompt, np.inf, depth).min(axis=1)
    lost = (fraction < .12) & np.isfinite(delayed)
    raw = np.where(lost, delayed, first + np.minimum(mix, 1.) * (mean - first))
    counts = dict(front=int(np.sum(labels == 1)), rear=int(np.sum(labels == 2)),
                  mixed=int(np.sum((labels == 1).any(axis=1) & (labels == 2).any(axis=1))),
                  holes=int(np.sum((labels == 2).any(axis=1) & ~(labels == 1).any(axis=1))),
                  edge=int(np.sum((labels == 0).any(axis=1) & (labels != 0).any(axis=1))))
    raw = np.round(raw * (1. + optics.bias) + rng.normal(0., optics.range_noise_m, N), 3)
    bg = np.round(wall * (1. + optics.bias), 3)
    if "basket" in targets:
        # Truth-only optical statistic, never passed to the detector. Count
        # center rays intersecting the geometric rim with a foreground return.
        cx, cy = targets["basket"]
        along = (cx - ox)*ux + (cy - oy)*uy
        disc = radius**2 - ((cx - ox)*uy - (cy - oy)*ux)**2
        front = along - np.sqrt(np.maximum(disc, 0.))
        valid = (along > radius) & (disc >= 0.) & (raw < bg - .03) & ~(labels == 3).any(axis=1)
        counts["rim_beams"] = int(valid.sum())
        counts["behind_20mm"] = int(np.count_nonzero(valid & (raw/(1.+optics.bias) > front+.020)))
    return raw, bg, counts


def estimate(scan, bg, speed, yaw, mode, prior=objects.BASKET_D / 2):
    return objects.detect_moving(
        scan, START, STEP, 0. if mode.startswith("raw") else DT, speed, 0., yaw,
        background=bg, range_bias=.02 if mode.endswith("corrected") else 0.,
        mesh=not mode.startswith("legacy"), radius_prior=prior)


def benchmark(seed=26, trials=48, *, optics_override=None, scene1=False):
    """Pair all estimators on the same scans. Count unmatched detections too."""
    rng = np.random.default_rng(seed)
    cases = []
    for j in range(trials):
        side = (-1.)**j
        scene = dict(ball=(rng.uniform(.99, 1.72), -side*rng.uniform(.16, .48)),
                     basket=(rng.uniform(1.18, 1.95), side*rng.uniform(.29, .64)))
        radius = rng.uniform(.121, .1475)
        optics = Optics(wire_pitch=rng.uniform(.009, .016), mix=rng.uniform(.05, .20))
        phase = rng.uniform(0, math.tau)
        if scene1:
            # Approximate December static placement in the robot frame.
            scene = dict(ball=(1.2335, -.0061), basket=(1.258, -.415))
            radius, phase = .121, math.tau*j/trials
        cases.append((scene, radius, phase, optics_override or optics))
    rows, counts = [], {}
    pairs = {mode: [] for mode in ("legacy", "legacy_corrected", "raw_corrected", "mesh")}
    for speed in ((0.,) if scene1 else (0., .2, .8, 1.5)):
        modes = ("legacy", "legacy_corrected", "raw", "raw_corrected", "mesh", "corrected")
        errors = {m: {k: [] for k in KINDS} for m in modes}
        extra = {m: dict.fromkeys(KINDS, 0) for m in modes}
        for j, (scene, radius, phase, optics) in enumerate(cases):
            yaw = 0. if speed == 0. else (-1.)**(j // 2) * 1.2
            scan, bg, hits = raycast(scene, radius, phase, speed, yaw, rng, optics)
            for key, n in hits.items():
                counts[key] = counts.get(key, 0) + n
            basket_error = {}
            for mode in modes:
                found = estimate(scan, bg, speed, yaw, mode)
                for kind, xy in scene.items():
                    distances = [1000. * math.dist((d["cx"], d["cy"]), xy)
                                 for d in found if d["kind"] == kind]
                    matched = min(distances, default=math.inf) < 100.
                    extra[mode][kind] += len(distances) - int(matched)
                    if matched:
                        errors[mode][kind].append(min(distances))
                        if kind == "basket":
                            basket_error[mode] = min(distances)
            for mode, paired in pairs.items():
                if mode in basket_error and "corrected" in basket_error:
                    paired.append([basket_error[mode], basket_error["corrected"]])
        for mode in modes:
            row = dict(speed_m_s=speed, mode=mode,
                       range_bias_correction=.02 if mode.endswith("corrected") else 0.)
            for kind in KINDS:
                e = errors[mode][kind]
                row[kind] = dict(matches=len(e), unmatched=extra[mode][kind],
                                 rms_mm=round(float(np.sqrt(np.mean(np.square(e)))), 3) if e else None,
                                 p95_mm=round(float(np.percentile(e, 95)), 3) if e else None)
            rows.append(row)
    paired_rms = {}
    for mode, data in pairs.items():
        if data:
            a, b = np.sqrt(np.mean(np.square(data), axis=0))
            paired_rms[mode] = dict(pairs=len(data), comparator_mm=round(float(a), 3),
                                    corrected_mm=round(float(b), 3))
    return dict(source="simulation", seed=seed, trials_per_speed=trials,
                geometry="scene1" if scene1 else "varied", nominal=asdict(optics_override or Optics()),
                optics_varied=optics_override is None, counts=counts,
                behind_20mm_pct=round(100*counts["behind_20mm"]/counts["rim_beams"], 3),
                rows=rows, paired_basket_rms=paired_rms)


def sensitivity(seed, trials):
    """Paired changes of penetration and radius prior on identical wire layouts."""
    rng = np.random.default_rng(seed)
    shifts = {"radius_121_vs_147_5": [], "mix_05_vs_20": []}
    for _ in range(trials):
        scene = dict(basket=(rng.uniform(1.18, 1.95), rng.uniform(.29, .64)))
        radius, phase = rng.uniform(.121, .1475), rng.uniform(0., math.tau)
        noise_seed = rng.integers(2**32)
        centers = []
        for mix, prior in ((.05, .1475), (.05, .121), (.20, .1475)):
            scan, bg, _ = raycast(scene, radius, phase, 0., 0., np.random.default_rng(noise_seed),
                                  Optics(mix=mix))
            found = estimate(scan, bg, 0., 0., "corrected", prior)
            xy = [(d["cx"], d["cy"]) for d in found if d["kind"] == "basket"]
            centers.append(xy[0] if len(xy) == 1 else None)
        for key, other in zip(shifts, centers[1:]):
            if centers[0] and other:
                shifts[key].append(1000. * math.dist(centers[0], other))
    return {k: dict(pairs=len(v), median_mm=round(float(np.median(v)), 3) if v else None,
                    p95_mm=round(float(np.percentile(v, 95)), 3) if v else None)
            for k, v in shifts.items()}


def real_replay(local):
    """Use already levelled December captures. Never create a cache at the source."""
    from scipy.optimize import least_squares

    scene = local / "lidar-objects-20261218/scene1"
    legs = local / "firmware/tests/2026-12-17_fig8"
    runs = [legs / name for name in ("obj_back06", "obj_fwd06")]
    for folder in [scene, *runs]:
        if not (folder / "lidar.jsonl").is_file():
            raise FileNotFoundError(f"Read-only replay requires level scans for {folder.name}")
    rays, scans = objects.load(scene)
    bg = np.full_like(rays, np.nan)
    report = dict(source="hardware_replay", scans=len(scans), static={}, drive={})
    for label, options in (("legacy", dict(mesh=False)), ("prior_121", dict(radius_prior=.121)),
                            ("prior_147_5", dict(radius_prior=.1475))):
        results = objects.detect(rays, scans, bg, **options)
        groups = objects.summarize(results, len(scans), objects.ofm.MOUNT)
        report["static"][label] = {obj["kind"]: obj for obj in groups if obj["kind"] in KINDS}
    # Same data under two *fixed* radii. A wide ROI around the documented
    # basket only for this offline pooled comparator, never used in detect().
    mask = (rays > -.6) & (rays < -.2) & (scans > .8) & (scans < 1.2)
    x, y = (scans * np.cos(rays))[mask], (scans * np.sin(rays))[mask]
    fixed, estimated = [], []
    for label, radius in (("prior_121", .121), ("prior_147_5", .1475)):
        def residual(center):
            return np.hypot(x-center[0], y-center[1]) - radius

        fit = least_squares(residual, [1., -.4], loss="soft_l1", f_scale=.005)
        fixed.append((fit.x * 1000.).tolist())
        estimated.append(report["static"][label]["basket"]["laser_xy_mm"])
    report.update(fixed_laser_xy_mm=fixed, fixed_shift_mm=round(math.dist(*fixed), 3),
                  mesh_shift_mm=round(math.dist(*estimated), 3))

    for run in runs:
        by_mode = {}
        for label, options in (("legacy", dict(mesh=False)), ("mesh", {}), ("scale_hypothesis", dict(range_bias=.02))):
            rows, _ = objects.moving(run, **options)
            by_kind = {}
            for kind in KINDS:
                # Associate in the start frame, independently in each leg.
                # Reference is the documented approximate placement, not survey truth.
                x0 = 1.25 + (.60 if run.name == "obj_fwd06" else 0.)
                y0 = -.415 if kind == "basket" else 0.
                selected = [(t, x, y, px, moving) for t, k, x, y, _, px, moving in rows
                            if k == kind and math.hypot(x-x0, y-y0) < .10]
                if not selected:
                    by_kind[kind] = dict(matched_scans=0)
                    continue
                t, x, y, px, moving = np.array(selected).T
                if len(set(t)) != len(t):
                    raise ValueError("Ambiguous association in real replay")
                by_kind[kind] = dict(matched_scans=len(t), moving=int(moving.sum()),
                                     scatter_xy_mm=np.round(np.std([x, y], axis=1)*1000., 3).tolist(),
                                     x_slope_mm_per_m=round(float(np.polyfit(px, x, 1)[0])*1000., 3))
            by_mode[label] = by_kind
        report["drive"][run.name] = by_mode
    return report


def timing_ms(local=None):
    """Per-scan CPU latency. Exclude file I/O, ray casting and plotting."""
    samples = {}
    rng = np.random.default_rng(42)
    scene = {"ball": (1.2, -.38), "basket": (1.55, .45)}
    scans = [raycast(scene, .135, i/100., 1.5, 1.2, rng)[:2] for i in range(150)]
    calls = {"moving_sim": [lambda a=a, b=b: estimate(a, b, 1.5, 1.2, "corrected") for a, b in scans]}
    if local:
        folder = local / "lidar-objects-20261218/scene1"
        if not (folder / "lidar.jsonl").is_file():
            raise FileNotFoundError("Read-only replay requires level scans")
        rays, scene_scans = objects.load(folder)
        bg = np.full_like(rays, np.nan)
        calls["static_real"] = [lambda r=r: objects.detect(rays, [r], bg) for r in scene_scans]
    for mode, jobs in calls.items():
        jobs[0]()
        elapsed = []
        for job in jobs:
            start = time.perf_counter()
            job()
            elapsed.append((time.perf_counter() - start) * 1000.)
        samples[mode] = np.round(np.percentile(elapsed, [50, 95, 100]), 3).tolist()
    return samples


def plot_review(folder, report):
    from matplotlib.figure import Figure

    fig = Figure(figsize=(12, 6.5), layout="constrained")
    ax, bar = fig.subplots(1, 2, gridspec_kw={"width_ratios": [1, 1.25]})
    fig.suptitle("LiDAR simulation   /   mixed-pixel stress test     •     39.8 mm plane", weight="bold")
    scene = dict(basket=(1.6, .4))
    r = .135
    scan, bg, _ = raycast(scene, r, .22, 0., 0., np.random.default_rng(827))
    hit = scan < bg - .03
    angle = -(START + STEP * np.arange(N)[hit])
    depth = scan[hit] / 1.02
    x, y = (depth * np.cos(angle) + XYZ[0] - 1.6)*1000., (depth * np.sin(angle) - .4)*1000.
    phi = np.linspace(0, math.tau, 180)
    ax.plot(1000*r*np.sin(phi), 1000*r*np.cos(phi), "--", color="#78889d", label="Wire envelope")
    ax.scatter(y, x, s=17, color="#b85123", label="Simulated echoes")
    ax.scatter([0], [0], marker="+", s=130, color="#172d47", label="True center")
    item = next(d for d in estimate(scan, bg, 0., 0., "corrected") if d["kind"] == "basket")
    ax.scatter([(item["cy"]-.4)*1000], [(item["cx"]-1.6)*1000], facecolors="none",
               edgecolors="#00736a", s=120, linewidth=2, label="Estimated center")
    ax.set(aspect="equal", xlabel="Lateral offset (mm)", ylabel="Forward offset (mm)",
           title="One static basket, scale corrected")
    ax.legend(loc="lower center", bbox_to_anchor=(.5, -0.37), ncol=2, fontsize=9)
    colors = ("#b85123", "#7786ac", "#00736a")
    for index, (mode, name) in enumerate((("legacy", "Free arc"), ("legacy_corrected", "Free arc + scale"),
                                          ("corrected", "Mesh + scale"))):
        rows = [row for row in report["rows"] if row["mode"] == mode]
        values = [row["basket"]["rms_mm"] for row in rows]
        bars = bar.bar(np.arange(len(rows)) + .26*(index-1), [v or 0 for v in values],
                       .245, color=colors[index], label=name)
        bar.bar_label(bars, labels=[str(row["basket"]["matches"]) for row in rows], padding=3, fontsize=9)
    bar.set_xticks(np.arange(len(rows)), [str(row["speed_m_s"]) for row in rows])
    bar.set(ylabel="Basket center RMS on matches (mm)", xlabel="Forward speed (m/s)",
            title=f"Labels show matches out of {report['trials_per_speed']} scenes")
    bar.margins(y=.15)
    bar.legend(loc="lower center", bbox_to_anchor=(.5, -.22), ncol=3, fontsize=9)
    bar.grid(axis="y", alpha=.2)
    fig.savefig(folder / "lidar_mesh.png", dpi=150)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=261226)
    parser.add_argument("--trials", type=int, default=128)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--local", type=Path, help="Optional .local read-only capture root")
    parser.add_argument("--timing", action="store_true", help="Only time detector calls (p50, p95, max ms)")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("--trials must be positive")
    if args.timing:
        print(json.dumps(timing_ms(args.local), indent=2))
        return
    report = benchmark(args.seed, args.trials)
    report["sensitivity"] = sensitivity(args.seed + 1, args.trials)
    # Tune the single mixing coefficient to the reviewer's ~2.3% tail at
    # the static placement. Keep it frozen when varying speed and distance.
    mild = Optics(mix=.044)
    report["scene1_optics"] = benchmark(args.seed + 2, 256, optics_override=mild, scene1=True)
    report["mild_optics"] = benchmark(args.seed, args.trials, optics_override=mild)
    if args.local:
        report["real"] = real_replay(args.local)
    encoded = json.dumps(report, indent=2, allow_nan=False)
    if args.review:
        args.review.mkdir(parents=True, exist_ok=True)
        (args.review / "lidar_metrics.json").write_text(encoded + "\n")
        plot_review(args.review, report)
    else:
        print(encoded)


if __name__ == "__main__":
    main()
