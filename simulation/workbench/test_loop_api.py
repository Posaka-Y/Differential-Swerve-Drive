from datetime import datetime
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

import app
from loop_status import LoopStore


class LoopHttpTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.loop = LoopStore(self.root / "store", self.root, datetime.fromisoformat("2026-12-08T02:00:00+09:00"))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.addCleanup(self.server.server_close)
        thread = Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.shutdown)
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.enterContext(patch.multiple(app, PORT=self.port, URL=self.origin))
        self.enterContext(patch.object(app.Handler, "loop_store", return_value=self.loop))
        self.enterContext(patch.object(app.Handler, "log_message"))

    def request(self, method, path, body=None, **headers):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_night_plan_security_and_atomic_save_bypasses_job_lock(self):
        path = "/api/night-plan"
        body = '{"task_id":"straight_course","enabled":false}'
        self.assertEqual(self.request("POST", path, body)[0], 403)
        self.assertEqual(self.request("POST", path, body, Origin="https://other.example")[0], 403)
        self.assertEqual(self.request("POST", path, body, Origin=self.origin, Host="localhost")[0], 403)
        for invalid in ('[]', '{"task_id":"spin"}', '{"task_id":"straight_course","duration_minutes":361}', " "*4097):
            self.assertEqual(self.request("POST", path, invalid, Origin=self.origin)[0], 422)
        frozen = self.root / "tmp/straight-f405-lab-20261208-night/run-manifest.json"
        frozen.parent.mkdir(parents=True)
        frozen.write_text('{"task_id":"straight_course","enabled":true}')
        with app.job_lock:
            status, data = self.request("POST", path, body, Origin=self.origin)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["next_freeze"])
        self.assertFalse(json.loads(self.loop.plan_path.read_text())["enabled"])
        self.assertTrue(json.loads(frozen.read_text())["enabled"])

    def test_legacy_routes_and_report_allowlist(self):
        for url in ("/motion/", "/fixture/", "/motion/manual/", "/straight/", "/motion/review/", "/motion/setup/"):
            self.assertEqual(self.request("GET", url)[0], 200, url)
        status, home = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"/loop/loop.js", home)
        report = self.root / "output/sim-review/nightly/2026-12-08"
        report.mkdir(parents=True)
        (report / "drift.json").write_text("{}")
        self.assertEqual(self.request("GET", "/review/nightly/2026-12-08/drift.json")[0], 200)
        self.assertEqual(self.request("GET", "/review/nightly/2026-12-08/%2e%2e/drift.json")[0], 404)
        for route in ("tasks", "loop", "nights", "model", "night-plan"):
            self.assertEqual(self.request("GET", f"/api/{route}")[0], 200)

    def test_field_uses_only_a_recorded_series_and_its_logged_measurements(self):
        url = "/api/field-check"
        valid_id = "a"*32
        plan = {"action": "validate", "choice": "reverse/30", "parameters": {"direction": "reverse", "lateral_gain_deg_per_m": 30}}
        night = self.root / "tmp/straight-f405-lab-20261208-night"
        night.mkdir(parents=True)
        (night / "run-manifest.json").write_text('{"task_id":"straight_course"}')
        (night / "pdca.json").write_text(json.dumps({"status": "validated", "rounds": [
            {"plan": plan, "evaluation": {"passed": True, "ctrl_ver": "0123456789ab"}}]}))
        series = self.loop.store / "motion-series" / valid_id
        series.mkdir(parents=True)
        raw = {"id": valid_id, "created": "2026-12-07T17:00:00+00:00",
               "condition": {"motion": "translate", "mode": "distance", "distance_m": 3, "rpm": 120, "direction": "backward"},
               "simulation": {"metrics": {}}}
        (series / "series.json").write_text(json.dumps(raw))
        for value in ({}, {"series_id": "bogus"}, {"series_id": valid_id, "return_x_mm": 0}, {"series_id":valid_id}):
            self.assertEqual(self.request("POST", url, json.dumps(value), Origin=self.origin)[0], 422)
        job = self.loop.store / "motion" / f"{valid_id}-1"
        job.mkdir(parents=True)
        (job / "session-state.json").write_text(json.dumps({"id": job.name, "series_id":valid_id,
            "attempt":1, "result":{"outcome":"completed"}, "request":{"ctrl_ver":"0123456789ab"}}))
        endpoint = {"along_mm": 3.2, "lateral_mm": 4.8, "heading_deg": .35, "along_error_mm": 4.1}
        leg = {"sources":{"f405": {"settled_endpoint": endpoint, "max_abs_lateral_mm": 8.3},
                          "lidar": {"settled_endpoint": {"lateral_mm": 4.9}}}}
        (job / "evaluation.json").write_text(json.dumps({"trials":[{"completed":True,"legs":{"out":leg,"back":leg}}]}))
        body = json.dumps({"task":"straight_course","series_id":valid_id})
        self.assertEqual(self.request("POST",url,body)[0],403)
        with app.job_lock:
            status, data = self.request("POST",url,body,Origin=self.origin)
        self.assertEqual(status,200)
        result=json.loads(data)
        self.assertEqual(result["measured"]["distance_error_mm"],4.1)
        self.assertEqual(result["result"],"pass")
        self.assertTrue(result["control_version_verified"])
        self.assertEqual(self.request("POST",url,body,Origin=self.origin)[1],data)
        overview=json.loads(self.request("GET","/api/loop")[1])
        self.assertEqual(overview["trend"]["field"][0]["value_mm"],8.3)
        self.assertEqual(overview["stages"]["Field"]["status"],"done")
