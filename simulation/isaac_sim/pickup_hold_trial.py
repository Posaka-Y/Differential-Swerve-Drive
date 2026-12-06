"""Isolate high-Z θ/R compensation during a PhysX stop over a fixed XY reference."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path

import numpy as np

from drive import DEFAULT_LIBRARY, DEFAULT_URDF, LOWERED_LIDAR_ASSET, open_bench, start_app
from keyboard_arm import KeyboardArm
from keyboard_drive import KEYBOARD_BENCH_SETTINGS, ParallelSteering
from pickup_braking_trials import base_transform
from upper_motion import LINKS

DEFAULT_SPEEDS = (.05, .4)
PASS_PEAK_ERROR_MM = 5.0


def passes(row):
    """Compensated run whose horizontal error stays within 5 mm over all 1800 braking ticks."""
    return bool(row['compensation']) and row['peak_error_mm'] <= PASS_PEAK_ERROR_MM


def summarize(rows):
    """Speed boundary over compensated rows, ordered by commanded speed."""
    results = sorted((row['speed_command_m_s'], passes(row)) for row in rows if row['compensation'])
    max_passing = None
    for speed, ok in results:
        if not ok:
            break
        max_passing = speed
    flags = [ok for _, ok in results]
    non_monotonic = any(not a and b for i, a in enumerate(flags) for b in flags[i+1:])
    return dict(criterion=f'compensation and peak_error_mm <= {PASS_PEAK_ERROR_MM} over 1800 ticks',
                max_passing_speed_mps=max_passing, non_monotonic=non_monotonic, rows=rows)


def target_xy(arm, q, base, offset):
    frame = base @ arm.body.world(q)[LINKS[-2]]
    return (frame[:3, 3] + frame[:3, :3] @ offset)[:2]


def compensate(arm, base, reference, offset, planner):
    q = arm.position()
    start = np.clip(q, arm.limits[:, 0], arm.limits[:, 1])
    if np.max(np.abs(start-q)) > .0001:
        raise RuntimeError('measured joint outside limits')
    at = target_xy(arm, start, base, offset)
    axes = [0, 2]
    derivatives = []
    for axis in axes:
        shifted = start.copy()
        shifted[axis] += .0001
        derivatives.append((target_xy(arm, shifted, base, offset)-at)/.0001)
    delta = np.linalg.solve(np.column_stack(derivatives), reference-at)
    goal = arm.target.copy()
    # Bound the change to the previous command over one 100 Hz update.
    rate_step = arm.speed[axes]*.01
    goal[axes] += np.clip(start[axes]+delta-goal[axes], -rate_step, rate_step)
    goal = np.clip(goal, arm.limits[:, 0], arm.limits[:, 1])
    if not planner.clear(start, goal, []):
        raise RuntimeError('C core rejected arm segment')
    arm.target[:] = goal
    arm.apply_target()


def trial(speed, enabled, library):
    from camp_deposit_bench import CATCHER_BALL
    from plan_arm_tip import Planner

    arm = KeyboardArm(DEFAULT_URDF, LOWERED_LIDAR_ASSET)
    # Offset from the direction of travel to exercise both yaw and radial slide.
    arm.home = np.array([math.radians(-245), .195, .16, 0.])
    planner = Planner(library)
    with (open_bench(LOWERED_LIDAR_ASSET, DEFAULT_LIBRARY, arm=arm, friction=.45, floor_size=8.,
                     **(KEYBOARD_BENCH_SETTINGS | {'physics_dt': .001})) as bench,
          closing(ParallelSteering(bench, 1200)) as driver):
        art = bench.articulation
        link_id = art.shared_metatype.link_names.index(LINKS[-2])
        from scipy.spatial.transform import Rotation

        def measured_xy():
            pose = art.get_link_transforms()[0,link_id]
            return (pose[:3] + Rotation.from_quat(pose[3:]).apply(CATCHER_BALL))[:2]

        for _ in range(2200):
            driver.step((speed, 0., 0.))
        reference = measured_xy()
        errors = []
        speeds = []
        previous = reference
        command_at_start = arm.target.copy()
        excursion = np.zeros(2)
        for tick in range(1800):
            if enabled and tick % 10 == 0:
                compensate(arm, base_transform(art), reference, CATCHER_BALL, planner)
            driver.step((0., 0., 0.))
            xy = measured_xy()
            errors.append(float(np.linalg.norm(xy-reference)))
            if (tick+1) % 10 == 0:
                speeds.append(float(np.linalg.norm(xy-previous)/.01))
                previous = xy
            excursion = np.maximum(excursion,np.abs((arm.target-command_at_start)[[0,2]]))
        return dict(speed_command_m_s=speed, compensation=enabled,
                    peak_error_mm=1000*max(errors), final_error_mm=1000*errors[-1],
                    peak_relative_speed_m_s=max(speeds), within_5mm_last_100ms=max(errors[-100:])<=.005,
                    theta_command_excursion_deg=float(np.degrees(excursion[0])),
                    r_command_excursion_mm=float(1000*excursion[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--speeds', type=float, nargs='+', default=list(DEFAULT_SPEEDS),
                        help='commanded speeds in m/s (default: 0.05 0.4)')
    args = parser.parse_args()
    app = start_app()
    status = 1
    try:
        rows = []
        for speed in args.speeds:
            for active in (False, True):
                rows.append(trial(speed,active,args.library))
                print(rows[-1],flush=True)
        args.output.write_text(json.dumps(summarize(rows),indent=2)+'\n')
        status = 0
    except Exception:
        import traceback
        traceback.print_exc()
        raise
    finally:
        app.close(exit_code=status)


if __name__ == '__main__':
    main()
