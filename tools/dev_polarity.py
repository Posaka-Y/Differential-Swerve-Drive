"""V3 adapter for the December 17 ground polarity probe. No hardware I/O."""
import json
import math
from pathlib import Path
from types import SimpleNamespace

from tools.constants.robot_constants import CONSTANTS_HASH, DRIVE, DRIVE_INSTALLATION
from tools.link import dsd_link as wire
from tools.linux import drive_polarity_probe as old

CACHE = Path.home() / ".cache/dsd-drive-polarity-v3.json"
BASE = [m["wheel_sign"] for m in DRIVE_INSTALLATION]
RPM = DRIVE["module_radius_m"] * 60 / (math.tau * DRIVE["wheel_radius_m"])
TANGENT = 902 << 6


def mask_of(units):
    return sum(1 << (unit - 1) for unit in units)


def cache_key(session, boot_id):
    if not boot_id or not session.peers or session.peer_mask & 7 != 7:
        return ""
    # Replacing or power cycling a drive also invalidates the correction.
    return json.dumps([boot_id, session.tag, CONSTANTS_HASH, DRIVE_INSTALLATION,
                       session.peers[1:4], session.peers[5:8]], sort_keys=True)


class Calibration:
    """Each arm epoch starts at the installed signs; only the central applies flips."""

    def __init__(self, ground=False, force=False, path=CACHE, emit=print, boot_id=None):
        self.ground = ground or force
        self.force = force
        self.path = Path(path)
        self.emit = emit
        self.boot_id = old.current_boot_id() if boot_id is None else boot_id
        self.reset()

    def reset(self):
        self.phase = "OFF"
        self.active = False
        self.key = None
        self.request = None
        self.probe = None
        self.last_drive = None
        self.previous_fresh = None
        self.last_time = None
        self.last_pose_time = None
        self.still = None
        self.ack_mask = None
        self.mask = 0
        self.elapsed = 0.
        self.command = 0.
        self.released = False

    def enter(self, phase, now):
        self.phase = phase
        self.since = now
        self.still = None
        self.request = None
        self.emit(dict(event="calibration", phase=phase, mask=self.mask))

    def stop(self, s, reason):
        if self.phase != "ABORT":
            self.emit(dict(event="polarity_abort", reason=reason))
            self.phase = "ABORT"
            self.active = False
            s.released = False
        return s.teleop(wire.CONNECTED | wire.CIRCLE)

    def begin(self, s, now):
        self.key = cache_key(s, self.boot_id)
        self.identity = (s.boot, s.epoch, s.peers[1:4] if s.peers else None)
        flips = None
        if self.force:
            self.path.unlink(missing_ok=True)
        elif self.key:
            try:
                flips = old.load_cache(self.path, self.key, BASE)
            except (AttributeError, TypeError):
                pass
            if flips is not None and (any(type(u) is not int for u in flips) or len(set(flips)) != len(flips)):
                flips = None
        if flips is not None:
            self.mask = mask_of(flips)
            self.emit(dict(event="polarity_cache_loaded", flipped_units=flips))
        elif not self.ground:
            self.enter("MANUAL", now)
            return
        else:
            if not self.key:
                raise RuntimeError("駆動3台の識別情報が未取得")
            self.probe = old.PolarityProbeController(emit_fn=self.emit, set_flips_fn=self.set_flips)
            self.probe.omega = min(old.PROBE_OMEGA_RAD_S, s.speed / DRIVE["module_radius_m"])
            if self.probe.omega * RPM < old.PROBE_MIN_CMD_RPM:
                raise RuntimeError("校正には12 rpm以上の上限が必要")
        self.enter("SYNC", now)

    def set_flips(self, units):
        self.mask = mask_of(units)

    def poll(self, s, now, reading):
        # Do not accept a held trigger on attachment or after a failed run.
        if not s.state or s.state[0] not in (2, 3):
            if self.phase != "OFF":
                if self.active:
                    self.emit(dict(event="polarity_abort", reason="中央停止"))
                self.reset()
            return None
        try:
            if self.phase == "OFF":
                if s.state[0] != 2:
                    raise RuntimeError("準備完了から開始してください")
                self.begin(s, now)
            if self.phase == "MANUAL":
                return None
            if self.phase == "ABORT" or reading is None:
                raise RuntimeError("入力途絶")
            options, r1, circle, axes = reading
            if circle or options or any(axes) or (self.active and not r1):
                raise RuntimeError("操作による中止")
            if (s.boot, s.epoch, s.peers[1:4] if s.peers else None) != self.identity:
                raise RuntimeError("運転世代または駆動起動番号が変化")
            return self.update(s, now, r1)
        except (RuntimeError, OSError) as exc:
            return self.stop(s, str(exc))

    def update(self, s, now, r1):
        def pad(omega=0., tangent=False):
            flags = wire.CONNECTED | (wire.R1 if self.active else 0)
            if tangent:
                flags |= TANGENT
            elif not omega:
                flags |= wire.NEUTRAL
            return s.teleop(flags, omega=omega)

        d, od, raw = s.status, s.odometry, s.imu_odom_raw
        if (not d or not od or now - s.last_rx >= 100 or now - s.drive_at >= 100
                or abs(od[0]-d[0]) >= 100000 or not all(map(math.isfinite, d[1:7]))):
            raise RuntimeError("輪の状態が古い")
        if self.last_time is not None and now - self.last_time >= 100:
            raise RuntimeError("校正周期超過")
        self.last_time = now
        if self.active:
            if (not raw or now - s.imu_at >= 100 or abs(od[0]-raw[0]) >= 100000
                    or raw[-1] & 7 != 5 or s.state[3] or s.peer_mask != 15
                    or not all(map(math.isfinite, od[1:])) or any(d[16:19])
                    or any(v & 0x3d != 0x3d for v in d[13:16])):
                raise RuntimeError("校正に必要な測位または駆動状態を確認できません")
            x, y, yaw = self.origin
            if (math.hypot(od[1]-x, od[2]-y)*1000 >= old.PROBE_MAX_MOVE_MM or
                    abs(math.degrees(od[3]-yaw)) >= old.PROBE_MAX_YAW_DEG):
                raise RuntimeError("校正の移動・旋回上限")
        if self.previous_fresh is not None and now-self.previous_fresh >= 100:
            raise RuntimeError("校正の標本が更新されていません")
        fresh = self.last_drive != d[0] and self.last_pose_time != od[0]
        rpm = max(map(abs, d[4:7]))
        still = rpm <= old.BRAKE_STILL_RPM
        if fresh:
            dt = (now-self.previous_fresh)/1000 if self.previous_fresh is not None else 0.
            self.previous_fresh = now
            if self.last_drive is not None and not 0 < d[0]-self.last_drive < 100000:
                raise RuntimeError("駆動時刻の不連続")
            self.last_drive = d[0]
            self.last_pose_time = od[0]
        if self.phase == "SYNC":
            if now - self.since > 1500:
                raise RuntimeError("中央の極性応答なし。対応版と静止を確認")
            if self.request and s.polarity_ack == self.request:
                self.ack_mask = self.mask
                self.enter("RUN" if self.active else "WAIT" if self.probe else "MANUAL", now)
                return pad()
            if s.state[0] == 2 and still and (not self.request or od[0]-self.request[2] >= 100000):
                self.request = (s.boot, s.epoch, od[0], self.mask)
                return pad() + s.frame(wire.POLARITY_SET, *self.request)
            return pad()
        if self.phase == "WAIT":
            if not r1:
                self.released = True
            if r1 and self.released:
                self.active = True
                self.origin = od[1:4]
                self.enter("ALIGN", now)
            return pad()
        if not fresh:
            return pad(self.command, self.phase == "ALIGN")
        tangent = all(abs(math.remainder(a-90, 180)) <= old.PROBE_STEER_TOL_DEG for a in d[1:4])
        if self.phase == "ALIGN":
            if now - self.since > old.TRIAL_ALIGN_TIMEOUT_S * 1000:
                raise RuntimeError("接線への整列が未完了")
            if not (tangent and still):
                self.still = None
            elif self.still is None:
                self.still = now
            elif now - self.still >= 150:
                self.enter("RUN", now)
            return pad(tangent=True)
        if self.phase == "BRAKE":
            if now - self.since > old.BRAKE_MAX_S * 1000:
                raise RuntimeError("符号切替前に静止せず")
            if not still:
                self.still = None
            elif self.still is None:
                self.still = now
            elif now-self.still >= 100 and now-self.since >= old.BRAKE_MIN_S*1000:
                self.enter("SYNC" if self.mask != self.ack_mask else "RUN", now)
            return pad()
        if not tangent:
            raise RuntimeError("接線方向から逸脱")
        # The 180-degree IK branch may differ between wheels. Project the
        # signed expected speed onto the actual local rolling direction.
        cmd = {}
        for i, m in enumerate(DRIVE_INSTALLATION):
            angle = d[1+i] - m["front_local_deg"] - m["position_deg"]
            sign = m["wheel_sign"] * (-1 if self.mask & (1 << i) else 1)
            cmd[i+1] = self.command * RPM * sign * math.sin(math.radians(angle))
        self.elapsed += dt
        pose = SimpleNamespace(yaw_deg=math.degrees(self.origin[2] if self.probe.phase == "IDLE" else od[3]))
        probe = self.probe
        probe.observe_wheels(self.elapsed, cmd, dict(enumerate(d[4:7], 1)), math.degrees(od[6]), True)
        previous = probe.phase
        twist = probe.step(self.elapsed, True, True, pose)
        if probe.phase == "DONE":
            if (not still or abs(math.degrees(od[6])) >= old.PROBE_MIN_YAW_RATE_DEGPS
                    or self.mask != self.ack_mask or cache_key(s, self.boot_id) != self.key):
                raise RuntimeError("校正後の静止または照合が未確認")
            old.save_cache(str(self.path), self.key, BASE, probe.flipped_units)
            handoff = pad()  # preserve the held R1 through neutral handoff
            self.force = self.active = False
            self.enter("MANUAL", now)
            return handoff
        self.command = twist[2]
        if self.mask != self.ack_mask or (probe.phase == "VERIFY" and previous != "VERIFY"):
            self.command = 0.
            self.enter("BRAKE", now)
        return pad(self.command)
