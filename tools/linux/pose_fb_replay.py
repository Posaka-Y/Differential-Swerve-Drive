"""Replay a recorded float-profile run through PoseFeedback in shadow mode.

Shows what the feedback would have seen and commanded on a run that was
driven without it (manual.jsonl from canable_rc --float-profile):

  python3 tools/linux/pose_fb_replay.py RUN/manual.jsonl [--plan RUN/plan.json]

Per drive/spin step: plan-frame pose at the step end, cross-track error,
body yaw error to the session heading, and remaining distance to the planned
waypoint versus the plain profile's step-origin distance.
"""
import argparse
import json
import math
from types import SimpleNamespace

from float_profile import validate
from pose_feedback import PoseFeedback
import logio


def read(path):
    poses, steps, plan_steps = [], {}, None
    with logio.open_text(path) as f:
        for line in f:
            r = json.loads(line)
            if 'odom_rec' in r and r['odom_rec'].get('id') == '0x304':
                v = r['odom_rec']['value']
                poses.append((r['odom_rec']['received_monotonic_s'],
                              SimpleNamespace(x_mm=v['x_mm'], y_mm=v['y_mm'], yaw_deg=v['yaw_deg'],
                                              validity=v['validity'], vx_mps=v['vx_mps'], vy_mps=v['vy_mps'])))
            elif r.get('event') == 'float_step':
                steps[r['index']] = r['t']
            elif r.get('event') == 'float_profile':
                plan_steps = r['steps']
    return poses, steps, plan_steps


def replay(path, config=None):
    poses, starts, steps = read(path)
    fb = PoseFeedback(steps, dict(config or {}, mode='shadow'))
    order = sorted(starts)
    bounds = [(i, starts[i], starts[order[k + 1]] if k + 1 < len(order) else math.inf) for k, i in enumerate(order)]

    def at(t):
        return min(poses, key=lambda p: abs(p[0] - t))[1]

    rows = []
    fb.start(at(bounds[0][1]))
    for index, t0, t1 in bounds:
        step = steps[index]
        origin = at(t0)
        fb.begin_step(step, origin)
        last = {}
        for t, pose in poses:
            if t0 <= t < t1 and step['kind'] == 'drive':
                remaining = None
                if 'target_distance_m' in step:
                    remaining = step['target_distance_m'] - math.hypot(pose.x_mm - origin.x_mm,
                                                                        pose.y_mm - origin.y_mm) / 1000
                fb.drive(step, pose, remaining)
                last = dict(fb.last)
        end = at(min(t1, poses[-1][0]))
        if step['kind'] in ('drive', 'spin'):
            x, y, yaw = fb._local(end)
            rows.append(dict(step=index, kind=step['kind'], rpm=step['rpm'], deg=step['deg'],
                             end_mm_deg=[round(x * 1000, 1), round(y * 1000, 1), round(yaw, 3)],
                             plan_yaw_deg=round(fb.plan[2], 3), **last))
        fb.end_step(step, end)
    return rows


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('manual_jsonl')
    p.add_argument('--plan', help='plan JSON whose "pose_feedback" gains to use')
    a = p.parse_args()
    config = {}
    if a.plan:
        with open(a.plan) as f:
            config = json.load(f).get('pose_feedback') or {}
    for row in replay(a.manual_jsonl, config):
        print(json.dumps(row))


if __name__ == '__main__':
    main()
