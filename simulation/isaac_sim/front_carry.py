"""Plan the red front transport after a trench entry, with CAD clearance checks.

Continues a ``trench_entry.py`` result: hold the west rim, carry the front east
to the blue head zone, lower and release it, drop the held supply from the
Vortex Catcher into it, stow the arm and back out of the trench mouth.

Kinematic offline plan only. Gripper contact, the lifted basket's swing and the
ball's fall are not simulated; every pose is checked against the static field
CAD envelopes, the rules on the front (inside its trench, fully inside the
opponent head zone) and the red robot's area (outside the trench it stays red).
"""

import argparse
import json
import math
from pathlib import Path

import numpy as np
from pxr import UsdGeom

from camp_deposit_bench import CARRY, HEIGHT, RADIUS, RIM, Dock, yaw_matrix
from four_ball_physx import BASE_Z
from opening_four_ball import Clearance
from trench_entry import ROOT, snapshot

# Opening ends with Red04/09/10/11 in the camp; the next supply is carried in.
DEFAULT_HELD = "Red12"
LIFT_M = 0.03  # handoff lift waypoint: gripper 30 mm above the grasp point
MOUTH_BACKOFF_M = 0.50  # retreat target west of the trench mouth tape
# The catcher reaches about 0.45-0.50 m only between -135 and +75 deg of chassis
# +X (theta joint limits). Dock like the camp deposit: front centre 540 mm away,
# ball released 55 mm short of the centre, then turn until the front is in reach.
# Like the opening camp deposits (four_ball_physx replay, lowered-LiDAR model),
# the catcher stays at the Z upper limit, where the held ball's bottom passes
# about 5 mm above the 350 mm rim, and swings and extends R over the basket.
# Release short of the centre toward the robot, at most 110 mm (rim - ball - 5 mm).
DOCK_M = (0.540, 0.560, 0.580, 0.600, 0.620)
SLOT_M = (0.055, 0.075, 0.095, 0.110)
DROP_BEARINGS_DEG = (0, -10, 10, -20, 20, -30, 30)  # world bearing robot -> front (east = 0)
DROP_LOCAL_DEG = (0, -30, 30, -60, 60, -90, -120)  # front bearing in the chassis frame
V_MAX, A_MAX = 0.75, 0.95  # drive envelope proven on the ground (m/s, m/s^2)


def tape_range(stage, name):
    prim = stage.GetPrimAtPath(f"/Field/Tape/{name}")
    box = UsdGeom.BBoxCache(0, ["default"]).ComputeWorldBound(prim).ComputeAlignedRange()
    return np.array(box.GetMin()), np.array(box.GetMax())


def trench_geometry(stage, number):
    west_lo, west_hi = tape_range(stage, f"Trench{number}_West")
    head_lo, _ = tape_range(stage, f"Trench{number}_BlueHead")
    _, east_hi = tape_range(stage, f"Trench{number}_East")
    return dict(
        mouth_x=float(west_lo[0]),
        y=(float(west_lo[1]), float(west_hi[1])),
        head_x=(float(head_lo[0]), float(east_hi[0])),
    )


def drive_time(distance):
    """Trapezoidal rest-to-rest time for the proven ground envelope."""
    ramp = V_MAX**2 / A_MAX
    if distance <= ramp:
        return 2 * math.sqrt(distance / A_MAX)
    return 2 * V_MAX / A_MAX + (distance - ramp) / V_MAX


