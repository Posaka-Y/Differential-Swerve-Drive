"""Explain observed V3 conditions. No start/stop decisions or control interfaces."""

from tools.constants.robot_constants import SAFETY_LIMITS
from tools.trial_diagnostics.codes import classify

INPUT_MS = SAFETY_LIMITS["teleop_timeout_ms"]
STAGES = ("OFF", "始動準備", "READY", "走行", "停止中", "FAULT")
REASONS = {
    1: ("STOP_REQUESTED", "停止要求", "停止完了と新しい開始要求を確認"),
    2: ("INPUT_LOST", "操作入力が失効", "入力元を復旧し中立・解放後に再操作"),
    3: ("SOURCE_CHANGED", "操作元が変更された", "単一の操作元と新しい接続を確認"),
    4: ("DRIVE_LOST", "中央が駆動異常を検出", "3局のSTATE・版・起動番号を確認"),
    5: ("SENSOR_LOST", "中央が測位異常を検出", "F405の組受信・IMU・診断を確認"),
    6: ("ESTOP", "非常停止系統の遮断", "安全確保後に非常停止回路・USB fault_N・中央時計を確認"),
    7: (
        "CONFIGURATION",
        "設定・通信または中央内部異常",
        "CAN3送信失敗・Bus-Off、駆動指令、版と制御周期を確認",
    ),
    8: ("START_TIMEOUT", "始動期限超過", "PREPARE・3局の応答・中立を確認"),
    9: ("STOP_TIMEOUT", "停止確認期限超過", "出力OFFと物理静止を別々に確認"),
    10: ("CLOCK_INVALID", "中央時計が無効", "中央の時計と同期を点検"),
}
DRIVE = {
    1: ("始動時の動き／AMT", "静止と舵角センサーを確認"),
    2: ("モーター応答異常", "C620応答期限切れ・温度80 °C以上・ローター絶対値10000 rpm以上を確認"),
    3: ("未校正", "校正と原点を照合"),
    4: ("指令・回転の限界超過", "絶対値で舵角偏差120°超・輪速指令1406 rpm超・ローター10000 rpm以上を確認"),
    9: ("軌道欠落", "TRAJECTORYとCOMMITの受信順を確認"),
    10: ("指令期限超過", "COMMITの進行と駆動周期を確認"),
    11: ("CAN異常", "CANのBus-Off・TECと送信結果を確認"),
}


class InputLatch:
    """Samples and explicit events are different evidence. Never generate a start."""

    def __init__(self):
        self.sample = {}
        self.at = None
        self.down = None
        self.event = "未観測"
        self.event_code = "UNOBSERVED"
        self.event_at = self.arm_at = None
        self.edges = 0
        self.duration = None
        self.released = self.held = False
        self.need_r1_neutral = False

    def observe(self, sample, now):
        p = dict(sample)
        seq = p.get("seq")
        if (
            seq is not None
            and self.sample.get("seq") is not None
            and seq <= self.sample["seq"]
            and p.get("connected", True)
            and self.sample.get("connected", True)
            and self.sample.get("source_boot") == p.get("source_boot")
        ):
            return  # stale retransmission cannot refresh age or manufacture a press
        previous = self.sample
        age = p.get("age_ms") or 0
        new_link = (
            not previous.get("connected", False)
            or p.get("source_boot") != previous.get("source_boot")
            or self.at is None
            or round((now - self.at) * 1000) >= INPUT_MS
        )
        if new_link:
            self.released = self.held = False
            self.down = None
        self.at = now - age / 1000
        self.sample = p
        if not p.get("connected") or not 0 <= age < INPUT_MS:
            self.released = self.held = False
            self.down = None
            self.event_code = "LINK_LOST"
            self.event, self.event_at = "切断／期限外", now
            return
        if p.get("r1") is False:
            self.need_r1_neutral = True
        elif p.get("r1") and p.get("neutral"):
            self.need_r1_neutral = False
        pressed = p.get("options")
        extra = p.get("extra") or p.get("l1") or p.get("pad_r1") or p.get("circle")
        if p.get("options_event") and pressed is False:
            self.event_code = "UNSAMPLED"
            self.duration = p.get("duration_ms")
            self.event, self.event_at = "押下記録あり・標本に押下なし（取りこぼし候補）", now
        elif pressed and (new_link or not previous.get("options")):
            self.down, self.duration = now, None
            self.event_at = now
            if new_link:
                self.event_code = "HELD"
                self.held = True
                self.event = "接続／観測開始時に押下中・解放未確認"
            elif not self.released or extra or not p.get("neutral"):
                self.event_code = "INHIBITED"
                cause = "R1併用" if p.get("pad_r1") else "他ボタン併用" if extra else "中立・解放条件不成立"
                self.event = "押下時 " + cause
            else:
                self.event_code = "EDGE"
                self.edges += 1
                self.event = "新規押下を観測（ARM受理は別）"
        elif pressed is False and self.down is not None:
            self.duration = round((now - self.down) * 1000, 2)
            self.down = None
            if self.duration < 20 and self.event_code == "EDGE":
                self.event_code = "SHORT"
                self.event = "短押しを観測・ARM受理は別"
                self.event_at = now
        if pressed is False:
            self.held = False
        self.released = bool(pressed is False and p.get("neutral") and not extra)

    def view(self, now):
        def age(t):
            return None if t is None else round((now - t) * 1000)

        fresh = self.at is not None and 0 <= age(self.at) < INPUT_MS
        return dict(
            {k: v for k, v in self.sample.items() if k != "source_boot"},
            need_r1_neutral=self.need_r1_neutral,
            age_ms=age(self.at),
            event=self.event,
            event_code=self.event_code,
            edges=self.edges,
            event_age_ms=age(self.event_at),
            arm_age_ms=age(self.arm_at),
            duration_ms=self.duration,
            released=self.released and fresh,
            held=self.held and fresh,
            observed=self.at is not None,
        )


