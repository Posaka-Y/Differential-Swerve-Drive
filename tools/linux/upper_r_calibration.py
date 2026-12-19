"""R-axis (C610 / M2006 P36) CAD model coordinate estimator and log replay tool.

Maps raw R-axis position (mm or rotor counts) + limit switch contacts (J505 RETRACT,
J506 EXTEND) onto the Isaac Sim / CAD joint coordinate `r_model_mm` defined in
`simulation/isaac_sim/upper_limits_2026-11-28.json`:
  - J505 (RETRACT / PC4 / limits bit 1 = 2): +306.336 mm
  - J506 (EXTEND  / PC5 / limits bit 0 = 1):  -66.690 mm
  - Nominal CAD stroke: 373.026 mm (+ direction = RETRACT, - direction = EXTEND)
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

DEFAULT_LIMITS_JSON = (
    Path(__file__).resolve().parents[2]
    / "simulation"
    / "isaac_sim"
    / "upper_limits_2026-11-28.json"
)

# Nominal CAD contacts (mm) from upper_limits_2026-11-28.json
DEFAULT_J505_RETRACT_MM = 306.336
DEFAULT_J506_EXTEND_MM = -66.690

# M2006 P36 (36:1) + 36T module-1 rack & pinion (r = 18.0 mm/rad)
M2006_REDUCTION = 36.0
M2006_COUNTS_PER_ROTOR_REV = 8192
PINION_RADIUS_MM = 18.0
MM_PER_OUTPUT_RAD = PINION_RADIUS_MM
MM_PER_ROTOR_COUNT = (2.0 * math.pi * PINION_RADIUS_MM) / (M2006_REDUCTION * M2006_COUNTS_PER_ROTOR_REV)
ROTOR_RPM_PER_MM_S = 60.0 / (2.0 * math.pi * PINION_RADIUS_MM / M2006_REDUCTION)

# Limit bitmask convention from rdrive_run.py / upper_limit_f405.c
LIMIT_J506_EXTEND_BIT = 1  # PC5 / min end (limits & 1)
LIMIT_J505_RETRACT_BIT = 2  # PC4 / max end (limits & 2)


@dataclass(frozen=True)
class RCadLimits:
    j505_retract_mm: float = DEFAULT_J505_RETRACT_MM
    j506_extend_mm: float = DEFAULT_J506_EXTEND_MM

    @property
    def stroke_mm(self) -> float:
        return self.j505_retract_mm - self.j506_extend_mm


def load_cad_r_contacts(path: Path = DEFAULT_LIMITS_JSON) -> RCadLimits:
    """Load J505 (RETRACT) and J506 (EXTEND) CAD contact positions in mm."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    contacts = data["contact_estimates"]
    j505_mm = float(contacts["J505"]["cad_contact_m"]) * 1000.0
    j506_mm = float(contacts["J506"]["cad_contact_m"]) * 1000.0
    if not (math.isfinite(j505_mm) and math.isfinite(j506_mm)) or j505_mm <= j506_mm:
        raise ValueError(f"Invalid R CAD contacts: J505={j505_mm}, J506={j506_mm}")
    return RCadLimits(j505_retract_mm=j505_mm, j506_extend_mm=j506_mm)


def rotor_counts_to_mm(counts: float, mm_per_count: float = MM_PER_ROTOR_COUNT) -> float:
    """Convert cumulative M2006 rotor encoder counts to linear travel in mm."""
    return float(counts) * mm_per_count


