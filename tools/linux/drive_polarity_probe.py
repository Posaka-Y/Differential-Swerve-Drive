"""In-place tangent-spin polarity probe: hypothesis trials and automatic wheel-sign correction.

Install order (after odom_axis_cycle.install() if used, before canable_rc.main()):
    import odom_axis_cycle
    odom_axis_cycle.install()
    import drive_polarity_probe
    drive_polarity_probe.install()

Physics. With all three wheels steered tangent, the rolling constraints allow only a
pure in-place rotation. If every wheel's drive polarity agrees, the body spins freely
and every wheel follows its command (commanded direction when 0 units are reversed,
opposite direction when all 3 are). If 1 or 2 units are reversed, the wheels push
against each other through the rigid body and the robot stalls or crawls ("fight").
Torque current alone cannot tell polarity: every speed loop pushes in its commanded
direction regardless of how the module is mounted.

Procedure (2026-12-17 run1 showed a 2-vs-1 fight stall):
  Trial flip sets are tried in order: {}, {1}, {2}, {3}. For each trial the probe
  spins at +omega, waits for the steering to settle on the tangent target, then
  watches up to TRIAL_FIGHT_S:
    - free spin in the commanded direction -> the trial set is the reversed set
    - free spin opposite to the command    -> the complement is the reversed set
    - no free spin (fight)                  -> stop the wheels, try the next set
  Shortcut (run1/run3/run4 all showed it): when the no-flip trial crawls, the wheel
  lagging its command is the odd one out and the crawl direction tells whether the
  majority is normal, so the flip set is inferred and verified directly; a rejected
  inference falls back to the trials, odd wheel first.
  The resolved signs are then verified by spinning back (-omega) and strictly checking
  every wheel and the F405 ODOM yaw rate, the heading is returned to the start, and
  the main profile begins. If no trial spins freely (robot blocked) the run stops.
Each wheel_sign change mutates the list canable_rc.load_alignment() returned in place, so wire
commands and wheel_rpm feedback stay consistent in the C core.
"""
from __future__ import annotations

from dataclasses import replace
import json
import math
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple


PROBE_OMEGA_RAD_S = 0.55
PROBE_MIN_CMD_RPM = 12.0
PROBE_STEER_TOL_DEG = 6.0
PROBE_STEER_RATE_SETTLED_DPS = 5.0
PROBE_MIN_YAW_RATE_DEGPS = 4.0
FREE_MIN_RPM_FRAC = 0.4           # free spin: every wheel >= 40% of |cmd| in one consistent direction
FREE_MIN_RPM = 8.0
FREE_WINDOW_S = 0.25              # trailing window judged for free spin
FREE_MIN_SAMPLES = 6
TRIAL_IGNORE_S = 0.15             # after steering settles, before judging
TRIAL_FIGHT_S = 0.6               # no free spin within this (after settle) -> fight
INFER_MIN_YAW_RATE_DEGPS = 3.0    # crawl direction needed to infer the flip set from a fight
TRIAL_ALIGN_TIMEOUT_S = 2.0       # steering never settles -> abort
BRAKE_MIN_S = 0.3
BRAKE_MAX_S = 1.2
BRAKE_STILL_RPM = 3.0
VERIFY_SAMPLE_S = 0.35
VERIFY_MAX_S = 2.0
RETURN_KP = 2.0                   # rad/s per rad of heading error
RETURN_MIN_OMEGA = 0.12
RETURN_TOL_DEG = 1.5
RETURN_MAX_S = 3.0
SETTLE_S = 0.4
SETTLE_YAW_TOL_DEG = 3.0
# Probe-only body bounds. The plan's grounded bound (outer_straight_v1: 10 deg) is
# tighter than the probe spin, so during the probe the plan bound is replaced by
# these and the plan origin is re-taken after the probe.
PROBE_MAX_YAW_DEG = 45.0
PROBE_MAX_MOVE_MM = 100.0

