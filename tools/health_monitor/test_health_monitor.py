"""Unit and HTTP API tests for Robot Health Monitor."""
from __future__ import annotations

import json
import os
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from app import make_handler
from autostart_serve import list_global_ipv4, wait_for_ip
from sources import (
    CONSTANTS_HASH,
    CentralV3UsbSource,
    MonitorApiSource,
    SourceManager,
    find_active_test_log,
    link,
    parse_central_v2_stream,
)
from telemetry import (
    DIAG_STRUCT,
    INT16_MIN,
    INT32_MIN,
    STATE_STRUCT,
    HealthStore,
    decode_drive_diag,
    decode_drive_health,
    decode_drive_state,
    decode_fdcan_psr,
)

from mobile import serve


class FakeClock:
    def __init__(self, start: float = 100.0):
        self.t = start

    def __call__(self) -> float:
        return self.t


class TestTelemetryDecoders(unittest.TestCase):
    def test_fdcan_psr_decoding(self):
        self.assertEqual(decode_fdcan_psr(0)["state"], "OK")
        self.assertEqual(decode_fdcan_psr(1 << 6)["state"], "WARNING")
        self.assertEqual(decode_fdcan_psr(1 << 5)["state"], "ERROR_PASSIVE")
        bo = decode_fdcan_psr((1 << 7) | 3 | (5 << 8))
        self.assertEqual(bo["state"], "BUS_OFF")
        self.assertEqual(bo["lec"], "ACK_ERR")
        self.assertEqual(bo["dlec"], "BIT0_ERR")

    def test_drive_state_decode_and_invalid(self):
        raw = STATE_STRUCT.pack(
            0x11, 2, 0x22, 10, 9, 500_000,
            45_000, INT32_MIN, 120_000, 360_000, -360_000,
            0x3F, 0x3F, (1 << 2) | (1 << 4),
        )
        d = decode_drive_state(raw)
        self.assertAlmostEqual(d["steer_deg"], 45.0)
        self.assertIsNone(d["steer_rate_dps"])
        self.assertAlmostEqual(d["wheel_rpm"], 120.0)
        self.assertIn("OUTPUT_PERMITTED", d["status_list"])
        self.assertEqual(d["error_list"], ["M1_TIMEOUT", "OVER_TEMP"])

    def test_drive_diag_and_health(self):
        raw = DIAG_STRUCT.pack(
            1, 1, 2, 5, 1000,
            500, -400, 8192, INT16_MIN, 10, -10,
            24200, 52, 250, 125, 0,
            300, 450, 0xFFFF, 1000, 0x5, 0x7FFF,
        )
        d = decode_drive_diag(raw)
        self.assertAlmostEqual(d["m1_current_a"], 10.0, places=2)
        self.assertIsNone(d["m2_current_a"])
        self.assertAlmostEqual(d["bus_voltage_v"], 24.2)
        self.assertEqual(d["temp_c"], 52)
        self.assertAlmostEqual(d["hard_scale"], 0.5)
        self.assertIsNone(d["m2_age_ms"])
        self.assertEqual(d["constraint_list"], ["PLANNED_LIMIT", "ANTI_WINDUP"])

        h = decode_drive_health(bytes([10, 2, 20, 4, 0, 1, 15, 0]))
        self.assertEqual(h["central_tec"], 10)
        self.assertEqual(h["c620_busoff"], 1)

    def test_central_v2_mixed_stream_parser(self):
        odom_pkt = struct.pack("<BIHB8s", 0, 1234, 0x304, 8, b"\x01" * 8)
        drive_pkt = struct.pack("<BIHB", 1, 1235, 0x82B1, 4) + b"\xaa\xbb\xcc\xdd"
        json_line = b'{"monitor":2,"port":"both","can_ready":1}\n'
        buf = bytearray(odom_pkt + json_line + drive_pkt)
        items = list(parse_central_v2_stream(buf))
        self.assertEqual(len(buf), 0)
        self.assertEqual([i[0] for i in items], ["odom", "json", "drive"])
        self.assertEqual(items[0][2], 0x304)
        self.assertEqual(items[1][1]["monitor"], 2)
        self.assertEqual(items[2][2], 0x2B1)
        self.assertEqual(items[2][4], b"\xaa\xbb\xcc\xdd")


