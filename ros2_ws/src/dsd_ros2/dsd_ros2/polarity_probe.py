"""One-shot V3 probe. Time is Central seconds, angles radians, wheel speeds rpm."""

import hashlib
import json
import math
import tempfile
import time
from pathlib import Path

from tools.constants.robot_constants import CONSTANTS_HASH, DRIVE
from tools.constants.drive_installation import AZIMUTH_DEG
from tools.linux import drive_polarity_probe as ref

# Share the field-tested decision thresholds and classifiers without its RC adapter.
TRIAL_ORDER = ref.TRIAL_ORDER
PROBE_MAX_YAW_DEG = ref.PROBE_MAX_YAW_DEG
PROBE_MAX_MOVE_MM = ref.PROBE_MAX_MOVE_MM
judge_free_spin = ref.judge_free_spin
resolve_flips = ref.resolve_flips
OMEGA = ref.PROBE_OMEGA_RAD_S
RPM = OMEGA * DRIVE["module_radius_m"] / DRIVE["wheel_radius_m"] * 60 / math.tau
# Both USB and SIL DRIVE_STATE carry local radial-jig angles.
TANGENTS = (math.pi / 2,) * 3
DEFAULT_CACHE = "~/.local/state/dsd/polarity_cache.json"


def host_boot():
    return Path("/proc/sys/kernel/random/boot_id").read_text().strip()


PROVENANCE = "v3-ground-reverse-settled-v1"
STILL_HOLD_S = 0.1  # One slow sample is not a stop. Central refuses SET above 3 rpm.


