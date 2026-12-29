"""Exercise the shared control core in the unmodified and SIL B configurations."""

import math
import subprocess
import tempfile
import unittest
from pathlib import Path

FIRMWARE = Path(__file__).resolve().parents[1]
DRIVER = r"""
#include "config/unit_control_defaults.h"
#include <stdio.h>

int main(void) {
    float measured, target, rate, wheel, axis;
    while (scanf("%f%f%f%f%f", &measured, &target, &rate, &wheel, &axis) == 5) {
        unit_controller_config_t cfg = unit_controller_bench_defaults;
        cfg.angle_kp_rpm_per_deg = 5.5f;
        cfg.steer_mode_kp = 92.0f;
        cfg.steer_position_friction_gain = 0;
        cfg.mode_rpm_filter_tau_s = 0;
        unit_controller_t u;
        unit_controller_init(&u, &cfg);
        u.profiled = 1;
        unit_controller_set_target(&u, wheel, target);
        unit_controller_set_steer_rate_ff_rpm(&u, rate * 8.f / 11.f);
        unit_measurement_t m = {measured, axis * 11.f / 8.f, axis * 11.f / 8.f};
        unit_control_output_t y;
        unit_controller_update(&u, &m, .001f, &y);
        float p = y.scheduled_steer_mode_kp *
            (y.steer_mode_target_rpm - y.steer_mode_measured_rpm);
        printf("%.8f %.8f\n", y.steer_mode_current_unsaturated - p -
            y.steer_mode_integral, y.steer_mode_current_unsaturated);
    }
}
"""


class SteerFF(unittest.TestCase):
    def test_steady_samples(self):
        build = FIRMWARE / "build"
        build.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=build) as tmp:
            for width in (None, 0, 0.125, 0.25, 0.5):
                with self.subTest(width=width):
                    self.check_width(width, Path(tmp) / "driver")

    def check_width(self, width, driver):
        opts = [] if width is None else [f"-DDSD_SIL_STEER_FF_WIDTH={float(width)}f"]
        subprocess.run(
            [
                "cc",
                "-O2",
                "-std=c11",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-Iinclude",
                *opts,
                "src/config/unit_control_defaults.c",
                "src/control/unit_controller.c",
                "-x",
                "c",
                "-",
                "-o",
                driver,
            ],
            cwd=FIRMWARE,
            input=DRIVER,
            text=True,
            check=True,
        )
        span = width or 0.25
        steps = [span * k / 40 for k in range(-80, 81)]
        rows = [(60, 60, k, 0, 0) for k in steps]
        rows.extend(
            [
                (60, 60, span, 15, 0),
                (60, 60, span, 30, 0),
                (60, 60, span, 0, 5),
                (60, 60, span, 0, 10),
            ]
        )
        # Sweep the target across a single adjacent AMT code pair.
        tick = 360 / 4096
        lower = math.floor(60 / tick) * tick
        for i in range(101):
            for measured in (lower, lower + tick):
                rows.append((measured, lower + tick * i / 100, 0, 0, 0))
        rows.extend((m, 60, 0, 0, 0) for m in (lower, lower + tick))
        data = "".join(" ".join(map(str, row)) + "\n" for row in rows)
        result = subprocess.run(
            [driver], input=data, text=True, capture_output=True, check=True
        )
        values = [list(map(float, line.split())) for line in result.stdout.splitlines()]
        self.assertEqual(len(values), len(rows))
        curve = [v[0] for v in values[: len(steps)]]
        self.assertAlmostEqual(curve[80], 0.0, places=5)
        for j, u in enumerate(curve):
            self.assertAlmostEqual(u, -curve[-1 - j], delta=0.001)
            if j:
                self.assertGreaterEqual(u, curve[j - 1] - 0.001)
            if width:
                t = min(abs(steps[j]) / width, 1)
                self.assertAlmostEqual(abs(u), 200 * t * t * (3 - 2 * t), delta=0.001)
            else:
                self.assertAlmostEqual(
                    abs(u), 200 if abs(steps[j]) > 0.01 else 0, delta=0.001
                )
        for v, expected in zip(values[len(steps) :], (100, 0, 100, 0)):
            self.assertAlmostEqual(v[0], expected, delta=0.001)
        signals = [v[1] for v in values[len(steps) + 4 :]]
        jumps = [abs(a - b) for a, b in zip(signals[::2], signals[1::2])]
        print(f"width={width} 60deg={jumps[-1]:.2f} max={max(jumps[:-1]):.2f} raw")
        if width:
            self.assertLess(max(jumps), 225)
        else:
            self.assertAlmostEqual(jumps[-1], 410, delta=1)


if __name__ == "__main__":
    unittest.main()
