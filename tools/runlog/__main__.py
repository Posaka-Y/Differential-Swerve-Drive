"""Bounded, offline trial reports."""

import argparse
import csv
import json
import math
import sys
import tempfile
from pathlib import Path

from .analysis import analyze, read


INPUT_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError)


def metrics(r):
    worst = r["worst"] or {}
    e = r["errors"]
    values = {
        "outcome": r["outcome"],
        "duration_s": r["duration_s"],
        "peak_mm": worst.get("peak_mm"),
        "gaps": sum(x["gaps"] for x in e["timing"].values()) if e["timing"] else None,
    }
    for mark in e["estimate"] or []:
        for key in ("x_mm", "y_mm"):
            values[f"step{mark['step']}_{key}"] = mark[key]
    for unit, v in e["tracking"].items():
        values[unit + "_p95_rpm"] = v["p95_abs_rpm"]
    for unit, v in r.get("unverified_seq", {}).items():
        values[unit + "_unverified_p95_rpm"] = v["p95_abs_rpm"]
    for code, count in r["event_counts"].items():
        values["events_" + code] = count
    return values


def markdown(r):
    m = metrics(r)
    lines = [
        f"# {r['id']} · {r['date']} · {r['kind']}",
        f"**{r['outcome']}** {r['duration_s']} s ｜ 最大追従差 {m['peak_mm']} mm ｜ ODOM欠落区間 {m['gaps']}",
        "",
        "|手順|種類|結果|時間 s|p95 mm|",
        "|---|---|---|---:|---:|",
    ]
    for s in r["steps"]:
        lines.append(
            f"|{s['step']}|{s['kind']}|{s['status']}|{s.get('duration_s', '—')}|{s.get('p95_mm', '—')}|"
        )
    lines.append("")
    for mark in r["errors"]["estimate"] or []:
        lines.append(
            f"- 手順{mark['step']} LiDAR−ODOM 前 {mark['x_mm']:+} mm 左 {mark['y_mm']:+} mm"
        )
    for a in r["events"][:8]:
        detail = " ".join(f"{k}={v}" for k, v in list(a.items())[3:])
        lines.append(f"- {a['t_s']:+.4f} s {a['node']} {a['reason']} {detail}".rstrip())
    lines += [
        "",
        "未算出等 " + ", ".join(r["unavailable"]) + " ｜ [詳細](summary.json)",
    ]
    return "\n".join(lines) + "\n"


def summary(path, out):
    r, _ = analyze(path)
    folder = out or (path if path.is_dir() else path.parent / path.stem)
    folder.mkdir(exist_ok=True, parents=True)
    data = json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n"
    for name, content in [("summary.json", data), ("summary.md", markdown(r))]:
        with tempfile.NamedTemporaryFile(
            "w", dir=folder, delete=False, encoding="utf8"
        ) as f:
            f.write(content)
        Path(f.name).replace(folder / name)
    print(folder / "summary.json", len(data), "bytes")


def window(args):
    if not math.isfinite(args.t0 + args.t1) or args.t1 < args.t0:
        raise ValueError("invalid window")
    _, start, _, channels = read(args.path)
    rows = channels.get(args.channel)
    if not rows:
        raise ValueError("unknown or empty channel")
    cols = args.cols.split(",")
    if len(cols) > 16 or not set(cols) <= set(rows[0][1]):
        raise ValueError("unknown or too many columns")
    selected = [(t, v) for t, v in rows if args.t0 <= t - start <= args.t1]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["t_s", *cols])
    n = min(len(selected), args.max_rows)
    for i in range(n):
        t, v = selected[round(i * (len(selected) - 1) / max(1, n - 1))]
        writer.writerow([round(t - start, 6), *(v.get(k) for k in cols)])


