"""Upper body over its own USB-CAN link: power-up, safe-order homing, hold and manual moves.

The central V3 no longer drives the upper body (2026-12-19 decision); this host loop owns it and
provides the drive/upper interlock: manual or homing motion only while the central is Ready and
the base has been still, and `drive_ok` only once the upper body holds still.

Pure logic around an UpperClient-like object; one client exchange per step() (about 50 Hz).
Positions: "abs" = MCU encoder mm, "homed" = mm above the Z/R minimum switch, "fw" = firmware
frame mm (z: URDF z_m[0], r: URDF r_m[0] at the minimum switch), as on /state/upper.
"""

from dataclasses import dataclass, field

from .client import ACTIVE, TAG

OFF, ENABLING, IDLE, HOMING, HOLD, MANUAL, FAULT = "off", "enabling", "idle", "homing", "hold", "manual", "fault"
# Same order as 12/17: Z max (away from the chassis), R min, Z min, park Z high, R max, park R.
HOMING_STEPS = ("z_max", "r_min", "z_min", "park_z", "r_max", "park_r")
STEP_TIMEOUT_S = 8.0
STILL_MM_S = 5.0          # |vel| below this counts as holding still
STILL_FOR_S = 0.1
GOAL_TIMEOUT_S = 0.15     # same as the teleop/central input timeout
POWER_SETTLE_S = 1.0      # after the central reports Ready, before enabling the drivers
R_STOWED_MM = 5.0
R_READY_MM = 20.0
CLEAR_MARGIN_MM = 5.0     # > Z park tolerance (2.5 mm)
Z_PARK_BELOW_TOP_MM = 25.0


