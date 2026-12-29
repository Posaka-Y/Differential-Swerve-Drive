#!/usr/bin/env python3
"""Local browser application for the fixed-fixture Isaac comparison."""
import json
import os
import re
import subprocess
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from uuid import uuid4

from experiment import HERE, PYTHON, STORE, import_logs, measured, models, plan, simulate, workspace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import motion_jobs
import motion_series
from loop_status import LoopStore, read_plan
from task_registry import get_task

PORT = 8746
URL = f"http://127.0.0.1:{PORT}"
job_lock = threading.Lock()


def save(directory, **status):
    tmp = directory / "state.tmp"
    tmp.write_text(json.dumps(status, ensure_ascii=False))
    tmp.replace(directory / "state.json")


def execute(directory, dataset):
    try:
        if not PYTHON.is_file():
            raise ValueError("Isaac LabのPythonが見つかりません。DSD_ISAAC_PYTHONで指定できます。")
        history = models(dataset)
        proposal = plan(history) if history else dict(load=0.0, author="基準試験", reason="取り込んだ実測と同じ定速指令で、追加抵抗ゼロの基準モデルを測ります。")
        save(directory, phase="running", message="Isaac Simで定速7条件を試しています", proposal=proposal)
        simulate(proposal, directory, measured(dataset))
        save(directory, phase="done", message="比較が完了しました", proposal=proposal)
    except subprocess.CalledProcessError:
        save(directory, phase="error", message="Isaac Simが終了しました。実行ログで原因を確認できます。",
             log=str(directory / "isaac.log"))
    except Exception as error:
        save(directory, phase="error", message=f"試験を完了できませんでした。{error}", log=str(directory))
    finally:
        job_lock.release()


