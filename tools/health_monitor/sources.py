"""Read-only Central V3 API and USB, V2 USB, JSONL replay and demo sources."""
from __future__ import annotations

import errno
import json
import math
import struct
import threading
import time
import zlib
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

from telemetry import (
    DIAG_STRUCT,
    STATE_STRUCT,
    HealthStore,
)

from tools.constants.robot_constants import CONSTANTS_HASH
from tools.health_monitor.observers import start_taps
from tools.health_monitor.replay import ReplaySource
from tools.link import dsd_link as link

V3_RX = {link.HELLO,link.STATE_FAST,link.DRIVE_STATE,link.IMU_ODOM_RAW,link.UPPER_STATE,
         link.CONTROL_DIAG,link.POWER_DIAG,link.LED_DIAG,link.PEER_DIAG,link.DRIVE_LINK_DIAG,link.ODOM_LINK_DIAG,
         link.ODOM_FAULT,link.ODOM_TX_FAULT,link.ODOM_RECOVERY,link.ROTATION_STATUS}
API_URL = "http://127.0.0.1:8780"
REPO_ROOT = Path(__file__).resolve().parents[2]
ODOM_BIN = struct.Struct("<BIHB8s")
DRIVE_BIN = struct.Struct("<BIHB")


def discover_serial_ports() -> list[dict]:
    """Find candidate Central V2 / Teensy USB CDC ports without touching unrelated devices."""
    found: list[dict] = []
    if Path("/dev/dsd-central").exists():
        found.append(
            {"path": "/dev/dsd-central", "name": "dsd-central", "priority": -2, "kind": "central_v3"}
        )
    by_id = Path("/dev/serial/by-id")
    if by_id.is_dir():
        for entry in sorted(by_id.iterdir()):
            name = entry.name
            low = name.lower()
            if any(skip in low for skip in ("stlink", "st-link", "lg_electronics", "usb_controls")):
                continue
            priority = -1 if "central_v3" in low else 0 if "central_v2" in low else 1 if ("teensy" in low or "stm32" in low) else 2
            found.append({
                "path": str(entry),
                "name": name,
                "priority": priority,
                "kind": "central_v3" if priority==-1 else "central_v2" if "central_v2" in low else "serial",
            })
    found.sort(key=lambda x: (x["priority"], x["name"]))
    return found


def discover_recent_logs(limit: int = 15, query: str = "") -> list[dict]:
    """Locate recent MCAP and JSONL test logs under .local/ for quick replay or live tail."""
    local_dir = REPO_ROOT / ".local"
    if not local_dir.is_dir():
        return []
    # A worktree can share the real .local directory, but a link *inside*
    # that directory must still not escape it.
    root = local_dir.resolve()
    query = query.strip().casefold()
    candidates: list[tuple[float, Path]] = []
    for path in local_dir.rglob("*"):
        if path.suffix not in (".jsonl", ".mcap") or query not in str(path.relative_to(local_dir)).casefold():
            continue
        if "lidar" in path.name.lower() and path.suffix == ".jsonl":
            continue
        try:
            if not path.resolve().is_relative_to(root) or not path.is_file():
                continue
            st = path.stat()
            if st.st_size == 0:
                continue
            candidates.append((st.st_mtime, path))
        except (OSError, RuntimeError):
            continue
    candidates.sort(key=lambda x: x[0], reverse=True)
    result = []
    for mtime, path in candidates[:limit]:
        rel = str(path.relative_to(REPO_ROOT))
        result.append({
            "path": str(path),
            "label": rel,
            "size_kb": round(path.stat().st_size / 1024.0, 1),
            "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)),
        })
    return result


