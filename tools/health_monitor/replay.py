"""Timestamp-indexed offline recorder. All writes are to the monitor's memory."""

import json
import math
import struct
import threading
import time
from bisect import bisect_right
from copy import deepcopy
from pathlib import Path

from tools.bagpack.mcap_reader import MAGIC, raw
from tools.health_monitor.records import TOPICS, decode_topic
from tools.health_monitor.telemetry import HealthStore

MAX_TRACE_SAMPLES = 8192


def timestamp(row):
    for key, scale in (
        ("t_ns", 1),
        ("log_time_ns", 1),
        ("host_ns", 1),
        ("t", 10**9),
        ("host_s", 10**9),
        ("t_s", 10**9),
        ("time_s", 10**9),
        ("timestamp", 10**9),
        ("stamp_ns", 1),
        ("rx_ms", 10**6),
        ("ms", 10**6),
    ):
        v = row.get(key)
        if type(v) in (float, int) and math.isfinite(v):
            return round(v * scale)
    us = (row.get("central") or {}).get("central_time_us", row.get("central_time_us"))
    if type(us) is int:
        return us * 1000
    return None


def missing_trailer(path):
    if path.suffix.lower() != ".mcap":
        return False
    with path.open("rb") as stream:
        if stream.seek(0, 2) < 2 * len(MAGIC):
            return True
        stream.seek(-len(MAGIC), 2)
        return stream.read() != MAGIC


def _mcap_messages(path, truncated):
    # Only recover a short final record/header from an unfinished file. Keep
    # payload decoding outside this guard so schema/codec errors stay visible.
    try:
        yield from raw(path, "pure")
    except ValueError as exc:
        if not truncated or str(exc) != "truncated MCAP record":
            raise
    except struct.error as exc:
        if not truncated or "requires a buffer of 9 bytes" not in str(exc):
            raise


def records(path, stop, *, truncated=False):
    if path.suffix.lower() == ".mcap":
        # Filter compressed images, TF and USB traces *before* decoding.
        for stamp, topic, name, encoding, payload in _mcap_messages(path, truncated):
            if stop.is_set():
                return
            if topic in TOPICS:
                if topic == "/scan" and encoding == "cdr" and name.endswith("/LaserScan"):
                    # Keep large range arrays packed until a frame is displayed.
                    yield stamp, {"scan": payload}
                    continue
                row = decode_topic(topic, name, encoding, payload)
                if row:
                    yield stamp, row
    else:
        with path.open("rb") as f:
            for line in f:
                if stop.is_set():
                    return
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict) or "topic" in row and row["topic"] not in TOPICS:
                    continue
                yield timestamp(row), row


def saved_state(store):
    return deepcopy({k: v for k, v in vars(store).items() if k not in ("lock", "clock", "replay")})


