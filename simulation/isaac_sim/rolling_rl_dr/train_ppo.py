"""Multi-seed GPU (CUDA / PyTorch) PPO trainer with Domain Randomization.

Strictly trains and selects checkpoints on DEV rollouts (281301..281306) and
synthetic domain randomization. Never touches holdout (281401..281406).
"""

from __future__ import annotations

import argparse
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from fast_four_ball import TARGETS, Robot
from rolling.contact import opening
from rolling.contact_trials import records
from rolling.driveby import NAMES, Options
from rolling.driveby_trials import Passive
from rolling.recorded import load as load_recorded, window as recorded_window
from rolling.running_guard import Audit
from rolling.sequence import POS, SPEED
from upper_sysid import CServoCore

from .dr_env import (
    perturb_ball_trajectories,
    sample_chassis_disturbance,
    sample_lidar_drift,
)
from .features import ARM_FEATURES, PLANNER_FEATURES
from .policy import (
    ARM_ACT_DIM,
    ARM_HIDDEN,
    PLANNER_ACT_DIM,
    PLANNER_HIDDEN,
    ArmPolicy,
    PlannerPolicy,
    save_bundle,
    zero_arm_layers,
)
from .runner import run_episode

DEV_BLOCKS = (281301, 281302, 281303, 281304, 281305, 281306)
SAFETY_STOP_REASONS = frozenset(
    {
        "chassis_ball",
        "arm_clearance",
        "timber",
        "lift_alignment",
        "rel_speed",
        "overrun",
        "image_error",
        "reach",
        "joint_speed",
        "lift_path",
        "unseated",
        "dropped",
        "carry_lost",
        "clearance",
    }
)

# Per-worker cached state to avoid reloading npz and compiling CServoCore repeatedly
_WORKER_STATE: dict = {}


def _init_worker(work_str: str, dev_dir_str: str, rec_dir_str: str | None):
    work = Path(work_str)
    dev_dir = Path(dev_dir_str)
    robot = Robot(work / "host/libupper_arm_path.so")
    start = opening()[0].pose[-1]
    setup = np.array([robot.field.supplies[n] for n in NAMES])
    for name in TARGETS:
        setup[NAMES.index(name)] = robot.camp + [0, 0, 0.18]
    tmp = TemporaryDirectory(dir=work)
    core = CServoCore(Path(tmp.name))
    trajectories = []
    for blk in DEV_BLOCKS:
        for idx, imp, xyz in records(dev_dir / f"push-{blk}.npz"):
            trajectories.append((blk, idx, xyz.astype(np.float32)))
    recs = load_recorded(Path(rec_dir_str)) if rec_dir_str else None
    _WORKER_STATE.clear()
    _WORKER_STATE.update(
        robot=robot,
        start=start,
        setup=setup,
        tmp=tmp,
        core=core,
        trajectories=trajectories,
        recs=recs,
    )


def planner_reward(score: dict) -> float:
    """Episode-level reward for pre-camera LiDAR track filtering & route planning."""
    if score["success"]:
        r = 6.0 + (2.0 if score["moving_ball"] else 0.0)
        r -= 0.12 * min(score.get("cue_error_mm", 0.0), 50.0) / 10.0
        r -= 0.40 * (score.get("contact_error_mm", 0.0) / 5.0)
        r -= 0.25 * (score.get("peak_error_mm", 0.0) / 5.0)
        return float(r)
    if score["bypassed"]:
        return 0.0
    reason = score.get("reason") or ""
    if reason == "blocked_bypass":
        return -1.5
    if reason in SAFETY_STOP_REASONS:
        return -4.5
    if reason in ("handoff_miss", "no_colour", "preview_lost", "preview_ambiguous", "ambiguous_preview"):
        return -2.2
    return -2.5