def parse_central_v2_stream(buffer: bytearray):
    """Yield ('odom', tick_ms, id, payload) | ('drive', tick_ms, id, fd, payload) | ('json', obj)."""
    while buffer:
        lead = buffer[0]
        if lead == 0:
            if len(buffer) < ODOM_BIN.size:
                return
            _, tick, ident, length, payload = ODOM_BIN.unpack_from(buffer)
            del buffer[:ODOM_BIN.size]
            if length <= 8 and ident <= 0x7FF:
                yield ("odom", tick, ident, payload[:length])
        elif lead == 1:
            if len(buffer) < DRIVE_BIN.size:
                return
            _, tick, flags_id, length = DRIVE_BIN.unpack_from(buffer)
            if length > 64 or (flags_id & 0x7800):
                del buffer[:1]
                continue
            end = DRIVE_BIN.size + length
            if len(buffer) < end:
                return
            payload = bytes(buffer[DRIVE_BIN.size:end])
            del buffer[:end]
            yield ("drive", tick, flags_id & 0x7FF, True, payload)
        else:
            nl = buffer.find(b"\n")
            if nl < 0:
                if len(buffer) > 8192:
                    buffer.clear()
                return
            line = bytes(buffer[:nl]).strip()
            del buffer[:nl + 1]
            if not line or not line.startswith(b"{"):
                continue
            try:
                obj = json.loads(line.decode("utf-8", errors="ignore"))
                if isinstance(obj, dict):
                    yield ("json", obj)
            except ValueError:
                continue


class BaseSource:
    def __init__(self, store: HealthStore):
        self.store = store
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=1.5)

    def run(self) -> None:
        raise NotImplementedError


def find_active_test_log(max_age_s: float = 30.0, *, samples_only=False) -> Path | None:
    """Return the most recently modified non-lidar .jsonl updated within max_age_s."""
    local_dir = REPO_ROOT / ".local"
    if not local_dir.is_dir():
        return None
    now = time.time()
    best: tuple[float, Path] | None = None
    for path in local_dir.rglob("samples.jsonl" if samples_only else "*.jsonl"):
        if "lidar" in path.name.lower():
            continue
        try:
            st = path.stat()
        except OSError:
            continue
        if st.st_size == 0 or (now - st.st_mtime) > max_age_s:
            continue
        if best is None or st.st_mtime > best[0]:
            best = (st.st_mtime, path)
    return best[1] if best else None


class MonitorApiSource(BaseSource):
    def __init__(self, store, url=API_URL):
        super().__init__(store)
        self.url = url.rstrip("/").removesuffix("/api/v1/state")
        self.last_log = None

    def _latest_log(self):
        path = find_active_test_log(1.0, samples_only=True)
        if not path:
            return False
        stat = path.stat()
        marker = (path, stat.st_mtime_ns, stat.st_size)
        if self.last_log != marker:
            with path.open("rb") as stream:
                stream.seek(max(0, stat.st_size - 262144))
                lines = stream.read(262144).splitlines()
            for line in reversed(lines):
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if obj.get("source") == "dsd_ros2" and obj.get("version") == 1:
                    # A newly discovered file can already be older than a drive sample.
                    elapsed_ms = max(0, round((time.time() - stat.st_mtime) * 1000))
                    for slot in [
                        *obj.get("wheels", []),
                        *(
                            obj.get(k)
                            for k in ("central", "power", "battery", "odom", "chassis", "upper", "upper_dm")
                        ),
                    ]:
                        if slot and slot.get("fresh", True):
                            slot["age_ms"] = (slot.get("age_ms") or 0) + elapsed_ms
                    self.store.ingest_jsonl_record(obj)
                    self.last_log = marker
                    break
            else:
                return False
        self.store.set_connection("v3_api", "streaming", str(path), "API offline")
        return True

    def run(self):
        while not self.stop_event.is_set():
            start = time.monotonic()
            try:
                with urlopen(self.url + "/api/v1/state", timeout=0.8) as response:
                    snap = json.loads(response.read(1048576))
                if snap.get("source") != "dsd_ros2" or snap.get("version") != 1:
                    raise ValueError("expected dsd_ros2 v1")
                if self.stop_event.is_set():
                    return
                self.store.ingest_monitor_v1_snapshot(snap)
                self.store.set_connection("v3_api", snap.get("status", "streaming"), self.url)
                self.last_log = None
            except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError) as exc:
                if self.stop_event.is_set():
                    return
                try:
                    if self._latest_log():
                        continue
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    pass
                self.store.set_connection("v3_api", "waiting", self.url, str(exc))
            finally:
                self.stop_event.wait(max(0, 0.1 - (time.monotonic() - start)))