class Leg:
    """Front transport legs sharing one clearance guard and obstacle snapshot."""

    def __init__(self, guard, frame, entry, number, held):
        self.guard, self.number, self.held = guard, number, held
        self.geometry = trench_geometry(guard.field.stage, number)
        self.front = np.array(entry["front_xyz_m"], dtype=float)
        removed = set(frame["stored"]) | ({held} if held else set())
        positions = dict(guard.field.supplies)
        positions.update(frame["balls"])
        self.balls = np.array([p for k, p in positions.items() if k not in removed])
        camps = dict(guard.field.camps)
        camps["RedCamp"] = np.asarray(frame["basket"][:3])
        self.other_camps = np.array([v for k, v in camps.items() if k != f"Front{number}"])
        self.checked = 0

    def basket_box(self, center, lift):
        lo = np.r_[center[:2] - RIM, center[2] + lift]
        hi = np.r_[center[:2] + RIM, center[2] + lift + HEIGHT]
        return lo, hi

    def rule_violations(self, pose, boxes, basket_center, lift):
        """Front stays inside its trench; outside trenches the robot stays red."""
        reasons = []
        y0, y1 = self.geometry["y"]
        if basket_center is not None:
            lo, hi = self.basket_box(basket_center, lift)
            mouth, east = self.geometry["mouth_x"], self.geometry["head_x"][1]
            if lo[0] < mouth or hi[0] > east or lo[1] < y0 or hi[1] > y1:
                reasons.append("front leaves its trench area")
        centers, extents = boxes
        lo, hi = centers - extents, centers + extents
        opponent = hi[:, 0] > 3.5
        if np.any(opponent & ((lo[:, 1] < y0) | (hi[:, 1] > y1))):
            reasons.append("robot enters the blue court outside the trench")
        return reasons

    def clear(self, pose, q, pad, basket_center, lift, camps):
        xyz, rot = np.r_[pose[:2], BASE_Z], yaw_matrix(math.radians(pose[2]))
        self.guard.motion.dock = Dock(xyz, rot)
        moving = self.guard.bounds.boxes(self.guard.motion.body.world(q), rot, xyz)
        fixed = self.guard.bounds.boxes(None, rot, xyz, fixed=True)
        boxes = (np.vstack((moving[0], fixed[0])), np.vstack((moving[1], fixed[1])))
        payload = self.guard.motion.ball_world(q) if self.held else None
        padding = np.array([self.guard.margin + pad, self.guard.margin + pad, self.guard.margin])
        reasons = self.rule_violations(pose, boxes, basket_center, lift)
        if not self.guard.check(*boxes, padding, self.balls, camps, payload):
            reasons.append("CAD envelope touches timber, a basket, a floor supply or the held supply path")
        if basket_center is not None:
            lo, hi = self.basket_box(basket_center, lift)
            lo, hi = lo - padding, hi + padding
            walls = np.all((lo <= self.guard.wall_hi) & (hi >= self.guard.wall_lo), axis=1)
            if np.any(walls):
                reasons.append("carried front touches timber")
            # The chassis (not the gripper on the rim) must stay clear of the basket.
            chassis_lo, chassis_hi = fixed[0] - fixed[1], fixed[0] + fixed[1]
            if np.any(np.all((chassis_lo <= hi) & (chassis_hi >= lo), axis=1)):
                reasons.append("chassis overlaps the carried front")
            if payload is not None and np.linalg.norm(payload[:2] - basket_center[:2]) < RIM + RADIUS:
                if lo[2] <= payload[2] <= hi[2]:
                    reasons.append("held supply inside the carried front")
        self.checked += 1
        return reasons

    def drive(self, a, b, q, carried_offset, lift, camps, label):
        a, b = np.asarray(a, float), np.asarray(b, float)
        delta = b - a
        delta[2] = math.remainder(delta[2], 360.0)
        travel = np.linalg.norm(delta[:2]) + 0.8 * abs(math.radians(delta[2]))
        count = max(1, math.ceil(travel / 0.004))
        pad = travel / (2 * count)
        for i in range(count):
            pose = a + (i + 0.5) / count * delta
            center = None if carried_offset is None else np.r_[pose[:2] + carried_offset, self.front[2]]
            reasons = self.clear(pose, q, pad, center, lift, camps)
            if reasons:
                raise RuntimeError(f"{label}: {sorted(set(reasons))} near {np.round(pose, 4).tolist()}")
        return dict(phase=label, kind="drive", start=a.tolist(), goal=b.tolist(), arm_q=list(map(float, q)),
                    held=self.held,
                    carried_offset_m=None if carried_offset is None else list(map(float, carried_offset)),
                    distance_m=float(np.linalg.norm(delta[:2])), estimate_s=drive_time(np.linalg.norm(delta[:2])))

    def arm(self, pose, route, basket_center, lift, camps, label):
        motion = self.guard.motion
        for a, b in zip(route, route[1:]):
            a, b = np.asarray(a), np.asarray(b)
            d = np.abs(b - a)
            travel = motion.body.rotation_radius * d[0] + d[1:].sum()
            count = max(1, math.ceil(travel / 0.008))
            for i in range(count):
                q = a + (b - a) * ((i + 0.5) / count)
                reasons = self.clear(pose, q, travel / (2 * count), basket_center, lift, camps)
                if reasons:
                    raise RuntimeError(f"{label}: {sorted(set(reasons))}")
        duration = sum(1 for _ in motion.samples([np.asarray(p) for p in route])) * 0.01
        return dict(phase=label, kind="arm", pose=list(map(float, pose)), waypoints=len(route),
                    route=[list(map(float, p)) for p in route], held=self.held,
                    front_xyz_m=None if basket_center is None else list(map(float, basket_center)),
                    estimate_s=duration)