class Timeline:
    """One pass collects markers and periodic checkpoints for bounded backward reads."""

    def __init__(self, path, stop=None):
        stop = stop or threading.Event()
        self.path = Path(path)
        self.rows = []
        self.markers = []
        self.drive_trace = []
        self.checkpoints = []
        self.estimated = 0
        self.has_upper = False
        self.truncated = missing_trailer(self.path)
        last = None
        for t, row in records(self.path, stop, truncated=self.truncated):
            if t is None:
                self.estimated += 1
                if last is not None:
                    t = last + 20_000_000
            elif last is None and self.rows:
                # Untimed JSONL headers must not create an epoch-sized gap.
                self.rows = [
                    (t - (len(self.rows) - i) * 20_000_000, r) for i, (_, r) in enumerate(self.rows)
                ]
            self.rows.append((t, row))
            last = t
        if stop.is_set():
            return
        if not self.rows:
            raise ValueError("再生できるテレメトリーがありません")
        if last is None:
            self.rows = [(i * 20_000_000, r) for i, (_, r) in enumerate(self.rows)]
        self.rows.sort(key=lambda item: item[0])
        origin = self.rows[0][0]
        self.times = [(t - origin) / 1e9 for t, _ in self.rows]
        self.duration = self.times[-1]
        # Retain the last observed state in each time bin, with the actual
        # log timestamp. Long logs must not inflate every state response.
        self.trace_step = max(0.02, self.duration / (MAX_TRACE_SAMPLES - 1))
        work = HealthStore()
        work.reset("log", self.path.name)
        work.started_at = work.playhead = 0.0
        detail = "記録再生（MCAP末尾欠損・復号済み区間のみ）" if self.truncated else "記録再生"
        work.set_connection("log", "connected", self.path.name, detail)
        last_sig = last_stage = None
        last_codes = set()
        sampled = -1
        ready_at = None
        for i, (t, (_, row)) in enumerate(zip(self.times, self.rows)):
            if stop.is_set():
                return
            if not self.checkpoints or t - self.checkpoints[-1][0] >= 2:
                self.checkpoints.append((t, i, saved_state(work)))
            work.playhead = t
            work.ingest_jsonl_record(row)
            if i + 1 == len(self.times) or int(t / self.trace_step) != int(self.times[i + 1] / self.trace_step):
                self.drive_trace.append(work.drive_trace_sample(t))
            if work.v3.get("upper"):
                self.has_upper = True
            # Catch short transitions even between periodic snapshots.
            f = work.flight
            trial = f.slots.get("trial", (None, {}))[1]
            sig = (
                work.central.get("op_state"),
                work.central.get("op_reason"),
                work.central.get("motor_en"),
                work.central.get("estop_n"),
                f.preparing_since,
                work.v3.get("op_reason"),
                work.v3.get("bus_off"),
                tuple(
                    (
                        (u["state"] or {}).get("fault_code"),
                        (u["state"] or {}).get("unit_state"),
                        (u["state"] or {}).get("error_flags"),
                    )
                    for u in work.units.values()
                ),
                trial.get("phase"),
                trial.get("polarity_phase"),
                trial.get("error"),
                f.slots.get("localization", (None, {}))[1].get("mode"),
                f.slots.get("mission", (None, {}))[1].get("state"),
                f.slots.get("imu", (None, {}))[1].get("valid"),
                f.pad.event_at,
                f.request,
            )
            if (
                sig == last_sig
                and t - sampled < 0.1
                and not any(
                    k in row
                    for k in (
                        "diagnostics",
                        "upper",
                        "upper_dm",
                        "input",
                        "battery_v",
                        "monitor",
                        "power",
                        "phase",
                        "trial",
                        "mission",
                        "topic",
                    )
                )
                and "op_reason" not in (row.get("central") or {})
                and not (ready_at is not None and sampled - ready_at < 0.03 <= t - ready_at)
            ):
                continue
            last_sig, sampled = sig, t
            s = work.snapshot(indexing=True)
            diag = s["diagnosis"]
            stage = (
                s["central"].get("op_state"),
                trial.get("phase"),
                trial.get("polarity_phase"),
                f.slots.get("mission", (None, {}))[1].get("state"),
                f.request,
                "PREPARING" if s["flight"]["preparing"] else None,
            )
            if last_stage and last_stage[0] == 1 and stage[0] == 2:
                ready_at = t
            if stage != last_stage and any(v is not None for v in stage):
                text = " · ".join(
                    str(v) for v in (diag["stage"], trial.get("polarity_phase"), f.request) if v
                )
                self.markers.append({"time_s": t, "kind": "state", "label": text})
            last_stage = stage
            issues = {
                b["code"]: b["reason"]
                for b in diag["blockers"]
                if b["priority"] < 45
                and b["code"] not in ("CENTRAL_STALE", "STOPPING", "STOP_REQUESTED", "PREPARING")
                and not (s["central"].get("op_state") == 1 and b["code"].endswith("_MOTORS"))
            }
            issues.update(
                {
                    a["code"]: a["text"]
                    for a in s["alerts"]
                    if a["level"] == "fault" and a["code"] not in issues
                }
            )
            # READY can precede the first permitted DRIVE_STATE by one publication.
            # Keep the live wait visible, but do not auto-pause for that overlap.
            if stage[0] == 2 and ready_at is not None and t - ready_at < 0.03:
                issues = {k: v for k, v in issues.items() if not k.endswith(("_OUTPUT", "_MOTORS"))}
            new = [v for k, v in issues.items() if k not in last_codes]
            if new:
                self.markers.append(
                    {"time_s": t, "kind": "anomaly", "label": " / ".join(dict.fromkeys(new))}
                )
            last_codes = set(issues)
        self.index = -1
        self.store = None

    def seek(self, store, t):
        """Caller holds store.lock. Never play a record later than the cursor."""
        t = min(self.duration, max(0.0, t))
        end = bisect_right(self.times, t)
        _, start, checkpoint = self.checkpoints[bisect_right(self.checkpoints, t, key=lambda x: x[0]) - 1]
        if self.store is not store or self.index < start or self.index > end or t < store.playhead:
            self.store = store
            vars(store).update(deepcopy(checkpoint))
            self.index = start
        while self.index < end:
            store.playhead = self.times[self.index]
            store.ingest_jsonl_record(self.rows[self.index][1])
            self.index += 1
        store.playhead = t
        return t


