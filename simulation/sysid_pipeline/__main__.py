"""Identify and inspect offline model candidates."""

import argparse
import csv
import json
import math
import shutil
import sys
from pathlib import Path

from . import drive_fit, odom_fit
from . import profile_schema as schema


def read(path):
    with path.open() as f:
        return [
            {k: float(v) for k, v in r.items() if v and math.isfinite(float(v))}
            for r in csv.DictReader(f)
        ]


def fit_dataset(root, kt=1, omega0=1, units_per_amp=819.2):
    m = json.loads((root / "manifest.json").read_text())
    if m["schema"] != "dsd-sysid-dataset/1":
        raise ValueError("invalid dataset schema")
    rows = read(root / "odom_sysid.csv")
    cut = 0.7 * rows[-1]["t"]
    drive = drive_fit.fit(
        read(root / "drive_sysid.csv"), cut, kt, omega0, m["max_age_s"]
    )
    odom = odom_fit.fit(rows, cut, m["max_age_s"])
    return schema.build(m, drive, odom, kt, omega0, units_per_amp, cut)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("fit", "validate", "export-profile"):
        p = sub.add_parser(name)
        p.add_argument("path", type=Path)
        if name != "validate":
            p.add_argument("--out", type=Path, required=True)
        if name == "fit":
            for key, default in [("kt", 1), ("omega0", 1), ("units-per-amp", 819.2)]:
                p.add_argument("--" + key, type=float, default=default)
    a = parser.parse_args(argv)
    root = a.path
    try:
        if a.action == "fit":
            if not all(
                math.isfinite(x) and x > 0 for x in (a.kt, a.omega0, a.units_per_amp)
            ):
                raise ValueError("positive finite parameters required")
            profile = fit_dataset(root, a.kt, a.omega0, a.units_per_amp)
            name = "candidate_sim_profile.json"
        else:
            profile = json.loads(
                (
                    root / "candidate_sim_profile.json" if root.is_dir() else root
                ).read_text()
            )
            root = root if root.is_dir() else root.parent
            profile["validated_on_holdout"] = schema.validate(profile)
            if a.action == "validate":
                print(
                    json.dumps(
                        {"validated_on_holdout": profile["validated_on_holdout"]}
                    )
                )
                return 0 if profile["validated_on_holdout"] else 1
            name = "sim_model_profile.json"
            if (a.out / name).exists():
                raise ValueError("profile already exists")
        schema.save(a.out, profile, name)
        if root.resolve() != a.out.resolve():
            shutil.copyfile(
                root / "trajectory_replay.json", a.out / "trajectory_replay.json"
            )
        print(a.out / name)
        return 0
    except (ValueError, KeyError, OSError, IndexError) as e:
        parser.error(str(e))


if __name__ == "__main__":
    sys.exit(main())
