import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import record_power as recorder


class Recording(unittest.TestCase):
    def test_marker_windows_and_idle_are_disjoint(self):
        rows = []
        for i in range(61):
            row = dict(t=i/10, boot=16, odom_boot=132, diag_age_ms=5,
                       drive_link_age_ms=10, odom_link_age_ms=30,
                       **dict.fromkeys(recorder.COUNTERS, 106 + i//5))
            if i in (15, 45):
                row["mark"] = "切断" if i == 15 else "接続"
            rows.append(row)
        totals = recorder.summarize(rows)
        for key in recorder.COUNTERS:
            self.assertEqual(sum(v[key] for v in totals.values()), 12)
            self.assertEqual(totals["1 切断前"][key], 2)
            self.assertEqual(totals["2 接続後"][key], 3)
            self.assertEqual(totals["印なし"][key], 2)
        steps = recorder.increments(rows)
        self.assertEqual([t for t, _ in steps], [i/10 for i in range(5, 61, 5)])
        self.assertTrue(all(v == 1 for _, change in steps for v in change.values()))
        rows[42]["odom_boot"] += 1
        self.assertIsNone(recorder.summarize(rows)["2 接続前"]["odom_tx_drops"])

    def test_enter_and_quit_with_monitor_only(self):
        fields = dict(odom_boot=132, led_fresh=1, odom_fault_cause=4,
                      **dict.fromkeys(recorder.COUNTERS, 0))
        snap = dict(central=dict(central_time_us=12345, boot_id=16, age_ms=1),
                    diagnostics=dict(age_ms=5, status=[dict(name="Central", values=fields)]))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"test.jsonl"
            with patch("sys.argv", ["record_power", str(path)]), \
                    patch("sys.stdin", io.StringIO("\n\nq\n")), \
                    patch.object(recorder.select, "select", return_value=([1], [], [])), \
                    patch.object(recorder, "acquire", return_value=("monitor", snap)) as get, \
                    contextlib.redirect_stdout(io.StringIO()):
                recorder.main()
            rows = list(map(json.loads, path.read_text().splitlines()))
        self.assertEqual([r["mark"] for r in rows], ["切断", "接続"])
        self.assertEqual((rows[0]["central_us"], rows[0]["boot"], rows[0]["led_fresh"],
                          rows[0]["odom_fault_cause"]), (12345, 16, 1, 4))
        self.assertEqual(get.call_count, 2)
        self.assertTrue(all(call.args == (18780, None) for call in get.call_args_list))