TRIAL_ORDER: Tuple[Tuple[int, ...], ...] = ((), (1,), (2,), (3,))


def judge_free_spin(
    rpm_by_unit: Dict[int, List[float]],
    cmd_rpm_by_unit: Dict[int, float],
    yaw_rates_degps: Sequence[float],
    expected_omega_rad_s: float,
    *,
    units: Sequence[int] = (1, 2, 3),
) -> Optional[str]:
    """'forward' / 'reverse' when the body spins freely with every wheel consistent, else None.

    'forward': body spins in the commanded direction and every wheel follows its command.
    'reverse': every wheel follows its command but the body spins opposite (all reversed).
    """
    if len(yaw_rates_degps) < FREE_MIN_SAMPLES:
        return None
    yaw = sum(yaw_rates_degps) / len(yaw_rates_degps)
    signed_yaw = yaw * (1.0 if expected_omega_rad_s >= 0.0 else -1.0)
    aligned: List[float] = []
    for u in units:
        rows = rpm_by_unit.get(u) or []
        cmd = float(cmd_rpm_by_unit.get(u, 0.0))
        if len(rows) < FREE_MIN_SAMPLES or abs(cmd) < PROBE_MIN_CMD_RPM:
            return None
        need = max(FREE_MIN_RPM, FREE_MIN_RPM_FRAC * abs(cmd))
        a = (sum(rows) / len(rows)) * (1.0 if cmd > 0.0 else -1.0) / need
        aligned.append(a)
    # When all wheels agree the body spins freely and every motor follows its own
    # command; only the body direction tells whether the agreeing set is reversed.
    if not all(a >= 1.0 for a in aligned):
        return None
    if signed_yaw >= PROBE_MIN_YAW_RATE_DEGPS:
        return "forward"
    if signed_yaw <= -PROBE_MIN_YAW_RATE_DEGPS:
        return "reverse"
    return None


def resolve_flips(trial: Sequence[int], direction: str, units: Sequence[int] = (1, 2, 3)) -> List[int]:
    """Reversed unit set implied by a free spin under trial flip set `trial`."""
    if direction == "forward":
        return sorted(trial)
    return sorted(u for u in units if u not in trial)


