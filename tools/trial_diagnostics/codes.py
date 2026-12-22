"""Stable, offline host-stop codes. Observations only, never a motion verdict."""

import math
import re

# Each phrase comes from roundtrip_node, tape_cycle or repeat_plan.
# A code identifies a reported condition, not its physical root cause.
_RULES = {
    "STOP": (
        "操作による中止",
        "circle pressed",
        "R1 released",
        "Options再押下",
        "R1解放またはOptions再押下",
    ),
    "E101": ("中央の応答期限超過", "central feedback stale"),
    "E102": ("駆動の応答期限超過", "drive feedback stale"),
    "E103": ("IMUの応答期限超過", "IMU feedback stale"),
    "E104": ("通信または時刻同期が無効", "bridge or clock invalid"),
    "E105": ("接続局が不一致または識別情報失効", "peer identity stale"),
    "E106": (
        "操作入力の途絶",
        "input lost",
        "DualSense unavailable",
        "DualSense未接続",
    ),
    "E107": (
        "操作指令の有効期限超過",
        "expired controller input",
        "指令の有効時間超過",
    ),
    "E201": ("IMU品質不成立", "IMU quality invalid"),
    "E202": ("測位または輪速が不正", "測位または輪速が不正"),
    "E203": ("始点の十字が見えない", "開始位置で十字が見えません"),
    "E301": ("駆動エラーフラグ",),
    "E321": ("静止を確認できない", "静止を確認できません"),
    "E401": ("方位または横ずれ上限", "方位または横ずれ上限"),
    "E402": ("予定経路からの偏差超過", "予定経路との偏差が150 mm超"),
    "E403": ("折返し位置差超過", "折返し位置差が50 mm超"),
    "E404": ("帰着位置または方位の範囲外", "共通始点からの帰着差が30 mm・2度の範囲外"),
    "E501": ("動力出力OFF未確認", "未確認: 動力を物理遮断してください"),
    "E502": ("開始前の中央OFF不成立", "central not off"),
    "E601": (
        "起動番号またはセッション変化",
        "central boot changed",
        "試験中に起動番号が変化しました",
        "運転セッションの変化",
    ),
    "E602": ("試験版の不一致", "中央・駆動・測位の試験版が一致しません"),
    "E603": (
        "極性の照合不成立",
        "polarity not confirmed",
        "polarity session lost",
        "calibrate drive polarity before the cycle",
        "校正応答不一致",
    ),
    "E604": ("始動期限超過", "始動期限"),
    "E605": ("試験時間超過", "trial timeout", "試験時間超過"),
    "E606": (
        "操作条件不成立",
        "unexpected stick input",
        "release R1 before start",
        "R1 before polarity acknowledgement",
        "開始前のR1",
        "点検中の操作",
    ),
    "E607": (
        "中央停止または運転状態変化",
        "中央停止",
        "operator mode changed",
        "operator mode changed or R1 released",
    ),
    "E608": (
        "制御周期または試験状態が不正",
        "制御周期または試験状態が不正",
        "unexpected session frame",
    ),
    "E609": ("中央異常フラグ",),
    "E701": ("記録プロセスの応答途絶", "recorder heartbeat lost"),
    "E702": ("記録対象の配信途絶", "センサー収録途絶", "カメラまたはLiDAR収録終了"),
    "E703": ("MCAP必須トピック欠測",),
    "E704": ("全区間ログの復号または連続性異常",),
    "E705": ("電流指令キュー投入失敗",),
}
CODES = {
    "OK": "完走・出力OFF確認",
    "UNKNOWN": "停止理由または結果を特定できない",
    **{code: row[0] for code, row in _RULES.items()},
}
_EXACT = {s: code for code, row in _RULES.items() for s in row[1:]}
_DYNAMIC = {
    "E105": r"peer mask (?:\d+|None)",
    "E301": r"drive errors [\[(].*[\])]",
    "E607": r"central stopped \(state=\d+, reason=\d+\)",
    "E609": r"central flags \d+",
    "E702": r"recording stale .*",
}


