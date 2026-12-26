"""Context-aware API reviewer for the 10-day autonomous simulation queue."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from night_review_api import ask

TOKYO = ZoneInfo("Asia/Tokyo")
ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ENV_FILE = Path.home() / ".config/dsd-f405-review.env"

REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["pass", "pass_with_caveat", "regression", "needs_investigation", "blocked"],
        },
        "summary": {"type": "string"},
        "context_alignment": {"type": "string"},
        "risks_and_caveats": {"type": "array", "items": {"type": "string"}},
        "next_experiments": {"type": "array", "items": {"type": "string"}},
        "hardware_reopen_checklist": {"type": "array", "items": {"type": "string"}},
        "follow_up_hypothesis": {"type": "string"},
    },
    "required": [
        "verdict",
        "summary",
        "context_alignment",
        "risks_and_caveats",
        "next_experiments",
        "hardware_reopen_checklist",
        "follow_up_hypothesis",
    ],
    "additionalProperties": False,
}


def load_api_key(env_file: Path = DEFAULT_ENV_FILE) -> str | None:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if key:
        return key
    if env_file.exists():
        for raw in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == "OPENAI_API_KEY":
                cleaned = v.strip().strip('"').strip("'")
                if cleaned:
                    return cleaned
    return None


def _read_excerpt(path: Path, max_chars: int = 3500) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "\n... (truncated)"


def _read_tail(path: Path, max_chars: int = 4000) -> str:
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    if len(text) <= max_chars:
        return text
    return "(truncated head) ...\n" + text[-max_chars:]


def select_context_docs(job_id: str) -> list[tuple[str, Path, int]]:
    """Choose project docs relevant to the job so the reviewer reasons with full context."""
    docs: list[tuple[str, Path, int]] = [
        ("10_day_plan", ROOT / "docs/testing/TEN_DAY_OFFLINE_SIM_PLAN_2026-12-25.md", 3000),
        ("architecture_decisions_recent", ROOT / "docs/ARCHITECTURE_DECISIONS.md", 3500),
        ("progress_recent", ROOT / "PROGRESS.md", 2500),
    ]
    jid = job_id.lower()
    if any(k in jid for k in ("04a", "04b", "05", "upper", "pickup", "deposit")):
        docs.append(("supply_pickup_milestones", ROOT / "docs/software/SUPPLY_PICKUP_MILESTONES.md", 3500))
    if any(k in jid for k in ("lab_", "f405", "envelope", "steer", "ramp", "translation", "command_scale")):
        docs.append(("night_sim_workflow", ROOT / "docs/testing/NIGHT_SIM_WORKFLOW.md", 3000))
        docs.append(("lab_distance_ramp_optuna", ROOT / "docs/testing/LAB_DISTANCE_RAMP_OPTUNA.md", 2000))
    if any(k in jid for k in ("red11", "opening", "trench", "diamond", "occlusion")):
        docs.append(("sim_review_index", ROOT / "output/sim-review/README.md", 3000))
    if any(k in jid for k in ("sil", "baseline", "unit")):
        docs.append(("operation_and_sim_contract", ROOT / "docs/communication/OPERATION_AND_SIM_CONTRACT.md", 3000))
    return docs


def _collect_artifact_snapshot(output_path: Path) -> dict[str, Any]:
    """Collect structured JSON or text excerpts from the job output."""
    if not output_path.exists():
        return {"exists": False, "path": str(output_path)}
    if output_path.is_file():
        if output_path.suffix == ".json":
            return {"exists": True, "path": str(output_path), "json_excerpt": _read_excerpt(output_path, 6000)}
        return {"exists": True, "path": str(output_path), "text_tail": _read_tail(output_path, 4000)}
    # Directory: look for key summary files
    found: dict[str, str] = {}
    candidates = ("summary.json", "report.json", "day-tests.json", "status.json", "monitor-final.json")
    for name in candidates:
        p = output_path / name
        if p.exists():
            found[name] = _read_excerpt(p, 4000)
    if not found:
        for p in sorted(output_path.glob("*.json"))[:4]:
            found[p.name] = _read_excerpt(p, 2500)
    return {"exists": True, "path": str(output_path), "files": found}


def _collect_prior_reviews(reviews_dir: Path, limit: int = 6) -> list[dict[str, Any]]:
    if not reviews_dir.exists():
        return []
    items = []
    for p in sorted(reviews_dir.glob("*.json"), key=lambda x: x.stat().st_mtime)[-limit:]:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            rev = data.get("review", {})
            items.append({
                "job_id": data.get("job_id"),
                "status": data.get("job_status"),
                "verdict": rev.get("verdict"),
                "summary": rev.get("summary", "")[:400],
                "follow_up_hypothesis": rev.get("follow_up_hypothesis", "")[:250],
            })
        except Exception:
            continue
    return items


def review_job(
    *,
    job_id: str,
    day: int,
    slot: str,
    track: str,
    title: str,
    job_status: str,
    duration_s: float,
    output_path: Path,
    log_path: Path,
    review_dir: Path,
    env_file: Path = DEFAULT_ENV_FILE,
) -> dict[str, Any]:
    """Run context-aware API review for a completed/failed job and persist results."""
    reviews_dir = review_dir / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    model = "gpt-6.2-astra" if job_status in ("failed", "timeout") else "gpt-6.2-sol"
    key = load_api_key(env_file)

    context_bundle = {
        name: _read_excerpt(path, max_chars)
        for name, path, max_chars in select_context_docs(job_id)
        if path.exists()
    }
    evidence = {
        "job": {
            "job_id": job_id,
            "day": day,
            "slot": slot,
            "track": track,
            "title": title,
            "status": job_status,
            "duration_s": duration_s,
        },
        "artifact": _collect_artifact_snapshot(output_path),
        "log_tail": _read_tail(log_path, 3500),
        "prior_reviews": _collect_prior_reviews(reviews_dir),
        "project_context": context_bundle,
    }

    instructions = (
        "あなたは3輪差動スワーブ駆動ロボット（Differential Swerve Drive）のシミュレーション専任レビューアである。"
        "渡された project_context（10日間計画・アーキテクチャ決定事項・マイルストーン・進捗）と prior_reviews を踏まえ、"
        "今回のジョブ結果（artifact と log_tail）を日本語で客観的にレビューせよ。\n"
        "厳守事項:\n"
        "1. 推測で数値を補完しない。ログと成果物にある事実・単位・件数だけを根拠にする。\n"
        "2. 仕様策定/シム検証済み/実機検証済みを明確に区別し、シム結果から実機への自動反映を推奨しない。\n"
        "3. 失敗・タイムアウト時は根本原因の切り分けと具体的な修正/再実行手順を next_experiments に書く。\n"
        "4. 実機不在10日間が終わった後に現場で確認すべき事項を hardware_reopen_checklist に簡潔にまとめる。"
    )

    record: dict[str, Any] = {
        "job_id": job_id,
        "day": day,
        "slot": slot,
        "track": track,
        "title": title,
        "job_status": job_status,
        "duration_s": duration_s,
        "model": model,
        "reviewed_at": datetime.now(TOKYO).isoformat(),
        "context_docs": list(context_bundle.keys()),
    }

    if not key:
        record["review"] = {"verdict": "blocked", "error": "missing_api_key"}
    else:
        try:
            raw = ask(key, instructions, evidence, REVIEW_SCHEMA, model=model)
            record["review"] = json.loads(raw)
        except Exception as exc:
            record["review"] = {"verdict": "blocked", "error": f"{type(exc).__name__}: {exc}"}

    json_path = reviews_dir / f"{job_id}.json"
    json_path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    _write_review_markdown(reviews_dir / f"{job_id}.md", record)
    return record


def _write_review_markdown(path: Path, record: dict[str, Any]) -> None:
    rev = record.get("review", {})
    lines = [
        f"# API レビュー: `{record['job_id']}`",
        "",
        f"- 実施: Day {record['day']} ({record['slot']} / {record['track']}) — {record['title']}",
        f"- ジョブ結果: `{record['job_status']}` ({record['duration_s']} s)",
        f"- モデル: `{record['model']}` / 参照コンテキスト: {', '.join(record.get('context_docs', []))}",
        f"- 判定: **`{rev.get('verdict', 'unknown')}`**",
        "",
    ]
    if "error" in rev:
        lines.append(f"- API エラー: `{rev['error']}`")
    else:
        lines.extend([
            "## 要約",
            rev.get("summary", ""),
            "",
            "## 仕様・マイルストーンとの照合",
            rev.get("context_alignment", ""),
            "",
            "## リスク・シム限界・注意点",
            *[f"- {item}" for item in rev.get("risks_and_caveats", [])],
            "",
            "## 次の実験・改善案",
            *[f"- {item}" for item in rev.get("next_experiments", [])],
            "",
            "## 実機再開時の確認項目",
            *[f"- [ ] {item}" for item in rev.get("hardware_reopen_checklist", [])],
            "",
            "## 仮説と反証条件",
            rev.get("follow_up_hypothesis", ""),
        ])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate_final_brief(review_dir: Path, env_file: Path = DEFAULT_ENV_FILE) -> Path:
    """Synthesize all job reviews into a final Day-10 Astra briefing for hardware return."""
    reviews_dir = review_dir / "reviews"
    all_reviews = []
    if reviews_dir.exists():
        for p in sorted(reviews_dir.glob("*.json")):
            try:
                all_reviews.append(json.loads(p.read_text(encoding="utf-8")))
            except Exception:
                continue

    brief_path = review_dir / "FINAL_AI_BRIEF.md"
    key = load_api_key(env_file)
    if not key or not all_reviews:
        brief_path.write_text(
            "# 10日間最終AIブリーフ\n\nAPIキー未設定またはレビュー対象0件のため生成をスキップしました。\n",
            encoding="utf-8",
        )
        return brief_path

    instructions = (
        "実機不在10日間のシミュレーション全ジョブのレビュー結果とプロジェクト正本コンテキストを統合し、"
        "実機再開初日から迷わず着手できる最終ブリーフを日本語のMarkdownで作成せよ。\n"
        "構成: 1) 10日間の達成と未達サマリー、2) 足回り制御・上半身回収・大会シーケンス・自己位置・SILの到達点、"
        "3) 実機再開初日の優先試験メニュー（安全順・チェックリスト形式）、4) 残課題と次期シム候補。"
        "推測や未検証事項の合格扱いは禁止。"
    )
    evidence = {
        "plan": _read_excerpt(ROOT / "docs/testing/TEN_DAY_OFFLINE_SIM_PLAN_2026-12-25.md", 3000),
        "reviews": all_reviews,
    }
    try:
        text = ask(key, instructions, evidence, model="gpt-6.2-astra")
    except Exception as exc:
        text = f"# 10日間最終AIブリーフ\n\n生成失敗: `{type(exc).__name__}: {exc}`\n"
    brief_path.write_text(text + "\n", encoding="utf-8")
    return brief_path
