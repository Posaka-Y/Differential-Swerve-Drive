"""Offline timing and coverage of the recorded L1/L2 control path."""
from bisect import bisect_left
import gzip
import json
import math
from pathlib import Path
import statistics
import struct
import sys

from pull_straight import ROOT

if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from tools.linux.runlog import decode_rx, decode_tx  # noqa: E402

WHEEL_IDS = (1, 2, 3)
RPM_THRESHOLD = 2.0
DIAG_JOIN_S = 0.030
COMMAND_FRESH_S = 0.050
POSE_MAX_AGE_S = 0.100
RANDOMIZATION_METHODS = {
    "drive_share": "並進中の有効な3輪DIAGを、同じ中央boot・epochかつホスト受信時刻の差30 ms以内で重複なく照合。各輪の絶対駆動モード電流指令を3輪の合計で割り、試行内の平均を計算。電流指令rawからの比率。",
    "state_gap": "並進中に3輪の指令が50 ms以内に更新され、少なくとも1輪が2 rpm以上の区間で、ホストが連続して受信したSTATEの時刻差から標本標準偏差を計算。無線や駆動基板内の遅れを分離する測定ではない。",
    "lateral_drift": "有効な姿勢が揃う最初の並進区間で、区間境界100 ms以内の同じF405世代の姿勢から指令方向に垂直な変位を求める。指令方向に向かって左を正とする。",
}
SESSION_EVENTS = (
    ("manual_waiting_for_options", "manual_power_requested", "options_wait_ms"),
    ("manual_power_requested", "manual_armed", "power_request_to_armed_ms"),
    ("manual_armed", "manual_steering_ready", "armed_to_steering_ready_ms"),
    ("manual_steering_ready", "float_profile_start", "steering_ready_to_profile_ms"),
    ("straight_waiting_for_options", "straight_power_requested", "options_wait_ms"),
    ("straight_power_requested", "straight_ready", "power_request_to_ready_ms"),
    ("straight_ready", "straight_arm_accepted", "ready_to_arm_accept_ms"),
    ("straight_arm_accepted", "straight_armed", "arm_accept_to_armed_ms"),
)
TRANSITION_EVENTS = {
    "float_step", "manual_end", "straight_leg_input", "straight_motion_requested", "straight_end",
}
METHOD = (
    "mini PCのmonotonic時刻でL1入力、輪速指令送信、同じ中央boot・epoch・applied_seqの"
    "STATE受信を照合。各イベント以降に記録された入力と輪速2 rpm以上の指令・応答を抽出。"
)
LIMITS = (
    "イベントと入力の時刻は同じループでも採時点が異なる。受信遅れには通信・ログ計測を含む。"
    "応答は同じboot・epochでしきい値を超えた最初のSTATE。輪速誤差は同じ指令番号を伝える最初のSTATEを使用。"
    "装置内の適用時刻や制御コアの完全な入力・初期状態は記録されないため、同一コアの再実行一致を示すものではない。"
)


def _trace_path(directory, result):
    paths = result.get("paths") or {}
    for name in ("manual.jsonl", "roundtrip.jsonl", "straight-drive.jsonl"):
        for candidate in (name, name + ".gz"):
            path = Path(paths.get(candidate) or directory / candidate)
            if path.is_file():
                return path
    return None


def _ms(start, end):
    return round((end - start) * 1000, 3) if start is not None and end is not None and end >= start else None


def _median(values, scale=1):
    return round(statistics.median(values) * scale, 3) if values else None


def _wheel_frame(row):
    field = "tx_id" if "tx_id" in row else "id"
    identifier = int(row[field], 16)
    transmit = field == "tx_id"
    wheel = identifier - (0x230 if transmit else 0x2B0)
    if wheel not in WHEEL_IDS:
        return None
    payload = bytes.fromhex(row["data"])
    decoded = (decode_tx if transmit else decode_rx)(identifier, payload)
    if decoded is None:
        return None
    _, values = decoded
    central, epoch = struct.unpack_from("<QQ", payload)
    seq = values["seq" if transmit else "applied_seq"]
    return wheel, transmit, (central, epoch, seq), values["wheel_rpm"]


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _read_pose(record):
    value = record.get("value")
    time = record.get("received_monotonic_s")
    generation = tuple(record.get(name) for name in ("boot", "frame_epoch", "config_revision"))
    if not isinstance(value, dict) or not _finite(time) or not all(type(v) is int for v in generation):
        return None
    mask = value.get("validity")
    pose = tuple(value.get(name) for name in ("x_mm", "y_mm", "yaw_deg"))
    valid = type(mask) is int and mask & 7 == 7 and all(_finite(v) for v in pose)
    return time, generation, pose if valid else None


