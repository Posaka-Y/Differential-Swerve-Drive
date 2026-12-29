#!/usr/bin/env python3
"""Robot Health Monitor — instant-launch local server & desktop window.

Examples:
  python3 tools/health_monitor/app.py               # Desktop window, auto-detect USB (or idle)
  python3 tools/health_monitor/app.py --demo        # Desktop window with synthetic waveform
  python3 tools/health_monitor/app.py --log path.jsonl --replay
  python3 tools/health_monitor/app.py --headless --host 0.0.0.0 --port 8766  # For mini PC / LAN
"""

from __future__ import annotations

import argparse
import errno
import gzip
import hashlib
import json
import ssl
import sys
import threading
import webbrowser
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from sources import (
    API_URL,
    REPO_ROOT,
    SourceManager,
    discover_recent_logs,
    discover_serial_ports,
)
from telemetry import HealthStore, finite

from tools.health_monitor.flight import model

INDEX_HTML = (HERE / "index.html").read_bytes()
ASSETS = {
    "/opponent.html": "text/html; charset=utf-8",
    "/flight.js": "text/javascript; charset=utf-8",
    "/traces.js": "text/javascript; charset=utf-8",
    "/recorder.css": "text/css; charset=utf-8",
    "/cad.mjs": "text/javascript; charset=utf-8",
    "/static/three-loader.min.mjs": "text/javascript; charset=utf-8",
    "/static/robot.glb": "model/gltf-binary",
    "/static/swerve-trace.svg": "image/svg+xml",
    "/static/LICENSES.txt": "text/plain; charset=utf-8",
}


@lru_cache(maxsize=len(ASSETS) * 2)
def asset(route, compressed):
    """Only serve bundled assets. Neither local recordings nor arbitrary paths are static files."""
    body = (HERE / route[1:]).read_bytes()
    if compressed:
        body = gzip.compress(body, compresslevel=5, mtime=0)
    return body, '"' + hashlib.sha256(body).hexdigest() + '"'


