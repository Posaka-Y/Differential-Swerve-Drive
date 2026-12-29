"""Pure NumPy inference policies and JSON serialization for DR-PPO pickup.

No PyTorch dependency is required at inference time. All actions are strictly
bounded and preserve every downstream safety guard in ``rolling``.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .features import ARM_FEATURES, PLANNER_FEATURES, arm_observation

PLANNER_HIDDEN = 64
PLANNER_ACT_DIM = 5
ARM_HIDDEN = 32
ARM_ACT_DIM = 2
ARM_PERIOD = 0.050
ARM_LIMIT_ALIGN = 0.012
ARM_LIMIT_DESCEND = 0.004
ARM_DESCEND_TAPER_LOW = 0.005   # Zero residual below 5 mm gap -> zero seat/probe kick
ARM_DESCEND_TAPER_HIGH = 0.025  # Full descend limit above 25 mm gap
BUNDLE_FORMAT = "dr-pickup-ppo-1"


def mlp_forward(layers: list[tuple[np.ndarray, np.ndarray | None]], x: np.ndarray) -> np.ndarray:
    """Evaluate a tanh MLP in float32. Supports 1D (F,) or 2D (N, F) inputs."""
    h = np.asarray(x, dtype=np.float32)
    for i, (w, b) in enumerate(layers):
        h = h @ w.T
        if b is not None:
            h = h + b
        if i + 1 < len(layers):
            h = np.tanh(h)
    return h


def decode_planner_action(z: np.ndarray, *, has_common: bool) -> dict[str, np.ndarray | float | bool]:
    """Map raw network outputs z (N, 5) to bounded physical planning parameters.

    Uses zero-centered tanh (maximum gradient at z = 0, no sigmoid saturation):
      v_scale      = clip(0.55 + 0.60 * tanh(z0), 0.0, 1.15)
      common_sub   = 0.5 * (1.0 + tanh(z1)) in [0, 1] (0 when < 2 tracks)
      extra_margin = 0.018 * (1.0 + tanh(z2)) in [0, 36 mm]
      early_score  = tanh(z3) in [-1, 1]
      cost_bias    = 1.5 * tanh(z4) in [-1.5, 1.5]
    """
    a = np.tanh(np.asarray(z, dtype=float))
    if a.ndim == 1:
        a = a[None, :]
    v_scale = np.clip(0.55 + 0.60 * a[:, 0], 0.0, 1.15)
    common_sub = (0.5 * (1.0 + a[:, 1])) if has_common else np.zeros(len(a), dtype=float)
    extra_margin = 0.018 * (1.0 + a[:, 2])
    early_score = float(np.mean(a[:, 3]))
    cost_bias = 1.5 * a[:, 4]
    return {
        "v_scale": v_scale,
        "common_sub": common_sub,
        "extra_margin": float(np.mean(extra_margin)),
        "early_camera": bool(early_score > 0.0),
        "early_score": early_score,
        "cost_bias": cost_bias,
    }


def arm_limit(phase: str, gap: float) -> float:
    """Bounded residual velocity limit (m/s) with smooth taper to zero before seat."""
    if phase == "align":
        return ARM_LIMIT_ALIGN
    if phase == "descend":
        taper = (gap - ARM_DESCEND_TAPER_LOW) / (ARM_DESCEND_TAPER_HIGH - ARM_DESCEND_TAPER_LOW)
        return ARM_LIMIT_DESCEND * float(np.clip(taper, 0.0, 1.0))
    return 0.0


@dataclass
class PlannerPolicy:
    """Sensor-only pre-camera LiDAR track filter & route-preference policy."""

    layers: list[tuple[np.ndarray, np.ndarray]]
    rng: np.random.Generator | None = None
    std: float = 0.0

    def __post_init__(self):
        self.samples: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []

    def reset(self):
        self.samples.clear()

    def act(self, obs: np.ndarray, *, has_common: bool, record: bool = True) -> dict:
        if len(obs) == 0:
            return {
                "v_scale": np.zeros(0, dtype=float),
                "common_sub": np.zeros(0, dtype=float),
                "extra_margin": 0.0,
                "early_camera": False,
                "early_score": 0.0,
                "cost_bias": np.zeros(0, dtype=float),
            }
        mu = mlp_forward(self.layers, obs)
        if self.std > 0.0 and self.rng is not None:
            z = mu + self.rng.normal(0.0, self.std, mu.shape).astype(np.float32)
        else:
            z = mu
        if record:
            self.samples.append((obs.copy(), z.copy(), mu.copy()))
        return decode_planner_action(z, has_common=has_common)


class ArmPolicy:
    """Tool-frame XY velocity residual policy (20 Hz update, 100 Hz reprojection)."""

    def __init__(self, layers: list[tuple[np.ndarray, np.ndarray | None]], *, rng=None, std: float = 0.0):
        self.layers = layers
        self.rng = rng
        self.std = std
        self.samples: list[tuple[float, np.ndarray, np.ndarray, np.ndarray, str, float]] = []
        self.phase: str | None = None
        self.last = -math.inf
        self.action = np.zeros(2, dtype=float)

    def reset(self):
        self.samples.clear()
        self.phase = None
        self.last = -math.inf
        self.action = np.zeros(2, dtype=float)

    def __call__(self, now: float, fb, ref, theta: float, phase: str) -> np.ndarray:
        lim = arm_limit(phase, fb.gap)
        if lim <= 0.0:
            return np.zeros(2, dtype=float)
        if phase != self.phase or now - self.last >= ARM_PERIOD - 1e-9:
            x, axes = arm_observation(fb, ref, theta, phase)
            mu = mlp_forward(self.layers, x)
            if self.std > 0.0 and self.rng is not None:
                z = mu + self.rng.normal(0.0, self.std, 2).astype(np.float32)
            else:
                z = mu
            self.action = np.tanh(z).astype(float) * lim
            self.samples.append((now, x, z, mu, phase, float(fb.gap)))
            self.phase, self.last = phase, now
        else:
            angle = fb.pose[2] + theta + math.pi
            c, s = math.cos(angle), math.sin(angle)
            axes = np.array([[c, s], [-s, c]], dtype=float)
        return axes.T @ self.action


def _serialize_layers(layers: list[tuple[np.ndarray, np.ndarray | None]]) -> list[dict]:
    return [
        {"w": np.asarray(w, dtype=np.float32).tolist(), "b": None if b is None else np.asarray(b, dtype=np.float32).tolist()}
        for w, b in layers
    ]


def _deserialize_layers(
    raw: list[dict], expected_shapes: list[tuple[tuple[int, int], tuple[int, ...] | None]]
) -> list[tuple[np.ndarray, np.ndarray | None]]:
    if len(raw) != len(expected_shapes):
        raise ValueError("layer count mismatch")
    out = []
    for item, (w_shape, b_shape) in zip(raw, expected_shapes):
        w = np.asarray(item["w"], dtype=np.float32)
        if w.shape != w_shape or not np.isfinite(w).all():
            raise ValueError(f"invalid weight shape {w.shape}, expected {w_shape}")
        b_raw = item.get("b")
        if b_shape is None:
            if b_raw is not None:
                raise ValueError("unexpected bias in bias-free layer")
            b = None
        else:
            b = np.asarray(b_raw, dtype=np.float32)
            if b.shape != b_shape or not np.isfinite(b).all():
                raise ValueError(f"invalid bias shape {b.shape}, expected {b_shape}")
        out.append((w, b))
    return out


PLANNER_SHAPES = [
    ((PLANNER_HIDDEN, len(PLANNER_FEATURES)), (PLANNER_HIDDEN,)),
    ((PLANNER_HIDDEN, PLANNER_HIDDEN), (PLANNER_HIDDEN,)),
    ((PLANNER_ACT_DIM, PLANNER_HIDDEN), (PLANNER_ACT_DIM,)),
]

ARM_SHAPES = [
    ((ARM_HIDDEN, len(ARM_FEATURES)), None),
    ((ARM_HIDDEN, ARM_HIDDEN), None),
    ((ARM_ACT_DIM, ARM_HIDDEN), None),
]


def save_bundle(
    path: Path | str,
    planner_layers: list[tuple[np.ndarray, np.ndarray]],
    arm_layers: list[tuple[np.ndarray, np.ndarray | None]],
    **meta,
) -> None:
    obj = {
        "format": BUNDLE_FORMAT,
        "planner_features": list(PLANNER_FEATURES),
        "arm_features": list(ARM_FEATURES),
        "arm_period": ARM_PERIOD,
        "arm_limits": {
            "align": ARM_LIMIT_ALIGN,
            "descend": ARM_LIMIT_DESCEND,
            "taper_low": ARM_DESCEND_TAPER_LOW,
            "taper_high": ARM_DESCEND_TAPER_HIGH,
        },
        "planner_layers": _serialize_layers(planner_layers),
        "arm_layers": _serialize_layers(arm_layers),
        "meta": meta,
    }
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, separators=(",", ":"), allow_nan=False) + "\n")


def load_bundle(path: Path | str) -> tuple[list[tuple[np.ndarray, np.ndarray]], list[tuple[np.ndarray, np.ndarray | None]], dict]:
    obj = json.loads(Path(path).read_text())
    if (
        obj.get("format") != BUNDLE_FORMAT
        or tuple(obj.get("planner_features", ())) != PLANNER_FEATURES
        or tuple(obj.get("arm_features", ())) != ARM_FEATURES
        or obj.get("arm_period") != ARM_PERIOD
    ):
        raise ValueError("incompatible DR-PPO policy bundle contract")
    planner_layers = _deserialize_layers(obj["planner_layers"], PLANNER_SHAPES)
    arm_layers = _deserialize_layers(obj["arm_layers"], ARM_SHAPES)
    return planner_layers, arm_layers, obj.get("meta", {})


def zero_arm_layers() -> list[tuple[np.ndarray, np.ndarray | None]]:
    """Zero-output arm layers (identity / no residual)."""
    return [(np.zeros(w_shape, dtype=np.float32), None) for w_shape, _ in ARM_SHAPES]
