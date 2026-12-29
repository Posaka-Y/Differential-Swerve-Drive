"""Macro-level architecture audit for V3 overnight simulations (Option A + Structured Output + Ablation trigger).

Standard library only. Never modifies robot/firmware configs or triggers real hardware.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

from night_review_api import DIAGNOSTIC_MODEL, IncompleteReview, ask

ROOT = Path(__file__).resolve().parents[2]

MACRO_AUDIT_INSTRUCTIONS = (
    "差動ステア移動ロボットの夜間物理シム結果に対する巨視的アーキテクチャ監査。"
    "探索空間内の微調整（ゲイン1点変更など）を提案する前に、必ず探索空間外の構造制約"
    "（制御周期、通信・推定遅延、境界張り付き、推定誤差、アクチュエータ飽和、正本設計との乖離）"
    "がボトルネックでないかを反証せよ。"
    "事実（入力数値）と仮説を厳密に区別し、日本語で簡潔にJSONスキーマ準拠で出力せよ。"
    "実機採用や自動書込みは決定しない。"
)

MACRO_AUDIT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "verdict",
        "stop_searching",
        "pegged_parameters",
        "macro_flaws",
        "recommended_ablation",
        "summary_ja",
    ],
    "properties": {
        "verdict": {
            "type": "string",
            "enum": [
                "tune_inside_space",
                "expand_search_space",
                "architecture_redesign",
                "sim_model_mismatch",
                "instrumentation_gap",
            ],
        },
        "stop_searching": {"type": "boolean"},
        "pegged_parameters": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["name", "value", "bound", "physical_meaning"],
                "properties": {
                    "name": {"type": "string"},
                    "value": {"type": "number"},
                    "bound": {"type": "string", "enum": ["min", "max"]},
                    "physical_meaning": {"type": "string"},
                },
            },
        },
        "macro_flaws": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["layer", "claim", "evidence_numbers"],
                "properties": {
                    "layer": {"type": "string"},
                    "claim": {"type": "string"},
                    "evidence_numbers": {"type": "string"},
                },
            },
        },
        "recommended_ablation": {
            "type": "string",
            "enum": [
                "none",
                "zero_delay",
                "truth_feedback",
                "disable_accel_ff",
                "unbounded_corr",
            ],
        },
        "summary_ja": {"type": "string"},
    },
}


def detect_pegged(params: dict[str, float], space: dict[str, list[float] | tuple[float, ...]]) -> list[dict[str, Any]]:
    """Flag candidate parameters sitting at the minimum or maximum of the search space."""
    pegged: list[dict[str, Any]] = []
    for name, bounds in space.items():
        if name not in params or not bounds:
            continue
        val = float(params[name])
        lo, hi = float(min(bounds)), float(max(bounds))
        if not math.isfinite(val) or lo >= hi:
            continue
        tol = max(1e-9, 1e-6 * (hi - lo))
        if abs(val - lo) <= tol:
            pegged.append({"name": name, "value": val, "bound": "min", "range": [lo, hi]})
        elif abs(val - hi) <= tol:
            pegged.append({"name": name, "value": val, "bound": "max", "range": [lo, hi]})
    return pegged


def canonical_excerpt(root: Path = ROOT) -> dict[str, Any]:
    """Option A: compact canonical excerpts (constants summary + architecture row of STATUS.md)."""
    excerpt: dict[str, Any] = {}
    const_path = root / "config/robot_constants.json"
    if const_path.is_file():
        c = json.loads(const_path.read_text(encoding="utf-8"))
        excerpt["robot_constants"] = {
            "wheel_radius_m": c["drive"]["wheel_radius_m"],
            "planned_motor_rpm": c["drive"]["planned_motor_rpm"],
            "safety_limits": c["safety_limits"],
        }
    status_path = root / "STATUS.md"
    if status_path.is_file():
        for line in status_path.read_text(encoding="utf-8").splitlines():
            if "アーキテクチャ刷新" in line:
                excerpt["status_architecture_row"] = line[:400]
                break
    return excerpt


def build_architecture_context(
    *,
    arch_name: str,
    search_space: dict[str, Any],
    best_params: dict[str, float],
    frozen_assumptions: dict[str, Any],
    root: Path = ROOT,
) -> dict[str, Any]:
    """Build the System Card + boundary pegging summary + canonical excerpts."""
    return {
        "architecture": arch_name,
        "loop_structure": {
            "planner_chunk_hz": 50,
            "chunk_lead_ms": 40,
            "chunk_horizon_ms": 60,
            "central_rt_core_hz": 200,
            "drive_unit_hz": 1000,
            "odom_gyro_hz": 1000,
            "odom_pose_hz": 100,
            "time_sync_residual_ms": 0.5,
            "double_profile_removed": True,
            "double_cos_removed": True,
        },
        "frozen_assumptions": frozen_assumptions,
        "search_space": search_space,
        "pegged_parameters_detected": detect_pegged(best_params, search_space),
        "canonical_excerpt": canonical_excerpt(root),
    }


def audit_triggers(
    *,
    pegged: list[dict[str, Any]],
    loss_history: list[float],
    failure_rate: float,
    est_err_mm: float | None = None,
    total_err_mm: float | None = None,
    phase_boundary: bool = False,
) -> list[str]:
    """Determine which macro-audit triggers fired."""
    reasons: list[str] = []
    if len(pegged) >= 2:
        reasons.append(f"pegged_parameters={len(pegged)}")
    if len(loss_history) >= 3:
        older, latest = loss_history[-3], loss_history[-1]
        if older > 0 and (older - latest) / older < 0.01:
            reasons.append(f"plateau_lt_1pct({older:.4f}->{latest:.4f})")
    if failure_rate > 0.20:
        reasons.append(f"high_failure_rate={failure_rate:.1%}")
    if est_err_mm is not None and total_err_mm and total_err_mm > 1e-6:
        if est_err_mm / total_err_mm > 0.40:
            reasons.append(f"estimation_dominated={est_err_mm:.1f}/{total_err_mm:.1f}mm")
    if phase_boundary:
        reasons.append("phase_boundary")
    return reasons


def load_api_key() -> str | None:
    key = os.getenv("OPENAI_API_KEY")
    if key:
        return key.strip()
    env_file = Path.home() / ".config/dsd-f405-review.env"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("OPENAI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def run_macro_audit(
    payload: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str = DIAGNOSTIC_MODEL,
    timeout: int = 90,
) -> dict[str, Any]:
    """Run Structured Output macro audit, degrading gracefully to local summary if API unavailable."""
    key = api_key if api_key is not None else load_api_key()
    pegged = payload.get("architecture_context", {}).get("pegged_parameters_detected", [])
    if not key:
        return {
            "source": "local_fallback",
            "verdict": "expand_search_space" if len(pegged) >= 2 else "tune_inside_space",
            "stop_searching": False,
            "pegged_parameters": [
                {
                    "name": p["name"],
                    "value": p["value"],
                    "bound": p["bound"],
                    "physical_meaning": "探索範囲の境界に到達（APIキー未設定のためローカル検出のみ）",
                }
                for p in pegged
            ],
            "macro_flaws": [],
            "recommended_ablation": "zero_delay" if payload.get("triggers") else "none",
            "summary_ja": f"ローカル自動点検: 発火={payload.get('triggers', [])}, 境界張り付き={len(pegged)}件。",
        }
    try:
        raw = ask(
            key,
            MACRO_AUDIT_INSTRUCTIONS,
            payload,
            schema=MACRO_AUDIT_SCHEMA,
            model=model,
            max_output_tokens=1800,
            timeout=timeout,
        )
        parsed = json.loads(raw)
        parsed["source"] = model
        return parsed
    except (IncompleteReview, OSError, ValueError) as exc:
        return {
            "source": "api_error_fallback",
            "error": str(exc),
            "verdict": "instrumentation_gap",
            "stop_searching": False,
            "pegged_parameters": [],
            "macro_flaws": [],
            "recommended_ablation": "none",
            "summary_ja": f"API監査エラー ({exc}) のためローカル継続。",
        }


def format_audit_markdown(audit: dict[str, Any], triggers: list[str]) -> str:
    """Render a compact Markdown block for evidence.md."""
    lines = [
        f"### 巨視的アーキテクチャ監査（{audit.get('source', 'unknown')}）",
        f"- **発火理由**: {', '.join(triggers) if triggers else 'manual'}",
        f"- **判定 (`verdict`)**: `{audit.get('verdict')}` / **探索停止推奨 (`stop_searching`)**: `{audit.get('stop_searching')}` / **推奨アブレーション**: `{audit.get('recommended_ablation')}`",
        f"- **総評**: {audit.get('summary_ja', '')}",
    ]
    if audit.get("pegged_parameters"):
        lines.append("- **境界張り付き**:")
        for p in audit["pegged_parameters"]:
            lines.append(f"  - `{p['name']}={p['value']}` ({p['bound']}): {p['physical_meaning']}")
    if audit.get("macro_flaws"):
        lines.append("- **構造欠陥・ボトルネック**:")
        for f in audit["macro_flaws"]:
            lines.append(f"  - [{f['layer']}] {f['claim']}（根拠: {f['evidence_numbers']}）")
    return "\n".join(lines) + "\n"
