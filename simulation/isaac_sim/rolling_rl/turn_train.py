"""Contextual PPO on a single course decision after a valid LiDAR track."""

import argparse
import json
import math
import time
from pathlib import Path

import numpy as np
import torch
from rolling.approach import EXIT
from rolling.arm import THETA
from torch import nn

from .departure import DURATION, FORMAT, LIMITS, coefficients, demand, encode


def sample(rng, n):
    """Predicted exit poses and speeds on the existing moving-centre arc."""
    v = rng.uniform([-0.007, 0.028], [0.007, 0.055], (n, 2))
    center = rng.uniform([0.774, 1.796], [0.802, 1.880], (n, 2)) + v * (EXIT - 1.78)
    speed = 0.53
    angle = math.radians(-77.0) - speed * 2.10
    c, s = math.cos(angle), math.sin(angle)
    tool = np.array([[c, -s], [s, c]]) @ [0.4399742, 0.00150057]
    start = np.zeros((n, 3, 3))
    start[:, 0, :2] = center - tool
    start[:, 0, 2] = angle - THETA - math.pi
    start[:, 1, :2] = v + speed * np.array([-tool[1], tool[0]])
    start[:, 1, 2] = -speed
    start[:, 2, :2] = speed**2 * tool
    return start


def metrics(starts, actions, points=101):
    duration, b = coefficients(starts, actions)
    peaks, low = demand(duration, b, points)
    ok = (peaks <= LIMITS).all(axis=1) & (low >= 0.080)
    # Reward for shortening the fixed return. Give the sampler a
    # gradient of cost outside the acceptable kinematic envelope too.
    ratio = peaks / LIMITS
    violation = np.maximum(0.0, ratio - [0.92, 0.95, 0.97, 0.98, 0.97, 0.99])
    costs = np.minimum(violation, 1.0) @ [4.0, 3.0, 2.0, 6.0, 2.0, 6.0] + np.clip(
        (0.085 - low) * 12.0, 0.0, 2.0
    )
    reward = (DURATION - duration) - costs + 0.1 * ok
    return reward, ok, duration, peaks


def train(args):
    torch.set_num_threads(1)
    torch.manual_seed(args.seed)
    rng = np.random.default_rng(args.seed)
    actor = nn.Sequential(nn.Linear(4, 32), nn.Tanh(), nn.Linear(32, 32), nn.Tanh(), nn.Linear(32, 7))
    nn.init.zeros_(actor[-1].weight)
    nn.init.zeros_(actor[-1].bias)
    with torch.no_grad():
        actor[-1].bias[0] = 0.68
    opt = torch.optim.Adam(actor.parameters(), lr=0.002)
    args.dest.mkdir(parents=True, exist_ok=False)
    dev = sample(np.random.default_rng(5123442), 512)
    best = -math.inf
    start = time.monotonic()
    log = args.dest / "history.jsonl"
    for k in range(args.updates + 1):
        if k:
            frac = (k - 1) / max(1, args.updates - 1)
            std = 0.32 * (1 - frac) ** 1.4 + 0.018
            opt.param_groups[0]["lr"] = 0.002 * (1.0 - frac) ** 1.4 + 0.00008
            states = sample(rng, args.batch)
            x = torch.from_numpy(encode(states)).float()
            with torch.no_grad():
                mu = actor(x)
                action = mu + torch.randn_like(mu) * std
            r, _, _, _ = metrics(states, action.numpy().astype(float))
            # The horizon is one decision, so the normalized immediate
            # reward with a batch baseline is the advantage.
            adv = torch.from_numpy((r - r.mean()) / (r.std() + 1e-7)).float()
            for _ in range(5):
                for idx in torch.randperm(len(x)).split(256):
                    proposed = actor(x[idx])
                    delta = (action[idx] - mu[idx]).square() - (action[idx] - proposed).square()
                    ratio = torch.exp(delta.sum(1) / (2 * std * std))
                    loss = -torch.minimum(ratio * adv[idx], ratio.clamp(0.8, 1.2) * adv[idx]).mean()
                    opt.zero_grad()
                    loss.backward()
                    nn.utils.clip_grad_norm_(actor.parameters(), 0.5)
                    opt.step()
                with torch.no_grad():
                    kl = float((actor(x) - mu).square().sum(1).mean() / (2 * std * std))
                if kl > 0.015:
                    break
            if not math.isfinite(kl):
                raise ValueError("non-finite departure update")
        if k % 10 == 0 or k == args.updates:
            with torch.no_grad():
                z = actor(torch.tensor(encode(dev), dtype=torch.float32)).numpy().astype(float)
            r, accepted, duration, _peaks = metrics(dev, z, 401)
            realized = (DURATION - duration) * accepted
            row = {
                "update": k,
                "episodes": k * args.batch,
                "accepted": int(accepted.sum()),
                "n": len(dev),
                "mean_saved_s": float(realized.mean()),
                "reward": float(r.mean()),
                "elapsed_s": round(time.monotonic() - start, 3),
            }
            line = json.dumps(row, allow_nan=False)
            print(line, flush=True)
            with log.open("a") as f:
                f.write(line + "\n")
            if row["mean_saved_s"] > best:
                best = row["mean_saved_s"]
                layers = [(a.weight.tolist(), a.bias.tolist()) for a in actor if isinstance(a, nn.Linear)]
                artifact = {"format": FORMAT, "layers": layers, "training": {"seed": args.seed, **row}}
                (args.dest / "departure.json").write_text(json.dumps(artifact, allow_nan=False) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dest", type=Path)
    p.add_argument("--updates", type=int, default=360)
    p.add_argument("--batch", type=int, default=512)
    p.add_argument("--seed", type=int, default=43)
    train(p.parse_args())
