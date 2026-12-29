"""Read-only telemetry decoder, aggregator, and health evaluator.

Decodes:
- Central V2 USB status JSON (`monitor == 2`, FDCAN PSR, motor_en, estop_n, drops/overruns)
- Central V2 INA228 battery JSON (`battery_v == 1`, J511/J512 voltage/current/warning)
- Drive CAN FD frames (`0x2B1..0x2B3` DRIVE_STATE_V2, `0x2D1..0x2D3` DRIVE_DIAG_V2,
  `0x2E1..0x2E3` DRIVE_HEALTH, `0x681..0x683` HELLO)
- F405 ODOM Classic CAN frames (`0x304..0x364`, `0x6C4`) via `tools/odom/sensor_v2.py`
- Existing JSONL run logs (`canable_rc` / `central_v2_rc` / `teensy_monitor`)

Never emits actuator or Flash commands.
"""
from __future__ import annotations

import math
import struct
import sys
import threading
import time
from collections import deque
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ODOM_DIR = _REPO_ROOT / "tools" / "odom"
if str(_ODOM_DIR) not in sys.path:
    sys.path.insert(0, str(_ODOM_DIR))

from sensor_v2 import Decoder as OdomDecoder

sys.path.insert(0, str(_REPO_ROOT))
from tools.dsd.telemetry import Telemetry
from tools.health_monitor.blocker_diagnosis import diagnose
from tools.health_monitor.flight import Flight
from tools.health_monitor.records import drive_slots, normalize
from tools.link import dsd_link as link

V3_OP_STATES = dict(enumerate(["OFF", "STARTING", "READY", "RUNNING", "STOPPING", "FAULT"]))
V3_OP_REASONS = dict(
    enumerate(
        [
            "NONE",
            "STOP_REQUESTED",
            "INPUT_LOST",
            "SOURCE_CHANGED",
            "DRIVE_LOST",
            "SENSOR_LOST",
            "ESTOP",
            "CONFIGURATION",
            "START_TIMEOUT",
            "STOP_TIMEOUT",
            "CLOCK_INVALID",
        ]
    )
)
V3_DEGRADED_BITS = (
    (0, "J4_INCONSISTENT"),
    (1, "PAIR_INCONSISTENT"),
    (14, "CLOCK_DEGRADED"),
    (15, "ESTIMATOR_FATAL"),
)
V3_DRIVE_STATE_BITS = tuple(
    enumerate(
        [
            "OUTPUT_PERMITTED",
            "TARGET_FRESH",
            "AMT_OK",
            "M1_FB_OK",
            "M2_FB_OK",
            "CALIBRATED",
            "ESTOP_LATCHED",
            "TRAJ_MISSING",
        ]
    )
)
V3_DRIVE_FAULT_CODES = {
    1: "INIT_MOTION_OR_AMT",
    2: "MOTORS",
    3: "CAL",
    4: "LIMITS",
    9: "MISSING",
    10: "TIMEOUT",
    11: "BUS",
}
V3_ODOM_QUALITY_BITS = tuple(enumerate(["VALID", "DEGRADED", "BIAS_OK", "STATIONARY"]))


