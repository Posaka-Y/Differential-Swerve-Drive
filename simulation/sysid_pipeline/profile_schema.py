import json
import math


def validate(profile):
    if profile["schema"] != "dsd-sim-model-profile/1":
        return False
    fits = profile["drive"]
    return bool(fits) and all(
        f
        and all(
            f[k]["r2"] is not None and f[k]["r2"] >= 0.8
            for k in ("velocity", "position")
        )
        for f in fits.values()
    )


def build(manifest, drive, odom, kt, width, units, cut):
    plants = {}
    for name, m in drive.items():
        if m and "/motor_" in name:
            factor = units / kt
            plants[name] = [
                m["J"] * factor * math.pi / 30,
                m["Fc"] * factor,
                m["Fc"] * factor,
                m["B"] * factor * math.pi / 30,
                1,
                0,
                0,
            ]
    profile = {
        "schema": "dsd-sim-model-profile/1",
        "candidate_only": True,
        "source_sha256": manifest["sha256"],
        "holdout_start_s": cut,
        "kt": kt,
        "omega0": width,
        "command_units_per_amp": units,
        "drive": drive,
        "drive_hold": plants,
        "odom": odom,
        "isaac_sim": {"trajectory": "trajectory_replay.json", "route": "bag"},
    }
    profile["validated_on_holdout"] = validate(profile)
    return profile


def save(out, p, name):
    out.mkdir(parents=True, exist_ok=True)
    (out / name).write_text(json.dumps(p, indent=2, allow_nan=False) + "\n")
    lines = [
        "# Offline candidate",
        f"Drive holdout passed = {p['validated_on_holdout']}",
        "axis | J | B | Fc | speed RMSE | R² | integrated position RMSE | R²",
        "---|---|---|---|---|---|---|---",
    ]
    for k, f in p["drive"].items():
        vals = (
            [
                f["J"],
                f["B"],
                f["Fc"],
                f["velocity"]["rmse"],
                f["velocity"]["r2"],
                f["position"]["rmse"],
                f["position"]["r2"],
            ]
            if f
            else []
        )
        lines.append(
            k
            + " | "
            + (
                " | ".join("n/a" if x is None else f"{x:.5g}" for x in vals)
                or "insufficient excitation or invalid fit"
            )
        )
    lines.extend(
        [
            "",
            "Odom corrections " + json.dumps(p["odom"]["fits"]),
            f"Slip windows {len(p['odom']['slip_windows'])}",
        ]
    )
    (out / "sysid_report.md").write_bytes(
        ("\n".join(lines) + "\n").encode()[:4096].decode(errors="ignore").encode()
    )
