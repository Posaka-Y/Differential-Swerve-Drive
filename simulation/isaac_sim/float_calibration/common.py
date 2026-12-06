"""Read the converted lifted-bench telemetry and locate a replay workspace."""

import csv
import gzip
import os
from pathlib import Path
import numpy as np

WORK = Path(os.environ["FLOAT_BENCH_WORK"]).resolve()


def signal(run, unit, kind, fields):
    with gzip.open(run / f"converted/signals/u{unit}_{kind}.csv.gz", "rt") as f:
        return np.array(
            [
                [float(row[k]) for k in ["t_host", *fields]]
                for row in csv.DictReader(f)
                if all(row[k] for k in fields)
            ]
        )
