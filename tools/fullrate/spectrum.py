"""Steady-state PSD and cross spectra from local 1 kHz drive samples."""

import json
import sys
from pathlib import Path

import numpy as np
from scipy import signal

from tools.fullrate.steady_ab import RUN, SCALE, commands, plateaus

FS = 1000
NAMES = [
    "drive",
    "steer",
    "command",
    "feedback",
    "angle_speed",
    "m1",
    "m2",
    "steer_command",
    "steer_feedback",
]


def series(raw, x):
    t = np.arange(x[0, 0], x[-1, 0] + 1)
    indices = np.searchsorted(raw[:, 0], x[:, 0])
    if np.diff(x[:, 0]).max() > 5 or not np.array_equal(raw[indices, 0], x[:, 0]):
        raise ValueError("missing or unsorted samples")

    def interp(values):
        return np.interp(t, x[:, 0], values)

    angles = []
    for j in (13, 14):
        unwrapped = np.unwrap(raw[indices, j].astype(float), period=8192)
        angles.append(np.gradient(interp(unwrapped)) * 60 * FS / 8192)
    m1, m2 = (interp(raw[indices, j]) for j in (11, 12))
    data = np.array(
        [
            interp(x[:, 2]) * SCALE[1],
            interp(x[:, 1]) * SCALE[0],
            interp(x[:, 6]),
            interp(x[:, 4]),
            (angles[0] - angles[1]) * SCALE[1] / 38,
            m1,
            m2,
            interp(x[:, 5]),
            interp(x[:, 3]),
        ]
    )
    return data[:, 1:-1]


def spectra(data, n=1000):
    windows = np.lib.stride_tricks.sliding_window_view(data, n, axis=1)[:, :: n // 2]
    window = signal.windows.hann(n, sym=False)
    z = np.fft.rfft((windows - windows.mean(axis=-1, keepdims=True)) * window, axis=-1)
    z *= np.sqrt(2 / (FS * (window @ window)))
    z[:, :, [0, -1]] /= np.sqrt(2)
    return np.fft.rfftfreq(n, 1 / FS), z


def cross(x, y):
    xy = (x.conj() * y).sum()
    return [
        float(abs(xy) ** 2 / ((abs(x) ** 2).sum() * (abs(y) ** 2).sum())),
        float(np.angle(xy, deg=True)),
    ]


def trials(folder):
    refs = commands(folder)
    for i in range(3):
        raw = np.loadtxt(
            folder / f"motor_{i + 1}.csv", delimiter=",", skiprows=1, dtype=np.int64
        )
        for label, x in zip(
            ("out", "back"), sorted(plateaus(raw, refs, i), key=lambda z: z[0, 0])
        ):
            yield f"{i + 1}_{label}", series(raw, x), x, raw


BANDS = [(19, 27), (40, 52), (83, 101)]
PAIRS = [(0, 4), (2, 0), (3, 0), (5, 6), (1, 0), (2, 3)]


def order_amplitudes(angle, rpm):
    """Least squares, one mechanical order at a time, including constant."""
    theta = angle * 2 * np.pi / 8192
    return np.array(
        [
            np.linalg.norm(
                np.linalg.lstsq(
                    np.column_stack(
                        (np.cos(k * theta), np.sin(k * theta), np.ones_like(theta))
                    ),
                    rpm,
                    rcond=None,
                )[0][:2]
            )
            for k in range(1, 41)
        ]
    )


def summarize(data):
    f, z = spectra(data)
    p = (abs(z) ** 2).mean(axis=1)
    result = {"windows": z.shape[1], "bands": {}}
    for lo, hi in BANDS:
        b = (f >= lo) & (f <= hi)
        result["bands"][str(lo)] = {
            "peak": (p[:, b].argmax(1) + lo).tolist(),
            "fraction": (p[:, b].sum(1) / p[:, 1:].sum(1)).tolist(),
            "cross": {
                NAMES[i] + "_" + NAMES[j]: cross(z[i][:, b], z[j][:, b])
                for i, j in PAIRS
            },
        }
    for ms in [5, 20]:
        power = p[0] * 4 * np.sin(np.pi * f * ms / FS) ** 2
        result[str(ms)] = {
            "rms": float(np.sqrt(power.sum())),
            "percent_two_bands": float(
                100 * sum(power[l : h + 1].sum() for l, h in BANDS[1:]) / power.sum()
            ),
        }
    return result, p


def analyse(folder):
    info = json.loads((folder / "fullrate.json").read_text())
    if (
        folder.name != RUN
        or info["decoder_errors"]
        or not all(u["continuous"] for u in info["units"])
    ):
        raise ValueError("unexpected trial or incomplete reconstruction")
    result = {"run": RUN, "channels": NAMES, "bands": BANDS, "legs": {}}
    for name, d, x, raw in trials(folder):
        s, p = summarize(d)
        s["trimmed"], _ = summarize(d[:, 1000:])
        s["psd_0_150"] = np.round(p[:, :151], 8).tolist()
        s["orders"] = []
        for j in (0, 1):
            rows = raw[np.searchsorted(raw[:, 0], x[x[:, 0] >= x[0, 0] + 1000, 0])]
            s["orders"].append(
                order_amplitudes(rows[:, 13 + j], rows[:, 11 + j]).round(4).tolist()
            )
        result["legs"][name] = s
    return result


if __name__ == "__main__":
    print(json.dumps(analyse(Path(sys.argv[1])), allow_nan=False))