@dataclass
class Inputs:
    now: float
    powered: bool            # central coil on (Starting/Ready/Running/Stopping)
    ready: bool              # central Ready (not driving)
    base_still: bool         # odometry still for >= 100 ms (node filter)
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
        self.st = Status()
        self.powered_at = None
        self.homing_step = 0
        self.step_started = 0.0
        self.z_min = self.z_max = self.r_min = self.r_max = None
        self.hold_z = self.hold_r = None
        self.close = True
        self.still_since = None
        self.mode = None

    # --- frames --------------------------------------------------------------------------
    def _homed_z(self, tel):
        return tel["z_pos"] - self.z_min

    def _homed_r(self, tel):
        return tel["r_pos"] - self.r_min

    def _z_clear(self):
        return (self.z_max - self.z_min) - self.clear_below_top

    def _set_mode(self, mode):
        if self.mode != mode:
            extra = {"accel": 1400, "max_vel": 2500} if mode == 4 else {}
            self.c.apply("z", {"mode": mode, **extra})
            self.c.apply("r", {"mode": mode, **({"accel": 1500, "vmax": 2500} if mode == 4 else {})})
            self.mode = mode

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

    def _hold_position(self):
        """Position mode at the latched hold point (raw 0.1 mm)."""
        self._set_mode(4)
        return self._rzs(self.hold_z * 10.0, self.hold_r * 10.0)

    def _latch_hold(self, tel):
        self.hold_z, self.hold_r = tel["z_pos"], tel["r_pos"]

    def _fresh(self, i):
        return i.goal is not None and 0 <= i.now - i.goal["t"] < GOAL_TIMEOUT_S

    def _abort_to(self, state, reason):
        self.st.state, self.st.error = state, reason

    # --- main step ----------------------------------------------------------------------
    def step(self, i: Inputs) -> Status:
        st = self.st
        try:
            if not i.powered:
                if st.state not in (OFF, FAULT):
                    try:
                        self.c.stop()
                    except (TimeoutError, RuntimeError):
                        pass
                # 24 V gone: drivers lost their state; origins must be found again.
                self.__init__(self.c, self.z_lo, self.r_lo, self.clear_below_top)
                return self.st
            if st.state == FAULT:
                return st
            if st.state == OFF:
                self.powered_at = self.powered_at or i.now
                if i.now - self.powered_at >= POWER_SETTLE_S:
                    st.state = ENABLING
                return self._publish(i)
            if st.state == ENABLING:
                if self.c.ping() != TAG:
                    raise RuntimeError("unexpected upper firmware tag")
                self.c.enable()
                self.mode = 2
                st.state = IDLE
                return self._publish(i)

            want_home = self._fresh(i) and i.goal["home"] and i.ready and i.base_still
            want_move = self._fresh(i) and not i.goal["home"] and i.ready and i.base_still
            if st.state == IDLE:
                self._set_mode(2)
                self._rzs(0, 0)  # velocity zero, unhomed
                if want_home:
                    st.state, self.homing_step, self.step_started = HOMING, 0, i.now
            elif st.state == HOMING:
                if not want_home:
                    # Released, driving or moved: stop where we are, origins unknown again.
                    self._set_mode(2)
                    self._rzs(0, 0)
                    self.z_min = self.z_max = self.r_min = self.r_max = None
                    st.state, st.homed, st.error = IDLE, False, "homing interrupted"
                else:
                    self._homing(i)
            elif st.state in (HOLD, MANUAL):
                if want_move:
                    st.state = MANUAL
                    self._manual(i)
                else:
                    if st.state == MANUAL:
                        self._latch_hold(st.tel)
                    st.state = HOLD
                    self._hold_position()
            return self._publish(i)
        except (RuntimeError, TimeoutError) as exc:
            try:
                self.c.stop()
            except (RuntimeError, TimeoutError):
                pass
            self._abort_to(FAULT, str(exc))
            st.drive_ok = False
            return st

    def _homing(self, i):
        step = HOMING_STEPS[self.homing_step]
        if i.now - self.step_started > STEP_TIMEOUT_S:
            raise RuntimeError(f"homing timeout at {step}")
        self._set_mode(2)
        tel = self.st.tel
        done = False
        if step == "z_max":
            tel = self._rzs(900, 0)
            if tel["z_lim"] & 2:
                self.z_max, done = tel["z_pos"], True
        elif step == "r_min":
            tel = self._rzs(0, -1200)
            if tel["r_lim"] & 1:
                self.r_min, done = tel["r_pos"], True
        elif step == "z_min":
            zv = -1800 if self.z_max - tel.get("z_pos", self.z_max) < 300 else -700
            tel = self._rzs(zv, 0)
            if tel["z_lim"] & 1:
                self.z_min, done = tel["z_pos"], True
        elif step == "park_z":
            err = (self.z_max - self.clear_below_top) - tel["z_pos"]
            done = abs(err) < 2.5
            tel = self._rzs(0 if done else max(-1800, min(1800, err * 40)), 0)
        elif step == "r_max":
            dr = tel["r_pos"] - self.r_min
            tel = self._rzs(0, 1800 if dr < 310 else 700)
            if tel["r_lim"] & 2:
                self.r_max, done = tel["r_pos"], True
        elif step == "park_r":
            err = (self.r_min + R_READY_MM) - tel["r_pos"]
            done = abs(err) < 3.0
            tel = self._rzs(0, 0 if done else max(-1800, min(1800, err * 40)))
        if done:
            self.homing_step += 1
            self.step_started = i.now
            if self.homing_step == len(HOMING_STEPS):
                self.st.homed = True
                self._latch_hold(tel)
                self.st.state = HOLD

    def _manual(self, i):
        """Goal in fw mm -> homed -> clamp to the strokes and the 12/17 Z-R clearance rule."""
        g, tel = i.goal, self.st.tel
        if g["grip"] in (1, 2):
            self.close = g["grip"] == 1
        z_top, r_top = self.z_max - self.z_min, self.r_max - self.r_min
        zh = min(max(g["z_fw"] - self.z_lo, 0.0), z_top)
        rh = min(max(g["r_fw"] - self.r_lo, 0.0), r_top)
        cur_z, cur_r = self._homed_z(tel), self._homed_r(tel)
        clear = self._z_clear()
        guard = False
        if rh > cur_r and rh > R_STOWED_MM and (cur_z < clear - CLEAR_MARGIN_MM or zh < clear - CLEAR_MARGIN_MM):
            rh, guard = cur_r, True          # no R extension while Z is below the clearance height
        if zh < clear - CLEAR_MARGIN_MM and cur_r > R_STOWED_MM:
            zh, guard = max(zh, min(cur_z, clear)), True  # keep Z up while R is out
        self.st.guard = guard
        self._set_mode(4)
        self._rzs((zh + self.z_min) * 10.0, (rh + self.r_min) * 10.0)

    def _publish(self, i):
        st, tel = self.st, self.st.tel
        moving = bool(tel) and (abs(tel.get("z_vel", 0)) > STILL_MM_S or abs(tel.get("r_vel", 0)) > STILL_MM_S)
        quiet = st.state in (OFF, IDLE, HOLD) and not moving
        if quiet:
            self.still_since = self.still_since if self.still_since is not None else i.now
        else:
            self.still_since = None
        st.drive_ok = quiet and (i.now - self.still_since >= STILL_FOR_S if self.still_since is not None else False)
        if st.state == OFF:
            st.drive_ok = True   # unpowered: cannot move
        return st
