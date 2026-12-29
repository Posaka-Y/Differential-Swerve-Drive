"""Offline incident reports for closed MCAP trials."""

import argparse
import sys
from pathlib import Path

from .codes import CODES
from .report import analyze, summarize


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, nargs="?")
    p.add_argument("--codes", action="store_true")
    p.add_argument("--output-root", type=Path, help="write to ROOT/TRIAL/diagnostics")
    args = p.parse_args(argv)
    if args.codes:
        for code, title in CODES.items():
            print(code, title)
        return 0
    if not args.folder:
        p.error("trial folder required")
    out = (
        args.output_root / args.folder.resolve().name / "diagnostics"
        if args.output_root
        else None
    )
    try:
        report = analyze(args.folder, out)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f"解析不可  {exc}", file=sys.stderr)
        return 1
    print(summarize(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
