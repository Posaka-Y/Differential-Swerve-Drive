import contextlib
import importlib.util
import io
import json
import os
import subprocess
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.dsd.__main__ import main
from tools.dsd.inspection import Inspection, sync_ok, sync_window
from tools.dsd.report import evaluate, render
from tools.dsd.source import read_link
from tools.dsd.telemetry import Telemetry
from tools.link import dsd_link as link

SIL = Path(__file__).resolve().parents[2] / "central_firmware/build/host/sil/sil_bridge_cli"


class Logic(unittest.TestCase):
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
            self.assertEqual("drive link" in self.failures(), bool(reason))
        self.assertNotIn("drive_link_age_ms", t.fields(251000, None))

    def test_ob_check_fails_immediately_and_waits_for_success(self):
        from tools.ob_demo import inspection_result
        report = {"checks": [{"check": "state", "result": "FAIL"}]}
        with patch("tools.ob_demo.inspect", return_value=report) as observe:
            self.assertIsNone(inspection_result(self.snap, 1, [], 2.4, 60, Inspection()))
            observe.assert_not_called()
            self.assertEqual(inspection_result(self.snap, 1, [], 2.5, 60, Inspection()), (report, True))
            report["checks"][0]["result"] = "PASS"
            self.assertIsNone(inspection_result(self.snap, 1, [], 59.9, 60, Inspection()))
            self.assertEqual(inspection_result(self.snap, 1, [], 60, 60, Inspection()), (report, False))

    def test_odom_link_counters_are_distinct_from_aggregate_can_drops(self):
        t = Telemetry("serial")
        payload = bytes.fromhex("1027000000000000 0100 0200 0300 0401 02000000")
        t.observe(link.ODOM_LINK_DIAG, *link.LAYOUT[link.ODOM_LINK_DIAG].unpack(payload))
        fields = t.fields(11000, None)
        self.assertEqual(fields, dict(transport="serial", odom_link_us=10000, odom_link_age_ms=1,
                                      odom_tx_alst=1, odom_tx_errors=2, odom_tx_retries=3,
                                      odom_tx_drops=260, can1_rx_loss_events=2))
        self.assertEqual(t.fields(1010000, None), dict(transport="serial"))
        self.assertEqual(t.fields(9999, None), dict(transport="serial"))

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
        self.assertEqual(self.results()["ODOM link"], "SKIP")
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

    def test_recovery_is_separate_from_first_fault(self):
        t = Telemetry("serial")
        t.observe(link.ODOM_FAULT, 123, 33000, 0, 0, 4, 1, 1, 13, 13)
        fmt = link.LAYOUT[link.ODOM_RECOVERY]
        t.observe(link.ODOM_RECOVERY, *fmt.unpack(fmt.pack(2000000, 2)))
        fields = t.fields(2000010, None)
        self.assertEqual((fields["odom_fault_at_us"], fields["odom_recovery_us"],
                          fields["odom_recoveries"]), (123, 2000000, 2))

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
                           drops="0", degraded_flags="0", sync_us="1000", sync_count=5, sync_age_ms="100",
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
                                          "central FW", "state", "steering", "limits", "CAN drops"})

    def test_old_drive_error_only_passes_while_off(self):
        for wheel in self.snap["wheels"]:
            wheel["fault_code"] = 1
        self.assertNotIn("drive", self.failures())
        self.snap["wheels"][0]["unit_state"] = 37  # output bit
        self.assertIn("drive", self.failures())
        self.snap["wheels"][0]["unit_state"] = 36
        self.snap["central"]["op_state"] = 2
        self.assertIn("drive", self.failures())

    def results(self, window=None):
        report = evaluate(self.snap, "monitor", expected=23, inspection=window)
        return {c["check"]: c["result"] for c in report["checks"]}

    def test_counters_need_two_distinct_reports_and_keep_failures(self):
        self.fields.update(peer_mask=15, peer_age_ms=0, drive1_boot=1, drive2_boot=2, drive3_boot=3,
                           odom_boot=132, drive1_mismatch=0, drive2_mismatch=0, drive3_mismatch=0,
                           odom_link_age_ms=5, odom_link_us=10, drive_link_age_ms=2, drive_link_us=30,
                           odom_tx_drops=106, can1_rx_loss_events=12, can3_rx_loss_events=0)
        original = self.fields.copy()
        for key, value, check in (
            ("odom_tx_drops", 107, "ODOM link"), ("odom_tx_drops", 105, "ODOM link"),
            ("odom_tx_drops", 65535, "ODOM link"), ("can1_rx_loss_events", 13, "ODOM link"),
            ("can3_rx_loss_events", 1, "drive link"), ("drive_link_age_ms", 242, "drive link"),
            ("odom_link_age_ms", 992, "ODOM link"), ("odom_boot", 133, "ODOM link"),
            ("drive2_boot", 9, "drive link"), ("boot_id", 17, "ODOM link"),
            ("odom_link_us", 1500000, "ODOM link"), ("odom_link_age_ms", None, "ODOM link"),
        ):
            with self.subTest(key=key, value=value):
                self.fields.update(original)
                self.snap["central"]["boot_id"] = 3
                window = Inspection()
                self.assertEqual(self.results(window)[check], "SKIP")
                self.assertEqual(self.results(window)[check], "SKIP")
                self.fields.update(odom_link_us=250010, drive_link_us=100030)
                self.assertEqual(self.results(window)[check], "PASS")
                record = self.snap["central"] if key == "boot_id" else self.fields
                if value is None:
                    record.pop(key)
                else:
                    record[key] = value
                self.assertEqual(self.results(window)[check], "FAIL")
                self.fields.update(original)
                self.assertEqual(self.results(window)[check], "FAIL")
        self.fields.update(odom_tx_drops=65535)
        self.assertEqual(self.results()["ODOM link"], "FAIL")

    def test_direct_session_keeps_earliest_counters(self):
        def packet(kind, *values):
            return link.encode(kind, 1, link.LAYOUT[kind].pack(*values))

        def group(at, drops):
            return (packet(link.PEER_DIAG, at, 1, 2, 3, 132, 10, 10, 10, 20, 15)
                    + packet(link.ODOM_LINK_DIAG, at, 111, 0, 5, drops, 0)
                    + packet(link.DRIVE_LINK_DIAG, at, *([0]*13))
                    + packet(link.STATE_FAST, at, *([0]*11)))

        for change in (0, 1):
            data = (packet(link.HELLO, 1, 23, CONSTANTS_HASH, 16, 0)
                    + group(10000, 106) + group(110000, 106+change))
            with patch("tools.dsd.source.select.select", return_value=([1], [], [])), \
                    patch("tools.dsd.source.os.read", return_value=data) as read, \
                    patch("tools.dsd.source.time.monotonic", side_effect=lambda: 8 if read.called else 0):
                direct = read_link(Mock(), Mock(), "serial")
            checks = {c["check"]: c["result"] for c in evaluate(direct, "direct")["checks"]}
            self.assertEqual(checks["ODOM link"], "FAIL" if change else "PASS")
            self.assertEqual(checks["drive link"], "PASS")

    def test_one_fast_exchange_does_not_starve_sync(self):
        window = sync_window([(100, 30)] + [(550, 30)]*3 + [(700, 30)]*5 + [(900, 365)])
        self.fields.update(window)
        self.assertNotIn("sync", self.failures())
        self.assertEqual((window["sync_count"], window["sync_us"], window["sync_max_us"]), (5, 30, 365))

    def test_sync_rejects_offset_on_fast_exchanges(self):
        for slow_error in (30, 1500):
            self.fields.update(sync_window([(900, slow_error)]*5 + [(500, 1500)]*5))
            self.assertIn("sync", self.failures())

    def test_rtt_selection_and_residual_limits(self):
        window = sync_window([(100, 5000)] + [(100, 80)]*4 + [(600, 1000)] + [(601, 5000)]*5)
        self.assertEqual(window, dict(sync_count=5, sync_us=80, sync_excluded=5,
                                      sync_outliers=5, sync_max_us=5000, sync_rtt_max_us=600))
        self.fields.update(window)
        self.assertNotIn("sync", self.failures())
        for k, v in (("sync_count", 4), ("sync_age_ms", 1992), ("sync_us", 1001)):
            prior, self.fields[k] = self.fields[k], v
            self.assertIn("sync", self.failures())
            self.fields[k] = prior

    def test_actual_estimator_outlier_drift_and_step(self):
        for event in ("outlier", "step", "drift"):
            t, sync = Telemetry("serial"), link.TimeSyncEstimator()
            for i in range(21):
                tx = (1+i)*1_000_000_000
                rtt = 4200 if event == "outlier" and i == 19 else 200
                offset = 0
                if i >= 11:
                    if event == "step":
                        offset = 6000
                    if event == "drift":
                        offset = 1200*(i-10)
                midpoint = tx//1000 + 100 + offset
                t.synchronize(sync, tx, midpoint, midpoint, tx + rtt*1000)
            with patch("tools.dsd.telemetry.time.monotonic_ns", return_value=tx+rtt*1000):
                fields = t.fields(midpoint, sync)
            self.assertEqual(sync_ok(fields, 0), event=="outlier", (event, fields))
            if event=="outlier":
                self.assertEqual((fields["sync_outliers"], fields["sync_max_us"]), (1, 2000))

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
                snapshot = read_link(p.stdout, p.stdin, "pipe")
                fields = snapshot["diagnostics"]["status"][0]["values"]
                report = evaluate(snapshot, "direct")
                for item in report["checks"]:
                    if item["check"] == "sync":
                        self.assertGreaterEqual(fields["sync_count"]+fields["sync_excluded"], 5)
                        passed = (fields["sync_count"] >= 5 and fields["sync_us"] <= 1000 and
                                  fields["sync_age_ms"]+snapshot["diagnostics"]["age_ms"] < 2000)
                        self.assertEqual(item["result"], "PASS" if passed else "FAIL")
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
        rclpy.init(args=[], domain_id=int(os.environ.get("ROS_DOMAIN_ID", 93)))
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
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            diag = monitor.store.snapshot()["diagnostics"]
            if any(int(s["values"].get("sync_count", 0)) >= 5 and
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
                self.assertTrue(float(line.split()[2]) > 1000 or any(f"n={n} " in line for n in range(5)))
            self.assertEqual(rc, int(bool(failures)), buf.getvalue())
            self.assertLessEqual(len(buf.getvalue().splitlines()), 20)
