import argparse
import json
import sys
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
    args = parser.parse_args(argv)
    try:
        source, snapshot = acquire(args.api_port, args.port)
        report = evaluate(snapshot, source, args.port, args.expected_build)
        failed = any(c["result"] == "FAIL" for c in report["checks"])
        if args.json:
            key = "nodes" if args.command == "status" else "checks"
            print(json.dumps(dict(schema=report["schema"], source=source, **{key: report[key]}),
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
