"""Check host-time evidence and central generation matching."""
import gzip
import json
from pathlib import Path
import tempfile
import struct
import unittest

from motion_trace import inspect_trace
from tools.linux.runlog import STATE, TRAJECTORY


def command(t, sequence, rpm, wheel=1):
    data = TRAJECTORY.pack(8, 2, sequence, 20000, 0, 0, 0, rpm * 1000, 0, 0)
    return dict(t=t, tx_id=hex(0x230 + wheel), data=data.hex())


def state(t, epoch, applied, rpm, wheel=1):
    data = STATE.pack(8, epoch, 3, 9, applied, 0, 0, 0, rpm * 1000, 0, 0, 0, 0, 0)
    return dict(t=t, id=hex(0x2B0 + wheel), data=data.hex())


def diag(t, wheel, current, sequence, *, valid=True, epoch=2):
    data = bytearray(64)
    struct.pack_into("<QQQI", data, 0, 8, epoch, wheel, sequence)
    struct.pack_into("<h", data, 34, current)
    struct.pack_into("<I", data, 60, 2 if valid else 0)
    return dict(t=t, id=hex(0x2D0 + wheel), data=data.hex())


def pose(t, x, y, *, generation=1):
    return dict(odom_rec=dict(id="0x304", received_monotonic_s=t, boot=9,
                              frame_epoch=generation, config_revision=1,
                              value=dict(validity=7, x_mm=x, y_mm=y, yaw_deg=0)))


class MotionTraceTest(unittest.TestCase):
    def inspect(self, rows, name="manual.jsonl"):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            open_log = gzip.open if name.endswith(".gz") else open
            with open_log(directory / name, "wt", encoding="utf-8") as stream:
                for row in rows:
                    stream.write(json.dumps(row) + "\n")
            return inspect_trace(directory, {}, {})

    def test_timed_first_moving_sequence_and_epoch(self):
        result = self.inspect([
            dict(t=10, event="float_step", kind="drive", index=2),
            dict(t=10.01, input=dict(rx=0, ry=-0.5, deadman=True)),
            command(10.02, 5, 20),
            state(10.03, 1, 5, 18),
            state(10.06, 2, 5, 4),
            state(10.07, 2, 5, 5),
            dict(t=10.2, event="float_step", kind="rest", index=3),
        ], "manual.jsonl.gz")
        self.assertEqual(result["l1_input_samples"], 1)
        self.assertEqual(result["transitions"][0]["event_to_l1_input_ms"], 10)
        self.assertEqual(result["transitions"][0]["wheels"]["1"], {
            "event_to_command_ms": 20, "command_to_applied_ms": 40, "command_to_wheel_ms": 40,
        })
        self.assertEqual(result["coverage"]["1"]["moving_applied_sequences_observed"], 1)
        self.assertEqual(result["coverage"]["2"]["state_samples"], 0)

    def test_distance_transition_prefers_leg_event(self):
        result = self.inspect([
            dict(t=1, event="straight_waiting_for_options"),
            dict(t=2, event="straight_power_requested"),
            dict(t=4, event="straight_leg_input", direction=1),
            dict(t=4.001, event="straight_motion_requested", direction="roundtrip"),
            command(4.01, 35, 10),
            dict(t=5, event="straight_leg_input", direction=0),
            dict(t=6, event="straight_end"),
        ], "roundtrip.jsonl")
        self.assertEqual(result["startup"]["options_wait_ms"], 1000)
        self.assertEqual(len(result["transitions"]), 1)
        transition = result["transitions"][0]
        self.assertEqual(transition["direction"], 1)
        self.assertEqual(transition["duration_ms"], 1000)
        self.assertIsNone(transition["wheels"]["1"]["command_to_applied_ms"])


    def test_translation_observations_exclude_spin_and_unmatched_diag(self):
        moving = [command(t, seq, 20, wheel) for seq, t in enumerate((10.01, 10.05, 10.09, 10.13), 1)
                  for wheel in (1, 2, 3)]
        samples = [
            pose(10.01, 0, 0),
            state(10.02, 2, 1, 12),
            state(10.03, 2, 1, 13),
            state(10.05, 2, 2, 14),
            diag(10.03, 1, -100, 1),
            diag(10.035, 2, 200, 1),
            diag(10.04, 3, 100, 1),
            diag(10.055, 1, -100, 1),
            diag(10.09, 1, 900, 2),
            diag(10.09, 2, 1, 2, valid=False),
            diag(10.09, 3, 1, 2),
            pose(10.15, 100, 10),
        ]
        spin = [command(10.21, 10, 20, wheel) for wheel in (1, 2, 3)]
        spin += [diag(10.23, wheel, 800, 3) for wheel in (1, 2, 3)]
        result = self.inspect([
            dict(t=10, event="float_step", kind="drive", rpm=20, deg=90),
            *moving, *samples, dict(t=10.15, event="float_step", kind="rest"),
            dict(t=10.20, event="float_step", kind="spin"), *spin,
            dict(t=10.30, event="manual_end"),
        ])
        observed = result["randomization_observations"]
        self.assertEqual(observed, {"u1_drive_share": 0.25, "u2_drive_share": 0.5, "u3_drive_share": 0.25,
                                    "u1_state_gap_std_ms": 7.071, "lateral_drift_mm": -100})
        self.assertEqual(result["randomization_counts"]["matched_diag_snapshots"], 1)
        self.assertEqual(result["randomization_counts"]["state_gaps"], {"1": 2, "2": 0, "3": 0})


if __name__ == "__main__":
    unittest.main()