class CentralV3UsbSource(BaseSource):
    def __init__(self, store, port=None, prefer_monitor_api=True):
        super().__init__(store)
        self.port = port
        self.prefer_monitor_api = prefer_monitor_api

    def _fallback(self):
        source = MonitorApiSource(self.store)
        source.stop_event = self.stop_event
        source.run()

    def run(self):
        while not self.stop_event.is_set():
            if self.prefer_monitor_api:
                active = False
                try:
                    with urlopen(API_URL + "/healthz", timeout=0.8) as r:
                        active = json.load(r).get("ok")
                except (OSError, HTTPException, ValueError, AttributeError):
                    pass
                if active:
                    return self._fallback()
            port = self.port or next(
                (p["path"] for p in discover_serial_ports() if p["kind"] == "central_v3"), None
            )
            if not port:
                self.store.set_connection("v3_usb", "waiting", "Central V3")
            elif not self.stop_event.is_set():
                try:
                    import serial

                    with serial.Serial(port, 115200, timeout=0.005, write_timeout=0.2, exclusive=True) as usb:
                        self._read(usb, port)
                except (ImportError, OSError, ValueError) as exc:
                    if (
                        getattr(exc, "errno", None) in (errno.EBUSY, errno.EAGAIN, errno.EACCES)
                        or "exclusive" in str(exc).lower()
                    ):
                        return self._fallback()
                    self.store.set_connection("v3_usb", "error", port, str(exc))
            self.stop_event.wait(1)

    def _read(self, usb, port):
        decoder = link.Decoder()
        sync = link.TimeSyncEstimator()
        seq = 1
        usb.write(link.encode(link.HELLO, seq, link.LAYOUT[link.HELLO].pack(0, 0, CONSTANTS_HASH, 0, 0)))
        start = time.monotonic()
        next_sync = start
        ready = False
        while not self.stop_event.is_set():
            now = time.monotonic()
            if not ready and now - start > 2:
                raise ValueError("HELLO timeout")
            if ready and now >= next_sync:
                seq = (seq + 1) & 65535
                usb.write(link.encode(link.TIME_SYNC, seq, link.SYNC_REQ.pack(time.monotonic_ns())))
                next_sync = now + 1
            for packet in decoder.feed(usb.read(4096)):
                kind = packet.type
                if ready and kind == link.TIME_SYNC and len(packet.payload) == link.SYNC_RESP.size:
                    try:
                        sync.update(*link.SYNC_RESP.unpack(packet.payload), time.monotonic_ns())
                    except ValueError:
                        pass
                    continue
                layout = link.LAYOUT.get(kind)
                if kind not in V3_RX or not layout or len(packet.payload) != layout.size:
                    continue
                values = layout.unpack(packet.payload)
                if kind == link.HELLO:
                    role, _, digest, boot, _ = values
                    if role != 1 or not boot or digest != CONSTANTS_HASH:
                        raise ValueError("invalid Central V3 HELLO")
                    self.store.reset("v3_usb", port)
                    self.store.set_connection("v3_usb", "streaming", port)
                    ready = True
                if ready:
                    self.store.ingest_v3_packet(
                        kind, values, decoder_drops=decoder.drops, sync_us=sync.filtered_residual_us
                    )


