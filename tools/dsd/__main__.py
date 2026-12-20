import argparse
import json
import sys
import time
from http.client import HTTPException

from .report import evaluate, render
from .source import acquire


def main(argv=None):
    parser = argparse.ArgumentParser(description="Read-only DSD inspection")
    parser.add_argument("command", choices=["status", "preflight"])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--api-port", type=int, default=8780)
    parser.add_argument("--port", help="allow exclusive standalone fallback if monitor refuses connection")
    parser.add_argument("--expected-build", type=lambda s: int(s, 0))
    parser.add_argument("--stage", choices=["unpowered", "bench", "ground", "all"], default="all")
    parser.add_argument("--no-upper", action="store_true")
    args = parser.parse_args(argv)
    try:
        source, snapshot = acquire(args.api_port, args.port)
        previous = window = None
        if source == "monitor":
            previous = snapshot
            start = time.monotonic()
            time.sleep(1.05)
            _, snapshot = acquire(args.api_port, None)
            window = round((time.monotonic() - start) * 1000)
        report = evaluate(snapshot, source, args.port, args.expected_build, args.stage,
                          args.no_upper, previous, window)
        failed = any(c["result"] == "FAIL" for c in report["checks"])
        if args.json:
            key = "nodes" if args.command == "status" else "checks"
            print(json.dumps({k: v for k, v in report.items() if k == key or k not in ("nodes", "checks")},
                             allow_nan=False, separators=(",", ":")))
        else:
            print(render(report, args.command))
        return int(args.command == "preflight" and failed)
    except (OSError, HTTPException, EOFError, ImportError, ValueError, TypeError, LookupError,
            AttributeError, OverflowError) as exc:
        error = " ".join(str(exc).split())[:160]
        print(json.dumps({"error": error}) if args.json else f"ERROR {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
