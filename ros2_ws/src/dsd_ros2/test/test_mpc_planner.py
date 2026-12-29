"""Offline MPC checks and optional Jazzy lockstep comparison."""

import math
import os
import shlex
import statistics
import subprocess
import tempfile
import time
import unittest
from importlib.util import find_spec
from pathlib import Path

from dsd_ros2 import mpc_planner as mp
from dsd_ros2.mpc_planner import (
    CircleObstacle,
    DifferentialSwerveMpc,
    FieldBounds,
    MovingTargetReference,
    MpcConfig,
    MpcPlannerAdapter,
    MpcState,
    evaluate_differential_l1,
)
from dsd_ros2.trajectory import DURATION, sample


def instrument(directory):
    # Re-link the host build in a temporary directory. Observe coordinator
    # output without changing the bridge, plant, protocol or firmware.
    root = Path(__file__).resolve().parents[4] / "central_firmware"
    build = root / "build/host/sil"
    cmd = shlex.split((build / "CMakeFiles/sil_bridge_cli.dir/link.txt").read_text())
    symbol = next(
        row.split()[-1]
        for row in subprocess.check_output(
            ["nm", str(build.parent / "libdifferential_swerve_central_core.a")],
            text=True,
        ).splitlines()
        if " T " in row and "coordinate_twist" in row
    )
    exe = directory / "probe"
    cmd[cmd.index("-o") + 1] = str(exe)
    source = directory / "probe.cpp"
    source.write_text(
        r"""
#include "control/swerve_coordinator.h"
#include <cstdio>
using namespace dsd::central;
#define ARGS const CoordinatorConfig& c,const Twist2d& t,const TwistDerivative2d& d,const ModuleFeedback* f,CoordinatorState* s,CoordinatorOutput* o
extern "C" bool __real_SYMBOL(ARGS);
extern "C" bool __wrap_SYMBOL(ARGS){
 bool ok=__real_SYMBOL(c,t,d,f,s,o);
 static FILE* log=fopen("LOGPATH","w");
 if(ok){fprintf(log,"%.9g\n",o->common_scale); fflush(log);}
 return ok;
}
""".replace("SYMBOL", symbol).replace("LOGPATH", str(directory / "scale"))
    )
    subprocess.run(
        cmd + ["-I" + str(root / "include"), str(source), "-Wl,--wrap=" + symbol],
        cwd=build,
        check=True,
    )
    return str(exe)