def plan(guard, frame, entry, number, held, head_fraction=0.5, steps=None, lateral_m=0.0,
         *, prefer_turn=False):
    if entry.get("status") != "ready":
        raise ValueError("The trench entry plan is not ready")
    leg = Leg(guard, frame, entry, number, held)
    motion = guard.motion
    goal = np.asarray(entry["waypoints"][-1], dtype=float)
    handoff = entry["handoff"]
    q_pre = np.asarray(handoff["pregrasp_waypoints"][-1])
    q_grasp = np.asarray(handoff["rim_ik_waypoints"][-1])
    q_lift = np.asarray(handoff["lift_ik_waypoints"][-1])
    x0, x1 = leg.geometry["head_x"]
    margin = (x1 - x0) / 2 - RIM
    if margin <= 0:
        raise ValueError("The front cannot fit inside the head zone")
    target_x = x0 + RIM + head_fraction * 2 * margin
    # lateral_m moves the placed front across the trench (+Y); the rules check
    # keeps it inside the trench.
    shift = np.array([target_x - leg.front[0], lateral_m, 0.0])
    place = goal + shift
    offset = leg.front[:2] - goal[:2]
    placed = leg.front + shift
    camps_carried = leg.other_camps
    camps_after = np.vstack((leg.other_camps, placed))

    steps = [] if steps is None else steps
    # The entry plan already verified the arm sweep to the pregrasp pose.
    steps.append(leg.arm(goal, [q_pre, q_grasp], None, 0.0, camps_carried, "close_on_rim"))
    steps.append(leg.arm(goal, [q_grasp, q_lift], leg.front, 0.0, camps_carried, "lift_front"))
    steps.append(leg.drive(goal, place, q_lift, offset, LIFT_M, camps_carried, "carry_to_head_zone"))
    steps.append(leg.arm(place, [q_lift, q_grasp], placed, 0.0, camps_carried, "lower_front"))
    # Gripper-on-rim contact is intended between pregrasp and grasp; like the
    # entry plan, this front is excluded there. The mirrored pregrasp pose is
    # checked with the placed front present by the catcher leg below.
    steps.append(leg.arm(place, [q_grasp, q_pre], None, 0.0, camps_carried, "release_rim"))

    # Stow with the supply in the catcher, close in to the camp deposit reach and
    # drop over the placed front. Try the proven 540 mm dock distance first.
    stowed = guard.stowed
    stow_tip = motion.body.world(stowed)[motion_link()][:3, 3]
    to_stow = list(motion.planner.plan(q_pre, stow_tip))
    if not to_stow:
        raise RuntimeError("Arm planner rejected the stow route after release")
    steps.append(leg.arm(place, to_stow, None, 0.0, camps_after, "stow_with_supply"))
    q_carry = np.asarray(to_stow[-1])
    failures = []
    # The strategy comparison also evaluates a turning dock. Keep the default order.
    order = []
    for turning in (prefer_turn, not prefer_turn):
        for beta in DROP_BEARINGS_DEG:
            straight = round(math.remainder(beta - place[2], 360.0), 6)
            phis = [p for p in DROP_LOCAL_DEG if p != straight] if turning else [straight]
            order.append((beta, [(d, p, k) for p in phis for d in DOCK_M for k in SLOT_M]))
    for beta, poses in order:
        for dock, phi, slot in poses:
            yaw = math.remainder(beta - phi, 360.0)
            # Keep the turn short and on the same side as the entry heading.
            yaw = place[2] + math.remainder(yaw - place[2], 360.0)
            direction = np.array([math.cos(math.radians(beta)), math.sin(math.radians(beta))])
            drop_pose = np.r_[placed[:2] - dock * direction, yaw]
            xyz, rot = np.r_[drop_pose[:2], BASE_Z], yaw_matrix(math.radians(yaw))
            motion.dock = Dock(xyz, rot)
            ball_xy = placed[:2] - slot * direction
            tip = motion.ball_local(q_carry)
            release = np.r_[(rot.T @ np.r_[ball_xy - xyz[:2], 0.0])[:2], tip[2]]
            try:
                close_in = leg.drive(place, drop_pose, q_carry, None, 0.0, camps_after, "turn_for_drop")
                drop = list(motion.catcher_route(q_carry, release))
                over = leg.arm(drop_pose, drop, None, 0.0, camps_after, "catcher_over_front")
            except (RuntimeError, ValueError) as err:
                failures.append(f"bearing {beta} local {phi} dock {dock} slot {slot}: {err}")
                continue
            break
        else:
            continue
        break
    else:
        raise RuntimeError(f"No drop pose ({len(failures)} tried): {failures}")
    steps += [close_in, over]
    leg.held = None  # released into the front
    back = list(reversed(drop))  # retrace the cleared lift/above/lower route
    steps.append(leg.arm(drop_pose, back, None, 0.0, camps_after, "stow_arm"))
    exit_pose = np.array([leg.geometry["mouth_x"] - MOUTH_BACKOFF_M, place[1], place[2]])
    steps.append(leg.drive(drop_pose, exit_pose, np.asarray(back[-1]), None, 0.0, camps_after, "exit_trench"))

    head_lo = placed[0] - RIM - x0
    head_hi = x1 - (placed[0] + RIM)
    return dict(
        status="ready",
        front=f"Front{number}",
        held_supply=held,
        front_start_xyz_m=leg.front.tolist(),
        front_placed_xyz_m=placed.tolist(),
        head_zone_x_m=[x0, x1],
        head_zone_margin_m=dict(west=head_lo, east=head_hi),
        robot_at_place=place.tolist(),
        robot_at_drop=drop_pose.tolist(),
        drop_bearing_deg=dict(world=float(beta), chassis=float(phi)),
        drop_turn_deg=float(yaw - place[2]),
        front_lateral_m=float(lateral_m),
        drop_dock_m=float(dock),
        release_offset_from_front_centre_m=float(slot),
        release_ball_bottom_above_rim_m=float(motion.ball_world(np.asarray(drop[-1]))[2] - RADIUS - placed[2] - HEIGHT),
        drop_failures=failures,
        exit_pose=exit_pose.tolist(),
        steps=steps,
        estimate_s=dict(
            drive=sum(s["estimate_s"] for s in steps if s["kind"] == "drive"),
            arm=sum(s["estimate_s"] for s in steps if s["kind"] == "arm"),
            entry=entry["trajectory"]["duration_s"],
        ),
        poses_checked=leg.checked,
        assumptions=[
            "kinematic plan; gripper contact, basket swing and the ball's fall are not simulated",
            "the held supply is already in the catcher at the trench entry",
            "the ball is released at the Z upper limit like the opening camp deposits, short of the front centre",
            "drive estimate: rest-to-rest trapezoid at 0.75 m/s and 0.95 m/s^2",
            "arm estimate: upper-board segment profile at the camp deposit speeds",
        ],
    )


