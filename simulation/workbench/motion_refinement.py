"""Accept a validated model profile and refine control in parallel against that profile."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
from hashlib import sha256
import json
from pathlib import Path

from experiment import STORE
from motion_nightly import CANDIDATES, _compare, _write, read
from motion_predict import predict

PHYSICAL = {"contact_035": .35, "contact_045": .45, "contact_060": .60}
CONTROLS = (None, "heading_less", "heading_more")


def evidence(root, selected):
    primary = read(selected)
    if not primary or primary.get("phase") != "done" or primary["choice"] not in PHYSICAL:
        return None
    scope = primary.get("model_scope")
    if not scope or not all(scope.get(key) for key in ("site_id", "control", "drive_tag")):
        return None

    def valid(entry):
        return (entry.get("phase") == "done" and entry.get("choice") == primary["choice"]
                and entry.get("body") == primary["body"] and entry.get("model_scope") == scope
                and all(entry[k]["outcome"] == "completed" and entry[k]["physics"] == primary["baseline"]["physics"]
                        for k in ("baseline", "candidate"))
                and entry["candidate"]["errors"]["final_y_mm"] < entry["baseline"]["errors"]["final_y_mm"])

    if not valid(primary):
        return None
    paths = [*root.glob("*/nightly.json"), *root.glob("*/nightly-history/*.json")]
    for path in sorted(paths):
        directory = path.parent.parent if path.parent.name == "nightly-history" else path.parent
        if directory == selected:
            continue
        other = json.loads(path.read_text())
        if other["condition"] != primary["condition"] and valid(other):
            return dict(friction=PHYSICAL[primary["choice"]], verified=[selected.name, directory.name],
                        condition=primary["condition"], real=primary["real"],
                        body=primary["body"], physics=primary["baseline"]["physics"], scope=scope)
    return None


def adopt(store, directory):
    model = evidence(store / "motion-series", directory)
    if model is None:
        raise ValueError("同じ摩擦候補で、異なる2条件の帰着横誤差が減ったことを確認してください。")
    model["version"] = sha256(json.dumps(model, sort_keys=True).encode()).hexdigest()[:12]
    model["accepted"] = datetime.now(timezone.utc).isoformat()
    root = store / "model-refinement"
    target = root / model["version"]
    target.mkdir(parents=True, exist_ok=True)
    if not (target / "model.json").is_file():
        _write(target / "model.json", model)
    _write(root / "current.json", {"version": model["version"]})
    return model


def status(store, directory):
    root = store / "model-refinement"
    current = root / "current.json"
    if not current.is_file():
        return None
    version = json.loads(current.read_text())["version"]
    folder = root / version
    model = json.loads((folder / "model.json").read_text())
    if directory.name not in model["verified"]:
        return None
    report = folder / "result.json"
    return {"model": model, "results": json.loads(report.read_text()) if report.is_file() else None}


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
