#!/usr/bin/env python3
"""Wait for the robot LAN IPv4 address at boot, then exec mobile/serve.py."""

from __future__ import annotations

import argparse
import ipaddress
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVE_PY = REPO_ROOT / "mobile" / "serve.py"
ADDR_RE = re.compile(r"^\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)/\d+")


def list_global_ipv4(interface: str | None = None) -> list[tuple[str, str]]:
    """Return [(iface, ip)] for global non-loopback IPv4 addresses."""
    found: list[tuple[str, str]] = []
    try:
        out = subprocess.check_output(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=3,
        )
        for line in out.splitlines():
            m = ADDR_RE.match(line.strip())
            if not m:
                continue
            iface, ip = m.group(1), m.group(2)
            if interface and iface != interface:
                continue
            if iface.startswith(("docker", "br-", "veth", "virbr")):
                continue
            addr = ipaddress.IPv4Address(ip)
            if addr.is_loopback or addr.is_link_local or addr.is_multicast:
                continue
            found.append((iface, ip))
    except (OSError, subprocess.SubprocessError):
        pass

    if not found and not interface:
        # Fallback via UDP route lookup (no packets sent)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                ip = s.getsockname()[0]
                addr = ipaddress.IPv4Address(ip)
                if not addr.is_loopback and not addr.is_link_local:
                    found.append(("default", ip))
        except OSError:
            pass

    # Prefer Wi-Fi / robot AP interfaces (wl*) first
    found.sort(key=lambda item: (0 if item[0].startswith("wl") else 1, item[0], item[1]))
    return found


def wait_for_ip(preferred_ip: str | None, interface: str | None, wait_seconds: float) -> str:
    deadline = time.monotonic() + max(0.0, wait_seconds)
    while True:
        candidates = list_global_ipv4(interface)
        ips = [ip for _, ip in candidates]
        if preferred_ip and preferred_ip != "auto":
            if preferred_ip in ips:
                return preferred_ip
        elif ips:
            return ips[0]
        if time.monotonic() >= deadline:
            if preferred_ip and preferred_ip != "auto":
                # Allow serve.py to fail loudly or bind if static IP appears right away
                return preferred_ip
            raise RuntimeError("Timed out waiting for a robot LAN IPv4 address")
        time.sleep(1.0)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ip", default="auto", help="Static robot LAN IPv4 address, or 'auto' to detect automatically"
    )
    parser.add_argument("--iface", default=None, help="Optional network interface name (e.g. wlan0)")
    parser.add_argument("--port", type=int, default=8765, help="HTTPS port (default 8765)")
    parser.add_argument(
        "--wait-seconds", type=float, default=120.0, help="Max seconds to wait for network IP at boot"
    )
    modes = {
        "v3-api": "--central-v3-api",
        "v3-usb": "--central-v3",
        "v2-usb": "--central-v2",
        "demo": "--health-demo",
    }
    parser.add_argument("--mode", choices=modes, default="v3-api")
    parser.add_argument("--http-port", type=int, default=8766)
    parser.add_argument("--demo", action="store_true", help="Serve demo telemetry instead of the selected source")
    args = parser.parse_args(argv)

    ip = wait_for_ip(args.ip, args.iface, args.wait_seconds)
    mode_flag = "--health-demo" if args.demo else modes[args.mode]
    print(f"[autostart] Launching serve.py on https://{ip}:{args.port} ({mode_flag})", flush=True)
    os.execv(
        sys.executable,
        [
            sys.executable,
            str(SERVE_PY),
            "--ip",
            ip,
            "--port",
            str(args.port),
            "--http-port",
            str(args.http_port),
            mode_flag,
        ],
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
