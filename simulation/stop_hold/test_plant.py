"""Constitutive-law checks only. Inputs are artificial and do not assert a fit."""

import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
DRIVER = r"""
#include "plant.h"
#include <assert.h>
#include <math.h>

int main(void) {
    hold_shaft_t fixed = hold_shaft_init(10, 0, 500);
    fixed.current = 500;
    for (int i = 0; i < 5000; ++i) {
        assert(hold_shaft_step(&fixed, 500) == 0);
        assert(fixed.stuck && fixed.rotor_deg == 10);
    }
    // Phase is optional. This pair has the same current, different friction.
    hold_shaft_t high = hold_shaft_init(180, 0, 500);
    hold_shaft_t low = hold_shaft_init(90, 0, 500);
    high.modulation = low.modulation = .2;
    high.current = low.current = 500;
    assert(hold_shaft_limit(&high) == 600 && hold_shaft_limit(&low) == 400);
    assert(hold_shaft_step(&high, 500) == 0);
    assert(hold_shaft_step(&low, 500) > 0 && low.preload < 0);

    // Delayed breakaway changes with preload, load and relaxation, without
    // passing the elapsed time, label or desired event to the plant.
    for (int sign = -1; sign <= 1; sign += 2) {
        for (int k = 1; k <= 3; ++k) {
            hold_shaft_t a = hold_shaft_init(0, -sign * 80, 300);
            a.tau_s = 0.25 * k;
            a.external_raw = sign * 40;
            a.current = sign * 280;
            int steps = 0;
            while (a.stuck && ++steps < 2000)
                hold_shaft_step(&a, sign * 280);
            const double exact = a.tau_s * log(80./20.);
            assert(fabs((steps-1) * .001 - exact) < .001001);
            assert(sign * a.rpm > 0 && sign * a.rotor_deg > 0);
            a.external_raw = 0;
            for (int j = 0; j < 5000; ++j)
                hold_shaft_step(&a, 0);
            assert(a.stuck && a.rpm == 0);
        }
    }
    // Mirrored commands and shaft phase should give mirrored trajectories.
    hold_shaft_t x = hold_shaft_init(36, -50, 450);
    hold_shaft_t y = hold_shaft_init(-36, 50, 450);
    x.modulation = y.modulation = .1;
    for (int i = 0; i < 3000; ++i) {
        double u = i < 250 ? 600 : i < 500 ? -700 : 0;
        assert(fabs(hold_shaft_step(&x,u) + hold_shaft_step(&y,-u)) < 1.e-10);
        assert(fabs(x.rotor_deg+y.rotor_deg) < 1.e-10);
    }
}
"""


class TestHoldPlant(unittest.TestCase):
    def test_constitutive_laws(self):
        root = HERE.parents[1] / "firmware/build"
        root.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            binary = Path(tmp) / "test-plant"
            subprocess.run(
                [
                    "cc",
                    "-std=c11",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-I",
                    HERE,
                    "-x",
                    "c",
                    "-",
                    "-lm",
                    "-o",
                    binary,
                ],
                input=DRIVER,
                text=True,
                cwd=tmp,
                check=True,
            )
            subprocess.run([binary], cwd=tmp, check=True)


if __name__ == "__main__":
    unittest.main()