@unittest.skipUnless(find_spec("rclpy"), "requires ROS 2 Jazzy")
class Lockstep(unittest.TestCase):
    def test_routes(self):
        os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"
        with tempfile.TemporaryDirectory() as tmp:
            path = instrument(Path(tmp))
            for route in ("figure8", "axis_cycle"):
                results = []
                for mode in ("feedforward", "mpc"):
                    results.append(self.run_route(route, mode, path, tmp))
                if route == "figure8":
                    self.assertLess(results[1], 10)
                self.assertLessEqual(results[1], results[0] + 0.2)

    def run_route(self, route, mode, path, tmp):
        import rclpy
        from dsd_ros2 import octets
        from dsd_ros2.central_bridge_node import CentralBridge
        from dsd_ros2.planner_node import Planner
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.parameter import Parameter
        from std_msgs.msg import ByteMultiArray, UInt8MultiArray

        from tools.link import dsd_link as link

        rclpy.init(domain_id=97)
        ex = SingleThreadedExecutor()
        bridge = CentralBridge(
            parameter_overrides=[
                Parameter("stepped", value=True),
                Parameter("sil_path", value=path),
            ]
        )
        planner = Planner(
            parameter_overrides=[
                Parameter("route", value=route),
                Parameter("planner_mode", value=mode),
            ]
        )
        try:
            ex.add_node(bridge)
            ex.add_node(planner)
            pad = planner.create_publisher(ByteMultiArray, "/cmd/teleop_input", 1)

            def until(done):
                deadline = time.monotonic() + 2
                while not done():
                    if time.monotonic() > deadline:
                        self.fail(f"DDS timeout {planner.last_us} {planner.seq}")
                    ex.spin_once(timeout_sec=0.002)

            until(
                lambda: all(
                    p.get_subscription_count()
                    for p in (
                        pad,
                        planner.mode,
                        planner.chunks,
                        bridge.state,
                        bridge.odom,
                    )
                )
            )

            def command(pub, msg):
                before = bridge.seq
                pub.publish(msg)
                until(lambda: bridge.seq != before)

            errors = []
            for i in range(int(DURATION[route] * 100) + 16):
                if i % 2 == 0:
                    command(
                        pad,
                        octets(
                            link.LAYOUT[link.TELEOP_INPUT].pack(
                                i + 1,
                                0,
                                link.CONNECTED | link.R1 | link.NEUTRAL,
                                0,
                                0,
                                0,
                            )
                        ),
                    )
                if i == 4:
                    command(planner.mode, UInt8MultiArray(data=[link.ARM]))
                old, expected = planner.seq, bridge.seq + 1
                stamp = getattr(planner, "pose_ns", None)
                bridge.synchronize()
                until(
                    lambda i=i, stamp=stamp: (
                        planner.last_us == (i + 1) * 10000
                        and getattr(planner, "pose_ns", None) != stamp
                    )
                )
                if old != planner.seq:
                    until(
                        lambda expected=expected: (
                            bridge.seq == expected + 1 + (planner.seq == 3)
                        )
                    )
                if planner.start_us:
                    t = (planner.last_us - planner.start_us) * 1e-6
                    if 0 <= t <= DURATION[route]:
                        errors.append(1000 * abs(planner.pose[0] - sample(route, t)[0]))
            self.assertEqual(len(errors), int(DURATION[route] * 100) + 1)
            rms = math.sqrt(statistics.mean(e * e for e in errors))
            scale = min(map(float, (Path(tmp) / "scale").read_text().split()))
            count = planner.mpc_stats.fallback_count if planner.mpc else 0
            print(route, mode, rms, max(errors), scale, count, flush=True)

            self.assertEqual(count, 0)
            self.assertGreaterEqual(scale, 0.999)
            return rms
        finally:
            ex.shutdown()
            planner.destroy_node()
            bridge.destroy_node()
            rclpy.try_shutdown()

    def test_mission(self):
        import json

        import rclpy
        from dsd_ros2.planner_node import Planner
        from nav_msgs.msg import Odometry
        from rclpy.parameter import Parameter
        from std_msgs.msg import String

        rclpy.init()
        self.addCleanup(rclpy.try_shutdown)
        node = Planner(
            parameter_overrides=[
                Parameter("planner_mode", value="mpc"),
                Parameter("control_source", value="mission"),
            ]
        )
        self.addCleanup(node.destroy_node)
        odom = Odometry()
        odom.header.frame_id = "odom"
        odom.pose.pose.orientation.w = 1.0
        node.odom(odom)
        node.mission_update(10000, 0, 1, 2, 2)
        node.circles(String(data='[{"x":4,"y":4,"radius":0.1}]'))
        self.assertEqual(len(node.obstacles), 1)
        for i, spec in enumerate(
            ({"route": "straight"}, {"waypoints": [{"x": 1.0, "y": 1.0, "yaw": 0.5}]})
        ):
            node.plan_goal(
                String(
                    data=json.dumps(
                        dict(
                            frame_id="odom", boot_id=1, epoch=2, stamp_ns=i + 1, **spec
                        )
                    )
                )
            )
            self.assertFalse(node.mpc.history)
            node.mission_update(20000 + i * 20000, i + 1, 1, 2, 3)
            self.assertTrue(node.mpc.history)
            self.assertFalse(node.mpc_stats.fallback)
        node.cancel()
        self.assertFalse(node.mpc.history)