def _nearest_index(times, time, minimum=0):
    index = bisect_left(times, time, lo=minimum)
    candidates = [i for i in (index - 1, index) if minimum <= i < len(times)]
    return min(candidates, key=lambda i: abs(times[i] - time), default=None)


def _direction_yaw(event):
    if event.get("kind") == "drive":
        degrees, rpm = event.get("deg"), event.get("rpm")
        if _finite(degrees) and _finite(rpm) and rpm:
            return degrees + (180 if rpm < 0 else 0)
        return None
    return 180 if event.get("direction") in (-1, "backward") else 0


def _lateral_drift(poses, start, end, direction_yaw):
    if direction_yaw is None:
        return None
    valid = [point for point in poses if point[2] is not None]
    before = min(valid, key=lambda point: abs(point[0] - start), default=None)
    after = min(valid, key=lambda point: abs(point[0] - end), default=None)
    if (before is None or after is None or after[0] <= before[0]
            or abs(before[0] - start) > POSE_MAX_AGE_S or abs(after[0] - end) > POSE_MAX_AGE_S
            or any(point[1] != before[1] for point in poses
                   if min(before[0], start) <= point[0] <= max(after[0], end))):
        return None
    x, y, yaw = before[2]
    dx, dy = after[2][0] - x, after[2][1] - y
    heading = math.radians(yaw + direction_yaw)
    return round(-dx * math.sin(heading) + dy * math.cos(heading), 3)


def _movement_windows(commands, start, end):
    """Trim an L1 leg to runs of fresh, nonzero L2 targets."""
    sends = sorted((time, unit, rpm) for unit, entries in commands.items()
                   for time, rpm in entries.values() if start <= time < end)
    latest = {}
    active = []
    for index, (time, unit, rpm) in enumerate(sends):
        latest[unit] = (time, rpm)
        if len(latest) != len(WHEEL_IDS) or any(time - t > COMMAND_FRESH_S for t, _ in latest.values()):
            continue
        expiry = max((t + COMMAND_FRESH_S for t, value in latest.values() if abs(value) >= RPM_THRESHOLD),
                     default=time)
        oldest_fresh_until = min(t + COMMAND_FRESH_S for t, _ in latest.values())
        finish = min(end, expiry, oldest_fresh_until, sends[index + 1][0] if index + 1 < len(sends) else end)
        if finish <= time:
            continue
        if active and active[-1][1] == time:
            active[-1] = (active[-1][0], finish)
        else:
            active.append((time, finish))
    return active


def _drive_shares(diag, start, end):
    times = {wheel: [record[0] for record in diag[wheel]] for wheel in WHEEL_IDS}
    used = {wheel: bisect_left(times[wheel], start) for wheel in WHEEL_IDS}
    for time, current, generation in _window(diag[1], times[1], start, end):
        matching = {wheel: _nearest_index(times[wheel], time, used[wheel]) for wheel in (2, 3)}
        if any(index is None or times[wheel][index] >= end or abs(times[wheel][index] - time) > DIAG_JOIN_S
               for wheel, index in matching.items()):
            continue
        stamps = [time, *(times[wheel][index] for wheel, index in matching.items())]
        if (max(stamps) - min(stamps) > DIAG_JOIN_S or
                any(diag[wheel][index][2] != generation for wheel, index in matching.items())):
            continue
        for wheel, index in matching.items():
            used[wheel] = index + 1
        currents = (current, *(diag[wheel][matching[wheel]][1] for wheel in (2, 3)))
        total = sum(abs(value) for value in currents)
        if total:
            yield tuple(abs(value) / total for value in currents)


