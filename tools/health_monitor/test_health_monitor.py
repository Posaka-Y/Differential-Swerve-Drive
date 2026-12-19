"""Unit and HTTP API tests for Robot Health Monitor."""
from __future__ import annotations

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import struct
import sys
import threading
import time
import unittest
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from app import make_handler  # noqa: E402
from autostart_serve import list_global_ipv4, wait_for_ip  # noqa: E402
from sources import SourceManager, find_active_test_log, parse_central_v2_stream  # noqa: E402
from telemetry import (  # noqa: E402
    DIAG_STRUCT,
    HealthStore,
    INT16_MIN,
    INT32_MIN,
    STATE_STRUCT,
    decode_drive_diag,
    decode_drive_health,
    decode_drive_state,
    decode_fdcan_psr,
)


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
                self.assertIn(b"Robot Health Monitor", r.read())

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


if __name__ == "__main__":
    unittest.main()
