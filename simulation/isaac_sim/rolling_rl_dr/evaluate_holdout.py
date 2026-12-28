"""Paired holdout 288 evaluation: Rule-Based vs DR-PPO (Normal & Recorded LiDAR drift).

Evaluates strictly on the unseen holdout blocks (281401..281406) using identical
random seeds, observation noise, latency, phase, and recorded drift windows for
every compared policy.
"""

from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fast_four_ball import TARGETS, Robot
from rolling.contact import opening
from rolling.contact_trials import failure_reason, records
from rolling.driveby import NAMES, Options
from rolling.driveby_trials import Passive
from rolling.recorded import load as load_recorded, window as recorded_window
from rolling.running_guard import Audit
from upper_sysid import CServoCore

from .policy import ArmPolicy, PlannerPolicy, load_bundle
from .runner import run_episode

HOLDOUT_BLOCKS = (281401, 281402, 281403, 281404, 281405, 281406)

_EVAL_STATE: dict = {}


def _init_eval_worker(work_str: str, holdout_dir_str: str, rec_dir_str: str, policy_paths: dict[str, str]):
    work = Path(work_str)
    robot = Robot(work / "host/libupper_arm_path.so")
    start = opening()[0].pose[-1]
    setup = np.array([robot.field.supplies[n] for n in NAMES])
    for name in TARGETS:
        setup[NAMES.index(name)] = robot.camp + [0, 0, 0.18]
    tmp = TemporaryDirectory(dir=work)
    core = CServoCore(Path(tmp.name))
    recs = load_recorded(Path(rec_dir_str))
    bundles = {label: load_bundle(Path(p)) for label, p in policy_paths.items()}
    _EVAL_STATE.clear()
    _EVAL_STATE.update(
        robot=robot,
        start=start,
        setup=setup,
        tmp=tmp,
        core=core,
        holdout_dir=Path(holdout_dir_str),
        recs=recs,
        bundles=bundles,
    )


def _outcome_label(q: dict) -> str:
    if q["success"]:
        return "carry_moving" if q["moving_ball"] else "carry_still"
    if q["bypassed"]:
        return "bypass"
    return failure_reason(q)


def _compact(q: dict) -> dict:
    return {
        "success": bool(q["success"]),
        "moving_ball": bool(q["moving_ball"]),
        "bypassed": bool(q["bypassed"]),
        "reason": q.get("reason"),
        "label": _outcome_label(q),
        "target": q.get("target"),
        "identity_valid": q.get("identity_valid"),
        "contact_error_mm": q.get("contact_error_mm"),
        "peak_error_mm": q.get("peak_error_mm"),
        "peak_relative_mm_s": q.get("peak_relative_mm_s"),
        "peak_lift_drift_mm": q.get("peak_lift_drift_mm"),
        "cue_error_mm": q.get("cue_error_mm"),
        "open_loop_mm": q.get("open_loop_mm"),
        "observed_mm": q.get("observed_mm"),
        "contact_ball_m_s": q.get("contact_ball_m_s"),
        "contact_body_m_s": q.get("contact_body_m_s"),
        "end_s": q.get("end_s"),
    }


def _eval_block(args_tuple):
    blk, cond_name, use_recorded, rl_labels = args_tuple
    st = _EVAL_STATE
    out_rows = []
    for idx, imp, xyz in records(st["holdout_dir"] / f"push-{blk}.npz"):
        seed = 100 * blk + idx
        rng = np.random.default_rng(seed)
        latency = float(rng.uniform(0.030, 0.055))
        phase = float(rng.random() / 30.0)
        replay = recorded_window(st["recs"], seed) if use_recorded else None

        rows = np.tile(st["setup"], (len(xyz), 1, 1))
        rows[:, :3] = xyz

        entry = {
            "block": blk,
            "index": idx,
            "seed": seed,
            "condition": cond_name,
            "damping": float(imp.damping),
            "restitution": float(imp.restitution),
            "recording": replay.name if replay is not None else "",
        }

        # 1. Rule-based: standard adaptive (strongest on normal: 126/288)
        # 2. Rule-based: combined (motion_prior + early_camera, strongest on recorded: 97/288)
        for rb_name, mp, ec in (
            ("rule_adaptive", False, False),
            ("rule_combined", True, True),
        ):
            opts = Options(
                seed=seed,
                latency=latency,
                phase=phase,
                adaptive=True,
                motion_prior=mp,
                early_camera=ec,
            )
            field = Passive(st["robot"], rows)
            field.reset()
            q = run_episode(
                field,
                st["robot"],
                st["start"],
                st["core"],
                options=opts,
                audit=Audit(st["robot"]),
                paired=True,
                replay=replay,
                use_fast=True,
            )
            entry[rb_name] = _compact(q)

        # 3. RL policies (each seed)
        for rl_label in rl_labels:
            p_layers, a_layers, _ = st["bundles"][rl_label]
            opts = Options(seed=seed, latency=latency, phase=phase, adaptive=True)
            field = Passive(st["robot"], rows)
            field.reset()
            q = run_episode(
                field,
                st["robot"],
                st["start"],
                st["core"],
                options=opts,
                audit=Audit(st["robot"]),
                planner_policy=PlannerPolicy(p_layers, rng=None, std=0.0),
                arm_policy=ArmPolicy(a_layers, rng=None, std=0.0),
                paired=True,
                replay=replay,
                use_fast=True,
            )
            entry[rl_label] = _compact(q)

        out_rows.append(entry)
    return out_rows


