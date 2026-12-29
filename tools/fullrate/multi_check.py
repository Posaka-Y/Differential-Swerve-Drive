"""無励磁・指令元停止確認後のみ。点検専用OBと同じ監視APIを読む。"""

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from tools.dsd.report import evaluate
from tools.dsd.source import acquire
from tools.linux.v3_preflight import find_dualsense

HERE = Path(__file__).resolve().parent
TAGS = [0x91FA9B2E, *["88922300"] * 3, "9e08a46f"]
COUNTERS = [
    "can3_rx_loss_events",
    "can1_rx_loss_events",
    "odom_tx_drops",
    *[f"drive{i}_sequence_gaps" for i in (1, 2, 3)],
]
TOPICS = [
    "/camera/image_raw/compressed",
    "/scan",
    "/trial/cross",
    "/odom",
    "/imu/data_raw",
    "/state/drive",
    "/trial/sample",
    "/trial/usb",
]


def sample(snapshot):
    report = evaluate(snapshot, "monitor", expected=TAGS[0])
    nodes = report["nodes"][:5]
    diag = snapshot["diagnostics"]
    fields = next((s["values"] for s in diag["status"] if s["name"] == "Central"), {})
    counts = {}
    for k in COUNTERS:
        odom = k.startswith(("odom", "can1"))
        age = int(fields.get("odom_link_age_ms" if odom else "drive_link_age_ms", -1))
        counts[k] = (
            int(fields[k])
            if k in fields
            and diag["fresh"]
            and 0 <= age
            and age + diag["age_ms"] < (1000 if odom else 250)
            else None
        )
    tags = [n.get("fw") for n in nodes]
    boots = [n.get("boot") for n in nodes]
    return {
        "tags": tags,
        "diagnostic_age_ms": diag["age_ms"],
        "peer_age_ms": fields.get("peer_age_ms"),
        "boots": boots,
        "idle": nodes[0]["state"] == 0,
        "motor_en": nodes[0]["motor"],
        "counts": counts,
        "failed": [c["check"] for c in report["checks"] if c["result"] == "FAIL"],
        "skipped": [c["check"] for c in report["checks"] if c["result"] == "SKIP"],
    }


def compare(rows):
    if not rows:
        return {"ok": False, "reason": "監視API未取得"}
    stable = all(r["boots"] == rows[0]["boots"] and all(r["boots"]) for r in rows)
    counts = {}
    for key in COUNTERS:
        x = [r["counts"][key] for r in rows]
        limit = 65535 if key == "odom_tx_drops" else 4294967295
        known = (
            len(x) > 1
            and stable
            and all(v is not None and 0 <= v < limit for v in x)
            and x == sorted(x)
        )
        counts[key] = {
            "start": x[0],
            "end": x[-1],
            "delta": x[-1] - x[0] if known else None,
        }
    ok = stable and all(
        not r["failed"] and r["tags"] == TAGS and r["idle"] and r["motor_en"] == 0
        for r in rows
    )
    return {
        "ok": ok,
        "first": rows[0],
        "last": rows[-1],
        "stable": stable,
        "counters": counts,
        "failures": sorted({k for r in rows for k in r["failed"]}),
    }


def main():
    subprocess.run(["sha256sum", "--quiet", "-c", "SHA256SUMS"], cwd=HERE, check=True)
    root = Path.home() / "Desktop/Differential-Swerve-Drive"
    free = shutil.disk_usage(root).free
    need = json.loads((HERE / "all/plan.json").read_text())["deadline_s"] * 12 * 1024**2
    pad = find_dualsense()
    if pad is not None:
        pad.close()
    print("SHA-256一致、空き/想定 B", free, need, "パッド", pad is not None, flush=True)
    rows = []
    last = None
    with subprocess.Popen(
        [
            sys.executable,
            str(HERE / "ob_check.py"),
            "check",
            "--seconds",
            "10",
            "--api-port",
            "18780",
        ]
    ) as ob:
        t0 = None
        cli = 1
        while ob.poll() is None:
            time.sleep(0.2)
            try:
                _, snapshot = acquire(18780, None)
            except (OSError, ValueError):
                continue
            now = time.monotonic()
            last = snapshot
            if t0 is None:
                t0 = now
            if now - t0 < 2.5:
                continue
            if not rows:
                start = now
                cli = subprocess.call(
                    [
                        sys.executable,
                        "-m",
                        "tools.dsd",
                        "preflight",
                        "--api-port",
                        "18780",
                        "--expected-build",
                        "0x91fa9b2e",
                    ]
                )
            rows.append(sample(snapshot))
            end = now
    if not rows and last:
        print("起動中の最終値（増分未確認）", sample(last))
    print(
        "観測秒",
        round(end - start, 2) if rows else None,
        "nullは未確認",
        json.dumps(compare(rows), ensure_ascii=False),
    )
    import rclpy

    rclpy.init()
    node = rclpy.create_node("multi_topics_check")
    try:
        time.sleep(1)
        print("配信数（0は未確認）", {k: node.count_publishers(k) for k in TOPICS})
    finally:
        node.destroy_node()
        rclpy.shutdown()
    return int(
        bool(
            ob.returncode
            or cli
            or not compare(rows)["ok"]
            or pad is None
            or free < need
        )
    )


if __name__ == "__main__":
    sys.exit(main())