def _code(reason):
    if reason in _EXACT:
        return _EXACT[reason]
    return next(
        (code for code, pat in _DYNAMIC.items() if re.fullmatch(pat, reason)), "UNKNOWN"
    )


def _issue(code, **evidence):
    return {"code": code, "title": CODES[code], "evidence": evidence}


def _vector(data, start):
    if isinstance(data, (list, tuple)):
        values = data[start : start + 3]
        if len(values) == 3 and all(
            type(v) in (int, float) and math.isfinite(v) for v in values
        ):
            return list(values)
    return None


def _rest(sample, first):
    limits = {"wheel_rpm": 3.0, "speed_m_s": 0.01, "yaw_rad_s": 0.02}
    observed = {"limits": limits}
    if not sample:
        return observed
    if (
        first.get("t") is None
        or sample.get("t") != first["t"]
        or any(
            key in first and key in sample and first[key] != sample[key]
            for key in ("boot", "epoch")
        )
    ):
        return {**observed, "sample_mismatch": True}
    wheels = _vector(sample.get("drive"), 4)
    pose = _vector(sample.get("odometry"), 4)
    if wheels:
        observed.update(
            wheel_rpm=wheels,
            violating_units=[
                i for i, v in enumerate(wheels, 1) if abs(v) >= limits["wheel_rpm"]
            ],
        )
    if pose:
        observed.update(speed_m_s=math.hypot(*pose[:2]), yaw_rad_s=pose[2])
    return observed


def classify(result, sample=None, bag=None, fullrate=None):
    """Preserve the first stop even when OFF confirmation or recording later fails.

    sample must be the host tick at first_stop.t, not the terminal status.
    Supplemental files are optional. Their absence never proves a link fault.
    """
    result = result or {}
    first = result.get("first_stop") or (sample or {}).get("first_stop") or {}
    issues = []
    cause = first.get("cause")
    error = result.get("error")
    reasons = [
        reason
        for reason in (cause, error)
        if isinstance(reason, str) and reason and reason != "cycle complete"
    ]
    for reason in dict.fromkeys(reasons):
        # The host joins concurrent faults with ", ". Keep list/tuple fields intact.
        parts = re.split(
            r", (?=central |drive |IMU |peer |recording |recorder |bridge )", reason
        )
        for part in parts:
            code = _code(part)
            evidence = {"cause": part}
            if reason == cause:
                evidence.update(
                    {
                        k: first[k]
                        for k in (
                            "t",
                            "phase",
                            "state",
                            "boot",
                            "epoch",
                            "central_age_ms",
                            "drive_age_ms",
                            "imu_age_ms",
                            "control_missing",
                        )
                        if k in first
                    }
                )
            if code == "E321":
                evidence.update(_rest(sample, first))
            issues.append(_issue(code, **evidence))
    if result.get("off") is not True and not any(x["code"] == "E501" for x in issues):
        issues.append(_issue("E501", off=result.get("off")))
    if bag and bag.get("missing"):
        issues.append(_issue("E703", missing=bag["missing"]))
    if fullrate is not None:
        units = fullrate.get("units") or []
        bad = [i for i, u in enumerate(units, 1) if u.get("continuous") is not True]
        if bad or len(units) != 3 or fullrate.get("decoder_errors"):
            issues.append(
                _issue(
                    "E704",
                    units=bad,
                    unit_count=len(units),
                    decoder_errors=fullrate.get("decoder_errors"),
                )
            )
        failed = {
            str(i): u["not_enqueued"]
            for i, u in enumerate(units, 1)
            if u.get("not_enqueued")
        }
        if failed:
            issues.append(_issue("E705", counts=failed))
    if not reasons and result.get("completed") is not True:
        issues.insert(
            0, _issue("UNKNOWN", completed=result.get("completed"), cause=cause)
        )
    if not issues:
        issues.append(_issue("OK", completed=True, off=True))
    return {"primary": issues[0], "secondary": issues[1:]}
