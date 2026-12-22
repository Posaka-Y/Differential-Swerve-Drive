"""Accept a validated model profile and refine control in parallel against that profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
from pathlib import Path

from experiment import STORE
import motion_model
from motion_nightly import CANDIDATES, _compare, _write, read
from motion_predict import STEER_OFFSET_VARIATIONS, predict

PHYSICAL = {
    "contact_035": {"friction": .35, "steer_offset_deg": None},
    "contact_045": {"friction": .45, "steer_offset_deg": None},
    "contact_060": {"friction": .60, "steer_offset_deg": None},
    **{key: {"friction": None, "steer_offset_deg": offset} for key, offset in STEER_OFFSET_VARIATIONS.items()},
}
CONTROLS = (None, "heading_less", "heading_more")


def _improved(entry):
    base_err = entry["baseline"]["errors"]
    cand_err = entry["candidate"]["errors"]
    if "out_y_mm" in base_err and "out_y_mm" in cand_err:
        return cand_err["out_y_mm"] < base_err["out_y_mm"] and cand_err["final_y_mm"] <= base_err["final_y_mm"]
    return cand_err["final_y_mm"] < base_err["final_y_mm"]


def evidence(root, selected, *, store=None):
    primary = read(selected)
    if not primary or primary.get("phase") != "done" or primary["choice"] not in PHYSICAL:
        return None
    scope = primary.get("model_scope")
    if not scope or not all(scope.get(key) for key in ("site_id", "control", "drive_tag")):
        return None

    def parameters(entry):
        candidate = entry["candidate"]
        legacy = PHYSICAL[entry["choice"]]
        return {"friction": candidate.get("floor_friction", legacy["friction"]),
                "steer_offset_deg": candidate.get("steer_offset_deg", legacy["steer_offset_deg"])}

    def valid(entry):
        return (entry.get("phase") == "done" and entry.get("choice") == primary["choice"]
                and entry.get("body") == primary["body"] and entry.get("model_scope") == scope
                and all(entry[k]["outcome"] == "completed" and entry[k]["physics"] == primary["baseline"]["physics"]
                        for k in ("baseline", "candidate"))
                and parameters(entry) == parameters(primary) and _improved(entry))

    def parent_version(entry):
        base = entry["baseline"]
        return base.get("model_version") or base.get("inactive_model_version")

    def current_base(entry):
        if store is None:
            return True
        model = motion_model.resolve(store, entry["condition"], entry["body"], scope)
        return (model["version"] if model else None) == parent_version(entry)

    if not valid(primary) or not current_base(primary):
        return None
    paths = [*root.glob("*/nightly.json"), *root.glob("*/nightly-history/*.json")]
    for path in sorted(paths):
        directory = path.parent.parent if path.parent.name == "nightly-history" else path.parent
        if directory == selected:
            continue
        other = json.loads(path.read_text())
        if other["condition"] != primary["condition"] and valid(other) and current_base(other):
            checks = [dict(condition=item["condition"],
                           parent_version=parent_version(item),
                           baseline=item["baseline"]["errors"], candidate=item["candidate"]["errors"])
                      for item in (primary, other)]
            return dict(**parameters(primary), verified=[selected.name, directory.name], checks=checks,
                        condition=primary["condition"], real=primary["real"],
                        body=primary["body"], physics=primary["baseline"]["physics"], scope=scope)
    return None


def adoptable(store, directory):
    model = evidence(store / "motion-series", directory, store=store)
    if model is not None:
        model["parameters"] = motion_model.physical_parameters(model)
        model["version"] = sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()[:12]
    return model


def adopt(store, directory):
    root = store / motion_model.REGISTRY
    root.mkdir(parents=True, exist_ok=True)
    with (root / "adopt.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        model = adoptable(store, directory)
        if model is None:
            raise ValueError("同じ物理候補で、異なる2条件の誤差が減ったことを確認してください。基準版が更新された場合は比較をやり直してください。")
        return _activate(store, root, model)


def _activate(store, root, model):
    previous = motion_model.profiles(store, motion_model.read_index(store))
    model["accepted"] = datetime.now(timezone.utc).isoformat()
    target = root / model["version"]
    target.mkdir(parents=True, exist_ok=True)
    if (target / "model.json").is_file():
        model = motion_model.read_model(store, model["version"])
    else:
        _write(target / "model.json", model)
    keys = [motion_model.selection(model["scope"], model["body"], check["condition"]) for check in model["checks"]]
    profiles = [profile for profile in previous
                if {k: v for k, v in profile.items() if k != "version"} not in keys]
    profiles.extend(dict(key, version=model["version"]) for key in keys)
    _write(root / "current.json", {"version": model["version"], "profiles": profiles})
    return model


def status(store, directory):
    profiles = motion_model.profiles(store, motion_model.read_index(store))
    for version in dict.fromkeys(profile["version"] for profile in reversed(profiles)):
        model = motion_model.read_model(store, version)
        if directory.name in model["verified"]:
            position = model["verified"].index(directory.name)
            checks = model.get("checks", [])
            condition = checks[position]["condition"] if checks else model["condition"]
            active = motion_model.resolve(store, condition, model["body"], model["scope"])
            if not active or active["version"] != version:
                continue
            report = store / motion_model.REGISTRY / version / "result.json"
            return {"model": model, "results": json.loads(report.read_text()) if report.is_file() else None}
    return None


def run_control_comparison(store=STORE):
    root = store / "model-refinement"
    current = root / "current.json"
    if not current.is_file():
        return False
    with (root / "refinement.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        version = json.loads(current.read_text())["version"]
        folder = root / version
        report = folder / "result.json"
        if report.is_file() and json.loads(report.read_text()).get("phase") == "done":
            return False
        model = json.loads((folder / "model.json").read_text())
        condition = {**model["condition"], "body": model["body"]}
        _write(report, {"phase": "running"})
        rows = []

        def run(variation):
            label = CANDIDATES[variation] if variation else "現在の制御"
            try:
                result = predict(condition, folder / (variation or "baseline"), variation=variation, model=model)
                if result["physics"] != model["physics"]:
                    raise ValueError("採用時から車体モデルまたは制御ビルドが変わっています。")
                return {"label": label, **_compare(result, model["real"])}
            except Exception as error:
                return {"label": label, "outcome": "error", "message": str(error)}

        with ThreadPoolExecutor(max_workers=2) as pool:
            rows.extend(pool.map(run, CONTROLS))
        _write(report, {"phase": "done" if all(r["outcome"] != "error" for r in rows) else "error", "cases": rows})
        return True


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    if not run_control_comparison():
        from motion_nightly import run_one
        run_one()
