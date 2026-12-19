"""Upper body over its own USB-CAN link: power-up, safe-order homing, hold and manual moves.

The central V3 no longer drives the upper body (2026-12-19 decision); this host loop owns it and
provides the drive/upper interlock: manual or homing motion only while the central is Ready and
the base has been still, and `drive_ok` only once the upper body holds still (Z, R and gripper).

Pure logic around an UpperClient-like object; one client exchange per step() (about 50 Hz).
Positions: "abs" = MCU encoder mm, "homed" = mm above the Z/R minimum switch, "fw" = firmware
frame mm (z: URDF z_m[0], r: URDF r_m[0] at the minimum switch), as on /state/upper.

Central link states: unknown (no fresh /central/state) keeps everything as is but forbids
driving and motion; only a fresh "coil off" report resets the controller, which is also the only
way out of FAULT (the next Options/ARM then powers and enables again).
"""

from dataclasses import dataclass, field

from .client import ACTIVE, TAG

OFF, SETTLING, ENABLING, IDLE, HOMING, HOLD, MANUAL, FAULT = (
    "off", "settling", "enabling", "idle", "homing", "hold", "manual", "fault")
# Same order as 12/17: Z max (away from the chassis), R min, Z min, park Z high, R max, park R.
HOMING_STEPS = ("z_max", "r_min", "z_min", "park_z", "r_max", "park_r")
STEP_TIMEOUT_S = {"z_max": 8.0, "r_min": 8.0, "z_min": 8.0, "park_z": 6.0, "r_max": 8.0, "park_r": 5.0}
STILL_MM_S = 5.0          # |vel| below this counts as holding still
STILL_FOR_S = 0.1
GOAL_TIMEOUT_S = 0.06     # three teleop samples: a released L1 stops motion within ~60 ms
POWER_SETTLE_S = 4.0      # 12/17 runner waited 3.8 s after the relay before enabling
R_STOWED_MM = 5.0
R_READY_MM = 20.0
Z_PARK_BELOW_TOP_MM = 25.0
CLEAR_MARGIN_MM = 5.0     # > Z park tolerance (2.5 mm)
SERVO_US = {True: 500, False: 1600}  # close / open, 12/17 measurement


@dataclass
class Inputs:
    now: float
    link_ok: bool            # fresh /central/state
    powered: bool            # central coil on (Starting/Ready/Running/Stopping)
    ready: bool              # central Ready (not driving)
    base_still: bool         # fresh odometry, still for >= 100 ms (node filter)
    goal: dict | None = None  # {"t", "z_fw", "r_fw", "grip" (0 keep, 1 close, 2 open), "home"}


@dataclass
class Status:
    state: str = OFF
    homed: bool = False
    guard: bool = False
    drive_ok: bool = True
    z_fw: float | None = None
    r_fw: float | None = None
    grip: int = 1
    error: str = ""
    tel: dict = field(default_factory=dict)


