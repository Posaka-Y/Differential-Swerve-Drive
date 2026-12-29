"""Read one decoded out-and-back recording. No controller or serial access."""

import argparse
import json
from pathlib import Path

import numpy as np

from tools.fullrate.spectrum import order_amplitudes, series, spectra
from tools.fullrate.steady_ab import commands, plateaus

SPEEDS = (15, 30, 45, 60)


def peaks(data):
    f, z = spectra(data)
    psd = (abs(z) ** 2).mean(axis=1)
    return {
        "windows": z.shape[1],
        "drive_rpm_mean": float(data[0].mean()),
        "peaks_hz_above_5": {
            key: int(f[6 + power[6:].argmax()])
            for key, power in zip(
                ("wheel", "steer", "command", "feedback", "angle_speed", "m1", "m2"),
                psd,
            )
        },
        "wheel_psd_0_250": psd[0, :251].round(8).tolist(),
    }


def analyse(folder, rpm):
    info = json.loads((folder / "fullrate.json").read_text())
    status = json.loads((folder / "result.json").read_text())
    units = info["units"]
    if (
        rpm not in SPEEDS
        or info["decoder_errors"]
        or len(units) != 3
        or not all(u["continuous"] and not u["not_enqueued"] for u in units)
    ):
        raise ValueError("invalid speed or incomplete motor data")
    refs = commands(folder, expected_count=None)
    out = {
        "run": folder.name,
        "wheel_target_rpm": rpm,
        "completed": status["completed"],
        "off": status["off"],
        "error": status.get("error"),
        "legs": {},
    }
    for i, u in enumerate(units):
        raw = np.loadtxt(
            folder / f"motor_{i + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        if (
            len(raw) != u["records"]
            or not np.all(np.diff(raw[:, 0]) == 1)
            or raw[0, 0] != u["first_ms"]
        ):
            raise ValueError("incomplete CSV")
        if max(abs(r[i][3]) for r in refs.values()) != rpm * 1000:
            raise ValueError("unexpected peak wheel target")
        pair = sorted(
            plateaus(raw, refs, i, rpm, min_samples=1002), key=lambda x: x[0, 0]
        )
        for label, x in zip(("out", "back"), pair, strict=True):
            if len(x) < 2 or x[-1, 0] - x[0, 0] < 1001:
                raise ValueError("insufficient cruise for a 1 s FFT")
            d = series(raw, x)
            record = peaks(d)
            record["drive_ms"] = x[[0, -1], 0].astype(int).tolist()
            record["fresh_pairs"] = len(x)
            record["motors"] = []
            rows = raw[np.searchsorted(raw[:, 0], x[:, 0])]
            trimmed = rows[rows[:, 0] >= rows[0, 0] + 1000]
            record["trimmed_order_samples"] = len(trimmed)
            for j in (0, 1):
                hz = abs(d[5 + j].mean()) / 60
                amps = order_amplitudes(rows[:, 13 + j], rows[:, 11 + j])
                # Match the previous 30 rpm analysis when there is enough data.
                alt = (
                    order_amplitudes(trimmed[:, 13 + j], trimmed[:, 11 + j])
                    if len(trimmed) >= 1000
                    else None
                )
                record["motors"].append(
                    {
                        "trimmed_largest_order": int(alt.argmax() + 1)
                        if alt is not None
                        else None,
                        "rotor_hz": float(hz),
                        "expected_14_28_hz": [float(hz * n) for n in (14, 28)],
                        "largest_order": int(amps.argmax() + 1),
                        "orders_1_40_rpm": amps.round(4).tolist(),
                    }
                )
            out["legs"][f"{i + 1}_{label}"] = record
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--rpm", required=True, type=int, choices=SPEEDS)
    args = parser.parse_args()
    print(json.dumps(analyse(args.folder, args.rpm), allow_nan=False))
