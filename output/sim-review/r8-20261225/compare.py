"""One nominal blue TrenchFourFast pass using a separately compiled V3 SIL probe."""
import argparse
from pathlib import Path
from unittest.mock import patch

from dsd_ros2.trajectory import TrenchFourFast
import relax


class Bench(relax.base.Bench):
    def summarize(self, z, stops):
        super().summarize(z, stops)
        # Skip the 40 ms scheduling margin. One sample per ms, any of six motors.
        rows = self.y[40:self.count]
        peak = abs(rows[:, :, 7:9]).max(axis=(1, 2))
        print(f"peak_raw={peak.max():.0f} limit_ms={(peak >= self.limit).sum()} "
              f"scaling_ms={rows[:, :, 11].any(axis=1).sum()}")
        if peak.max() != self.limit:
            raise ValueError("expected a run reaching the selected firmware limit")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("probe", type=Path)
    parser.add_argument("limit", type=int, choices=(4000, 6000))
    args = parser.parse_args()
    Bench.limit = args.limit  # For measurement only, never passed to the controller.
    relax.base.e.v3_field_lab.LIB = args.probe.resolve()
    with patch.object(relax.base, "Bench", Bench), patch.object(relax, "route", return_value=TrenchFourFast()):
        result = relax.evaluate((("fast", 3, 0, 0, 0, 0), 4))
    for key in ("seconds", "peak", "sil_peak", "true_mm", "applied_mm", "sil_mm", "cut_mm"):
        print(f"{key}={result[key]:.6f}")