def trials(root):
    return sorted(
        {
            p.parent if p.name in ("manual.jsonl", "counts.jsonl", "rc.jsonl") else p
            for p in root.rglob("*.jsonl")
            if p.name in ("manual.jsonl", "counts.jsonl", "rc.jsonl")
            or p.name.startswith("static-")
        }
    )


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in ("summary", "events", "window", "compare", "index"):
        path = Path(argv[0])
        if path.suffix == ".mcap" or any(path.glob("*.mcap")):
            argv.insert(0, "summary")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("summary", "events", "window", "compare", "index"):
        p = commands.add_parser(name)
        p.add_argument("path", type=Path)
        if name == "summary":
            p.add_argument("--out", type=Path)
        if name == "compare":
            p.add_argument("other", type=Path)
        if name == "window":
            p.add_argument("channel")
            p.add_argument("--cols", required=True)
            for key in ("--t0", "--t1"):
                p.add_argument(key, type=float, required=True)
        if name in ("window", "events", "index"):
            p.add_argument(
                "--max-rows",
                type=int,
                default={"window": 30, "events": 16, "index": 100}[name],
            )
    a = parser.parse_args(argv)
    try:
        if not 1 <= getattr(a, "max_rows", 1) <= 500:
            raise ValueError("max-rows must be 1..500")
        if a.path.suffix == ".mcap" or any(a.path.glob("*.mcap")):
            from tools.bagpack import __main__ as bag

            if a.action == "summary":
                return bag.main(
                    ["digest", str(a.path)] + (["--out", str(a.out)] if a.out else [])
                )
            if a.action == "events":
                for event in bag.summarize(a.path)["events"][:a.max_rows]:
                    print(json.dumps(event))
            elif a.action == "window":
                bag.window(a.path, a.t0, a.t1, a.channel, a.max_rows, cols=a.cols)
            elif a.action == "compare":
                bag.compare(a.path, a.other)
            else:
                return bag.main(["index", str(a.path)])
            return 0
        if a.action == "summary":
            summary(a.path, a.out)
        elif a.action == "window":
            window(a)
        elif a.action == "events":
            for e in analyze(a.path)[1][: a.max_rows]:
                print(json.dumps(e, separators=(",", ":")))
        elif a.action == "compare":
            x, y = [metrics(analyze(p)[0]) for p in (a.path, a.other)]
            print("metric\tA\tB\tB-A")
            for k in sorted(x.keys() | y.keys()):
                u, v = x.get(k), y.get(k)
                if u != v:
                    print(
                        k,
                        u,
                        v,
                        round(v - u, 4)
                        if all(isinstance(z, (int, float)) for z in (u, v))
                        else "-",
                        sep="\t",
                    )
        else:
            paths = sorted(
                set(trials(a.path))
                | {
                    p.parent
                    for p in a.path.rglob("plan.json")
                    if (p.parent / "lidar-raw.jsonl").exists()
                }
                | {p.parent for p in a.path.rglob("run_manifest.json")}
            )
            paths += [
                p
                for p in sorted(a.path.glob("????-??-??_*"))
                if p.is_dir() and not any(p in q.parents or p == q for q in paths)
            ]
            if not paths:
                raise ValueError("no trials")
            incomplete = False
            print("id\tdate\tkind\toutcome\tpeak_mm\tgaps")
            for path in paths[: a.max_rows]:
                if path.is_dir() and not any(
                    (path / n).is_file()
                    for n in ("rc.jsonl", "manual.jsonl", "counts.jsonl")
                ):
                    group = (path.relative_to(a.path).parts or (path.name,))[0]
                    print(
                        path.relative_to(a.path),
                        group[:10],
                        group[11:].split("-")[0],
                        "no_jsonl",
                        "-",
                        "-",
                        sep="\t",
                    )
                    continue
                try:
                    r = analyze(path)[0]
                    m = metrics(r)
                except INPUT_ERRORS as exc:
                    incomplete = True
                    relative = path.relative_to(a.path)
                    print(relative, "-", "-", "read_error", "-", "-", sep="\t")
                    print(f"runlog: {relative}: {str(exc)[:140]}", file=sys.stderr)
                    continue
                print(
                    path.relative_to(a.path),
                    r["date"],
                    r["kind"],
                    r["outcome"],
                    m["peak_mm"],
                    m["gaps"],
                    sep="\t",
                )
            return int(incomplete)
        return 0
    except INPUT_ERRORS as exc:
        print("runlog:", str(exc)[:140], file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
