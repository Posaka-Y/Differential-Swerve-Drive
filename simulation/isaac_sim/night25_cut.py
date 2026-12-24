"""Independent free-run envelopes. Only the supplied post-trip tail enters this calculation."""

import csv

import numpy as np
from night25_model import e, simulate
from trench_lidar import BOX

DT = 0.005
DECEL = 2 * (0.275 - 0.79 * 0.31) / 0.31**2


def clearance(x):
    gap = np.full(len(x), np.inf)
    for left, low, right, high in BOX:
        dx = np.maximum(0, np.maximum(left - x.real, x.real - right))
        dy = np.maximum(0, np.maximum(low - x.imag, x.imag - high))
        gap = np.minimum(gap, dx * dx + dy * dy)
    return np.sqrt(gap) - 0.4


def coast(track, one):
    # Identical initial translation for both cuts. Separate yaw response to unequal
    # tangential forces. Static normal split from the stowed CAD. No wall impulse.
    mass, izz, cx, cy = e.properties("base")[:4]
    ring = 0.25 * np.exp(1j * np.radians([60, -60, 180]))
    weight = (1 + 2 * (ring.conjugate() * complex(cx, cy)).real / 0.25**2) / 3
    lever = complex(cx, cy) - ring
    v = np.gradient(track, DT)
    speed = abs(v)
    p = track.copy()
    angle = np.zeros(len(p))
    omega = np.zeros(len(p))
    length = np.zeros(len(p))
    gap = clearance(p)
    worst = p.copy()
    for step in range(1200):
        f = 0j
        torque = 0.0
        axis = np.exp(1j * angle)
        for i in range(3):
            r = axis * lever[i]
            local = v + 1j * omega * r
            # Counterfactual timeout in remaining drives. ESTOP is the all-off case.
            a = 4.0 if one and i != 2 and step * DT >= 0.03 else DECEL
            force = -a * weight[i] * local / np.maximum(abs(local), 0.04)
            f += force
            torque += (r.conjugate() * force).imag
        new = v + DT * f
        spin = omega + DT * torque * mass / izz
        dp = (v + new) * (0.5 * DT)
        length += abs(dp)
        p += dp
        angle += 0.5 * DT * (omega + spin)
        v, omega = new, spin
        g = clearance(p)
        worst[g < gap] = p[g < gap]
        gap = np.minimum(gap, g)
        if max(abs(v)) < 0.001 and max(abs(omega)) < 0.005:
            break
    else:
        raise ValueError("coast did not settle")
    return np.column_stack(
        (
            np.arange(len(track)) * DT,
            track.real,
            track.imag,
            speed,
            length,
            gap,
            worst.real,
            worst.imag,
            angle,
        )
    )


def calculate(d, path):
    x = simulate(d, {}, record=True)
    result = {}
    with path.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "cut",
                "t_s",
                "x_m",
                "y_m",
                "speed_mps",
                "distance_m",
                "gap_m",
                "worst_x_m",
                "worst_y_m",
                "turn_rad",
            ]
        )
        for mode in ("all", "unit3"):
            rows = coast(x, mode == "unit3")
            if not np.isfinite(rows).all():
                raise ValueError("coast nonfinite")
            for row in rows:
                writer.writerow([mode, *np.round(row, 6)])
            i = rows[:, 5].argmin()
            result[mode] = {
                "worst": rows[i].tolist(),
                "longest": rows[:, 4].max(),
                "n": len(rows),
            }
    return result
