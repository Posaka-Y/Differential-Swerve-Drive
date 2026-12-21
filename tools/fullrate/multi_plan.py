"""複数条件専用。静止の閾値と経路判定は元の Plan に残す。"""

import math
from typing import NamedTuple


class Condition(NamedTuple):
    name: str
    rpm: int
    distance: float
    rest: float
    count: int


PRESETS = {
    "hold": [Condition("hold", 30, 0.3, 5, 5)],
    "repeat30": [Condition("repeat30", 30, 0.8, 3, 3)],
    "speeds": [Condition(f"speed{r}", r, 0.8, 3, 2) for r in (15, 30, 45, 60)],
}
PRESETS["all"] = [c for table in PRESETS.values() for c in table]

SETTLE, RETRY = 1.5, 5.0
HIGH_RPM, HIGH_SAMPLES = 30, 2
MAX_OUT, MAX_SHIFT, MAX_YAW, MAX_SPEED = 0.5, 0.005, 0.5, 0.03


class Hold:
    def __init__(self, t):
        self.start = t
        self.anchor = self.active = None
        self.high = 0
        self.events = []

    def observe(self, t, pose, wheels, still, rest, phase):
        age = t - self.start
        if age > rest + SETTLE + RETRY:
            raise RuntimeError("保持期限超過")
        if self.anchor is None:
            if phase != "start" and age > SETTLE:
                raise RuntimeError("到着後に静止せず")
            if still:
                self.anchor = pose
        # 到着直後の整定は従来どおり数えない。基準位置だけ最初の静止で固定する。
        if phase != "start" and age <= SETTLE:
            return
        dx = yaw = 0.0
        if self.anchor is not None:
            dx = math.dist(pose[1:3], self.anchor[1:3])
            yaw = abs(math.degrees(math.remainder(pose[3] - self.anchor[3], math.tau)))
        peak = max(map(abs, wheels))
        self.high = self.high + 1 if peak >= HIGH_RPM else 0
        if not still and self.active is None:
            self.active = {
                "t": t,
                "phase": phase,
                "units": [],
                "peak_rpm": 0,
                "recovery_s": None,
                "shift_m": 0.0,
                "yaw_deg": 0.0,
            }
            self.events.append(self.active)
        if self.active:
            e = self.active
            e.update(
                duration_s=t - e["t"],
                peak_rpm=max(e["peak_rpm"], peak),
                shift_m=max(e["shift_m"], dx),
                yaw_deg=max(e["yaw_deg"], yaw),
                units=sorted(
                    set(e["units"])
                    | {j for j, w in enumerate(wheels, 1) if abs(w) >= 3}
                ),
            )
            if still:
                e["recovery_s"] = e["duration_s"]
                self.active = None
            if e["duration_s"] > MAX_OUT:
                raise RuntimeError("再回転継続")
        if self.high >= HIGH_SAMPLES:
            raise RuntimeError("保持中の過速度")
        if dx > MAX_SHIFT or yaw > MAX_YAW:
            raise RuntimeError("保持中の位置・方位差")
        if math.hypot(*pose[4:6]) >= MAX_SPEED:
            raise RuntimeError("保持中の並進速度")


def observe(plan, t, pose, wheels, still, rest):
    h = plan.holds.setdefault(plan.phase, Hold(t))
    h.observe(t, pose, wheels, still, rest, plan.phase)


def schedule(table, profiles):
    rows = []
    ideal = table[0].rest
    worst = ideal + SETTLE + RETRY + 0.1
    for number, (c, p) in enumerate(zip(table, profiles, strict=True), 1):
        if not 0 < c.rpm <= 60 or c.count < 1 or c.distance <= 0 or c.rest <= 0:
            raise ValueError(c)
        ideal += 2 * c.count * (p.LEG + c.rest)
        worst += 2 * c.count * (p.LEG + p.APPROACH + c.rest + SETTLE + RETRY + 0.2)
        for j in range(c.count):
            rows.append(
                {
                    "condition": c.name,
                    "condition_index": number,
                    "condition_round": j + 1,
                    "trial_rpm_limit": c.rpm,
                }
            )
    return {
        "rows": rows,
        "ideal_s": ideal,
        "worst_s": worst,
        "deadline_s": math.ceil(worst + 60),
        "distance_m": sum(2 * c.count * c.distance for c in table),
    }


def factory(repeated_plan, profiles, rows):
    class Plan(repeated_plan(profiles[0].Plan, profiles[0].relative)):
        def __init__(self):
            super().__init__()
            self.events = []

        @property
        def info(self):
            return rows[self.index - 1]

        @property
        def profile(self):
            return profiles[self.info["condition_index"] - 1]

        def update(self, t, pose, wheels):
            index, info, part = self.index, self.info, self.part
            try:
                v = super().update(t, pose, wheels)
            finally:
                for h in part.holds.values():
                    for e in h.events:
                        if "round_index" not in e:
                            e.update(info, round_index=index)
                            self.events.append(e)
            if len(self.rounds) == index:
                self.rounds[-1].update(info)
            return v

    return Plan


class Pad:
    """既存controlsのイベント読み出しで、標本間の再押下と左Yも監視。"""

    def __init__(self, device):
        self.device = device
        self.started = False
        self.press = None
        self.press_mono = None

    def __getattr__(self, name):
        return getattr(self.device, name)

    def read(self):
        import time
        from evdev import ecodes as e

        for ev in self.device.read():
            if ev.type == e.EV_KEY and ev.code == e.BTN_START and ev.value == 1:
                if self.started:
                    raise RuntimeError("Options再押下")
                self.press = ev.timestamp()
                self.press_mono = time.monotonic()
            if (
                self.started
                and ev.type == e.EV_ABS
                and ev.code
                in (
                    e.ABS_X,
                    e.ABS_Y,
                    e.ABS_RX,
                    e.ABS_RY,
                )
                and self.moved(ev.code, ev.value)
            ):
                raise RuntimeError("unexpected stick input")
            yield ev

    def moved(self, code, value=None):
        a = self.device.absinfo(code)
        if value is None:
            value = a.value
        return abs(1.0 - 2.0 * (value - a.min) / (a.max - a.min)) > 0.2

    def check(self, options, now=None):
        import time
        from evdev import ecodes as e

        if self.moved(e.ABS_Y):
            raise RuntimeError("unexpected stick input")
        if not options or self.started:
            return True
        if now is not None:
            return bool(self.press and 0 <= now - self.press < 0.04)
        mono_ok = self.press_mono is not None and 0 <= time.monotonic() - self.press_mono < 0.25
        wall_ok = self.press is not None and 0 <= time.time() - self.press < 0.25
        return mono_ok or wall_ok
