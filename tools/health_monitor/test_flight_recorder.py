"""Deterministic diagnostics and offline playback, no ROS/device/CDN required."""

import json
import math
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from app import make_handler
from replay import Timeline
from sources import SourceManager
from telemetry import HealthStore

from tools.bagpack.mcap_reader import MAGIC
from tools.health_monitor.flight import arm_points, model, scan_points, wheel_step
from tools.health_monitor.observers import observe_pad, pad_sample, ros_callback
from tools.health_monitor.records import decode_topic, trial_sample
from tools.link import dsd_link as link


def sample(state=0, **fields):
    return {
        "source": "dsd_ros2",
        "version": 1,
        "central": dict(
            {
                "op_state": state,
                "op_reason": 0,
                "boot_id": 3,
                "control_epoch": 4,
                "motor_en": int(state in (1, 2, 3, 4)),
                "peer_mask": 15,
            },
            **fields,
        ),
        "wheels": [
            {"unit_state": 63 if state else 36, "steer_rad": 0.5, "wheel_rad_s": 2.0, "motor_current_a": 4}
            for _ in range(3)
        ],
        "odom": {"x_m": 1.0, "y_m": 2.0, "yaw_rad": 0.0},
    }


class DiagnosisTests(unittest.TestCase):
    def setUp(self):
        self.t = 100.0
        self.s = HealthStore(lambda: self.t)

    def codes(self, row=None):
        if row is not None:
            self.s.ingest_monitor_v1_snapshot(row)
        return [x["code"] for x in self.s.snapshot()["diagnosis"]["blockers"]]

    def test_order_and_reasons(self):
        for i, code in enumerate(
            (
                "STOP_REQUESTED",
                "INPUT_LOST",
                "SOURCE_CHANGED",
                "DRIVE_LOST",
                "SENSOR_LOST",
                "ESTOP",
                "CONFIGURATION",
                "START_TIMEOUT",
                "STOP_TIMEOUT",
                "CLOCK_INVALID",
            ),
            1,
        ):
            self.assertIn(code, self.codes(sample(5, op_reason=i)))
        row = sample(5, op_reason=6, raw_age_ms=35, peer_mask=7, bus_off=4, degraded_flags=0xC000)
        row["wheels"][0].update(unit_state=192, fault_code=11)
        codes = self.codes(row)
        self.assertEqual(codes[:3], ["ESTOP", "U1_ESTOP", "BUS_OFF"])
        self.assertTrue(
            {
                "ODOM_STALE",
                "U1_MISSING",
                "MOTOR_OFF",
                "PEER_MISSING",
                "ESTIMATOR_FATAL",
                "CLOCK_DEGRADED",
            }
            <= set(codes)
        )
        diag = self.s.snapshot()["diagnosis"]
        self.assertEqual(
            diag["banner"].split(" ｜ "), [diag[k] for k in ("request", "stage", "reason", "resume")]
        )
        self.t += 0.3
        self.assertEqual(self.codes(), ["CENTRAL_STALE"])

    def test_drive_bits_power_gating(self):
        self.assertEqual(self.codes(sample()), ["OPTIONS_WAIT", "MOTOR_OFF"])
        for n in (1, 2, 3, 4, 9, 10, 11, 22):
            row = sample(3, drive1_mismatch=20)
            row["wheels"][0].update(unit_state=0, fault_code=n)
            self.assertTrue(
                {"U1_MISMATCH", "U1_CAL_AMT", "U1_OUTPUT", "U1_FAULT", "U1_MOTORS"} <= set(self.codes(row))
            )
        row["wheels"][0]["fresh"] = False
        self.assertIn("U1_STALE", self.codes(row))
        self.assertNotIn("U1_FAULT", self.codes())

    def test_stopped_latch_cannot_assert_central_estop(self):
        for state, reason in ((0, 0), (5, 7), (3, 0)):
            with self.subTest(state=state):
                row = sample(state, op_reason=reason)
                row["wheels"][0]["unit_state"] |= 64
                codes = self.codes(row)
                s = self.s.snapshot()
                alerts = {a["code"] for a in s["alerts"]}
                self.assertEqual(s["central"]["estop_n"], 0)
                self.assertNotIn("ESTOP", alerts)
                self.assertNotIn("非常停止", s["diagnosis"]["banner"])
                self.assertEqual("U1_STOPPED" in alerts, state == 3)
                self.assertEqual(codes[0], {0: "OPTIONS_WAIT", 5: "CONFIGURATION", 3: "U1_STOPPED"}[state])
                if state != 3:
                    self.assertIn("停止保持", " ".join(s["diagnosis"]["notes"]))
        self.assertEqual(self.codes(sample(5, op_reason=6))[0], "ESTOP")
        self.assertEqual(self.codes(sample(0, estop_n=1))[0], "ESTOP")

    def test_off_previous_drive_error_and_missing_are_history(self):
        row = sample()
        row["wheels"][2].update(unit_state=36 | 128, fault_code=4)
        self.assertEqual(self.codes(row), ["OPTIONS_WAIT", "MOTOR_OFF"])
        s = self.s.snapshot()
        self.assertTrue(s["units"][2]["fault_history"])
        self.assertEqual(s["units"][2]["fault_code"], 4)
        self.assertEqual(s["overall"], "HEALTHY")
        note = " ".join(s["diagnosis"]["notes"])
        for word in ("U3", "前回", "限界超過", "軌道欠落", "PREPARE"):
            self.assertIn(word, note)
        self.codes(sample(1))
        self.assertFalse(self.s.snapshot()["units"][2]["fault_history"])

    def test_central_fault_precedes_host_abort(self):
        row = dict(sample(5, op_reason=5), trial={"phase": "aborted", "reason": "ground session lost"})
        self.assertEqual(self.codes(row)[:2], ["SENSOR_LOST", "HOST_ABORT"])
        row["central"].update(op_state=0, op_reason=0)
        self.assertEqual(self.codes(row)[0], "HOST_ABORT")

    def test_drive_and_central_recovery_advice(self):
        for code, terms in (
            (2, ("C620", "80 °C以上", "10000 rpm以上")),
            (4, ("120°超", "1406 rpm超", "10000 rpm以上")),
        ):
            row = sample(3)
            row["wheels"][1]["fault_code"] = code
            self.assertEqual(self.codes(row)[0], "U2_FAULT")
            fix = self.s.snapshot()["diagnosis"]["resume"]
            for term in terms:
                self.assertIn(term, fix)
            if code == 4:
                self.assertNotIn("温度", fix)
        for reason, terms in ((6, ("USB fault_N", "時計")), (7, ("CAN3", "Bus-Off", "駆動指令", "版"))):
            self.codes(sample(5, op_reason=reason))
            for term in terms:
                self.assertIn(term, self.s.snapshot()["diagnosis"]["resume"])

    def test_low_voltage_dwell_and_hysteresis(self):
        def low(t, v):
            self.t = t
            return self.codes(dict(sample(), power={"battery_v": 24.0, "aux_v": v}))

        self.assertNotIn("BATTERY_CRITICAL", low(100.0, 21.0))
        self.assertNotIn("BATTERY_CRITICAL", low(101.999, 21.0))
        self.assertEqual(low(102.0, 21.0)[0], "BATTERY_CRITICAL")
        self.assertEqual(low(103.0, 21.2)[0], "BATTERY_CRITICAL")
        self.assertNotIn("BATTERY_CRITICAL", low(104.0, 21.3))
        low(105.0, 20.0)
        low(106.0, 21.01)
        self.assertNotIn("BATTERY_CRITICAL", low(107.0, 20.0))
        self.assertEqual(low(109.0, 20.0)[0], "BATTERY_CRITICAL")
        self.assertNotIn("BATTERY_CRITICAL", self.codes(sample(0, boot_id=4)))

    def test_power_uses_central_sample_time_and_invalid_reset(self):
        def update(us, v, fresh=True):
            return self.codes(dict(sample(), power={"battery_v": v, "central_time_us": us, "fresh": fresh}))

        update(0, 21.0)
        self.t += 3
        self.assertNotIn("BATTERY_CRITICAL", update(0, 21.0))
        self.assertIn("BATTERY_CRITICAL", update(2_000_000, 21.0))
        self.assertIn("BATTERY_CRITICAL", update(2_100_000, 25.0, False))
        self.assertNotIn("BATTERY_CRITICAL", update(2_200_000, None))

    def test_odom_link_field_expiry_requires_same_boot_and_peer(self):
        self.assertNotIn("ODOM_LINK", self.codes(sample()))
        self.assertNotIn("ODOM_LINK", self.codes(sample(odom_link_age_ms=999)))
        self.assertEqual(self.codes(sample())[0], "ODOM_LINK")
        self.assertNotIn("ODOM_LINK", self.codes(sample(peer_mask=7)))
        self.assertNotIn("ODOM_LINK", self.codes(sample(odom_link_age_ms=0)))
        self.assertIn("ODOM_LINK", self.codes(sample(odom_link_age_ms=1000)))
        self.assertNotIn("ODOM_LINK", self.codes(sample(boot_id=4)))

    def test_preparing_survives_arm_window_until_start_or_timeout(self):
        self.codes(sample())
        self.codes(dict(sample(control_epoch=5), mode_req=1))
        self.t += 3.999
        codes = self.codes(sample(control_epoch=5))
        self.assertEqual(codes[0], "PREPARING")
        self.assertNotIn("OPTIONS_WAIT", codes)
        self.assertIn("再押下不要", self.s.snapshot()["diagnosis"]["banner"])
        self.t += 0.001
        self.assertEqual(self.codes(sample(control_epoch=5, op_reason=8))[0], "START_TIMEOUT")
        self.assertIn("前回", self.s.snapshot()["diagnosis"]["reason"])
        self.assertNotIn("PREPARING", self.codes(sample(1, control_epoch=6)))
        self.assertEqual(self.codes(sample(control_epoch=6, op_reason=9))[0], "STOP_TIMEOUT")
        self.assertNotIn("PREPARING", self.codes(sample(boot_id=4, control_epoch=7)))

    def test_upper_homing_and_switches_are_not_drive_gates(self):
        upper = {"homed": False, "limit_flags": 5}
        self.assertEqual(
            self.codes(dict(sample(), upper=upper))[:3], ["OPTIONS_WAIT", "NOT_HOMED", "UPPER_LIMIT"]
        )
        self.assertEqual(self.codes(dict(sample(3), upper=upper)), [])
        notes = " ".join(self.s.snapshot()["diagnosis"]["notes"])
        self.assertIn("原点未確立", notes)
        self.assertIn("Z上限", notes)
        self.assertIn("Z下限", notes)

    def test_ready_missing_input_is_unknown(self):
        self.assertEqual(self.codes(sample(2)), [])
        d = self.s.snapshot()["diagnosis"]
        self.assertIn("許可R1が未観測", d["banner"])
        self.assertNotIn("阻害理由なし", d["banner"])

    def test_odom_clock_and_history(self):
        row = sample(3, raw_age_ms=29, quality=5, odom_fault_cause=2, odom_tx_drops=106, odom_boot=9)
        row["odom"]["age_ms"] = 45  # host latency does not establish a 30 ms CAN failure
        self.assertEqual(self.codes(row), [])
        row["central"].update(raw_age_ms=30, quality=1, odom_tx_drops=107)
        self.assertEqual(set(self.codes(row)), {"ODOM_STALE", "IMU_INVALID", "ODOM_LINK"})
        self.t += 1
        row["central"].update(raw_age_ms=0, quality=13)
        self.assertEqual(self.codes(row), [])
        row["central"].update(odom_boot=10, odom_tx_drops=200)
        self.assertEqual(self.codes(row), [])
        row["central"]["odom_tx_drops"] = 65535
        self.assertIn("ODOM_LINK", self.codes(row))
        self.assertIn("IMU_INVALID", self.codes(sample(3, imu_valid=0)))
        self.assertIn("IMU_INVALID", self.codes(sample(3, raw_finite=0)))
        self.assertNotIn("SOURCE_CHANGED", self.codes(sample(0, op_reason=3)))

    def test_map_mission_and_upper_only(self):
        row = sample(2)
        row["map_pose"] = {"x_m": 1, "y_m": 2, "yaw_rad": 0}
        row["localization"] = {"mode": 2, "age_ms": 149}
        row["mission"] = {"active_route": "collect", "state": "RUN_ROUTE", "requires_full": True}
        row["camera"] = {"color_received": False}
        self.assertEqual(self.codes(row), ["CAMERA_COLOR"])
        row["localization"]["age_ms"] = 150
        self.assertIn("FULL_EXPIRED", self.codes(row))
        self.assertTrue(self.s.snapshot()["flight"]["localization"]["full"])
        row["localization"]["age_ms"] = 350
        self.assertIn("FULL_EXPIRED", self.codes(row))
        row["localization"] = {"mode": 2, "constrained_x": False}
        self.assertIn("FULL_EXPIRED", self.codes(row))
        row["mission"] = {}
        row["upper"] = {"homed": False, "guard_active": True, "limit_flags": 15}
        self.assertEqual(set(self.codes(row)), {"UPPER_LIMIT", "NOT_HOMED", "UPPER_GUARD"})
        row["upper"]["fresh"] = False
        row["upper_dm"] = {"error": "halt", "drive_ok": False}
        self.assertEqual(self.codes(row), ["UPPER_ERROR", "UPPER_HOLD"])
        row["upper_dm"]["fresh"] = False
        self.assertEqual(self.codes(row), [])

    def test_map_goal_is_bound_to_current_session(self):
        row = dict(sample(2), mission={"state": "READY", "active_route": "waypoints"})
        self.codes(row)
        for epoch in (3, 4):
            self.s.ingest_jsonl_record(
                {"topic": "/mission/plan_goal", "data": {"boot_id": 3, "epoch": epoch, "frame_id": "map"}}
            )
            self.assertEqual("FULL_EXPIRED" in self.codes(), epoch == 4)
        self.assertNotIn("FULL_EXPIRED", self.codes(sample(2, control_epoch=5)))

    def test_polarity_timing_binding_and_report(self):
        row = sample(2)
        row["trial"] = {"phase": "polarity", "polarity_phase": "ACK"}
        self.assertIn("PROBE_PENDING", self.codes(row))
        row["trial"].update(phase="aborted", polarity_phase="ABORT", reason="POLARITY_ACK timeout")
        self.assertEqual(self.codes(row), ["PROBE_TIMEOUT", "HOST_ABORT"])
        row["trial"] = {}
        self.codes(dict(row, polarity_set=2))
        self.t += 0.401
        for key in ("mask", "boot", "epoch"):
            ack = {"boot": 3, "epoch": 4, "mask": 2}
            ack[key] += 1
            self.assertIn("PROBE_TIMEOUT", self.codes(dict(row, polarity_ack=ack)))
        self.assertEqual(self.codes(dict(row, polarity_ack={"boot": 3, "epoch": 4, "mask": 2})), [])

    def test_probe_ack_seen_even_if_host_times_out_and_stops(self):
        self.codes(dict(sample(2), polarity_set=2))
        self.t += 0.0014
        self.codes(dict(sample(2), polarity_ack={"boot": 3, "epoch": 4, "mask": 2}))
        self.t += 0.4
        trial = {"phase": "aborted", "reason": "POLARITY_ACK timeout", "polarity_phase": "ABORT"}
        codes = self.codes(dict(sample(2), trial=trial, mode_req=4))
        self.assertEqual(codes[:2], ["PROBE_ACK_NOT_STILL", "HOST_ABORT"])
        d = self.s.snapshot()["diagnosis"]
        self.assertIn("3 rpm以下", d["resume"])
        self.assertNotIn("未観測", d["reason"])
        self.assertTrue(self.s.snapshot()["flight"]["ack_seen"])
        self.codes(dict(sample(2), polarity_set=2, trial={}))
        self.assertFalse(self.s.snapshot()["flight"]["ack_seen"])
        self.codes(dict(sample(2), polarity_ack={"boot": 3, "epoch": 4, "mask": 2}))
        self.codes(sample(2, control_epoch=5))
        self.assertFalse(self.s.snapshot()["flight"]["ack_seen"])

    def test_edges_held_release_short_and_arm_are_distinct(self):
        p = {"connected": True, "neutral": True, "options": True, "pad_r1": False}
        row = dict(sample(), input=p)
        self.assertIn("OPTIONS_HELD", self.codes(row))
        p["options"] = False
        self.t += 0.02
        self.assertNotIn("OPTIONS_HELD", self.codes(row))
        p["options"] = True
        self.t += 0.02
        self.codes(row)
        self.codes(row)
        self.assertEqual(self.s.snapshot()["diagnosis"]["input"]["edges"], 1)
        p["options"] = False
        self.t += 0.009
        self.codes(row)
        self.assertIn("短押し", self.s.snapshot()["diagnosis"]["input"]["event"])
        self.t += 0.02
        p.update(options_event=True, duration_ms=5)
        self.assertIn("MISSED_EDGE", self.codes(row))
        p["options_event"] = False
        self.assertNotIn("MISSED_EDGE", self.codes(dict(row, mode_req=1)))
        p.update(connected=False)
        self.assertIn("COMMAND_STALE", self.codes(row))
        p.update(connected=True, options=True)
        self.assertIn("OPTIONS_HELD", self.codes(row))
        row["central"]["boot_id"] = 7
        self.codes(row)
        self.assertEqual(self.s.snapshot()["diagnosis"]["input"]["edges"], 0)

    def test_multitrial_physical_vs_synthetic_r1_and_stale_seq(self):
        p = {"connected": True, "neutral": False, "pad_r1": True, "extra": True, "circle": True, "seq": 1}
        row = dict(sample(2), input=p, trial={"scenario": "multi"})
        self.assertTrue({"NON_NEUTRAL", "R1_INHIBIT", "EXTRA_BUTTON", "CIRCLE"} <= set(self.codes(row)))
        p.update(neutral=True, pad_r1=False, r1=True, extra=False, circle=False, seq=2)
        self.assertEqual(self.codes(row), [])
        self.t += 0.149
        self.assertNotIn("COMMAND_STALE", self.codes(row))
        self.t += 0.001
        self.assertIn("COMMAND_STALE", self.codes(row))
        p.update(seq=3, r1=False)
        self.assertNotIn("R1_WAIT", self.codes(row))
        row["trial"] = {}
        self.assertIn("R1_WAIT", self.codes(row))
        self.assertIn("COMMAND_STALE", self.codes(sample(3, command_age_ms=150)))

    def test_manual_rehold_and_expiry(self):
        pad = {"connected": True, "neutral": True, "options": False, "r1": False}
        row = dict(sample(2), input=pad)
        self.codes(row)
        pad.update(neutral=False, r1=True)
        self.assertIn("R1_NEUTRAL", self.codes(row))
        pad.update(neutral=True)
        self.assertNotIn("R1_NEUTRAL", self.codes(row))
        self.t += 0.16
        self.assertFalse(self.s.snapshot()["diagnosis"]["input"]["released"])

    @unittest.skipUnless(shutil.which("node"), "Recorder UI test requires Node")
    def test_ui_disconnect_theta_truncation_and_gap_escaping(self):
        row = sample(5, op_reason=7, drive1_sequence_gaps="<em>unknown</em>")
        row["upper"] = {"theta_rad": 0, "z_m": 0.1, "r_m": 0.2}
        self.codes(row)
        data = self.s.snapshot()
        data["replay"] = {"id": "demo", "time_s": 1, "duration_s": 2, "truncated": True}
        subprocess.run(
            ["node", "test_recorder_ui.js"], cwd=HERE, input=json.dumps(data), text=True, check=True
        )

    def test_physical_monitor_loss_falls_back_to_command_only(self):
        physical = self.s.flight.physical
        physical.observe({"connected": True, "pad_r1": True, "neutral": True}, self.t)
        row = dict(
            sample(2), trial={"scenario": "multi"}, input={"connected": True, "r1": True, "neutral": True}
        )
        self.assertIn("R1_INHIBIT", self.codes(row))
        self.t += 0.150
        self.assertEqual(self.codes(row), [])
        self.assertIn("物理入力の監視が停止", " ".join(self.s.snapshot()["diagnosis"]["notes"]))
        physical.observe({"connected": False}, self.t)
        self.assertEqual(self.codes(row), [])
        self.assertTrue(self.s.snapshot()["flight"]["physical_lost"])
        self.t += 0.15
        self.assertIn("COMMAND_STALE", self.codes(sample(2)))
        self.s.reset()
        self.s.flight.physical.observe({"connected": False}, self.t)
        self.assertIn("COMMAND_STALE", self.codes(sample(2)))


