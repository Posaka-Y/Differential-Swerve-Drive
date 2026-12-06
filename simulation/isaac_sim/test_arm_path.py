"""Regression cases for the on-board core, compared with the detailed USD."""
import argparse
import ctypes as ct
from pathlib import Path

import numpy as np
from pxr import Usd
from plan_arm_tip import Planner, Pose, check_reference
from arm_collision import ArmChassisClearance
from keyboard_arm import KeyboardArm, CLEARANCE_M
from upper_motion import DEFAULT_URDF, DEFAULT_ASSET, LINKS


def pose(degrees, z, r, opening):
    return np.array([np.deg2rad(degrees), z, r, opening])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=Path)
    planner = Planner(parser.parse_args().library)
    body = KeyboardArm(DEFAULT_URDF, DEFAULT_ASSET).body
    stage = Usd.Stage.Open(str(DEFAULT_ASSET))
    detail = ArmChassisClearance(stage.GetDefaultPrim(), body)

    def target(q):
        return body.world(q)[LINKS[-1]][:3, 3]

    for start, end, count in [
        (pose(-180, 0, .10, 0), pose(-210, .08, .12, 0), 2),
        (pose(-252, -.04, .278, .06), pose(-357, -.04, .0255, .06), 4),
        (pose(-200, .10, 0, 0), pose(-358.6, .10, .3, 0), 2),
        (pose(-200, .10, 0, 0), pose(-91.4, .10, -.065, 0), 2),
    ]:
        route = planner.plan(start, target(end))
        assert len(route) == count
        check_reference(body, detail, route, target(end))

    high_start = pose(-356.8, .1956, .29945, .03)
    for rejected_theta in (-359.6, -358.61, -91.39, -90.4, -20, 0):
        assert not planner.plan(high_start, target(pose(rejected_theta, .10, .12, .03)))
    # Endpoints straddling the forbidden sector must traverse the continuous
    # negative-angle interval, even when the Cartesian shortcut is shorter.
    route = planner.plan(high_start, target(pose(-92, .1956, .29945, .03)))
    assert len(route) == 2 and route[1][0]-route[0][0] > np.pi
    check_reference(body, detail, route, target(pose(-92, .1956, .29945, .03)))

    axis_limits = ct.c_float * 3
    duration = planner.lib.arm_segment_duration
    duration.argtypes = [Pose, Pose, axis_limits, axis_limits]
    duration.restype = ct.c_float
    sample = planner.lib.arm_segment_sample
    sample.argtypes = [Pose, Pose, ct.c_float, ct.c_float, ct.POINTER(Pose)]
    sample.restype = ct.c_bool
    a, b = map(lambda q: Pose(*q), (start, end))
    speed, accel = axis_limits(.9, .1, .12), axis_limits(2., .4, .5)
    seconds = duration(a, b, speed, accel)
    assert seconds > 0
    samples = []
    for t in np.linspace(0, seconds, 101):
        state = Pose()
        assert sample(a, b, seconds, t, ct.byref(state))
        samples.append(state.array())
    np.testing.assert_array_equal(samples[0], a.array())
    np.testing.assert_array_equal(samples[-1], b.array())
    velocity = np.diff(samples, axis=0)[:, :3] / (seconds / 100)
    assert np.all(np.abs(velocity) <= np.array(speed) + 1e-5)
    assert np.all(np.abs(np.diff(velocity, axis=0)) / (seconds / 100) <= np.array(accel) + 1e-4)
    assert duration(a, a, speed, accel) == 0
    assert not sample(a, b, 0., 0., ct.byref(Pose()))

    blocked = pose(-166, -.094, .003, .060)
    assert detail.segment_blocked(blocked, blocked, CLEARANCE_M)
    assert not planner.lib.arm_segment_clear(Pose(*blocked), Pose(*blocked))
    assert not planner.plan(pose(-166, .09, .003, .06), target(blocked))
    assert not planner.plan(blocked, target(pose(-166, .09, .003, .06)))
    # Catcher crosses the inverted LiDAR partway through radial extension.
    for z, allowed in [(-.156, False), (-.060, True)]:
        start, end = pose(-270, z, .305, 0), pose(-270, z, -.065, 0)
        assert (body.segment(start, end, CLEARANCE_M) is None) == allowed
        assert planner.lib.arm_segment_clear(Pose(*start), Pose(*end)) == allowed
        assert detail.segment_blocked(start, end, CLEARANCE_M) != allowed
        if allowed:
            route = planner.plan(start, target(end))
            assert len(route) == 2
            check_reference(body, detail, route, target(end))
    for xyz in ([0, 0, 5], [np.nan, 0, 0], [1e35, 1e35, 0]):
        assert not planner.plan(pose(-180, 0, .1, 0), xyz)

    rng = np.random.default_rng(405)
    safe = rejected = conservative = 0
    for _ in range(200):
        q = rng.uniform([*body.limits[:, 0], 0], [*body.limits[:, 1], .06])
        clear = planner.lib.arm_segment_clear(Pose(*q), Pose(*q))
        blocked = detail.segment_blocked(q, q, CLEARANCE_M)
        assert not (clear and blocked), q
        safe += int(clear)
        rejected += int(blocked)
        conservative += int(not clear and not blocked)
    print(f"PASS: 5 accepted paths, known R-rail collision, rejected targets. "
          f"200 poses: {safe} accepted, {rejected} mesh-blocked, "
          f"{conservative} rejected only by conservative model / margins.")


if __name__ == "__main__":
    main()