def make_handler(store: HealthStore, manager: SourceManager):
    class Handler(BaseHTTPRequestHandler):
        # Chromium does not send If-None-Match for HTTP/1.0-only responses.
        # Keep HTTP/1.1 connections reusable for polls but bound idle readers.
        protocol_version = "HTTP/1.1"
        timeout = 10
        disable_nagle_algorithm = True

        def log_message(self, fmt, *args):
            return

        def _send(self, code: int, body: bytes, ctype: str = "application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            if len(body) > 2048 and self._gzip():
                self.send_header("Content-Encoding", "gzip")
                body = gzip.compress(body, compresslevel=1)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _gzip(self):
            return "gzip" in self.headers.get("Accept-Encoding", "").lower().replace(" ", "").split(",")

        def _asset(self, route):
            compressed = self._gzip()
            try:
                body, etag = asset(route, compressed)
            except OSError:
                return self._send(404, b'{"error":"asset unavailable"}')
            cached = self.headers.get("If-None-Match") == etag
            self.send_response(304 if cached else 200)
            self.send_header("Cache-Control", "private, no-cache")
            self.send_header("ETag", etag)
            self.send_header("Vary", "Accept-Encoding")
            if not cached:
                self.send_header("Content-Type", ASSETS[route])
                self.send_header("Content-Length", str(len(body)))
                if compressed:
                    self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            if not cached:
                self.wfile.write(body)

        def _field_proxy(self):
            base = manager.api_url.rstrip("/").removesuffix("/api/v1/state")
            try:
                with urlopen(Request(base + self.path, method=self.command), timeout=0.8) as response:
                    payload = response.read()
            except OSError:
                self._send(503, b'{"error":"field unavailable"}')
                return
            self._send(200, payload)

        def do_GET(self):
            route, _, query = self.path.partition("?")
            if route in ASSETS:
                return self._asset(route)
            if self.path in ("/api/field", "/api/map"):
                return self._field_proxy()
            if self.path == "/healthz":
                self._send(200, b'{"ok":true}')
            elif route in ("/", "/index.html"):
                self._send(200, INDEX_HTML, "text/html; charset=utf-8")
            elif self.path == "/api/model":
                self._send(200, json.dumps(model()).encode())
            elif route == "/api/replay":
                meta = manager.replay_control(include_trace=parse_qs(query).get("trace") == ["1"])
                self._send(200, json.dumps(meta, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode())
            elif self.path == "/api/state":
                payload = json.dumps(finite(store.snapshot()), ensure_ascii=False, allow_nan=False).encode(
                    "utf-8"
                )
                self._send(200, payload)
            elif self.path in ("/api/v1/state", "/state"):
                payload = json.dumps(store.mobile_v1_snapshot(), ensure_ascii=False, allow_nan=False).encode(
                    "utf-8"
                )
                self._send(200, payload)
            elif route == "/api/sources":
                payload = json.dumps(
                    {
                        "ports": discover_serial_ports(),
                        "logs": discover_recent_logs(limit=100, query=parse_qs(query).get("q", [""])[0]),
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                self._send(200, payload)
            else:
                self._send(404, b'{"error":"not found"}')

        def do_POST(self):
            if self.path == "/api/field/clear":
                return self._field_proxy()
            try:
                length = int(self.headers.get("Content-Length", "0") or "0")
                if not 0 <= length <= 16384:
                    raise ValueError()
                body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
                if not isinstance(body, dict):
                    raise TypeError("expected a JSON object")
            except (TypeError, ValueError):
                self.close_connection = True
                self._send(400, b'{"error":"invalid json"}')
                return

            if self.path == "/api/replay":
                try:
                    data = manager.replay_control(body)
                except (ValueError, OverflowError):
                    return self._send(400, b'{"error":"invalid replay control"}')
                if data is None:
                    return self._send(409, b'{"error":"no indexed recording"}')
                return self._send(200, json.dumps(data).encode())
            if self.path == "/api/source":
                mode = body.get("mode")
                port = body.get("port")
                if port and port not in [
                    p["path"]
                    for p in discover_serial_ports()
                    if (p["kind"] == "central_v3") == (mode == "v3_usb")
                ]:
                    self._send(400, b'{"error":"unknown port"}')
                    return
                if mode == "idle":
                    manager.start_idle()
                elif mode == "v3_api":
                    manager.start_v3_api(manager.api_url)
                elif mode == "v3_usb":
                    manager.start_v3_usb(port)
                elif mode in ("usb", "v2_usb"):
                    manager.start_usb(port=body.get("port"))
                elif mode == "demo":
                    manager.start_demo()
                elif mode == "log" and isinstance(body.get("path"), str):
                    try:
                        path = Path(body["path"]).resolve()
                        log_root = (REPO_ROOT / ".local").resolve()
                    except (OSError, RuntimeError, ValueError):
                        return self._send(400, b'{"error":"invalid path"}')
                    speed = body.get("speed", 1.0)
                    replay = body.get("replay", path.suffix == ".mcap")
                    if not (
                        path.is_relative_to(log_root)
                        and (path.suffix == ".jsonl" or path.suffix == ".mcap" and replay is True)
                        and type(speed) in (int, float)
                        and 0.1 <= speed <= 8
                        and path.is_file()
                    ):
                        self._send(400, b'{"error":"expected local JSONL or MCAP replay"}')
                        return
                    manager.start_log(str(path), replay=bool(replay), speed=speed)
                else:
                    self._send(400, b'{"error":"unsupported source"}')
                    return
                self._send(200, b'{"ok":true}')
            elif self.path == "/api/demo-fault":
                ok = manager.set_demo_fault(bool(body.get("enabled", False)))
                self._send(200, json.dumps({"ok": ok}).encode("utf-8"))
            elif self.path == "/api/reset-peaks":
                store.reset_peaks()
                self._send(200, b'{"ok":true}')
            else:
                self._send(404, b'{"error":"not found"}')

    return Handler


def already_running(url: str) -> bool:
    try:
        with urlopen(url + "/api/state", timeout=1.5) as resp:
            return json.load(resp).get("app") == "dsd-health-monitor"
    except (OSError, ValueError):
        return False


def launch_desktop_window(start_server, url: str, manager: SourceManager) -> bool:
    """Open a native Ubuntu window via Gtk3 + WebKit2 (same pattern as SimSync)."""
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gio, Gtk, WebKit2
    except Exception:  # noqa: BLE001 - broken optional GTK bindings must allow browser fallback
        return False

    app = Gtk.Application(
        application_id="org.differentialswerve.HealthMonitor", flags=Gio.ApplicationFlags.FLAGS_NONE
    )
    server = None

    def activate(application):
        nonlocal server
        win = application.get_active_window()
        if win:
            win.present()
            return
        if server is None:
            try:
                server = start_server()
            except OSError as exc:
                if exc.errno == errno.EADDRINUSE and already_running(url):
                    server = None
                else:
                    raise
            if server is not None:
                threading.Thread(target=server.serve_forever, daemon=True).start()

        win = Gtk.ApplicationWindow(application=application, title="SWERVE TRACE")
        win.set_default_size(1260, 820)
        win.set_icon_name("utilities-system-monitor")
        view = WebKit2.WebView()
        win.add(view)
        win.show_all()
        view.load_uri(url)

    app.connect("activate", activate)
    try:
        app.run([])
    finally:
        manager.stop()
        if server is not None:
            server.shutdown()
            server.server_close()
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SWERVE TRACE — Robot Health Monitor (read-only)")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (use 0.0.0.0 for LAN)")
    parser.add_argument("--also-host", help="Serve the same recorder on a second interface, e.g. a VPN IPv4")
    parser.add_argument("--port", type=int, default=8766, help="HTTP port (default 8766)")
    parser.add_argument("--http-port", type=int, default=0)
    parser.add_argument("--v3-api", nargs="?", const=API_URL)
    parser.add_argument(
        "--observe-ros", action="store_true", help="Subscribe to local ROS 2 evidence alongside V3 API"
    )
    parser.add_argument(
        "--input-profile",
        choices=("auto", "multi", "manual"),
        default="auto",
        help="V3 API display hint only, does not select a controller",
    )
    parser.add_argument(
        "--observe-pad",
        action="store_true",
        help="Observe local DualSense without grabbing it alongside V3 API",
    )
    parser.add_argument("--v3-usb", nargs="?", const="")
    parser.add_argument(
        "--usb",
        "--v2-usb",
        nargs="?",
        const="",
        default=None,
        help="Connect to Central V2 USB (auto-detect if omitted)",
    )
    parser.add_argument("--log", help="Watch/replay JSONL or replay an MCAP file")
    parser.add_argument("--replay", action="store_true", help="Replay --log from start")
    parser.add_argument("--demo", action="store_true", help="Start with synthetic demo waveform")
    parser.add_argument("--headless", action="store_true", help="Run HTTP server only (no window)")
    parser.add_argument(
        "--browser", action="store_true", help="Open default web browser instead of Gtk window"
    )
    parser.add_argument("--cert", help="TLS certificate path for HTTPS (used with --key)")
    parser.add_argument("--key", help="TLS private key path for HTTPS (used with --cert)")
    args = parser.parse_args(argv)
    if bool(args.cert) != bool(args.key):
        parser.error("--cert and --key must be supplied together")

    if args.also_host and args.http_port:
        parser.error("--also-host and --http-port both request a second listener")
    if args.http_port and (not args.cert or args.http_port == args.port or not 1 <= args.http_port <= 65535):
        parser.error("--http-port requires TLS and a distinct valid port")
    store = HealthStore()
    manager = SourceManager(store)
    manager.input_profile = args.input_profile

    from tools.health_monitor.observers import observe_pad, observe_ros

    if args.observe_pad:
        manager.taps.append(observe_pad)
    if args.observe_ros:
        manager.taps.append(observe_ros)
    manager.api_url = args.v3_api or API_URL
    if args.v3_api is not None:
        manager.start_v3_api(manager.api_url)
    elif args.v3_usb is not None:
        manager.start_v3_usb(args.v3_usb)
    elif args.demo:
        manager.start_demo()
    elif args.log:
        manager.start_log(args.log, replay=args.replay)
    elif args.usb is not None:
        manager.start_usb(port=args.usb or None)
    else:
        # Default: poll V3 Monitor API without claiming USB exclusively
        manager.start_v3_api(manager.api_url)

    class Server(ThreadingHTTPServer):
        companion = None

        def server_close(self):
            if self.companion:
                self.companion.shutdown()
                self.companion.server_close()
                self.companion = None
            super().server_close()

    def start_server():
        srv = Server((args.host, args.port), make_handler(store, manager))
        try:
            if args.cert:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                tls.load_cert_chain(args.cert, args.key)
                srv.socket = tls.wrap_socket(srv.socket, server_side=True)
            if args.http_port or args.also_host:
                address = (args.also_host or args.host, args.http_port or args.port)
                other = ThreadingHTTPServer(address, make_handler(store, manager))
                try:
                    if args.also_host and args.cert:
                        other.socket = tls.wrap_socket(other.socket, server_side=True)
                    threading.Thread(target=other.serve_forever, daemon=True).start()
                except Exception:
                    other.server_close()
                    raise
                srv.companion = other
        except Exception:
            srv.server_close()
            manager.stop()
            raise
        return srv

    scheme = "https" if args.cert else "http"
    display_host = "127.0.0.1" if args.host in ("0.0.0.0", "") else args.host
    url = f"{scheme}://{display_host}:{args.port}"

    if args.headless:
        srv = start_server()
        print(f"SWERVE TRACE listening on {url} (bind {args.host}:{args.port})", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            manager.stop()
            srv.shutdown()
            srv.server_close()
        return 0

    if not args.browser and launch_desktop_window(start_server, url, manager):
        return 0

    # Fallback: start server + open browser
    try:
        srv = start_server()
    except OSError as exc:
        if exc.errno == errno.EADDRINUSE and already_running(url):
            webbrowser.open(url)
            return 0
        raise
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"SWERVE TRACE: {url}", flush=True)
    webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        manager.stop()
        srv.shutdown()
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