def arm_step_rewards(samples: list, trace: list, score: dict) -> list[float]:
    """Assign dense per-decision tracking rewards + terminal hold/lift-drift reward."""
    if not samples:
        return []
    rewards = []
    n = len(samples)
    trace_arr = np.asarray([(t, err, rel, drift) for t, _, err, rel, drift in trace], dtype=float) if trace else np.zeros((0, 4))
    for k, (t0, _x, z, _mu, _phase, _gap) in enumerate(samples):
        t1 = samples[k + 1][0] if k + 1 < n else math.inf
        if len(trace_arr):
            mask = (trace_arr[:, 0] >= t0 - 1e-9) & (trace_arr[:, 0] < t1 - 1e-9)
            seg = trace_arr[mask]
        else:
            seg = np.zeros((0, 4))
        if len(seg):
            mean_err = float(np.mean(seg[:, 1])) / POS
            mean_rel = float(np.mean(seg[:, 2])) / SPEED
        else:
            mean_err = mean_rel = 0.0
        act_pen = 0.06 * float(np.sum(np.tanh(z) ** 2))
        rewards.append(float(-1.2 * mean_err - 0.6 * mean_rel - act_pen - 0.02))
    # Terminal reward including explicit protection against lift_alignment > 5 mm
    term = 4.0 if score["success"] else -4.0
    lift_mm = float(score.get("peak_lift_drift_mm", 0.0))
    if score.get("reason") == "lift_alignment" or lift_mm > 4.5:
        term -= 6.0
    elif lift_mm > 2.5:
        term -= 2.0 * (lift_mm - 2.5) / 2.5
    if score.get("peak_error_mm", 0.0) > 4.5:
        term -= 1.5
    rewards[-1] += float(term)
    return rewards


def _run_planner_episode(job):
    traj_idx, ep_seed, planner_layers, std, dr_mode = job
    st = _WORKER_STATE
    blk, idx, xyz_f32 = st["trajectories"][traj_idx]
    rng = np.random.default_rng(ep_seed)
    if dr_mode == "eval_normal":
        xyz = xyz_f32.astype(float)
        eval_seed = 100 * blk + idx
        erng = np.random.default_rng(eval_seed)
        opts = Options(
            seed=eval_seed,
            latency=float(erng.uniform(0.030, 0.055)),
            phase=float(erng.random() / 30.0),
            adaptive=True,
        )
        replay = None
    elif dr_mode == "eval_recorded":
        xyz = xyz_f32.astype(float)
        eval_seed = 100 * blk + idx
        erng = np.random.default_rng(eval_seed)
        opts = Options(
            seed=eval_seed,
            latency=float(erng.uniform(0.030, 0.055)),
            phase=float(erng.random() / 30.0),
            adaptive=True,
        )
        replay = recorded_window(st["recs"], eval_seed)
    else:
        # Full training Domain Randomization
        xyz = perturb_ball_trajectories(xyz_f32.astype(float), rng, strength=1.0)
        opts = Options(
            seed=int(ep_seed),
            latency=float(rng.uniform(0.025, 0.065)),
            phase=float(rng.random() / 30.0),
            noise=float(rng.uniform(0.0003, 0.0010)),
            scan_noise=float(rng.uniform(0.0015, 0.0030)),
            loss=float(rng.uniform(0.02, 0.12)),
            adaptive=True,
        )
        replay = sample_lidar_drift(st["recs"], rng, mode=dr_mode)

    rows = np.tile(st["setup"], (len(xyz), 1, 1))
    rows[:, :3] = xyz
    field = Passive(st["robot"], rows)
    field.reset()
    pp = PlannerPolicy(planner_layers, rng=rng, std=std)
    score = run_episode(
        field,
        st["robot"],
        st["start"],
        st["core"],
        options=opts,
        audit=Audit(st["robot"]),
        planner_policy=pp,
        paired=True,
        replay=replay,
        use_fast=True,
    )
    rew = planner_reward(score)
    sample = pp.samples[0] if pp.samples else None
    return {
        "success": score["success"],
        "moving": score["moving_ball"],
        "bypassed": score["bypassed"],
        "reason": score.get("reason"),
        "reward": rew,
        "cue_error_mm": score.get("cue_error_mm"),
        "contact_error_mm": score.get("contact_error_mm"),
        "peak_error_mm": score.get("peak_error_mm"),
        "sample": sample,
    }


