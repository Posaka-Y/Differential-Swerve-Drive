"""Compare real drive_init defaults from separate R6 and R7 host builds."""
import csv
import subprocess
from pathlib import Path

import numpy as np

import upper_explore as ex
import wheel_load as w

OUT = Path("output/sim-review/ff4-20261224")
BUILD = Path("firmware/build")


def save(name, rows):
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def stop(gain, lifted):
    # Ramp directly into a zero command, then hold for two seconds.
    cmd = np.zeros((500, 3, 5))
    cmd[:, :, 0] = [-60, 60, 0]
    cmd[40:100, :, 3] = np.arange(60)[:, None] * [1, -1, -1]
    cmd[40:100, :, 4] = [200, -200, -200]
    q = w.params(gain, "base")
    q[1] = 10.25
    if lifted:
        q[8] = 0
    z = w.replay(q, cmd, None if lifted else ex.properties("base")[:4])
    v = z[500:, :, 2] * [1, -1, -1]
    return dict(gain=gain, lifted=int(lifted), peak_rpm=v.max(), min_rpm=v.min(),
                peak_step=abs(np.diff(z[500:510, :, 7:9], axis=0)).max(),
                residual=abs(v[500:]).max(), holding=z[-1, :, 13].sum(),
                restart=w.restart(z, [0.5]))


def main():
    routes, expiry, bench, stops = [], [], [], []
    assert abs(ex.properties("base")[0] - 18.516652) < 1e-6
    for version, exe, expected in (("r6", "probe", 2), ("r7", "drive_v3_app_test", 4)):
        directory = BUILD / version
        data = subprocess.check_output([directory / exe, "--ff-probe"], text=True)
        rows = list(csv.DictReader(data.splitlines()))
        expiry.extend(rows)
        gain = float(rows[0]["gain"])
        assert gain == expected and all(float(row["gain"]) == gain for row in rows)
        ex.ul.R6 = directory / "sil/libdsd_v3_sim.so"
        for route in ("slow", "standard"):
            row = ex.simulate((route, "base", gain, 40, 1., 1.))
            with (ex.OUT / "explore.csv").open() as f:
                reference = next(r for r in csv.DictReader(f)
                                 if all(str(row[k]) == r[k] for k in ex.KEYS))
            for key, value in row.items():
                if key not in ex.KEYS:
                    assert (value is None and not reference[key]) or abs(
                        value - float(reference[key])) <= 0.000051, (key, value, reference[key])
            routes.append(row)
        for lifted, inertia in ((False, 2.5), (True, 2.5), (True, 1.5)):
            bench.append(w.bench(gain, lifted, inertia))
        stops.extend(stop(gain, lifted) for lifted in (False, True))
    for name, rows in (("routes", routes), ("expiry", expiry), ("bench", bench), ("stop", stops)):
        save(name + ".csv", rows)


if __name__ == "__main__":
    main()
