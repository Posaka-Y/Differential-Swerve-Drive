"""Serve the Pixel app's read-only telemetry on an explicitly selected LAN IP."""
import argparse
import fcntl
import ipaddress
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent


def openssl(*args):
    subprocess.run(["openssl", *map(str, args)], check=True, stdout=subprocess.DEVNULL)


def credentials(directory, address):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    ca, key = directory / "DSD-monitor-CA.crt", directory / "ca.key"
    cert, server_key = directory / f"server-{address}.crt", directory / "server.key"
    with (directory / "issuance.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            work = Path(tmp)
            if ca.exists() != key.exists():
                raise RuntimeError("CA certificate and key are incomplete. Restore the matching pair.")
            if not ca.exists():
                openssl("req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
                        "-noenc", "-days", "1825", "-subj", "/CN=DSD Local Monitor CA",
                        "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
                        "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                        "-keyout", work / "ca.key", "-out", work / "ca.crt")
                (work / "ca.key").replace(key)
                (work / "ca.crt").replace(ca)
            if not server_key.exists():
                openssl("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                        "-out", work / "server.key")
                (work / "server.key").replace(server_key)
            openssl("req", "-new", "-key", server_key, "-subj", "/CN=DSD Monitor",
                    "-out", work / "server.csr")
            ext = work / "extensions"
            ext.write_text(f"subjectAltName=IP:{address}\nbasicConstraints=critical,CA:FALSE\n"
                           "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n")
            openssl("x509", "-req", "-in", work / "server.csr", "-CA", ca,
                    "-CAkey", key, "-set_serial", str(int.from_bytes(os.urandom(16), "big") or 1),
                    "-days", "90", "-extfile", ext, "-out", work / "server.crt")
            (work / "server.crt").replace(cert)
    return ca, cert, server_key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ip",
        type=ipaddress.IPv4Address,
        required=True,
        help="IPv4 address assigned to the mini PC on the robot LAN",
    )
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--http-port", type=int, default=0)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--replay", type=Path)
    source.add_argument("--usb", metavar="DEVICE")
    source.add_argument("--central-v3-api", nargs="?", const="http://127.0.0.1:8780", metavar="URL")
    source.add_argument("--central-v3", nargs="?", const="", metavar="DEVICE")
    source.add_argument(
        "--central-v2",
        nargs="?",
        const="",
        default=None,
        metavar="DEVICE",
        help="Stream Central V2 health (CAN, INA228 battery, drive diag, ODOM)",
    )
    source.add_argument(
        "--health-log", type=Path, metavar="JSONL", help="Tail a live Central V2 / canable_rc .jsonl test log"
    )
    source.add_argument(
        "--health-demo",
        action="store_true",
        help="Serve synthetic Robot Health Monitor demo telemetry over HTTPS",
    )
    args = parser.parse_args()
    if args.ip.is_unspecified or args.ip.is_multicast or not 1 <= args.port <= 65535:
        parser.error("Choose the IP of one local interface and a valid port.")
    health = (
        any(x is not None for x in (args.central_v3_api, args.central_v3, args.central_v2, args.health_log))
        or args.health_demo
    )
    if args.http_port and (not health or not 1 <= args.http_port <= 65535 or args.http_port == args.port):
        parser.error("--http-port needs a health source and a distinct valid port")
    os.umask(0o077)
    home = Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local/share"))
    ca, cert, key = credentials(home / "dsd-mobile/tls", str(args.ip))
    print(f"Pixel 接続先   https://{args.ip}:{args.port}\nPixel に渡す公開証明書   {ca}", flush=True)
    if health:
        browser = f"http://{args.ip}:{args.http_port}" if args.http_port else f"https://{args.ip}:{args.port}"
        print(f"スマートフォン Browser  {browser}", flush=True)
        health_app = HERE.parent / "tools/health_monitor/app.py"
        if args.central_v3_api is not None:
            extra = ["--v3-api", args.central_v3_api]
        elif args.central_v3 is not None:
            extra = ["--v3-usb", args.central_v3]
        elif args.health_demo:
            extra = ["--demo"]
        elif args.health_log:
            extra = ["--log", str(args.health_log)]
        else:
            extra = ["--v2-usb", args.central_v2]
        os.execv(
            sys.executable,
            [
                sys.executable,
                str(health_app),
                "--http-port",
                str(args.http_port),
                "--headless",
                "--host",
                str(args.ip),
                "--port",
                str(args.port),
                "--cert",
                str(cert),
                "--key",
                str(key),
                *extra,
            ],
        )
    source_args = (
        ["--usb", args.usb]
        if args.usb
        else ["--replay", str(args.replay or HERE / "android/assets/example.jsonl")]
    )
    os.execv(
        sys.executable,
        [
            sys.executable,
            str(HERE / "bridge.py"),
            "--bind",
            str(args.ip),
            "--port",
            str(args.port),
            "--cert",
            str(cert),
            "--key",
            str(key),
            *source_args,
        ],
    )


if __name__ == "__main__":
    main()