def _run_arm_episode(job):
    traj_idx, ep_seed, planner_layers, arm_layers, std, eval_mode = job
    st = _WORKER_STATE
    blk, idx, xyz_f32 = st["trajectories"][traj_idx]
    rng = np.random.default_rng(ep_seed)
    if eval_mode == "eval_clean":
        xyz = xyz_f32.astype(float)
        eval_seed = 100 * blk + idx
        erng = np.random.default_rng(eval_seed)
        opts = Options(
            seed=eval_seed,
            latency=float(erng.uniform(0.030, 0.055)),
            phase=float(erng.random() / 30.0),
            adaptive=True,
        )
        replay = None
        dist = None
    elif eval_mode == "eval_disturbed":
        xyz = xyz_f32.astype(float)
        eval_seed = 100 * blk + idx
        erng = np.random.default_rng(eval_seed)
        opts = Options(
            seed=eval_seed,
            latency=float(erng.uniform(0.030, 0.055)),
            phase=float(erng.random() / 30.0),
            adaptive=True,
        )
        replay = recorded_window(st["recs"], eval_seed)
        dist = sample_chassis_disturbance(np.random.default_rng(eval_seed + 777), enabled=True)
    else:
        xyz = perturb_ball_trajectories(xyz_f32.astype(float), rng, strength=1.0)
        opts = Options(
            seed=int(ep_seed),
            latency=float(rng.uniform(0.025, 0.065)),
            phase=float(rng.random() / 30.0),
            noise=float(rng.uniform(0.0003, 0.0010)),
            scan_noise=float(rng.uniform(0.0015, 0.0030)),
            loss=float(rng.uniform(0.02, 0.12)),
            adaptive=True,
        )
        replay = sample_lidar_drift(st["recs"], rng, mode="mix")
        dist = sample_chassis_disturbance(rng, enabled=True)

    rows = np.tile(st["setup"], (len(xyz), 1, 1))
    rows[:, :3] = xyz
    field = Passive(st["robot"], rows)
    field.reset()
    pp = PlannerPolicy(planner_layers, rng=None, std=0.0)
    ap = ArmPolicy(arm_layers, rng=rng, std=std)
    trace = []
    score = run_episode(
        field,
        st["robot"],
        st["start"],
        st["core"],
        options=opts,
        audit=Audit(st["robot"]),
        planner_policy=pp,
        arm_policy=ap,
        paired=True,
        replay=replay,
        use_fast=True,
        chassis_disturbance=dist,
        arm_trace=trace,
    )
    step_rews = arm_step_rewards(ap.samples, trace, score)
    traj = [
        (x, z, mu, r)
        for (_t, x, z, mu, _ph, _g), r in zip(ap.samples, step_rews)
    ]
    return {
        "success": score["success"],
        "moving": score["moving_ball"],
        "reason": score.get("reason"),
        "contact_error_mm": score.get("contact_error_mm"),
        "peak_error_mm": score.get("peak_error_mm"),
        "peak_relative_mm_s": score.get("peak_relative_mm_s"),
        "peak_lift_drift_mm": score.get("peak_lift_drift_mm", 0.0),
        "traj": traj,
    }


def _gae(rewards: np.ndarray, values: np.ndarray, gamma: float = 0.985, lam: float = 0.93) -> np.ndarray:
    adv = np.empty(len(rewards), dtype=np.float32)
    next_v = acc = 0.0
    for i in reversed(range(len(rewards))):
        td = rewards[i] + gamma * next_v - values[i]
        acc = td + gamma * lam * acc
        adv[i] = acc
        next_v = values[i]
    return adv


def _extract_layers(net) -> list[tuple[np.ndarray, np.ndarray | None]]:
    layers = []
    for m in net:
        if hasattr(m, "weight"):
            w = m.weight.detach().cpu().numpy().astype(np.float32).copy()
            b = None if m.bias is None else m.bias.detach().cpu().numpy().astype(np.float32).copy()
            layers.append((w, b))
    return layers