class ManualR:
    """Streaming R-axis model coordinate estimator (mirrors ManualZ).

    Returns `None` until at least one endpoint contact (J505 or J506) is confirmed.
    - With one confirmed endpoint: uses nominal scale (`1.0` for mm input) and
      `raw_increases_toward_retract` (`True` when raw r_mm increases toward J505
      RETRACT, e.g. `rdrive_run.py --dir-sign 1`; `False` when raw r_mm increases
      toward J506 EXTEND, e.g. `dir_sign=-1`).
    - With both endpoints confirmed: uses two-point linear calibration directly
      mapping J505 -> `cad.j505_retract_mm` and J506 -> `cad.j506_extend_mm`.
    """

    def __init__(
        self,
        cad: Optional[RCadLimits] = None,
        *,
        raw_increases_toward_retract: bool = True,
        confirm_samples: int = 1,
        max_settle_vel_mm_s: float = 15.0,
        max_stroke_error_ratio: float = 0.03,
    ) -> None:
        if confirm_samples < 1:
            raise ValueError("confirm_samples must be >= 1")
        if max_settle_vel_mm_s < 0 or max_stroke_error_ratio <= 0:
            raise ValueError("Invalid settle velocity or stroke error ratio")
        self.cad = cad or RCadLimits()
        self.model_sign = 1.0 if raw_increases_toward_retract else -1.0
        self.confirm_samples = confirm_samples
        self.max_settle_vel_mm_s = max_settle_vel_mm_s
        self.max_stroke_error_ratio = max_stroke_error_ratio

        self.j505_raw_mm: Optional[float] = None
        self.j506_raw_mm: Optional[float] = None
        self._pending_bit: int = 0
        self._pending_values: list[float] = []

    @property
    def is_calibrated(self) -> bool:
        return self.j505_raw_mm is not None or self.j506_raw_mm is not None

    @property
    def has_both_endpoints(self) -> bool:
        return self.j505_raw_mm is not None and self.j506_raw_mm is not None

    @property
    def measured_stroke_mm(self) -> Optional[float]:
        if not self.has_both_endpoints:
            return None
        return abs(self.j505_raw_mm - self.j506_raw_mm)

    @property
    def scale(self) -> float:
        """Signed scale factor (r_model_mm per raw_mm)."""
        if self.has_both_endpoints:
            raw_span = self.j505_raw_mm - self.j506_raw_mm
            return self.cad.stroke_mm / raw_span
        return self.model_sign

    def _record_endpoint(self, bit: int, raw_mm: float) -> None:
        if bit == LIMIT_J505_RETRACT_BIT and self.j505_raw_mm is None:
            if self.j506_raw_mm is not None:
                self._validate_stroke(raw_mm, self.j506_raw_mm)
            self.j505_raw_mm = raw_mm
        elif bit == LIMIT_J506_EXTEND_BIT and self.j506_raw_mm is None:
            if self.j505_raw_mm is not None:
                self._validate_stroke(self.j505_raw_mm, raw_mm)
            self.j506_raw_mm = raw_mm

    def _validate_stroke(self, j505_raw: float, j506_raw: float) -> None:
        span = abs(j505_raw - j506_raw)
        if span <= 1e-6:
            raise ValueError("J505 and J506 raw positions are identical")
        err_ratio = abs(span - self.cad.stroke_mm) / self.cad.stroke_mm
        if err_ratio > self.max_stroke_error_ratio:
            raise ValueError(
                f"Measured R stroke {span:.2f} mm differs from CAD {self.cad.stroke_mm:.2f} mm "
                f"by {err_ratio * 100:.2f}% (limit {self.max_stroke_error_ratio * 100:.1f}%)"
            )

    def estimate(self, raw_mm: float) -> Optional[float]:
        """Convert raw_mm to CAD `r_model_mm` without updating endpoint state."""
        if not self.is_calibrated:
            return None
        if self.j505_raw_mm is not None:
            return self.cad.j505_retract_mm + self.scale * (raw_mm - self.j505_raw_mm)
        return self.cad.j506_extend_mm + self.scale * (raw_mm - self.j506_raw_mm)

    def extend_mm(self, raw_mm: float) -> Optional[float]:
        """Extension distance from J505 RETRACT (0 mm at J505 -> +373.03 mm at J506)."""
        r_model = self.estimate(raw_mm)
        if r_model is None:
            return None
        return self.cad.j505_retract_mm - r_model

    def update(self, raw_mm: float, limits: int, vel_mm_s: float = 0.0) -> Optional[float]:
        """Ingest one sample and return `r_model_mm` (or `None` until calibrated)."""
        if limits & (LIMIT_J506_EXTEND_BIT | LIMIT_J505_RETRACT_BIT) == (
            LIMIT_J506_EXTEND_BIT | LIMIT_J505_RETRACT_BIT
        ):
            raise ValueError("Simultaneous J505 and J506 limit contact")

        active_bit = limits & (LIMIT_J506_EXTEND_BIT | LIMIT_J505_RETRACT_BIT)
        if active_bit in (LIMIT_J506_EXTEND_BIT, LIMIT_J505_RETRACT_BIT) and abs(vel_mm_s) <= self.max_settle_vel_mm_s:
            if active_bit == self._pending_bit:
                self._pending_values.append(raw_mm)
            else:
                self._pending_bit = active_bit
                self._pending_values = [raw_mm]
            if len(self._pending_values) == self.confirm_samples:
                self._record_endpoint(active_bit, statistics.median(self._pending_values))
        else:
            self._pending_bit = 0
            self._pending_values = []

        return self.estimate(raw_mm)


