"""Fit a command-driven chassis-only response model on r8/r9 and replay r10 on CUDA."""
import argparse
import csv
import gzip
import json
from pathlib import Path

import numpy as np
import torch

DT = .02
RUN_IDS = ("232303", "232901", "232958")


def series(folder, name, columns):
    with gzip.open(folder / (name + ".csv.gz"), "rt") as stream:
        return np.array([[float(row[k]) for k in ["t_host", *columns]]
                         for row in csv.DictReader(stream) if all(row[k] for k in columns)])


def load(run):
    folder = run / "converted/signals"
    events = [json.loads(s) for s in (run / "converted/events.jsonl").read_text().splitlines()]
    steps = [e for e in events if e.get("event") == "float_step"]
    start = steps[0]["t"]
    time = start + np.arange(0, steps[-1]["t"] + steps[-1]["seconds"] - start, DT)
    cmd, obs = [], []
    for u in range(1, 4):
        fields = ["wheel_body_rpm", "steer_body_deg"]
        c = series(folder, f"u{u}_cmd", fields)
        y = series(folder, f"u{u}_state", fields)
        cmd.extend(c[np.maximum(0, np.searchsorted(c[:, 0], time, side="right") - 1), 1:].T)
        obs.extend(np.interp(time, y[:, 0], y[:, i]) for i in (1, 2))
    pose = series(folder, "odom_pose", ["x_mm", "y_mm", "yaw_deg"])
    xy = np.column_stack([np.interp(time, pose[:, 0], pose[:, i]) for i in (1, 2)])
    yaw = np.deg2rad(np.interp(time[0], pose[:, 0], pose[:, 3]))
    xy = (xy - xy[0]) @ np.array([[np.cos(yaw), -np.sin(yaw)], [np.sin(yaw), np.cos(yaw)]])
    legs = [(np.searchsorted(time, e["t"]), np.searchsorted(time, e["t"] + e["seconds"] + .5)-1)
            for e in steps if e["kind"] == "drive"]
    return np.array(cmd), np.array(obs), xy, legs, time - start


def simulate(runs):
    # The discrete impulse response is the difference of two step-response samples.
    device = torch.device("cuda")
    params = torch.cartesian_prod(torch.linspace(4, 80, 20), torch.linspace(.2, .95, 11),
                                  torch.arange(0, 6) * DT).to(device)
    freq, damping, delay = params.T[:, :, None]
    t = (torch.arange(200, device=device) * DT - delay).clamp_min(0)
    phase = (1 - damping.square()).sqrt()
    step = 1 - torch.exp(-damping * freq * t) * (
        torch.cos(freq * phase * t) + damping / phase * torch.sin(freq * phase * t))
    impulse = torch.diff(step, prepend=torch.zeros_like(step[:, :1]))
    pred, scores = [], []
    for cmd, obs, _, _, _ in runs:
        x = torch.as_tensor(cmd, dtype=torch.float32, device=device)
        y = torch.as_tensor(obs, dtype=torch.float32, device=device)
        n = 1 << (x.shape[1] + impulse.shape[1] - 1).bit_length()
        h = torch.fft.rfft(impulse, n=n)
        filtered = torch.fft.irfft(torch.fft.rfft(x-x[:, :1], n=n)[None] * h[:, None], n=n)[..., :x.shape[1]]
        pred.append(filtered + x[:, :1])
        scores.append((pred[-1] - y).square().mean(dim=-1))
    index = (scores[0] + scores[1]).argmin(dim=0)
    channels = torch.arange(6, device=device)
    return [p[index, channels].cpu().numpy() for p in pred], params[index].cpu().tolist()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cad", type=Path, help="Overlay the separate chassis-only PhysX replay")
    args = parser.parse_args()
    folders = [next(args.runs.glob(f"*-{stamp}-grounded-*")) for stamp in RUN_IDS]
    runs = [load(path) for path in folders]
    pred, params = simulate(runs)
    # Use training-leg displacements to calibrate the map from integrated wheel
    # speed to F405-frame travel. Both directions share each XY coefficient.
    integrals, targets = [], []
    for p, (_, _, xy, legs, _) in zip(pred[:2], runs[:2]):
        for i, j in legs:
            integrals.append(np.trapezoid(p[::2, i:j+1].mean(axis=0), dx=DT))
            targets.append(xy[j] - xy[i])
    gain = np.linalg.lstsq(np.array(integrals)[:, None], targets, rcond=None)[0][0]
    p = pred[2]
    cmd, obs, xy, legs, time = runs[2]
    from scipy.integrate import cumulative_trapezoid
    distance = cumulative_trapezoid(p[::2].mean(axis=0), dx=DT, initial=0)
    sim = distance[:, None] * gain
    metrics = dict(device=torch.cuda.get_device_name(), fit=[p.name for p in folders[:2]],
                   validation=folders[2].name, parameters=params, xy_gain=gain.tolist(),
                   rmse=np.sqrt(np.mean((p-obs)**2,axis=1)).tolist(),
                   legs=[dict(real=(xy[j]-xy[i]).tolist(), sim=(sim[j]-sim[i]).tolist()) for i,j in legs])
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output/'metrics.json').write_text(json.dumps(metrics,indent=2))
    np.savez_compressed(args.output/'validation.npz', time=time, cmd=cmd, real=obs, sim=p,
                        xy=xy-xy[0], sim_xy=sim)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes=plt.subplots(4,1,sharex=True,figsize=(10,8),layout="constrained")
    for ax, actual, estimate, ylabel in zip(axes, [obs[2],obs[3],xy[:,0]-xy[0,0],xy[:,1]-xy[0,1]],
                                            [p[2],p[3],sim[:,0],sim[:,1]],
                                            ["ID2 wheel (rpm)","ID2 steer (deg)","Start-frame X (mm)","Start-frame Y (mm)"]):
        ax.plot(time,actual,label="Measured",color="#326b85")
        ax.plot(time,estimate,label="Fitted response",color="#cc641f",ls="--")
        ax.set_ylabel(ylabel)
        ax.grid(alpha=.25)
    if args.cad:
        cad = np.load(args.cad)["trace"]
        cad_time = cad[:, 0]-cad[0, 0]
        for ax, y in zip(axes, (cad[:, 9], cad[:, 7], 1000*(cad[:, 1]-cad[0, 1]),
                                1000*(cad[:, 2]-cad[0, 2]))):
            ax.plot(cad_time, y, label="CAD PhysX", color="#47854c", lw=.9)
    axes[0].legend(); axes[-1].set_xlabel("Time from profile start (s)")
    fig.suptitle("Grounded chassis / r10 held out / 20 rpm")
    fig.savefig(args.output/'ground-r10.png',dpi=150)
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