class PolarityProbeController:
    """State machine run before the main profile.

    IDLE -> TRIAL -> (BRAKE -> TRIAL)* -> VERIFY -> RETURN -> SETTLE -> DONE
    step() returns the body twist (vx, vy, omega) while active, None once DONE.
    set_flips_fn(flip_set) must make the applied wheel sign = base sign * (-1 for units in flip_set).
    """

    def __init__(self, units: Sequence[int] = (1, 2, 3), emit_fn=None, set_flips_fn=None, done_fn=None,
                 trials: Sequence[Sequence[int]] = TRIAL_ORDER):
        self.units = tuple(units)
        self.emit_fn = emit_fn
        self.set_flips_fn = set_flips_fn
        self.done_fn = done_fn
        self.from_cache = False
        self.trials = [tuple(t) for t in trials if all(u in self.units for u in t)]
        self.phase = "IDLE"
        self.trial_index = 0
        self.flipped_units: List[int] = []
        self.trial_results: List[Dict[str, Any]] = []
        self.start_yaw_deg: Optional[float] = None
        self._phase_start = 0.0
        self._settled_at: Optional[float] = None
        self._buf: List[Tuple[float, Dict[int, float], float]] = []   # (t, rpm by unit, yaw_rate)
        self._cmd: Dict[int, float] = {u: 0.0 for u in self.units}
        self._steer_settled = False
        self._max_abs_rpm = 0.0
        self.verify_result: Optional[Dict[str, Any]] = None
        self.omega = PROBE_OMEGA_RAD_S
        self.verify_omega = -self.omega
        self.inferred = False
        self.t_start: Optional[float] = None

    # -- feedback ---------------------------------------------------------
    def observe(self, now: float, cmd_steer: Dict[int, float], cmd_steer_rate: Dict[int, float],
                cmd_rpm: Dict[int, float], states: Dict[int, Any], pose: Any = None) -> None:
        self._cmd = {u: float(cmd_rpm.get(u, 0.0)) for u in self.units}
        rpm: Dict[int, float] = {}
        settled = True
        for u in self.units:
            st = states.get(u)
            if st is None:
                settled = False
                continue
            meas_steer = float(st[1][6]) / 1000.0
            rpm[u] = float(st[1][8]) / 1000.0
            if abs(math.remainder(meas_steer - float(cmd_steer.get(u, meas_steer)), 360.0)) > PROBE_STEER_TOL_DEG:
                settled = False
            if abs(float(cmd_steer_rate.get(u, 0.0))) > PROBE_STEER_RATE_SETTLED_DPS:
                settled = False
        rate = float(getattr(pose, "yaw_rate_degps", float("nan"))) if pose is not None else float("nan")
        self.observe_wheels(now, self._cmd, rpm, rate, settled)

    def observe_wheels(self, now, cmd_rpm, rpm, rate, settled):
        """One independent feedback sample in the same signed frame as the commands."""
        self._cmd = cmd_rpm
        self._steer_settled = settled
        self._max_abs_rpm = max((abs(v) for v in rpm.values()), default=0.0)
        if len(rpm) == len(self.units) and math.isfinite(rate):
            self._buf.append((now, rpm, rate))
            cut = now - 1.0
            while self._buf and self._buf[0][0] < cut:
                self._buf.pop(0)

    def _window(self, now: float, span: float):
        rows = [r for r in self._buf if r[0] >= now - span and (self._settled_at is None or r[0] >= self._settled_at + TRIAL_IGNORE_S)]
        return {u: [r[1][u] for r in rows] for u in self.units}, [r[2] for r in rows]

    # -- helpers ----------------------------------------------------------
    def _emit(self, payload: Dict[str, Any]) -> None:
        if self.emit_fn is not None:
            self.emit_fn(payload)

    def _apply(self, flips: Sequence[int]) -> None:
        if self.set_flips_fn is not None:
            self.set_flips_fn(sorted(flips))

    def _enter(self, phase: str, now: float) -> None:
        self.phase = phase
        self._phase_start = now
        self._settled_at = None
        self._buf = []

    def _fail(self, reason: str, **extra: Any) -> None:
        self._apply(())
        self._emit({"event": "polarity_probe_failed", "reason": reason, "trials": self.trial_results, **extra})
        raise RuntimeError(f"polarity probe failed: {reason}")

    def _track_settle(self, now: float) -> bool:
        if self._settled_at is None and self._steer_settled:
            self._settled_at = now
        return self._settled_at is not None and now - self._settled_at >= TRIAL_IGNORE_S

    # -- main -------------------------------------------------------------
    def step(self, now: float, armed: bool, aligned: bool, pose: Any = None) -> Optional[Tuple[float, float, float]]:
        if self.phase == "DONE":
            return None
        if not (armed and aligned):
            return None
        yaw = float(pose.yaw_deg) if (pose is not None and hasattr(pose, "yaw_deg")) else None
        spin = (0.0, 0.0, self.omega)
        stop = (0.0, 0.0, 0.0)

        if self.phase == "IDLE":
            if yaw is None:
                self._fail("ODOM pose unavailable at probe start")
            self.start_yaw_deg = yaw
            self.t_start = now
            self._emit({"event": "polarity_probe_start", "omega_rad_s": self.omega,
                        "start_yaw_deg": round(yaw, 3), "trials": [list(t) for t in self.trials]})
            return self._start_trial(now)

        if self.phase == "TRIAL":
            if not self._track_settle(now):
                if now - self._phase_start > TRIAL_ALIGN_TIMEOUT_S:
                    self._fail("steering did not settle on the tangent target")
                return spin
            rpm, rates = self._window(now, FREE_WINDOW_S)
            direction = judge_free_spin(rpm, self._cmd, rates, self.omega, units=self.units)
            trial = self.trials[self.trial_index]
            if direction is not None:
                self.flipped_units = resolve_flips(trial, direction, self.units)
                self._record(trial, direction, rpm, rates)
                self._apply(self.flipped_units)
                self._emit({"event": "polarity_resolved", "flipped_units": self.flipped_units,
                            "trial": list(trial), "direction": direction})
                # Verify by spinning back toward the start heading.
                self.verify_omega = -self.omega if direction == "forward" else self.omega
                self._enter("VERIFY", now)
                return (0.0, 0.0, self.verify_omega)
            if now - self._settled_at >= TRIAL_FIGHT_S:
                self._record(trial, "fight", rpm, rates)
                if self.trial_index == 0 and not trial:
                    odd = self._order_by_slowest(rpm)
                    hyp = self._infer(odd, rates)
                    if hyp is not None:
                        # Skip trials: apply the inferred set and verify it directly
                        # by spinning back toward the start heading.
                        flips, crawl_sign = hyp
                        self.inferred = True
                        self.flipped_units = flips
                        self._apply(flips)
                        self._emit({"event": "polarity_inferred", "flipped_units": flips, "odd_unit": odd,
                                    "crawl": "forward" if crawl_sign > 0 else "reverse"})
                        self.verify_omega = -crawl_sign * self.omega
                        self.trial_index = 1
                        self._enter("VERIFY", now)
                        return (0.0, 0.0, self.verify_omega)
                self.trial_index += 1
                if self.trial_index >= len(self.trials):
                    self._fail("no trial spun freely (robot blocked or not a polarity fault)")
                self._enter("BRAKE", now)
                return stop
            return spin

        if self.phase == "BRAKE":
            dt = now - self._phase_start
            if dt >= BRAKE_MAX_S or (dt >= BRAKE_MIN_S and self._max_abs_rpm <= BRAKE_STILL_RPM):
                return self._start_trial(now)
            return stop

        if self.phase == "VERIFY":
            settled = self._track_settle(now)
            if settled and now - self._settled_at >= TRIAL_IGNORE_S + VERIFY_SAMPLE_S:
                rpm, rates = self._window(now, VERIFY_SAMPLE_S)
                direction = judge_free_spin(rpm, self._cmd, rates, self.verify_omega, units=self.units)
                self.verify_result = self._summary(rpm, rates)
                if direction != "forward" and self.inferred:
                    # Wrong inference: fall back to the trial sequence (odd wheel first).
                    self.inferred = False
                    self._emit({"event": "polarity_inference_rejected", "flipped_units": self.flipped_units,
                                "verify": self.verify_result})
                    self.flipped_units = []
                    self._apply(())
                    self._enter("BRAKE", now)
                    return stop
                if direction != "forward":
                    self._fail("verification spin did not follow the command",
                               flipped_units=self.flipped_units, verify=self.verify_result)
                self._emit({"event": "polarity_auto_corrected" if self.flipped_units else "polarity_verified",
                            "flipped_units": self.flipped_units, "verified": True, "verify": self.verify_result})
                self._enter("RETURN", now)
                return stop
            if now - self._phase_start > VERIFY_MAX_S:
                self._fail("verification spin timed out", flipped_units=self.flipped_units)
            return (0.0, 0.0, self.verify_omega)

        if self.phase == "RETURN":
            err = self._yaw_err(yaw)
            if err is None or abs(err) <= RETURN_TOL_DEG or now - self._phase_start > RETURN_MAX_S:
                self._enter("SETTLE", now)
                return stop
            omega = max(-self.omega, min(self.omega, -RETURN_KP * math.radians(err)))
            if abs(omega) < RETURN_MIN_OMEGA:
                omega = math.copysign(RETURN_MIN_OMEGA, omega)
            return (0.0, 0.0, omega)

        if self.phase == "SETTLE":
            if now - self._phase_start >= SETTLE_S:
                err = self._yaw_err(yaw)
                if err is not None and abs(err) > SETTLE_YAW_TOL_DEG:
                    self._emit({"event": "polarity_settle_yaw_error", "dyaw_deg": round(err, 3)})
                    raise RuntimeError(f"polarity probe return residual yaw {err:+.2f} deg > {SETTLE_YAW_TOL_DEG} deg")
                self._emit({"event": "polarity_probe_done", "flipped_units": self.flipped_units,
                            "inferred": self.inferred,
                            "trials": len(self.trial_results),
                            "elapsed_s": None if self.t_start is None else round(now - self.t_start, 2),
                            "dyaw_deg": None if err is None else round(err, 3)})
                self.phase = "DONE"
                if self.done_fn is not None:
                    self.done_fn(list(self.flipped_units))
                return None
            return stop
        return None

    def _start_trial(self, now: float) -> Tuple[float, float, float]:
        trial = self.trials[self.trial_index]
        self._apply(trial)
        self._emit({"event": "polarity_trial_start", "trial": list(trial), "index": self.trial_index})
        self._enter("TRIAL", now)
        return (0.0, 0.0, self.omega)

    def _infer(self, odd: Optional[int], rates: Sequence[float]) -> Optional[Tuple[List[int], float]]:
        """Flip set implied by a 2-vs-1 crawl, or None when the body did not move.

        The odd wheel lags its command. Crawl in the commanded direction means the
        majority is normal, so only the odd wheel is reversed; crawl opposite means
        the majority is reversed and the odd wheel is the only normal one.
        """
        if odd is None or len(rates) < FREE_MIN_SAMPLES:
            return None
        yaw = sum(rates) / len(rates)
        if yaw >= INFER_MIN_YAW_RATE_DEGPS:
            return [odd], 1.0
        if yaw <= -INFER_MIN_YAW_RATE_DEGPS:
            return sorted(u for u in self.units if u != odd), -1.0
        return None

    def _order_by_slowest(self, rpm: Dict[int, List[float]]) -> Optional[int]:
        """After the no-flip trial fights, try the odd wheel out first.

        In a 2-vs-1 crawl the odd unit is the one lagging its command (dragged or
        stalled). Flipping it makes all three agree, so the next trial spins freely
        whether the odd unit was the reversed one or the only normal one.
        """
        def aligned(u: int) -> float:
            v = rpm.get(u) or []
            cmd = self._cmd.get(u, 0.0)
            return (sum(v) / len(v)) * (1.0 if cmd >= 0.0 else -1.0) if v else 0.0
        singles = [t for t in self.trials[1:] if len(t) == 1]
        others = [t for t in self.trials[1:] if len(t) != 1]
        singles.sort(key=lambda t: aligned(t[0]))
        self.trials = [self.trials[0]] + singles + others
        self._emit({"event": "polarity_trial_order", "trials": [list(t) for t in self.trials]})
        return singles[0][0] if singles else None

    def _yaw_err(self, yaw: Optional[float]) -> Optional[float]:
        if yaw is None or self.start_yaw_deg is None:
            return None
        return math.remainder(yaw - self.start_yaw_deg, 360.0)

    def _summary(self, rpm: Dict[int, List[float]], rates: Sequence[float]) -> Dict[str, Any]:
        return {
            "n": len(rates),
            "yaw_rate_degps": round(sum(rates) / len(rates), 2) if rates else None,
            "cmd_rpm": {u: round(self._cmd[u], 2) for u in self.units},
            "mean_rpm": {u: (round(sum(v) / len(v), 2) if v else None) for u, v in rpm.items()},
        }

    def _record(self, trial, result, rpm, rates) -> None:
        row = {"trial": list(trial), "result": result, **self._summary(rpm, rates)}
        self.trial_results.append(row)
        self._emit({"event": "polarity_trial_result", **row})