def replay_live_csv(
    csv_path: Path,
    *,
    limits_json: Path = DEFAULT_LIMITS_JSON,
    raw_increases_toward_retract: bool = True,
    confirm_samples: int = 1,
    max_settle_vel_mm_s: float = 15.0,
) -> dict:
    """Replay an `rdrive_*/live.csv` log and verify CAD endpoint alignment."""
    cad = load_cad_r_contacts(limits_json)
    tracker = ManualR(
        cad,
        raw_increases_toward_retract=raw_increases_toward_retract,
        confirm_samples=confirm_samples,
        max_settle_vel_mm_s=max_settle_vel_mm_s,
    )
    rows_out = []
    contact_events = []
    prev_lim = 0

    with Path(csv_path).open(newline="", encoding="utf-8") as f:
        for idx, r in enumerate(csv.DictReader(f)):
            t_s = float(r["t_s"])
            raw_mm = float(r["r_mm"])
            vel = float(r["vel_mm_s"])
            lim = int(r["limits"])
            r_model = tracker.update(raw_mm, lim, vel)
            rows_out.append((idx, t_s, raw_mm, vel, lim, r_model))
            if lim != 0 and prev_lim == 0:
                contact_events.append({
                    "row": idx,
                    "t_s": round(t_s, 3),
                    "switch": "J505" if (lim & LIMIT_J505_RETRACT_BIT) else "J506",
                    "raw_mm": round(raw_mm, 3),
                    "r_model_mm": round(r_model, 3) if r_model is not None else None,
                    "r_extend_mm": round(cad.j505_retract_mm - r_model, 3) if r_model is not None else None,
                })
            prev_lim = lim

    # Second pass using final calibration (if both endpoints were discovered during the run)
    recalibrated = [tracker.estimate(row[2]) for row in rows_out]
    valid_online = [row[5] for row in rows_out if row[5] is not None]
    valid_final = [v for v in recalibrated if v is not None]

    # Re-evaluate contact events with final calibration
    for ev in contact_events:
        est = tracker.estimate(ev["raw_mm"])
        ev["r_model_final_mm"] = round(est, 3) if est is not None else None

    measured_stroke = tracker.measured_stroke_mm
    stroke_err = (measured_stroke - cad.stroke_mm) if measured_stroke is not None else None

    return {
        "csv": str(csv_path),
        "n_samples": len(rows_out),
        "n_online_calibrated": len(valid_online),
        "cad_j505_retract_mm": cad.j505_retract_mm,
        "cad_j506_extend_mm": cad.j506_extend_mm,
        "cad_stroke_mm": round(cad.stroke_mm, 3),
        "j505_raw_mm": round(tracker.j505_raw_mm, 3) if tracker.j505_raw_mm is not None else None,
        "j506_raw_mm": round(tracker.j506_raw_mm, 3) if tracker.j506_raw_mm is not None else None,
        "measured_stroke_mm": round(measured_stroke, 3) if measured_stroke is not None else None,
        "stroke_error_mm": round(stroke_err, 3) if stroke_err is not None else None,
        "stroke_error_pct": round(stroke_err / cad.stroke_mm * 100.0, 3) if stroke_err is not None else None,
        "scale_mm_per_raw_mm": round(tracker.scale, 6),
        "r_model_min_mm": round(min(valid_final), 3) if valid_final else None,
        "r_model_max_mm": round(max(valid_final), 3) if valid_final else None,
        "contact_events": contact_events,
    }


def main(argv: Optional[Iterable[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", type=Path, help="Path to rdrive_*/live.csv")
    ap.add_argument("--limits", type=Path, default=DEFAULT_LIMITS_JSON)
    ap.add_argument(
        "--extend-positive",
        action="store_true",
        help="Set if raw r_mm increases toward J506 EXTEND (e.g. dir_sign=-1)",
    )
    ap.add_argument("--confirm-samples", type=int, default=1)
    ap.add_argument("--max-settle-vel", type=float, default=15.0)
    args = ap.parse_args(list(argv) if argv is not None else None)
    summary = replay_live_csv(
        args.csv,
        limits_json=args.limits,
        raw_increases_toward_retract=not args.extend_positive,
        confirm_samples=args.confirm_samples,
        max_settle_vel_mm_s=args.max_settle_vel,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
