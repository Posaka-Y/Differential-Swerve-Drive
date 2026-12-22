"""Deterministic planar closed-loop sensitivity run using the shared follower."""
import argparse
from collections import deque
import json
import math
from pathlib import Path
from types import SimpleNamespace

from path_planner import plan_from_dict
from trajectory_follower import TrajectoryFollower, TrajectoryStop

DT = 1 / 74


def run(spec, a_lat, slowdown):
    trajectory = plan_from_dict(spec)
    follower = TrajectoryFollower(trajectory, {**spec['follower'], 'curve_slowdown': slowdown})
    pose = SimpleNamespace(x_mm=0.0, y_mm=0.0, yaw_deg=0.0, validity=3)
    follower.start(pose)
    delay = deque([(0.0, 0.0)] * 4)  # 54 ms actuation delay.
    vx = vy = 0.0
    trace = []
    reason = ''
    for i in range(math.ceil(trajectory.duration_s / 0.65 + 2.0) * 74):
        t = i * DT
        try:
            ux, uy, _ = follower.update(t, pose)
        except TrajectoryStop as exc:
            reason = str(exc)
            break
        row = follower.last
        trace.append({**row, 'elapsed_s': t, 'x': pose.x_mm / 1000, 'y': pose.y_mm / 1000,
                      's_m': trajectory.sample(row.get('phase_s', t)).s_m})
        if follower.done:
            break
        delay.append((ux, uy))
        ux, uy = delay.popleft()
        ax, ay = (ux - vx) / 0.045, (uy - vy) / 0.045
        speed = math.hypot(vx, vy)
        if speed > 0.02:
            tx, ty = vx / speed, vy / speed
            normal = tx * ay - ty * ax
            clipped = max(-a_lat, min(a_lat, normal))
            ax -= (clipped - normal) * ty
            ay += (clipped - normal) * tx
        vx += DT * ax
        vy += DT * ay
        pose.x_mm += 1000 * DT * vx
        pose.y_mm += 1000 * DT * vy
    return {'completed': follower.done, 'reason': reason, 'trace': trace}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('plan', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    spec = json.loads(args.plan.read_text())['trajectory']
    rows = [
        {'a_lat_mps2': cap, 'curve_slowdown': slowdown, **run(spec, cap, slowdown)}
        for cap in (2.0, 2.4, 2.8, 3.2, 4.4)
        for slowdown in (False, True)
    ]
    args.output.write_text(json.dumps(rows) + '\n')
    for row in rows:
        trace = row['trace']
        print(row['a_lat_mps2'], row['curve_slowdown'], row['completed'],
              round(trace[-1]['elapsed_s'], 2), min(r.get('curve_speed_scale', 1) for r in trace),
              row['reason'])


if __name__ == '__main__':
    main()
