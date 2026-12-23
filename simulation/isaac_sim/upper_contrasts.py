"""Pair each loaded route with R6 before pooling any environment differences."""

import csv
import itertools
import json

import numpy as np
import upper_explore as x

METRICS = (
    "lag",
    "position",
    "guard",
    "yaw",
    "steer95",
    "steer_hp",
    "actual_hp",
    "sat_pct",
    "restart",
    "scheduled_axes",
    "wheel_hp",
    "seconds",
    "slip95",
)


def read(name):
    with (x.OUT / f"{name}.csv").open() as f:
        return list(csv.DictReader(f))


def errors():
    # Keep fixed-replay and closed-loop errors separate.
    validation = [
        r for r in read("summary") if r["run"] in x.ul.TEST and r["source"] == "loaded"
    ]
    scale = {
        k: np.mean([float(r[k + "_mae"]) for r in validation])
        for k in ("lag", "steer95", "steer_hp", "actual_hp", "sat_pct", "wheel_hp")
    }
    observed = {r["run"]: r for r in read("summary") if r["source"] == "log"}
    scale["restart"] = np.mean(
        [
            abs(int(r["restarts"]) - int(observed[r["run"]]["restarts"]))
            for r in validation
        ]
    )
    closed = {
        r["metric"]: float(r["error"])
        for r in read("closed_check")
        if r["run"] == "232836"
    }
    return scale, closed


def flag(row):
    return int(max(row["position"], row["guard"]) > 60 or row["yaw"] > 5)


def contrast(row, base, scales):
    out = {k: row[k] for k in x.KEYS}
    out.update(
        exceeded=flag(row),
        ref_exceeded=flag(base),
        windows=row["windows"],
        ref_windows=base["windows"],
    )
    for k in METRICS:
        valid = row[k] is not None and base[k] is not None
        if k == "restart" and row["windows"] != base["windows"]:
            valid = False
        d = row[k] - base[k] if valid else None
        out["d_" + k] = d
        for prefix, den in zip(("fixed", "closed"), scales, strict=True):
            if k in den:
                out[prefix + "_ratio_" + k] = abs(d) / den[k] if valid else None
    return out


def summarize(route, option, pairs):
    key = dict(zip(("route", *x.KEYS[2:]), (route, *option), strict=True))
    for k in METRICS:
        values = {p["case"]: p["d_" + k] for p in pairs if p["d_" + k] is not None}
        low = sum(v < 0 for v in values.values())
        high = sum(v > 0 for v in values.values())
        worst = max(values, key=values.get, default=None)
        yield key | {
            "metric": k,
            "nominal": values.get("base"),
            "lower": low,
            "equal": len(values) - low - high,
            "higher": high,
            "missing": len(x.CASES) - len(values),
            "lower_pct": 100 * low / len(x.CASES),
            "worst": values.get(worst),
            "worst_case": worst,
            "best": min(values.values(), default=None),
            "worst_except_slick": max(
                (v for c, v in values.items() if c != "slick"), default=None
            ),
            "exceeded": sum(p["exceeded"] for p in pairs),
            "new_exceeded": sum(p["exceeded"] and not p["ref_exceeded"] for p in pairs),
        }


def compare(rows):
    scales = errors()
    data = {tuple(r[k] for k in x.KEYS): r for r in rows}
    assert len(data) == len(rows)
    paired = []
    robustness = []
    shortlist = []
    for route, option in itertools.product(x.ROUTES, x.OPTIONS):
        sub = []
        for case in x.CASES:
            base = data.get((route, case, *x.BASE))
            row = data.get((route, case, *option))
            if base and row:
                sub.append(contrast(row, base, scales))
        paired.extend(sub)
        robustness.extend(summarize(route, option, sub))
        if route == "slow" and option[1:] == x.BASE[1:] and option != x.BASE:
            normal = [p for p in sub if p["case"] != "slick"]
            if len(normal) == len(x.CASES) - 1 and not any(
                p["exceeded"] and not p["ref_exceeded"] for p in normal
            ):
                worst = max(p["d_lag"] for p in normal)
                if worst < 0:
                    shortlist.append((worst, option[0]))
    return paired, robustness, min(shortlist, default=(None, None))[1]


def write(name, rows):
    with (x.OUT / f"{name}.csv").open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {k: round(v, 6) if isinstance(v, float) else v for k, v in row.items()}
            )


def plot(pairs):
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    fig, axs = plt.subplots(2, 2, figsize=(11, 7.4), layout="constrained")
    labels = ["2.5", "3", "3.5", "4", "−20% accel"]
    opts = [(ff, *x.BASE[1:]) for ff in (2.5, 3, 3.5, 4)] + [x.OPTIONS[-1]]
    colors = ["#007d78", "#bf5025", "#454b9a", "#85611a"]
    names = ["1.0", "Standard 2.0", "Inner 1.20", "1.05 / 0.72 / 1.20"]
    fixed, closed = errors()
    for ax, (metric, label, err) in zip(
        axs.flat,
        [
            ("lag", "Wheel delay (ms)", fixed["lag"]),
            ("position", "Peak position error (mm)", closed["position"]),
            ("steer95", "Steering p95 (deg)", closed["steer95"]),
            ("seconds", "Planned duration (s)", None),
        ],
        strict=True,
    ):
        if err:
            ax.axhspan(-err, err, color="#edf0f4", zorder=-2)
        ax.axhline(0, color="#9096a0", lw=1, zorder=-1)
        for j, route in enumerate(x.ROUTES):
            for i, opt in enumerate(opts):
                pts = {
                    p["case"]: p["d_" + metric]
                    for p in pairs
                    if p["route"] == route
                    and tuple(p[k] for k in x.KEYS[2:]) == opt
                    and p["case"] != "slick"
                }
                if not pts:
                    continue
                loc = i + (j - 1.5) * 0.17
                ax.vlines(
                    loc, min(pts.values()), max(pts.values()), color=colors[j], lw=1.6
                )
                if "base" in pts:
                    ax.scatter(loc, pts["base"], color=colors[j], s=24, zorder=3)
        ax.set_xticks(range(len(opts)), labels)
        ax.set_title(label, loc="left", fontsize=12)
        ax.spines[["top", "right"]].set_visible(False)
        ax.tick_params(axis="both", labelsize=9)
    fig.legend(
        handles=[
            Line2D([], [], color=c, marker="o", label=n)
            for c, n in zip(colors, names, strict=True)
        ],
        loc="outside lower center",
        ncols=4,
        frameon=False,
    )
    fig.suptitle(
        "Change from R6   |   drive FF only or lower acceleration\nDots: nominal    Lines: 13 conditions excluding low friction    Gray: reference error",
        fontsize=13,
    )
    fig.savefig(x.OUT / "contrasts.png", dpi=150)


def main():
    rows = []
    for route, case, option in itertools.product(x.ROUTES, x.CASES, x.OPTIONS):
        path = x.CACHE / ("_".join(map(str, (route, case, *option))) + ".json")
        if path.exists():
            rows.append(json.loads(path.read_text()))
    failures = [r for r in read("failed") if r["failed"] != "none"]
    assert len(rows) + len(failures) == len(x.ROUTES) * len(x.CASES) * len(x.OPTIONS)
    pairs, robustness, ff = compare(rows)
    write("paired", pairs)
    write("robustness", robustness)
    plot(pairs)
    print(len(rows), len(pairs), "A/B", ff)
    for p in robustness:
        if p["metric"] == "lag" and p["lead"] == 40 and p["steer"] == 1:
            print(p)


if __name__ == "__main__":
    main()