class UpperController:
    def __init__(self, client, z_lo_fw, r_lo_fw, z_clear_below_top_mm=Z_PARK_BELOW_TOP_MM):
        self.c = client
        self.z_lo, self.r_lo = z_lo_fw, r_lo_fw
        self.clear_below_top = z_clear_below_top_mm
        self._reset()

    def _reset(self):
        self.st = Status()
        self.powered_at = None
        self.homing_step = 0
        self.step_started = 0.0
        self._drop_origins()
        self.hold_z = self.hold_r = None
        self.close = True
        self.still_since = None
        self.mode = {"z": None, "r": None}

    def _drop_origins(self):
        self.z_min = self.z_max = self.r_min = self.r_max = None
        if hasattr(self, "st"):
            self.st.homed, self.st.z_fw, self.st.r_fw = False, None, None

    # --- helpers -------------------------------------------------------------------------
    def _homed_z(self, tel):
        return tel["z_pos"] - self.z_min

    def _homed_r(self, tel):
        return tel["r_pos"] - self.r_min

    def _z_clear(self):
        return (self.z_max - self.z_min) - self.clear_below_top

    def _set_mode(self, z_mode, r_mode):
        for axis, mode in (("z", z_mode), ("r", r_mode)):
            if self.mode[axis] != mode:
                extra = {}
                if mode == 4:
                    extra = {"accel": 1400, "max_vel": 2500} if axis == "z" else {"accel": 1500, "vmax": 2500}
                self.c.apply(axis, {"mode": mode, **extra})
                self.mode[axis] = mode

    def _rzs(self, z, r):
        tel = self.c.rzs(z, r, self.close)
        if (tel["z_state"], tel["r_state"], tel["s_state"]) != (ACTIVE, ACTIVE, ACTIVE):
            raise RuntimeError(f"axis stopped: z{tel['z_state']} r{tel['r_state']} s{tel['s_state']}")
        self.st.tel = tel
        if self.z_min is not None and self.r_min is not None:
            self.st.z_fw = self.z_lo + self._homed_z(tel)
            self.st.r_fw = self.r_lo + self._homed_r(tel)
        self.st.grip = 1 if tel["s_us"] <= 1050 else 2
        return tel

    def _zero_velocity(self):
        self._set_mode(2, 2)
        return self._rzs(0, 0)

    def _hold_position(self):
        self._set_mode(4, 4)
        return self._rzs(self.hold_z * 10.0, self.hold_r * 10.0)

    def _latch_hold(self, tel):
        self.hold_z, self.hold_r = tel["z_pos"], tel["r_pos"]

    def _fresh(self, i):
        return i.goal is not None and 0 <= i.now - i.goal["t"] < GOAL_TIMEOUT_S

    def _quiet_motion(self):
        """Hold or stop the axes without new motion (link unknown or permission lost)."""
        if self.st.state in (HOMING, IDLE):
            if self.st.state == HOMING:
                self._drop_origins()
                self.st.state, self.st.error = IDLE, "homing interrupted"
            self._zero_velocity()
        elif self.st.state in (HOLD, MANUAL):
            if self.st.state == MANUAL:
                self._latch_hold(self.st.tel)
                self.st.state = HOLD
            self._hold_position()

    # --- main step ----------------------------------------------------------------------
    def step(self, i: Inputs) -> Status:
        try:
            return self._step(i)
        except (RuntimeError, TimeoutError) as exc:
            try:
                self.c.stop()
            except (RuntimeError, TimeoutError) as stop_exc:
                exc = RuntimeError(f"{exc}; {stop_exc}")
            self._drop_origins()
            self.st.state, self.st.error, self.st.drive_ok = FAULT, str(exc), False
            return self.st

    def _step(self, i):
        st = self.st
        if not i.link_ok:
            # Central state unknown: never reset, never move, never allow driving.
            if st.state not in (OFF, SETTLING, ENABLING, FAULT):
                self._quiet_motion()
            st.drive_ok = False
            self.still_since = None
            return st
        if not i.powered:
            # Fresh "coil off": the drivers lost power; origins must be found again. Leaves FAULT.
            if st.state not in (OFF, FAULT):
                try:
                    self.c.stop()
                except (TimeoutError, RuntimeError):
                    pass
            self._reset()
            return self.st
        if st.state == FAULT:
            st.drive_ok = False
            return st
        if st.state == OFF:
            st.state, self.powered_at = SETTLING, i.now
        if st.state == SETTLING:
            # Enable only after the supply settled, and only while the base is stopped in Ready.
            if i.now - self.powered_at >= POWER_SETTLE_S and i.ready and i.base_still:
                st.state = ENABLING
            return self._publish(i)
        if st.state == ENABLING:
            if self.c.ping() != TAG:
                raise RuntimeError("unexpected upper firmware tag")
            self.c.enable()
            self.mode = {"z": 2, "r": 2}
            st.state = IDLE
            self._zero_velocity()
            return self._publish(i)

        allowed = self._fresh(i) and i.ready and i.base_still
        want_home = allowed and i.goal["home"]
        want_move = allowed and not i.goal["home"]
        if st.state == IDLE:
            self._zero_velocity()
            if want_home:
                st.state, self.homing_step, self.step_started, st.error = HOMING, 0, i.now, ""
        elif st.state == HOMING:
            if want_home:
                self._homing(i)
            else:
                self._quiet_motion()
        elif st.state in (HOLD, MANUAL):
            if want_move:
                st.state = MANUAL
                self._manual(i)
            else:
                self._quiet_motion()
        return self._publish(i)

    def _homing(self, i):
        step = HOMING_STEPS[self.homing_step]
        if i.now - self.step_started > STEP_TIMEOUT_S[step]:
            raise RuntimeError(f"homing timeout at {step}")
        tel = self.st.tel
        done = False
        if step == "z_max":
            self._set_mode(2, 2)
            tel = self._rzs(900, 0)
            if tel["z_lim"] & 2:
                self.z_max, done = tel["z_pos"], True
        elif step == "r_min":
            self._set_mode(2, 2)
            tel = self._rzs(0, -1200)
            if tel["r_lim"] & 1:
                self.r_min, done = tel["r_pos"], True
        elif step == "z_min":
            self._set_mode(2, 2)
            tel = self._rzs(-1800 if self.z_max - tel["z_pos"] < 300 else -700, 0)
            if tel["z_lim"] & 1:
                self.z_min, done = tel["z_pos"], True
        elif step == "park_z":
            self._set_mode(2, 2)
            err = (self.z_max - self.clear_below_top) - tel["z_pos"]
            done = abs(err) < 2.5
            tel = self._rzs(0 if done else max(-1800, min(1800, err * 40)), 0)
        else:
            # R moves only with Z held in position mode at the park height (12/17 runner),
            # and only while Z really stays there.
            z_park = (self.z_max - self.clear_below_top) * 10.0
            if self.z_max - self.clear_below_top - tel["z_pos"] > CLEAR_MARGIN_MM:
                raise RuntimeError("Z left the park height while R was moving")
            self._set_mode(3, 2)
            if step == "r_max":
                dr = tel["r_pos"] - self.r_min
                tel = self._rzs(z_park, 1800 if dr < 310 else 700)
                if tel["r_lim"] & 2:
                    self.r_max, done = tel["r_pos"], True
            else:
                err = (self.r_min + R_READY_MM) - tel["r_pos"]
                done = abs(err) < 3.0
                tel = self._rzs(z_park, 0 if done else max(-1800, min(1800, err * 40)))
        if done:
            self.homing_step += 1
            self.step_started = i.now
            if self.homing_step == len(HOMING_STEPS):
                if not (300 < self.z_max - self.z_min < 600 and 200 < self.r_max - self.r_min < 600):
                    raise RuntimeError("implausible stroke after homing (stuck switch?)")
                self.st.homed = True
                self._latch_hold(tel)
                self.st.state = HOLD

    def _manual(self, i):
        """Goal in fw mm -> homed -> clamp to the strokes and the 12/17 Z-R clearance rule:
        R moves (either way) only with Z at the clearance height; Z goes below it only with
        R stowed."""
        g, tel = i.goal, self.st.tel
        if g["grip"] in (1, 2):
            self.close = g["grip"] == 1
        z_top, r_top = self.z_max - self.z_min, self.r_max - self.r_min
        zh = min(max(g["z_fw"] - self.z_lo, 0.0), z_top)
        rh = min(max(g["r_fw"] - self.r_lo, 0.0), r_top)
        cur_z, cur_r = self._homed_z(tel), self._homed_r(tel)
        low = self._z_clear() - CLEAR_MARGIN_MM
        guard = False
        if abs(rh - cur_r) > 0.5 and (cur_z < low or zh < low):
            rh, guard = cur_r, True
        if zh < low and cur_r > R_STOWED_MM:
            zh, guard = max(zh, min(cur_z, low + CLEAR_MARGIN_MM)), True
        self.st.guard = guard
        self._set_mode(4, 4)
        self._rzs((zh + self.z_min) * 10.0, (rh + self.r_min) * 10.0)

    def _publish(self, i):
        st, tel = self.st, self.st.tel
        moving = bool(tel) and (abs(tel.get("z_vel", 0)) > STILL_MM_S or abs(tel.get("r_vel", 0)) > STILL_MM_S
                                or tel.get("s_us") != SERVO_US[self.close])
        quiet = st.state in (IDLE, HOLD) and not moving
        if quiet:
            self.still_since = self.still_since if self.still_since is not None else i.now
        else:
            self.still_since = None
        st.drive_ok = self.still_since is not None and i.now - self.still_since >= STILL_FOR_S
        return st
