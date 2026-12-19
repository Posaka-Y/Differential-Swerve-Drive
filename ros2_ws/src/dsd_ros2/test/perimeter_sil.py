"""CPU-only V3 closed loop with real ROS callbacks and rolling synthetic scans."""
import argparse
import ctypes as ct
import json
import math
from types import SimpleNamespace

import numpy as np
import rclpy
from nav_msgs.msg import Odometry
from rclpy.parameter import Parameter
from rclpy.time import Time
from sensor_msgs.msg import LaserScan
from std_msgs.msg import String
from dsd_ros2 import rotation
from dsd_ros2.localization_node import Localization
from dsd_ros2.planner_node import Planner
from tools.constants.robot_constants import ODOMETRY
from tools.localization.benchmark_perimeter import BEAMS, SIZE, SPAN
from tools.link import dsd_link as link


START = np.array([2.25, 0., 0.])
MOUNT = ODOMETRY["lidar_link"]["xyz_m"][0]
GAINS = [(2., 2.5), (4.5, 3.5)]
MAP = "output/sim-review/outer-frame-20261213/map.json"
SCENARIOS = ["distance", "direction", "step", "yaw", "box", "person", "occlude",
             "early", "late", "drop", "lag120", "friction", "inertia", "cap", "blackout"]


def bind(path):
    lib = ct.CDLL(path)
    ptr = ct.c_void_p
    lib.plant_new.argtypes = [ct.c_float] * 6
    lib.plant_new.restype = ptr
    lib.plant_free.argtypes = [ptr]
    lib.plant_chunk.argtypes = [ptr, ct.c_uint64, ct.c_char_p, ct.c_uint]
    lib.plant_tick.argtypes = [ptr, ct.c_int, ptr, ptr]
    lib.plant_reference.argtypes = [ptr, ct.c_int, ptr]
    return lib


def scan(history, end, case, rng):
    # Sample each beam at its physical capture time, then perturb only the timestamp.
    t = end - 1000 * SPAN + np.linspace(0, 1000 * SPAN, len(BEAMS))
    x, y, yaw = (np.interp(t, np.arange(end-19, end+1), c) for c in history[end-19:end+1].T)
    laser = START[:2, None] + [x + MOUNT*np.cos(yaw), y + MOUNT*np.sin(yaw)]
    rays = np.array([np.cos(yaw-BEAMS), np.sin(yaw-BEAMS)])
    with np.errstate(divide="ignore"):
        d = (np.copysign(.5*SIZE[:, None], rays)-laser)/rays
        ranges = d.min(axis=0)
        if end > 700:
            if case == "timber":
                lo = (np.array([[2.95], [-.5]]) - laser) / rays
                hi = (np.array([[3.04], [.5]]) - laser) / rays
            if case == "box":
                lo = (np.array([[2.8], [.2]]) - laser) / rays
                hi = (np.array([[3.2], [.6]]) - laser) / rays
            if case in ("timber", "box"):
                near, far = np.minimum(lo, hi).max(0), np.maximum(lo, hi).min(0)
                ranges = np.where((near > 0) & (near <= far), np.minimum(ranges, near), ranges)
            if case in ("person", "ball"):
                radius = .16 if case == "person" else .075
                y = .5*math.sin(end*.002) if case == "person" else .25
                rel = np.array([[3.], [y]]) - laser
                proj = (rel*rays).sum(0)
                sq = radius**2 - (rel*rel).sum(0) + proj**2
                near = proj - np.sqrt(np.maximum(0., sq))
                ranges = np.where((sq >= 0) & (near > 0), np.minimum(ranges, near), ranges)
            if case == "occlude":
                ranges[abs(BEAMS) < 1.3] = np.inf
            if case == "bias":
                ranges *= 1.01
    ranges += rng.normal(0., .006, len(BEAMS))
    msg = LaserScan(angle_min=float(BEAMS[0]), angle_increment=float(BEAMS[1]-BEAMS[0]),
                    time_increment=SPAN/1080, range_min=.3, range_max=7.)
    msg.ranges.frombytes(ranges.astype(np.float32).tobytes())
    stamp = t[0] + {"early": -15, "late": 15}.get(case, 0)
    msg.header.stamp = Time(nanoseconds=1000000000+int(stamp*1e6)).to_msg()
    msg.header.frame_id = "lidar_link"
    return msg


def params(**kw):
    return [Parameter(k, value=v) for k, v in kw.items()]


def trial(lib, case, mode, gain, seed):
    # Same disturbance and scanner seed within a pair. Hold out an oblique return route.
    rng = np.random.default_rng(seed)
    direction = {101: 90, 202: 115}.get(seed, 75)
    target = np.exp(1j * math.radians(direction))
    on = mode != "odom"
    p = Planner(parameter_overrides=params(control_source="mission", outer_frame_map=MAP if on else ""))
    l = Localization(parameter_overrides=params(outer_frame_map=MAP, init_x=float(START[0]),
                                                 init_y=0., init_yaw=0.))
    plant = lib.plant_new(*gain, 1.3 if case == "friction" else 1.,
                          1.25 if case == "inertia" else 1., 95 if case == "cap" else 1400, direction)
    assert plant
    try:
        return simulate(lib, plant, case, mode, rng, target, p, l)
    finally:
        lib.plant_free(plant)
        p.destroy_node()
        l.destroy_node()


