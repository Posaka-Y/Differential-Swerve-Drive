"""Unified CSV / JSONL / MCAP readers for Day-1 calibration datasets.

Reuses tools.bagpack.mcap_reader for zero-dependency MCAP & ROS-JSONL parsing,
and tracks data quality (total records, missing/NaN dropped) for TEST_POLICY.md compliance.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from tools.bagpack import mcap_reader


def parse_float(val: Any) -> Optional[float]:
    """Parse float safely; return None for blank, None, NaN, or Inf."""
    if val is None:
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip()
    if not s or s.lower() in {"nan", "null", "none", "inf", "-inf", "na"}:
        return None
    try:
        f = float(s)
    except ValueError:
        return None
    return f if math.isfinite(f) else None


def parse_int(val: Any) -> Optional[int]:
    f = parse_float(val)
    if f is None:
        return None
    return int(round(f))


def parse_bool_int(val: Any) -> Optional[int]:
    if val is None:
        return None
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, (int, float)):
        if not math.isfinite(float(val)):
            return None
        return 1 if float(val) >= 0.5 else 0
    s = str(val).strip().lower()
    if s in {"1", "true", "yes", "pass", "ok", "success"}:
        return 1
    if s in {"0", "false", "no", "fail", "miss"}:
        return 0
    return None


def load_table_records(
    path: Path,
    topic_filter: Optional[Sequence[str]] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Load records from .csv, .jsonl, or .mcap into a list of flat dicts.

    Returns (records, io_meta).
    """
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Input file not found: {p}")

    suffix = p.suffix.lower()
    meta: Dict[str, Any] = {
        "source_path": str(p),
        "format": suffix.lstrip(".") or ("mcap_dir" if p.is_dir() else "unknown"),
        "raw_records": 0,
        "malformed_lines": 0,
    }

    if suffix == ".csv":
        rows: List[Dict[str, Any]] = []
        with p.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                meta["raw_records"] += 1
                rows.append(dict(row))
        return rows, meta

    if suffix == ".jsonl":
        rows = []
        topics = set(topic_filter) if topic_filter else None
        with p.open("r", encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if not s:
                    continue
                meta["raw_records"] += 1
                try:
                    obj = json.loads(s)
                except ValueError:
                    meta["malformed_lines"] += 1
                    continue
                if not isinstance(obj, dict):
                    meta["malformed_lines"] += 1
                    continue
                # Support both flat JSONL records and ROS-style {t/t_ns, topic, data}
                if "topic" in obj and "data" in obj and isinstance(obj["data"], dict):
                    if topics is not None and obj["topic"] not in topics:
                        continue
                    flat = dict(obj["data"])
                    flat.setdefault("topic", obj["topic"])
                    if "t_s" not in flat:
                        if "t_ns" in obj:
                            flat["t_s"] = float(obj["t_ns"]) * 1e-9
                        elif "t" in obj:
                            flat["t_s"] = float(obj["t"])
                    rows.append(flat)
                else:
                    if topics is not None and obj.get("topic") not in topics:
                        continue
                    rows.append(obj)
        return rows, meta

    if suffix == ".mcap" or p.is_dir():
        topics = set(topic_filter) if topic_filter else None
        rows = []
        mcap_rows = mcap_reader.read(p)
        meta["raw_records"] = len(mcap_rows)
        for t_s, topic, data in mcap_rows:
            if topics is not None and topic not in topics:
                continue
            if not isinstance(data, dict):
                continue
            flat = dict(data)
            flat.setdefault("topic", topic)
            flat.setdefault("t_s", float(t_s))
            rows.append(flat)
        return rows, meta

    raise ValueError(f"Unsupported input format for {p}: expected .csv, .jsonl, or .mcap")


def discover_module_inputs(input_dir: Path) -> Dict[str, Optional[Path]]:
    """Auto-discover Day-1 module input files in a directory or via manifest.json."""
    root = Path(input_dir)
    if not root.exists():
        raise FileNotFoundError(f"Input directory not found: {root}")

    manifest_path = root / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        out: Dict[str, Optional[Path]] = {}
        for key in ("rolling", "suction", "gyro", "hand_eye"):
            rel = manifest.get(key)
            out[key] = (root / rel) if rel else None
        return out

    candidates = {
        "rolling": ("rolling.csv", "rolling.jsonl", "rolling.mcap", "rolling_resistance.csv", "rolling_resistance.jsonl"),
        "suction": ("suction.csv", "suction.jsonl", "suction.mcap", "suction_envelope.csv", "suction_envelope.jsonl"),
        "gyro": ("gyro.mcap", "gyro.csv", "gyro.jsonl", "gyro_scale.csv", "gyro_scale.jsonl", "gyro_180.mcap"),
        "hand_eye": ("hand_eye.csv", "hand_eye.jsonl", "hand_eye.mcap", "hand_eye_check.csv", "hand_eye_check.jsonl"),
    }
    found: Dict[str, Optional[Path]] = {}
    for mod, names in candidates.items():
        match: Optional[Path] = None
        for name in names:
            p = root / name
            if p.exists():
                match = p
                break
        found[mod] = match
    return found