def _pct(vals: list[float]) -> list[float] | None:
    if not vals:
        return None
    return [round(float(x), 4) for x in np.percentile(vals, [50, 90, 100])]


def summarize_method(rows: list[dict], key: str) -> dict:
    vals = [r[key] for r in rows]
    held = [v for v in vals if v["success"]]
    moving = [v for v in held if v["moving_ball"]]
    still = [v for v in held if not v["moving_ball"]]
    stops = Counter(v["label"] for v in vals if not v["success"] and not v["bypassed"])
    return {
        "count": len(vals),
        "held": len(held),
        "moving": len(moving),
        "still": len(still),
        "bypassed": sum(v["bypassed"] for v in vals),
        "safety_aborts": sum(stops.values()),
        "stops": dict(stops),
        "contact_error_mm_p50_p90_max": _pct([v["contact_error_mm"] for v in held if v["contact_error_mm"] is not None]),
        "peak_error_mm_p50_p90_max": _pct([v["peak_error_mm"] for v in held if v["peak_error_mm"] is not None]),
        "peak_relative_mm_s_p50_p90_max": _pct([v["peak_relative_mm_s"] for v in held if v["peak_relative_mm_s"] is not None]),
        "peak_lift_drift_mm_p50_p90_max": _pct([v["peak_lift_drift_mm"] for v in held if v["peak_lift_drift_mm"] is not None]),
        "moving_contact_error_mm_p50_p90_max": _pct([v["contact_error_mm"] for v in moving if v["contact_error_mm"] is not None]),
    }


