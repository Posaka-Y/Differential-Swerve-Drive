"""Unit tests for tools/codex_bridge.py."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import unittest

import tools.codex_bridge as bridge


def make_fake_codex(directory: Path, exit_code: int = 0) -> Path:
    script = directory / "fake_codex.py"
    script.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys, time\n"
        "args = sys.argv[1:]\n"
        "out = None\n"
        "if '-o' in args:\n"
        "    out = args[args.index('-o') + 1]\n"
        "print('OpenAI Codex fake')\n"
        "print('session id: 01a24092-3bcf-7db3-aa0f-deadbeef0001')\n"
        "print('args:', json.dumps(args))\n"
        "if out:\n"
        "    with open(out, 'w', encoding='utf-8') as f:\n"
        "        f.write('DONE: ' + args[-1][:40] + '\\n')\n"
        f"sys.exit({exit_code})\n",
        encoding="utf-8",
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


class CodexBridgeTest(unittest.TestCase):
    def test_validate_job_rejects_invalid_fields(self):
        with self.assertRaises(ValueError):
            bridge.validate_job({"job_id": "../bad", "mode": "exec", "spec": "a.md"})
        with self.assertRaises(ValueError):
            bridge.validate_job({"job_id": "ok-1", "mode": "exec", "sandbox": "danger-full-access", "spec": "a.md"})
        with self.assertRaises(ValueError):
            bridge.validate_job({"job_id": "ok-2", "mode": "resume", "prompt": "hi"})
        with self.assertRaises(ValueError):
            bridge.validate_job({"job_id": "ok-3", "mode": "exec"})

    def test_exec_and_resume_roundtrip_with_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bridge_dir = root / "bridge"
            fake = make_fake_codex(root, exit_code=0)

            rc_submit = bridge.main(
                ["--bridge-dir", str(bridge_dir), "submit", "--id", "job-exec-1", "--spec", ".ai/spec-test.md"]
            )
            self.assertEqual(rc_submit, 0)

            rc_worker = bridge.run_worker(
                bridge_dir, workdir=root, concurrency=2, poll_interval=0.05, codex_bin=str(fake), once=True
            )
            self.assertEqual(rc_worker, 0)

            done_exec = json.loads((bridge_dir / "done" / "job-exec-1.json").read_text(encoding="utf-8"))
            self.assertEqual(done_exec["status"], "ok")
            self.assertEqual(done_exec["exit_code"], 0)
            self.assertEqual(done_exec["session_id"], "01a24092-3bcf-7db3-aa0f-deadbeef0001")
            self.assertIn("DONE:", done_exec["last_message_preview"])
            self.assertFalse((bridge_dir / "running" / "job-exec-1.json").exists())

            # Resume using extracted session_id
            rc_resume = bridge.main(
                [
                    "--bridge-dir",
                    str(bridge_dir),
                    "submit",
                    "--id",
                    "job-resume-1",
                    "--resume",
                    done_exec["session_id"],
                    "--prompt",
                    "continue please",
                ]
            )
            self.assertEqual(rc_resume, 0)
            bridge.run_worker(
                bridge_dir, workdir=root, concurrency=2, poll_interval=0.05, codex_bin=str(fake), once=True
            )
            done_resume = json.loads((bridge_dir / "done" / "job-resume-1.json").read_text(encoding="utf-8"))
            self.assertEqual(done_resume["status"], "ok")
            log_text = Path(done_resume["log_path"]).read_text(encoding="utf-8")
            self.assertIn('"resume"', log_text)
            self.assertIn(done_exec["session_id"], log_text)

    def test_parallel_and_wait_and_failure_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bridge_dir = root / "bridge"
            fake_fail = make_fake_codex(root, exit_code=2)

            bridge.main(["--bridge-dir", str(bridge_dir), "submit", "--id", "fail-1", "--prompt", "p1"])
            bridge.main(["--bridge-dir", str(bridge_dir), "submit", "--id", "fail-2", "--prompt", "p2"])

            worker_thread = threading.Thread(
                target=bridge.run_worker,
                kwargs=dict(
                    bridge_dir=bridge_dir,
                    workdir=root,
                    concurrency=2,
                    poll_interval=0.05,
                    codex_bin=str(fake_fail),
                    once=True,
                ),
                daemon=True,
            )
            worker_thread.start()
            rc_wait = bridge.wait_for_jobs(bridge_dir, ["fail-1", "fail-2"], timeout_s=5.0, poll_interval=0.05)
            worker_thread.join(timeout=5.0)
            self.assertEqual(rc_wait, 1)

            for jid in ("fail-1", "fail-2"):
                done = json.loads((bridge_dir / "done" / f"{jid}.json").read_text(encoding="utf-8"))
                self.assertEqual(done["status"], "error")
                self.assertEqual(done["exit_code"], 2)


if __name__ == "__main__":
    unittest.main()