class Handler(BaseHTTPRequestHandler):
    def reply(self, body, mime, status=200, location=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        if location:
            self.send_header("Content-Location", location)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get_all("Host") != [f"127.0.0.1:{PORT}"]:
            return self.send_error(403)
        route = urlsplit(self.path)
        if route.path.startswith("/api/"):
            return self.loop_get(route)
        if route.path.startswith("/review/nightly/"):
            match = re.fullmatch(r"/review/nightly/(\d{4}-\d{2}-\d{2})/(index\.html|evidence\.md|drift\.json)", route.path)
            if not match:
                return self.send_error(404)
            root = (self.loop_store().root / "output/sim-review/nightly").resolve()
            path = (root / match[1] / match[2]).resolve()
            if not path.is_relative_to(root) or not path.is_file():
                return self.send_error(404)
            mime = {".html": "text/html", ".md": "text/plain", ".json": "application/json"}[path.suffix]
            return self.reply(path.read_bytes(), mime + ";charset=utf-8")
        if route.path == "/state":
            try:
                dataset = self.dataset()
                states = [json.loads(p.read_text()) for p in sorted(workspace(dataset).glob("runs/*/state.json"))]
                data = dict(app="dsd-workbench", models=models(dataset), real=measured(dataset), jobs=states,
                            datasets=[path.parent.name for path in sorted(STORE.glob("datasets/*/observations.json"))], busy=job_lock.locked())
                self.reply(json.dumps(data, allow_nan=False).encode(), "application/json")
            except (KeyError, OSError, ValueError) as error:
                self.reply(str(error).encode(), "text/plain;charset=utf-8", 422)
        elif route.path in ("/motion/series", "/motion/config", "/motion/review-data", "/motion/noise"):
            from motion_review import review, sample_endpoint_noise
            try:
                if route.path == "/motion/series":
                    data = motion_series.state(parse_qs(route.query).get("id", [None])[0], job_lock)
                elif route.path == "/motion/config":
                    data = motion_jobs.settings()
                elif route.path == "/motion/review-data":
                    data = review(motion_jobs.load_jobs())
                else:
                    query = parse_qs(route.query)
                    seed = int(query["seed"][0])
                    count = int(query["count"][0])
                    data = sample_endpoint_noise(motion_jobs.load_jobs(), query["group"][0], seed, count)
                self.reply(json.dumps(data, ensure_ascii=False, allow_nan=False).encode(), "application/json")
            except (ValueError, KeyError, OSError) as error:
                self.reply(str(error).encode(), "text/plain;charset=utf-8", 422)
        elif self.path == "/motion/state":
            self.reply(json.dumps(motion_jobs.status(job_lock), ensure_ascii=False).encode(), "application/json")
        elif route.path in ("/", "/loop/", "/loop/index.html", "/loop/loop.js", "/loop/loop.css"):
            name = route.path.removeprefix("/loop/") if route.path not in ("/", "/loop/") else "index.html"
            mime = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}[Path(name).suffix]
            self.reply((HERE / "loop" / name).read_bytes(), mime + ";charset=utf-8")
        elif route.path in ("/motion/", "/motion/manual/", "/motion/guided.js", "/motion/index.html", "/motion/motion.js", "/motion/motion.css",
                            "/motion/review/", "/motion/review.js", "/motion/setup/"):
            name = route.path.removeprefix("/motion/")
            if name in ("review/", "setup/"):
                name = name[:-1] + ".html"
            name = {"": "guided.html", "/": "guided.html", "manual/": "index.html"}.get(name, name)
            mime = {".js": "text/javascript", ".css": "text/css", ".html": "text/html"}[Path(name).suffix]
            self.reply((HERE / "motion" / name).read_bytes(), mime + ";charset=utf-8")
        elif re.fullmatch(r"/straight/result/[0-9a-f]{64}", self.path):
            report = STORE / "straight" / self.path.split("/")[-1] / "evaluation.json"
            if not report.is_file():
                return self.send_error(404)
            self.reply(report.read_bytes(), "application/json")
        elif self.path in ("/straight/", "/straight/reference.js", "/straight/compare.js"):
            name = self.path.split("/")[-1] or "index.html"
            mime = "text/javascript" if name.endswith(".js") else "text/html"
            self.reply((HERE / "straight" / name).read_bytes(), mime + ";charset=utf-8")
        elif route.path == "/fixture/":
            self.reply((HERE / "index.html").read_bytes(), "text/html;charset=utf-8")
        else:
            self.send_error(404)

    def dataset(self):
        return parse_qs(urlsplit(self.path).query).get("dataset", ["original"])[0]

    def loop_store(self):
        return LoopStore(STORE)

    def json_reply(self, payload, status=200):
        return self.reply(json.dumps(payload, ensure_ascii=False, allow_nan=False).encode(),
                          "application/json;charset=utf-8", status)

    def loop_get(self, route):
        loop = self.loop_store()
        try:
            if route.path == "/api/tasks":
                return self.json_reply({"tasks": loop.tasks()})
            if route.path == "/api/night-plan":
                return self.json_reply({"plan": read_plan(loop.plan_path), "next_freeze": loop.frozen()})
            if route.path not in ("/api/loop", "/api/nights", "/api/model", "/api/prompt"):
                return self.send_error(404)
            query = parse_qs(route.query)
            task = get_task(query.get("task", ["straight_course"])[0])
            if route.path == "/api/prompt":
                from loop_prompt import build_prompt
                return self.json_reply(build_prompt(loop, task, query.get("kind", ["auto"])[0]))
            if route.path == "/api/loop":
                return self.json_reply(loop.overview(task))
            if route.path == "/api/nights":
                return self.json_reply({"nights": loop.nights(task)})
            return self.json_reply(loop.model_state(task))
        except (KeyError, OSError, ValueError, TypeError) as error:
            return self.json_reply({"error": str(error)}, 422)

    def loop_post(self):
        if (self.path not in ("/api/night-plan", "/api/field-check") or self.headers.get_all("Host") != [URL[7:]]
                or self.headers.get_all("Origin") != [URL] or self.headers.get_all("Transfer-Encoding")):
            return self.send_error(403)
        try:
            lengths = self.headers.get_all("Content-Length") or []
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,4}", lengths[0]) or not 0 < int(lengths[0]) <= 4096:
                raise ValueError("Send one JSON body of at most 4096 bytes")
            payload = json.loads(self.rfile.read(int(lengths[0])))
            if self.path == "/api/field-check":
                from loop_field import save_field_check
                return self.json_reply(save_field_check(self.loop_store(), payload))
            return self.json_reply(self.loop_store().save_plan(payload))
        except (KeyError, OSError, ValueError, TypeError) as error:
            return self.json_reply({"error": str(error)}, 422)

    def do_POST(self):
        if self.path.startswith("/api/"):
            return self.loop_post()
        if self.path not in ("/experiment", "/import", "/straight/pull", "/straight/git", "/motion/start", "/motion/config", "/motion/simulate", "/motion/next", "/motion/propose", "/motion/nightly", "/motion/adopt-model", "/motion/discover") or self.headers.get("Origin") != URL or self.headers.get("Host") != URL[7:]:
            return self.send_error(403)
        if not job_lock.acquire(blocking=False):
            return self.reply(b"Experiment in progress", "text/plain", 409)
        handed_to_worker = False
        try:
            if self.path == "/motion/discover":
                from motion_setup import discover
                return self.reply(json.dumps(discover(), ensure_ascii=False).encode(), "application/json")
            if self.path in ("/motion/start", "/motion/config", "/motion/simulate", "/motion/next", "/motion/propose", "/motion/nightly", "/motion/adopt-model"):
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4096:
                    raise ValueError("試験条件を確認してください")
                payload = json.loads(self.rfile.read(size))
                if self.path == "/motion/config":
                    motion_jobs.configure(payload)
                    return self.reply(b"{}", "application/json")
                if self.path == "/motion/simulate":
                    series_id = motion_series.simulate(payload, job_lock)
                    handed_to_worker = True
                    return self.reply(json.dumps({"id": series_id}).encode(), "application/json", 201)
                if self.path == "/motion/adopt-model":
                    motion_series.adopt_model(payload)
                    return self.reply(b"{}", "application/json", 200)
                if self.path == "/motion/nightly":
                    handed_to_worker = motion_series.queue_nightly(payload, job_lock)
                    return self.reply(b"{}", "application/json", 202)
                if self.path == "/motion/propose":
                    motion_series.propose(payload, job_lock)
                    return self.reply(b"{}", "application/json", 202)
                if self.path == "/motion/next":
                    job_id = motion_series.next_run(payload, job_lock)
                else:
                    job_id = motion_jobs.start(payload, job_lock)
                handed_to_worker = True
                return self.reply(json.dumps({"id": job_id}).encode(), "application/json", 202)
            if self.path in ("/straight/pull", "/straight/git"):
                from pull_straight import ROOT, collect, collect_git
                size = int(self.headers.get("Content-Length", 0))
                if not 0 < size <= 4096:
                    raise ValueError("終了済み試験のフォルダを入力してください")
                remote_dir = json.loads(self.rfile.read(size))
                if self.path == "/straight/pull" and not isinstance(remote_dir, str):
                    raise ValueError("試験フォルダを指定してください")
                config_path = STORE / "straight-ssh.json"
                config = json.loads(config_path.read_text()) if config_path.exists() else {}
                try:
                    evaluator = Path(config.get("evaluator_dir", ROOT / "tools/linux"))
                    if self.path == "/straight/git":
                        report = collect_git(remote_dir["ref"], remote_dir["directory"], evaluator, STORE / "straight")
                    else:
                        report = collect(config.get("host", "simsync-minipc"), remote_dir, evaluator, STORE / "straight")
                    content = report.read_bytes()
                except (ImportError, OSError, subprocess.SubprocessError) as error:
                    raise ValueError(f"取得・評価に失敗しました。Git は fetch 済みの参照とフォルダを確認してください。{error}") from error
                self.reply(content, "application/json", location="/straight/result/" + report.parent.name)
                return
            if self.path == "/import":
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8_000_000:
                    raise ValueError("ログ2件の合計を8 MB以内にしてください")
                files = json.loads(self.rfile.read(size))
                if not isinstance(files, list) or len(files) != 2:
                    raise ValueError("正転・逆転のログを2件選択してください")
                key = import_logs([(Path(item["name"]).name, item["text"].encode()) for item in files])
                return self.reply(json.dumps({"dataset": key}).encode(), "application/json")
            dataset = self.dataset()
            directory = workspace(dataset) / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
            directory.mkdir(parents=True)
            save(directory, phase="planning", message="過去の正転結果から次の実験を計画しています")
            threading.Thread(target=execute, args=(directory, dataset), daemon=False).start()
            handed_to_worker = True
        except (KeyError, ValueError, TypeError, AttributeError, IndexError) as error:
            return self.reply(str(error).encode(), "text/plain;charset=utf-8", 422)
        finally:
            if not handed_to_worker:
                job_lock.release()
        self.reply(b"{}", "application/json", 202)


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    motion_jobs.recover()
    motion_series.recover()
    for path in STORE.rglob("runs/*/state.json"):
        state = json.loads(path.read_text())
        if state["phase"] in ("planning", "running"):
            save(path.parent, phase="error", message="前回の実験は中断されました。再実行できます。")
    return server


def main():
    os.umask(0o077)
    if "--no-open" in sys.argv:
        with start_server() as server:
            server.serve_forever()
        return

    from desktop import run_window
    run_window(start_server, URL, job_lock)


if __name__ == "__main__":
    main()
