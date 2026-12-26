"""Negative controls for the offline gate. These tests must never invoke a nested build."""
import contextlib
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import verify_v3_fortress as gate
from tools.runlog import fortress


class FortressTest(unittest.TestCase):
    def test_catalog(self):
        runs = fortress.catalog()
        self.assertEqual(len(runs), 21)
        self.assertEqual(set(fortress.FAULTS), {"b1", "b2", "b3", "b4", "s1", "h2_t420", "h2r_t420"})
        self.assertEqual(len([r for r in runs.values() if r["control"]]), 14)

    def reject(self, changes, names):
        # Replace observations only. Exercise the actual CLI exit path and per-run diff.
        def observations(binary, trial):
            name = next(k for k, v in runs.items() if v["elapsed_s"] == trial.duration)
            if name in changes:
                return changes[name]
            if name in fortress.FAULTS:
                code, lo, hi, _ = fortress.FAULTS[name]
                return {code: trial.duration - (lo + hi) / 2000}
            return {}

        runs = fortress.catalog()
        error = io.StringIO()
        with (patch.object(gate, "build_and_test"), patch.object(fortress, "classify", observations),
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(error)):
            self.assertEqual(gate.main(["--fixtures-only"]), 1)
        for name in names:
            self.assertIn(name + ":", error.getvalue())

    def test_five_of_seven_fails(self):
        self.reject({"b3": {}, "h2_t420": {}}, ["b3", "h2_t420"])

    def test_false_positive_and_miss_cannot_cancel(self):
        self.reject({"a1": {"PAIR": 1}, "b1": {}}, ["a1", "b1"])

    def test_wrong_kind_extra_alarm_and_late_alarm(self):
        self.reject({"h2r_t420": {"PAIR": 12.09715}, "b3": {"J4": .3, "BODY_YAW_LIMIT": .705087},
                     "b1": {"PAIR": .909}}, ["h2r_t420", "b3", "b1"])

    def test_bus_requires_transition_not_host_reason(self):
        trial = fortress.fixture(fortress.catalog()["h2_t420"])
        with patch.object(fortress, "fusion", return_value={}):
            self.assertEqual(fortress.classify(None, trial), {"U3_JOG_BUS": 2.914})
            trial.ready[3].pop()
            self.assertEqual(fortress.classify(None, trial), {})
            trial.ready.pop(3)
            with self.assertRaisesRegex(ValueError, "U3"):
                fortress.classify(None, trial)

    def test_incomplete_nonfinite_or_unknown_flags(self):
        segment = [(0., [0]*8)]
        for output in ("", "0 0 nan 0 0 0", "4 0 0 0 0 0"):
            with (patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, output)),
                  self.assertRaises(ValueError)):
                fortress.fusion("dummy", segment)

    def test_reject_stale_gains_even_with_expected_hash(self):
        layout = gate.link.LAYOUT[gate.link.CONTROL_DIAG]
        wire = layout.pack(0, gate.control_gains.GAINS_HASH, *([0.]*7))
        with (patch.object(gate, "command"), contextlib.redirect_stdout(io.StringIO()),
              self.assertRaisesRegex(ValueError, "CONTROL_DIAG")):
            gate.parity(Path("."), wire)

    def test_explicit_empty_archive_is_not_a_skip(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "h2r_t420"):
            fortress.verify(None, Path(tmp))
