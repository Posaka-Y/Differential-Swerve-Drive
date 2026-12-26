"""Replay overview uses exactly the same data and freshness as the seek cursor."""

import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from replay import Timeline
from telemetry import HealthStore, drive_current


def ticks(t, speed, fresh=True):
    return {
        "t": t,
        "wheels": [
            {
                "steer_rad": math.radians(i * 45),
                "wheel_rad_s": speed * i * math.pi / 30,
                "m1_current_a": -i,
                "m2_current_a": 0.5,
                "fresh": fresh,
            }
            for i in (1, 2, 3)
        ],
    }


class DriveTraceTests(unittest.TestCase):
    def build(self, rows):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            path.write_text("\n".join(json.dumps(row) for row in rows))
            return Timeline(path)

    def test_units_and_signs_match_seeks_and_dont_rewrite_history(self):
        t = self.build([ticks(0, -90), ticks(0.1, 0), ticks(0.2, 60), ticks(0.3, 15)])
        self.assertEqual(t.drive_trace[0][1], [45, -90, 1.5])
        self.assertEqual(t.drive_trace[2][3], [135, 180, 3.5])
        store = HealthStore()
        for stamp, *measured in reversed(t.drive_trace):
            t.seek(store, stamp)
            for unit, expected in zip(store.snapshot()["units"], measured):
                state = unit["state"]
                self.assertEqual(
                    [
                        round(x, 4)
                        for x in (
                            state["steer_deg"],
                            state["wheel_rpm"],
                            unit["total_current_a"],
                        )
                    ],
                    expected,
                )
        self.assertEqual(t.drive_trace[0][3][1], -270)

    def test_unknown_current_and_stale_intervals_are_not_zeroes(self):
        self.assertEqual(drive_current({"total_current_a": 0}), 0)
        self.assertIsNone(drive_current({"m1_current_a": 1, "m2_current_a": None}))
        row = ticks(0, 0)
        row["wheels"][1].pop("m2_current_a")
        t = self.build(
            [
                row,
                {"t": 0.25, "spin": [0, 0, 0]},
                ticks(0.5, 10, False),
                ticks(0.75, -5),
            ]
        )
        self.assertEqual(t.drive_trace[0][2], [90, 0, None])
        for sample in t.drive_trace[1:3]:
            self.assertEqual(sample[1:], [[None, None, None]] * 3)
        self.assertEqual(t.drive_trace[3][1], [45, -5, 1.5])

    def test_time_bins_are_bounded_and_timestamped_at_last_observation(self):
        with patch("replay.MAX_TRACE_SAMPLES", 5):
            t = self.build([ticks(i * 0.01, i) for i in range(101)])
        self.assertEqual(len(t.drive_trace), 5)
        self.assertEqual(t.drive_trace[0][0], 0.24)
        self.assertEqual(t.drive_trace[0][1][1], 24)
        self.assertEqual(t.drive_trace[-1][0], t.duration)
        t = self.build([ticks(5, 0), ticks(5, 42)])
        self.assertEqual(len(t.drive_trace), 1)
        self.assertEqual(t.drive_trace[0][3][1], 126)

    @unittest.skipUnless(shutil.which("node"), "Node required for trace math")
    def test_browser_axes_and_gap_lookup(self):
        subprocess.run(
            [
                "node",
                "-e",
                """
const assert=require('node:assert/strict'), trace=require('./traces.js');
const row=[null,null,null], samples=[
  [.1,[100,0,null],row,row], [.2,[135,12,null],[-93,-111,null],row], [.8,row,row,row]
];
assert.deepEqual(trace.bounds(samples,0),{min:-180,max:180});
assert.deepEqual(trace.bounds(samples,1),{min:-150,max:150});
assert.equal(trace.bounds(samples,2),null);
assert.equal(trace.atOrBefore(samples,.09,.25),null);
assert.equal(trace.atOrBefore(samples,.18,.25)[0],.1);
assert.equal(trace.atOrBefore(samples,.2,.25)[0],.2);
assert.equal(trace.atOrBefore(samples,.7,.25),null);
const u={diag_fresh:true,diag:{m1_current_a:-2.5,m2_current_a:1.25}};
assert.equal(trace.current(u),3.75);
assert.equal(trace.current({...u,total_current_a:0}),0);
assert.equal(trace.current({...u,diag_fresh:false}),null);
assert.equal(trace.current({...u,diag:{m1_current_a:1}}),null);
""",
            ],
            cwd=HERE,
            check=True,
            timeout=10,
        )