def _randomization(translations, commands, states, diag, poses):
    observations = {}
    currents, gaps = [], {wheel: [] for wheel in WHEEL_IDS}
    state_times = {wheel: [point[0] for point in states[wheel]] for wheel in WHEEL_IDS}
    window_count = 0
    for event, end in translations:
        start = event["t"]
        windows = _movement_windows(commands, start, end)
        if not windows:
            continue
        window_count += len(windows)
        if "lateral_drift_mm" not in observations:
            drift = _lateral_drift(poses, windows[0][0], windows[-1][1], _direction_yaw(event))
            if drift is not None:
                observations["lateral_drift_mm"] = drift
        for begin, finish in windows:
            currents.extend(_drive_shares(diag, begin, finish))
            for wheel, times in state_times.items():
                stamps = times[bisect_left(times, begin):bisect_left(times, finish)]
                gaps[wheel].extend((right - left) * 1000 for left, right in zip(stamps, stamps[1:]))
    for wheel in WHEEL_IDS:
        if currents:
            observations[f"u{wheel}_drive_share"] = round(statistics.fmean(row[wheel - 1] for row in currents), 6)
        if len(gaps[wheel]) >= 2:
            observations[f"u{wheel}_state_gap_std_ms"] = round(statistics.stdev(gaps[wheel]), 3)
    counts = dict(translation_windows=window_count, matched_diag_snapshots=len(currents),
                  lateral_segments=int("lateral_drift_mm" in observations),
                  state_gaps={str(wheel): len(gaps[wheel]) for wheel in WHEEL_IDS})
    return observations, counts


def _matches(commands, states):
    first_ack = {}
    for time, key, rpm in states:
        if key in commands and time >= commands[key][0]:
            first_ack.setdefault(key, (time, rpm))
    return first_ack


def _window(points, times, start, end):
    return points[bisect_left(times, start):bisect_left(times, end)]


def _has_motion_axis(controls):
    return any(type(value) in (int, float) and math.isfinite(value) and value != 0
               for value in (controls.get("rx"), controls.get("ry")))


def _segment(event, end, inputs, input_times, commands, states, acks):
    start = event["t"]
    first_input = next((
        time for time, controls in _window(inputs, input_times, start, end)
        if controls.get("deadman") and _has_motion_axis(controls)
    ), None)
    wheels = {}
    for wheel in WHEEL_IDS:
        command = next(((time, key) for key, (time, rpm) in commands[wheel].items()
                        if start <= time < end and abs(rpm) >= RPM_THRESHOLD), None)
        if command is None:
            wheels[str(wheel)] = dict(event_to_command_ms=None, command_to_applied_ms=None,
                                      command_to_wheel_ms=None)
            continue
        issued, key = command
        ack, _ = acks[wheel].get(key, (None, None))
        measured = next((time for time, observed_key, rpm in states[wheel]
                         if issued <= time < end and observed_key[:2] == key[:2]
                         and rpm is not None and abs(rpm) >= RPM_THRESHOLD), None)
        wheels[str(wheel)] = dict(event_to_command_ms=_ms(start, issued),
                                  command_to_applied_ms=_ms(issued, ack),
                                  command_to_wheel_ms=_ms(issued, measured))
    return dict(event=event["event"], step=event.get("index"), kind=event.get("kind"),
                direction=event.get("direction"), duration_ms=_ms(start, end),
                event_to_l1_input_ms=_ms(start, first_input), wheels=wheels)


