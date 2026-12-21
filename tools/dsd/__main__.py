import argparse
import json
import sys
import time
from http.client import HTTPException

from .report import evaluate, render
from .source import acquire
from .diagnose import diagnose_live, diagnose_path, render_diagnosis
from .explain import TABLES, decode, name
from .watch import watch


def output(result, as_json):
    if not as_json:
        print(render_diagnosis(result))
        return

    def compact():
        return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    for key in ("timeline", "pre_fault", "causes", "actions"):
        while len(compact().encode()) >= 2047 and len(result.get(key, [])) > 2:
            result["truncated"] = True
            keep = (len(result[key])+3)//4
            result[key] = result[key][:keep] + result[key][-keep:]
    print(compact())


def decoded_status(report):
    for row in report["nodes"]:
        node = row["node"]
        if node == "central":
            keys = dict(state="op_state", reason="op_reason", flags="degraded")
        elif node.startswith("drive"):
            keys = dict(state="drive_state", reason="drive_fault")
        elif node == "odom":
            keys = dict(flags="odom_quality")
        else:
            continue
        for key, kind in keys.items():
            if row.get(key) is not None:
                row[key] = f"{row[key]}({name(kind, row[key])})"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only DSD inspection")
    parser.add_argument("command", choices=["status", "preflight", "diagnose", "watch", "explain"])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--api-port", type=int, default=8780)
    parser.add_argument("--port", help="allow exclusive standalone fallback if monitor refuses connection")
    parser.add_argument("--expected-build", type=lambda s: int(s, 0))
    parser.add_argument("--stage", choices=["unpowered", "bench", "ground", "all"], default="all")
    parser.add_argument("--no-upper", action="store_true")
    parser.add_argument("path", nargs="?")
    parser.add_argument("--decode", action="store_true")
    parser.add_argument("--interval", type=float, default=.2)
    parser.add_argument("--count", type=int)
    parser.add_argument("--no-clear", action="store_true")
    for key in TABLES:
        parser.add_argument("--"+key.replace("_", "-"), type=lambda s: int(s, 0))
    args = parser.parse_intermixed_args(argv)
    if args.path and args.command != "diagnose":
        parser.error("only diagnose accepts a path")
    try:
        if args.command == "explain":
            items = {k: decode(k, v) for k, v in vars(args).items() if k in TABLES and v is not None}
            if not items:
                parser.error("specify a code to explain")
            if args.json:
                print(json.dumps(items, ensure_ascii=False, separators=(",", ":")))
            else:
                for k, item in items.items():
                    print(k+"={code} {name}  {summary}  {cause} → {action}".format(**item))
            return 0
        if args.command == "watch":
            watch(args.api_port, args.port, args.interval, args.count, not args.no_clear, sys.stdout)
            return 0
        if args.path:
            output(diagnose_path(args.path), args.json)
            return 0
        try:
            source, snapshot = acquire(args.api_port, args.port)
        except ValueError as exc:
            if args.api_port == 8780 and not args.port and "monitor unavailable" in str(exc):
                try:
                    acquire(18780, None)
                except Exception:
                    raise exc from None
                raise ValueError(
                    "monitor unavailable on :8780 (ob_demo monitor is active on :18780; pass --api-port 18780)"
                ) from None
            raise
        previous = window = None
        if source == "monitor":
            previous = snapshot
            start = time.monotonic()
            time.sleep(1.05)
            _, snapshot = acquire(args.api_port, None)
            window = round((time.monotonic() - start) * 1000)
        report = evaluate(snapshot, source, args.port, args.expected_build, args.stage,
                          args.no_upper, previous, window)
        if args.command == "diagnose":
            if previous:
                snapshot = dict(snapshot, previous=previous)
            output(diagnose_live(snapshot, report), args.json)
            return 0
        if args.command == "status" and args.decode:
            decoded_status(report)
        failed = any(c["result"] == "FAIL" for c in report["checks"])
        if args.json:
            key = "nodes" if args.command == "status" else "checks"
            print(json.dumps({k: v for k, v in report.items() if k == key or k not in ("nodes", "checks")},
                             allow_nan=False, separators=(",", ":")))
        else:
            print(render(report, args.command))
        return int(args.command == "preflight" and failed)
    except KeyboardInterrupt:
        return 130
    except (OSError, HTTPException, EOFError, ImportError, ValueError, TypeError, LookupError,
            AttributeError, OverflowError) as exc:
        error = " ".join(str(exc).split())[:160]
        print(json.dumps({"error": error}) if args.json else f"ERROR {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
