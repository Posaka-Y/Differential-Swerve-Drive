"""Compact offline V3 MCAP and JSONL analysis."""

import argparse
import json
import sys
from pathlib import Path

from .digest import summarize, write
from .sysid_export import export
from .window import window


def load(p):
    if p.suffix == ".json":
        d = json.loads(p.read_text())
        if d.get("schema") != "dsd-bag-digest/1":
            raise ValueError("expected digest")
        return d
    return summarize(p)


def compare(a, b):
    x, y = load(a), load(b)
    print("metric\tA\tB\tB-A")
    for key in (
        "duration_s",
        "messages",
        "fault_count",
        "timing.gaps",
        "timing.sync_us.p95",
        "estimator.residual_m.p95",
        "estimator.slip_samples",
        "allocation.clipped",
        "power.peak_a",
        "bus.tec",
        *(
            f"drive.{i}.{k}"
            for i in range(1, 4)
            for k in ("tracking_peak", "hold_peak", "rerotations")
        ),
    ):

        def get(d, key=key):
            for part in key.split("."):
                d = (d or {}).get(part)
            return d

        u, v = get(x), get(y)
        if u is not None or v is not None:
            print(key, u, v, round(v - u, 6) if None not in (u, v) else "-", sep="\t")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("eval", "digest", "window", "compare", "export-sysid", "index"):
        p = sub.add_parser(name)
        p.add_argument("path", type=Path)
        if name in ("eval", "digest", "export-sysid"):
            p.add_argument("--out", type=Path)
        if name == "eval":
            p.add_argument("--spec", type=Path)
            p.add_argument("--baseline", type=Path)
            p.add_argument("--strict-exit", action="store_true")
            group = p.add_mutually_exclusive_group()
            group.add_argument(
                "--with-sysid", dest="sysid", action="store_true", default=None
            )
            group.add_argument("--no-sysid", dest="sysid", action="store_false")
        if name == "compare":
            p.add_argument("other", type=Path)
        if name == "export-sysid":
            p.add_argument("--dt", type=float, default=0.005)
        if name == "window":
            for key in ("--t0", "--t1"):
                p.add_argument(key, type=float, required=True)
            p.add_argument("--channels", default="")
            p.add_argument("--max-rows", type=int, default=30)
            p.add_argument("--format", choices=("csv", "json"), default="csv")
    a = parser.parse_args(argv)
    path = a.path
    try:
        if a.action == "eval":
            from .evaluate import evaluate

            out = a.out or (path if path.is_dir() else path.parent / path.stem) / "eval"
            report = evaluate(path, out, a.spec, a.baseline, a.sysid)
            print(report["verdict"], out / "eval_report.md")
            return int(a.strict_exit and report["verdict"] == "FAIL")
        if a.action == "digest":
            out = a.out or (path if path.is_dir() else path.parent / path.stem)
            write(path, out)
            print(out / "digest.json")
        elif a.action == "export-sysid":
            print(json.dumps(export(path, a.out or Path("sysid_dataset"), a.dt)))
        elif a.action == "window":
            window(path, a.t0, a.t1, a.channels, a.max_rows, a.format)
        elif a.action == "compare":
            compare(path, a.other)
        else:
            for p in sorted(
                {f.parent for f in path.rglob("*.mcap")} | set(path.rglob("*.jsonl"))
            ):
                d = summarize(p)
                print(p, d["duration_s"], d["messages"], d["outcome"], sep="\t")
    except (ValueError, OSError, KeyError, TypeError) as e:
        print("bagpack:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