def _ppo_update_planner(actor, critic, aopt, copt, batch_rows, std: float, device, torch):
    obs_list, z_list, mu_list, rew_list, ep_ids = [], [], [], [], []
    for ep_i, row in enumerate(batch_rows):
        s = row["sample"]
        if s is None:
            continue
        obs, z, mu = s
        if len(obs) == 0:
            continue
        obs_list.append(obs)
        z_list.append(z)
        mu_list.append(mu)
        rew_list.extend([row["reward"]] * len(obs))
        ep_ids.extend([ep_i] * len(obs))
    if not obs_list:
        return 0.0, 0
    x = torch.as_tensor(np.concatenate(obs_list, axis=0), dtype=torch.float32, device=device)
    z = torch.as_tensor(np.concatenate(z_list, axis=0), dtype=torch.float32, device=device)
    old_mu = torch.as_tensor(np.concatenate(mu_list, axis=0), dtype=torch.float32, device=device)
    rew = torch.as_tensor(np.asarray(rew_list, dtype=np.float32), device=device)
    with torch.no_grad():
        val = critic(x)[:, 0]
        adv = rew - val
        adv = (adv - adv.mean()) / (adv.std(unbiased=False) + 1e-8)
    kl = 0.0
    n = len(x)
    bs = min(256, n)
    for _ in range(6):
        perm = torch.randperm(n, device=device)
        for start_i in range(0, n, bs):
            idx = perm[start_i : start_i + bs]
            v_loss = (critic(x[idx])[:, 0] - rew[idx]).square().mean()
            copt.zero_grad()
            v_loss.backward()
            torch.nn.utils.clip_grad_norm_(critic.parameters(), 1.0)
            copt.step()
            if kl > 0.05:
                continue
            new_mu = actor(x[idx])
            log_ratio = ((z[idx] - old_mu[idx]).square() - (z[idx] - new_mu).square()).sum(1) / (2.0 * std * std)
            ratio = log_ratio.exp()
            p_loss = -torch.minimum(ratio * adv[idx], ratio.clamp(0.8, 1.2) * adv[idx]).mean()
            aopt.zero_grad()
            p_loss.backward()
            torch.nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
            aopt.step()
        with torch.no_grad():
            kl = float(((actor(x) - old_mu) ** 2).sum(1).mean().item() / (2.0 * std * std))
    return kl, n


def _ppo_update_arm(actor, critic, aopt, copt, batch_rows, std: float, device, torch):
    trajs = [r["traj"] for r in batch_rows if r["traj"]]
    if not trajs:
        return 0.0, 0
    flat = [step for tr in trajs for step in tr]
    x_np, z_np, mu_np, r_np = (np.asarray(v, dtype=np.float32) for v in zip(*flat))
    x = torch.as_tensor(x_np, device=device)
    z = torch.as_tensor(z_np, device=device)
    old_mu = torch.as_tensor(mu_np, device=device)
    with torch.no_grad():
        vals = critic(x)[:, 0].cpu().numpy()
        adv_np = np.empty(len(vals), dtype=np.float32)
        offset = 0
        for tr in trajs:
            ln = len(tr)
            adv_np[offset : offset + ln] = _gae(r_np[offset : offset + ln], vals[offset : offset + ln])
            offset += ln
        adv = torch.as_tensor(adv_np, device=device)
        targets = adv + torch.as_tensor(vals, device=device)
        adv = (adv - adv.mean()) / (adv.std(unbiased=False) + 1e-8)
    kl = 0.0
    n = len(x)
    bs = min(384, n)
    for _ in range(6):
        perm = torch.randperm(n, device=device)
        for start_i in range(0, n, bs):
            idx = perm[start_i : start_i + bs]
            v_loss = (critic(x[idx])[:, 0] - targets[idx]).square().mean()
            copt.zero_grad()
            v_loss.backward()
            torch.nn.utils.clip_grad_norm_(critic.parameters(), 1.0)
            copt.step()
            if kl > 0.025:
                continue
            new_mu = actor(x[idx])
            log_ratio = ((z[idx] - old_mu[idx]).square() - (z[idx] - new_mu).square()).sum(1) / (2.0 * std * std)
            ratio = log_ratio.exp()
            p_loss = -torch.minimum(ratio * adv[idx], ratio.clamp(0.8, 1.2) * adv[idx]).mean()
            aopt.zero_grad()
            p_loss.backward()
            torch.nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
            aopt.step()
        with torch.no_grad():
            kl = float(((actor(x) - old_mu) ** 2).sum(1).mean().item() / (2.0 * std * std))
    return kl, n


