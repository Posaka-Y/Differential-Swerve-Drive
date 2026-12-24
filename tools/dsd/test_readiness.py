import contextlib
import importlib.util
import io
import json
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.dsd.__main__ import main
from tools.dsd.report import evaluate, render
from tools.dsd.source import read_link
from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link

SIL = Path(__file__).resolve().parents[2] / "central_firmware/build/host/sil/sil_bridge_cli"


class Logic(unittest.TestCase):
    def test_control_diagnostic(self):
        from tools.constants.control_gains import GAINS, GAINS_HASH
        extra = Telemetry("serial")
        self.assertEqual(extra.fields(0, None)["gains_status"], "unreported")
        layout = link.LAYOUT[link.CONTROL_DIAG]
        for tag, xy, status in [(GAINS_HASH, 4.5, "match"), (0, 4.5, "mismatch"),
                                (GAINS_HASH, 0., "mismatch")]:
            payload = layout.pack(100, tag, *dict(GAINS, kp_xy=xy).values())
            extra.observe(link.CONTROL_DIAG, *layout.unpack(payload))
            fields = extra.fields(101, None)
            self.assertEqual(fields["gains_status"], status)
            self.assertEqual(fields["kp_xy"], xy)
        self.assertEqual(extra.fields(1500100, None)["gains_status"], "unreported")

    def test_yaw6_diagnostic_is_build_specific(self):
        from tools.constants.control_gains import YAW6, YAW6_HASH
        extra = Telemetry("serial")
        layout = link.LAYOUT[link.CONTROL_DIAG]
        extra.observe(link.CONTROL_DIAG, *layout.unpack(layout.pack(100, YAW6_HASH, *YAW6.values())))
        self.assertEqual(extra.fields(101, None, 0x6c341bc2)["gains_status"], "match")
        self.assertEqual(extra.fields(101, None, 0x5d8efb4a)["gains_status"], "match")
        self.assertEqual(extra.fields(101, None, 0x7f64ec67)["gains_status"], "match")
        self.assertEqual(extra.fields(101, None, 0x9af64f34)["gains_status"], "match")
        self.assertEqual(extra.fields(101, None, 0xd907aa09)["gains_status"], "match")
        self.assertEqual(extra.fields(101, None, 0x165e5bc5)["gains_status"], "mismatch")

    def test_drive_hello_and_state_are_identified_independently(self):
        t = Telemetry("serial")
        fmt = link.LAYOUT[link.DRIVE_LINK_DIAG]
        self.assertEqual(fmt.size, 51)
        self.fields.update(peer_mask=15, peer_age_ms=5)
        for i in range(1, 4):
            self.fields[f"drive{i}_tag"] = "3742ebea"
            self.fields[f"drive{i}_boot"] = i
        self.fields.update(odom_tag="2106c41a", odom_boot=4)
        for reason, loss in [(0, 0), (2, 0), (16, 0), (0, 1)]:
            msg = fmt.pack(1000, loss, 0, 3, 0, 1, 1000100, 3, 5, 30001, 7, 0, reason, 0)
            t.observe(link.DRIVE_LINK_DIAG, *fmt.unpack(msg))
            self.fields.update(t.fields(6000, None))
            self.assertEqual(self.fields["drive2_sequence_gaps"], 3)
            self.assertEqual(self.fields["drive2_hello_age_us"], 1000100)
            self.assertEqual(self.fields["drive2_state_age_us"], 30001)
            self.assertEqual("drive link" in self.failures(), bool(reason or loss))
        self.assertNotIn("drive_link_age_ms", t.fields(251000, None))

    def test_ob_check_fails_immediately_and_waits_for_success(self):
        from tools.ob_demo import inspection_result
        report = {"checks": [{"check": "state", "result": "FAIL"}]}
        with patch("tools.ob_demo.inspect", return_value=report) as observe:
            self.assertIsNone(inspection_result({}, 1, [], 2.4, 60))
            observe.assert_not_called()
            self.assertEqual(inspection_result({}, 1, [], 2.5, 60), (report, True))
            report["checks"][0]["result"] = "PASS"
            self.assertIsNone(inspection_result({}, 1, [], 59.9, 60))
            self.assertEqual(inspection_result({}, 1, [], 60, 60), (report, False))

    def test_odom_link_counters_are_distinct_from_aggregate_can_drops(self):
        t = Telemetry("serial")
        payload = bytes.fromhex("1027000000000000 0100 0200 0300 0401 02000000")
        t.observe(link.ODOM_LINK_DIAG, *link.LAYOUT[link.ODOM_LINK_DIAG].unpack(payload))
        fields = t.fields(11000, None)
        self.assertEqual(fields, dict(transport="serial", gains_status="unreported", odom_link_age_ms=1,
                                      odom_tx_alst=1, odom_tx_errors=2, odom_tx_retries=3,
                                      odom_tx_drops=260, can1_rx_loss_events=2))
        self.assertEqual(t.fields(1010000, None), dict(transport="serial", gains_status="unreported"))
        self.assertEqual(t.fields(9999, None), dict(transport="serial", gains_status="unreported"))

    def test_first_odom_fault_survives_later_samples(self):
        telemetry = Telemetry("serial")
        first = (100000,40000,310,90,4,19,19,13,13)
        telemetry.observe(link.ODOM_FAULT, *link.LAYOUT[link.ODOM_FAULT].unpack(
            link.LAYOUT[link.ODOM_FAULT].pack(*first)))
        telemetry.observe(link.ODOM_FAULT, 120000,10000,65535,0,1,19,21,0,13)
        fields=telemetry.fields(120000,None)
        self.assertEqual((fields["odom_fault_at_us"], fields["odom_fault_gap_us"], fields["odom_fault_cause"]),
                         (100000,40000,4))

    def test_first_sender_loss_is_per_boot_and_outlives_fresh_counters(self):
        t = Telemetry("serial")
        fmt = link.LAYOUT[link.ODOM_TX_FAULT]
        self.assertEqual(fmt.size, 24)
        t.observe(link.PEER_DIAG, 100, 1, 2, 3, 4, 101, 102, 103, 104, 15)
        payload = fmt.pack(200, 4, 455, 255, 0x71, 5, 0x30, 50, 81)
        t.observe(link.ODOM_TX_FAULT, *fmt.unpack(link.decode(link.encode(
            link.ODOM_TX_FAULT, 17, payload)).payload))
        t.observe(link.ODOM_TX_FAULT, 220, 4, 100, 0, 0x64, 5, 0, 0, 0)
        t.observe(link.ODOM_LINK_DIAG, 250, 111, 0, 5, 0, 0)
        self.fields.update(t.fields(300, None))
        for key, expected in dict(rx_us=200, boot=4, age_us=455, seq=255, id=0x301,
                                  retries=0, reason=7, tsr=5, esr=0x30, tec=50, rec=81).items():
            self.assertEqual(self.fields["odom_tx_fault_" + key], expected)
        self.assertIn("ODOM link", self.failures())
        self.assertEqual(t.fields(1000250, None)["odom_tx_fault_reason"], 7)
        t.observe(link.PEER_DIAG, 1000300, 1, 2, 3, 4, 101, 102, 103, 104, 15)
        t.observe(link.ODOM_LINK_DIAG, 1000350, 111, 0, 5, 106, 0)
        t.observe(link.PEER_DIAG, 1000400, 1, 2, 3, 5, 101, 102, 103, 104, 15)
        current = t.fields(1000401, None)
        self.assertNotIn("odom_tx_fault_reason", current)
        self.assertNotIn("odom_link_age_ms", current)

    def test_missing_diagnostics_cannot_skip_checks_on_a_relay(self):
        self.fields.update(peer_mask=15, peer_age_ms=2)
        self.assertTrue({"drive link", "ODOM link"} <= self.failures())
        self.fields.update(odom_link_age_ms=-1, odom_tx_drops=0, can1_rx_loss_events=0)
        self.assertIn("ODOM link", self.failures())
        self.fields.update(odom_link_age_ms=0)
        self.assertNotIn("ODOM link", self.failures())

    def test_peer_identity_requires_fresh_complete_set(self):
        telemetry = Telemetry("serial")
        for mask, age, passed in ((15, 0, True), (7, 0, False), (15, 245000, False)):
            telemetry.observe(link.PEER_DIAG, 300, 1, 2, 3, 4, 101, 101, 101, 102, mask)
            self.fields.update(telemetry.fields(300 + age, None))
            report = evaluate(self.snap, "monitor")
            result = next(x["result"] for x in report["checks"] if x["check"] == "node IDs")
            self.assertEqual(result, "PASS" if passed else "FAIL")

    def test_led_ack_is_distinct_from_request_and_expires(self):
        telemetry = Telemetry("serial")
        self.assertNotIn("led_theme", telemetry.fields(0, None))
        payload = bytes.fromhex("6400000000000000 eb0617a6 0700 2200 0000 0f 09 00 01")
        telemetry.observe(link.LED_DIAG, *link.LAYOUT[link.LED_DIAG].unpack(payload))
        fields = telemetry.fields(110, None)
        self.assertEqual(fields["led_tag"], "a61706eb")
        self.assertEqual((fields["led_requested"], fields["led_theme"]), (1, 0))
        telemetry.observe(link.LED_DIAG, 200, 0xa61706eb, 7, 36, 420, 12, 0x1b, 1, 1)
        fields = telemetry.fields(80199, None)
        self.assertEqual(fields["led_age_ms"], 499)
        self.assertEqual((fields["led_display"], fields["led_theme"]), (12, 1))
        expired = telemetry.fields(80200, None)
        self.assertEqual((expired["led_fresh"], expired["led_theme"], expired["led_tag"]),
                         (0, -1, "unknown"))
        telemetry.observe(link.LED_DIAG, 510000, 0, 0, 0, 65535, 255, 0, 0, 1)
        self.assertEqual(telemetry.fields(510000, None)["led_theme"], -1)

    def setUp(self):
        self.fields = dict(motor_en="0", constants_hash=hex(CONSTANTS_HASH), build_id="23",
                           drops="0", degraded_flags="0", sync_us="1000", sync_age_ms="100",
                           raw_age_ms="10", min_us="10000", max_us="20000", quality="5",
                           raw_finite="1", upper_guard_state=0, transport="serial")
        new = dict(fresh=True, age_ms=8)
        self.snap = dict(central=dict(new, boot_id=3, control_epoch=9, op_state=0),
                         diagnostics=dict(new, status=[dict(name="Central", values=self.fields)]),
                         wheels=[dict(new, unit_state=36, fault_code=0, steer_rad=0.) for _ in range(3)],
                         upper=dict(new, limit_flags=1), power=dict(new, can_drops=0))

    def failures(self):
        report = evaluate(self.snap, "monitor", expected=23)
        return {c["check"] for c in report["checks"] if c["result"] == "FAIL"}

    def test_bounds(self):
        self.assertFalse(self.failures())
        for cmd in ("status", "preflight"):
            self.assertLessEqual(len(render(evaluate(self.snap, "monitor"), cmd).splitlines()), 20)

    def test_faults(self):
        self.fields.update(motor_en=1, constants_hash=1, sync_us=1001, max_us=30000, quality=7,
                           build_id=24, degraded_flags=1)
        self.snap["wheels"][0].update(steer_rad=None, fault_code=2)
        self.snap["upper"]["limit_flags"] = 5
        self.snap["power"]["can_drops"] = 1
        self.assertEqual(self.failures(), {"motor_en", "constants", "sync", "ODOM/IMU", "ODOM valid",
                                          "central FW", "state", "steering", "drive", "limits", "CAN drops"})

    def test_link_loss_is_not_hidden_by_later_good_samples(self):
        self.fields.update(odom_link_age_ms=55, odom_tx_drops=0, can1_rx_loss_events=12)
        self.assertEqual(self.failures(), {"ODOM link"})
        self.fields["can1_rx_loss_events"] = 0
        self.assertFalse(self.failures())
        self.fields["odom_tx_drops"] = 1
        self.assertEqual(self.failures(), {"ODOM link"})
        self.fields.update(odom_tx_drops=0, odom_link_age_ms=999)
        self.assertEqual(self.failures(), {"ODOM link"})

    def test_expired(self):
        self.snap["diagnostics"]["age_ms"] = 300
        self.assertTrue({"streams", "motor_en", "sync"} <= self.failures())
        with patch("tools.dsd.__main__.acquire", return_value=("monitor", self.snap)), \
                contextlib.redirect_stdout(io.StringIO()) as buf:
            self.assertEqual(main(["preflight", "--json"]), 1)
            self.assertIn("checks", json.loads(buf.getvalue()))

    def test_no_fallback_on_http_error(self):
        with patch("tools.dsd.source.HTTPConnection") as conn, patch("tools.dsd.source.read_link") as direct:
            conn.return_value.getresponse.return_value.status = 503
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["status", "--port", "/invalid"]), 1)
            direct.assert_not_called()


