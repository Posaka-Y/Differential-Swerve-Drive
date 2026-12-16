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

from collections import deque
import math
from pathlib import Path
import struct
import sys
import threading
import time

_REPO_ROOT = Path(__file__).resolve().parents[2]
_ODOM_DIR = _REPO_ROOT / "tools" / "odom"
if str(_ODOM_DIR) not in sys.path:
    sys.path.insert(0, str(_ODOM_DIR))

from sensor_v2 import Decoder as OdomDecoder  # noqa: E402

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
        self.lock = threading.Lock()
        self.reset()

    def reset(self, mode: str = "idle", source_label: str = "未接続") -> None:
        with self.lock:
            self.mode = mode
            self.source_label = source_label
            self.connection_state = "idle"
            self.connection_detail = ""
            self.started_at = self.clock()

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
            "ts": time.strftime("%H:%M:%S"),
            "mono": round(self.clock() - self.started_at, 2),
            "level": level,
            "category": category,
            "message": message,
        })

    def record_event(self, level: str, category: str, message: str) -> None:
        with self.lock:
            self._record_event_locked(level, category, message)

    def ingest_central_status(self, data: dict, now: float | None = None) -> None:
        ts = self.clock() if now is None else now
        with self.lock:
            self.central = dict(data)
            self.central["psr_decoded"] = decode_fdcan_psr(data.get("psr"))
            self.central_at = ts
            self._maybe_sample_history_locked(ts)

    def ingest_battery(self, data: dict, now: float | None = None) -> None:
        ts = self.clock() if now is None else now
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
        ts = self.clock() if now is None else now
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

    def ingest_jsonl_record(self, obj: dict, now: float | None = None) -> None:
        """Accept records from Central V2 JSON, canable_rc logs, or teensy_monitor logs."""
        if not isinstance(obj, dict):
            return
        ts = self.clock() if now is None else now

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
            i1 = round(batt_ports[0]["current_ma"] / 1000.0, 2)
        if len(batt_ports) >= 2 and batt_ports[1].get("valid"):
            v2 = round(batt_ports[1]["voltage_mv"] / 1000.0, 2)
            i2 = round(batt_ports[1]["current_ma"] / 1000.0, 2)

        u_cur = {}
        for uid in (1, 2, 3):
            diag = self.units[uid]["diag"]
            if diag and self.units[uid]["diag_at"] and now - self.units[uid]["diag_at"] < 1.0:
                c1 = abs(diag["m1_current_a"] or 0.0)
                c2 = abs(diag["m2_current_a"] or 0.0)
                u_cur[f"u{uid}_a"] = round(c1 + c2, 2)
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

    def snapshot(self) -> dict:
        now = self.clock()
        with self.lock:
            alerts: list[dict] = []  # {"level": "fault"|"warn", "code": str, "text": str}

            # Central status
            c_age = None if self.central_at is None else round((now - self.central_at) * 1000)
            c_fresh = c_age is not None and c_age < CENTRAL_STALE_S * 1000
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
            b_fresh = b_age is not None and b_age < BATTERY_STALE_S * 1000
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
                    "age_ms": p.get("age_ms"),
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
                s_age = None if u["state_at"] is None else round((now - u["state_at"]) * 1000)
                s_fresh = s_age is not None and s_age < DRIVE_STALE_S * 1000
                d_age = None if u["diag_at"] is None else round((now - u["diag_at"]) * 1000)
                d_fresh = d_age is not None and d_age < 1000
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
                    elif hl and (hl["central_tec"] >= 96 or hl["c620_tec"] >= 96):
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
            o_fresh = o_age is not None and o_age < ODOM_STALE_S * 1000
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

            return {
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
        snap = self.snapshot()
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
        odom_errs = sum((o["errors"] or {}).values())
        if snap["connection_state"] == "error":
            status = "source_error"
        elif not any(w["age_ms"] is not None for w in wheels) and not c["fresh"]:
            status = "waiting"
        elif all(w["fresh"] for w in wheels):
            status = "streaming"
        else:
            status = "stale"

        mode = "replay" if snap["mode"] in ("log", "demo") else "monitor"
        return {
            "version": 1,
            "mode": mode,
            "source": f"{snap['source_label']} ({snap['mode']})",
            "status": status,
            "wheels": wheels,
            "chassis": chassis,
            "battery": battery,
            "health": {
                "overall": snap["overall"],
                "alerts": snap["alerts"],
                "central": {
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