def inspect_trace(directory, result, request):
    """Return recorded transitions and same-epoch sequence coverage for one trial."""
    path = _trace_path(Path(directory), result)
    summary = dict(status="unavailable", method=METHOD, limits=LIMITS)
    if path is None:
        return summary
    events, inputs = [], []
    first_event = {}
    commands = {wheel: {} for wheel in WHEEL_IDS}
    states = {wheel: [] for wheel in WHEEL_IDS}
    diag = {wheel: [] for wheel in WHEEL_IDS}
    seen_diag = {wheel: set() for wheel in WHEEL_IDS}
    poses = []
    skipped = 0
    end_of_trace = -math.inf
    open_log = gzip.open if path.suffix == ".gz" else open
    with open_log(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            try:
                row = json.loads(line)
                record = row.get("odom_rec")
                if isinstance(record, dict) and record.get("id") == "0x304":
                    pose = _read_pose(record)
                    if pose is not None:
                        poses.append(pose)
                time = row.get("t")
                if not _finite(time):
                    continue
                end_of_trace = max(end_of_trace, time)
                event = row.get("event")
                if isinstance(event, str):
                    first_event.setdefault(event, time)
                    if event in TRANSITION_EVENTS:
                        events.append(row)
                if isinstance(row.get("input"), dict):
                    inputs.append((time, row["input"]))
                if "data" in row and ("tx_id" in row or "id" in row):
                    identifier = int(row["id"], 16) if "id" in row else 0
                    if 0x2D1 <= identifier <= 0x2D3:
                        payload = bytes.fromhex(row["data"])
                        decoded = decode_rx(identifier, payload)
                        if decoded and decoded[1]["flags"] & 2:
                            wheel = identifier - 0x2D0
                            key = struct.unpack_from("<QQQI", payload)
                            if key not in seen_diag[wheel]:
                                seen_diag[wheel].add(key)
                                diag[wheel].append((time, decoded[1]["drive_mode_cmd_raw"], key[:2]))
                        continue
                    frame = _wheel_frame(row)
                    if frame:
                        wheel, transmit, key, rpm = frame
                        if transmit:
                            commands[wheel].setdefault(key, (time, rpm))
                        else:
                            states[wheel].append((time, key, rpm))
            except (AttributeError, TypeError, ValueError, struct.error):
                skipped += 1
    commands = {wheel: dict(sorted(sent.items(), key=lambda item: item[1][0]))
                for wheel, sent in commands.items()}
    for observed in (*states.values(), *diag.values()):
        observed.sort(key=lambda item: item[0])
    acks = {wheel: _matches(commands[wheel], states[wheel]) for wheel in WHEEL_IDS}
    coverage = {}
    for wheel in WHEEL_IDS:
        sent = commands[wheel]
        ack = acks[wheel]
        moving = {key for key, (_, rpm) in sent.items() if abs(rpm) >= RPM_THRESHOLD}
        matched = moving.intersection(ack)
        tracking_errors = [abs(ack[key][1] - sent[key][1]) for key in matched if ack[key][1] is not None]
        coverage[str(wheel)] = dict(command_sequences=len(sent), applied_sequences_observed=len(ack),
                                    moving_command_sequences=len(moving),
                                    moving_applied_sequences_observed=len(matched),
                                    state_samples=len(states[wheel]),
                                    command_to_applied_median_ms=_median(
                                        [ack[key][0] - sent[key][0] for key in matched], 1000),
                                    moving_command_wheel_error_median_rpm=_median(tracking_errors))
    startup = {}
    for before, after, metric in SESSION_EVENTS:
        delay = _ms(first_event.get(before), first_event.get(after))
        if delay is not None:
            startup[metric] = delay
    inputs.sort(key=lambda item: item[0])
    if "straight_leg_input" in first_event:
        events = [event for event in events if event["event"] != "straight_motion_requested"]
    events.sort(key=lambda item: item["t"])
    input_times = [time for time, _ in inputs]
    transitions, translations = [], []
    for index, event in enumerate(events):
        if event.get("kind") in ("drive", "spin") or event["event"] == "straight_motion_requested" or (
            event["event"] == "straight_leg_input" and event.get("direction") in (1, -1)
        ):
            end = events[index + 1]["t"] if index + 1 < len(events) else math.nextafter(end_of_trace, math.inf)
            transitions.append(_segment(event, end, inputs, input_times, commands, states, acks))
            if event.get("kind") != "spin":
                translations.append((event, end))
    randomization, counts = _randomization(translations, commands, states, diag, poses)
    return dict(summary, status="recorded" if inputs or any(commands.values()) or any(states.values()) else "unavailable",
                source=path.name, l1_input_samples=len(inputs), skipped_rows=skipped,
                l1_motion_input_samples=sum(bool(controls.get("deadman")) and _has_motion_axis(controls)
                                            for _, controls in inputs),
                startup=startup, transitions=transitions, coverage=coverage,
                randomization_observations=randomization, randomization_counts=counts,
                randomization_methods=RANDOMIZATION_METHODS)