class ObserverTests(unittest.TestCase):
    def setUp(self):

        self.e = NS(
            EV_KEY=1,
            EV_SYN=0,
            SYN_DROPPED=3,
            BTN_START=315,
            BTN_TR=311,
            BTN_TL=310,
            BTN_EAST=305,
            ABS_X=0,
            ABS_Y=1,
            ABS_RX=3,
            ABS_RY=4,
            ABS_HAT0X=16,
            ABS_HAT0Y=17,
        )
        self.press = NS(type=1, code=315, value=1, timestamp=lambda: 1.0)
        self.release = NS(type=1, code=315, value=0, timestamp=lambda: 1.008)
        self.queue = [[self.press], [self.release]]

        def read():
            if not self.queue:
                raise BlockingIOError
            return self.queue.pop(0)

        def active_keys():
            self.queue.clear()  # EVIOCGKEY flushes pending EV_KEY events on this reader
            return [311, 309]

        self.dev = NS(active_keys=active_keys, read=read, absinfo=lambda _: NS(min=-1, max=1, value=0))

    def test_evdev_press_and_release_between_polls(self):
        p = pad_sample(self.dev, self.e)
        self.assertEqual((p["pad_r1"], p["extra"], p["duration_ms"]), (True, [309], 8))
        self.assertTrue(p["options_event"])
        self.assertFalse(p["options"])

    def test_dropped_events_resync_without_inventing_a_tap(self):
        self.queue.insert(1, [NS(type=self.e.EV_SYN, code=self.e.SYN_DROPPED)])
        p = pad_sample(self.dev, self.e)
        self.assertTrue(p["connected"])
        self.assertTrue(p["pad_r1"])
        self.assertNotIn("options_event", p)

    def test_evdev_reader_is_bounded_even_if_always_readable(self):
        self.dev.read = Mock(return_value=[self.press, self.release])
        self.assertTrue(pad_sample(self.dev, self.e)["options_event"])
        self.assertLessEqual(self.dev.read.call_count, 8)

        def flood():
            yield from [self.press] * 512
            self.fail("event budget exhausted")

        self.dev.read = flood
        self.assertTrue(pad_sample(self.dev, self.e)["connected"])

    def test_device_discovery_retries_oserror(self):
        self.dev.close = Mock()
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        stop.wait.side_effect = [False, True]
        with (
            patch.dict(sys.modules, {"evdev": NS(ecodes=self.e)}),
            patch("tools.linux.v3_preflight.find_dualsense", side_effect=[OSError(), self.dev]) as find,
        ):
            observe_pad(HealthStore(), stop)
        self.assertEqual(find.call_count, 2)
        self.dev.close.assert_called_once()

    def test_bad_ros_callback_does_not_disable_subscription(self):
        store = HealthStore()
        callback = ros_callback(store, threading.Event(), "/cmd/mode_req", "UInt8MultiArray")
        callback(b"bad", {"source_timestamp": time.time_ns()})
        self.assertEqual(store.snapshot()["events"][0]["category"], "OBSERVE")
        callback(b"\0\1\0\0" + pack("IIIB", 0, 0, 1, 1), {"source_timestamp": time.time_ns()})
        self.assertEqual(store.snapshot()["flight"]["request"], "ARM")