def motion_link():
    from upper_motion import LINKS

    return LINKS[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entry", type=Path, required=True, help="trench_entry.py output JSON")
    parser.add_argument("--trench", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--held", default=DEFAULT_HELD, help="supply in the catcher, or 'none'")
    parser.add_argument("--head-fraction", type=float, default=0.5,
                        help="0 = front at the west limit of the head zone, 1 = east limit")
    parser.add_argument("--trace", type=Path,
                        default=ROOT / "tmp/four-ball-entry/integration-six-repeat/trace.jsonl")
    parser.add_argument("--library", type=Path,
                        default=ROOT / "tmp/upper-path/host/libupper_arm_path.so")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--head-lateral-m", type=float, default=0.0,
                        help="place the front this far across the trench (+Y) from its lane")
    parser.add_argument("--prefer-turn", action="store_true", help="Try rotating to deposit before the straight docks")
    args = parser.parse_args()
    if not 0.0 <= args.head_fraction <= 1.0:
        parser.error("--head-fraction must be in [0, 1]")
    frame = snapshot(args.trace)
    entry = json.loads(args.entry.read_text())
    guard = Clearance(args.library, {}, None)
    held = None if args.held.lower() == "none" else args.held
    steps = []
    try:
        result = plan(guard, frame, entry, args.trench, held, args.head_fraction, steps,
                      args.head_lateral_m, prefer_turn=args.prefer_turn)
    except (RuntimeError, ValueError) as err:
        # Keep the verified legs before the failure for review and animation.
        result = dict(status="rejected", front=f"Front{args.trench}", reason=str(err), steps=steps)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, indent=1, allow_nan=False))
    print(json.dumps({k: v for k, v in result.items() if k not in ("steps", "assumptions")}, indent=1))
    for step in result.get("steps", ()):
        print(f"  {step['phase']:<20} {step['kind']:<5} {step['estimate_s']:6.2f} s")
    raise SystemExit(result["status"] != "ready")


if __name__ == "__main__":
    main()