class Core(unittest.TestCase):
    def test_optimum(self):
        cfg = MpcConfig(horizon=10)
        refs = [MpcState(x=0.0005, y=-0.001, yaw=0.0002)] * 11
        sol = DifferentialSwerveMpc(cfg).solve(MpcState(), refs)

        # At the free optimum the augmented primal pass must also be a
        # fixed point with zero scaled dual and consensus copies z=(x,u).
        z = [
            (cfg.rho, x.vector(), cfg.rho_u, u)
            for x, u in zip(sol.states[1:], sol.inputs)
        ]
        _, repeated = mp._lqr(
            [0.0] * 9,
            [x.vector() for x in refs],
            [[0.0] * 3] * 10,
            DifferentialSwerveMpc(cfg).cache,
            z,
            [[0.0] * 12] * 10,
        )
        for u, v in zip(sol.inputs, repeated):
            for a, b in zip(u, v):
                self.assertAlmostEqual(a, b, places=10)

        def cost(us):
            total = 0.0
            x = [0.0] * 9
            for j, r in zip(us, refs[1:]):
                x = mp._advance(x, j)
                total += sum(
                    q * (v - w) ** 2
                    for v, w, q in zip(
                        x, r.vector(), (mp.Q[0],) * 3 + (mp.Q[1],) * 3 + (mp.Q[2],) * 3
                    )
                ) + mp.R * sum(t * t for t in j)
            return total

        self.assertFalse(sol.diagnostics.fallback)
        for j in sol.inputs:
            for i in range(3):
                j[i] += 0.0001
                plus = cost(sol.inputs)
                j[i] -= 0.0002
                minus = cost(sol.inputs)
                j[i] += 0.0001
                self.assertLess(abs(plus - minus) / 0.0002, 1e-8)

    def test_diamond_spin(self):
        cfg = MpcConfig()
        refs = [
            MpcState(x=3 * 0.02 * k, vx=3)
            if k < 8
            else MpcState(x=3 * 0.02 * k, vx=5, vy=2, omega=4, ay=6)
            for k in range(21)
        ]
        self.assertGreater(
            evaluate_differential_l1(5, 2, 4, 0, 6, 0, 0, cfg).max_ratio, 1.2
        )
        sol = DifferentialSwerveMpc(cfg).solve(refs[0], refs)
        self.assertGreater(sol.diagnostics.iterations, 0)
        self.assertGreater(abs(sol.states[6].vy) + abs(sol.states[6].omega), 0.01)
        for x in sol.states:
            budget = evaluate_differential_l1(*x.vector()[3:], x.yaw, cfg)
            self.assertLessEqual(max(budget.motor_rpm), mp.LIMIT)
            self.assertLessEqual(math.hypot(x.vx, x.vy), cfg.v_max)

    def test_friction_and_jerk(self):
        cfg = MpcConfig(a_max=2, j_max=12, alpha_max=3, alpha_dot_max=14)
        sol = DifferentialSwerveMpc(cfg).solve(MpcState(), [MpcState(2, 3, 1)] * 21)
        self.assertGreater(sol.states[-1].x, 0)
        for x, y, j in zip(sol.states, sol.states[1:], sol.inputs):
            self.assertLessEqual(math.hypot(y.ax, y.ay), 2.000001)
            self.assertLessEqual(abs(y.alpha), 3.000001)
            self.assertLessEqual(max(map(abs, j[:2])), 12)
            self.assertLessEqual(abs(j[2]), 14)
            for a, b in zip(mp._advance(x.vector(), j), y.vector()):
                self.assertAlmostEqual(a, b)

    def test_alignment(self):
        refs = [MpcState(x=k * 0.02, vx=1) for k in range(21)]

        def solve(steer):
            return DifferentialSwerveMpc().solve(
                MpcState(), refs, measured_steer_rad=steer
            )

        aligned = solve([math.pi / 2] * 3)
        self.assertGreater(aligned.states[1].vx, 0)
        self.assertLess(aligned.states[1].vx, solve(None).states[1].vx)
        self.assertTrue(
            all(math.isfinite(v) for x in aligned.states for v in x.vector())
        )
        self.assertEqual(evaluate_differential_l1(0, 0, 0, 1, 1, 1, 0).max_ratio, 0)

    def test_obstacle(self):
        solver = DifferentialSwerveMpc(MpcConfig(robot_radius=0.04))
        x = MpcState(vx=0.8)
        clearance = 1
        for k in range(175):
            refs = [
                MpcState(x=min(2, 0.016 * i), vx=0.8 if i < 125 else 0.0)
                for i in range(k, k + 21)
            ]
            sol = solver.solve(
                x,
                refs,
                obstacles=[CircleObstacle(1, 0, 0.16)],
                field_bounds=FieldBounds(-0.1, 2.2, -0.35, 0.35),
            )
            x = sol.states[1]
            self.assertTrue(-0.1 <= x.x <= 2.2 and abs(x.y) <= 0.35)
            clearance = min(clearance, math.hypot(x.x - 1, x.y) - 0.2)
        self.assertGreater(clearance, 0)
        self.assertLess(math.hypot(x.x - 2, x.y), 0.01)

    def test_intercept(self):
        target = MovingTargetReference(0.45 + 0.1j, 0.3 - 0.1j, 0.12j)
        adapter = MpcPlannerAdapter()
        x = MpcState()
        for i in range(100):
            t = i * 20000
            adapter.chunk(target, i, 1, t + 40000, 0, 0j, 0.0, x)
            x = adapter.history[t + 20000]
        self.assertLess(abs(complex(x.x, x.y) - target.sample(2).position), 0.001)
        self.assertLess(abs(complex(x.vx, x.vy) - target.velocity), 0.001)

    def test_recovery(self):
        solver = DifferentialSwerveMpc()
        x = MpcState(1, 0, 0, 4.3)
        for _ in range(170):
            sol = solver.solve(x, [MpcState()] * 21)
            self.assertEqual(sol.states[0], x)
            self.assertFalse(sol.diagnostics.fallback)
            x = sol.states[1]
        self.assertLess(max(map(abs, x.vector())), 0.01)
        bad = solver.solve(MpcState(vx=math.nan), [MpcState()] * 21)
        self.assertEqual(bad.diagnostics.fallback_count, 1)
        self.assertEqual(bad.states[-1], MpcState())

    def test_speed(self):
        adapter = MpcPlannerAdapter()
        times = []
        for i in range(201):
            p, v = sample("figure8", i * 0.02)
            x = MpcState(p.real, p.imag, 0, v.real, v.imag)
            start = time.perf_counter()
            adapter.chunk("figure8", i, 1, 40000 + i * 20000, 0, 0j, 0.0, x)
            if i:
                times.append(1000 * (time.perf_counter() - start))
        self.assertEqual(adapter.stats.fallback_count, 0)
        mean, p95 = statistics.mean(times), sorted(times)[189]
        print("200 warm ticks mean/p95/max ms", mean, p95, max(times))
        self.assertLess(mean, 5)
        self.assertLess(p95, 10)

    def test_wire_and_anchor(self):
        from dsd_ros2.trajectory import WaypointTrajectory

        from tools.link import dsd_link as link

        adapter = MpcPlannerAdapter()
        route = WaypointTrajectory([(0.0, 0.0, 0.0), (1.0, 0.0, 1.0)])
        payload = adapter.chunk(route, 7, 9, 40000, 0, 0j, 0.0, MpcState())
        self.assertEqual(link.CHUNK.unpack_from(payload), (7, 9, 40000, 3))
        for k in range(3):
            segment = link.SEGMENT.unpack_from(
                payload, link.CHUNK.size + k * link.SEGMENT.size
            )
            left = adapter.history[40000 + k * 20000]
            right = adapter.history[60000 + k * 20000]
            self.assertEqual(segment[0], 20000)
            self.assertAlmostEqual(segment[3] + 0.02 * segment[4], right.ax, places=6)
            self.assertAlmostEqual(
                left.omega + 0.02 * segment[-1], right.omega, places=6
            )
        scheduled = adapter.history[60000]
        self.assertEqual(adapter._anchor(60000, MpcState()), scheduled)
        self.assertGreater(adapter._anchor(60000, MpcState(x=0.5)).x - scheduled.x, 0.3)
        adapter.chunk(route, 8, 9, 60000, 0, 0j, 0.0, MpcState(vx=math.inf))
        self.assertEqual(adapter.stats.fallback_count, 1)
        self.assertFalse(adapter.history)