def train_seed(args, seed: int, pool: ProcessPoolExecutor):
    import torch
    from torch import nn

    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    torch.manual_seed(seed)
    if device.type == "cuda":
        torch.cuda.manual_seed_all(seed)

    t0 = time.monotonic()
    dest = args.dest / f"seed{seed}"
    dest.mkdir(parents=True, exist_ok=True)
    hist_path = dest / "history.jsonl"
    if hist_path.exists():
        hist_path.unlink()

    def log_rec(rec: dict):
        rec["elapsed_s"] = round(time.monotonic() - t0, 2)
        rec["device"] = str(device)
        line = json.dumps(rec, allow_nan=False)
        with hist_path.open("a") as f:
            f.write(line + "\n")
        print(f"[seed={seed}] {line}", flush=True)

    # --- Stage 1: PlannerActor PPO on GPU ---
    p_actor = nn.Sequential(
        nn.Linear(len(PLANNER_FEATURES), PLANNER_HIDDEN),
        nn.Tanh(),
        nn.Linear(PLANNER_HIDDEN, PLANNER_HIDDEN),
        nn.Tanh(),
        nn.Linear(PLANNER_HIDDEN, PLANNER_ACT_DIM),
    ).to(device)
    nn.init.zeros_(p_actor[-1].weight)
    nn.init.zeros_(p_actor[-1].bias)
    p_critic = nn.Sequential(
        nn.Linear(len(PLANNER_FEATURES), 64),
        nn.Tanh(),
        nn.Linear(64, 64),
        nn.Tanh(),
        nn.Linear(64, 1),
    ).to(device)
    p_aopt = torch.optim.Adam(p_actor.parameters(), lr=3.5e-3)
    p_copt = torch.optim.Adam(p_critic.parameters(), lr=5.0e-3)

    # Fixed DEV validation subset (even indices across all 6 dev blocks = 144 normal + 144 recorded)
    dev_val_indices = list(range(0, 288, 2))
    best_planner_layers = _extract_layers(p_actor)
    best_dev_score = -math.inf
    best_dev_stats = {}

    train_rng = np.random.default_rng(seed * 9973)
    for upd in range(args.planner_updates + 1):
        if upd > 0:
            frac = (upd - 1) / max(args.planner_updates - 1, 1)
            std = 0.85 - 0.65 * frac
            p_aopt.param_groups[0]["lr"] = 3.5e-3 * (1.0 - 0.80 * frac)
            layers = _extract_layers(p_actor)
            traj_ids = train_rng.integers(0, 288, size=args.planner_batch).tolist()
            jobs = [
                (tid, seed * 1_000_000 + upd * 1000 + i, layers, std, "mix")
                for i, tid in enumerate(traj_ids)
            ]
            rows = list(pool.map(_run_planner_episode, jobs))
            kl, n_samples = _ppo_update_planner(p_actor, p_critic, p_aopt, p_copt, rows, std, device, torch)
            log_rec(
                {
                    "stage": "planner",
                    "set": "train",
                    "update": upd,
                    "std": round(std, 4),
                    "kl": round(kl, 5),
                    "samples": n_samples,
                    "held": sum(r["success"] for r in rows),
                    "moving": sum(r["moving"] for r in rows),
                    "safety_stops": sum((r["reason"] or "") in SAFETY_STOP_REASONS for r in rows),
                    "mean_reward": round(float(np.mean([r["reward"] for r in rows])), 3),
                }
            )

        if upd % args.eval_every == 0 or upd == args.planner_updates:
            layers = _extract_layers(p_actor)
            jobs_norm = [(tid, 0, layers, 0.0, "eval_normal") for tid in dev_val_indices]
            jobs_rec = [(tid, 0, layers, 0.0, "eval_recorded") for tid in dev_val_indices]
            res_norm = list(pool.map(_run_planner_episode, jobs_norm))
            res_rec = list(pool.map(_run_planner_episode, jobs_rec))
            h_n = sum(r["success"] for r in res_norm)
            m_n = sum(r["moving"] for r in res_norm)
            s_n = sum((r["reason"] or "") in SAFETY_STOP_REASONS for r in res_norm)
            h_r = sum(r["success"] for r in res_rec)
            m_r = sum(r["moving"] for r in res_rec)
            s_r = sum((r["reason"] or "") in SAFETY_STOP_REASONS for r in res_rec)
            dev_score = h_n + 1.25 * h_r + 0.5 * (m_n + m_r) - 0.5 * (s_n + s_r)
            stats = {
                "stage": "planner",
                "set": "dev_val",
                "update": upd,
                "n_each": len(dev_val_indices),
                "normal_held": h_n,
                "normal_moving": m_n,
                "normal_safety_stops": s_n,
                "recorded_held": h_r,
                "recorded_moving": m_r,
                "recorded_safety_stops": s_r,
                "dev_score": round(dev_score, 3),
            }
            log_rec(stats)
            if dev_score > best_dev_score:
                best_dev_score = dev_score
                best_planner_layers = layers
                best_dev_stats = stats

    # --- Stage 2: ArmActor PPO on GPU ---
    a_actor = nn.Sequential(
        nn.Linear(len(ARM_FEATURES), ARM_HIDDEN, bias=False),
        nn.Tanh(),
        nn.Linear(ARM_HIDDEN, ARM_HIDDEN, bias=False),
        nn.Tanh(),
        nn.Linear(ARM_HIDDEN, ARM_ACT_DIM, bias=False),
    ).to(device)
    nn.init.zeros_(a_actor[-1].weight)
    a_critic = nn.Sequential(
        nn.Linear(len(ARM_FEATURES), 64),
        nn.Tanh(),
        nn.Linear(64, 64),
        nn.Tanh(),
        nn.Linear(64, 1),
    ).to(device)
    a_aopt = torch.optim.Adam(a_actor.parameters(), lr=1.5e-3)
    a_copt = torch.optim.Adam(a_critic.parameters(), lr=3.0e-3)

    best_arm_layers = zero_arm_layers()
    best_arm_score = -math.inf
    best_arm_stats = {}
    arm_val_indices = dev_val_indices[:72]

    for upd in range(args.arm_updates + 1):
        if upd > 0:
            frac = (upd - 1) / max(args.arm_updates - 1, 1)
            std = 0.35 - 0.20 * frac
            a_aopt.param_groups[0]["lr"] = 1.5e-3 * (1.0 - 0.75 * frac)
            alayers = _extract_layers(a_actor)
            traj_ids = train_rng.integers(0, 288, size=args.arm_batch).tolist()
            jobs = [
                (tid, seed * 2_000_000 + upd * 1000 + i, best_planner_layers, alayers, std, "train")
                for i, tid in enumerate(traj_ids)
            ]
            rows = list(pool.map(_run_arm_episode, jobs))
            kl, n_steps = _ppo_update_arm(a_actor, a_critic, a_aopt, a_copt, rows, std, device, torch)
            lifts = [r["peak_lift_drift_mm"] for r in rows if r["peak_lift_drift_mm"] > 0]
            log_rec(
                {
                    "stage": "arm",
                    "set": "train",
                    "update": upd,
                    "std": round(std, 4),
                    "kl": round(kl, 5),
                    "steps": n_steps,
                    "held": sum(r["success"] for r in rows),
                    "max_lift_drift_mm": round(max(lifts, default=0.0), 3),
                }
            )

        if upd % args.eval_every == 0 or upd == args.arm_updates:
            alayers = _extract_layers(a_actor)
            jobs_c = [(tid, 0, best_planner_layers, alayers, 0.0, "eval_clean") for tid in arm_val_indices]
            jobs_d = [(tid, 0, best_planner_layers, alayers, 0.0, "eval_disturbed") for tid in arm_val_indices]
            res_c = list(pool.map(_run_arm_episode, jobs_c))
            res_d = list(pool.map(_run_arm_episode, jobs_d))
            all_r = res_c + res_d
            held = sum(r["success"] for r in all_r)
            errs = [r["peak_error_mm"] for r in all_r if r["success"]]
            lifts = [r["peak_lift_drift_mm"] for r in all_r if r["success"]]
            max_lift = max(lifts, default=0.0)
            mean_err = float(np.mean(errs)) if errs else 5.0
            arm_score = held - 0.6 * mean_err - (10.0 if max_lift > 3.5 else 0.0)
            astats = {
                "stage": "arm",
                "set": "dev_val",
                "update": upd,
                "held": held,
                "mean_peak_error_mm": round(mean_err, 3),
                "max_lift_drift_mm": round(max_lift, 3),
                "arm_score": round(arm_score, 3),
            }
            log_rec(astats)
            if arm_score > best_arm_score:
                best_arm_score = arm_score
                best_arm_layers = alayers
                best_arm_stats = astats

    out_path = args.policies_dir / f"seed{seed}.json"
    save_bundle(
        out_path,
        best_planner_layers,
        best_arm_layers,
        seed=seed,
        planner_updates=args.planner_updates,
        planner_batch=args.planner_batch,
        arm_updates=args.arm_updates,
        arm_batch=args.arm_batch,
        dev_blocks=list(DEV_BLOCKS),
        planner_dev_val=best_dev_stats,
        arm_dev_val=best_arm_stats,
        device=str(device),
        elapsed_s=round(time.monotonic() - t0, 2),
    )
    print(f"[seed={seed}] Saved {out_path} (dev_score={best_dev_score:.3f})", flush=True)
    return seed, best_dev_score, out_path, best_dev_stats, best_arm_stats


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("--dev-dir", type=Path, required=True)
    ap.add_argument("--recorded-motion", type=Path, required=True)
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument("--policies-dir", type=Path, required=True)
    ap.add_argument("--seeds", nargs="+", type=int, default=[101, 202, 303])
    ap.add_argument("--workers", type=int, default=16)
    ap.add_argument("--planner-updates", type=int, default=32)
    ap.add_argument("--planner-batch", type=int, default=96)
    ap.add_argument("--arm-updates", type=int, default=16)
    ap.add_argument("--arm-batch", type=int, default=64)
    ap.add_argument("--eval-every", type=int, default=8)
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args()

    args.dest.mkdir(parents=True, exist_ok=True)
    args.policies_dir.mkdir(parents=True, exist_ok=True)

    with ProcessPoolExecutor(
        max_workers=args.workers,
        initializer=_init_worker,
        initargs=(str(args.work.resolve()), str(args.dev_dir.resolve()), str(args.recorded_motion.resolve())),
    ) as pool:
        results = [train_seed(args, s, pool) for s in args.seeds]

    # Select best seed strictly by DEV validation score
    best = max(results, key=lambda item: item[1])
    best_seed, best_score, best_path, _, _ = best
    selected_path = args.policies_dir / "selected.json"
    selected_path.write_text(best_path.read_text())
    summary = {
        "selected_seed": best_seed,
        "selected_dev_score": round(best_score, 3),
        "seeds": [
            {
                "seed": s,
                "dev_score": round(sc, 3),
                "policy": str(p),
                "planner_dev_val": p_st,
                "arm_dev_val": a_st,
            }
            for s, sc, p, p_st, a_st in results
        ],
    }
    (args.dest / "train_summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("Training complete:", json.dumps(summary, indent=2), flush=True)


if __name__ == "__main__":
    main()
