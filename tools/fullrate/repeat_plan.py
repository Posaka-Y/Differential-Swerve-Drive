"""One explicitly started trial. The same origin applies to all three returns."""

import math

COUNT = 3
CENTRAL = 0x91FA9B2E
ODOM = 0x9E08A46F


def check_identity(session, expected, previous):
    peers = session.peers
    if (
        session.tag != CENTRAL
        or not peers
        or session.peer_mask != 15
        or tuple(peers[5:9]) != (expected, expected, expected, ODOM)
        or not all(peers[1:5])
    ):
        raise RuntimeError("中央・駆動・測位の試験版が一致しません")
    boots = (session.boot, *peers[1:5])
    if previous is not None and boots != previous:
        raise RuntimeError("試験中に起動番号が変化しました")
    return boots


def repeated_plan(single, relative):
    class Plan:
        def __init__(self):
            self.part = single()
            self.rounds = []
            self.done = False
            self.failed = False
            self.first = None

        @property
        def phase(self):
            return self.part.phase

        @property
        def index(self):
            return min(len(self.rounds) + 1, COUNT)

        @property
        def target(self):
            return self.part.target

        @property
        def leg_stops(self):
            return self.part.leg_stops

        @property
        def windows(self):
            # Legacy scoring uses the original start and final return.
            w = dict(self.part.windows)
            if self.first is not None:
                w["start"] = self.first
            return w

        def update(self, t, pose, wheels):
            if self.done or self.failed:
                raise RuntimeError("終了済みの往復試験")
            try:
                return self._update(t, pose, wheels)
            except Exception:
                self.failed = True
                raise

        def _update(self, t, pose, wheels):
            p = self.part
            v = p.update(t, pose, wheels)
            if self.first is None and "start" in p.windows:
                self.first = p.windows["start"]
            if not p.done:
                return v
            x, y, yaw = relative(p.origin, pose)
            if (
                not all(map(math.isfinite, (x, y, yaw)))
                or math.hypot(x, y) > 0.030
                or abs(yaw) > 2
            ):
                raise RuntimeError("共通始点からの帰着差が30 mm・2度の範囲外")
            self.rounds.append(
                {
                    "index": self.index,
                    "windows": dict(p.windows),
                    "leg_stops": dict(p.leg_stops),
                    "home_m_deg": [x, y, yaw],
                }
            )
            if len(self.rounds) == COUNT:
                self.done = True
            else:
                # Only a normal home dwell can authorize another outbound leg.
                # Carry over the last tick so the gap watchdog cannot be reset.
                self.part = single()
                self.part.origin = p.origin
                self.part.windows["start"] = p.windows["home"]
                self.part.phase = "out"
                self.part.since = self.part.last = t
            return 0.0

    return Plan
