"""Generate ideal 20 ms trench references for the standalone C++ drive bench."""

import argparse
import csv
import json
import math
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "ros2_ws/src/dsd_ros2"))
from dsd_ros2.trajectory import TrenchFourSmooth, chunk

CONTACT_FIELDS = (
    "mass_kg",
    "izz_kg_m2",
    "mu",
    "longitudinal",
    "lateral",
    "low_speed_mps",
    "brake_scale",
)


def run(team, speed, model=None, contact=None):
    route = TrenchFourSmooth(speed, team)
    route.heading = math.pi if team == "blue" else 0.0
    packets = b"".join(
        chunk(route, i + 1, 1, i * 20000, 0)
        for i in range(math.ceil(route.duration / 0.02))
    )
    command = [ROOT / "central_firmware/build/host/sil/trench_sweep"]
    if model is not None:
        if model["period_s"] != 0.005 or len(model["parameters"]) != 3:
            raise ValueError("expected three 200 Hz responses")
        for unit in model["parameters"]:
            for axis in ("rpm", "angle"):
                if len(unit[axis]) != 4:
                    raise ValueError("invalid response parameters")
                command.extend(map(str, unit[axis]))
    if contact is not None:
        if model is None:
            raise ValueError("contact requires the fitted response model")
        command.extend(str(contact[key]) for key in CONTACT_FIELDS)
    result = subprocess.run(
        command, input=packets, stdout=subprocess.PIPE, check=True, timeout=90
    )
    rows = list(csv.DictReader(result.stdout.decode().splitlines(), delimiter=" "))
    keys = set()
    for row in rows:
        values = {key: float(value) for key, value in row.items()}
        if not all(map(math.isfinite, values.values())):
            raise ValueError("non-finite sweep metric")
        keys.add(
            tuple(values[k] for k in ("inertia", "phase_ms", "lead_ms", "adaptive"))
        )
    expected = 72 if model is None else 18
    if len(rows) != expected or len(keys) != expected:
        raise ValueError("incomplete or duplicate sweep conditions")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--model", type=Path, help="use fitted responses in place of the motor plant"
    )
    parser.add_argument(
        "--contact",
        type=Path,
        help="planar chassis and tire parameters (requires --model)",
    )
    args = parser.parse_args()
    if args.contact and not args.model:
        parser.error("--contact requires --model")
    contact = json.loads(args.contact.read_text()) if args.contact else None
    model = json.loads(args.model.read_text()) if args.model else None
    writer = None
    for team in ("blue", "red"):
        for speed in (1.0, 1.5, 2.0):
            rows = run(team, speed, model, contact)
            if writer is None:
                writer = csv.DictWriter(
                    sys.stdout, ["team", "speed_mps", *rows[0]], lineterminator="\n"
                )
                writer.writeheader()
            writer.writerows(dict(row, team=team, speed_mps=speed) for row in rows)