def diagnose(c, units, flight):
    """Stable priority order. Distinguish power state, latches, missing evidence and warnings."""
    trial, mission = flight["trial"], flight["mission"]
    pad, loc = flight["input"], flight["localization"]
    active = c["fresh"]
    state = c.get("op_state") if active else None
    phase = trial.get("phase")
    multi = bool(flight["profile"] == "multi" or trial.get("preset") or trial.get("scenario") == "multi")
    collecting = mission.get("active_route") == "collect"
    request = (
        "回収"
        if collecting
        else "自動往復"
        if multi
        else "試験"
        if trial
        else mission.get("active_route")
        or flight.get("request")
        or ("手動" if flight["profile"] == "manual" else "要求未観測")
    )
    stage = STAGES[state] if type(state) is int and 0 <= state < len(STAGES) else "中央状態不明"
    if phase or mission.get("state"):
        stage += " / " + str(phase or mission["state"])
    blocks = []
    notes = []

    def add(priority, code, reason, resume, source="中央", evidence=None):
        blocks.append(
            {
                "priority": priority,
                "code": code,
                "reason": reason,
                "resume": resume,
                "source": source,
                "evidence": evidence,
            }
        )

    reason = c.get("op_reason") if active else None
    if active and (c.get("estop_n") == 1 or reason == 6):
        add(0, *REASONS[6])
    if not active:
        add(
            3,
            "CENTRAL_STALE",
            "中央状態が未受信／失効",
            "接続と新しいSTATE_FASTを確認",
            evidence=c["age_ms"],
        )
    if active and (c.get("bus_off_mask") or c["psr"]["bo"]):
        add(2, "BUS_OFF", "CAN Bus-Off", "送受信系統と再接続後の状態を点検", evidence=c.get("bus_off_mask"))
    if active:
        if flight["battery_latched"]:
            add(
                5,
                "BATTERY_CRITICAL",
                "低電圧による停止保持（推定）",
                "電池と両系統の電圧を確認。解除は21.3 V以上",
                "電源",
            )
        if reason in REASONS and reason != 6:
            if state in (4, 5):
                add(15 if state == 5 else 31, *REASONS[reason], evidence=reason)
            elif state == 0 and reason in (8, 9):
                code, title, fix = REASONS[reason]
                add(73, code, "前回 " + title, fix, evidence=reason)
            else:
                notes.append("直近の中央理由 " + REASONS[reason][1])
        elif state == 5 and reason != 6:
            add(15, "FAULT", "中央FAULT", "詳細な停止理由を照合")
        if state == 4:
            add(30, "STOPPING", "停止処理中", "停止完了を確認。開始予約なし")
        if c.get("motor_en") == 0:
            add(90, "MOTOR_OFF", "動力出力OFF", "開始条件と今回の要求を確認。自動再始動なし")
        if c.get("peer_mask") is not None and c["peer_mask"] & 15 != 15:
            missing = [n for i, n in enumerate(("U1", "U2", "U3", "F405")) if not c["peer_mask"] & (1 << i)]
            add(
                14,
                "PEER_MISSING",
                "局照合不成立 " + " ".join(missing),
                "HELLO・版・boot・最新状態を確認",
                evidence=c["peer_mask"],
            )
        flags = c.get("degraded_flags") or 0
        for bit, name, title in (
            (0x8000, "ESTIMATOR_FATAL", "推定器の停止保持"),
            (0x4000, "CLOCK_DEGRADED", "時計異常"),
            (3, "DEGRADED", "測位不整合"),
        ):
            if flags & bit:
                if bit == 3 and not trial:
                    notes.append("測位不整合 " + str(flags & bit))
                else:
                    add(8, name, title, "診断と正常標本の連続復帰を確認", evidence=flags)
        # raw_age_ms is Central's age at diagnostic capture, not browser elapsed time.
        age = c.get("odom_age_ms", c.get("raw_age_ms"))
        if age is not None and age >= 30:
            add(
                9, "ODOM_STALE", f"測位更新が{age} ms停止", "F405のWHEELS・有効な組の更新を確認", "測位", age
            )
        quality = c.get("quality")
        if (
            quality is not None
            and quality & 5 != 5
            or c.get("raw_finite") == 0
            or c.get("imu_valid") == 0
            or flight.get("imu_valid") is False
        ):
            add(
                9,
                "IMU_INVALID",
                "IMU／測位品質不成立",
                "新しいVALID・BIAS_OKと有限値を確認",
                "測位",
                quality,
            )
        if (
            flight.get("drop_window")
            or flight["odom_link_lost"]
            or c.get("odom_tx_drops") == 65535
            or (c.get("odom_link_age_ms") or 0) >= 1000
        ):
            add(
                10,
                "ODOM_LINK",
                "測位診断失効・破棄増加または飽和",
                "同一bootで診断鮮度と破棄の推移を確認",
                "測位",
            )
        if c.get("odom_fault_cause") or c.get("odom_tx_drops"):
            notes.append(
                f"測位履歴 初回原因 {c.get('odom_fault_cause', '—')} / 破棄累計 {c.get('odom_tx_drops', '—')}"
            )
    powered = state in (1, 2, 3, 4)
    for unit in units:
        key = f"U{unit['unit_id']}"

        def drive(code, label, fix, value=None, priority=7, key=key):
            add(priority, key + "_" + code, key + " " + label, fix, "駆動", value)

        if active and unit.get("mismatch"):
            bits = unit["mismatch"]
            causes = [
                s
                for i, s in enumerate(("HELLOなし", "HELLO失効", "版", "boot", "STATE≧30 ms"))
                if bits & 1 << i
            ]
            drive("MISMATCH", "・".join(causes) or "照合不成立", "局の版と受信状態を確認", bits)
        if not unit["state_fresh"]:
            if powered:
                drive("STALE", "駆動状態が未受信／失効", "最新の駆動状態を確認", unit["state_age_ms"], 18)
            continue
        s = unit["state"] or {}
        bits = s.get("unit_state", s.get("status_flags"))
        history = state == 0
        previous = []
        if unit.get("fault_code"):
            code = unit["fault_code"]
            label, fix = DRIVE.get(code, (f"異常 {code}", "駆動診断を確認"))
            if history:
                previous.append(f"{label}（{code}）")
            else:
                drive("FAULT", label, fix, code)
        elif s.get("error_flags"):
            drive("ERROR", "・".join(s["error_list"]) or "駆動異常", "駆動診断を確認", s["error_flags"])
        if bits is not None and bits & 64:
            if history:
                previous.append("停止保持")
            elif state == 5 and reason != 6:
                notes.append(key + " 中央の遮断に伴う停止保持")
            elif reason == 6:
                drive("ESTOP", "停止保持", "非常停止系統と新しいPREPAREを確認", bits, 1)
            elif powered:
                drive("STOPPED", "停止保持", "中央の遮断理由とPREPAREを確認", bits)
        if bits is not None and bits & 128:
            if history:
                previous.append("軌道欠落・制動")
            else:
                drive("MISSING", "軌道欠落・制動", "指令更新とCOMMITを確認", bits)
        if previous:
            notes.append(f"{key} 前回の停止理由 {'・'.join(previous)}。次の始動要求でPREPARE受理時に解除")
        if bits is None:
            continue
        if "unit_state" in s and bits & 36 != 36:
            drive("CAL_AMT", "AMT／校正未成立", "舵角と校正状態を確認", bits)
        if powered and bits & 24 != 24:
            drive("MOTORS", "M1/M2応答待ち", "給電後のC620応答を確認", bits, 24)
        if state in (2, 3) and not bits & 1:
            drive("OUTPUT", "V2_OUTPUT未成立", "出力許可・epochと指令適用を確認", bits, 23)

    fault = trial.get("reason") or trial.get("error")
    if trial.get("first_stop") and trial["first_stop"].get("cause") not in (None, "cycle complete"):
        fault = trial["first_stop"]["cause"]
    probe = trial.get("polarity_phase")
    if fault == "POLARITY_ACK timeout" and flight["ack_seen"]:
        add(
            11,
            "PROBE_ACK_NOT_STILL",
            "極性ACKは受信済み・静止条件との同時成立を確認できず",
            "ACK到着時のREADYと各輪の絶対値3 rpm以下を確認",
            "ホスト",
        )
    elif flight.get("ack_timeout") or fault == "POLARITY_ACK timeout":
        add(
            11, "PROBE_TIMEOUT", "極性ACKが400 ms超未観測", "SETと同じboot・epoch・maskのACKを確認", "ホスト"
        )
    elif probe and probe != "DONE" or phase == "polarity" or flight.get("probe_pending"):
        if probe == "ABORT" or fault:
            timeout = "timeout" in str(fault).lower()
            add(
                11,
                "PROBE_TIMEOUT" if timeout else "PROBE_ABORT",
                "極性確認中止 " + str(fault or probe),
                "検証結果と同一boot・epochのACKを照合",
                "ホスト",
            )
        else:
            add(
                50,
                "PROBE_PENDING",
                "極性確認中 " + str(probe or "ACK待ち"),
                "検証・静止と今回のACKを確認",
                "ホスト",
            )
    if fault or phase == "aborted":
        first = trial.get("first_stop") or {}
        issue = classify({"first_stop": first, "error": fault, "off": True})["primary"]
        cause = first.get("cause") or fault or "中止理由不明"
        add(
            19 if state == 5 and reason in REASONS else 12,
            "HOST_ABORT",
            "試験中止 " + str(cause),
            "停止時の記録と出力OFFを確認。自動再開なし",
            "ホスト",
            issue["code"],
        )
    if mission.get("reason") in ("central_timeout", "run_timeout", "permission_lost"):
        add(17, "MISSION_STOP", "競技停止 " + mission["reason"], "接続と今回の運転世代を照合", "ホスト")
    if collecting and mission.get("state") == "RUN_ROUTE" and not mission.get("target_track_id"):
        if flight.get("color_received") is False:
            add(45, "CAMERA_COLOR", "カメラの色が未受信", "カメラノード起動と自色設定を確認", "知覚")
        else:
            add(46, "TARGET_WAIT", "自色の球を未選択", "対象・色・位置の更新を確認", "知覚")
    needs_map = (
        trial.get("requires_full") or mission.get("requires_full") or mission.get("frame_id") == "map"
    )
    if not loc.get("full") or needs_map and not loc.get("planner_fresh"):
        if needs_map:
            add(
                41,
                "FULL_EXPIRED",
                "地図位置FULL未成立／失効",
                "地図・走査と最新の全軸拘束を確認",
                "測位",
                loc.get("age_ms"),
            )
        elif loc.get("age_ms") is not None:
            notes.append("FULL未成立／失効（地図走行の条件）")

    upper = c.get("upper") or {}
    dm = c.get("upper_dm") or {}
    if dm.get("fresh") and dm.get("drive_ok") is False and powered:
        add(32, "UPPER_HOLD", "上半身の静止保持未確認", "上半身の状態とdrive_okを確認", "上半身")
    u = dm if dm.get("fresh") else upper
    if u.get("fresh"):
        limits = u.get("limits", u.get("limit_flags", 0)) or 0
        if u.get("error"):
            add(16, "UPPER_ERROR", str(u["error"]), "上半身の停止記録を確認", "上半身")
        if u.get("guard_active") or u.get("guard"):
            add(33, "UPPER_GUARD", "Z-R干渉ガード", "可動域と干渉の解消を確認", "上半身")
        if u.get("homed") is False:
            if state == 3:
                notes.append("上半身の原点未確立")
            else:
                add(80, "NOT_HOMED", "上半身の原点未確立", "READYで原点出しの段階と完了報告を確認", "上半身")
        if limits:
            names = [n for i, n in enumerate(("Z上限", "R収納", "Z下限", "R伸展")) if limits & (1 << i)]
            label = "上半身 " + "・".join(names)
            if state == 3:
                notes.append(label)
            else:
                add(82, "UPPER_LIMIT", label, "該当方向と原点出し段階を照合", "上半身", limits)

    observed = pad["observed"]
    stale = observed and (not pad.get("connected") or not 0 <= pad["age_ms"] < INPUT_MS)
    command_age = pad.get("command_age_ms")
    if active and c.get("command_age_ms") is not None:
        command_age = c["command_age_ms"]
    if (
        stale
        or pad.get("command_connected") is False
        or (command_age is not None and not 0 <= command_age < INPUT_MS)
    ):
        add(
            20,
            "COMMAND_STALE",
            "操作元切断／指令失効",
            "入力元・連番・150 ms未満の新規標本を確認",
            "操作",
            command_age if command_age is not None else pad["age_ms"],
        )
    if observed and not stale:
        if pad.get("circle"):
            add(4, "CIRCLE", "○停止が優先", "停止完了とボタン解放を確認", "操作")
        if not pad.get("neutral", True) and (multi or state in (0, 1) or pad.get("options")):
            add(36, "NON_NEUTRAL", "スティックが非中立", "中立と解放後に新しい押下が必要", "操作")
        if pad.get("pad_r1") and (multi or state == 0 or pad.get("options")):
            add(35, "R1_INHIBIT", "物理R1が余分な入力", "R1を解放。開始は中立でOptions単独", "操作")
        if (pad.get("extra") or pad.get("l1")) and (multi or state == 0 or pad.get("options")):
            add(35, "EXTRA_BUTTON", "他ボタン／十字入力あり", "余分な入力を解放", "操作", pad.get("extra"))
        if pad["held"] and state == 0:
            add(37, "OPTIONS_HELD", "初回からOptions押下中", "中立で一度解放後、新規押下を確認", "操作")
        if (
            state == 2
            and not multi
            and pad.get("r1")
            and pad.get("need_r1_neutral")
            and not pad.get("neutral")
        ):
            add(36, "R1_NEUTRAL", "R1再保持後の中立未確認", "スティックの中立標本を確認", "操作")
        if state == 2 and not multi and pad.get("r1") is False and not pad.get("l1") and not probe:
            add(52, "R1_WAIT", "走行許可R1なし", "手動は中立でR1。自動往復は物理R1不要", "操作")
    if state == 0 and flight["preparing"] and not reason:
        stage = "OFF / PREPARING"
        add(21, "PREPARING", "始動要求は受理済み・3局のREADY待ち", "始動期限は4秒。再押下不要", "駆動")
    elif state == 0 and phase not in ("aborted", "complete", "stopping", "arming"):
        if (
            pad.get("event_age_ms") is not None
            and pad["event_age_ms"] < 2000
            and pad["event_code"] == "UNSAMPLED"
            and (pad["arm_age_ms"] is None or pad["arm_age_ms"] > pad["event_age_ms"])
        ):
            add(39, "MISSED_EDGE", "Options短押し取りこぼし候補", "押下記録とARM要求を照合", "操作")
        if pad.get("event_code") == "INHIBITED" and pad["event_age_ms"] < 2000:
            add(40, "OPTIONS_INHIBITED", pad["event"], "中立と全解放を確認", "操作")
        if pad.get("arm_age_ms") is not None and pad["arm_age_ms"] < INPUT_MS:
            add(74, "ARM_PENDING", "ARM要求送出・中央の遷移待ち", "epochとSTARTINGへの遷移を確認", "操作")
        else:
            add(
                75,
                "OPTIONS_WAIT",
                "新しいOptions／ARM待ち" if observed else "開始要求の受付は未確認",
                "中立・解放後の新規押下とARMを確認",
                "操作",
            )
    if pad.get("event_code") == "UNSAMPLED":
        notes.append("監視側の短押し記録。操作側が見逃したかはARMと照合")
    if flight["physical_lost"]:
        notes.append("物理入力の監視が停止。指令の標本で判定")
    if not observed or "pad_r1" not in pad:
        notes.append("物理入力未観測。標本間の短押しは判別不可")
    blocks.sort(key=lambda b: b["priority"])
    if blocks:
        first = blocks[0]
    elif state == 2 and (not observed or pad.get("r1") is None):
        first = {"reason": "操作入力／許可R1が未観測", "resume": "操作元と入力標本の記録を確認"}
    else:
        first = {"reason": "観測範囲に阻害理由なし", "resume": "運転許可は中央の状態を確認"}
    return {
        "request": request,
        "stage": stage,
        "reason": first["reason"],
        "resume": first["resume"],
        "banner": " ｜ ".join((str(request), stage, first["reason"], first["resume"])),
        "blockers": blocks,
        "notes": notes,
        "input": pad,
        "multi": multi,
    }
