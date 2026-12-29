"""Offline only. Sweep DRDY loss relative to the F405 100 Hz sensor group."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path

from test_rotation_arm import BUILD, images, power_trial


def measure(phase, build, release, transient=0, delay=0):
    rig = power_trial(build=build, release=release, sensor_delay_ms=delay)
    rig.advance(phase)
    start = rig.ms
    rig.sensor.data_ready = False
    if transient:
        # F405 latches ODOM_GYRO_GAP after a 10 ms sampling gap.
        # Restoring DRDY alone cannot restore validity while powered.
        rig.advance(transient)
        rig.sensor.data_ready = True
        rig.advance(40)
        if transient == 8:
            assert rig.central.coil and rig.state[7] == 2
        else:
            assert not rig.central.coil and rig.state[7:10] == (5, 5, 0)
        rig.advance(1200)  # the operator input expires
        assert not rig.central.coil and rig.epoch == 1
        if transient == 8:
            assert "odom_fault_cause" not in rig.diag[1]
        else:
            assert rig.diag[1]["odom_fault_cause"] == (1 if transient == 12 else 3)
        return
    while rig.central.coil and rig.ms - start < 80:
        rig.advance(1)
    elapsed = rig.ms - start
    assert not rig.central.coil and elapsed < 80
    rig.sensor.data_ready = True
    for _ in range(1150):
        rig.advance(1)
        assert not rig.central.coil and rig.epoch == 1
    fields = rig.diag[1]
    assert rig.state[7:10] == (5, 5, 0) and fields["degraded_flags"] & 0x8000
    assert not rig.cmd_count and not rig.grants
    first_us = fields["odom_fault_at_us"] - start*1000
    assert 0 < first_us <= elapsed*1000
    return delay, phase, first_us, elapsed, fields["odom_fault_cause"]


def run_case(args):
    return measure(*args)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r6-build", type=Path, help="compare the archived R6 ELF/BIN build")
    parser.add_argument("--candidate", action="store_true", help="skip archived central byte comparison")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    old = args.r6_build
    build = old or BUILD
    release = None if args.candidate else (images.CENTRAL_20261221_R6 if old else images.CENTRAL_20261221_R11)
    for duration in (8, 12, 16):
        measure(0, build, release, transient=duration)
    print("sensor_delay_ms,phase_ms,first_invalid_us,coil_off_ms,first_cause")
    cases = [(i, build, release, 0, delay) for delay, i in product(range(5), range(10))]
    with ProcessPoolExecutor(max_workers=args.jobs) as workers:
        rows = list(workers.map(run_case, cases))
    for row in rows:
        print(*row, sep=",")
    late = [row for row in rows if row[3] > 35]
    assert not late, late