@unittest.skipUnless(SIL.exists(), "build host SIL")
class Integration(unittest.TestCase):
    def test_standalone(self):
        with subprocess.Popen([str(SIL)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as p:
            try:
                report = evaluate(read_link(p.stdout, p.stdin, "pipe"), "direct")
                for item in report["checks"]:
                    if item["check"] == "sync":
                        self.assertEqual(item["result"], "PASS" if report["nodes"][0]["sync_us"] <= 1000 else "FAIL")
                    else:
                        self.assertNotEqual(item["result"], "FAIL", item)
                self.assertEqual(len(report["nodes"]), 7)
            finally:
                p.terminate()

    @unittest.skipUnless(importlib.util.find_spec("rclpy"), "ROS 2 unavailable")
    def test_monitor(self):
        import rclpy
        from rclpy.parameter import Parameter
        from dsd_ros2.central_bridge_node import CentralBridge
        from dsd_ros2.monitor_api_node import MonitorApiNode
        rclpy.init(args=[], domain_id=93)
        self.addCleanup(rclpy.shutdown)
        bridge = CentralBridge(parameter_overrides=[Parameter("transport", value="pipe")])
        self.addCleanup(bridge.destroy_node)
        monitor = MonitorApiNode(parameter_overrides=[Parameter("port", value=0)])
        self.addCleanup(monitor.destroy_node)
        executor = rclpy.executors.SingleThreadedExecutor()
        executor.add_node(bridge)
        executor.add_node(monitor)
        thread = threading.Thread(target=executor.spin)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(executor.shutdown)
        port = str(monitor.server.server_port)
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            diag = monitor.store.snapshot()["diagnostics"]
            if len(bridge.sync.samples) >= 3 and any("sync_us" in s["values"] and
                    int(s["values"]["sync_age_ms"]) < 500 for s in diag.get("status", [])):
                break
            time.sleep(.05)
        for cmd in ("status", "preflight"):
            with contextlib.redirect_stdout(io.StringIO()) as buf:
                rc = main([cmd, "--api-port", port])
            print(buf.getvalue(), end="")
            failures = [line for line in buf.getvalue().splitlines() if line.startswith("FAIL")]
            # Wall-clock scheduling can genuinely miss the 1 ms budget.
            for line in failures:
                self.assertEqual(line.split()[1], "sync", line)
                self.assertGreater(float(line.split()[2]), 1000)
            self.assertEqual(rc, int(bool(failures)), buf.getvalue())
            self.assertLessEqual(len(buf.getvalue().splitlines()), 20)