def finite(value):
    if isinstance(value, dict):
        return {k: finite(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [finite(v) for v in value]
    return None if isinstance(value, float) and not math.isfinite(value) else value


def diagnostic_value(key, value):
    if not isinstance(value, str) or key.endswith("_tag") or key in ("gains_status", "gains_hash"):
        return value
    try:
        return int(value, 0)
    except ValueError:
        try:
            return finite(float(value))
        except ValueError:
            return None


def scaled(x, factor):
    return None if x is None else x * factor


INT32_MIN = -(2**31)
INT16_MIN = -(2**15)
C620_RAW_TO_AMP = 20.0 / 16384.0

STATE_STRUCT = struct.Struct("<QQQIIIiiiiiHHI")
# 22 fields = 64 bytes: Q*3(24) + I*2(8) + h*6(12) + H(2) + B*4(4) + H*5(10) + I(4)
DIAG_STRUCT = struct.Struct("<QQQIIhhhhhhHBBBBHHHHHI")
assert STATE_STRUCT.size == 64
assert DIAG_STRUCT.size == 64

DRIVE_STATUS_BITS = (
    (0, "OUTPUT_PERMITTED"),
    (1, "TARGET_FRESH"),
    (2, "AMT_OK"),
    (3, "M1_FB_OK"),
    (4, "M2_FB_OK"),
    (5, "CALIBRATED"),
    (6, "ESTOP_LATCHED"),
    (7, "TRAJ_MISSING"),
)

DRIVE_ERROR_BITS = (
    (0, "AMT22_TIMEOUT"),
    (1, "AMT22_CRC"),
    (2, "M1_TIMEOUT"),
    (3, "M2_TIMEOUT"),
    (4, "OVER_TEMP"),
    (5, "OVER_CURRENT"),
    (6, "UNDERVOLTAGE"),
    (7, "FLASH_ERROR"),
    (8, "CONFIG_CRC"),
    (9, "TRAJECTORY_MISSING"),
    (10, "LOCAL_CMD_TIMEOUT"),
    (11, "LOCAL_BUS_OFF"),
    (12, "MEAS_OVERFLOW"),
)

CONSTRAINT_BITS = (
    (0, "PLANNED_LIMIT"),
    (1, "HARD_LIMIT"),
    (2, "ANTI_WINDUP"),
)

FDCAN_LEC_NAMES = {
    0: "NO_ERROR",
    1: "STUFF_ERR",
    2: "FORM_ERR",
    3: "ACK_ERR",
    4: "BIT1_ERR",
    5: "BIT0_ERR",
    6: "CRC_ERR",
    7: "NO_CHANGE",
}

DRIVE_STALE_S = 0.25
ODOM_STALE_S = 0.5
CENTRAL_STALE_S = 2.0
BATTERY_STALE_S = 3.0


def drive_current(diag):
    """Absolute current command sum, or unknown if a component is missing."""
    if "total_current_a" in diag:
        return diag["total_current_a"]
    a, b = diag.get("m1_current_a"), diag.get("m2_current_a")
    return abs(a) + abs(b) if a is not None and b is not None else None


def decode_flags(mask: int, table: tuple[tuple[int, str], ...]) -> list[str]:
    return [name for bit, name in table if mask & (1 << bit)]


def decode_fdcan_psr(psr: int | None) -> dict:
    if psr is None:
        return {"raw": None, "state": "UNKNOWN", "lec": "UNKNOWN", "dlec": "UNKNOWN",
                "ew": False, "ep": False, "bo": False}
    lec = psr & 0x7
    dlec = (psr >> 8) & 0x7
    ep = bool(psr & (1 << 5))
    ew = bool(psr & (1 << 6))
    bo = bool(psr & (1 << 7))
    if bo:
        state = "BUS_OFF"
    elif ep:
        state = "ERROR_PASSIVE"
    elif ew:
        state = "WARNING"
    else:
        state = "OK"
    return {
        "raw": psr,
        "state": state,
        "lec": FDCAN_LEC_NAMES.get(lec, f"ERR_{lec}"),
        "dlec": FDCAN_LEC_NAMES.get(dlec, f"ERR_{dlec}"),
        "ew": ew,
        "ep": ep,
        "bo": bo,
    }


def _scaled_i32(val: int, div: float) -> float | None:
    return None if val == INT32_MIN else val / div


def _i16_or_none(val: int) -> int | None:
    return None if val == INT16_MIN else val


def decode_drive_state(data: bytes) -> dict | None:
    if len(data) != 64:
        return None
    v = STATE_STRUCT.unpack(data)
    validity = v[12]
    return {
        "central_boot": f"{v[0]:016x}",
        "epoch": v[1],
        "node_boot": f"{v[2]:016x}",
        "seq": v[3],
        "applied_seq": v[4],
        "node_time_s": v[5] / 1e6,
        "steer_deg": _scaled_i32(v[6], 1000.0) if (validity & 1) else None,
        "steer_rate_dps": _scaled_i32(v[7], 1000.0) if (validity & 2) else None,
        "wheel_rpm": _scaled_i32(v[8], 1000.0) if (validity & 4) else None,
        "m1_rpm": _scaled_i32(v[9], 1000.0) if (validity & 8) else None,
        "m2_rpm": _scaled_i32(v[10], 1000.0) if (validity & 16) else None,
        "status_flags": v[11],
        "status_list": decode_flags(v[11], DRIVE_STATUS_BITS),
        "validity": validity,
        "error_flags": v[13],
        "error_list": decode_flags(v[13], DRIVE_ERROR_BITS),
    }


def decode_drive_diag(data: bytes) -> dict | None:
    if len(data) != 64:
        return None
    v = DIAG_STRUCT.unpack(data)
    validity = v[21]
    m1_raw = _i16_or_none(v[7])
    m2_raw = _i16_or_none(v[8])
    bus_mv = None if v[11] in (0, 0xFFFF) else v[11]
    temp_c = None if v[12] == 255 else v[12]
    planned = None if v[13] == 255 else round(v[13] / 250.0, 3)
    hard = None if v[14] == 255 else round(v[14] / 250.0, 3)
    amt_age_ms = None if v[16] == 0xFFFF else round(v[16] / 1000.0, 2)
    m1_age_ms = None if v[17] == 0xFFFF else round(v[17] / 1000.0, 2)
    m2_age_ms = None if v[18] == 0xFFFF else round(v[18] / 1000.0, 2)
    period_us = None if v[19] == 0xFFFF else v[19]
    c_flags = v[20]
    return {
        "seq": v[3],
        "node_time_s": v[4] / 1e6,
        "steer_cmd_raw": _i16_or_none(v[5]),
        "drive_cmd_raw": _i16_or_none(v[6]),
        "m1_current_raw": m1_raw,
        "m2_current_raw": m2_raw,
        "m1_current_a": None if m1_raw is None else round(m1_raw * C620_RAW_TO_AMP, 2),
        "m2_current_a": None if m2_raw is None else round(m2_raw * C620_RAW_TO_AMP, 2),
        "steer_i_raw": _i16_or_none(v[9]),
        "drive_i_raw": _i16_or_none(v[10]),
        "bus_voltage_v": None if bus_mv is None else round(bus_mv / 1000.0, 2),
        "bus_voltage_mv": bus_mv,
        "temp_c": temp_c,
        "planned_scale": planned,
        "hard_scale": hard,
        "amt_age_ms": amt_age_ms,
        "m1_age_ms": m1_age_ms,
        "m2_age_ms": m2_age_ms,
        "period_us": period_us,
        "constraint_flags": c_flags,
        "constraint_list": decode_flags(c_flags, CONSTRAINT_BITS),
        "validity": validity,
    }


def decode_drive_health(data: bytes) -> dict | None:
    if len(data) != 8:
        return None
    return {
        "central_tec": data[0],
        "central_rec": data[1],
        "c620_tec": data[2],
        "c620_rec": data[3],
        "central_busoff": data[4],
        "c620_busoff": data[5],
        "central_tec_max": data[6],
        "flags": data[7],
    }


class RateTracker:
    """Sliding 1-second frame rate counter."""

    def __init__(self, window_s: float = 1.0):
        self.window_s = window_s
        self.times: deque[float] = deque()
        self.total = 0

    def mark(self, now: float) -> None:
        self.times.append(now)
        self.total += 1
        self._trim(now)

    def _trim(self, now: float) -> None:
        cutoff = now - self.window_s
        while self.times and self.times[0] < cutoff:
            self.times.popleft()

    def hz(self, now: float) -> float:
        self._trim(now)
        return round(len(self.times) / self.window_s, 1)


class HealthStore:
    """Thread-safe robot health state store with history and alert detection."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.RLock()
        self.reset()

    def now(self):
        return self.clock() if self.playhead is None else self.playhead

    def reset(self, mode: str = "idle", source_label: str = "未接続") -> None:
        with self.lock:
            self.protocol = "demo" if mode=="demo" else "v3" if mode.startswith("v3") else "v2"
            self.playhead = None
            self.replay = None
            self.flight = Flight()
            self.diag_at = None
            self.extra = Telemetry("usb")
            self.latest_us = 0
            self.link_fields = {}
            self.v3 = {}
            self.upstream = {}
            self.mode = mode
            self.source_label = source_label
            self.connection_state = "idle"
            self.connection_detail = ""
            self.started_at = self.now()

            self.central: dict = {}
            self.central_at: float | None = None
            self.central_rx_rate = RateTracker()

            self.battery: dict = {}
            self.battery_at: float | None = None
            self.battery_last_pct: int | None = None
            self.battery_last_ports: dict[str, dict] = {}

            self.units: dict[int, dict] = {
                u: {
                    "unit_id": u,
                    "state": None,
                    "state_at": None,
                    "state_rate": RateTracker(),
                    "state_gaps": 0,
                    "last_state_seq": None,
                    "diag": None,
                    "diag_at": None,
                    "diag_rate": RateTracker(),
                    "health": None,
                    "health_at": None,
                    "peak_current_a": 0.0,
                    "hello": None,
                }
                for u in (1, 2, 3)
            }

            self.odom_decoder = OdomDecoder()
            self.odom_pose_at: float | None = None
            self.odom_rate = RateTracker()
            self.odom_latest: dict[str, dict] = {}

            # History ring buffer sampled at ~2 Hz (last 120 points = 60 seconds)
            self.history: deque[dict] = deque(maxlen=120)
            self._last_hist_at = 0.0

            self.events: deque[dict] = deque(maxlen=120)
            self._active_alerts: set[str] = set()
            self._record_event_locked("info", "SYSTEM", f"監視初期化 ({mode}: {source_label})")

    def set_connection(self, mode: str, state: str, label: str, detail: str = "") -> None:
        with self.lock:
            changed = (self.connection_state != state or self.mode != mode or self.source_label != label)
            self.mode = mode
            self.connection_state = state
            self.source_label = label
            self.connection_detail = detail
            if changed:
                sev = "error" if state == "error" else "warn" if state in ("busy", "reconnecting") else "info"
                msg = f"{label}: {state}" + (f" ({detail})" if detail else "")
                self._record_event_locked(sev, "SOURCE", msg)

    def _record_event_locked(self, level: str, category: str, message: str) -> None:
        self.events.appendleft({
            "ts": time.strftime("%H:%M:%S") if self.playhead is None else f"+{self.playhead:.3f}",
            "mono": round(self.now() - self.started_at, 2),
            "level": level,
            "category": category,
            "message": message,
        })

    def record_event(self, level: str, category: str, message: str) -> None:
        with self.lock:
            self._record_event_locked(level, category, message)

    def ingest_central_status(self, data: dict, now: float | None = None) -> None:
        ts = self.now() if now is None else now
        with self.lock:
            self.central = dict(data)
            self.central["psr_decoded"] = decode_fdcan_psr(data.get("psr"))
            self.central_at = ts
            self._maybe_sample_history_locked(ts)

    def ingest_battery(self, data: dict, now: float | None = None) -> None:
        ts = self.now() if now is None else now
        with self.lock:
            self.battery = dict(data)
            self.battery_at = ts
            pct = data.get("led_voltage_pct")
            if pct is not None:
                self.battery_last_pct = pct
            for port in data.get("battery") or []:
                if port.get("valid") and port.get("port"):
                    self.battery_last_ports[port["port"]] = port.copy()
            self._maybe_sample_history_locked(ts)

    def ingest_can_frame(self, arb_id: int, data: bytes, is_fd: bool = False,
                         now: float | None = None, rx_ms: int | None = None) -> None:
        ts = self.now() if now is None else now
        with self.lock:
            self.central_rx_rate.mark(ts)

            # Drive STATE (0x2B1..0x2B3)
            if 0x2B1 <= arb_id <= 0x2B3 and len(data) == 64:
                uid = arb_id - 0x2B0
                decoded = decode_drive_state(data)
                if decoded:
                    u = self.units[uid]
                    last_seq = u["last_state_seq"]
                    if last_seq is not None and u["state"] and u["state"]["node_boot"] == decoded["node_boot"]:
                        diff = (decoded["seq"] - last_seq) & 0xFFFFFFFF
                        if 1 < diff < 0x80000000:
                            u["state_gaps"] += diff - 1
                    u["last_state_seq"] = decoded["seq"]
                    u["state"] = decoded
                    u["state_at"] = ts
                    u["state_rate"].mark(ts)
                self._maybe_sample_history_locked(ts)
                return

            # Drive DIAG (0x2D1..0x2D3)
            if 0x2D1 <= arb_id <= 0x2D3 and len(data) == 64:
                uid = arb_id - 0x2D0
                decoded = decode_drive_diag(data)
                if decoded:
                    u = self.units[uid]
                    u["diag"] = decoded
                    u["diag_at"] = ts
                    u["diag_rate"].mark(ts)
                    for key in ("m1_current_a", "m2_current_a"):
                        val = decoded.get(key)
                        if val is not None and abs(val) > u["peak_current_a"]:
                            u["peak_current_a"] = round(abs(val), 2)
                self._maybe_sample_history_locked(ts)
                return

            # Drive CAN HEALTH (0x2E1..0x2E3)
            if 0x2E1 <= arb_id <= 0x2E3 and len(data) == 8:
                uid = arb_id - 0x2E0
                decoded = decode_drive_health(data)
                if decoded:
                    u = self.units[uid]
                    u["health"] = decoded
                    u["health_at"] = ts
                return

            # Drive HELLO (0x681..0x683)
            if 0x681 <= arb_id <= 0x683 and len(data) >= 8:
                uid = arb_id - 0x680
                self.units[uid]["hello"] = data.hex()
                return

            # ODOM Classic CAN (0x304..0x364, 0x6C4)
            if not is_fd and (arb_id in (0x304, 0x314, 0x324, 0x344, 0x354, 0x364, 0x6C4)):
                odom_ts = (rx_ms / 1000.0) if rx_ms is not None else ts
                rec = self.odom_decoder.feed(arb_id, data, odom_ts)
                if rec is not None:
                    self.odom_latest[rec["id"]] = rec
                    if rec["id"] == "0x304":
                        self.odom_pose_at = ts
                        self.odom_rate.mark(ts)
                self._maybe_sample_history_locked(ts)

    def ingest_monitor_v1_snapshot(self, snap: dict, now=None, *, partial=False):
        now = self.now() if now is None else now
        snap = finite(snap)
        if "drive" in snap and "wheels" not in snap:
            snap["wheels"] = drive_slots(snap["drive"] or {})
        diagnostics = snap.get("diagnostics") or {}
        fields = {}
        if diagnostics.get("fresh", True):
            for item in diagnostics.get("status", []):
                if item.get("name") == "Central":
                    fields.update({k: diagnostic_value(k, v) for k, v in item["values"].items()})
        with self.lock:
            if "central" not in snap and "op_state" in fields and (not partial or not self.central):
                snap["central"] = {"fresh": True, "age_ms": diagnostics.get("age_ms")}
            if not partial or "diagnostics" in snap:
                if partial:
                    fields.update({k: self.v3[k] for k in ("upper", "upper_dm") if k in self.v3})
                self.v3 = fields
                self.diag_at = now - (diagnostics.get("age_ms") or 0) / 1000
            self._apply_v3(snap, now)

    def _apply_v3(self, snap, now):
        # API snapshots include explicit invalid slots. USB packets update only their own slot.
        def stamp(key, data):
            self.upstream[key] = data.get("fresh", True)
            if not self.upstream[key] and data.get("age_ms") is None:
                return None
            return now - (data.get("age_ms") or 0) / 1000

        if self.mode != "demo":
            self.protocol = "v3"
        f = self.v3
        if "central" in snap:
            c = snap["central"] or {}
            self.central_at = stamp("central", c)
            if self.upstream["central"]:
                self.central_rx_rate.mark(now)
            self.central = {k: v for k, v in c.items() if k not in ("fresh", "age_ms")}
        self.flight.observe(snap, self._current_v3_fields(now), now, replaying=self.playhead is not None)
        for uid, w in enumerate(snap.get("wheels", [])[:3], 1):
            u = self.units[uid]
            ts = stamp(uid, w)
            a = w.get("m1_current_a", w.get("current_a_a"))
            b = w.get("m2_current_a", w.get("current_b_a"))
            total = w.get("motor_current_a")
            if total is None and a is not None and b is not None:
                total = abs(a) + abs(b)
            code = w.get("fault_code") or 0
            fault = V3_DRIVE_FAULT_CODES.get(code, f"ERR_BIT_{code}") if code else None
            state = w.get("unit_state") or 0
            u.update(
                state_at=ts,
                diag_at=ts,
                state={
                    "steer_deg": scaled(w.get("steer_rad"), 180 / math.pi),
                    "wheel_rpm": scaled(w.get("wheel_rad_s"), 30 / math.pi),
                    "status_list": decode_flags(state, V3_DRIVE_STATE_BITS),
                    "error_flags": 0,
                    "error_list": [fault] if fault else [],
                    "unit_state": w.get("unit_state"),
                    "fault_code": code,
                    "fault_name": fault,
                },
                diag={
                    "m1_current_a": a,
                    "m2_current_a": b,
                    "total_current_a": total,
                    "temp_c": None,
                    "bus_voltage_v": None,
                    "period_us": None,
                },
                health={
                    "central_tec": w.get("can_tec") or 0,
                    "central_rec": w.get("can_rec") or 0,
                    "c620_tec": None,
                    "c620_rec": None,
                    "central_busoff": False,
                    "c620_busoff": False,
                },
            )
            if self.upstream[uid]:
                u["state_rate"].mark(now)
                u["diag_rate"].mark(now)
                u["peak_current_a"] = max(u["peak_current_a"], abs(total or 0))
        if "odom" in snap or "chassis" in snap:
            o = snap.get("odom") or snap.get("chassis") or {}
            self.odom_pose_at = stamp("odom", o)
            if self.upstream["odom"]:
                self.odom_rate.mark(now)
            self.odom_latest["0x304"] = {
                "value": dict(
                    o,
                    x_mm=scaled(o.get("x_m"), 1000),
                    y_mm=scaled(o.get("y_m"), 1000),
                    yaw_deg=scaled(o.get("yaw_rad"), 180 / math.pi),
                    yaw_degps=scaled(o.get("omega_rad_s"), 180 / math.pi),
                )
            }
        for key in ("upper", "upper_dm"):
            if key in snap:
                f[key] = snap[key]
                self.upstream[key + "_at"] = stamp(key, snap[key] or {})
        if "power" in snap or "battery" in snap:
            p = snap.get("power") or snap.get("battery") or {}
            ts = stamp("battery", p)
            f.update({k: p[k] for k in ("usb_drops", "can_drops", "builds", "load_percent") if k in p})
            ports = []
            for name, v, i in (
                ("J511", p.get("battery_v", p.get("voltage_v")), p.get("battery_a", p.get("current_a"))),
                ("J512", p.get("aux_v"), p.get("aux_a")),
            ):
                valid = v is not None and v > 0
                ports.append(
                    {
                        "port": name,
                        "valid": valid,
                        "status": "OK" if valid else "INVALID",
                        "voltage_mv": math.floor(v * 1000 + 0.5) if valid else None,
                        "current_ma": round(i * 1000) if i is not None else None,
                    }
                )
            mv = min((p["voltage_mv"] for p in ports if p["valid"]), default=None)
            warning = (
                None if mv is None else "critical" if mv <= 21000 else "low" if mv <= 21600 else "normal"
            )
            pct = None if mv is None else min(100, max(0, (mv - 20000) // 52))
            data = {"battery": ports, "led_voltage_pct": pct, "voltage_warning": warning}
            if self.upstream["battery"]:
                us = p.get("central_time_us")
                self.flight.battery(mv, us // 1000 if us is not None else round(ts * 1000))
                self.ingest_battery(data, ts)
            else:
                self.battery, self.battery_at = data, ts
        self._maybe_sample_history_locked(now)

    def ingest_v3_packet(
        self,
        kind: int,
        values: tuple,
        *,
        rx_time: float | None = None,
        decoder_drops: int = 0,
        sync_us: float | None = None,
    ):
        now = self.now() if rx_time is None else rx_time
        with self.lock:
            f = self.v3
            f.update(drops=decoder_drops, sync_us=finite(sync_us))
            snap = {}
            if kind == link.HELLO:
                if (f.get("build_id"), f.get("boot_id")) != (values[1], values[3]):
                    self.latest_us = 0
                    self.extra.control = None
                    self.link_fields = {}
                _, f["build_id"], _, f["boot_id"], f["control_epoch"] = values
            else:
                us, *v = values
                self.extra.observe(kind, us, *v)
                if kind == link.STATE_FAST:
                    snap["central"] = {
                        "central_time_us": us,
                        "op_state": v[6],
                        "op_reason": v[7],
                        "motor_en": v[8],
                        "degraded_flags": v[9],
                        "applied_chunk_seq": v[10],
                    }
                    snap["odom"] = dict(zip(["x_m", "y_m", "yaw_rad", "vx_mps", "vy_mps", "omega_rad_s"], v))
                elif kind == link.DRIVE_STATE:
                    snap["drive"] = {"central_time_us": us}
                    snap["wheels"] = [
                        {
                            "steer_rad": math.radians(v[i]),
                            "wheel_rad_s": v[i + 3] * math.pi / 30,
                            "m1_current_a": v[6 + i * 2] / 1000,
                            "m2_current_a": v[7 + i * 2] / 1000,
                            "unit_state": v[12 + i],
                            "fault_code": v[15 + i],
                            "can_tec": v[18 + i],
                            "can_rec": v[21 + i],
                        }
                        for i in range(3)
                    ]
                elif kind == link.POWER_DIAG:
                    snap["power"] = {
                        "central_time_us": us,
                        "battery_v": v[0],
                        "aux_v": v[1],
                        "battery_a": v[2],
                        "aux_a": v[3],
                        "usb_drops": v[4],
                        "can_drops": v[5],
                        "builds": v[6:12],
                        "load_percent": v[12:],
                    }
                elif kind == link.UPPER_STATE:
                    snap["upper"] = {
                        "z_m": v[0] / 1000,
                        "r_m": v[1] / 1000,
                        "theta_rad": math.radians(v[2]),
                        "limit_flags": v[3],
                        "gripper_state": v[4],
                        "homed": (v[5] & 127) == 2,
                        "guard_active": bool(v[5] & 128),
                        "z_mm": v[0],
                        "r_mm": v[1],
                        "theta_deg": v[2],
                    }
                elif kind == link.IMU_ODOM_RAW:
                    f["imu_raw"] = v[:-1]
                    if v[-1] & 5 == 5:
                        snap["sysid"] = {"t_central_us": us, "j4_m_s": v[0], "j5_m_s": v[1], "j6_m_s": v[2]}
                elif kind == link.ODOM_RECOVERY:
                    f["odom_recovery"] = values
                elif kind == link.ROTATION_STATUS:
                    f["rotation_status"] = values
                # A buffered fault report can predate the latest live sample.
                self.latest_us = max(self.latest_us, us)
                self.link_fields = self.extra.fields(self.latest_us, None)
            self._apply_v3(finite(snap), now)

    def ingest_jsonl_record(self, obj: dict, now: float | None = None) -> None:
        """Accept records from Central V2 JSON, canable_rc logs, or teensy_monitor logs."""
        if not isinstance(obj, dict):
            return
        ts = self.now() if now is None else now

        snap = normalize(obj)
        if snap:
            return self.ingest_monitor_v1_snapshot(snap, ts, partial=obj.get("source")!="dsd_ros2")

        # Direct Central V2 status
        if obj.get("monitor") == 2:
            self.ingest_central_status(obj, now=ts)
            return

        # Direct Central V2 battery
        if obj.get("battery_v") == 1:
            self.ingest_battery(obj, now=ts)
            return

        # Central V2 frame JSON line: {"port":"J301","id":...,"data":"...","fd":1}
        if "id" in obj and "data" in obj and isinstance(obj["data"], str):
            arb_id = int(obj["id"], 16) if isinstance(obj["id"], str) else int(obj["id"])
            try:
                raw = bytes.fromhex(obj["data"])
            except ValueError:
                return
            self.ingest_can_frame(arb_id, raw, is_fd=bool(obj.get("fd", len(raw) > 8)),
                                  now=ts, rx_ms=obj.get("rx_ms"))
            return

        # canable_rc / runlog format: {"rx": {"id": ..., "data": ...}} or {"odom_rec": {...}}
        if "rx" in obj and isinstance(obj["rx"], dict):
            rx = obj["rx"]
            if "id" in rx and "data" in rx:
                self.ingest_jsonl_record(rx, now=ts)
                return
            # teensy_monitor format: {"host_s": ..., "rx": {"type": "drive_state", ...}}
            rtype = rx.get("type")
            if rtype == "drive_state" and rx.get("unit_id") in (1, 2, 3):
                uid = rx["unit_id"]
                with self.lock:
                    u = self.units[uid]
                    u["state"] = {
                        "seq": rx.get("sequence"),
                        "applied_seq": rx.get("applied_sequence"),
                        "steer_deg": None if rx.get("steer_rad") is None else round(math.degrees(rx["steer_rad"]), 2),
                        "wheel_rpm": None if rx.get("wheel_rad_s") is None else round(rx["wheel_rad_s"] * 60 / (2 * math.pi), 1),
                        "m1_rpm": None,
                        "m2_rpm": None,
                        "status_flags": 0,
                        "status_list": ["FRESH"] if rx.get("fresh") else [],
                        "error_flags": 0,
                        "error_list": [],
                        "node_boot": rx.get("boot", ""),
                    }
                    u["state_at"] = ts
                    u["state_rate"].mark(ts)
                return
            if rtype == "odom_state":
                with self.lock:
                    self.odom_latest["0x304"] = {
                        "id": "0x304",
                        "sequence": rx.get("sequence"),
                        "value": {
                            "x_mm": None, "y_mm": None, "yaw_deg": None,
                            "vx_mps": rx.get("vx_mps"),
                            "vy_mps": rx.get("vy_mps"),
                            "yaw_degps": None if rx.get("omega_rad_s") is None else round(math.degrees(rx["omega_rad_s"]), 2),
                        },
                    }
                    self.odom_pose_at = ts
                    self.odom_rate.mark(ts)
                return

        if "odom_rec" in obj and isinstance(obj["odom_rec"], dict):
            rec = obj["odom_rec"]
            with self.lock:
                if "id" in rec:
                    self.odom_latest[rec["id"]] = rec
                    if rec["id"] == "0x304":
                        self.odom_pose_at = ts
                        self.odom_rate.mark(ts)
            return

    def _maybe_sample_history_locked(self, now: float) -> None:
        if now - self._last_hist_at < 0.5:
            return
        self._last_hist_at = now
        batt_ports = self.battery.get("battery") or []
        v1 = v2 = i1 = i2 = None
        if len(batt_ports) >= 1 and batt_ports[0].get("valid"):
            v1 = round(batt_ports[0]["voltage_mv"] / 1000.0, 2)
            i1 = None if batt_ports[0]["current_ma"] is None else round(batt_ports[0]["current_ma"]/1000,2)
        if len(batt_ports) >= 2 and batt_ports[1].get("valid"):
            v2 = round(batt_ports[1]["voltage_mv"] / 1000.0, 2)
            i2 = None if batt_ports[1]["current_ma"] is None else round(batt_ports[1]["current_ma"]/1000,2)

        u_cur = {}
        for uid in (1, 2, 3):
            diag = self.units[uid]["diag"]
            if diag and self.units[uid]["diag_at"] and now - self.units[uid]["diag_at"] < 1.0:
                c1 = abs(diag["m1_current_a"] or 0.0)
                c2 = abs(diag["m2_current_a"] or 0.0)
                u_cur[f"u{uid}_a"] = diag.get("total_current_a",round(c1 + c2, 2))
            else:
                u_cur[f"u{uid}_a"] = None

        self.history.append({
            "t": round(now - self.started_at, 1),
            "v1": v1,
            "v2": v2,
            "i1": i1,
            "i2": i2,
            "can_hz": self.central_rx_rate.hz(now),
            **u_cur,
        })

    def reset_peaks(self) -> None:
        with self.lock:
            for u in self.units.values():
                u["peak_current_a"] = 0.0
                u["state_gaps"] = 0
            self._record_event_locked("info", "USER", "ピーク電流・欠落カウンタをリセット")

    def _drive_freshness(self, uid, now):
        u = self.units[uid]
        valid = self.upstream.get(uid, True)
        s_age = None if u["state_at"] is None else round((now - u["state_at"]) * 1000)
        d_age = None if u["diag_at"] is None else round((now - u["diag_at"]) * 1000)
        s_fresh = valid and s_age is not None and s_age < DRIVE_STALE_S * 1000
        d_fresh = valid and d_age is not None and d_age < (250 if self.protocol == "v3" else 1000)
        return s_age, s_fresh, d_age, d_fresh

    def drive_trace_sample(self, now):
        """Compact overview from the private indexing store. Same validity as the table."""
        sample = [now]
        for uid in (1, 2, 3):
            unit = self.units[uid]
            _, state_ok, _, diag_ok = self._drive_freshness(uid, now)
            st = (unit["state"] or {}) if state_ok else {}
            current = drive_current(unit["diag"] or {}) if diag_ok else None
            values = (st.get("steer_deg"), st.get("wheel_rpm"), current)
            sample.append([
                round(x, 4) if type(x) in (int, float) and math.isfinite(x) else None
                for x in values
            ])
        return sample

    def snapshot(self, *, indexing=False) -> dict:
        with self.lock:
            now = self.now()
            alerts: list[dict] = []  # {"level": "fault"|"warn", "code": str, "text": str}

            # Central status
            live_v3 = self.protocol=="v3"
            c_age = None if self.central_at is None else round((now - self.central_at) * 1000)
            c_fresh = self.upstream.get('central',True) and c_age is not None and c_age < (250 if live_v3 else CENTRAL_STALE_S * 1000)
            psr_dec = self.central.get("psr_decoded") or decode_fdcan_psr(None)
            central_out = {
                "fresh": c_fresh,
                "age_ms": c_age,
                "port": self.central.get("port"),
                "can_ready": bool(self.central.get("can_ready")) if self.central else None,
                "motor_en": self.central.get("motor_en"),
                "estop_n": self.central.get("estop_n"),
                "usb_fault_n": self.central.get("usb_fault_n"),
                "psr": psr_dec,
                "frames": self.central.get("frames", 0),
                "usb_frames": self.central.get("usb_frames", 0),
                "dropped": self.central.get("dropped", 0),
                "overrun_events": self.central.get("overrun_events", 0),
                "led_fresh": self.central.get("led_fresh"),
                "led_display": self.central.get("led_display"),
                "rx_hz": self.central_rx_rate.hz(now),
            }
            if c_fresh:
                if central_out["estop_n"] == 1:
                    alerts.append({"level": "fault", "code": "ESTOP", "text": "非常停止 (ESTOP) 作動中"})
                if central_out["usb_fault_n"] == 0:
                    alerts.append({"level": "warn", "code": "USB_FAULT", "text": "中央USB電源保護 (usb_fault_n=0)"})
                if psr_dec["bo"]:
                    alerts.append({"level": "fault", "code": "CENTRAL_BUS_OFF", "text": "中央CAN BUS-OFF"})
                elif psr_dec["ep"]:
                    alerts.append({"level": "warn", "code": "CENTRAL_CAN_EP", "text": "中央CAN Error Passive"})
                if (central_out["dropped"] or 0) > 0 or (central_out["overrun_events"] or 0) > 0:
                    alerts.append({"level": "warn", "code": "CENTRAL_DROP",
                                   "text": f"中央CANドロップ/Overrun ({central_out['dropped']}/{central_out['overrun_events']})"})

            # Battery status
            b_age = None if self.battery_at is None else round((now - self.battery_at) * 1000)
            b_fresh = self.upstream.get('battery',True) and b_age is not None and b_age < (1000 if live_v3 else BATTERY_STALE_S * 1000)
            batt_ports_out = []
            latest_ports = {p.get("port"): p for p in self.battery.get("battery") or []}
            for name in sorted(self.battery_last_ports.keys() | latest_ports.keys(), key=str):
                p = latest_ports.get(name, {"port": name})
                v_mv = p.get("voltage_mv")
                i_ma = p.get("current_ma")
                v_v = None if v_mv is None else round(v_mv / 1000.0, 2)
                i_a = None if i_ma is None else round(i_ma / 1000.0, 2)
                w_w = None if (v_v is None or i_a is None) else round(v_v * i_a, 1)
                last_valid = self.battery_last_ports.get(name)
                held = None
                if last_valid and (not b_fresh or not p.get("valid")):
                    mv, ma = last_valid.get("voltage_mv"), last_valid.get("current_ma")
                    held = {
                        "voltage_v": None if mv is None else round(mv / 1000, 2),
                        "current_a": None if ma is None else round(ma / 1000, 2),
                        "power_w": None if mv is None or ma is None else round(mv * ma / 1e6, 1),
                    }
                batt_ports_out.append({
                    "port": p.get("port"),
                    "address": p.get("address"),
                    "valid": bool(p.get("valid")),
                    "status": p.get("status", "UNKNOWN"),
                    "age_ms": b_age if live_v3 else p.get("age_ms"),
                    "samples": p.get("samples", 0),
                    "errors": p.get("errors", 0),
                    "voltage_v": v_v,
                    "current_a": i_a,
                    "power_w": w_w,
                    "held": held,
                })
            vwarn = self.battery.get("voltage_warning")
            if b_fresh:
                if vwarn == "critical":
                    alerts.append({"level": "fault", "code": "BATT_CRITICAL", "text": "バッテリー電圧 CRITICAL"})
                elif vwarn == "low":
                    alerts.append({"level": "warn", "code": "BATT_LOW", "text": "バッテリー電圧 LOW"})
            battery_out = {
                "fresh": b_fresh,
                "age_ms": b_age,
                "led_voltage_pct": self.battery.get("led_voltage_pct"),
                "last_valid_pct": self.battery_last_pct,
                "voltage_warning": vwarn,
                "ports": batt_ports_out,
            }

            # Drive units
            units_out = []
            any_unit_seen = False
            for uid in (1, 2, 3):
                u = self.units[uid]
                s_age, s_fresh, d_age, d_fresh = self._drive_freshness(uid, now)
                if u["state_at"] is not None:
                    any_unit_seen = True

                st = u["state"]
                dg = u["diag"]
                hl = u["health"]

                u_level = "idle"
                if u["state_at"] is not None:
                    if not s_fresh:
                        u_level = "stale"
                        alerts.append({"level": "warn", "code": f"U{uid}_STALE", "text": f"ID{uid} STATE途絶 ({s_age}ms)"})
                    elif st and st["error_flags"]:
                        u_level = "fault"
                        errs = ", ".join(st["error_list"]) or hex(st["error_flags"])
                        alerts.append({"level": "fault", "code": f"U{uid}_ERR", "text": f"ID{uid} エラー: {errs}"})
                    elif hl and (hl["central_busoff"] or hl["c620_busoff"]):
                        u_level = "fault"
                        alerts.append({"level": "fault", "code": f"U{uid}_BUSOFF", "text": f"ID{uid} CAN Bus-Off"})
                    elif dg and dg.get("temp_c") is not None and dg["temp_c"] >= 75:
                        u_level = "fault"
                        alerts.append({"level": "fault", "code": f"U{uid}_HOT", "text": f"ID{uid} 過熱 {dg['temp_c']}°C"})
                    elif dg and dg.get("temp_c") is not None and dg["temp_c"] >= 60:
                        u_level = "warn"
                        alerts.append({"level": "warn", "code": f"U{uid}_WARM", "text": f"ID{uid} 高温注意 {dg['temp_c']}°C"})
                    elif not live_v3 and hl and (hl["central_tec"] >= 96 or hl["c620_tec"] >= 96):
                        u_level = "warn"
                        alerts.append({"level": "warn", "code": f"U{uid}_TEC", "text": f"ID{uid} CANエラー増加 (TEC {hl['central_tec']}/{hl['c620_tec']})"})
                    else:
                        u_level = "ok"

                units_out.append({
                    "unit_id": uid,
                    "level": u_level,
                    "state_fresh": s_fresh,
                    "state_age_ms": s_age,
                    "state_hz": u["state_rate"].hz(now),
                    "state_gaps": u["state_gaps"],
                    "diag_fresh": d_fresh,
                    "diag_age_ms": d_age,
                    "diag_hz": u["diag_rate"].hz(now),
                    "peak_current_a": u["peak_current_a"],
                    "state": st,
                    "diag": dg,
                    "health": hl,
                })

            # ODOM
            o_age = None if self.odom_pose_at is None else round((now - self.odom_pose_at) * 1000)
            o_fresh = self.upstream.get('odom',True) and o_age is not None and o_age < (250 if live_v3 else ODOM_STALE_S * 1000)
            odom_sum = self.odom_decoder.summary()
            pose_rec = self.odom_latest.get("0x304")
            imu_rec = self.odom_latest.get("0x314")
            health_rec = self.odom_latest.get("0x324")
            counts_rec = self.odom_latest.get("0x344")
            qual_rec = self.odom_latest.get("0x354")

            if self.odom_pose_at is not None and not o_fresh:
                alerts.append({"level": "warn", "code": "ODOM_STALE", "text": f"F405 ODOM途絶 ({o_age}ms)"})
            if health_rec and health_rec["value"].get("errors"):
                alerts.append({"level": "fault", "code": "ODOM_ERR",
                               "text": f"F405 ODOM異常 (err=0x{health_rec['value']['errors']:x})"})

            odom_out = {
                "fresh": o_fresh,
                "age_ms": o_age,
                "hz": self.odom_rate.hz(now),
                "ident": odom_sum.get("ident"),
                "samples": odom_sum.get("samples", {}),
                "gaps": odom_sum.get("sequence_gaps", {}),
                "errors": odom_sum.get("errors", {}),
                "pose": pose_rec["value"] if pose_rec else None,
                "imu": imu_rec["value"] if imu_rec else None,
                "health": health_rec["value"] if health_rec else None,
                "counts": counts_rec["value"] if counts_rec else None,
                "quality": qual_rec["value"] if qual_rec else None,
            }

            if self.protocol in ("v3","demo"):
                self._decorate_v3(central_out,units_out,odom_out,alerts,now)

            # Sync alert transitions into event log
            current_codes = {a["code"] for a in alerts}
            for a in alerts:
                if a["code"] not in self._active_alerts:
                    self._record_event_locked("error" if a["level"] == "fault" else "warn", a["code"], a["text"])
            for resolved in sorted(self._active_alerts - current_codes):
                self._record_event_locked("info", resolved, f"復帰/解消: {resolved}")
            self._active_alerts = current_codes

            # Overall health
            if any(a["level"] == "fault" for a in alerts):
                overall = "FAULT"
            elif any(a["level"] == "warn" for a in alerts):
                overall = "WARN"
            elif c_fresh or b_fresh or any_unit_seen or o_fresh:
                overall = "HEALTHY"
            else:
                overall = "IDLE"

            flight = self.flight.view(now, central_out, indexing=indexing, replaying=self.playhead is not None)
            if self.protocol == "v2" and odom_out.get("pose"):
                p = odom_out["pose"]
                x, y, yaw = [p.get(k) for k in ("x_mm", "y_mm", "yaw_deg")]
                if all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, y, yaw)):
                    flight["poses"]["raw_pose"] = {
                        "fresh": o_fresh,
                        "age_ms": o_age,
                        "pose": [x / 1000, y / 1000, math.radians(yaw)],
                    }
            return {
                "flight": flight,
                "diagnosis": diagnose(central_out, units_out, flight),
                "replay": self.replay,
                "protocol": self.protocol,
                "app": "dsd-health-monitor",
                "version": 1,
                "overall": overall,
                "mode": self.mode,
                "connection_state": self.connection_state,
                "source_label": self.source_label,
                "connection_detail": self.connection_detail,
                "uptime_s": round(now - self.started_at, 1),
                "alerts": alerts,
                "central": central_out,
                "battery": battery_out,
                "units": units_out,
                "odom": odom_out,
                "history": list(self.history),
                "events": list(self.events)[:40],
            }

    def mobile_v1_snapshot(self) -> dict:
        """Return a Pixel app (/api/v1/state) compatible payload with health extensions."""
        snap = finite(self.snapshot())
        wheels = []
        for u in snap["units"]:
            st = u["state"] or {}
            dg = u["diag"] or {}
            hl = u["health"] or {}
            fresh = bool(u["state_fresh"])
            steer_deg = st.get("steer_deg")
            wheel_rpm = st.get("wheel_rpm")
            wheels.append({
                "unit": u["unit_id"],
                "fresh": fresh,
                "age_ms": u["state_age_ms"],
                "steer_rad": None if (not fresh or steer_deg is None) else round(math.radians(steer_deg), 5),
                "wheel_rad_s": None if (not fresh or wheel_rpm is None) else round(wheel_rpm * math.pi / 30.0, 5),
                "level": u["level"],
                "hz": u["state_hz"],
                "gaps": u["state_gaps"],
                "total_current_a": u.get("total_current_a") if u["diag_fresh"] else None,
                "fault_code":u.get("fault_code"),
                "fault_name":u.get("fault_name"),
                "m1_current_a": dg.get("m1_current_a") if u["diag_fresh"] else None,
                "m2_current_a": dg.get("m2_current_a") if u["diag_fresh"] else None,
                "peak_current_a": u["peak_current_a"],
                "bus_voltage_v": dg.get("bus_voltage_v") if u["diag_fresh"] else None,
                "temp_c": dg.get("temp_c") if u["diag_fresh"] else None,
                "errors": st.get("error_list") or [],
                "status_list": st.get("status_list") or [],
                "central_tec": hl.get("central_tec"),
                "central_rec": hl.get("central_rec"),
                "c620_tec": hl.get("c620_tec"),
                "c620_rec": hl.get("c620_rec"),
                "busoff": bool(hl.get("central_busoff") or hl.get("c620_busoff")) if hl else False,
            })

        o = snap["odom"]
        pose = o["pose"] or {}
        o_fresh = bool(o["fresh"])
        yaw_dps = pose.get("yaw_degps")
        chassis = {
            "fresh": o_fresh,
            "age_ms": o["age_ms"],
            "vx_mps": pose.get("vx_mps") if o_fresh else None,
            "vy_mps": pose.get("vy_mps") if o_fresh else None,
            "omega_rad_s": None if (not o_fresh or yaw_dps is None) else round(math.radians(yaw_dps), 5),
        }

        b = snap["battery"]
        valid_ports = [p for p in b["ports"] if p["valid"] and p["voltage_v"] is not None]
        if b["fresh"] and valid_ports:
            min_v = min(p["voltage_v"] for p in valid_ports)
            tot_i = round(sum(p["current_a"] or 0.0 for p in valid_ports), 2)
            tot_w = round(sum(p["power_w"] or 0.0 for p in valid_ports), 1)
            battery = {
                "supported": True,
                "fresh": True,
                "age_ms": b["age_ms"],
                "voltage_v": min_v,
                "current_a": tot_i,
                "power_w": tot_w,
                "soc_pct": b["led_voltage_pct"],
                "warning": b["voltage_warning"],
                "ports": b["ports"],
            }
        else:
            battery = {
                "supported": True,
                "fresh": False,
                "age_ms": b["age_ms"],
                "voltage_v": None,
                "current_a": None,
                "power_w": None,
                "soc_pct": b["led_voltage_pct"],
                "warning": b["voltage_warning"],
                "ports": b["ports"],
            }

        c = snap["central"]
        odom_gaps = sum((o["gaps"] or {}).values())
        odom_errs = (
            sum((o["errors"] or {}).values())
            + (o.get("odom_tx_drops") or 0)
            + (c.get("can1_rx_loss_events") or 0)
        )
        if snap["connection_state"] == "error":
            status = "source_error"
        elif not any(w["age_ms"] is not None for w in wheels) and not c["fresh"]:
            status = "waiting"
        elif all(w["fresh"] for w in wheels) and (snap["protocol"]!="v3" or c["fresh"]):
            status = "streaming"
        else:
            status = "stale"

        mode = "replay" if snap["mode"] in ("log", "demo") else "monitor"
        return {
            "version": 1,
            "mode": mode,
            "central_boot": c.get("boot_id"),
            "source": f"{snap['source_label']} ({snap['mode']})",
            "status": status,
            "wheels": wheels,
            "chassis": chassis,
            "battery": battery,
            "health": {
                "overall": snap["overall"],
                "alerts": snap["alerts"],
                "central": {
                    **{k:c.get(k) for k in ("op_state","op_state_name","op_reason_name")},
                    "fresh": c["fresh"],
                    "age_ms": c["age_ms"],
                    "motor_en": c["motor_en"],
                    "estop_n": c["estop_n"],
                    "can_ready": c["can_ready"],
                    "usb_fault_n": c["usb_fault_n"],
                    "psr_state": c["psr"]["state"],
                    "lec": c["psr"]["lec"],
                    "dlec": c["psr"]["dlec"],
                    "rx_hz": c["rx_hz"],
                    "dropped": c["dropped"],
                    "overrun_events": c["overrun_events"],
                },
                "odom_health": {
                    "hz": o["hz"],
                    "gaps": odom_gaps,
                    "errors": odom_errs,
                },
                "events": snap["events"][:15],
            },
        }

    def _current_v3_fields(self, now):
        diag = self.v3
        # Do not pair an earlier ROS DiagnosticArray with a newer central session.
        if self.diag_at is not None and (
            now - self.diag_at >= 0.25
            or any(
                self.central.get(key) is not None and diag.get(key) not in (None, self.central[key])
                for key in ("boot_id", "control_epoch", "op_state")
            )
        ):
            diag = {key: self.v3.get(key) for key in ("upper", "upper_dm")}
        return {**self.link_fields, **diag, **self.central}

    def _decorate_v3(self, c, units, odom, alerts, now):
        def alert(code, text, level="warn"):
            if not any(a["code"] == code for a in alerts):
                alerts.append({"code": code, "text": text, "level": level})

        f = self._current_v3_fields(now)
        state = f.get("op_state")
        reason = f.get("op_reason")
        flags = f.get("degraded_flags") or 0
        bus = f.get("bus_off") or 0
        mask = f.get("peer_mask")
        build = f.get("build_id")
        peers = {key: f.get(key + "_tag") for key in ("drive1", "drive2", "drive3", "odom", "led")}
        led = {k[4:]: v for k, v in f.items() if k.startswith("led_")}
        for key in ("upper", "upper_dm"):
            if f.get(key):
                at = self.upstream.get(key + "_at")
                age = round((now - at) * 1000) if at is not None else None
                f[key] = dict(
                    f[key],
                    age_ms=age,
                    fresh=self.upstream.get(key, False)
                    and age is not None
                    and age < (150 if key == "upper_dm" else 100),
                )
        if not c["fresh"]:
            led["fresh"] = False
        c.update({k: v for k, v in f.items() if k not in ("psr", "psr_decoded", "fresh", "age_ms")})
        c.update(
            op_state=state,
            op_state_name=V3_OP_STATES.get(state, "UNKNOWN"),
            op_reason=reason,
            op_reason_name=V3_OP_REASONS.get(reason, "UNKNOWN"),
            degraded_flags=flags,
            degraded_list=decode_flags(flags, V3_DEGRADED_BITS),
            build_tag=f"{build:08x}" if isinstance(build, int) else None,
            peer_mask=mask,
            peers=peers,
            bus_off_mask=bus,
            led=led,
            estop_n=int(reason == 6 or f.get("estop_n")==1),
            usb_fault_n=int(c["fresh"]),
            can_ready=c["fresh"] and not bus,
            dropped=f.get("drops", c["dropped"]),
        )
        for key in [
            "boot_id",
            "control_epoch",
            "sync_us",
            "usb_drops",
            "can_drops",
            "can3_rx_loss_events",
            "can1_rx_loss_events",
            "upper",
            "upper_dm",
        ]:
            c.setdefault(key, None)
        c["psr"] = dict(
            c["psr"], bo=bool(bus), ew=bool(flags), state="BUS_OFF" if bus else "WARNING" if flags else "OK"
        )
        quality = f.get("quality") or 0
        odom.update(
            {k: v for k, v in f.items() if k.startswith("odom_") or k in ("min_us", "max_us", "imu_raw")}
        )
        odom.update(quality=f.get("quality"), quality_list=decode_flags(quality, V3_ODOM_QUALITY_BITS))
        if c["fresh"]:
            if state == 5:
                alert("CENTRAL_FAULT", c["op_reason_name"], "fault")
            if reason == 6:
                alert("ESTOP", "非常停止", "fault")
            if flags:
                alert("DEGRADED", ", ".join(c["degraded_list"]) or hex(flags), "fault" if flags & 0xC000 else "warn")
            if mask is not None and mask & 15 != 15:
                alert("PEER_MISSING", f"Peer mask {mask:#x}")
            if any(f.get(k) for k in ("can_drops", "can3_rx_loss_events", "can1_rx_loss_events")):
                alert("CAN_DROP", "CAN 受信欠落")
            if f.get("odom_tx_drops"):
                alert("ODOM_DROP", "ODOM TX 欠落")
        elif c["age_ms"] is not None:
            alert("CENTRAL_STALE", "中央データ途絶")
        for u in units:
            uid = u["unit_id"]
            name = f"drive{uid}"
            st = u["state"] or {}
            h = u["health"] or {}
            off = bool(bus & (1 << (uid - 1)))
            u.update(
                total_current_a=drive_current(u["diag"] or {}),
                fault_code=st.get("fault_code", 0),
                fault_name=st.get("fault_name"),
                tag=peers[name],
                mismatch=f.get(name + "_mismatch"),
                bus_off=off,
                state_gaps=f.get(name + "_sequence_gaps", u["state_gaps"]),
            )
            if h:
                u["health"] = dict(h, central_busoff=off)
            if not u["state_fresh"]:
                continue
            # V2_ESTOP is also sent for internal halts. Its latch is not a
            # measurement of the emergency contact. PREPARE clears old errors.
            if (st.get("unit_state") or 0) & 64 and c["fresh"] and state in (1, 2, 3, 4):
                alert(f"U{uid}_STOPPED", f"ID{uid} 停止保持")
            u["fault_history"] = bool(c["fresh"] and state == 0 and u["fault_code"])
            if u["fault_code"] and not u["fault_history"]:
                alert(f"U{uid}_FAULT", f"ID{uid} {u['fault_name']}", "fault")
                u["level"] = "fault"
            if off:
                alert(f"U{uid}_BUSOFF", f"ID{uid} BUS-OFF", "fault")
                u["level"] = "fault"
            if h.get("central_tec") or h.get("central_rec"):
                alert(f"U{uid}_CAN_ERR", f"ID{uid} CAN TEC/REC {h['central_tec']}/{h['central_rec']}")
                if u["level"] == "ok":
                    u["level"] = "warn"