def simulate(lib, plant, case, mode, rng, target, p, l):
    on = mode != "odom"
    sink = lambda fn: SimpleNamespace(publish=fn)
    l.pub = sink(lambda _: None)
    l.pose_pub = sink(p.localization)
    l.status_pub = sink(p.localization_status if p.perimeter else lambda _: None)
    chunks = []
    pending = []
    preroll_us = 30000
    p.chunks = sink(lambda msg: chunks.append(b"".join(msg.data)))
    p.seq = 1  # V3 bridge primes the queue with hold #1.
    p.mission_update(20000, 1000000000, 1, 1, 2)
    base = START[0] if on else 0.
    points = [dict(x=base+q.real, y=q.imag, yaw=0.) for q in (target, 0j)]
    goal = dict(boot_id=1, epoch=1, stamp_ns=1000000001, frame_id="map" if on else "odom",
                waypoints=points, max_v_mps=.8)
    truth = np.zeros((12001, 3))
    lag = {"lag120": 120, "lag360": 360}.get(case, 0)
    prev = od = np.zeros(3)
    distance = outward = peak = peak_yaw = jump = fake = 0.
    result = "timeout"
    est_yaw = 0.
    if on:
        zero = Odometry()
        zero.header.frame_id = "odom"
        zero.pose.pose.orientation.w = 1.
        for k in range(950, 1000, 10):
            zero.header.stamp = Time(nanoseconds=k*1000000).to_msg()
            l.odom(zero)
        initial = scan(truth, 25, "distance", rng)
        initial.header.stamp = Time(nanoseconds=975000000).to_msg()
        l.scan(initial)
    for ms in range(12000):
        now, ns = 30000 + 1000*ms, 1000000000+1000000*ms
        if ms % 10 == 0:
            delta = truth[ms] - prev
            distance += math.hypot(*delta[:2])
            outward += max(0., delta[1])
            prev = truth[ms]
            bias = {"direction": [.03*outward, 0., 0.],
                    "combined": [.012*distance, 0., .0035*distance],
                    "step": [.020*(ms >= 1750), 0., 0.],
                    "yaw": [0., 0., .007*distance]}.get(case, [.018*distance, 0., 0.])
            od = prev + bias
            msg = Odometry()
            msg.header.frame_id = "odom"
            msg.header.stamp = Time(nanoseconds=ns).to_msg()
            msg.pose.pose.orientation = rotation(od[2])
            msg.pose.pose.position.x, msg.pose.pose.position.y = od[:2]
            p.odom(msg)
            if on:
                l.odom(msg)
                est = l.core.estimate(ns * 1e-9).map_T_base
                est_yaw = est.yaw
                fake = max(fake, math.hypot(est.x-START[0]-prev[0], est.y-prev[1]))
            if ms == 0:
                p.plan_goal(String(data=json.dumps(goal)))
            p.mission_update(now, ns, 1, 1, 3)
            if p.plan is None:
                result = "refused" if not ms else "lost"
                break
            if chunks:
                raw = chunks.pop()
                if not lib.plant_chunk(plant, now-preroll_us, raw, len(raw)):
                    result = "queue"
                    break
                if p.window:
                    t0 = p.window.start
                    q = p.window.pivot
                    off, a = p.window.at(t0+.02)
                    jump = max(jump, abs(off+q*np.exp(1j*a)-p.window.anchor))
            ref = p.plan.sample((now-p.start_us)*1e-6)
            peak = max(peak, abs(complex(*prev[:2]) - (ref.position-base)))
            peak_yaw = max(peak_yaw, abs(prev[2]))
            if now >= p.start_us + 1e6*(p.plan.duration+2.):
                result = "done"
                break
        if not lib.plant_tick(plant, ms, od.ctypes.data, truth[ms+1].ctypes.data):
            result = "drive"
            break
        if on and ms % 25 == 24:
            end = ms+1
            missing = ((case == "drop" and end >= 700 and rng.random() < .60)
                       or (case == "blackout" and 700 <= end < 3700))
            if not missing:
                pending.append((end + lag, scan(truth, end, case, rng)))
        while pending and pending[0][0] <= ms+1:
            l.scan(pending.pop(0)[1])
    # Signed yaw closure = scan error + handoff lag + actual Central residual.
    ref = np.full(4, np.nan)
    if result == "done":
        assert lib.plant_reference(plant, ms, ref.ctypes.data)
    residual = od[2] - ref[2]
    est_yaw = est_yaw if on else od[2]
    terms = np.degrees([prev[2]-est_yaw, est_yaw-residual, residual])
    return [result, ms, *np.round([math.hypot(*prev[:2])*1000, math.degrees(abs(prev[2])),
                                    peak*1000, math.degrees(peak_yaw), jump*1000, fake*1000,
                                    *terms, np.linalg.norm(od[:2]-ref[:2])*1000, ref[3]*1000], 4)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lib")
    parser.add_argument("cases", nargs="*", help="Default sweep or combined, timber, ball, bias, lag360")
    parser.add_argument("--seeds", nargs="+", type=int, default=[101, 202])
    parser.add_argument("--modes", nargs="+", choices=["odom", "line"], default=["odom", "line"])
    args = parser.parse_args()
    lib = bind(args.lib)
    rclpy.init(args=[])
    try:
        for seed in args.seeds:
            for gain in GAINS:
                for name in args.cases or SCENARIOS:
                    for mode in args.modes:
                        print(seed, gain[0], name, mode, *trial(lib, name, mode, gain, seed), flush=True)
    finally:
        rclpy.shutdown()
