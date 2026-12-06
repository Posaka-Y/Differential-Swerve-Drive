"""Exercise the actual HTTP entry points without a device or SSH connection."""
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import app
import motion_jobs


class MotionServiceTests(unittest.TestCase):
    def setUp(self):
        store = tempfile.TemporaryDirectory()
        self.addCleanup(store.cleanup)
        self.store = Path(store.name)
        self.entered = threading.Event()
        self.finish = threading.Event()
        for module in (app, motion_jobs):
            patcher = patch.object(module, "STORE", self.store)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        self.port = self.server.server_port
        self.url = f"http://127.0.0.1:{self.port}"
        for key, value in (("URL", self.url), ("PORT", self.port)):
            patcher = patch.object(app, key, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.close)
        self.config = dict(host="", repo="/tmp/test-only", body="試験機", drive_tag="1234abcd")
        self.plan = dict(motion="translate", direction="left", rpm=20, seconds=1, mode="timed",
                         body="試験機", drive_tag="1234abcd",
                         prediction=dict(source="pre-run", metrics=dict(final_y_mm=15)))

    def close(self):
        self.finish.set()
        self.server.shutdown()
        self.server.server_close()

    def http(self, path, data=None, *, origin=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            headers = {"Origin": origin or self.url}
            conn.request("POST" if data is not None else "GET", path,
                         json.dumps(data) if data is not None else None, headers)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    def test_routes_and_configuration(self):
        for path in ("/", "/straight/", "/motion/", "/motion/motion.js", "/motion/motion.css",
                     "/motion/setup/", "/motion/review/?trial=123", "/motion/review.js"):
            self.assertEqual(self.http(path)[0], 200, path)
        self.assertFalse(json.loads(self.http("/motion/state")[1])["configured"])
        self.assertEqual(self.http("/motion/config", self.config, origin="http://elsewhere")[0], 403)
        self.assertEqual(self.http("/motion/config", self.config)[0], 200)
        self.assertEqual(json.loads(self.http("/motion/config")[1]), self.config)
        self.assertEqual(self.http("/motion/start", {**self.plan, "host": "override"})[0], 422)
        self.assertEqual(self.http("/motion/start", {**self.plan, "seconds": 0})[0], 422)
        self.assertEqual(self.http("/motion/start", {**self.plan, "mode": "distance"})[0], 422)
        self.assertEqual(self.http("/motion/noise?group=unknown&count=2&seed=1")[0], 422)
        self.assertEqual(json.loads(self.http("/motion/review-data")[1])["groups"], [])

    def test_runner_stage_uses_actual_readiness_events(self):
        self.assertEqual(motion_jobs.runner_stage("Idle and power OFF verified"), "checking_robot")
        self.assertEqual(motion_jobs.runner_stage('{"event":"lidar_start"}'), "wall_ready")
        self.assertEqual(motion_jobs.runner_stage('{"event":"straight_waiting_for_options"}'), "waiting_for_options")
        self.assertEqual(motion_jobs.runner_stage('{"event":"straight_power_requested"}'), "power_requested")
        self.assertEqual(motion_jobs.runner_stage('{"event":"straight_armed"}'), "aligning")
        self.assertEqual(motion_jobs.runner_stage('{"event":"straight_motion_requested"}'), "moving")
        self.assertEqual(motion_jobs.runner_stage('{"event":"straight_end"}'), "finishing")
        self.assertIsNone(motion_jobs.runner_stage('{"mode":"run","armed":false}'))

    def test_job_lifecycle(self):
        self.assertEqual(self.http("/motion/config", self.config)[0], 200)

        def run(args, log):
            self.entered.set()
            self.assertTrue(self.finish.wait(3))
            log("operator stopped")
            return {"outcome": "stopped", "stop_reason": "operator stopped"}

        with patch("ground_session.run_ground", side_effect=run) as runner:
            code, response = self.http("/motion/start", self.plan)
            self.assertEqual(code, 202)
            self.assertTrue(self.entered.wait(1))
            job_id = json.loads(response)["id"]
            self.assertEqual(self.http("/motion/start", self.plan)[0], 409)
            self.assertEqual(self.http("/motion/config", self.config)[0], 409)
            current = json.loads(self.http("/motion/state")[1])["jobs"][0]
            self.assertEqual((current["id"], current["phase"], current["request"]), (job_id, "running", self.plan))
            self.finish.set()
            self.assertTrue(app.job_lock.acquire(timeout=3))
            app.job_lock.release()
            final = json.loads(self.http("/motion/state")[1])["jobs"][0]
            self.assertEqual((final["phase"], final["result"]["outcome"]), ("done", "stopped"))
            self.assertIn("inspection", final)
            self.assertIn("trace", final)
            self.assertEqual(json.loads(self.http("/motion/review-data")[1])["groups"][0]["counts"]["stopped"], 1)
            final.update(phase="running")
            motion_jobs.write_state(self.store / "motion" / job_id, final)
            motion_jobs.recover()
            self.assertEqual(motion_jobs.load_jobs()[0]["phase"], "interrupted")
            runner.assert_called_once()

    def test_sim_then_one_batch_three_explicitly_armed_runs(self):
        import ground_session
        condition = {k: self.plan[k] for k in ("motion", "direction", "mode", "rpm", "seconds")}
        model = dict(source="固定試験モデル", method="test", metrics={"final_x_mm": 0, "final_y_mm": 50, "final_yaw_deg": 0},
                     outcome="completed", plan=ground_session.build_ground_plan(condition)[0])

        def wait_for_worker():
            self.assertTrue(app.job_lock.acquire(timeout=5))
            app.job_lock.release()

        with patch("motion_series.predict", return_value=model):
            code, data = self.http("/motion/simulate", condition)
            self.assertEqual(code, 201)
            key = json.loads(data)["id"]
            wait_for_worker()
        path = "/motion/series?id=" + key
        def snapshot():
            return json.loads(self.http(path)[1])["series"]
        self.assertEqual(snapshot()["jobs"], [])
        self.config["body"] = "上半身なし"
        self.assertEqual(self.http("/motion/config", self.config)[0], 200)
        sequence = ["completed", "stopped", "completed", "completed"]
        requests = []
        def run(args, log):
            requests.append(args)
            return dict(outcome=sequence[len(requests)-1], idle_verified=True, stop_reason="terminal")
        def inspect(*args):
            return {"metrics": {"final_x_mm": 0, "final_y_mm": 42, "final_yaw_deg": 0}}
        with patch("ground_session.run_ground", side_effect=run), patch("motion_review.inspect_run", side_effect=inspect):
            self.assertEqual(self.http("/motion/next", {"id":key,"attempt":1})[0], 202)
            wait_for_worker()
            self.assertEqual(len(requests), 2)
            self.assertEqual(snapshot()["analysis"]["completed"], 1)
            self.assertTrue(snapshot()["batch_message"])
            self.assertEqual(self.http("/motion/next", {"id":key,"attempt":1})[0], 422)
            app.motion_series.recover()
            self.assertEqual(len(requests), 2)
            new_config = {**self.config, "body":"構成変更"}
            self.assertEqual(self.http("/motion/config", new_config)[0], 200)
            self.assertEqual(self.http("/motion/next", {"id":key,"attempt":3})[0], 422)
            self.assertEqual(self.http("/motion/config", self.config)[0], 200)
            self.assertEqual(self.http("/motion/next", {"id":key,"attempt":3})[0], 202)
            wait_for_worker()
            series = snapshot()
            self.assertTrue(series["complete"])
            self.assertEqual(series["analysis"]["metrics"]["final_y_mm"]["error"], -8)
            self.assertEqual(series["analysis"]["valid"], 3)
            self.assertEqual(self.http("/motion/next", {"id":key,"attempt":5})[0], 422)
            for item in requests:
                self.assertEqual({k:item[k] for k in condition}, condition)
                self.assertEqual(item["prediction"]["metrics"], model["metrics"])

    def test_setup_discovery_accepts_empty_post(self):
        with patch("motion_setup.discover", return_value={"config":None,"message":"offline"}):
            conn = http.client.HTTPConnection("127.0.0.1", self.port)
            try:
                conn.request("POST", "/motion/discover", headers={"Origin": self.url})
                response = conn.getresponse()
                self.assertEqual(response.status, 200)
                self.assertIsNone(json.load(response)["config"])
            finally:
                conn.close()
