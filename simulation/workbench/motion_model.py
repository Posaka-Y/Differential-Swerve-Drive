"""Select the accepted physical model for a SimSync trial condition."""

import json
import math
from pathlib import Path
import re

from motion_review import site_id


REGISTRY = "model-refinement"
SCOPE_FIELDS = ("site_id", "test_stage", "drive_tag", "drive_origin", "drive_polarity")


def artifact_hashes(model):
    physics = model.get("physics") or {}
    return model.get("artifact_sha256") or {
        "usd": physics.get("usd_sha256"), "library": physics.get("firmware_sha256"),
    }


def physical_parameters(model):
    """Read versioned distributions, including friction from point-fit model revisions."""
    parameters = model.get("parameters")
    if parameters is None:
        parameters = {}
    if not isinstance(parameters, dict):
        raise ValueError("Model parameters must be an object")
    if model.get("friction") is not None and "friction" not in parameters:
        parameters = {**parameters, "friction": {"distribution": "uniform", "center": model["friction"],
                                                  "half_width": 0, "unit": "1"}}
    for name, parameter in parameters.items():
        if (not isinstance(parameter, dict) or parameter.get("distribution") != "uniform"
                or not isinstance(parameter.get("unit"), str) or not parameter["unit"]
                or any(type(parameter.get(field)) not in (int, float) or not math.isfinite(parameter[field])
                       for field in ("center", "half_width")) or parameter["half_width"] < 0):
            raise ValueError(f"Invalid physical parameter distribution: {name}")
    return parameters


def read_index(store):
    path = Path(store) / REGISTRY / "current.json"
    return json.loads(path.read_text()) if path.is_file() else {}


def read_model(store, version):
    if not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{12}", version):
        raise ValueError("採用モデルの版識別子が不正です。")
    model = json.loads((Path(store) / REGISTRY / version / "model.json").read_text())
    if model.get("version") != version:
        raise ValueError("採用モデルの版が索引と一致しません。")
    return model


def selection(scope, body, condition):
    return dict(scope={key: scope[key] for key in SCOPE_FIELDS if scope.get(key) is not None},
                body=body, condition=condition)


def profiles(store, index):
    if "profiles" in index:
        return index["profiles"]
    if not index:
        return []
    # A legacy model recorded only its primary tested condition.
    model = read_model(store, index["version"])
    return [dict(selection(model["scope"], model["body"], model["condition"]), version=model["version"])]


def resolve(store, condition, body, scope):
    if not scope or not scope.get("drive_tag"):
        return None
    scope = dict(scope, site_id=site_id(scope))
    if not scope["site_id"]:
        return None
    for profile in reversed(profiles(store, read_index(store))):
        if (profile["condition"] == condition and profile["body"] == body
                and all(scope.get(key) == value for key, value in profile["scope"].items())):
            return read_model(store, profile["version"])
    return None
