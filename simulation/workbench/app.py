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
        if self.headers.get("Host") != f"127.0.0.1:{PORT}":
            return self.send_error(403)
        if urlsplit(self.path).path == "/state":
            try:
                dataset = self.dataset()
                states = [json.loads(p.read_text()) for p in sorted(workspace(dataset).glob("runs/*/state.json"))]
                data = dict(app="dsd-workbench", models=models(dataset), real=measured(dataset), jobs=states,
                            datasets=[path.parent.name for path in sorted(STORE.glob("datasets/*/observations.json"))], busy=job_lock.locked())
                self.reply(json.dumps(data, allow_nan=False).encode(), "application/json")
            except (KeyError, OSError, ValueError) as error:
                self.reply(str(error).encode(), "text/plain;charset=utf-8", 422)
        elif re.fullmatch(r"/straight/result/[0-9a-f]{64}", self.path):
            report = STORE / "straight" / self.path.split("/")[-1] / "evaluation.json"
            if not report.is_file():
                return self.send_error(404)
            self.reply(report.read_bytes(), "application/json")
        elif self.path in ("/straight/", "/straight/reference.js", "/straight/compare.js"):
            name = self.path.split("/")[-1] or "index.html"
            mime = "text/javascript" if name.endswith(".js") else "text/html"
            self.reply((HERE / "straight" / name).read_bytes(), mime + ";charset=utf-8")
        elif self.path == "/":
            self.reply((HERE / "index.html").read_bytes(), "text/html;charset=utf-8")
        else:
            self.send_error(404)

    def dataset(self):
        return parse_qs(urlsplit(self.path).query).get("dataset", ["original"])[0]

    def do_POST(self):
        if urlsplit(self.path).path not in ("/experiment", "/import", "/straight/pull", "/straight/git") or self.headers.get("Origin") != URL or self.headers.get("Host") != URL[7:]:
            return self.send_error(403)
        if not job_lock.acquire(blocking=False):
            return self.reply(b"Experiment in progress", "text/plain", 409)
        try:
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
                job_lock.release()
                return
            if self.path == "/import":
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8_000_000:
                    raise ValueError("ログ2件の合計を8 MB以内にしてください")
                files = json.loads(self.rfile.read(size))
                if not isinstance(files, list) or len(files) != 2:
                    raise ValueError("正転・逆転のログを2件選択してください")
                key = import_logs([(Path(item["name"]).name, item["text"].encode()) for item in files])
                job_lock.release()
                return self.reply(json.dumps({"dataset": key}).encode(), "application/json")
            dataset = self.dataset()
            directory = workspace(dataset) / "runs" / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + uuid4().hex[:8])
            directory.mkdir(parents=True)
            save(directory, phase="planning", message="過去の正転結果から次の実験を計画しています")
            threading.Thread(target=execute, args=(directory, dataset), daemon=False).start()
        except (KeyError, ValueError, TypeError, AttributeError, IndexError) as error:
            job_lock.release()
            return self.reply(str(error).encode(), "text/plain;charset=utf-8", 422)
        except Exception:
            job_lock.release()
            raise
        self.reply(b"{}", "application/json", 202)


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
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
