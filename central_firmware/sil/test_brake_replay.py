"""Synthetic constant speed, braking, and invalid timestamp checks."""
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.link.dsd_link import trajectory_chunk


def trial(accel, age=5000):
    data = bytearray()
    for i in range(40):
        tick = 1000000+i*10000
        t = i*.01
        v = 1+accel*t
        x = t+.5*accel*t*t
        # Measured velocity is held up to the timestamp of the state.
        data.extend(f"{tick} {tick-age} {x-v*age*1e-6} 0 0 {v} 0 0\n".encode())
        data.extend(trajectory_chunk(i+1, 1, tick, [(20000, x, v, accel, *([0.]*8))]*3))
    return subprocess.run([sys.argv[1]], input=data, capture_output=True)


def scores(accel):
    result = trial(accel)
    result.check_returncode()
    rows = [list(map(float, line.split())) for line in result.stdout.splitlines()[1:]]
    assert len(rows) == 24
    return rows


if __name__ == "__main__":
    constant = scores(0.)
    assert abs(constant[0][4]-5) < .001
    # Removing the baseline's 5 mm feedback bias also changes the simulated motion.
    assert abs(constant[1][4]-4.4092) < .001
    assert constant[1][4:] == constant[5][4:]  # No lead at constant speed.
    brake = scores(-.5)
    assert brake[5][4] > brake[1][4]  # Lead on an already perfect stop would undershoot.
    # No lead when the measured speed is below the reference.
    assert brake[7][4] < brake[5][4]
    assert trial(0., -1).returncode == 2
