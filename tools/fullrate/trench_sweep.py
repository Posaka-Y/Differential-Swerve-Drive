"""Generate ideal 20 ms trench references for the standalone C++ drive bench."""
import csv
import math
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"ros2_ws/src/dsd_ros2"))
from dsd_ros2.trajectory import TrenchFourSmooth, chunk


def run(team, speed):
    route = TrenchFourSmooth(speed, team)
    route.heading = math.pi if team == "blue" else 0.
    packets = b"".join(chunk(route, i+1, 1, i*20000, 0)
                       for i in range(math.ceil(route.duration/.02)))
    result = subprocess.run([ROOT/"central_firmware/build/host/sil/trench_sweep"],
                            input=packets, stdout=subprocess.PIPE, check=True, timeout=90)
    rows = list(csv.DictReader(result.stdout.decode().splitlines(), delimiter=" "))
    keys = set()
    for row in rows:
        values = {key: float(value) for key, value in row.items()}
        if not all(map(math.isfinite, values.values())):
            raise ValueError("non-finite sweep metric")
        keys.add(tuple(values[k] for k in ("inertia", "phase_ms", "lead_ms", "adaptive")))
    if len(rows) != 72 or len(keys) != 72:
        raise ValueError("incomplete or duplicate sweep conditions")
    return rows


if __name__ == "__main__":
    writer = None
    for team in ("blue", "red"):
        for speed in (1., 1.5, 2.):
            rows = run(team, speed)
            if writer is None:
                writer = csv.DictWriter(sys.stdout, ["team", "speed_mps", *rows[0]], lineterminator="\n")
                writer.writeheader()
            writer.writerows(dict(row, team=team, speed_mps=speed) for row in rows)