class GeometryTests(unittest.TestCase):
    def test_zero_theta_is_unmeasured_and_z_r_still_available(self):
        store = HealthStore()
        for theta in (0.0, -math.pi):
            store.ingest_monitor_v1_snapshot(
                dict(sample(2), upper={"z_m": 0.12, "r_m": 0.19, "theta_rad": theta})
            )
            s = store.snapshot()
            self.assertEqual(s["flight"]["arm"]["theta_measured"], theta != 0)
            self.assertEqual(s["central"]["upper"]["z_m"], 0.12)
            self.assertEqual(s["central"]["upper"]["r_m"], 0.19)

    def test_config_and_joints(self):
        m = model()
        self.assertEqual(len(m["field"]["timber"]), 16)
        self.assertAlmostEqual(m["radius"], 0.0325)
        for v, a in zip(m["modules"], (60, -60, 180)):
            self.assertAlmostEqual(math.hypot(v["x"], v["y"]), 0.25)
            self.assertAlmostEqual(math.degrees(v["azimuth"]), a)
        p = arm_points(-math.pi, 0, 0.1, 1)
        self.assertAlmostEqual(p["cup"][2], 0.264392, places=5)
        self.assertAlmostEqual(p["cup"][1], 0.329974, places=5)
        q = arm_points(-math.pi, 0.1, 0.1, 2)
        self.assertAlmostEqual(q["cup"][2] - p["cup"][2], 0.1, places=5)
        self.assertAlmostEqual(q["jaw"][1] - p["jaw"][1], -0.06, places=5)
        r = arm_points(-math.pi, 0, 0.2, 1)
        self.assertAlmostEqual(r["cup"][1] - p["cup"][1], -0.1, places=5)
        r = arm_points(-math.pi / 2, 0, 0.1, 1)
        self.assertAlmostEqual(r["cup"][0], -p["cup"][1], places=5)

    def test_lidar_wheels_and_gap(self):
        pts = scan_points(
            {
                "angle_min": 0,
                "angle_increment": math.pi / 2,
                "range_max": 10,
                "ranges": [1, 2, None, math.inf, 15],
            }
        )
        self.assertEqual(pts, [[1.275, 0.0], [0.275, -2.0]])
        out = wheel_step([0, 0, math.pi / 2], [0, 1, 1], 0.01)
        self.assertAlmostEqual(out[1], 0.01)
        out = wheel_step([0, 0, 0], [0.2, 0.08, -0.08], 0.1)
        self.assertEqual(out, [0, 0, 0.1])
        s = HealthStore()
        for t in (1, 20001, 40001, 200001):
            row = dict(sample(), sysid={"j4_m_s": 0, "j5_m_s": 1, "j6_m_s": 1, "t_central_us": t})
            s.ingest_monitor_v1_snapshot(row)
            p = s.snapshot()["flight"]["poses"]["wheel_pose"]
            self.assertAlmostEqual(p["pose"][0], 1 if t == 200001 else 1 + (t - 1) * 1e-6)

    @unittest.skipUnless(shutil.which("node"), "JS geometry test requires Node")
    def test_projection_and_frame_registration(self):
        subprocess.run(
            [
                "node",
                "-e",
                """
const assert=require('node:assert/strict'), m=require('./flight.js');
const p=m.project([1,2,0],Math.PI/2,.7,3,800,400);
assert.deepEqual(p([1,2,0]),[400,216,3]);
assert(p([2,2,0])[0]>400 && p([1,2,1])[1]<216);
const [x,y,t]=m.relative([1,3,Math.PI/2],[1,2,Math.PI/2],[4,6,0]);
assert(Math.abs(x-5)<1e-10 && Math.abs(y-6)<1e-10 && t===0);
assert(Math.abs(m.angleBetween(Math.PI-.1,-Math.PI+.1,.5)-Math.PI)<1e-10);
assert(Math.abs(m.angleBetween(0,0,.5,-4*Math.PI)+2*Math.PI)<1e-10);
""",
            ],
            cwd=HERE,
            check=True,
        )