class ReplaySource:
    def __init__(self, store, path, speed=1.0):
        self.store, self.path = store, Path(path)
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.timeline = None
        self.speed = speed
        self.playing = True
        self.pause_on = False
        self.cursor = 0.0
        self.recording_id = str(time.monotonic_ns())

    def start(self):
        self.store.set_connection("log", "indexing", self.path.name, "記録と異常を索引化中")
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.thread.join(timeout=1.5)

    def run(self):
        try:
            timeline = Timeline(self.path, self.stop_event)
            with self.store.lock:
                if self.stop_event.is_set():
                    return
                self.timeline = timeline
                self.update(0.0)
            while not self.stop_event.wait(0.03):
                with self.store.lock:
                    if self.stop_event.is_set():
                        return
                    if self.playing:
                        t = self.cursor + (time.monotonic() - self.anchor) * self.speed
                        if self.pause_on:
                            hit = next(
                                (
                                    m
                                    for m in timeline.markers
                                    if self.cursor < m["time_s"] <= t and m["kind"] == "anomaly"
                                ),
                                None,
                            )
                            if hit:
                                t, self.playing = hit["time_s"], False
                        self.update(t)
        except Exception as exc:  # noqa: BLE001 - isolate codec errors from HTTP and live sources
            with self.store.lock:
                if not self.stop_event.is_set():
                    self.timeline = None
                    self.store.replay = None
                    self.store.set_connection("log", "error", self.path.name, str(exc)[:220])

    def update(self, t):
        self.anchor = time.monotonic()
        self.cursor = self.timeline.seek(self.store, t)
        if self.cursor >= self.timeline.duration:
            self.playing = False
        self.store.replay = {
            "file": self.path.name,
            "session": (self.path.parent.parent.name if self.path.parent.name.startswith("rosbag2_")
                        else self.path.parent.name),
            "has_upper": self.timeline.has_upper,
            "time_s": self.cursor,
            "duration_s": self.timeline.duration,
            "playing": self.playing,
            "speed": self.speed,
            "pause_on_anomaly": self.pause_on,
            "estimated": self.timeline.estimated,
            "truncated": self.timeline.truncated,
            "count": len(self.timeline.times),
            "marker_count": len(self.timeline.markers),
            "id": self.recording_id,
        }

    def control(self, body, *, include_trace=False):
        with self.store.lock:
            if not self.timeline:
                return None
            if body is None:
                meta = dict(self.store.replay, markers=self.timeline.markers)
                if include_trace:
                    meta.update(drive_trace=self.timeline.drive_trace, trace_step_s=self.timeline.trace_step)
                return meta
            if "id" in body and body["id"] != self.recording_id:
                return None  # A delayed scrub from another recording must not move the new cursor.
            action = body.get("action")
            t = self.cursor
            if action == "seek":
                t = body.get("time_s")
                if type(t) not in (int, float) or not math.isfinite(t):
                    raise ValueError("time_s")
                self.playing = False
            elif action == "jump":
                kind = body.get("kind", "anomaly")
                if kind not in ("state", "anomaly"):
                    raise ValueError("kind")
                markers = [m["time_s"] for m in self.timeline.markers if m["kind"] == kind]
                if markers:
                    if body.get("previous"):
                        t = next((x for x in reversed(markers) if x < t), markers[-1])
                    else:
                        t = next((x for x in markers if x > t), markers[0])
                self.playing = False
            elif action == "play":
                if t >= self.timeline.duration:
                    t = 0.0
                self.playing = True
            elif action == "pause":
                self.playing = False
            elif action == "speed":
                speed = body.get("speed")
                if type(speed) not in (int, float) or not 0.1 <= speed <= 8:
                    raise ValueError("speed")
                self.speed = speed
            elif action == "pause_on_anomaly":
                self.pause_on = body.get("enabled") is True
            else:
                raise ValueError("action")
            self.update(t)
            return self.store.replay
