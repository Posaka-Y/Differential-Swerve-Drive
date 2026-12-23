"""Four-trench directional residual sensitivity. Offline only."""

import csv
import sys
from concurrent.futures import ProcessPoolExecutor

from trench_lead import trial


def cases():
    for tuning in ("base", "kp5", "kp6", "kd", "corner", "unit1"):
        for route in ("standard", "cap", "fast"):
            for branch in (0, 1):
                for lag in (25, 10, 40):
                    yield route, "both40", branch, lag, tuning, 1.0
                    if tuning in ("base", "kp6"):
                        yield route, "both40", branch, lag, tuning, 1.4
    for route, profile in (
        ("slow", "b40"),
        ("slow", "r15"),
        ("slow", "both40"),
        ("gentle", "b40"),
    ):
        for branch in (0, 1):
            yield route, profile, branch, 25, "base", 1.0
            if profile == "both40":
                yield route, profile, branch, 25, "kp6", 1.0


def run(case):
    route, profile, branch, lag, tuning, stress = case
    return trial(
        (route, profile, lag, False, 5), branch=branch, tuning=tuning, stress=stress
    )


if __name__ == "__main__":
    with ProcessPoolExecutor(12) as pool:
        for i, row in enumerate(pool.map(run, cases())):
            if not i:
                writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            sys.stdout.flush()
