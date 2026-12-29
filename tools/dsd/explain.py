"""host-bin/3 enums and masks. Drive reasons are compressed bit indices."""


def enum(names):
    return dict(enumerate(names.split()))


def bits(names):
    return {1 << i: name for i, name in enumerate(names.split())}


MASKS = {
    "drive_state": bits("OUTPUT FRESH AMT M1 M2 CAL STOPPED MISSING"),
    "degraded": {1: "J4_INCONSISTENT", 2: "PAIR_INCONSISTENT",
                 0x4000: "CLOCK_DEGRADED", 0x8000: "ESTIMATOR_FATAL"},
    "odom_quality": bits("VALID DEGRADED BIAS_OK STATIONARY"),
    "mismatch": bits("NO_HELLO STALE_HELLO TAG_MISMATCH BOOT_MISMATCH STALE_STATE"),
    "odom_fault_cause": bits("ODOM_INVALID IMU_INVALID GAP_50MS FUSION_FATAL"),
}
TABLES = {
    **MASKS,
    "op_state": enum("Off Starting Ready Running Stopping Fault"),
    "op_reason": enum("None StopRequested InputLost SourceChanged DriveLost SensorLost "
                      "Estop Configuration StartTimeout StopTimeout ClockInvalid"),
    "drive_fault": {0: "OK", 1: "INIT_MOTION/AMT", 2: "MOTORS", 3: "CAL",
                    4: "LIMITS", 9: "MISSING", 10: "TIMEOUT", 11: "BUS"},
    "rotation_phase": enum("None AwaitStart Preparing AwaitHold Aligning Spinning Braking Complete Aborted"),
    "rotation_error": enum("None Cancelled Unhealthy MissedDeadline SteerError WheelError "
                           "Displacement WrongYaw ChangedPeer InvalidCommand StartFailed"),
    "odom_tx_fault_reason": enum("None BUSY BUS_STATE ABORT NEXT_SLOT NO_RESULT RETRY_LIMIT LATE"),
}
LABELS = dict(op_state="中央運転状態", op_reason="中央停止理由", drive_state="駆動状態",
              drive_fault="駆動異常", degraded="推定器状態", odom_quality="測位品質",
              mismatch="駆動照合", rotation_phase="旋回段階", rotation_error="旋回中止理由",
              odom_fault_cause="測位異常履歴", odom_tx_fault_reason="測位送信異常履歴")
HINTS = {
    "TIMEOUT": ("駆動期限超過", "C620起動時間とPREPARE・指令周期を照合"),
    "INIT_MOTION/AMT": ("起動時の動きまたはAMT異常（符号1は共通）", "静止状態と舵角センサーを確認"),
    "TAG_MISMATCH": ("ファーム版不一致の可能性", "中央の期待タグと駆動の版を照合"),
    "Configuration": ("構成または下位異常", "各Driveのfaultとタグを照合"),
    "ESTIMATOR_FATAL": ("測位欠落またはIMU異常", "RAW周期と測位異常履歴を確認"),
    "Cancelled": ("操作取消または停止要求", "操作入力とSTOP時刻を照合"),
    "WheelError": ("車輪速度追従異常", "各輪の目標rpmと実測を比較"),
    "SteerError": ("操舵追従異常", "舵角目標・実測と固定状態を確認"),
    "StartTimeout": ("起動期限超過", "各C620の応答とReady時刻を確認"),
    "Fault": ("中央異常停止", "動力状態と停止理由を確認"),
    "InputLost": ("入力途絶", "操作器の接続と入力周期を確認"),
    "DriveLost": ("駆動応答途絶", "CAN3受信履歴と各駆動の給電を確認"),
    "SensorLost": ("測位応答途絶", "CAN1受信履歴とRAW周期を確認"),
    "Estop": ("非常停止", "現地の停止要因と動力遮断を確認"),
    "MOTORS": ("モーター応答異常", "C620の給電とCAN応答を確認"),
    "AMT": ("舵角センサー異常", "AMT接続と角度を確認"),
    "CAL": ("校正異常", "個体と校正データを照合"),
    "LIMITS": ("制限値異常", "駆動設定を照合"),
    "NO_HELLO": ("起動通知なし", "駆動の給電とCAN配線を確認"),
    "STALE_HELLO": ("起動通知の期限切れ", "駆動のHELLO周期を確認"),
    "BOOT_MISMATCH": ("起動番号不一致", "駆動再起動の有無を確認"),
    "STALE_STATE": ("状態更新途絶", "駆動状態の受信間隔を確認"),
    "BUS": ("バス異常", "CAN配線とエラーカウンタを確認"),
    "MISSING": ("応答欠落", "駆動の給電・CAN受信周期を確認"),
}


def name(kind, code):
    if code is None:
        return "?"
    table = TABLES[kind]
    if kind not in MASKS:
        return table.get(code, f"UNKNOWN({code})")
    names = [v for k, v in table.items() if k & code]
    if kind == "drive_state" and code & 24 == 24:
        names.append("MOTORS")
    unknown = code & ~sum(table)
    if unknown:
        names.append(f"UNKNOWN({unknown:#x})")
    return "|".join(names) or "NONE"


def decode(kind, code):
    label = name(kind, code)
    if kind == "drive_state":
        cause = "両モーター応答あり" if code & 24 == 24 else "両モーター応答未確認"
        action = "給電段階と出力・欠落ビットを照合"
    elif kind == "odom_quality":
        cause = "有効・バイアス確定" if code & 7 == 5 else "品質低下または未確定"
        action = "RAW周期と静止状態を照合"
    else:
        cause, action = next((HINTS[n] for n in label.split("|") if n in HINTS),
                             ("単独では原因未確定", LABELS[kind]+"の前後の変化を確認"))
    return dict(code=code, name=label, summary=LABELS[kind], cause=cause, action=action)