class CentralV2UsbSource(BaseSource):
    """Read-only Central V2 USB CDC telemetry + INA228 battery poller.

    When another test runner exclusively holds the USB port, automatically tails
    the latest active test .jsonl log (if present) and returns to USB once free.
    """

    def __init__(self, store: HealthStore, port: str | None = None, sub_seq: int = 1,
                 auto_log_fallback: bool = True):
        super().__init__(store)
        self.port = port
        self.sub_seq = sub_seq
        self.auto_log_fallback = auto_log_fallback

    def _resolve_port(self) -> str | None:
        if self.port:
            return self.port if Path(self.port).exists() else None
        ports = [p for p in discover_serial_ports() if p["kind"]!="central_v3"]
        return ports[0]["path"] if ports else None

    def _tail_while_busy(self, serial_mod, port: str, short: str) -> None:
        """Tail active test log while USB is busy; return as soon as USB frees or stops."""
        active_log = find_active_test_log() if self.auto_log_fallback else None
        if not active_log:
            self.store.set_connection("usb", "busy", short,
                                      "テスト実行中などでUSB占有中 — アクティブログ待機中")
            self.stop_event.wait(2.0)
            return

        self.store.set_connection("log", "connected", active_log.name,
                                  "USB占有中のためライブログ自動追従")
        last_check = time.monotonic()
        try:
            with active_log.open("r", encoding="utf-8", errors="ignore") as f:
                f.seek(0, 2)
                size = f.tell()
                f.seek(max(0, size - 65536))
                if size > 65536:
                    f.readline()
                while not self.stop_event.is_set():
                    line = f.readline()
                    if line:
                        line = line.strip()
                        if line.startswith("{"):
                            try:
                                self.store.ingest_jsonl_record(json.loads(line))
                            except ValueError:
                                pass
                    else:
                        self.stop_event.wait(0.05)

                    now = time.monotonic()
                    if now - last_check >= 2.0:
                        last_check = now
                        # Check if a newer test log appeared
                        newer = find_active_test_log()
                        if newer and newer != active_log:
                            return
                        # Probe whether USB is free again
                        try:
                            probe = serial_mod.Serial(port, 115200, timeout=0.01, exclusive=True)
                            probe.close()
                            return
                        except OSError:
                            pass
        except OSError:
            self.stop_event.wait(1.0)

    def run(self) -> None:
        try:
            import serial
        except ImportError:
            self.store.set_connection("usb", "error", "USB (pyserial未導入)",
                                      "pip install pyserial が必要です")
            return

        seq = self.sub_seq
        while not self.stop_event.is_set():
            port = self._resolve_port()
            if not port:
                self.store.set_connection("usb", "reconnecting", "Central V2 探索中",
                                          "USB未接続 (接続すると自動認識)")
                self.stop_event.wait(1.5)
                continue

            short = Path(port).name
            try:
                link = serial.Serial(port, 115200, timeout=0.02, write_timeout=0.1, exclusive=True)
            except OSError as exc:
                busy = getattr(exc, "errno", None) in (errno.EAGAIN, errno.EBUSY, errno.EACCES) or "exclusively lock" in str(exc).lower()
                if busy:
                    self._tail_while_busy(serial, port, short)
                else:
                    self.store.set_connection("usb", "reconnecting", short, str(exc))
                    self.stop_event.wait(2.0)
                continue

            self.store.set_connection("usb", "connected", short, "読み取り専用 (both + battery)")
            buf = bytearray()
            try:
                link.reset_input_buffer()
                link.write(b"stop\n")
                time.sleep(0.08)
                seq += 1
                link.write(f"both {seq}\n".encode("ascii"))
                link.write(b"battery\n")
                next_keep = time.monotonic() + 0.3
                next_batt = time.monotonic() + 1.0

                while not self.stop_event.is_set():
                    now = time.monotonic()
                    if now >= next_keep:
                        link.write(b"keep\n")
                        next_keep = now + 0.3
                    if now >= next_batt:
                        link.write(b"battery\n")
                        next_batt = now + 1.0
                    chunk = link.read(max(1, min(link.in_waiting or 1, 4096)))
                    if chunk:
                        buf.extend(chunk)
                        for item in parse_central_v2_stream(buf):
                            kind = item[0]
                            if kind == "json":
                                self.store.ingest_jsonl_record(item[1])
                            elif kind == "drive":
                                _, tick, ident, is_fd, payload = item
                                self.store.ingest_can_frame(ident, payload, is_fd=is_fd, rx_ms=tick)
                            elif kind == "odom":
                                _, tick, ident, payload = item
                                self.store.ingest_can_frame(ident, payload, is_fd=False, rx_ms=tick)
            except OSError as exc:
                self.store.set_connection("usb", "reconnecting", short, f"切断: {exc}")
            finally:
                try:
                    link.write(b"stop\n")
                    link.flush()
                except OSError:
                    pass
                try:
                    link.close()
                except OSError:
                    pass
            self.stop_event.wait(1.0)


