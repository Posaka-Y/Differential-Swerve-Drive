import contextlib
import http.client
import io
import json
from pathlib import Path
import sys
import threading
import types
import unittest
from unittest.mock import patch

from mobile import bridge


def sample(unit=1, sequence=1, **changes):
    record = dict(v=1, type="drive_state", unit_id=unit, boot="0000000000000001",
                  sequence=sequence, fresh=True, age_ms=3,
                  steer_rad=0.25, wheel_rad_s=0.0, motor_en=0)
    return record | changes


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.now = 1.
        self.state = bridge.State("monitor", "mock", lambda: self.now)

    def wheel(self):
        return self.state.snapshot()["wheels"][0]

    def test_freshness_boundaries_duplicates_and_null(self):
        for unit in range(1, 4):
            self.state.accept(sample(unit))
        self.assertEqual(self.state.snapshot()["status"], "streaming")
        self.assertEqual(self.wheel()["wheel_rad_s"], 0)
        self.now += .096
        self.state.accept(sample(age_ms=0))
        self.assertEqual(self.wheel()["age_ms"], 99)
        self.now += .001
        self.assertFalse(self.wheel()["fresh"])
        self.assertIsNone(self.wheel()["wheel_rad_s"])
        self.state.accept(sample(sequence=2, wheel_rad_s=None))
        self.assertTrue(self.wheel()["fresh"])
        self.assertIsNone(self.wheel()["wheel_rad_s"])
        self.state.accept(sample(sequence=1, wheel_rad_s=55))
        self.assertIsNone(self.wheel()["wheel_rad_s"])
        self.state.accept(sample(sequence=2, fresh=False))
        self.state.accept(sample(sequence=2))
        self.assertFalse(self.wheel()["fresh"])

    def test_wrap_invalid_readings_and_offline(self):
        self.state.accept(sample(sequence=2**32-1))
        self.state.accept(sample(sequence=0, steer_rad=float("nan")))
        self.assertIsNone(self.wheel()["steer_rad"])
        self.assertEqual(self.wheel()["wheel_rad_s"], 0)
        self.state.clear(error=True)
        self.assertEqual(self.state.snapshot()["status"], "source_error")
        self.assertFalse(any(w["fresh"] for w in self.state.snapshot()["wheels"]))

    def test_chassis_independent_age_and_partial_validity(self):
        frame = dict(type="odom_state", v=1, unit_id=4, boot="0000000000000004",
                     sequence=101, age_ms=7, fresh=True, vx_mps=-0.35,
                     vy_mps=None, omega_rad_s=0.0)
        self.state.accept(frame)
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["chassis"], dict(fresh=True, age_ms=7,
                         vx_mps=-0.35, vy_mps=None, omega_rad_s=0.0))
        self.assertEqual(snapshot["battery"], {"supported": False})
        self.assertFalse(any(w["fresh"] for w in snapshot["wheels"]))
        self.now += .092
        self.state.accept(frame | {"age_ms": 0})
        self.assertEqual(self.state.snapshot()["chassis"]["age_ms"], 99)
        self.now += .001
        for unit in range(1, 4):
            self.state.accept(sample(unit))
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["status"], "streaming")
        self.assertEqual(snapshot["chassis"], dict(fresh=False, age_ms=100,
                         vx_mps=None, vy_mps=None, omega_rad_s=None))

    def test_old_drive_only_logs(self):
        for unit in range(1, 4):
            self.state.accept(sample(unit))
        snapshot = self.state.snapshot()
        self.assertEqual(snapshot["status"], "streaming")
        self.assertEqual(snapshot["chassis"], dict(fresh=False, age_ms=None,
                         vx_mps=None, vy_mps=None, omega_rad_s=None))
        self.assertEqual(snapshot["battery"], {"supported": False})

    def test_monitor_schema(self):
        with self.assertRaises(ValueError):
            self.state.accept(dict(type="odom_state", unit_id=1, v=1))
        with self.assertRaises(ValueError):
            self.state.accept(sample(motor_en=1))
        with self.assertRaises(ValueError):
            self.state.accept(dict(type="central_state", motor_en=0, selftest=1))
        self.state.accept(dict(type="central_state", motor_en=0, selftest=0,
                               state="OUTPUT_DISABLED", output_permitted=False))

    def test_synthetic_fixture(self):
        path = Path(__file__).parent / "android/assets/example.jsonl"
        records = [json.loads(line) for line in path.read_text().splitlines()]
        for record in records:
            self.now = record["host_s"]
            self.state.accept(record["rx"])
        self.assertEqual(self.state.snapshot()["status"], "streaming")

    def test_replay_and_existing_tx_records(self):
        import tempfile
        stop = threading.Event()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.jsonl"
            lines = [dict(host_s=1., host_tx_hex="0000")]
            lines.extend(dict(host_s=1., rx=sample(i)) for i in range(1, 4))
            lines.append(dict(host_s=5., rx=sample()))
            path.write_text("".join(json.dumps(line) + "\n" for line in lines))
            ready = threading.Event()
            original = self.state.accept

            def accept(value):
                original(value)
                if value["unit_id"] == 3:
                    ready.set()
            with patch.object(self.state, "accept", accept):
                worker = threading.Thread(target=bridge.replay, args=(path, self.state, stop))
                worker.start()
                try:
                    self.assertTrue(ready.wait(2))
                    self.assertEqual(self.state.snapshot()["status"], "streaming")
                finally:
                    stop.set()
                    worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_usb_hello_is_only_write_and_must_match(self):
        for motion_capable in (False, True):
            with self.subTest(motion_capable=motion_capable):
                stop = threading.Event()
                writes = []
                state = bridge.State("monitor", "usb")

                class Device:
                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        return False

                    def write(self, data):
                        hello = json.loads(data)
                        writes.append(hello)
                        response = hello | dict(motor_en=0, protocol="host-usb/1-monitor",
                                                selftest=0, purpose="output_disabled",
                                                motion_capable=motion_capable)
                        self.data = b"\n".join(json.dumps(x).encode() for x in
                                               (sample(2), response, sample(1))) + b"\n"
                        return len(data)

                    @property
                    def in_waiting(self):
                        return len(self.data)

                    def read(self, n):
                        chunk, self.data = self.data[:29], self.data[29:]
                        if not self.data:
                            stop.set()
                        return chunk

                with patch.dict(sys.modules, serial=types.SimpleNamespace(Serial=lambda *a, **kw: Device())):
                    if motion_capable:
                        with self.assertRaises(ValueError):
                            bridge.monitor("fake", state, stop)
                        self.assertFalse(state.snapshot()["wheels"][0]["fresh"])
                    else:
                        bridge.monitor("fake", state, stop)
                        self.assertTrue(state.snapshot()["wheels"][0]["fresh"])
                    self.assertFalse(state.snapshot()["wheels"][1]["fresh"])
                    self.assertEqual([q["type"] for q in writes], ["hello"])

    def test_http_read_only(self):
        with bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.http_handler(self.state)) as server:
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                conn = http.client.HTTPConnection(*server.server_address)
                conn.request("GET", "/api/v1/state")
                res = conn.getresponse()
                self.assertEqual(res.status, 200)
                self.assertEqual(res.getheader("Cache-Control"), "no-store")
                self.assertEqual(json.loads(res.read()), self.state.snapshot())
                conn.request("GET", "/state")
                self.assertEqual(json.loads(conn.getresponse().read()), self.state.snapshot())
                conn.request("POST", "/api/v1/state", body=b"start")
                res = conn.getresponse()
                self.assertEqual(res.status, 501)
                res.read()
                conn.close()
            finally:
                server.shutdown()
                worker.join()

    def test_lan_requires_tls_and_key_pair(self):
        for opts in (["--bind", "0.0.0.0"], ["--cert", "only_cert"]):
            with patch.object(sys, "argv", ["bridge", "--replay", "example", *opts]):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exit_:
                    bridge.main()
                self.assertEqual(exit_.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
