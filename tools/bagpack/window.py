import csv
import json
import math
import sys

from .mcap_reader import read


def window(path, t0, t1, channels="", max_rows=30, fmt="csv", cols=""):
    if not math.isfinite(t0 + t1) or t1 < t0 or max_rows < 1:
        raise ValueError("invalid window")
    rows = []
    for t, k, d in read(path):
        if t0 <= round(t, 9) <= t1 and (not channels or k in channels.split(",")):
            rows.append(
                dict(
                    t=round(t, 9),
                    topic=k,
                    **{
                        key: v
                        for key, v in d.items()
                        if key not in ("t", "topic")
                        and (not cols or key in cols.split(","))
                    },
                )
            )
            if len(rows) >= max_rows:
                break
    if fmt == "json":
        print(json.dumps(rows, ensure_ascii=False))
    else:
        writer = csv.DictWriter(
            sys.stdout, dict.fromkeys(["t", "topic"] + [k for r in rows for k in r])
        )
        writer.writeheader()
        writer.writerows(rows)