class LogTailSource(BaseSource):
    """Follow appended JSONL records without consuming an unfinished line."""

    def __init__(self, store, path):
        super().__init__(store)
        self.path = Path(path)

    def run(self):
        label = self.path.name
        try:
            with self.path.open("rb") as stream:
                self.store.set_connection("log", "connected", label, "ライブログ追従")
                size = stream.seek(0, 2)
                if size > 65536:
                    stream.seek(size - 65536)
                    stream.readline()
                while not self.stop_event.is_set():
                    offset = stream.tell()
                    line = stream.readline()
                    if not line.endswith(b"\n"):
                        stream.seek(offset)
                        self.stop_event.wait(0.05)
                        continue
                    try:
                        self.store.ingest_jsonl_record(json.loads(line))
                    except (ValueError, TypeError, KeyError, AttributeError):
                        continue
        except OSError as exc:
            self.store.set_connection("log", "error", label, str(exc))


class DemoSource(BaseSource):
    """Realistic synthetic robot telemetry for offline UI verification and alert testing."""

    def __init__(self, store: HealthStore):
        super().__init__(store)
        self.inject_fault = False

    def set_fault(self, enabled: bool) -> None:
        self.inject_fault = enabled
        self.store.record_event("warn" if enabled else "info", "DEMO",
                                "異常シミュレーション ON" if enabled else "異常シミュレーション OFF")

    def run(self) -> None:
        self.store.set_connection("demo", "connected", "デモ波形 (シミュレーション)",
                                  "実機未接続プレビュー — 異常テスト可")
        seq = 0
        odom_seq = 0
        t0 = time.monotonic()
        last_central = 0.0
        last_batt = 0.0
        last_diag = 0.0
        x_mm = 0.0
        y_mm = 0.0
        yaw_deg = 0.0

        while not self.stop_event.is_set():
            now = time.monotonic()
            t = now - t0
            seq += 1
            fault = self.inject_fault

            # 20 Hz drive state frames for ID 1..3
            for uid in (1, 2, 3):
                phase = uid * 2.1
                steer_deg = 25.0 * math.sin(t * 0.9 + phase)
                wheel_rpm = 180.0 * math.sin(t * 0.5)
                m1_rpm = wheel_rpm * 3.0 + 12.0 * math.cos(t + uid)
                m2_rpm = -wheel_rpm * 3.0 + 10.0 * math.sin(t + uid)
                status = (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4) | (1 << 5)
                err = (1 << 2) if (fault and uid == 2) else 0
                frame = STATE_STRUCT.pack(
                    0x1234, 1, 0xA000 + uid, seq, seq,
                    int(t * 1e6) & 0xFFFFFFFF,
                    int(steer_deg * 1000), int(15.0 * math.cos(t) * 1000),
                    int(wheel_rpm * 1000), int(m1_rpm * 1000), int(m2_rpm * 1000),
                    status, 0x3F, err,
                )
                self.store.ingest_can_frame(0x2B0 + uid, frame, is_fd=True, now=now)

            # 5 Hz drive diag & health
            if now - last_diag >= 0.2:
                last_diag = now
                for uid in (1, 2, 3):
                    load = abs(math.sin(t * 0.5 + uid * 0.7))
                    c1_a = (4.2 + 5.5 * load) * (1.8 if (fault and uid == 2) else 1.0)
                    c2_a = (3.8 + 4.8 * load)
                    c1_raw = int(c1_a * 16384.0 / 20.0)
                    c2_raw = int(-c2_a * 16384.0 / 20.0)
                    bus_mv = int((21200 if fault else 24350) - c1_a * 25)
                    temp_c = (78 if (fault and uid == 2) else 38 + uid * 3 + int(load * 6))
                    diag = DIAG_STRUCT.pack(
                        0x1234, 1, 0xA000 + uid, seq, int(t * 1e6) & 0xFFFFFFFF,
                        int(c1_raw * 0.4), int(c2_raw * 0.6), c1_raw, c2_raw,
                        120, -85, bus_mv, temp_c, 250, 250, 0,
                        450, 620, 680, 1000, (1 if fault and uid == 2 else 0), 0x7FFF,
                    )
                    self.store.ingest_can_frame(0x2D0 + uid, diag, is_fd=True, now=now)
                    health = bytes([
                        (112 if (fault and uid == 2) else 0), 0,
                        (48 if (fault and uid == 2) else 0), 0,
                        0, 0, (112 if fault else 0), 0,
                    ])
                    self.store.ingest_can_frame(0x2E0 + uid, health, is_fd=False, now=now)

            with self.store.lock:
                self.store.units[2]["state"].update(fault_code=10 if fault else 0,fault_name="TIMEOUT" if fault else None)
            # 10 Hz ODOM pose via genuine sensor-v2 fragmented frames
            if seq % 2 == 0:
                odom_seq += 1
                vx = 0.55 * math.sin(t * 0.5)
                vy = 0.25 * math.cos(t * 0.4)
                x_mm += vx * 100.0
                y_mm += vy * 100.0
                yaw_deg = 15.0 * math.sin(t * 0.3)
                self._emit_demo_odom_pose(odom_seq, int(t * 1e6), x_mm, y_mm, yaw_deg, vx, vy, 8.0 * math.cos(t * 0.3), now)

            # 2 Hz Central V2 status
            if now - last_central >= 0.5:
                last_central = now
                self.store.ingest_central_status({
                    "op_state":5 if fault else 3,"op_reason":4 if fault else 0,
                    "peer_mask":15,"drive1_tag":"demo0001","drive2_tag":"demo0002","drive3_tag":"demo0003",
                    "odom_tag":"demo0004","led_tag":"demo0005","build_id":0xdeadbeef,
                    "quality":5,"min_us":9995,"max_us":10006,"odom_tx_drops":0,
                    "monitor": 2,
                    "port": "both",
                    "can_ready": 1,
                    "motor_en": 1 if not fault else 0,
                    "estop_n": 0,
                    "usb_fault_n": 1,
                    "psr": (1 << 6) if fault else 0,
                    "frames": seq * 6,
                    "usb_frames": seq * 6,
                    "dropped": 2 if fault else 0,
                    "overrun_events": 0,
                    "led_fresh": 1,
                    "led_display": 2,
                }, now=now)

            # 1 Hz Central V2 INA228 battery
            if now - last_batt >= 1.0:
                last_batt = now
                base_v = 21350 if fault else int(24450 - (t % 120) * 1.5)
                i_j511 = int((8.5 + 6.0 * abs(math.sin(t * 0.5))) * 1000)
                i_j512 = int((7.8 + 5.5 * abs(math.sin(t * 0.5 + 0.3))) * 1000)
                pct = (base_v - 20000) // 52
                self.store.ingest_battery({
                    "battery_v": 1,
                    "ms": int(t * 1000),
                    "battery": [
                        {"port": "J511", "address": 69, "die": "228", "valid": True, "status": "OK",
                         "age_ms": 80, "samples": int(t * 5) + 1, "errors": 0, "consecutive_errors": 0,
                         "voltage_mv": base_v, "current_ma": i_j511},
                        {"port": "J512", "address": 65, "die": "228", "valid": True, "status": "OK",
                         "age_ms": 95, "samples": int(t * 5) + 1, "errors": 0, "consecutive_errors": 0,
                         "voltage_mv": base_v + 60, "current_ma": i_j512},
                    ],
                    "led_voltage_pct": pct,
                    "voltage_warning": "low" if fault else "normal",
                }, now=now)

            with self.store.lock:
                f = self.store.flight
                pose = [1.22 + 0.52 * math.sin(0.5 * t), 3.46 + 0.36 * math.sin(t), math.radians(yaw_deg)]
                f.put("odom", {"pose": pose}, now)
                f.put("map_pose", {"pose": pose}, now)
                f.put("localization", {"mode": 2}, now)
                f.put(
                    "wheel_pose",
                    {"pose": [pose[0] - 0.06, pose[1] + 0.05, pose[2] + 0.1], "derived": True},
                    now,
                )
                f.put(
                    "scan", {"points": [[0.94 + 0.02 * math.sin(i), i / 50] for i in range(-32, 33)]}, now
                )
                f.spin = [(a + math.pi * wheel_rpm / 30 * 0.05) % math.tau for a in f.spin]
                f.request = "デモ"
                self.store.v3["upper"] = {
                    "z_m": 0.02 + 0.12 * math.sin(0.5 * t),
                    "r_m": 0.1 + 0.13 * math.cos(0.7 * t),
                    "theta_rad": -3.6 + 0.7 * math.sin(0.4 * t),
                    "gripper_state": 1 + int(t / 3) % 2,
                    "homed": True,
                }
                self.store.upstream.update(upper=True, upper_at=now)
            self.stop_event.wait(0.05)

    def _emit_demo_odom_pose(self, seq: int, cap_us: int, x_mm: float, y_mm: float,
                             yaw_deg: float, vx: float, vy: float, w_dps: float, now: float) -> None:
        header = struct.pack("<BBHQIQII", 2, 1, 32, 0xF4050001, seq, cap_us, 1, 5)
        payload = struct.pack(
            "<iiiiiiII",
            int(x_mm * 10), int(y_mm * 10), int(yaw_deg * 1000),
            int(vx * 1000), int(vy * 1000), int(w_dps * 1000),
            1, 0x3F,
        )
        body = header + payload
        block = body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)
        tag = seq & 0xFFFF
        n_frags = (len(block) + 4) // 5
        for idx in range(n_frags):
            chunk = block[idx * 5: idx * 5 + 5].ljust(5, b"\x00")
            frame = struct.pack("<HB", tag, idx) + chunk
            self.store.ingest_can_frame(0x304, frame, is_fd=False, now=now)