def fingerprint():
    config = [CONSTANTS_HASH, AZIMUTH_DEG, TANGENTS, DRIVE]
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def load_cache(boot, path=DEFAULT_CACHE):
    try:
        data = json.loads(Path(path).expanduser().read_text())
        mask = data["mask"]
        if (
            data["verified"] is True
            and data["provenance"] == PROVENANCE
            and data["fingerprint"] == fingerprint()
            and type(boot) is int and boot > 0 and bool(data["host_boot_id"])
            and type(data["central_boot_id"]) is int
            and data["central_boot_id"] == boot
            and data["host_boot_id"] == host_boot()
            and type(mask) is int
            and 0 <= mask <= 7
        ):
            return mask
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def save_cache(boot, probe, path=DEFAULT_CACHE):
    if probe.phase != "DONE" or not probe.verified:
        raise ValueError("probe did not verify and settle")
    data = dict(host_boot_id=host_boot(), central_boot_id=boot, mask=probe.mask,
                timestamp=time.time(), fingerprint=fingerprint(), verified=True,
                provenance=PROVENANCE)
    path = Path(path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as tmp:
        try:
            json.dump(data, tmp)
            tmp.close()
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def bits(units):
    return sum(1 << (u - 1) for u in units)


def infer(aligned, yaw_deg_s):
    odd, second, _ = sorted(aligned, key=aligned.get)
    if abs(yaw_deg_s) < ref.INFER_MIN_YAW_RATE_DEGPS or aligned[odd] >= aligned[second]:
        return None
    return bits(resolve_flips([odd], "forward" if yaw_deg_s > 0 else "reverse"))


class Probe:
    """Call step once per fresh drive report. request is a single-tick SET pulse."""

    def __init__(self, cached=None, verify_cache=False):
        self.phase = "WAIT_READY"
        self.reason = ""
        self.request = None
        self.mask = 0 if cached is None else cached
        self.next_phase = (
            "TRIAL" if cached is None else ("VERIFY" if verify_cache else "DONE")
        )
        self.inferred = self.verified = False
        self.verify_omega = -OMEGA
        self.remaining = list(TRIAL_ORDER[1:])
        self.previous = None

    def enter(self, phase, now):
        self.phase, self.started = phase, now
        self.samples = []
        self.settled = self.still_since = None
        return 0.0

    def abort(self, reason):
        self.phase, self.reason, self.request = "ABORT", reason, None
        return 0.0

    def brake(self, now, mask, phase):
        self.mask, self.next_phase = mask, phase
        return self.enter("BRAKE", now)

    def still_held(self, now, still):
        if not still:
            self.still_since = None
        elif self.still_since is None:
            self.still_since = now
        return self.still_since is not None and now - self.still_since >= STILL_HOLD_S

    def fallback(self, now):
        self.inferred = False
        if not self.remaining:
            return self.abort("blocked: no free spin")
        return self.brake(now, bits(self.remaining.pop(0)), "TRIAL")

    def step(self, now, state, held, pose, yaw_rate, steer, rpm, ack=None):
        self.request = None
        if self.phase in ("DONE", "ABORT"):
            return 0.0
        if (
            len(steer) != 3
            or len(rpm) != 3
            or not all(math.isfinite(v) for v in (*pose, yaw_rate, *steer, *rpm))
        ):
            return self.abort("invalid measurement")
        x, y, yaw = pose
        if self.phase == "WAIT_READY":
            if state != 2 or not held:
                return 0.0
            self.origin = pose
            self.enter("BRAKE", now)
        if not held or state not in (2, 3):
            return self.abort("deadman or power lost")
        x0, y0, yaw0 = self.origin
        err = math.remainder(yaw - yaw0, math.tau)
        if (
            abs(math.degrees(err)) > PROBE_MAX_YAW_DEG
            or math.hypot(x - x0, y - y0) * 1000 > PROBE_MAX_MOVE_MM
        ):
            return self.abort("motion bounds exceeded")
        dt = now - self.started
        previous, self.previous = self.previous, (now, steer)
        still = state == 2 and max(map(abs, rpm)) <= ref.BRAKE_STILL_RPM
        if self.phase == "BRAKE":
            if dt > ref.BRAKE_MAX_S:
                return self.abort("brake timeout")
            if self.still_held(now, still) and dt >= ref.BRAKE_MIN_S:
                if self.next_phase == "RETURN":
                    return self.enter("RETURN", now)
                self.request = self.mask
                self.enter("ACK", now)
            return 0.0
        if self.phase == "ACK":
            if dt > 0.4:
                return self.abort("POLARITY_ACK timeout")
            if ack == self.mask and still:
                self.enter(self.next_phase, now)
            return 0.0
        if self.phase == "RETURN":
            if abs(math.degrees(err)) <= ref.RETURN_TOL_DEG:
                return self.enter("SETTLE", now)
            if dt > ref.RETURN_MAX_S:
                return self.abort("return timeout")
            return -math.copysign(
                min(OMEGA, max(ref.RETURN_MIN_OMEGA, ref.RETURN_KP * abs(err))), err
            )
        if self.phase == "SETTLE":
            # A wheel can rebound at 400 ms. Start a fresh hold after the
            # minimum wait, within the same total time budget as BRAKE.
            if dt < ref.SETTLE_S:
                return 0.0
            if state != 2 or abs(math.degrees(err)) > ref.SETTLE_YAW_TOL_DEG:
                return self.abort("return residual")
            if dt >= ref.BRAKE_MAX_S:
                return self.abort("settle timeout")
            if self.still_held(now, still):
                return self.enter("DONE", now)
            return 0.0

        verify = self.phase == "VERIFY"
        omega = self.verify_omega if verify else OMEGA
        offsets = [math.remainder(a - t, math.tau) for a, t in zip(steer, TANGENTS)]
        within_tol = all(
            abs(math.degrees(math.remainder(d, math.pi))) <= ref.PROBE_STEER_TOL_DEG
            for d in offsets
        )
        if dt > (ref.VERIFY_MAX_S if verify else ref.TRIAL_ALIGN_TIMEOUT_S):
            if not verify and within_tol:
                return self.fallback(now)
            return self.abort("verification or steering timeout")
        rate_settled = (
            previous
            and now > previous[0]
            and all(
                abs(math.degrees(math.remainder(a - b, math.tau)))
                <= ref.PROBE_STEER_RATE_SETTLED_DPS * (now - previous[0])
                for a, b in zip(steer, previous[1])
            )
        )
        aligned = within_tol and (self.settled is not None or bool(rate_settled))
        if not aligned or state != 3:
            self.samples.clear()
            self.settled = None
            return omega
        if self.settled is None:
            self.settled = now
        elapsed = now - self.settled - ref.TRIAL_IGNORE_S
        # Match forward/reverse observation time. Asymmetric pulses left a
        # small residual that required another start below breakaway speed.
        span = max(ref.VERIFY_SAMPLE_S, ref.FREE_WINDOW_S)
        if elapsed < 0:
            return omega
        self.samples.append((now, rpm, math.degrees(yaw_rate)))
        self.samples = [s for s in self.samples if now - s[0] <= span]
        if elapsed < span or len(self.samples) < ref.FREE_MIN_SAMPLES:
            return omega
        rows = {i + 1: [s[1][i] for s in self.samples] for i in range(3)}
        cmd = {
            i + 1: math.copysign(RPM, omega * math.cos(d))
            for i, d in enumerate(offsets)
        }
        rates = [s[2] for s in self.samples]
        direction = judge_free_spin(rows, cmd, rates, omega)
        if verify:
            if direction == "forward":
                self.verified = True
                return self.brake(now, self.mask, "RETURN")
            if self.inferred:
                return self.fallback(now)
            return self.abort("reverse verification failed")
        # Reverse actual body rotation, including the all-reversed hypothesis.
        self.verify_omega = -math.copysign(OMEGA, sum(rates))
        if direction:
            trial = [u for u in rows if self.mask & bits([u])]
            return self.brake(now, bits(resolve_flips(trial, direction)), "VERIFY")
        if now - self.settled < ref.TRIAL_FIGHT_S:
            return omega
        if not self.mask:
            speeds = {
                u: sum(v) / len(v) * math.copysign(1, cmd[u]) for u, v in rows.items()
            }
            self.remaining.sort(key=lambda t: speeds[t[0]])
            guess = infer(speeds, sum(rates) / len(rates))
            if guess is not None:
                self.inferred = True
                return self.brake(now, guess, "VERIFY")
        return self.fallback(now)


class PolaritySession(Probe):
    """One boot/epoch. Raw encoder input, bound ACKs and a separate final SET."""

    def __init__(self, binding, path=DEFAULT_CACHE, *, verify_cache=False, restore_only=False):
        self.binding, self.path = binding, path
        cached = load_cache(binding[0], path) if path else None
        self.reused = cached is not None and not verify_cache
        self.ack = self.request_us = None
        super().__init__(cached, verify_cache)
        if restore_only and not self.reused:
            self.abort("no verified polarity for these boots")

    def accept(self, boot, epoch, state_us, mask):
        if (self.phase == "ACK" and self.request_us is not None
                and all(type(x) is int for x in (boot, epoch, state_us, mask))
                and (boot, epoch) == self.binding and state_us >= self.request_us
                and mask == self.mask):
            self.ack = mask

    def receive(self, payload):
        try:
            q = json.loads(payload)
            self.accept(q["boot"], q["epoch"], q["state_us"], q["mask"])
        except (ValueError, KeyError, TypeError):
            pass

    def restore(self, us):
        """Ready-only cache path. Never issue a rotation or retry RUN."""
        if not self.reused or self.phase in ("DONE", "ABORT"):
            return
        if self.ack == self.mask:
            self.phase = "DONE"
        elif self.request_us is None or us - self.request_us >= 50_000:
            self.phase, self.request_us = "ACK", us
            return self.mask

    def advance(self, us, drive_us, state, pose, yaw_rate, steer, rpm):
        now = drive_us * 1e-6
        rpm = tuple(-v if self.mask & (1 << i) else v for i, v in enumerate(rpm))
        w = super().step(now, state, True, pose, yaw_rate, steer, rpm, self.ack)
        # Central acknowledges each SET once. Keep it while the wheels settle.
        if self.phase != "ACK" or self.request is not None:
            self.ack = None
        if self.phase == "DONE" and self.verified and self.next_phase == "RETURN":
            if self.path:
                try:
                    save_cache(self.binding[0], self, self.path)
                except (OSError, ValueError) as exc:
                    return self.abort(f"cache write failed: {exc}")
            self.next_phase = "DONE"
            self.request = self.mask
            self.enter("ACK", now)
        if self.request is not None:
            self.request_us = us
        return w
