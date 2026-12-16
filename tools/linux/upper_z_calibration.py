"""Derive a diagnostic Z scale from uninterrupted edge pairs, with independent encoder origins."""
import argparse
import csv
import json
from pathlib import Path
from statistics import median

from upper_z_position import CAD_CONTACT_MM, NOMINAL_MM_PER_COUNT

SPAN_MM = CAD_CONTACT_MM[8] - CAD_CONTACT_MM[4]
NOMINAL_COUNTS = SPAN_MM / NOMINAL_MM_PER_COUNT


def anchors_for(rows, order):
    groups = []
    previous = None
    for row in rows:
        if previous is not None:
            step = (row["raw"] - previous["raw"] + 32768) % 65536 - 32768
            if (not 0 < row["ms"] - previous["ms"] <= 300 or abs(step) >= 28000
                    or row["total"] - previous["total"] != step):
                raise ValueError("encoder continuity lost")
        if row["contact"] in (4, 8):
            if previous is None or previous["contact"] != row["contact"]:
                groups.append([])
            groups[-1].append(row)
        previous = row
    if [group[0]["contact"] for group in groups] != order:
        raise ValueError(f"expected contact order {order}")
    # Choose the quietest three consecutive samples of each held contact.
    anchors = []
    for group in groups:
        windows = [group[i:i+3] for i in range(len(group)-2)]
        if not windows:
            raise ValueError("switch held too briefly")
        def spread(window):
            values = [row["total"] for row in window]
            return max(values) - min(values)
        quiet = min(windows, key=spread)
        if spread(quiet) > .001 * NOMINAL_COUNTS:
            raise ValueError("no stable endpoint")
        anchors.append(median(row["total"] for row in quiet))
    return anchors


def calibrate(rows, descent=None):
    if descent is None:
        first, top, last = anchors_for(rows, [4, 8, 4])
        second_top = top
    else:
        first, top = anchors_for(rows, [4, 8])
        second_top, last = anchors_for(descent, [8, 4])
    up, down = first - top, last - second_top
    if any(abs(value / NOMINAL_COUNTS - 1) > .03 for value in (up, down)):
        raise ValueError("travel outside the provisional 3 percent window")
    return dict(lower_start=first, upper=top, lower_end=last, up_counts=up,
                down_counts=down, span_difference_counts=down-up, descent_upper=second_top,
                counts_per_mm=(up + down) / (2 * SPAN_MM), nominal_counts=NOMINAL_COUNTS)


def read_rows(path):
    rows = []
    with path.open() as stream:
        for line in stream:
            if line.startswith("{"):
                row = json.loads(line)
                if row.get("phase") == "z_manual":
                    rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--descent", type=Path, help="separate upper-lower run")
    args = parser.parse_args()
    rows = read_rows(args.log)
    descent = read_rows(args.descent) if args.descent else None
    result = calibrate(rows, descent)
    print(json.dumps(result, indent=2))
    runs = [(args.log.name, rows, result["upper"])]
    if args.descent:
        runs.append((args.descent.name, descent, result["descent_upper"]))
    with args.csv.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["run", "elapsed_ms", "raw", "unwrapped", "contact", "z_model_mm"])
        for name, samples, top in runs:
            for row in samples:
                height = CAD_CONTACT_MM[8] - (row["total"] - top) / result["counts_per_mm"]
                writer.writerow([name, row["ms"] - samples[0]["ms"], row["raw"], row["total"],
                                 {4:"J503",8:"J504"}.get(row["contact"], ""), round(height, 4)])


if __name__ == "__main__":
    main()
