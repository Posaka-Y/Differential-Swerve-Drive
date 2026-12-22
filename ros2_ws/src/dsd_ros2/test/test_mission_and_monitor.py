"""Phase E offline tests. No hardware, running planner or GPU required."""

import json
import math
import threading
import unittest
from http.client import HTTPConnection
from unittest.mock import Mock

import rclpy
from diagnostic_msgs.msg import DiagnosticArray, DiagnosticStatus, KeyValue
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.parameter import Parameter
from rclpy.time import Time
from std_msgs.msg import String, UInt8MultiArray, UInt64MultiArray
from tools.link import dsd_link as link

from dsd_ros2 import contract_msgs as cm
from dsd_ros2.mission_node import TIMEOUT_NS, MissionNode, MissionStateMachine
from dsd_ros2.monitor_api_node import (
    MAX_AGE_MS,
    MonitorApiNode,
    MonitorStateStore,
    make_server,
)


def ball(track_id, x, y=0.0, color=cm.COLOR_RED, stationary=True, stamp=0):
    return cm.TrackedTargetData(
        track_id, cm.KIND_BALL, color, cm.SOURCE_FUSED, x, y, stationary=stationary, last_seen_ns=stamp
    )


class MissionTest(unittest.TestCase):
    def arm(self, team="red", route="collect"):
        self.fsm = MissionStateMachine(team, route)
        self.fsm.central(10, 1, 2, 100)

    def event(self, action, at, boot=10, epoch=1):
        return self.fsm.event(action, boot_id=boot, epoch=epoch, stamp_ns=at, now_ns=at)

    def running(self):
        self.assertEqual(self.event("start", 101), link.RUN_TRAJ)
        self.assertEqual(self.fsm.state, "READY")
        self.assertIsNone(self.event("start", 102))
        self.fsm.central(10, 1, 3, 103)
        self.assertEqual(self.fsm.state, "RUN_ROUTE")

    def test_pickup_sequence_and_completion(self):
        self.arm()
        self.assertEqual(self.fsm.state, "IDLE")
        self.running()
        self.fsm.targets([ball(8, 1)], 0, 0)
        self.assertEqual(self.fsm.state, "APPROACH_BALL")
        self.fsm.targets([ball(9, 0)], 0, 0)
        self.assertEqual(self.fsm.snapshot()["target_track_id"], 8)
        self.event("arrived", 104)
        self.assertEqual(self.fsm.state, "PICKUP")
        self.assertEqual(self.event("done", 105), link.STOP)
        self.assertEqual(self.fsm.state, "STOPPING")
        self.assertIsNone(self.fsm.target_track_id)
        self.assertIsNone(self.fsm.active_route)
        self.fsm.central(10, 1, 0, 106)
        self.assertEqual(self.fsm.state, "IDLE")

    def test_color_stationary_distance_and_moving_fallback(self):
        for team, color in (("red", cm.COLOR_RED), ("blue", cm.COLOR_BLUE)):
            with self.subTest(team=team):
                self.arm(team)
                self.running()
                basket = ball(1, 12, color=color)
                basket.kind = cm.KIND_BASKET
                self.fsm.targets(
                    [basket, ball(2, 12, color=3 - color), ball(3, math.nan, color=color)], 12, 0
                )
                self.assertIsNone(self.fsm.target_track_id)
                self.fsm.targets(
                    [
                        ball(4, 12, 0.1, color, False),
                        ball(5, 1, 0, color),
                        ball(6, 12, 2, color),
                        ball(7, 11, 0, color),
                    ],
                    12,
                    0,
                )
                self.assertEqual(self.fsm.target_track_id, 7)
        self.arm()
        self.running()
        self.fsm.targets([ball(9, 2, stationary=False)], 0, 0)
        self.assertEqual(self.fsm.target_track_id, 9)

    def test_figure8_does_not_divert(self):
        self.arm(route="figure8")
        self.running()
        self.fsm.targets([ball(1, 0)], 0, 0)
        self.assertEqual(self.fsm.state, "RUN_ROUTE")
        self.assertEqual(self.fsm.snapshot()["active_route"], "figure8")

    def test_stop_preempts_start_and_cancels_pending_run(self):
        for started in (False, True):
            self.arm()
            if started:
                self.event("start", 101)
            self.assertEqual(self.fsm.event("stop", now_ns=102), link.STOP)
            self.assertIsNone(self.event("start", 103))
            self.fsm.central(10, 1, 3, 104)
            self.fsm.targets([ball(1, 1)], 0, 0)
            self.assertEqual(self.fsm.state, "STOPPING")
            self.fsm.central(10, 1, 0, 105)
            self.fsm.central(10, 1, 2, 106)
            self.assertIsNone(self.event("start", 101))
            self.assertEqual(self.fsm.state, "IDLE")
            self.assertEqual(self.event("start", 107), link.RUN_TRAJ)

    def test_fault_and_central_stop_do_not_resume(self):
        for state, label in ((4, "STOPPING"), (5, "FAULT")):
            self.arm()
            self.running()
            self.fsm.central(10, 1, state, 103)  # repeated central timestamp
            self.assertEqual(self.fsm.state, label)
            self.assertIsNone(self.fsm.active_route)
            self.assertEqual(self.fsm.stop(), link.STOP)
            self.assertEqual(self.fsm.state, label)
            self.assertIsNone(self.event("start", 105))
            self.fsm.central(10, 1, 0, 106)
            self.fsm.central(10, 1, 2, 107)
            self.assertEqual(self.fsm.state, "IDLE")

    def test_boot_or_epoch_change_discards_route_and_target(self):
        for boot, epoch in ((11, 1), (10, 2)):
            self.arm()
            self.running()
            self.fsm.targets([ball(2, 0)], 0, 0)
            self.fsm.central(boot, epoch, 3, 104)
            self.fsm.central(boot, epoch, 2, 105)
            self.assertEqual(self.fsm.state, "IDLE")
            self.assertIsNone(self.fsm.target_track_id)
            self.assertIsNone(self.fsm.active_route)
            self.assertIsNone(self.event("start", 106))
            self.assertEqual(self.event("start", 107, boot, epoch), link.RUN_TRAJ)

    def test_stale_start_silence_and_late_ack(self):
        self.arm()
        self.assertIsNone(self.fsm.event("start", boot_id=10, epoch=1, stamp_ns=101, now_ns=101 + TIMEOUT_NS))
        self.event("start", 102)
        self.fsm.central(10, 1, 2, TIMEOUT_NS)
        self.assertEqual(self.fsm.central(10, 1, 3, TIMEOUT_NS + 103), link.STOP)
        self.assertEqual(self.fsm.reason, "run_timeout")
        self.arm()
        self.running()
        self.assertEqual(self.fsm.tick(103 + TIMEOUT_NS), link.STOP)
        self.assertIsNone(self.fsm.tick(104 + TIMEOUT_NS))
        self.fsm.central(10, 1, 3, 105 + TIMEOUT_NS)
        self.assertEqual(self.fsm.state, "STOPPING")


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.store = MonitorStateStore(lambda: self.now)

    def test_independent_expiry_and_pixel_slots(self):
        s = self.store.snapshot()
        self.assertEqual(s["status"], "waiting")
        self.assertEqual([w["unit"] for w in s["wheels"]], [1, 2, 3])
        for name in MAX_AGE_MS:
            self.assertEqual(s[name], {"age_ms": None, "fresh": False})
        self.store.update("power", {"battery_v": 24.0})
        self.store.update("odom", {"vx_mps": 0.2})
        self.now = 99_000_000
        self.store.update("drive", {"steer_rad": [0.1, 0.2, 0.3], "wheel_rad_s": [1, 2, 3]})
        self.assertTrue(self.store.snapshot()["chassis"]["fresh"])
        self.now = 100_000_000
        s = self.store.snapshot()
        self.assertFalse(s["chassis"]["fresh"])
        self.assertEqual(s["wheels"][2]["age_ms"], 1)
        self.assertEqual(s["wheels"][2]["wheel_rad_s"], 3)
        self.assertEqual(s["battery"]["voltage_v"], 24.0)
        self.now = 1_000_000_000
        s = self.store.snapshot()
        self.assertEqual(s["status"], "stale")
        self.assertFalse(s["battery"]["fresh"])
        self.assertIsNone(s["battery"]["voltage_v"])
        self.assertIsNone(s["wheels"][0]["steer_rad"])

    def test_snapshot_is_detached_and_finite(self):
        data = {"targets": [{"x": math.inf, "y": 3}]}
        self.store.update("targets", data)
        data["targets"].clear()
        first = self.store.snapshot()
        self.assertIsNone(first["targets"]["targets"][0]["x"])
        first["targets"]["targets"].clear()
        self.assertEqual(self.store.snapshot()["targets"]["targets"][0]["y"], 3)
        self.store.update("central", {}, 10)
        self.assertFalse(self.store.snapshot()["central"]["fresh"])

    def test_field_sampling_expiry_and_bound(self):
        pose = PoseStamped().pose
        pose.orientation.z = pose.orientation.w = math.sqrt(.5)
        for stamp, x in [(0, 0.), (1, .01), (2, .03), (100_000_002, .031)]:
            self.now = stamp
            pose.position.x = x
            self.store.update_pose("localization_pose", pose, stamp)
        field = self.store.field_snapshot()
        self.assertAlmostEqual(field["localization_pose"]["yaw_deg"], 90)
        self.assertEqual(field["trajectory"], [[0, 0], [.03, 0], [.031, 0]])
        self.now += 250_000_000
        self.assertIsNone(self.store.field_snapshot()["localization_pose"])
        for i in range(2001):
            pose.position.x = float(i)
            self.store.update_pose("localization_pose", pose, self.now + i)
        trail = self.store.field_snapshot()["trajectory"]
        self.assertEqual(len(trail), 2000)
        self.assertEqual(trail[0], [1, 0])

    def test_field_http_map_cache_and_clear(self):
        self.store.update_pose("localization_pose", PoseStamped().pose, 0)
        with make_server(self.store, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()

            def request(path, method="GET"):
                conn = HTTPConnection(*server.server_address, timeout=2)
                try:
                    conn.request(method, path)
                    return json.load(conn.getresponse())
                finally:
                    conn.close()

            try:
                fallback = request("/api/map")
                self.assertIsNone(fallback["grid"])
                self.assertEqual(len(fallback["timber"]), 16)
                self.assertEqual(len(fallback["zones"]), 4)
                before = request("/api/field")
                grid = OccupancyGrid()
                grid.info.width, grid.info.height = 3, 2
                grid.info.resolution = .05
                grid.info.origin.position.x = -1.
                grid.data = [-1, 100, 100, 70, 0, 0]
                self.store.update_map(grid)
                cached = self.store.map_bytes()
                result = request("/api/map")["grid"]
                self.assertIs(cached, self.store.map_bytes())
                self.assertEqual(result["runs"], [[1, 0, 2], [0, 1, 1]])
                self.assertEqual(result["origin"]["x"], -1)
                self.assertTrue(request("/api/field/clear", "POST")["ok"])
                after = request("/api/field")
                self.assertNotEqual(before["map_revision"], after["map_revision"])
                self.assertEqual(after["trajectory"], [])
                self.assertEqual(before["localization_pose"], after["localization_pose"])
            finally:
                server.shutdown()
                thread.join()

    def test_http_get_and_method_allowlist(self):
        self.store.update("central", {"boot_id": 22})
        with make_server(self.store, port=0) as server:
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                for method in ("GET", "POST", "DELETE", "PATCH", "HEAD", "PUT", "OPTIONS", "CUSTOM"):
                    with self.subTest(method=method):
                        conn = HTTPConnection(*server.server_address, timeout=2)
                        conn.request(method, "/api/v1/state")
                        response = conn.getresponse()
                        body = response.read()
                        conn.close()
                        if method == "GET":
                            self.assertEqual(response.status, 200)
                            self.assertEqual(json.loads(body), self.store.snapshot())
                        else:
                            self.assertEqual(response.status, 405)
                            self.assertEqual(response.getheader("Allow"), "GET")
                for path, code in (("/healthz", 200), ("/state", 404), ("/cmd/mode_req", 404)):
                    conn = HTTPConnection(*server.server_address, timeout=2)
                    conn.request("GET", path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, code)
                    response.read()
                    conn.close()
            finally:
                server.shutdown()
                thread.join()


class WrapperTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rclpy.init(domain_id=97)

    @classmethod
    def tearDownClass(cls):
        rclpy.shutdown()

    def test_monitor_subscriptions_with_contract_messages(self):
        node = MonitorApiNode(parameter_overrides=[Parameter("port", value=0)])
        self.addCleanup(node.destroy_node)
        now = 1_000_000_000
        node.get_clock = Mock()
        node.get_clock.return_value.now.return_value = Time(nanoseconds=now)
        odom, diag = Odometry(), DiagnosticArray()
        odom.header.stamp = diag.header.stamp = Time(nanoseconds=now).to_msg()
        odom.twist.twist.linear.x = 1.5
        diag.status = [
            DiagnosticStatus(
                name="Central", level=DiagnosticStatus.WARN, values=[KeyValue(key="drops", value="1")]
            )
        ]
        pose, shadow = PoseWithCovarianceStamped(), PoseStamped()
        pose.header.stamp = shadow.header.stamp = odom.header.stamp
        pose.pose.pose.position.x, shadow.pose.position.x = 1., 2.
        messages = {
            "/localization/pose": pose,
            "/localization/shadow_pose": shadow,
            "/odom": odom,
            "/central/state": UInt64MultiArray(data=[40, 2, 3, 5, now, 6]),
            "/diagnostics": diag,
            "/upper/ob_status": String(data=json.dumps({"stamp_ns": now, "tag": "6e8ee084"})),
            "/state/drive": cm.encode_drive_state(
                cm.DriveStateData(now, 40, [0.1] * 3, [2.0] * 3, [0.3] * 3, *([[0] * 3] * 4))
            ),
            "/state/upper": cm.encode_upper_state(
                cm.UpperStateData(now, 40, 0.2, 0.1, -1.0, 0, 2, True, False)
            ),
            "/state/power": cm.encode_power_state(cm.PowerStateData(now, 40, 24.0, 2.0, 5.0, 1.0, 2, 0)),
            "/localization/status": cm.encode_localization_status(
                cm.LocalizationStatusData(now, "map", cm.MODE_FULL, True, True, True, 0.01, 54, False)
            ),
            "/perception/targets": cm.encode_tracked_array(
                cm.TrackedTargetArrayData(now, "odom", [ball(1, 2)])
            ),
        }
        for sub in node.subscriptions:
            if sub.topic_name in messages:
                sub.callback(messages.pop(sub.topic_name))
        self.assertFalse(messages)
        field = node.store.field_snapshot()
        self.assertEqual(field["trajectory"], [[1, 0]])
        self.assertEqual(field["shadow_pose"]["x"], 2)
        self.assertEqual(field["odom_pose"]["yaw_deg"], 0)
        self.assertEqual(field["localization_status"]["mode"], cm.MODE_FULL)
        s = node.store.snapshot()
        self.assertTrue(all(s[name]["fresh"] for name in MAX_AGE_MS))
        self.assertEqual(s["chassis"]["vx_mps"], 1.5)
        self.assertEqual(s["central"]["control_epoch"], 2)
        self.assertEqual(s["wheels"][1]["wheel_rad_s"], 2.0)
        self.assertTrue(s["upper"]["homed"])
        self.assertEqual(s["battery"]["current_a"], 2.0)
        self.assertEqual(s["localization"]["matched_points"], 54)
        self.assertEqual(s["targets"]["targets"][0]["track_id"], 1)
        self.assertEqual(s["diagnostics"]["status"][0]["level"], 1)
        json.dumps(s, allow_nan=False)

    def test_mission_edges_and_external_stop_without_echo(self):
        node = MissionNode()
        self.addCleanup(node.destroy_node)
        node.mode_pub, node.state_pub = Mock(), Mock()
        now = 1_000_000_000
        node.get_clock = Mock()
        node.get_clock.return_value.now.return_value = Time(nanoseconds=now)
        node._central(UInt64MultiArray(data=[1, 2, 2, 0, now - 5, 10]))
        node._event(
            String(data=json.dumps({"action": "start", "boot_id": 10, "epoch": 2, "stamp_ns": now - 4}))
        )
        self.assertEqual(list(node.mode_pub.publish.call_args.args[0].data), [link.RUN_TRAJ])
        node._central(UInt64MultiArray(data=[2, 2, 3, 0, now - 3, 10]))
        odom = Odometry()
        odom.header.frame_id = "odom"
        odom.header.stamp = Time(nanoseconds=now - 2).to_msg()
        odom.pose.pose.position.x = 10.0
        node._odom(odom)
        tracks = [ball(1, 1, stamp=now), ball(2, 9, stamp=now)]
        node._targets(cm.encode_tracked_array(cm.TrackedTargetArrayData(now, "odom", tracks)))
        node._tick()
        self.assertEqual(json.loads(node.state_pub.publish.call_args.args[0].data)["target_track_id"], 2)
        node._mode(UInt8MultiArray(data=[link.STOP]))
        node.mode_pub.publish.assert_called_once()
        self.assertEqual(node.fsm.state, "STOPPING")


if __name__ == "__main__":
    unittest.main()
