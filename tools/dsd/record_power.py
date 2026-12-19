"""24 V切断・接続の印と通信診断を記録。ローカル監視APIのGETのみ。"""
import argparse
import json
import select
import sys
import time
from http.client import HTTPException
from pathlib import Path

from .source import acquire

COUNTERS = ("odom_tx_alst", "odom_tx_errors", "odom_tx_retries", "odom_tx_drops",
            "can1_rx_loss_events", "can3_rx_loss_events")


def sample(port):
    _, snap = acquire(port, None)  # never open a standalone transport
    central, diag = snap["central"], snap["diagnostics"]
    fields = next((d["values"] for d in diag.get("status", []) if d["name"] == "Central"), {})
    return dict(central_us=central.get("central_time_us"), boot=central.get("boot_id"),
                central_age_ms=central["age_ms"], diag_age_ms=diag["age_ms"], **fields)


def valid(row, key):
    source = "drive" if key.startswith("can3") else "odom"
    age = int(row.get(source+"_link_age_ms", -1))
    diag = row.get("diag_age_ms")
    return (row.get("boot") and int(row.get("odom_boot", 0)) and key in row
            and diag is not None and 0 <= diag < 250
            and 0 <= age < (250 if source == "drive" else 1000)-diag)


def summarize(rows):
    marks = [(r["t"], f"{i} {r['mark']}") for i, r in
             enumerate((r for r in rows if "mark" in r), 1)]
    totals = {"印なし": {}}
    for _, label in marks:
        for side in ("前", "後"):
            totals[label+side] = {}
    for a, b in zip(rows, rows[1:]):
        t = b["t"]
        at, label = min(marks, key=lambda m: abs(t-m[0]), default=(t-2, ""))
        bucket = totals[label+("前" if t < at else "後") if abs(t-at) <= 1 else "印なし"]
        for k in COUNTERS:
            if (not valid(a, k) or not valid(b, k) or a["boot"] != b["boot"]
                    or a["odom_boot"] != b["odom_boot"] or t-a["t"] >= .25
                    or int(b[k]) < int(a[k]) or int(b[k]) == 65535):
                bucket[k] = None
            elif bucket.get(k, 0) is not None:
                bucket[k] = bucket.get(k, 0) + int(b[k])-int(a[k])
    return totals


def increments(rows):
    """Every counter step with its time, so a late or forgotten mark loses nothing."""
    steps = []
    for a, b in zip(rows, rows[1:]):
        change = {k: int(b[k])-int(a[k]) for k in COUNTERS
                  if valid(a, k) and valid(b, k) and int(b[k]) != int(a[k])}
        if change:
            steps.append((b["t"], change))
    return steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--api-port", type=int, default=18780)
    args = parser.parse_args()
    print("測位診断は約250 ms周期。Enterで切断・接続を交互に記録。任意の印も入力可。qで終了。")
    rows = []
    start = time.monotonic()
    count = 0
    with args.output.open("x", buffering=1) as log:
        try:
            while True:
                mark = None
                if select.select([sys.stdin], [], [], .1)[0]:
                    line = sys.stdin.readline()
                    if not line or line.strip() == "q":
                        break
                    mark = line.strip() or ("切断", "接続")[count % 2]
                    count += 1
                row = dict(t=time.monotonic()-start, unix_ns=time.time_ns())
                if mark:
                    row["mark"] = mark
                    print(f"{row['t']:.3f} s {mark}")
                try:
                    row.update(sample(args.api_port))
                except (OSError, HTTPException, ValueError) as exc:
                    row["error"] = str(exc)
                print(json.dumps(row, ensure_ascii=False), file=log)
                rows.append(row)
        except KeyboardInterrupt:
            pass
    print("最寄りの印の前後各1秒、他は印なし。増分はAPI観測時刻で集計。? は比較不能。")
    print(*COUNTERS)
    for label, values in summarize(rows).items():
        print(label, *(values[k] if values.get(k) is not None else "?" for k in COUNTERS))
    for t, change in increments(rows):
        print(f"{t:.3f} s 増分", *(f"{k}={v:+d}" for k, v in change.items()))


if __name__ == "__main__":
    main()