class SourceManager:
    """Switch cleanly between USB, log tail/replay, and Demo sources at runtime."""

    def __init__(self, store: HealthStore):
        self.store = store
        self.lock = threading.RLock()
        self.api_url = API_URL
        self.taps = []
        self.input_profile = "auto"
        self.current: BaseSource | ReplaySource | None = None

    def stop(self) -> None:
        with self.lock:
            if self.current is not None:
                self.current.stop()
                self.current = None

    def _switch(self, mode, label, source):
        with self.lock:
            self.stop()
            self.store.reset(mode, label)
            if mode == "v3_api":
                self.store.flight.profile = self.input_profile
            self.current = source
            if source:
                source.start()
                if mode == "v3_api" and self.taps:
                    start_taps(self.store,source.stop_event,self.taps)

    def start_idle(self):
        self._switch("idle", "未接続", None)

    def start_v3_api(self, url=API_URL):
        self._switch("v3_api", url, MonitorApiSource(self.store, url))

    def start_v3_usb(self, port=None):
        self._switch("v3_usb", port or "Central V3", CentralV3UsbSource(self.store, port))

    def start_usb(self, port=None):
        self._switch("usb", port or "Central V2", CentralV2UsbSource(self.store, port))

    def start_log(self, path, replay=False, speed=1.0):
        source = (
            ReplaySource(self.store, path, speed)
            if replay or Path(path).suffix.lower() == ".mcap"
            else LogTailSource(self.store, path)
        )
        self._switch("log", Path(path).name, source)

    def replay_control(self, body=None, *, include_trace=False):
        with self.lock:
            if isinstance(self.current, ReplaySource):
                return self.current.control(body, include_trace=include_trace)

    def start_demo(self):
        self._switch("demo", "デモ波形", DemoSource(self.store))

    def set_demo_fault(self, enabled: bool) -> bool:
        with self.lock:
            if isinstance(self.current, DemoSource):
                self.current.set_fault(enabled)
                return True
        return False