def paired_delta(rows: list[dict], base_key: str, rl_key: str) -> dict:
    a = [r[base_key]["success"] for r in rows]
    b = [r[rl_key]["success"] for r in rows]
    won = sum(y and not x for x, y in zip(a, b))
    lost = sum(x and not y for x, y in zip(a, b))
    both = [r for r in rows if r[base_key]["success"] and r[rl_key]["success"]]
    return {
        "baseline_key": base_key,
        "rl_key": rl_key,
        "won": won,
        "lost": lost,
        "net": won - lost,
        "both_held": len(both),
        "both_base_contact_med_mm": round(float(np.median([r[base_key]["contact_error_mm"] for r in both])), 4) if both else None,
        "both_rl_contact_med_mm": round(float(np.median([r[rl_key]["contact_error_mm"] for r in both])), 4) if both else None,
        "both_base_peak_med_mm": round(float(np.median([r[base_key]["peak_error_mm"] for r in both])), 4) if both else None,
        "both_rl_peak_med_mm": round(float(np.median([r[rl_key]["peak_error_mm"] for r in both])), 4) if both else None,
        "won_from_reasons": dict(Counter(r[base_key]["label"] for r in rows if r[rl_key]["success"] and not r[base_key]["success"])),
        "lost_to_reasons": dict(Counter(r[rl_key]["label"] for r in rows if r[base_key]["success"] and not r[rl_key]["success"])),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("--holdout-dir", type=Path, required=True)
    ap.add_argument("--recorded-motion", type=Path, required=True)
    ap.add_argument("--policies-dir", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--seeds", nargs="+", type=int, default=[101, 202, 303])
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()

    t0 = time.monotonic()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    policy_paths = {f"rl_seed{s}": str((args.policies_dir / f"seed{s}.json").resolve()) for s in args.seeds}
    selected_meta = load_bundle(args.policies_dir / "selected.json")[2]
    selected_seed = selected_meta.get("seed", args.seeds[0])
    best_rl_key = f"rl_seed{selected_seed}"
    rl_labels = list(policy_paths.keys())

    tasks = []
    for cond_name, use_rec in (("normal", False), ("recorded", True)):
        for blk in HOLDOUT_BLOCKS:
            tasks.append((blk, cond_name, use_rec, rl_labels))

    all_rows = {"normal": [], "recorded": []}
    with ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_eval_worker,
        initargs=(
            str(args.work.resolve()),
            str(args.holdout_dir.resolve()),
            str(args.recorded_motion.resolve()),
            policy_paths,
        ),
    ) as pool:
        for block_rows in pool.map(_eval_block, tasks):
            cond = block_rows[0]["condition"]
            all_rows[cond].extend(block_rows)

    for cond in all_rows:
        all_rows[cond].sort(key=lambda r: r["seed"])

    # Write holdout_comparison.csv
    csv_path = args.out_dir / "holdout_comparison.csv"
    fieldnames = [
        "condition",
        "seed",
        "damping",
        "restitution",
        "recording",
        "rule_adaptive_label",
        "rule_combined_label",
        *[f"{k}_label" for k in rl_labels],
        "selected_rl_label",
        "rule_adaptive_contact_mm",
        "rule_combined_contact_mm",
        "selected_rl_contact_mm",
        "selected_rl_peak_mm",
        "selected_rl_lift_drift_mm",
    ]
    with csv_path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for cond in ("normal", "recorded"):
            for r in all_rows[cond]:
                row_out = {
                    "condition": cond,
                    "seed": r["seed"],
                    "damping": round(r["damping"], 6),
                    "restitution": r["restitution"],
                    "recording": r["recording"],
                    "rule_adaptive_label": r["rule_adaptive"]["label"],
                    "rule_combined_label": r["rule_combined"]["label"],
                    "selected_rl_label": r[best_rl_key]["label"],
                    "rule_adaptive_contact_mm": r["rule_adaptive"]["contact_error_mm"],
                    "rule_combined_contact_mm": r["rule_combined"]["contact_error_mm"],
                    "selected_rl_contact_mm": r[best_rl_key]["contact_error_mm"],
                    "selected_rl_peak_mm": r[best_rl_key]["peak_error_mm"],
                    "selected_rl_lift_drift_mm": r[best_rl_key]["peak_lift_drift_mm"],
                }
                for k in rl_labels:
                    row_out[f"{k}_label"] = r[k]["label"]
                w.writerow(row_out)

    # Build summary JSON
    summary = {
        "holdout_blocks": list(HOLDOUT_BLOCKS),
        "selected_seed": selected_seed,
        "selected_rl_key": best_rl_key,
        "elapsed_s": round(time.monotonic() - t0, 2),
        "conditions": {},
    }
    for cond in ("normal", "recorded"):
        rows = all_rows[cond]
        methods = {}
        for m in ("rule_adaptive", "rule_combined", *rl_labels):
            methods[m] = summarize_method(rows, m)
        seed_held = [methods[k]["held"] for k in rl_labels]
        seed_moving = [methods[k]["moving"] for k in rl_labels]
        primary_rule = "rule_adaptive" if cond == "normal" else "rule_combined"
        summary["conditions"][cond] = {
            "primary_rule_baseline": primary_rule,
            "methods": methods,
            "rl_multi_seed_stats": {
                "seeds": args.seeds,
                "held_list": seed_held,
                "held_mean": round(float(np.mean(seed_held)), 2),
                "held_std": round(float(np.std(seed_held)), 2),
                "moving_list": seed_moving,
                "moving_mean": round(float(np.mean(seed_moving)), 2),
                "moving_std": round(float(np.std(seed_moving)), 2),
            },
            "paired_vs_adaptive": paired_delta(rows, "rule_adaptive", best_rl_key),
            "paired_vs_combined": paired_delta(rows, "rule_combined", best_rl_key),
            "paired_vs_primary": paired_delta(rows, primary_rule, best_rl_key),
        }

    out_json = args.out_dir / "holdout_results.json"
    out_json.write_text(json.dumps(summary, indent=2, allow_nan=False) + "\n")
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
