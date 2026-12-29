"""Optional field regression, requiring the external archive and localization dependencies."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from .__main__ import summary, trials


def verify(root, out):
    check = TestCase()
    reports = {}
    for p in trials(root):
        if not str(p.relative_to(root)).startswith("2026-12-18_"):
            continue
        dest = out / p.relative_to(root)
        summary(p, dest)
        f = dest / "summary.json"
        check.assertLessEqual(f.stat().st_size, 8192)
        reports[p.name] = json.loads(f.read_text())
    for name in ("c1", "c2", "c3"):
        if reports[name]["errors"]["estimate"] is None:
            why = reports[name].get("unavailable", {}).get("estimate", "unknown")
            raise SystemExit(f"{name}: estimate not computed ({why})")
    for name, x in zip(("c1", "c2", "c3"), (8.5, 20.5, 24.3), strict=True):
        mark = reports[name]["errors"]["estimate"][1]
        check.assertEqual((mark["step"], round(mark["x_mm"], 1)), (4, x))
    leg = reports["h1r_t420"]["steps"][1]
    check.assertEqual([round(leg[k], 1) for k in ("p50_mm", "p95_mm")], [6.7, 22.1])
    h = reports["h2_t420"]
    check.assertEqual(h["duration_s"], 2.919)
    check.assertEqual(h["errors"]["timing"]["odom_imu"]["gaps"], 1)
    (ready,) = [e for e in h["events"] if e["reason"] == "JOG_BUS"]
    check.assertEqual(
        (ready["node"], ready["before"], ready["status"]), ("u3", 0x103, 0x800)
    )
    check.assertTrue(
        any(
            e["node"] == "u3" and e["reason"] == "TEC_max" and e["value"] == 200
            for e in h["events"]
        )
    )
    r = reports["h2r_t420"]
    check.assertEqual(
        (r["outcome"], r["duration_s"], r["worst"]["peak_mm"]),
        ("aborted", 12.404, 150.3),
    )
    check.assertEqual(r["errors"]["timing"]["odom_pose"]["validity"], 63)
    check.assertNotIn("validity", r["event_counts"])
    events = {e["reason"]: e for e in r["events"]}
    check.assertEqual(events["count_drop"]["delta_counts"], [37, -8549, 7926])
    check.assertEqual(round(events["J4_IMU_mismatch"]["t_s"], 3), 12.097)
    print("OK", len(reports), "reports")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        verify(args.root, args.out or Path(tmp))