# Validity comes from the boot id stored inside, not from the location. /dev/shm was
# tried first, but systemd-logind (RemoveIPC) deletes a user's /dev/shm files when
# their last session ends, i.e. after every ssh-launched run (2026-12-17 run11).
DEFAULT_CACHE_PATH = os.path.expanduser("~/.cache/dsd-drive-polarity.json")


def current_boot_id() -> str:
    try:
        with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return ""


def load_cache(path: str, boot_id: str, base_sign: Sequence[int]) -> Optional[List[int]]:
    """Flip set measured earlier in this boot for the same base wheel_sign, else None."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not boot_id or data.get("boot_id") != boot_id or list(data.get("base_sign", [])) != list(base_sign):
        return None
    flips = data.get("flipped_units")
    if not isinstance(flips, list) or any(u not in (1, 2, 3) for u in flips):
        return None
    return sorted(flips)


def save_cache(path: str, boot_id: str, base_sign: Sequence[int], flips: Sequence[int]) -> None:
    import time
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"boot_id": boot_id, "base_sign": list(base_sign), "flipped_units": sorted(flips),
                   "saved_unix_s": round(time.time(), 1)}, f)
    os.replace(tmp, path)


def install(units: Sequence[int] = (1, 2, 3), cache_path: Optional[str] = DEFAULT_CACHE_PATH,
            boot_id_fn=current_boot_id) -> PolarityProbeController:
    """Install the probe into canable_rc and float_profile.

    Call AFTER odom_axis_cycle.install() and BEFORE canable_rc.main().
    Run once per mini PC boot: the first run's result is cached with the boot id
    (a new boot id invalidates it) and later runs in the same boot apply it without
    probing. cache_path=None probes every run.
    The probe only moves during a --float-profile run (it drives through the
    profile's scripted twist); a run without a profile only applies a cached result.
    """
    import canable_rc
    import float_profile

    state_ref: Dict[str, Any] = {"log": None, "sign_list": None, "base": None, "pose": None, "pending": []}

    def _emit(payload: Dict[str, Any]) -> None:
        line = json.dumps(payload)
        print(line, flush=True)
        lg = state_ref["log"]
        if lg is None:
            state_ref["pending"].append(line)
        else:
            try:
                lg.write(line + "\n")
            except Exception:
                pass

    def _set_flips(flips: Sequence[int]) -> None:
        # Mutate load_alignment()'s wheel_sign list IN PLACE so wire commands AND
        # wheel_rpm feedback (feedback[3:]) stay consistent in the C core.
        sign_list, base = state_ref["sign_list"], state_ref["base"]
        if sign_list is None or base is None:
            raise RuntimeError("polarity probe: wheel_sign list not captured")
        for u in (1, 2, 3):
            sign_list[u - 1] = base[u - 1] * (-1 if u in flips else 1)

    boot_id = boot_id_fn() if cache_path else ""

    def _done(flips: List[int]) -> None:
        if cache_path and not probe.from_cache and state_ref["base"] is not None and boot_id:
            try:
                save_cache(cache_path, boot_id, state_ref["base"], flips)
                _emit({"event": "polarity_cache_saved", "path": cache_path, "flipped_units": flips})
            except OSError as exc:
                _emit({"event": "polarity_cache_save_failed", "reason": str(exc)})

    probe = PolarityProbeController(units=units, emit_fn=_emit, set_flips_fn=_set_flips, done_fn=_done)

    # Capture the wheel_sign list main() actually uses (load_alignment's result).
    # front_posture() is also called elsewhere (spin_headings) and returns fresh
    # lists there, so wrapping it captured the wrong list (2026-12-17 run3).
    orig_load_alignment = canable_rc.load_alignment

    def wrapped_load_alignment(path, units):
        front, sign = orig_load_alignment(path, units)
        state_ref["sign_list"] = sign
        state_ref["base"] = list(sign)
        cached = load_cache(cache_path, boot_id, sign) if cache_path else None
        if cached is not None:
            _set_flips(cached)
            probe.flipped_units = cached
            probe.from_cache = True
            probe.phase = "DONE"
            _emit({"event": "polarity_cache_applied", "flipped_units": cached, "boot_id": boot_id})
        else:
            # Nothing cached for this boot: the probe runs before a --float-profile;
            # a run without a profile keeps the alignment-file signs.
            _emit({"event": "polarity_probe_pending", "base_sign": list(sign)})
        return front, sign

    canable_rc.load_alignment = wrapped_load_alignment

    orig_cycle = canable_rc.Link.cycle

    def wrapped_cycle(self, boot, epoch, sequence, targets):
        state_ref["log"] = self.log
        if state_ref["pending"] and self.log is not None:
            for line in state_ref["pending"]:
                try:
                    self.log.write(line + "\n")
                except Exception:
                    pass
            state_ref["pending"] = []
        import time as _time
        probe.observe(
            _time.monotonic(),
            {i + 1: float(row[0]) for i, row in enumerate(targets)},
            {i + 1: float(row[1]) for i, row in enumerate(targets)},
            {i + 1: float(row[3]) for i, row in enumerate(targets)},
            self.states,
            pose=state_ref["pose"],
        )
        return orig_cycle(self, boot, epoch, sequence, targets)

    canable_rc.Link.cycle = wrapped_cycle

    probe_origin: Dict[str, Any] = {"pose": None}

    def _check_probe_bounds(pose: Any) -> None:
        if pose is None:
            raise float_profile.FloatStop("ODOM unavailable during polarity probe")
        o = probe_origin["pose"]
        if o is None:
            probe_origin["pose"] = (pose.x_mm, pose.y_mm, pose.yaw_deg)
            return
        moved = math.hypot(pose.x_mm - o[0], pose.y_mm - o[1])
        turned = abs(math.remainder(pose.yaw_deg - o[2], 360.0))
        if moved > PROBE_MAX_MOVE_MM or turned > PROBE_MAX_YAW_DEG:
            _emit({"event": "polarity_probe_bounds", "moved_mm": round(moved, 1), "turned_deg": round(turned, 2)})
            raise float_profile.FloatStop(f"polarity probe left bounds: {moved:.0f} mm / {turned:.1f} deg")

    base_profile = float_profile.FloatProfile

    class ProbeProfile(base_profile):
        _probe_twist: Optional[Tuple[float, float, float]] = None

        def apply(self, tick, real, armed, aligned, pose, steer_deg=None):
            state_ref["pose"] = pose
            twist = probe.step(tick, armed, aligned, pose=pose)
            self._probe_twist = twist
            if twist is not None:
                # Operator intervention still stops the run during the probe.
                if hasattr(self, "_check_operator"):
                    self._check_operator(real)
                _check_probe_bounds(pose)
                spinning = any(abs(v) > 1e-6 for v in twist)
                return replace(real, deadman=True, neutral=not spinning,
                               left_x=0.0, left_y=0.0, right_x=0.0, right_y=0.0)
            if probe.phase == "DONE" and not getattr(self, "_probe_origin_reset", False):
                # Plan bounds start from the post-probe pose, not the pre-probe one.
                self._probe_origin_reset = True
                if hasattr(self, "origin"):
                    self.origin = None
            return super().apply(tick, real, armed, aligned, pose, steer_deg)

        def active_twist(self):
            if self._probe_twist is not None:
                return self._probe_twist
            return super().active_twist()

    float_profile.FloatProfile = ProbeProfile
    if hasattr(canable_rc, "FloatProfile"):
        canable_rc.FloatProfile = ProbeProfile
    return probe