def pack(fmt, *v):
    return struct.pack("<" + fmt, *v)


def string(b):
    return pack("I", len(b)) + b


def record(op, b):
    return pack("BQ", op, len(b)) + b


def bag(path):
    # CDR1, ROS 2 UInt64MultiArray, String and LaserScan in an uncompressed chunk.
    header = pack("iI", 1, 2) + string(b"lidar_link\0") + b"\0"
    scan = header + pack("7fI3fI", 0, math.pi, math.pi / 2, 0, 0, 0.02, 10, 3, 1, 2, math.inf, 0)
    payloads = [
        ("/central/state", "UInt64MultiArray", pack("4I6Q", 0, 0, 6, 0, 42, 4, 0, 0, 77, 3)),
        ("/odom", "String", string(b'{"x_m":1,"y_m":2,"yaw_rad":0}\0')),
        ("/scan", "LaserScan", scan),
        ("/cmd/mode_req", "UInt8MultiArray", pack("IIIB", 0, 0, 1, 1)),
        ("/trial/status", "String", string(b'{"phase":"aborted","reason":"operator timeout"}\0')),
    ]
    block = b""
    for i, (topic, name, data) in enumerate(payloads, 1):
        block += record(
            3, pack("H", i) + string(("pkg/msg/" + name).encode()) + string(b"ros2msg") + string(b"")
        )
        block += record(4, pack("HH", i, i) + string(topic.encode()) + string(b"cdr") + string(b""))
        t = 1700000000000000000 + i * 10**7
        block += record(5, pack("HIQQ", i, 0, t, t) + b"\0\1\0\0" + data)
    path.write_bytes(
        MAGIC
        + record(1, string(b"ros2") + string(b"test"))
        + record(6, pack("QQQI", 0, t, len(block), 0) + string(b"") + pack("Q", len(block)) + block)
        + record(15, pack("I", 0))
        + record(2, pack("QQI", 0, 0, 0))
        + MAGIC
    )


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.local = self.root / ".local"
        self.local.mkdir()
        self.store = HealthStore()
        self.manager = SourceManager(self.store)

    def test_mcap_cdr_and_jump(self):
        path = self.local / "demo.mcap"
        bag(path)
        timeline = Timeline(path)
        timeline.seek(self.store, 0.03)
        s = self.store.snapshot()
        self.assertEqual(s["flight"]["scan"]["points"], [[1.275, 0], [0.275, -2]])
        self.assertEqual(s["central"]["boot_id"], 3)
        self.assertEqual(s["diagnosis"]["request"], "ARM")
        self.assertEqual(s["diagnosis"]["input"]["arm_age_ms"], 0)
        self.assertFalse(s["diagnosis"]["input"]["observed"])
        self.assertEqual(timeline.markers[-1]["kind"], "anomaly")
        self.assertEqual(timeline.duration, 0.04)
        timeline.seek(self.store, 0.04)
        self.assertIn("operator timeout", self.store.snapshot()["diagnosis"]["banner"])
        timeline.seek(self.store, 0)
        self.assertFalse(self.store.snapshot()["flight"]["scan"]["fresh"])
        self.assertFalse(self.store.snapshot()["flight"]["trial"])

    def test_wire_r1_is_not_a_physical_button(self):
        payload = link.LAYOUT[link.TELEOP_INPUT].pack(5, 7, link.CONNECTED | link.R1 | link.NEUTRAL, 0, 0, 0)
        v = decode_topic(
            "/cmd/teleop_input",
            "ByteMultiArray",
            "cdr",
            b"\0\1\0\0" + pack("III", 0, 0, len(payload)) + payload,
        )
        self.assertTrue(v["input"]["r1"])
        self.assertNotIn("pad_r1", v["input"])
        self.assertEqual(v["input"]["age_ms"], 7)

    def test_legacy_host_arrays_and_feedback(self):
        row = trial_sample(
            {
                "t": 5,
                "phase": "turn",
                "state": [3, 0, 1, 0],
                "boot": 21,
                "epoch": 2,
                "mask": 2,
                "input": [False, False, False, [0, 0, 0]],
                "pad_r1": False,
                "host_r1": True,
                "preset": "hold",
                "imu_odom": [1000] + [0.0] * 12 + [13],
                "odometry": [1000, 1, 2, 0.3, 0, 0, 0],
                "drive": [1000, 45, 0, 0, 60, 0, 0, -1000, 2000, 0, 0, 0, 0, 63, 63, 63] + [0] * 10,
            }
        )
        self.store.ingest_monitor_v1_snapshot(row)
        s = self.store.snapshot()
        self.assertEqual(s["diagnosis"]["blockers"], [])
        self.assertAlmostEqual(s["units"][0]["state"]["wheel_rpm"], 60)
        self.assertEqual(s["units"][0]["total_current_a"], 3)
        self.assertTrue(s["flight"]["poses"]["wheel_pose"]["fresh"])

    def test_clock_freezes_seek_across_checkpoint_and_reset(self):
        path = self.local / "samples.jsonl"
        with path.open("w") as f:
            for i in range(501):
                row = dict(
                    sample(3),
                    t_ns=1700000000000000000 + i * 10000000,
                    input={
                        "connected": True,
                        "neutral": True,
                        "options": i % 100 == 5,
                        "seq": i,
                        "r1": True,
                    },
                )
                row["sysid"] = {"t_central_us": i * 10000, "j4_m_s": 0, "j5_m_s": 1, "j6_m_s": 1}
                f.write(json.dumps(row) + "\n")
        timeline = Timeline(path)
        timeline.seek(self.store, 2.35)
        s = self.store.snapshot()
        self.assertEqual(s["diagnosis"]["input"]["edges"], 3)
        self.assertAlmostEqual(s["flight"]["poses"]["wheel_pose"]["pose"][0], 3.35)
        timeline.seek(self.store, 5)
        timeline.seek(self.store, 0.1)
        timeline.seek(self.store, 2.35)
        self.assertEqual(s["flight"], self.store.snapshot()["flight"])
        self.assertEqual(s["diagnosis"], self.store.snapshot()["diagnosis"])

    def test_http_offline_controls_discovery_and_rejections(self):
        path = self.local / "run.mcap"
        bag(path)
        outside = self.root / "outside.jsonl"
        outside.write_text("{}\n")
        (self.local / "escape.jsonl").symlink_to(outside)
        with (
            patch("app.REPO_ROOT", self.root),
            patch("sources.REPO_ROOT", self.root),
            ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.store, self.manager)) as http,
        ):
            thread = threading.Thread(target=http.serve_forever, args=(0.01,))
            thread.start()

            def call(route, body=None):
                url = f"http://127.0.0.1:{http.server_port}" + route
                with urlopen(
                    Request(url, data=json.dumps(body).encode() if body is not None else None), timeout=3
                ) as r:
                    return json.load(r) if route.startswith("/api/") else r.read()

            try:
                self.assertEqual(len(call("/api/model")["modules"]), 3)
                self.assertIn(b"perspective", call("/"))
                self.assertNotIn(b"https://", call("/flight.js"))
                self.assertEqual(call("/traces.js"), (HERE / "traces.js").read_bytes())
                self.assertEqual([x["path"] for x in call("/api/sources")["logs"]], [str(path)])
                for route, body, code in [
                    ("/api/source", {"mode": "log", "path": str(self.local / "escape.jsonl")}, 400),
                    ("/api/source", {"mode": "log", "path": str(path), "replay": False}, 400),
                    ("/api/replay", {"action": "play"}, 409),
                    ("/api/source", [], 400),
                ]:
                    with self.assertRaises(HTTPError) as e:
                        call(route, body)
                    self.assertEqual(e.exception.code, code)
                call("/api/source", {"mode": "log", "path": str(path), "replay": True})
                for _ in range(100):
                    if call("/api/replay"):
                        break
                    time.sleep(0.01)
                self.assertGreater(len(call("/api/replay")["markers"]), 1)
                meta = call("/api/replay?trace=1")
                self.assertTrue(meta["drive_trace"])
                self.assertEqual(meta["id"], call("/api/replay")["id"])
                self.assertNotIn("drive_trace", call("/api/replay"))
                self.assertNotIn("drive_trace", call("/api/state")["replay"])
                self.assertNotIn("drive_trace", call("/api/replay", {"action": "pause"}))
                with self.assertRaises(HTTPError) as stale:
                    call("/api/replay", {"action":"seek", "time_s":0, "id":"different-recording"})
                self.assertEqual(stale.exception.code, 409)
                for action, params in [
                    ("pause", {}),
                    ("speed", {"speed": 0.5}),
                    ("seek", {"time_s": 0.01}),
                    ("pause_on_anomaly", {"enabled": True}),
                    ("play", {}),
                ]:
                    call("/api/replay", dict(action=action, **params))
                time.sleep(0.15)
                self.assertFalse(call("/api/state")["replay"]["playing"])
                self.assertEqual(call("/api/replay", {"action": "jump", "kind": "anomaly"})["time_s"], 0.04)
                self.assertLess(
                    call("/api/replay", {"action": "jump", "kind": "state", "previous": True})["time_s"],
                    0.04,
                )
                for body in (
                    {"action": "seek", "time_s": math.inf},
                    {"action": "speed", "speed": 0},
                    {"action": "invalid"},
                ):
                    with self.assertRaises(HTTPError) as e:
                        call("/api/replay", body)
                    self.assertEqual(e.exception.code, 400)
                call("/api/source", {"mode": "idle"})
                self.assertIsNone(call("/api/replay"))
                self.assertIsNone(call("/api/replay?trace=1"))
                self.assertIsNone(call("/api/state")["replay"])
            finally:
                self.manager.stop()
                http.shutdown()
                thread.join()

    def test_publication_overlap_does_not_pause_anomaly_view(self):
        path = self.local / "start.jsonl"
        rows = [
            dict(sample(state), t=t) for state, t in ((1, 0.0), (2, 0.01), (2, 0.03), (2, 0.05), (3, 0.09))
        ]
        for i in (0, 1, 3, 4):
            rows[i]["wheels"][0]["unit_state"] = 60
        path.write_text("".join(json.dumps(row) + "\n" for row in rows))
        t = Timeline(path)
        self.assertEqual([m["time_s"] for m in t.markers if m["kind"] == "anomaly"], [0.05])
        t.seek(self.store, 0.01)
        self.assertIn("V2_OUTPUT", self.store.snapshot()["diagnosis"]["banner"])

    def test_jsonl_topics_timestamps_and_pause(self):
        p = self.local / "topics.jsonl"
        p.write_text(
            '{"metadata":"test"}\ninvalid\n'
            + '{"t_ns":1700000000000000000,"topic":"/odom","data":{"x_m":1,"y_m":0,"yaw_rad":0}}\n'
            + '{"t_ns":1700000000040000000,"topic":"/odom/f405_raw","data":{"x_m":2,"y_m":0,"yaw_rad":0}}\n'
        )
        t = Timeline(p)
        self.assertEqual(t.estimated, 1)
        self.assertAlmostEqual(t.duration, 0.06)
        t.seek(self.store, 0.04)
        self.assertFalse(self.store.snapshot()["flight"]["poses"]["raw_pose"]["fresh"])
        t.seek(self.store, 0.06)
        snapshot = self.store.snapshot()
        self.assertEqual(snapshot["flight"]["poses"]["raw_pose"]["pose"][0], 2)
        self.assertEqual(snapshot["flight"]["poses"]["odom"]["age_ms"], 40)
        self.assertEqual(self.store.snapshot()["flight"], snapshot["flight"])

    def test_invalid_mcap_is_visible(self):
        p = self.local / "bad.mcap"
        p.write_bytes(b"invalid")
        self.manager.start_log(p)
        self.manager.current.thread.join(1)
        self.assertEqual(self.store.snapshot()["connection_state"], "error")
        self.manager.stop()

    def test_mcap_recovers_before_partial_last_record_header_or_footer(self):
        p = self.local / "power-cut.mcap"
        bag(p)
        complete = p.read_bytes()
        self.assertFalse(Timeline(p).truncated)
        # DataEnd header, DataEnd body and final magic respectively.
        for lost in (47, 39, 1):
            with self.subTest(lost=lost):
                p.write_bytes(complete[:-lost])
                t = Timeline(p)
                self.assertTrue(t.truncated)
                self.assertEqual(len(t.rows), 5)
                t.seek(self.store, t.duration)
                self.assertIn("operator timeout", self.store.snapshot()["diagnosis"]["banner"])
        self.manager.start_log(p)
        try:
            for _ in range(100):
                if self.manager.replay_control() is not None:
                    break
                time.sleep(0.01)
            self.assertTrue(self.manager.replay_control()["truncated"])
            self.assertTrue(self.store.snapshot()["replay"]["truncated"])
        finally:
            self.manager.stop()

    def test_jsonl_rewind_restores_preparing_and_battery_state(self):
        path = self.local / "prepare.jsonl"
        samples = [
            dict(sample(control_epoch=epoch), power={"battery_v": v}, t=t)
            for t, epoch, v in [
                (0, 1, 24.0),
                (0.1, 2, 21.0),
                (0.5, 2, 21.0),
                (2.1, 2, 21.0),
                (2.3, 2, 21.2),
                (5, 2, 21.3),
            ]
        ]
        path.write_text("".join(json.dumps(row) + "\n" for row in samples))
        t = Timeline(path)
        self.assertTrue(any(m["kind"] == "state" and "PREPARING" in m["label"] for m in t.markers))
        self.assertFalse(any(m["kind"] == "anomaly" and "READY待ち" in m["label"] for m in t.markers))
        for at, primary in [
            (2.3, "BATTERY_CRITICAL"),
            (0.5, "PREPARING"),
            (5, "OPTIONS_WAIT"),
            (0, "OPTIONS_WAIT"),
        ]:
            t.seek(self.store, at)
            self.assertEqual(self.store.snapshot()["diagnosis"]["blockers"][0]["code"], primary)

    def test_usb_hello_then_state_fast_preserves_preparing_after_reason(self):
        for prev_reason in (1, 8):
            now = [100.0]
            store = HealthStore(clock=lambda now=now: now[0])

            def feed(k, *vals, rx_time, now=now, store=store):
                now[0] = rx_time
                layout = link.LAYOUT[k]
                store.ingest_v3_packet(k, layout.unpack(layout.pack(*vals)), rx_time=rx_time)

            # Previous stop/timeout left a non-zero op_reason in OFF.
            # HELLO layout: (proto, build_id, constants_hash, boot_id, control_epoch)
            feed(link.HELLO, 1, 42, 0, 10, 1, rx_time=100.0)
            feed(link.STATE_FAST, 100, 0, 0, 0, 0, 0, 0, 0, prev_reason, 0, 0, 1, rx_time=100.0)
            # Accepted start sends HELLO (new epoch) before STATE_FAST clears op_reason.
            feed(link.HELLO, 1, 42, 0, 10, 2, rx_time=100.2)
            feed(link.STATE_FAST, 105, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 2, rx_time=100.5)
            snap = store.snapshot()
            self.assertTrue(snap["flight"]["preparing"], f"prev_reason={prev_reason}")
            self.assertEqual(snap["diagnosis"]["blockers"][0]["code"], "PREPARING")


if __name__ == "__main__":
    unittest.main()
