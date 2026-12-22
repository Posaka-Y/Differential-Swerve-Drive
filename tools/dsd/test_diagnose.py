import contextlib
import io
import json
import math
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tools.bagpack.test_bagpack import synthetic
from tools.link import dsd_link as link
from . import source, test_readiness
from .__main__ import main
from .diagnose import diagnose_live, diagnose_path, fields, render_diagnosis
from .explain import decode, name
from .telemetry import Telemetry


def sample(ms=0, op=0, phase=1, error=0):
    fixture = test_readiness.Logic()
    fixture.setUp()
    s = fixture.snap
    s["central"].update(op_state=op, central_time_us=10000000+ms*1000)
    s["rotation"] = [0, 123, 2, phase, 0, error, 0, 0, 0, 0]
    fields(s).update(op_reason="7" if op == 5 else "0", motor_en=int(0 < op < 5))
    s["power"].update(battery_v=23, battery_a=.5, aux_v=22, aux_a=.25, usb_drops=1)
    for i, w in enumerate(s["wheels"]):
        w.update(unit_state=60 if ms >= 1692+i*20 and op else 36,
                 wheel_rad_s=-math.tau if op == 3 else 0, motor_current_a=1.25,
                 steer_rad=.5 if op == 3 else 0)
    return s


class Diagnosis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def run_cli(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main(list(args))
        self.assertEqual(rc, 0, buf.getvalue())
        if "--json" in args:
            self.assertLess(len(buf.getvalue().encode()), 2048)
            return json.loads(buf.getvalue())
        return buf.getvalue()

    def log(self, rows):
        path = self.path / "samples.jsonl"
        path.write_text("".join(json.dumps(s)+"\n" for s in rows))
        return path

    def test_codes(self):
        self.assertEqual(name("drive_fault", 1), "INIT_MOTION/AMT")
        self.assertEqual(name("drive_fault", 0), "OK")
        self.assertEqual(name("rotation_phase", 3), "AwaitHold")
        self.assertEqual(name("odom_tx_fault_reason", 7), "LATE")
        self.assertEqual(name("odom_fault_cause", 6), "IMU_INVALID|GAP_50MS")
        self.assertEqual(name("mismatch", 20), "TAG_MISMATCH|STALE_STATE")
        self.assertIn("UNKNOWN", decode("degraded", 8)["name"])
        data = self.run_cli("explain", "--drive-state", "0x3c", "--drive-fault", "10", "--json")
        self.assertIn("MOTORS", data["drive_state"]["name"])
        self.assertEqual(data["drive_fault"]["name"], "TIMEOUT")

    def test_snapshot(self):
        samples = {}
        def feed(k, *args):
            fmt = link.LAYOUT[k]
            samples[k] = time.monotonic(), fmt.unpack(fmt.pack(*args))
        feed(link.HELLO, 1, 2, 3, 4, 5)
        feed(link.STATE_FAST, *([0]*12))
        feed(link.DRIVE_STATE, 1, 10, 20, 30, 60, -120, 30, -100, 200,
             300, -400, 500, 600, *range(13))
        feed(link.POWER_DIAG, 1, 24, 23, 2, 1, *range(14))
        s = source.snapshot(samples, Telemetry("serial"), None, link.Decoder())
        w = s["wheels"][1]
        self.assertAlmostEqual(w["wheel_rad_s"], -2*math.tau)
        self.assertEqual((w["current_a_a"], w["current_b_a"]), (.3, -.4))
        self.assertAlmostEqual(w["motor_current_a"], .7)
        self.assertEqual((w["unit_state"], w["fault_code"]), (1, 4))
        self.assertEqual([s["power"][k] for k in ("battery_v", "aux_v", "battery_a",
                                                  "aux_a", "usb_drops", "can_drops")],
                         [24, 23, 2, 1, 0, 1])

    def test_serial_stream(self):
        usb = Mock()
        now = [0.]
        def read_ready(*args):
            now[0] += .01
            return ([usb], [], [])
        def frame(k, *args):
            return link.encode(k, 1, link.LAYOUT[k].pack(*args))
        hello = frame(link.HELLO, 1, 2, source.CONSTANTS_HASH, 4, 5)
        state = frame(link.STATE_FAST, *([0]*12))
        serial = Mock()
        serial.Serial.return_value = usb
        with patch.dict("sys.modules", serial=serial), patch.object(source, "tty_path", return_value=True), \
                patch("time.monotonic", side_effect=lambda: now[0]), \
                patch("select.select", side_effect=read_ready), \
                patch("os.read", side_effect=lambda *_: hello+state if now[0] == .01 else state):
            with source.LinkSession("mock", .1) as session:
                for _ in range(8):
                    s = session.poll()
                    self.assertNotIn("previous", s["previous"])
        serial.Serial.assert_called_once()
        usb.close.assert_called_once()
        kinds = [link.decode(c.args[0]).type for c in usb.write.call_args_list]
        self.assertEqual(kinds, [link.HELLO]+[link.TIME_SYNC]*8)

    def test_first_stream_window(self):
        def frame(kind, *values):
            return link.encode(kind, 1, link.LAYOUT[kind].pack(*values))

        def ready(*args):
            nonlocal tick
            tick += 1
            self.assertLess(tick, 250)
            return ([reader], [], [])

        def read(*args):
            us = tick * 10000
            data = frame(link.STATE_FAST, us, *([0]*11))
            if tick == 1:
                data = frame(link.HELLO, 1, 2, source.CONSTANTS_HASH, 4, 5) + data
            if diagnostics and tick >= 80 and tick % 10 == 0:
                data += frame(link.POWER_DIAG, us, 24, 23, 2, 1, *range(14))
            if diagnostics and tick in (95, 195):
                data += frame(link.ODOM_LINK_DIAG, us, 0, 0, 0, tick // 100, 0)
            return data

        for diagnostics in (True, False):
            tick, reader = 0, Mock()
            with patch("time.monotonic", side_effect=lambda: tick / 100), \
                    patch("select.select", side_effect=ready), patch("os.read", side_effect=read):
                s = next(source._stream(reader, reader, "serial" if diagnostics else "pipe", .2))
            self.assertIn(tick, (210, 211) if diagnostics else (240, 241))
            self.assertGreaterEqual(s["window_ms"], 1150)
            self.assertEqual(s["previous"]["power"].get("battery_v"), 24 if diagnostics else None)
            self.assertEqual(diagnose_live(s)["drops"]["odom"], 1 if diagnostics else None)

    def test_live(self):
        for op in (0, 2):
            self.assertEqual(diagnose_live(sample(1752, op))["verdict"], "OK")
        s = sample(2000, 5)
        s["wheels"][0]["fault_code"] = 10
        self.assertEqual(diagnose_live(s)["verdict"], "FAULT(動力OFF確認済み)")
        self.assertIn("TIMEOUT → Central Configuration", render_diagnosis(diagnose_live(s)))
        fields(s)["motor_en"] = 1
        self.assertEqual(diagnose_live(s)["verdict"], "FAULT(要電源確認)")
        fields(s)["motor_en"] = 0
        s["diagnostics"]["fresh"] = False
        self.assertEqual(diagnose_live(s)["verdict"], "FAULT(要電源確認)")

    def test_history_and_active(self):
        s = sample()
        fields(s).update(odom_fault_cause="6", odom_tx_fault_reason="7")
        self.assertEqual(diagnose_live(s)["verdict"], "OK")
        fields(s).update(drive2_mismatch="4", degraded_flags="32768")
        card = render_diagnosis(diagnose_live(s))
        for text in ("TAG_MISMATCH", "ESTIMATOR_FATAL", "IMU_INVALID", "LATE"):
            self.assertIn(text, card)

    def test_turn_power(self):
        rows = [sample(-100)] + [sample(t, 1, 2) for t in (0, 1692, 1712, 1732)]
        rows.extend(sample(t, 2, 3) for t in (1752, 1900, 1980))
        rows.append(sample(2000, 5, 8, 2))
        rows[-1]["wheels"][2]["fault_code"] = 10
        rows.append(sample(2200))
        self.log(rows)
        (self.path / "preflight.json").write_text("{}")
        r = self.run_cli("diagnose", str(self.path), "--json")
        self.assertEqual(r["schema"], "dsd-diagnosis/1")
        self.assertEqual(r["wake_ms"], [1692, 1712, 1732])
        self.assertEqual((r["ready_ms"], r["first_fault_ms"]), (1752, 2000))
        self.assertEqual([v[0] for v in r["pre_fault"]], [1900, 1980])
        self.assertIn("D3 TIMEOUT", r["causes"])
        self.assertIn("PREPARE", render_diagnosis(r))

    def test_incomplete_turn_power(self):
        rows = [sample(0, 2, 3)]
        r = diagnose_path(self.log(rows))
        self.assertEqual(r["verdict"], "FAULT(要電源確認)")
        self.assertIn("完了未記録・出力状態残存", r["causes"])
        self.assertIn("現地で動力遮断を確認", r["actions"])
        r = diagnose_path(self.log(rows + [sample(50)]))
        self.assertEqual(r["verdict"], "WARN")
        self.assertIn("完了未記録・途中終了", r["causes"])
        self.assertIn("ライブ状態で現在の動力・異常を確認", r["actions"])

    def test_abort_final_state(self):
        for op, error, fault in [(4, 1, 0), (4, 3, 0), (5, 1, 0), (4, 1, 10), (4, 4, 0)]:
            aborted = sample(50, op, 8, error)
            aborted["wheels"][0]["fault_code"] = fault
            final = sample(100)
            rows = [sample(0, 1, 2), aborted, final]
            r = diagnose_path(self.log(rows))
            hard = op == 5 or fault or error == 4
            self.assertEqual(r["verdict"], "FAULT(動力OFF記録あり)" if hard else "WARN(中止・動力OFF記録あり)")
            self.assertNotIn("記録後の動力状態を現地確認", r["actions"])
            final["wheels"][0]["fresh"] = False
            r = diagnose_path(self.log(rows))
            self.assertEqual(r["verdict"], "FAULT(要電源確認)")
            self.assertEqual(r["actions"][0], "記録後の動力状態を現地確認")

    def test_feedback_separate_from_command(self):
        row = sample(0, 3, 5)
        self.assertIn("電流返信の記録なし", render_diagnosis(diagnose_path(self.log([row]))))
        row["motor_frames"] = [dict(samples=[dict(unit=3, drive_boot=135,
            command_raw=[-11,12], feedback_raw=[8,-6])])]
        report = diagnose_path(self.log([row]))
        self.assertEqual(report["motor_peaks"], [dict(unit=3, boot=135, count=1,
                                                    cmd=[11,12], feedback=[8,6])])
        self.assertIn("指令[11, 12] 返信[8, 6]", render_diagnosis(report))

    def test_turn_lift(self):
        path = self.log([sample(0, 1, 2), sample(1800, 2, 3), sample(2200, 3, 5),
                         sample(2300, 4, 6), sample(2600, 0, 7)])
        (self.path / "result.json").write_text('{"kind":2,"motor_en":0}')
        r = diagnose_path(path)
        self.assertEqual(r["verdict"], "OK")
        self.assertEqual(r["drives"][0], dict(peak_rpm=60, peak_a=1.25, span_deg=28.648))
        self.assertEqual(r["power"]["aux_a"], [.25, .25])

    def test_abort(self):
        for code, label in [(1, "Cancelled"), (4, "SteerError"), (5, "WheelError")]:
            s = sample(50, 4, 8, code)
            s["power"].update(usb_drops=9, battery_v=20)
            r = diagnose_path(self.log([sample(0, 1, 2), s]))
            self.assertIn(label, r["causes"])
            self.assertEqual(r["drops"]["usb"], 8)
            self.assertIn("J511 <21.6V", r["causes"])

    def test_bag(self):
        p = self.path / "test.mcap"
        synthetic(p, 20)
        for path in (p, self.path):
            r = self.run_cli("diagnose", str(path), "--json")
            self.assertEqual(r["source"], "mcap")
            self.assertGreater(r["messages"], 0)

    def test_teleop_reasons(self):
        p = self.path / "teleop.mcap"
        p.touch()
        rows = [(0., "/central/state", {"op_reason": 1}), (.1, "/central/state", {"op_reason": 3}),
                (.2, "/state/drive", {"fault_code": [0]*3}), (.3, "/state/power", {"battery_v": 24})]
        with patch("tools.bagpack.digest.read", return_value=rows):
            r = diagnose_path(p)
            self.assertEqual((r["verdict"], r["causes"], r["actions"]), ("OK", [], []))
            rows.append((.4, "/state/power", {"battery_v": 20}))
            r = diagnose_path(p)
            for reason in (1, 3):
                self.assertIn("Central " + name("op_reason", reason), r["causes"])

    def test_partial_bag(self):
        p = self.path / "partial.mcap"
        p.touch()
        rows = [(0., "/state/drive", {"fault_code": [10, 0, 0]})]
        with patch("tools.bagpack.digest.read", return_value=rows):
            r = diagnose_path(p)
        self.assertIn("D1 TIMEOUT", r["causes"])
        self.assertIn("/state/power", r["missing"])
        self.assertIsNone(r["power"]["battery_v"])

    def test_off_requires_current_consistent_data(self):
        for key, value in (("boot_id", 999), ("control_epoch", 999)):
            s = sample(2000, 5)
            fields(s)[key] = value
            self.assertEqual(diagnose_live(s)["verdict"], "FAULT(要電源確認)")
        s = sample(2000, 5)
        s["wheels"][2]["unit_state"] |= 1
        self.assertEqual(diagnose_live(s)["verdict"], "FAULT(要電源確認)")

    def test_compact_long_record(self):
        rows = [sample(t, 1+t%2, 2) for t in range(200)]
        rows.append(sample(200, 5, 8, 4))
        r = self.run_cli("diagnose", str(self.log(rows)), "--json")
        self.assertTrue(r["truncated"])
        self.assertEqual(r["first_fault_ms"], 200)
        self.assertIn("SteerError", r["causes"])

    def test_monitor_cli(self):
        with patch(f"{__package__}.watch.acquire", return_value=("monitor", sample())), \
                patch(f"{__package__}.__main__.acquire", return_value=("monitor", sample())), \
                patch("time.sleep"):
            text = self.run_cli("watch", "--count", "2", "--no-clear")
            self.assertEqual(text.count("J511"), 2)
            self.assertNotIn("\033", text)
            self.assertIn("Off", self.run_cli("status", "--decode"))
            self.assertEqual(self.run_cli("diagnose", "--json")["state"], "Off")