class TestHealthStoreAndServer(unittest.TestCase):
    def test_battery_holds_last_valid_readings_until_recovery(self):
        clk = FakeClock()
        store = HealthStore(clock=clk)
        good = {"port": "J511", "valid": True, "voltage_mv": 23200, "current_ma": 750}
        store.ingest_battery({"battery": [good], "led_voltage_pct": 62})
        store.ingest_battery({"battery": [{"port": "J511", "status": "I2C_TIMEOUT"}]})
        battery = store.snapshot()["battery"]
        self.assertIsNone(battery["led_voltage_pct"])
        self.assertEqual(battery["last_valid_pct"], 62)
        port = battery["ports"][0]
        self.assertFalse(port["valid"])
        self.assertEqual(port["status"], "I2C_TIMEOUT")
        self.assertEqual(port["held"], {"voltage_v": 23.2, "current_a": 0.75, "power_w": 17.4})

        store.ingest_battery({"battery": [good], "led_voltage_pct": 61})
        self.assertIsNone(store.snapshot()["battery"]["ports"][0]["held"])
        clk.t += 4
        battery = store.snapshot()["battery"]
        self.assertFalse(battery["fresh"])
        self.assertEqual(battery["last_valid_pct"], 61)
        self.assertEqual(battery["ports"][0]["held"]["voltage_v"], 23.2)

        store.reset("demo")
        self.assertIsNone(store.snapshot()["battery"]["last_valid_pct"])

    def test_health_alerts_and_recovery(self):
        clk = FakeClock(10.0)
        store = HealthStore(clock=clk)
        store.ingest_central_status({"monitor": 2, "can_ready": 1, "motor_en": 0, "estop_n": 0, "usb_fault_n": 1, "psr": 0})
        store.ingest_battery({
            "battery_v": 1, "led_voltage_pct": 85, "voltage_warning": "normal",
            "battery": [{"port": "J511", "valid": True, "status": "OK", "voltage_mv": 24400, "current_ma": 3500}],
        })
        snap = store.snapshot()
        self.assertEqual(snap["overall"], "HEALTHY")
        self.assertEqual(snap["alerts"], [])

        # Inject ESTOP + low battery
        store.ingest_central_status({"monitor": 2, "can_ready": 1, "motor_en": 0, "estop_n": 1, "usb_fault_n": 1, "psr": 0})
        store.ingest_battery({"battery_v": 1, "led_voltage_pct": 10, "voltage_warning": "critical", "battery": []})
        snap2 = store.snapshot()
        self.assertEqual(snap2["overall"], "FAULT")
        codes = {a["code"] for a in snap2["alerts"]}
        self.assertIn("ESTOP", codes)
        self.assertIn("BATT_CRITICAL", codes)

    def test_field_panel_and_v3_proxy(self):
        store = HealthStore()
        manager = SourceManager(store)
        manager.api_url = "http://localhost:8780/api/v1/state"
        with ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, manager)) as server:
            thread = threading.Thread(target=server.serve_forever, args=(.01,))
            thread.start()
            base = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(base) as response:
                    html = response.read()
                    self.assertIn(b'<canvas id="fieldMap"', html)
                    self.assertIn(b'Clear Trail', html)
                with patch("app.urlopen") as upstream:
                    upstream.return_value.__enter__.return_value.read.return_value = b'{"ok":true}'
                    for path, method in (("/api/map", "GET"), ("/api/field", "GET"),
                                         ("/api/field/clear", "POST")):
                        with urlopen(Request(base + path, method=method)) as response:
                            self.assertTrue(json.load(response)["ok"])
                        req = upstream.call_args.args[0]
                        self.assertEqual(req.full_url, "http://localhost:8780" + path)
                        self.assertEqual(req.get_method(), method)
                    upstream.side_effect = TimeoutError()
                    with self.assertRaises(HTTPError) as error:
                        urlopen(base + "/api/field")
                    self.assertEqual(error.exception.code, 503)
            finally:
                server.shutdown()
                thread.join()

    def test_http_api_demo_and_fault_toggle(self):
        store = HealthStore()
        mgr = SourceManager(store)
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, mgr))
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with urlopen(base + "/") as r:
                self.assertEqual(r.status, 200)
                html = r.read()
                self.assertIn(b"Robot Health Monitor", html)
                self.assertIn(b"<title>SWERVE TRACE |", html)
                self.assertIn(b"SWERVE <em>TRACE</em>", html)
                self.assertIn(b"/static/swerve-trace.svg", html)

            req = Request(base + "/api/source", data=b'{"mode":"demo"}',
                          headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(req) as r:
                self.assertEqual(r.status, 200)

            time.sleep(0.35)
            with urlopen(base + "/api/state") as r:
                st = json.load(r)
            self.assertEqual(st["mode"], "demo")
            self.assertEqual(st["overall"], "HEALTHY")
            self.assertTrue(all(u["state"] is not None for u in st["units"]))

            with urlopen(base + "/api/v1/state") as r:
                mv1 = json.load(r)
            self.assertEqual(mv1["version"], 1)
            self.assertEqual(len(mv1["wheels"]), 3)
            self.assertTrue(mv1["battery"]["supported"])
            self.assertEqual(mv1["health"]["overall"], "HEALTHY")
            self.assertEqual(mv1["health"]["central"]["psr_state"], "OK")

            req_f = Request(base + "/api/demo-fault", data=b'{"enabled":true}',
                            headers={"Content-Type": "application/json"}, method="POST")
            with urlopen(req_f) as r:
                self.assertEqual(r.status, 200)

            time.sleep(0.35)
            with urlopen(base + "/api/state") as r:
                st_f = json.load(r)
            self.assertEqual(st_f["overall"], "FAULT")
            self.assertTrue(len(st_f["alerts"]) >= 1)
            with urlopen(base + "/api/v1/state") as r:
                mv1_f = json.load(r)
            self.assertEqual(mv1_f["health"]["overall"], "FAULT")
            self.assertTrue(len(mv1_f["health"]["alerts"]) >= 1)
        finally:
            mgr.stop()
            server.shutdown()
            server.server_close()

    def test_autostart_ip_discovery(self):
        ips = list_global_ipv4()
        # Should return a list of (iface, ipv4) tuples without raising
        self.assertIsInstance(ips, list)
        if ips:
            detected = wait_for_ip("auto", None, 0.1)
            self.assertEqual(detected, ips[0][1])
        # Static IP returns immediately even when timeout is 0
        self.assertEqual(wait_for_ip("10.42.0.1", None, 0.0), "10.42.0.1")
        # Active test log finder returns None or Path without error
        res = find_active_test_log(max_age_s=0.0)
        self.assertIsNone(res)


def sample(**diag):
    fields = {
        "op_state": "0",
        "op_reason": "0",
        "motor_en": "0",
        "build_id": "42",
        "peer_mask": "15",
        "drive1_tag": "abcdef01",
        "led_fresh": "1",
        "quality": "5",
        "min_us": "9999",
        "max_us": "10001",
    }
    fields.update(diag)
    return {
        "source": "dsd_ros2",
        "version": 1,
        "status": "streaming",
        "central": {"fresh": True, "age_ms": 7, "boot_id": 3, "control_epoch": 4},
        "diagnostics": {"fresh": True, "status": [{"name": "Central", "values": fields}]},
        "wheels": [
            {
                "fresh": True,
                "age_ms": 8,
                "steer_rad": 0.1,
                "wheel_rad_s": 1,
                "motor_current_a": 3,
                "unit_state": 24,
                "fault_code": 0,
                "can_tec": 0,
                "can_rec": 0,
            }
            for _ in range(3)
        ],
        "power": {"fresh": True, "battery_v": 25.2, "battery_a": 2, "aux_v": 22.6, "aux_a": 0.5},
        "odom": {"fresh": True, "x_m": 1, "y_m": 2, "yaw_rad": 0.1, "vx_mps": 0.2, "vy_mps": 0.3, "omega_rad_s": 0.4},
    }


class TestV3(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.store = HealthStore(self.clock)

    def test_pixel_and_idle(self):
        self.store.ingest_monitor_v1_snapshot(sample())
        s = self.store.snapshot()
        self.assertEqual((s["overall"], s["protocol"]), ("HEALTHY", "v3"))
        self.assertEqual(s["central"]["build_tag"], "0000002a")
        self.assertEqual(s["units"][0]["state"]["status_list"], ["M1_FB_OK", "M2_FB_OK"])
        m = self.store.mobile_v1_snapshot()
        json.dumps(m, allow_nan=False)
        self.assertEqual((m["version"], m["mode"], m["status"]), (1, "monitor", "streaming"))
        self.assertEqual(len(m["wheels"]), 3)
        for w in m["wheels"]:
            self.assertEqual(
                (w["total_current_a"], w["peak_current_a"], w["m1_current_a"], w["m2_current_a"]),
                (3, 3, None, None),
            )
        self.assertEqual(m["battery"]["soc_pct"], 50)
        self.assertEqual(m["chassis"]["omega_rad_s"], 0.4)
        c = m["health"]["central"]
        self.assertEqual((c["op_state_name"], c["psr_state"], c["usb_fault_n"]), ("OFF", "OK", 1))
        self.store.ingest_monitor_v1_snapshot(sample(degraded_flags="16384"))
        self.assertEqual(self.store.mobile_v1_snapshot()["health"]["central"]["psr_state"], "WARNING")

    def test_stale_and_held(self):
        s = sample()
        self.store.ingest_monitor_v1_snapshot(s)
        for name in ("central", "power", "odom"):
            s[name].update(fresh=False, age_ms=11)
        s["wheels"][0]["fresh"] = False
        self.store.ingest_monitor_v1_snapshot(s)
        self.clock.t += 0.01
        m = self.store.mobile_v1_snapshot()
        self.assertEqual(m["status"], "stale")
        for x in (m["chassis"], m["battery"], m["health"]["central"]):
            self.assertFalse(x["fresh"])
            self.assertEqual(x["age_ms"], 21)
        self.assertFalse(m["wheels"][0]["fresh"])
        s["power"].update(fresh=True, battery_v=float("nan"), aux_v=0)
        self.store.ingest_monitor_v1_snapshot(s)
        b = self.store.snapshot()["battery"]
        self.assertEqual(b["ports"][0]["held"]["voltage_v"], 25.2)
        self.assertEqual(b["last_valid_pct"], 50)
        json.dumps(self.store.mobile_v1_snapshot(), allow_nan=False)

    def test_samples_replay(self):
        s = sample(
            op_state="5",
            op_reason="6",
            bus_off="2",
            peer_mask="7",
            odom_tx_drops="2",
            can3_rx_loss_events="1",
            degraded_flags="1",
            drive1_sequence_gaps="12",
        )
        s["wheels"][0].update(fault_code=10, can_rec=96)
        s["power"]["battery_v"] = 21
        with tempfile.TemporaryDirectory() as d, patch("sources.REPO_ROOT", Path(d)):
            path = Path(d) / ".local/firmware/tests/demo/samples.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(s) + "\n")
            self.assertEqual(find_active_test_log(), path)
            self.assertTrue(MonitorApiSource(self.store)._latest_log())
            manager = SourceManager(self.store)
            manager.start_log(path, replay=True)
            try:
                for _ in range(100):
                    if self.store.snapshot()["overall"] == "FAULT":
                        break
                    time.sleep(0.01)
                m = self.store.mobile_v1_snapshot()
                self.assertEqual(m["mode"], "replay")
                self.assertEqual(m["wheels"][0]["errors"], ["TIMEOUT"])
                self.assertEqual(m["wheels"][0]["gaps"], 12)
                self.assertEqual(m["health"]["central"]["psr_state"], "BUS_OFF")
                self.assertEqual(m["health"]["central"]["estop_n"], 1)
                self.assertTrue(
                    {
                        "CENTRAL_FAULT",
                        "ESTOP",
                        "DEGRADED",
                        "U1_FAULT",
                        "U2_BUSOFF",
                        "U1_CAN_ERR",
                        "PEER_MISSING",
                        "CAN_DROP",
                        "ODOM_DROP",
                        "BATT_CRITICAL",
                    }
                    <= {a["code"] for a in m["health"]["alerts"]}
                )
            finally:
                manager.stop()

    def test_control_status_from_ros(self):
        self.store.ingest_monitor_v1_snapshot(sample(gains_status="mismatch", gains_hash="0012abcd", kp_xy="4.5"))
        central = self.store.snapshot()["central"]
        self.assertEqual((central["gains_status"], central["gains_hash"], central["kp_xy"]),
                         ("mismatch", "0012abcd", 4.5))

    def test_direct_packets(self):
        def feed(k, *v):
            layout = link.LAYOUT[k]
            self.store.ingest_v3_packet(k, layout.unpack(layout.pack(*v)))

        feed(link.HELLO, 1, 42, CONSTANTS_HASH, 5, 6)
        feed(link.STATE_FAST, 100, 1, 2, 3, 4, 5, 6, 3, 0, 1, 0, 42)
        feed(link.DRIVE_STATE, 101, 10, 20, 30, 60, 120, 180, -250, 300, 400, 500, 600, 700, *([0] * 13))
        feed(link.POWER_DIAG, 102, 24, 21.6, 1, 2, 0, 0, *range(12))
        feed(link.PEER_DIAG, 103, 1, 2, 3, 4, 101, 102, 103, 104, 15)
        from tools.constants.control_gains import GAINS, GAINS_HASH
        self.assertEqual(self.store.snapshot()["central"]["gains_status"], "unreported")
        feed(link.CONTROL_DIAG, 104, GAINS_HASH, *GAINS.values())
        self.assertEqual(self.store.snapshot()["central"]["gains_status"], "match")
        feed(link.LED_DIAG, 104, 123, 1, 2, 3, 4, 9, 0, 0)
        feed(link.DRIVE_LINK_DIAG, 105, *range(13))
        feed(link.ODOM_LINK_DIAG, 106, 1, 2, 3, 4, 5)
        feed(link.UPPER_STATE, 107, 1, 2, 3, 4, 5, 6)
        for at in (110, 10110):
            feed(link.IMU_ODOM_RAW, at, *([0] * 12), 5)
        for k in (link.ODOM_FAULT, link.ODOM_TX_FAULT, link.ODOM_RECOVERY, link.ROTATION_STATUS):
            self.store.ingest_v3_packet(k, link.LAYOUT[k].unpack(bytes(link.LAYOUT[k].size)))
        s = self.store.snapshot()
        self.assertEqual(s["central"]["led"]["tag"], "0000007b")
        self.assertEqual(s["central"]["upper"]["limit_flags"], 4)
        self.assertEqual(s["odom"]["min_us"], 10000)
        self.assertEqual(s["battery"]["voltage_warning"], "low")
        self.assertEqual(s["units"][0]["tag"], "00000065")
        w = self.store.mobile_v1_snapshot()["wheels"][0]
        self.assertEqual((w["m1_current_a"], w["m2_current_a"]), (-0.25, 0.3))

    def test_tx_allowlist(self):
        for role, digest, boot in [
            (1, CONSTANTS_HASH, 3),
            (0, CONSTANTS_HASH, 3),
            (1, 0, 3),
            (1, CONSTANTS_HASH, 0),
        ]:
            reader = CentralV3UsbSource(self.store)
            usb = Mock()
            reply = link.encode(link.HELLO, 1, link.LAYOUT[link.HELLO].pack(role, 42, digest, boot, 0))

            def frames(n, usb=usb, reader=reader, reply=reply):
                if usb.read.call_count == 2:
                    reader.stop_event.set()
                    return b""
                return reply

            usb.read.side_effect = frames
            if role and digest and boot:
                reader._read(usb, "mock")
            else:
                with self.assertRaises(ValueError):
                    reader._read(usb, "mock")
            packets = [link.decode(c.args[0]) for c in usb.write.call_args_list]
            self.assertEqual(
                [p.type for p in packets],
                [link.HELLO, link.TIME_SYNC] if role and digest and boot else [link.HELLO],
            )
            self.assertEqual(link.LAYOUT[link.HELLO].unpack(packets[0].payload)[2], CONSTANTS_HASH)

    def test_api_poll(self):
        done = threading.Event()

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                if self.path == "/api/v1/state":
                    self.wfile.write(json.dumps(sample()).encode())
                    done.set()

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as srv:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            src = MonitorApiSource(self.store, f"http://127.0.0.1:{srv.server_port}")
            src.start()
            try:
                self.assertTrue(done.wait(2))
                srv.shutdown()
            finally:
                src.stop()
            self.assertEqual(self.store.mobile_v1_snapshot()["status"], "streaming")

    def test_usb_defers_to_api_and_busy_fallback(self):
        import errno
        from unittest.mock import MagicMock

        serial = Mock()
        for active in (True, False):
            reader = CentralV3UsbSource(self.store, "mock")
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps({"ok": active})
            serial.Serial.side_effect = OSError(errno.EBUSY, "busy")
            with (
                patch.dict(sys.modules, serial=serial),
                patch("sources.urlopen", return_value=response),
                patch.object(MonitorApiSource, "run") as fallback,
            ):
                reader.run()
                fallback.assert_called_once()
                self.assertEqual(serial.Serial.call_count, int(not active))

    def test_battery_thresholds_and_loss(self):
        for volts, pct, warning in [
            (19, 0, "critical"),
            (20, 0, "critical"),
            (21, 19, "critical"),
            (21.6, 30, "low"),
            (25.2, 100, "normal"),
            (26, 100, "normal"),
        ]:
            s = sample()
            s["power"].update(aux_v=volts, battery_v=float("inf"))
            self.store.ingest_monitor_v1_snapshot(s)
            b = self.store.snapshot()["battery"]
            self.assertEqual((b["led_voltage_pct"], b["voltage_warning"]), (pct, warning))
        self.clock.t += 2
        self.assertEqual(self.store.mobile_v1_snapshot()["status"], "stale")
        self.assertFalse(self.store.mobile_v1_snapshot()["battery"]["fresh"])

    def test_service_defaults(self):
        import autostart_serve

        with (
            patch.object(autostart_serve, "wait_for_ip", return_value="127.0.0.1"),
            patch.object(os, "execv") as run,
        ):
            autostart_serve.main([])
            args = run.call_args.args[1]
            self.assertEqual(args[-3:], ["--http-port", "8766", "--central-v3-api"])
            autostart_serve.main(["--demo", "--http-port", "0"])
            self.assertEqual(run.call_args.args[1][-3:], ["--http-port", "0", "--health-demo"])

    def test_serve_cli(self):
        for mode, flag in (("--central-v3-api", "--v3-api"), ("--central-v3", "--v3-usb")):
            with (
                patch.object(sys, "argv", ["serve", "--ip", "127.0.0.1", mode, "--http-port", "8766"]),
                patch.object(serve, "credentials", return_value=("ca", "cert", "key")),
                patch.object(os, "umask"),
                patch.object(os, "execv", side_effect=SystemExit) as run,
            ):
                with self.assertRaises(SystemExit):
                    serve.main()
                args = run.call_args.args[1]
                self.assertIn(flag, args)
                self.assertIn("--headless", args)
                self.assertEqual(args[args.index("--http-port") + 1], "8766")

    def test_dual_server(self):
        with tempfile.TemporaryDirectory() as d, socket.socket() as a, socket.socket() as b:
            for sock in (a, b):
                sock.bind(("127.0.0.1", 0))
            tls, http = [str(sock.getsockname()[1]) for sock in (a, b)]
            a.close()
            b.close()
            with subprocess.Popen(
                [
                    sys.executable,
                    str(serve.HERE / "serve.py"),
                    "--ip",
                    "127.0.0.1",
                    "--port",
                    tls,
                    "--http-port",
                    http,
                    "--health-demo",
                ],
                env=dict(os.environ, XDG_DATA_HOME=d),
                stdout=subprocess.PIPE,
            ) as proc:
                try:
                    base = "http://127.0.0.1:" + http
                    for _ in range(100):
                        try:
                            with urlopen(base + "/healthz", timeout=0.5) as response:
                                self.assertTrue(json.load(response)["ok"])
                            break
                        except OSError:
                            time.sleep(0.05)
                    context = ssl.create_default_context(
                        cafile=str(Path(d) / "dsd-mobile/tls/DSD-monitor-CA.crt")
                    )

                    def pixel():
                        with urlopen(
                            "https://127.0.0.1:" + tls + "/api/v1/state", context=context, timeout=2
                        ) as r:
                            return json.load(r)

                    self.assertEqual(pixel()["mode"], "replay")
                    with urlopen(Request(base + "/api/source", data=b'{"mode":"idle"}')) as r:
                        self.assertTrue(json.load(r)["ok"])
                    self.assertEqual(pixel()["status"], "waiting")
                finally:
                    proc.send_signal(2)
                    proc.wait(timeout=4)


    def test_v3_fatal_degraded_and_odom_health_errors(self):
        self.store.ingest_monitor_v1_snapshot(sample(degraded_flags="1"))
        s = self.store.snapshot()
        self.assertEqual(s["overall"], "WARN")
        self.assertEqual([a["level"] for a in s["alerts"] if a["code"] == "DEGRADED"], ["warn"])

        for flags in (0x4000, 0x8000):
            self.store.ingest_monitor_v1_snapshot(sample(degraded_flags=str(flags)))
            s = self.store.snapshot()
            self.assertEqual(s["overall"], "FAULT")
            self.assertEqual([a["level"] for a in s["alerts"] if a["code"] == "DEGRADED"], ["fault"])

        self.store.ingest_monitor_v1_snapshot(sample(odom_tx_drops="2", can1_rx_loss_events="3"))
        m = self.store.mobile_v1_snapshot()
        self.assertEqual(m["health"]["odom_health"]["errors"], 5)


if __name__ == "__main__":
    unittest.main()
