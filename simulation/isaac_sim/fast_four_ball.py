"""Overlapped opening four-ball sequence within the rule 7.4/7.5 envelopes.

  plan   search axis overlaps and write a timeline (CPU only)
  run    replay the timeline in PhysX, then recheck clearance against the live balls

The base and arm are kinematic. Tracking error, wheel grip, suction and release delay
are outside this check. Units: m, rad, s. Axis order: x, y, yaw, theta, z, r.
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).parent
BASE_Z = 0.0338
START_LIMIT, MATCH_LIMIT = 0.700, 1.000  # rules 7.4 and 7.5
AXES = ("x", "y", "yaw", "theta", "z", "r")
X, Y, YAW, THETA, Z, R = range(6)
# speed, acceleration, deceleration. Base: V3 trench profile, capped at 0.8 m/s.
# Z/R speed: unified drive limit of 12/16 (free load). Theta and yaw are assumptions.
LIMITS = {
    "x": (0.80, 0.95, 0.65),
    "y": (0.80, 0.95, 0.65),
    "yaw": (math.radians(90), math.radians(180), math.radians(120)),
    "theta": (3.0, 8.0, 8.0),
    "z": (0.35, 1.5, 1.5),
    "r": (0.35, 2.0, 2.0),
}
CATCH_S, RELEASE_S, FALL_S = 0.20, 0.25, 1.0
LAG_S = 0.10  # any axis group may trail the others by this much
MARGIN = np.array([0.010, 0.010, 0.005])
VERTICAL_M = 0.075  # last descent onto a ball: horizontal motion must be over
VERTICAL_TOL = 0.003
TARGETS = ("Red04", "Red09", "Red10", "Red11")
PUSHED = ("Red01", "Red02", "Red03", "Red05", "Red06", "Red07")
START = (0.407, 3.466, 90.0)
START_ZONE = np.array([[0.038, 3.112], [0.738, 3.812]])
PUSH = ((X, 0.53), (Y, 4.39), (Y, 2.42))
PUSH_BLEND_S = 0.40  # sidestep still finishing when the northward push starts
# x, y, yaw[deg] and drop offset from the camp centre toward the robot
DOCKS = {
    "Red04": (1.57, 2.94, 105.0, 0.075),
    "Red09": (1.57, 2.94, 105.0, 0.075),
    "Red10": (1.52, 2.97, 80.0, 0.067),
    "Red11": (1.44, 3.01, 70.0, 0.077),
}
GROUPS = ((X, Y, YAW), (THETA, R), (Z,))


def duration(axis, distance):
    v, a, d = LIMITS[AXES[axis]]
    distance = abs(distance)
    v = min(v, math.sqrt(2 * distance * a * d / (a + d)))
    return 0.0 if distance == 0 else distance / v + v / (2 * a) + v / (2 * d)


def travel(axis, distance, t):
    """Trapezoidal displacement at time t after the start (array input)."""
    v, a, d = LIMITS[AXES[axis]]
    s = abs(distance)
    if s == 0:
        return np.zeros_like(t)
    v = min(v, math.sqrt(2 * s * a * d / (a + d)))
    end = s / v + v / (2 * a) + v / (2 * d)
    t = np.clip(t, 0, end)
    out = np.where(
        t < v / a,
        a * t * t / 2,
        np.where(t < end - v / d, v * t - v * v / (2 * a), s - d * (end - t) ** 2 / 2),
    )
    return math.copysign(1, distance) * out


class Timeline:
    def __init__(self, start):
        self.start = np.asarray(start, dtype=float)
        self.last = self.start.copy()
        self.moves = []

    def move(self, axis, target, at):
        delta = float(target) - self.last[axis]
        end = at + duration(axis, delta)
        if delta:
            busy = max((m["end"] for m in self.moves if m["axis"] == axis), default=-math.inf)
            if at < busy - 1e-9:
                raise ValueError(f"Overlapping moves on {AXES[axis]}")
            self.moves.append({"axis": axis, "at": at, "delta": delta, "end": end})
            self.last[axis] = target
        return end

    def sample(self, t, lag=(0.0, 0.0, 0.0)):
        t = np.atleast_1d(np.asarray(t, dtype=float))
        out = np.tile(self.start, (len(t), 1))
        shift = {axis: lag[i] for i, group in enumerate(GROUPS) for axis in group}
        for m in self.moves:
            out[:, m["axis"]] += travel(m["axis"], m["delta"], t - shift[m["axis"]] - m["at"])
        return out

    def copy(self):
        other = Timeline(self.start)
        other.last, other.moves = self.last.copy(), list(self.moves)
        return other


class Robot:
    """Kinematics, clearance and rule envelope from the current CAD model."""

    def __init__(self, library):
        from arm_collision import visual_triangles
        from camp_deposit_bench import (
            DEFAULT_ASSET,
            HEIGHT,
            LINKS,
            RADIUS,
            RIM,
            Field,
            Motion,
            RobotBounds,
            link_paths,
        )
        from plan_arm_tip import Pose
        from pxr import Usd, UsdGeom, UsdPhysics
        from scipy.spatial import ConvexHull

        self.field, self.bounds = Field(), RobotBounds()
        self.motion = Motion(library, self.field, self.bounds, None)
        self.body, self.Pose = self.motion.body, Pose
        self.lib = self.motion.planner.lib
        self.radius, self.rim, self.height = RADIUS, RIM, HEIGHT
        self.camp = self.field.camps["RedCamp"].copy()
        self.wall_lo, self.wall_hi = np.asarray(self.field.walls).transpose(1, 0, 2)
        zero = self.motion.ball_local(np.array([-math.pi, 0.0, 0.0, 0.0]))
        self.reach0, self.side, self.tip_z = zero[0], zero[1], zero[2]
        self.z_floor = RADIUS - BASE_Z - self.tip_z
        self.z_top = self.body.limits[1, 1] - 1e-6
        robot = Usd.Stage.Open(str(DEFAULT_ASSET))
        cache = UsdGeom.XformCache()
        paths = link_paths(robot.GetDefaultPrim().GetPath())
        base = cache.GetLocalToWorldTransform(robot.GetPrimAtPath(paths["base_link"])).GetInverse()
        fixed, self.hulls = [], {}
        for prim in robot.Traverse():
            if not prim.HasAPI(UsdPhysics.RigidBodyAPI):
                continue
            try:
                points, _ = visual_triangles(prim, cache)
            except ValueError as error:
                if "No visual mesh" not in str(error):
                    raise
                continue
            name = next((k for k in LINKS[1:] if paths[k] == prim.GetPath()), None)
            if name:
                self.hulls[name] = points[ConvexHull(points).vertices]
            else:
                m = np.asarray(cache.GetLocalToWorldTransform(prim) * base)
                fixed.append(points @ m[:3, :3] + m[3, :3])
        fixed = np.vstack(fixed)
        self.fixed_hull = fixed[ConvexHull(fixed).vertices]

    def tip(self, q):
        return self.motion.ball_local(np.r_[q, 0.0])

    def solve(self, dock, target, z, near):
        """theta, r that put the held ball over a world XY from a dock (x, y, yaw[rad])."""
        dx, dy = np.asarray(target[:2]) - dock[:2]
        d = math.hypot(dx, dy)
        r = math.sqrt(d * d - self.side**2) - self.reach0
        angle = math.atan2(dy, dx) - dock[2] - math.atan2(self.side, r + self.reach0) - math.pi
        low, high = self.body.limits[0]
        options = [angle + n * math.tau for n in range(-3, 4) if low <= angle + n * math.tau <= high]
        if not options or not self.body.limits[2, 0] <= r <= self.body.limits[2, 1]:
            raise ValueError(f"{target} is outside the arm range at {dock}")
        return min(options, key=lambda a: abs(a - near)), z, r

    def envelope(self, q, held=True):
        """Smallest square side over yaw, chassis-aligned side, and height [m]."""
        points = self.outline(q, held)
        a = np.radians(np.arange(0, 90, 0.5))
        u = np.ptp(points[:, :2] @ np.stack((np.cos(a), np.sin(a))), axis=0)
        v = np.ptp(points[:, :2] @ np.stack((-np.sin(a), np.cos(a))), axis=0)
        side = np.maximum(u, v)
        return float(side.min()), float(side[0]), float(np.ptp(points[:, 2]))

    def outline(self, q, held):
        frames = self.body.world(np.r_[q, 0.0])
        points = [self.fixed_hull] + [
            p @ frames[n][:3, :3].T + frames[n][:3, 3] for n, p in self.hulls.items()
        ]
        if held:
            a = np.linspace(0, math.tau, 25)
            points.append(self.tip(q) + self.radius * np.column_stack((np.cos(a), np.sin(a), np.zeros(25))))
        return np.vstack(points)

    def blocked(self, pose, pad, base_pad, balls, held, frozen=None):
        """Reason a pose violates clearance, or None. pad/base_pad cover the arm/chassis sweep."""
        from camp_deposit_bench import yaw_matrix

        rot, xyz = yaw_matrix(pose[YAW]), np.array([pose[X], pose[Y], BASE_Z])
        q = np.r_[pose[3:], 0.0]
        moving = self.bounds.boxes(self.body.world(q), rot, xyz)
        fixed = self.bounds.boxes(None, rot, xyz, fixed=True)
        c, e = np.vstack((moving[0], fixed[0])), np.vstack((moving[1], fixed[1]))
        grow = np.vstack((np.tile(pad, (len(moving[0]), 1)), np.tile(base_pad, (len(fixed[0]), 1))))
        lo, hi = c - e - grow, c + e + grow
        if np.any(lo[:, :2] < 0) or np.any(hi[:, 0] > 7.0):
            return "outer frame"
        if np.any(np.all((lo[:, None] <= self.wall_hi) & (hi[:, None] >= self.wall_lo), axis=2)):
            return "timber"
        d = np.maximum(np.maximum(lo[:, :2] - self.camp[:2], self.camp[:2] - hi[:, :2]), 0)
        if np.any((np.sum(d * d, axis=1) <= self.rim**2) & (lo[:, 2] <= self.camp[2] + self.height)):
            return "camp"
        if len(balls):
            d = np.maximum(np.maximum(lo[:, None] - balls, balls - hi[:, None]), 0)
            if np.any(np.sum(d * d, axis=2) <= self.radius**2):
                return "ball"
        tip = rot @ self.motion.ball_local(q) + xyz
        if held:
            side = np.linalg.norm(tip[:2] - self.camp[:2])
            if (
                tip[2] - self.radius - pad[2] <= self.camp[2] + self.height
                and side <= self.rim + self.radius + pad[0]
            ):
                return "held ball against camp"
            if len(balls) and np.any(
                np.linalg.norm(balls - tip, axis=1) <= 2 * self.radius + np.linalg.norm(pad)
            ):
                return "held ball against ball"
        if (
            frozen is not None
            and tip[2] < frozen[2] + VERTICAL_M
            and np.linalg.norm(tip[:2] - frozen[:2]) > VERTICAL_TOL
        ):
            return "sideways motion next to the target ball"
        return None

    def check(self, line, t0, t1, balls, held, frozen=None, lag=(0.0, 0.0, 0.0), step=0.004):
        """Swept check over [t0, t1]; balls may be an array or a function of time."""
        count = max(1, math.ceil((t1 - t0) / step))
        edges = line.sample(np.linspace(t0, t1, count + 1), lag)
        mids = line.sample(t0 + (np.arange(count) + 0.5) * (t1 - t0) / count, lag)
        for i, (a, b, pose) in enumerate(zip(edges, edges[1:], mids)):
            t = t0 + (i + 0.5) * (t1 - t0) / count
            d = np.abs(b - a)
            base = np.hypot(d[X], d[Y]) + 0.5 * d[YAW]
            side = base + 0.4 * d[YAW] + 0.9 * d[THETA] + d[R]
            why = self.blocked(
                pose,
                MARGIN + np.array([side, side, d[Z]]) / 2,
                MARGIN + np.array([base, base, 0]) / 2,
                balls(t) if callable(balls) else balls,
                held,
                frozen,
            )
            if (
                why is None
                and np.any(d[3:])
                and not self.lib.arm_segment_clear(self.Pose(*a[3:], 0.0), self.Pose(*b[3:], 0.0))
            ):
                why = "arm against chassis"
            if why:
                return t, why
        return None


def lags():
    yield (0.0, 0.0, 0.0)
    for i in range(3):
        for value in (LAG_S,):
            late = [0.0, 0.0, 0.0]
            late[i] = value
            yield tuple(late)
            yield tuple(value - v for v in late)


def shortest(robot, line, t0, build, balls, held, frozen, spans):
    """First feasible option in order of finishing time. Each option is a tuple of start delays."""
    options = []
    for delays in spans:
        trial = line.copy()
        try:
            end = build(trial, *delays)
        except ValueError:
            continue
        options.append((round(end, 6), sum(delays), delays, trial))
    reasons = {}
    witness = None  # recheck the last failure first: it usually repeats
    for end, _, delays, trial in sorted(options, key=lambda o: o[:3]):
        if witness and robot.check(trial, *witness[0], balls, held, frozen, witness[1], step=0.008):
            continue
        for lag in lags():
            bad = robot.check(trial, t0, end + max(lag), balls, held, frozen, lag, step=0.008)
            if bad:
                witness = (max(t0, bad[0] - 0.012), bad[0] + 0.012), lag
                reasons[bad[1]] = reasons.get(bad[1], 0) + 1
                break
        else:
            return trial, end, delays
    raise RuntimeError(f"No feasible overlap from t={t0:.2f}: {reasons}")


def stow(robot, near):
    """Start posture whose chassis-aligned envelope fits rule 7.4, closest to the first pickup."""
    best = None
    for theta in np.arange(robot.body.limits[0, 0] + 0.02, robot.body.limits[0, 1], math.radians(2)):
        for r in np.arange(0.0, 0.30, 0.01):
            q = np.array([theta, robot.z_top, r])
            if best is not None and abs(theta - near) >= best[0]:
                continue
            if robot.envelope(q, held=False)[1] <= START_LIMIT - 0.020 and robot.lib.arm_segment_clear(
                robot.Pose(*q, 0.0), robot.Pose(*q, 0.0)
            ):
                best = abs(theta - near), q
    return best[1]


def fetch_moves(line, t, dock, arm, delays):
    """Base and arm to a ball. Returns the end of each group: base/theta/r, z."""
    base, slide, lower = delays
    side = max(
        line.move(X, dock[0], t + base),
        line.move(YAW, dock[2], t + base),
        line.move(Y, dock[1], t + base + slide),
        line.move(THETA, arm[0], t),
        line.move(R, arm[2], t),
    )
    return side, line.move(Z, arm[1], t + lower)


def carry_moves(line, t, dock, arm, delays):
    """Lift and swing over the camp. The base may shift to another stop meanwhile."""
    at = t + delays[0]
    return max(
        line.move(Z, arm[1], t),
        line.move(THETA, arm[0], at),
        line.move(R, arm[2], at),
        *(line.move(axis, dock[axis], at) for axis in (X, Y, YAW)),
    )


def drop_point(robot, dock, offset):
    """Release point: offset from the camp centre toward the robot."""
    side = dock[:2] - robot.camp[:2]
    return robot.camp[:2] + side / np.linalg.norm(side) * offset


def last_descent():
    """Time from VERTICAL_M above the pickup height to its end."""
    v, _, d = LIMITS["z"]
    return (VERTICAL_M - v * v / (2 * d)) / v + v / d


def make_plan(robot, supplies, react=0.0, stops=DOCKS, drops=None):
    """react: time kept between arrival over the ball and the last descent, for a camera correction.
    drops: ball whose stop is used for the release, when it differs from the pickup stop."""
    supplies = {k: np.asarray(v, dtype=float) for k, v in supplies.items()}
    docks = {k: np.array([v[0], v[1], math.radians(v[2])]) for k, v in stops.items()}
    first = robot.solve(docks[TARGETS[0]], supplies[TARGETS[0]], robot.z_floor, -1.6)
    home = stow(robot, first[0])
    line = Timeline([START[0], START[1], math.radians(START[2]), *home])
    events = [{"t": 0.0, "kind": "start"}]
    t = line.move(*PUSH[0], 0.0) - PUSH_BLEND_S
    for axis, target in PUSH[1:]:
        t = line.move(axis, target, t)
    events.append({"t": t, "kind": "push_end"})
    delays_used = {}
    gone = set()

    def rest(extra=()):
        return np.array([p for k, p in supplies.items() if k not in gone and k not in extra])

    for index, name in enumerate(TARGETS):
        dock, ball = docks[name], supplies[name]
        theta, z, r = robot.solve(dock, ball, robot.z_floor, line.last[THETA])

        def fetch(trial, *delays, t=t, dock=dock, arm=(theta, z, r)):
            side, end = fetch_moves(trial, t, dock, arm, delays)
            if react and end - last_descent() < side + react:
                raise ValueError("no time for the camera correction")
            return max(side, end)

        lower = np.arange(0, 3.5 if index == 0 else 2.2, 0.05)
        if np.allclose(dock, line.last[:3]):
            grid = [(0.0, 0.0, w) for w in lower]
        else:
            grid = [
                (b, s, w)
                for b in ((0.0,) if index == 0 else (0.0, 0.1, 0.2, 0.4, 0.6))
                for s in np.arange(0, 1.6, 0.1)
                for w in lower
            ]
        line, t, used = shortest(robot, line, t, fetch, rest((name,)), False, ball, grid)
        delays_used[f"fetch_{name}"] = used
        t += CATCH_S
        events.append({"t": t, "kind": "catch", "ball": name})
        gone.add(name)
        other = (drops or {}).get(name, name)
        dock = docks[other]
        site = drop_point(robot, dock, stops[other][3])
        theta, z, r = robot.solve(dock, site, robot.z_top, line.last[THETA])

        def carry(trial, *delays, t=t, dock=dock, arm=(theta, z, r)):
            return carry_moves(trial, t, dock, arm, delays)

        line, t, used = shortest(
            robot, line, t, carry, rest(), True, None, [(s,) for s in np.arange(0, 1.6, 0.03)]
        )
        delays_used[f"carry_{name}"] = used
        t += RELEASE_S
        events.append({"t": t, "kind": "release", "ball": name})
        print(f"{name}: released at {t:.2f} s", flush=True)
    return line, events, delays_used


def audit(robot, line, events, balls_at, until):
    """Full nominal check against ball positions over time, plus the rule envelope."""
    held, gone, begin = False, set(), 0.0
    order = [e for e in events if e["kind"] in ("catch", "release")]
    push_end = next(e["t"] for e in events if e["kind"] == "push_end")
    failures = []
    for i, event in enumerate(order + [{"t": until, "kind": "end"}]):
        name = event.get("ball")
        skip = set(gone) | ({name} if name else set())

        def balls(t, skip=skip):
            touched = set(PUSHED) if t < push_end else set()
            return np.array([p for k, p in balls_at(t).items() if k not in skip | touched])

        frozen = None
        if event["kind"] == "catch":
            frozen = np.asarray(balls_at(event["t"])[name])
        bad = robot.check(line, begin, event["t"], balls, held, frozen)
        if bad:
            failures.append({"t_s": bad[0], "reason": bad[1], "leading_to": event})
        begin = event["t"]
        held = event["kind"] == "catch"
        if name:
            gone.add(name)
    poses = line.sample(np.arange(0, until, 0.02))
    unique = np.unique(np.round(poses[:, 3:], 4), axis=0)
    sizes = np.array([robot.envelope(q) for q in unique])
    first = robot.envelope(line.start[3:], held=False)
    c, a = math.cos(line.start[YAW]), math.sin(line.start[YAW])
    xy = robot.outline(line.start[3:], False)[:, :2] @ np.array([[c, a], [-a, c]]) + line.start[:2]
    zone = np.minimum(xy.min(axis=0) - START_ZONE[0], START_ZONE[1] - xy.max(axis=0)).min()
    speed = np.linalg.norm(np.diff(poses[:, :2], axis=0), axis=1).max() / 0.02
    return {
        "collision_free": not failures,
        "failures": failures,
        "peak_base_speed_m_s": float(speed),
        "start_mm": [round(1000 * v, 1) for v in first[1:]],
        "match_free_yaw_mm": round(1000 * sizes[:, 0].max(), 1),
        "match_chassis_aligned_mm": round(1000 * sizes[:, 1].max(), 1),
        "height_mm": round(1000 * sizes[:, 2].max(), 1),
        "start_zone_margin_mm": round(1000 * float(zone), 1),
        "rule_7_4": bool(max(first[1:]) <= START_LIMIT and zone >= 0),
        "rule_7_5": bool(sizes[:, 1:].max() <= MATCH_LIMIT),
    }


def dump(line, events, extra):
    return dict(
        axes=AXES,
        start=line.start.tolist(),
        moves=line.moves,
        events=events,
        limits={k: list(v) for k, v in LIMITS.items()},
        **extra,
    )


def load(path):
    data = json.loads(Path(path).read_text())
    line = Timeline(data["start"])
    for m in data["moves"]:
        line.moves.append(m)
        line.last[m["axis"]] += m["delta"]
    return line, data["events"], data


def blue_name(red):
    """Rotate the complete plan 180° without mirroring the asymmetric arm."""
    n = int(red[3:])
    other = n + 4 if n <= 4 else n - 4 if n <= 8 else 24 - n
    return f"Blue{other:02d}"


def opposite(p):
    return [7.0 - p[0], 6.924 - p[1], *p[2:]]


def calm_contacts(stage, camp="RedCamp", names=None):
    """Remove energy that PhysX adds when it resolves overlap. Seen before: a 30 g ball (0.10 J) threw the
    0.75 kg camp 117 mm up (0.86 J), and the resting camp jumped with no ball arriving.
    A recovery limit on the camp itself makes it creep over the floor, so only the balls get one."""
    from pxr import PhysxSchema

    if names is None:
        names = [f"Red{i:02d}" for i in range(1, 16)]
    for name in (f"Baskets/{camp}", *(f"Supplies/{n}" for n in names)):
        body = PhysxSchema.PhysxRigidBodyAPI.Apply(stage.GetPrimAtPath("/World/Field/" + name))
        body.CreateSolverVelocityIterationCountAttr(4)
        if name.startswith("Supplies"):
            body.CreateMaxDepenetrationVelocityAttr(0.2)


def plane_contact(stage):
    """Compare the field's boundingCube with a plane at the same top height.

    Keep the original floor visual, material, walls and *dynamic* baskets.
    This diagnostic variant is only for trajectories inside the field.
    """
    from pxr import PhysxSchema, UsdGeom, UsdPhysics, UsdShade

    floor = stage.GetPrimAtPath("/World/Field/Floor")
    material = UsdShade.MaterialBindingAPI(floor).ComputeBoundMaterial("physics")[0]
    UsdPhysics.CollisionAPI(floor).GetCollisionEnabledAttr().Set(False)
    plane = UsdGeom.Plane.Define(stage, "/World/GroundContact")
    plane.CreateAxisAttr(UsdGeom.Tokens.z)
    prim = plane.GetPrim()
    UsdPhysics.CollisionAPI.Apply(prim)
    props = PhysxSchema.PhysxCollisionAPI.Apply(prim)
    props.CreateRestOffsetAttr(0.0)
    props.CreateContactOffsetAttr(0.002)
    UsdShade.MaterialBindingAPI.Apply(prim).Bind(material, materialPurpose="physics")


def simulate(library, line, events, output, supplies=None, *, blue=False, plane=False, after_opening=None,
             camp_offset=None, prepare_continuation=None):
    from drive import start_app

    app = start_app(cpu_threads=4)  # must precede any pxr import
    report = {"success": False, "releases": []}
    trace = []
    try:
        from four_ball_physx import DT, FieldPhysics
        from omni.physics.tensors import create_simulation_view
        from omni.physx import get_physx_simulation_interface
        from opening_four_ball import RED, make_stage
        from pxr import Gf, UsdGeom, UsdUtils

        robot = Robot(library)
        stage = make_stage()
        if plane:
            plane_contact(stage)
            report["floor"] = "plane"
        names = {k: blue_name(k) if blue else k for k in RED}
        camp = "BlueCamp" if blue else "RedCamp"
        if camp_offset is not None:
            # Setup perturbation only. Keep the prerecorded field-frame
            # commands and all ball starts unchanged, including on blue.
            delta = np.asarray(camp_offset, dtype=float)
            if delta.shape != (2,) or not np.isfinite(delta).all() or (
                np.max(np.abs(delta)) + robot.rim > 0.175 + 1e-8
            ):
                raise ValueError("Camp must start entirely in the base")
            robot.camp[:2] += delta  # CAD checks in the team's local frame
            position = opposite(robot.camp) if blue else robot.camp
            attr = stage.GetPrimAtPath(f"/World/Field/Baskets/{camp}").GetAttribute("xformOp:translate")
            attr.Set(type(attr.Get())(*map(float, position)))
            report["camp_offset_mm"] = (delta * 1000).tolist()
        if blue:
            mover = stage.GetPrimAtPath("/World/Pusher")
            mover.GetAttribute("xformOp:translate").Set(Gf.Vec3d(*opposite(line.start[:2]), 0.0))
            UsdGeom.Xformable(mover).AddRotateZOp().Set(180.0)
            for k, v in names.items():
                if not np.allclose(
                    opposite(robot.field.supplies[k]), robot.field.supplies[v], atol=1e-6, rtol=0
                ):
                    raise ValueError(f"Incorrect 180 degree plant mapping for {k}")
        for name, xyz in (supplies or {}).items():
            prim = stage.GetPrimAtPath(f"/World/Field/Supplies/{names[name]}")
            if blue:
                xyz = opposite(xyz)
            op = next(
                o
                for o in UsdGeom.Xformable(prim).GetOrderedXformOps()
                if o.GetOpName() == "xformOp:translate"
            )
            op.Set(type(op.Get())(*map(float, xyz)))
        calm_contacts(stage, camp, names.values())
        if prepare_continuation is not None:
            prepare_continuation(stage)
        cache = UsdUtils.StageCache.Get()
        cache_id = cache.Insert(stage)
        engine = get_physx_simulation_interface()
        engine.attach_stage(cache_id.ToLongInt())
        try:
            engine.simulate(DT, 0.0)
            engine.fetch_results()
            tensor = create_simulation_view("numpy", stage_id=cache_id.ToLongInt())
            physics = FieldPhysics(engine, tensor, names.values(), camp=camp)
            physics.balls = {k: physics.balls[v] for k, v in names.items()}
            car = tensor.create_rigid_body_view("/World/Pusher")

            def pusher(x, y, z=0.0, turn=0.0):
                # The box and the low-frame proxy both start in the original
                # CAD +90 degree orientation. Apply only the change from it.
                s, c = math.sin(turn / 2), math.cos(turn / 2)
                if blue:
                    return np.array([[7.0 - x, 6.924 - y, z, 0.0, 0.0, c, -s]], dtype=np.float32)
                return np.array([[x, y, z, 0.0, 0.0, s, c]], dtype=np.float32)

            def place(x, y, turn=0.0):
                target = pusher(x, y, turn=turn)
                car.set_kinematic_targets(target, physics.indices)

            place(*line.start[:2])
            for _ in range(round(1 / DT)):
                physics.step()
            camp0 = physics.basket_pose()[:3].copy()
            if camp_offset is not None:
                report["initial_error_mm"] = float(1000 * np.linalg.norm(camp0[:2] - position[:2]))
            initial = {k: v.get_transforms()[0, :3].copy() for k, v in physics.balls.items()}
            push_end = next(e["t"] for e in events if e["kind"] == "push_end")
            queue = [e for e in events if e["kind"] in ("catch", "release")]
            until = queue[-1]["t"] + FALL_S
            poses = line.sample(np.arange(1, round(until / DT) + 1) * DT)
            from camp_deposit_bench import yaw_matrix

            stored = []
            parked = False
            for i, pose in enumerate(poses, 1):
                t = i * DT
                tip = yaw_matrix(pose[YAW]) @ robot.tip(pose[3:]) + np.array([pose[X], pose[Y], BASE_Z])
                if blue:
                    tip = np.array(opposite(tip))
                if t <= push_end:
                    place(*pose[:2], pose[YAW]-line.start[YAW])
                elif not parked:
                    # The CAD audit replaces the push proxy once the pushing is over.
                    up = pusher(pose[X], pose[Y], 5.0)
                    car.set_transforms(up, physics.indices)
                    car.set_kinematic_targets(up, physics.indices)
                    parked = True
                physics.step(tip if physics.held else None)
                if queue and t >= queue[0]["t"] - 1e-9:
                    event = queue.pop(0)
                    name = event["ball"]
                    if event["kind"] == "catch":
                        physics.catch(name, tip)
                    else:
                        basket = physics.basket_pose()
                        p = physics.point_in_basket(name, basket)
                        report["releases"].append(
                            {
                                "ball": names[name],
                                "t_s": t,
                                "center_offset_mm": 1000 * float(np.hypot(*p[:2])),
                                "above_rim_mm": 1000 * float(p[2] - physics.radius - physics.height),
                            }
                        )
                        physics.held = None
                        stored.append((name, t))
                basket = physics.basket_pose()
                for name, at in stored:
                    if t > at + 0.6 and not physics.inside(name, basket):
                        raise RuntimeError(f"{names[name]} is outside the camp at {t:.2f} s")
                # A time-stretched opening may end between 20 ms samples.
                if i % 10 == 0 or (after_opening is not None and i == len(poses)):
                    actual = pose.tolist()
                    if blue:
                        actual = opposite(actual)
                        actual[YAW] += math.pi
                    trace.append(
                        {
                            "t_s": round(t, 4),
                            "pose": actual,
                            "held": names.get(physics.held),
                            "stored": [names[n] for n, _ in stored],
                            "balls": {
                                names[k]: v.get_transforms()[0, :3].tolist()
                                for k, v in physics.balls.items()
                            },
                            "basket": basket.tolist(),
                        }
                    )
            report["basket_peak_lift_mm"] = 1000 * max(f["basket"][2] for f in trace)
            report["basket_shift_mm"] = 1000 * float(np.linalg.norm(physics.basket_pose()[:3] - camp0))
            keep = [n for n in RED if n not in PUSHED and n not in TARGETS]
            report["untouched_shift_mm"] = {
                names[k]: round(
                    1000
                    * max(
                        float(np.linalg.norm(np.array(f["balls"][names[k]]) - initial[k])) for f in trace
                    ),
                    3,
                )
                for k in keep
            }
            report["push_end_balls"] = next(f["balls"] for f in trace if f["t_s"] >= push_end)
            report["stored"] = [names[n] for n in TARGETS if physics.inside(n, physics.basket_pose())]
            times = np.array([f["t_s"] for f in trace])

            def local_balls(t):
                balls = trace[min(int(np.searchsorted(times, t)), len(trace) - 1)]["balls"]
                return {k: opposite(balls[v]) for k, v in names.items()} if blue else balls

            report["audit"] = audit(robot, line, events, local_balls, until)
            report["last_release_s"] = stored[-1][1]
            report["success"] = (
                len(report["stored"]) == 4
                and report["audit"]["collision_free"]
                and report["audit"]["rule_7_4"]
                and report["audit"]["rule_7_5"]
                and max(report["untouched_shift_mm"].values()) < 5
                and report["basket_shift_mm"] < 5
            )
            if after_opening is not None and report["success"]:
                # Keep the physical state: no second stage, reset or replacement
                # of earlier balls. Fail closed if the continuation raises.
                report["success"] = False
                result = after_opening(physics, tensor, robot, poses[-1], trace, blue)
                report["continuation"] = result
                report["success"] = bool(result["success"])
        finally:
            engine.detach_stage()
            cache.Erase(cache_id)
    except Exception as error:  # noqa: BLE001 - persist a failed result before Kit shutdown
        report["failure"] = f"{type(error).__name__}: {error}"
    finally:
        (output / "summary.json").write_text(json.dumps(report, indent=2) + "\n")
        with (output / "trace.jsonl").open("w") as stream:
            for frame in trace:
                stream.write(json.dumps(frame, separators=(",", ":")) + "\n")
        print(json.dumps({k: v for k, v in report.items() if k != "push_end_balls"}, indent=1), flush=True)
        app.close(exit_code=int(not report["success"]))


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("command", choices=("plan", "run"))
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--plan", type=Path, default=HERE / "fast_four_ball_plan.json")
    parser.add_argument(
        "--balls", type=Path, help="summary.json of an earlier run, for the pushed ball positions"
    )
    parser.add_argument("--output", type=Path, help="new directory for run")
    args = parser.parse_args()
    if args.command == "run":
        if args.output is None:
            parser.error("run needs --output")
        args.output.mkdir(parents=True)
        line, events, _ = load(args.plan)
        simulate(args.library, line, events, args.output)
        return
    robot = Robot(args.library)
    supplies = {k: v for k, v in robot.field.supplies.items() if k.startswith("Red")}
    if args.balls:
        moved = json.loads(args.balls.read_text())["push_end_balls"]
        supplies.update({k: np.array(moved[k]) for k in PUSHED})
    else:
        supplies = {k: v for k, v in supplies.items() if k not in PUSHED}
    line, events, delays = make_plan(robot, supplies)
    result = audit(robot, line, events, lambda t: supplies, events[-1]["t"])
    args.plan.write_text(
        json.dumps(dump(line, events, {"delays_s": delays, "audit": result}), indent=1) + "\n"
    )
    print(json.dumps(result, indent=1))
    for event in events:
        print(event)


if __name__ == "__main__":
    main()
