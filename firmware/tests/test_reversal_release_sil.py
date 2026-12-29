"""Exercise SIL candidate C through the shared controller, without hardware."""

import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRIVER = r"""
#include "config/unit_control_defaults.h"
#include <assert.h>
#include <math.h>

static unit_controller_t c;
static unit_control_output_t out;

static float tick(float target, float wheel, int permit)
{
    float mode = wheel * 11.f / 32.f;
    unit_measurement_t m = {0, mode, -mode};
    unit_controller_set_target(&c, target, 0);
    c.reversal_permitted = permit;
    unit_controller_update(&c, &m, .001f, &out);
    assert(!c.reversal_permitted);
    assert(fabsf((float)out.motor1_current) <= c.config.current_limit);
    assert(fabsf((float)out.motor2_current) <= c.config.current_limit);
    return c.reversal.delta_raw;
}

static void hold(int sign, int ticks)
{
    unit_controller_config_t cfg = unit_controller_bench_defaults;
    cfg.mode_rpm_filter_tau_s = 0;
    cfg.drive_mode_ki = 0; // isolate release from normal integration
    unit_controller_init(&c, &cfg);
    c.profiled = 1;
    tick(sign * 15, sign * 15, 1);
    tick(sign * 2, sign * 10, 1);
    tick(sign * 1, sign * 2, 1);
    tick(0, sign * 4, 1);
    c.drive_mode_integral = sign * 400;
    for (int t = 0; t < ticks; ++t) {
        assert(tick(0, 0, 1) == 0);
        assert(c.drive_mode_integral == sign * 400);
    }
}

int main(void)
{
    for (int s = -1; s <= 1; s += 2) {
        hold(s, 199);
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        assert(!tick(s, 0, 1));
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        assert(!tick(-s * .04f, 0, 1));
        for (int t = 0; t < 200; ++t) {
            float d = -s * tick(-s, 0, 1);
            assert(d > 0 && d <= DSD_SIL_RELEASE_RATE * .001f);
            assert(s * c.drive_mode_integral >= 0);
            assert(c.steer_mode_integral == 0);
        }
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        c.drive_mode_integral = -s * 50;
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        c.drive_mode_integral = s * 1.f;
        float d = -s * tick(-s, 0, 1);
        assert(fabsf(d - (1.f - expf(-.001f/DSD_SIL_RELEASE_TAU))) < 1e-6f);
        assert(!tick(-s, -s*3.5f, 1)); // departure
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        assert(tick(-s, 0, 1));
        assert(!tick(0, 0, 1)); // withdrawal
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        assert(tick(-s, 0, 1));
        assert(!tick(-s, 0, 0)); // braking, inhibit or loss
        assert(!tick(-s, 0, 1)); // recovery
        hold(s, 200);
        c.combined_saturated = 1;
        assert(!tick(-s, 0, 1));
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        unit_controller_set_steer_rate_ff_rpm(&c, 1);
        assert(!tick(-s, 0, 1));
        hold(s, 200);
        c.reversal_permitted = 1;
        unit_controller_reset(&c);
        assert(!c.reversal_permitted && !c.reversal.travel);
        c.drive_mode_integral = s * 400;
        assert(!tick(-s, 0, 1));
    }
}
"""


class ReversalRelease(unittest.TestCase):
    def test_shared_core(self):
        build = ROOT / "build"
        build.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=build) as tmp:
            driver = Path(tmp) / "reverse"
            for rate in (1000, 2000, 4000, 8000):
                with self.subTest(rate=rate):
                    subprocess.run(
                        [
                            "cc",
                            "-O2",
                            "-std=c11",
                            "-Wall",
                            "-Wextra",
                            "-Werror",
                            "-DDSD_SIL_REVERSAL_RELEASE",
                            f"-DDSD_SIL_RELEASE_RATE={rate}.0f",
                            "-Iinclude",
                            "src/config/unit_control_defaults.c",
                            "src/control/unit_controller.c",
                            "-x",
                            "c",
                            "-",
                            "-lm",
                            "-o",
                            driver,
                        ],
                        input=DRIVER,
                        text=True,
                        check=True,
                        cwd=ROOT,
                    )
                    subprocess.run([driver], check=True, cwd=tmp)
