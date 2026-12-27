"""On-policy, whole-episode PPO. The frozen actor needs only NumPy for inference."""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np

from .policy import FEATURES, HIDDEN, save
from .tasks import episode, pool


def advantages(rewards, values, gamma=0.985, lam=0.93):
    """No bootstrap past an episode boundary, even after a latched stop."""
    adv = np.empty(len(rewards), np.float32)
    next_v = acc = 0.0
    for i in reversed(range(len(rewards))):
        td = rewards[i] + gamma * next_v - values[i]
        acc = td + gamma * lam * acc
        adv[i] = acc
        next_v = values[i]
    return adv


def summary(rows):
    used = [(r, s) for r, s in rows if s]
    return {
        "episodes": len(rows),
        "steps": sum(len(s) for r, s in rows),
        "held": sum(r["success"] for r, s in rows),
        "active": len(used),
        "return": float(np.mean([sum(a[3] for a in s) for r, s in used])),
        "quality": float(np.mean([sum(a[3] for a in s) if s else -4.0 for r, s in rows])),
    }


def update(actor, critic, actor_opt, critic_opt, rows, std, torch):
    trajectories = [s for _, s in rows if s]
    flat = [sample for steps in trajectories for sample in steps]
    x, z, old_mean, reward = (torch.as_tensor(np.asarray(v, np.float32)) for v in zip(*flat))
    with torch.no_grad():
        values = critic(x)[:, 0]
        adv = torch.empty_like(values)
        offset = 0
        for steps in trajectories:
            sl = slice(offset, offset + len(steps))
            adv[sl] = torch.from_numpy(advantages(reward[sl].numpy(), values[sl].numpy()))
            offset += len(steps)
        targets = adv + values
        adv = (adv - adv.mean()) / (adv.std(unbiased=False) + 1e-8)
        if float((actor(x) - old_mean).abs().max()) > 2.0e-5:
            raise ValueError("stale actions or NumPy actor differs from training network")
    # A fixed diagonal noise scale per batch. The tanh and physical
    # scaling Jacobians cancel in the probability ratio on the same z.
    kl = 0.0
    for _ in range(6):
        for idx in torch.randperm(len(x)).split(384):
            value_loss = (critic(x[idx])[:, 0] - targets[idx]).square().mean()
            critic_opt.zero_grad()
            value_loss.backward()
            torch.nn.utils.clip_grad_norm_(critic.parameters(), 1.0)
            critic_opt.step()
            if kl > 0.025:
                continue
            log_ratio = ((z[idx] - old_mean[idx]).square() - (z[idx] - actor(x[idx])).square()).sum(1) / (
                2 * std**2
            )
            ratio = log_ratio.exp()
            loss = -torch.minimum(ratio * adv[idx], ratio.clamp(0.8, 1.2) * adv[idx]).mean()
            actor_opt.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
            actor_opt.step()
        with torch.no_grad():
            kl = float(((actor(x) - old_mean) ** 2).sum(1).mean() / (2 * std**2))
    if not math.isfinite(kl):
        raise ValueError("non-finite PPO update")
    return kl


def train(args):
    import torch
    from torch import nn

    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    width = len(FEATURES)
    # Odd map: perfect tracking with zero feedforward correction remains zero.
    actor = nn.Sequential(
        nn.Linear(width, HIDDEN, bias=False),
        nn.Tanh(),
        nn.Linear(HIDDEN, HIDDEN, bias=False),
        nn.Tanh(),
        nn.Linear(HIDDEN, 2, bias=False),
    )
    nn.init.zeros_(actor[-1].weight)
    critic = nn.Sequential(nn.Linear(width, 64), nn.Tanh(), nn.Linear(64, 64), nn.Tanh(), nn.Linear(64, 1))
    aopt = torch.optim.Adam(actor.parameters(), lr=0.0015)
    copt = torch.optim.Adam(critic.parameters(), lr=0.003)
    dest = args.dest
    dest.mkdir(parents=True, exist_ok=False)
    metrics = dest / "history.jsonl"
    history = []
    start = time.monotonic()
    config = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}
    (dest / "config.json").write_text(json.dumps(config, indent=2) + "\n")

    def weights():
        return [p.detach().cpu().numpy().copy() for p in actor.parameters()]

    def record(data):
        data["elapsed_s"] = round(time.monotonic() - start, 2)
        history.append(data)
        line = json.dumps(data, allow_nan=False)
        with metrics.open("a") as f:
            f.write(line + "\n")
        print(line, flush=True)

    with pool(args.work, args.record, args.jobs) as workers:
        best = -math.inf
        for k in range(args.updates + 1):
            if k:
                frac = (k - 1) / max(args.updates - 1, 1)
                std = 0.40 - 0.24 * frac
                aopt.param_groups[0]["lr"] = 0.0015 * (1.0 - 0.75 * frac)
                w = weights()
                seeds = [args.seed * 100000 + args.batch * (k - 1) + i for i in range(args.batch)]
                rows = list(workers.map(episode, [("mix", seed, w, std) for seed in seeds]))
                kl = update(actor, critic, aopt, copt, rows, std, torch)
                record({"set": "train", "update": k, "kl": kl, "std": std, **summary(rows)})
            if k % args.every == 0 or k == args.updates:
                w = weights()
                save(dest / f"policy-{k:03d}.json", w, update=k, seed=args.seed)
                jobs = [
                    (group, 830000 + i, w, 0.0)
                    for i in range(args.dev)
                    for group in ("nominal", "rough", "drag", "scatter")
                ]
                stats = summary(list(workers.map(episode, jobs)))
                record({"set": "dev", "update": k, **stats})
                if stats["quality"] > best:
                    best = stats["quality"]
                    save(dest / "selected.json", w, update=k, seed=args.seed, validation=stats)
        print("complete", sum(r["episodes"] for r in history if r["set"] == "train"), "train episodes")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("record", type=Path)
    ap.add_argument("dest", type=Path)
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--updates", type=int, default=64)
    ap.add_argument("--every", type=int, default=8)
    ap.add_argument("--batch", type=int, default=64)
    ap.add_argument("--dev", type=int, default=16)
    ap.add_argument("--seed", type=int, default=31)
    train(ap.parse_args())
