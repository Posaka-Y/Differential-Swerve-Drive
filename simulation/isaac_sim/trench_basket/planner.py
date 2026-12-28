"""State machine, smooth trajectory segments, and safety guards for trench basket recovery."""

from __future__ import annotations

import ctypes as ct
import math
from dataclasses import dataclass
from enum import Enum

import numpy as np

from simulation.match_strategy.displaced import (
    LOOK_BACK,
    SPIN_A,
    SPIN_V,
    RecoveryPath,
    route,
)
from simulation.match_strategy.geometry import COURSE, LANES, clearance, trapezoid

# Guard thresholds (explicitly documented in README)
PREGRASP_XY_TOL_M = 0.020  # Max 3-wheel base XY tracking residual before closing gripper
PREGRASP_YAW_TOL_DEG = 3.0  # Max 3-wheel base yaw residual before closing gripper
JAW_RADIAL_WINDOW_MM = 12.0  # Assumed jaw radial capture window (uncalibrated on real hardware)
JAW_TANGENT_WINDOW_DEG = 6.0  # Assumed jaw tangent angle capture window
MAX_TILT_DEG = 6.0  # Max safe chassis tilt angle
MIN_WOOD_CLEARANCE_M = 0.005  # Minimum CAD wood clearance (5 mm)
UNLOADED_TURN_V = 1.25  # rad/s (conservative for 3-wheel physical tracking)
UNLOADED_TURN_A = 2.20  # rad/s^2
CARRY_SPEED = 0.65  # m/s (smooth 3-wheel carry with dynamic cargo balls)
CARRY_ACCEL = 0.80  # m/s^2
APPROACH_SPEED = 0.60  # m/s
APPROACH_ACCEL = 0.80  # m/s^2
LOADED_TURN_V = 0.75  # rad/s
LOADED_TURN_A = 0.95  # rad/s^2


class Phase(str, Enum):
    ENTRY_SETTLE = "entry_settle"
    TURN_TO_SCAN = "turn_to_scan"
    RETREAT_TO_SCAN = "retreat_to_scan"
    LIDAR_SCAN = "lidar_scan"
    SAFE_ABORT_RETURN = "safe_abort_return"
    ABORTED = "aborted"
    RETURN_FROM_SCAN = "return_from_scan"
    TURN_TO_APPROACH = "turn_to_approach"
    OBLIQUE_APPROACH = "oblique_approach"
    PREGRASP_CHECK = "pregrasp_check"
    PREGRASP = "pregrasp"
    GRIP_CLOSE = "grip_close"
    LIFT = "lift"
    PIVOT_ALIGN = "pivot_align"
    CARRY_TO_HEAD = "carry_to_head"
    LOWER_PLACE = "lower_place"
    RELEASE_GRIP = "release_grip"
    STOW_ARM = "stow_arm"
    EXIT_TRENCH = "exit_trench"
    DONE = "done"


PHASE_LABELS_JA = {
    Phase.ENTRY_SETTLE: "トレンチ入口待機（安定化）",
    Phase.TURN_TO_SCAN: "低位置LiDAR正対へ180°旋回",
    Phase.RETREAT_TO_SCAN: "計測位置へ160 mm後退",
    Phase.LIDAR_SCAN: "低位置LiDAR 3走査再計測",
    Phase.SAFE_ABORT_RETURN: "安全中止：退避・原点姿勢復帰",
    Phase.ABORTED: "安全中止完了（無理把持なし）",
    Phase.RETURN_FROM_SCAN: "入口待機点へ前進復帰",
    Phase.TURN_TO_APPROACH: "把持向きへ180°旋回",
    Phase.OBLIQUE_APPROACH: "ずれたかごへ斜め把持アプローチ",
    Phase.PREGRASP_CHECK: "把持前位置・姿勢ガード確認",
    Phase.PREGRASP: "上半身プレグラスプ移動",
    Phase.GRIP_CLOSE: "縁へ降下・グリッパー把持",
    Phase.LIFT: "その場で30 mm持ち上げ",
    Phase.PIVOT_ALIGN: "浮かせたまま車体向きを中央へ復帰",
    Phase.CARRY_TO_HEAD: "トレンチ中央を相手側ヘッドへ搬送",
    Phase.LOWER_PLACE: "相手側ヘッド中央へ降下・設置",
    Phase.RELEASE_GRIP: "縁の把持を解除",
    Phase.STOW_ARM: "上半身を収納姿勢へ復帰",
    Phase.EXIT_TRENCH: "トレンチから安全脱出",
    Phase.DONE: "全工程完了（設置・脱出成功）",
}


@dataclass(frozen=True)
class BaseSegment:
    """Rest-to-rest trapezoidal motion segment in (x [m], y [m], yaw [rad])."""

    phase: Phase
    start: np.ndarray  # (3,)
    end: np.ndarray  # (3,)
    duration: float
    arm_start: np.ndarray  # (3,) theta, z, r
    arm_end: np.ndarray  # (3,)
    arm_phase_key: str | None = None  # F405 arm_path key if using C segment sampling
    basket_held: bool = False
    v_lin: float = APPROACH_SPEED
    a_lin: float = APPROACH_ACCEL
    v_ang: float = UNLOADED_TURN_V
    a_ang: float = UNLOADED_TURN_A

    def eval_base(self, local_t: float) -> tuple[np.ndarray, np.ndarray]:
        """Return (pose[3], vel[3]) at local_t in [0, duration]."""
        if self.duration <= 1e-9:
            return self.end.copy(), np.zeros(3, dtype=float)
        t = min(max(local_t, 0.0), self.duration)
        delta = self.end - self.start
        if np.max(np.abs(delta)) < 1e-10:
            return self.start.copy(), np.zeros(3, dtype=float)
        # Synchronized symmetric trapezoidal profile in normalized s in [0, 1]
        # Choose ramp fraction such that both linear and angular accel limits are respected
        d_lin = float(np.linalg.norm(delta[:2]))
        d_ang = abs(float(delta[2]))
        ramp = 0.0
        if d_lin > 1e-9:
            ramp = max(ramp, min(0.5 * self.duration, self.v_lin / self.a_lin))
        if d_ang > 1e-9:
            ramp = max(ramp, min(0.5 * self.duration, self.v_ang / self.a_ang))
        ramp = min(ramp, 0.45 * self.duration)
        if ramp < 1e-6:
            s = t / self.duration
            ds = 1.0 / self.duration
        else:
            v_norm = 1.0 / (self.duration - ramp)
            a_norm = v_norm / ramp
            if t < ramp:
                s = 0.5 * a_norm * t * t
                ds = a_norm * t
            elif t <= self.duration - ramp:
                s = 0.5 * a_norm * ramp * ramp + v_norm * (t - ramp)
                ds = v_norm
            else:
                rem = self.duration - t
                s = 1.0 - 0.5 * a_norm * rem * rem
                ds = a_norm * rem
        pose = self.start + s * delta
        vel = ds * delta
        return pose, vel


def segment_duration(
    start: np.ndarray,
    end: np.ndarray,
    v_lin: float = APPROACH_SPEED,
    a_lin: float = APPROACH_ACCEL,
    v_ang: float = UNLOADED_TURN_V,
    a_ang: float = UNLOADED_TURN_A,
    min_s: float = 0.0,
) -> float:
    """Compute synchronized rest-to-rest duration respecting linear and angular limits."""
    d_lin = float(np.linalg.norm(end[:2] - start[:2]))
    d_ang = abs(float(end[2] - start[2]))
    t_lin = trapezoid(d_lin, v_lin, a_lin) if d_lin > 1e-9 else 0.0
    t_ang = trapezoid(d_ang, v_ang, a_ang) if d_ang > 1e-9 else 0.0
    return max(t_lin, t_ang, min_s)


def sample_arm_route(
    arm_lib,
    pose_cls,
    route_pair: list[list[float]],
    duration: float,
    local_t: float,
    dwell_start_s: float = 0.0,
    dwell_end_s: float = 0.0,
) -> np.ndarray:
    """Sample F405 C arm_path segment if available, else smooth linear interpolation."""
    q0 = np.array(route_pair[0][:3], dtype=float)
    q1 = np.array(route_pair[1][:3], dtype=float)
    move_s = max(1e-4, duration - dwell_start_s - dwell_end_s)
    t_eff = min(max(local_t - dwell_start_s, 0.0), move_s)
    if arm_lib is not None and pose_cls is not None:
        start_p = pose_cls(*route_pair[0])
        end_p = pose_cls(*route_pair[1])
        out = pose_cls()
        if arm_lib.arm_segment_sample(start_p, end_p, move_s, t_eff, ct.byref(out)):
            return np.array([out.theta, out.z, out.r], dtype=float)
    u = t_eff / move_s
    return q0 + u * (q1 - q0)


def check_arm_routes_clear(arm_lib, pose_cls, g: dict) -> tuple[bool, str | None]:
    """Verify all upper-body F405 arm routes for the lane are self-collision free."""
    if arm_lib is None or pose_cls is None:
        return True, None
    for key in ("pregrasp", "close_on_rim", "lift_front", "lower_front", "release_rim", "stow_with_supply"):
        pair = g["arm_routes"][key]
        if not arm_lib.arm_segment_clear(pose_cls(*pair[0]), pose_cls(*pair[1])):
            return False, f"arm_self_collision:{key}"
    return True, None


def build_scan_segments(lane_index: int) -> list[BaseSegment]:
    """Segments from trench entry staging -> 180 deg turn -> 160 mm retreat -> stationary LiDAR scan."""
    g = LANES[lane_index]
    stowed = np.array(g["arm_routes"]["pregrasp"][0][:3], dtype=float)
    sx, sy, sa_deg = g["stage"]
    sa = math.radians(sa_deg)
    stage_pose = np.array([sx, sy, sa], dtype=float)
    # Turn +180 deg (to +90 deg CAD yaw) so lowered LiDAR (-90 deg CAD) faces +X into trench
    look_pose = np.array([sx, sy, sa + math.pi], dtype=float)
    scan_pose = np.array([sx - LOOK_BACK, sy, sa + math.pi], dtype=float)

    return [
        BaseSegment(
            phase=Phase.ENTRY_SETTLE,
            start=stage_pose,
            end=stage_pose,
            duration=0.35,
            arm_start=stowed,
            arm_end=stowed,
        ),
        BaseSegment(
            phase=Phase.TURN_TO_SCAN,
            start=stage_pose,
            end=look_pose,
            duration=segment_duration(stage_pose, look_pose) + 0.25,
            arm_start=stowed,
            arm_end=stowed,
        ),
        BaseSegment(
            phase=Phase.RETREAT_TO_SCAN,
            start=look_pose,
            end=scan_pose,
            duration=segment_duration(look_pose, scan_pose, v_lin=0.35, a_lin=0.60) + 0.20,
            arm_start=stowed,
            arm_end=stowed,
            v_lin=0.35,
            a_lin=0.60,
        ),
        BaseSegment(
            phase=Phase.LIDAR_SCAN,
            start=scan_pose,
            end=scan_pose,
            duration=0.35,  # Settle + 3x25ms LiDAR sweeps
            arm_start=stowed,
            arm_end=stowed,
        ),
    ]


def build_safe_abort_segments(lane_index: int, current_pose: np.ndarray) -> list[BaseSegment]:
    """Safe abort recovery: retreat cleanly back to staging point without entering trench."""
    g = LANES[lane_index]
    stowed = np.array(g["arm_routes"]["pregrasp"][0][:3], dtype=float)
    sx, sy, sa_deg = g["stage"]
    stage_look = np.array([sx, sy, math.radians(sa_deg) + math.pi], dtype=float)
    stage_home = np.array([sx, sy, math.radians(sa_deg)], dtype=float)
    return [
        BaseSegment(
            phase=Phase.SAFE_ABORT_RETURN,
            start=current_pose.copy(),
            end=stage_look,
            duration=segment_duration(current_pose, stage_look, v_lin=0.35, a_lin=0.60, min_s=0.30) + 0.15,
            arm_start=stowed,
            arm_end=stowed,
            v_lin=0.35,
            a_lin=0.60,
        ),
        BaseSegment(
            phase=Phase.ABORTED,
            start=stage_look,
            end=stage_home,
            duration=segment_duration(stage_look, stage_home, min_s=0.30) + 0.20,
            arm_start=stowed,
            arm_end=stowed,
        ),
    ]


def plan_recovery_from_estimate(
    lane_index: int,
    estimated_xy: tuple[float, float],
    uncertainty_m: float = 0.005,
    arm_lib=None,
    pose_cls=None,
) -> tuple[RecoveryPath | None, str | None]:
    """Validate oblique grasp plan and safety margins using only the LiDAR-estimated center."""
    g = LANES[lane_index]
    try:
        plan = route(lane_index, estimated_xy, method="pivot")
    except ValueError:
        return None, "outside_trench"

    if not plan.allowed(uncertainty_m):
        return None, "margin_insufficient"

    # Verify wood clearance along approach, pivot, carry, and exit
    min_wood = min(
        plan.wood_m,
        clearance(tuple(g["stage"]), plan.pickup),
        clearance(plan.pickup, plan.aligned),
        clearance(plan.aligned, tuple(g["place"])),
        clearance(tuple(g["place"]), tuple(g["exit"])),
    )
    if min_wood < MIN_WOOD_CLEARANCE_M - 1e-6:
        return None, "wood_clearance_insufficient"

    arm_ok, arm_reason = check_arm_routes_clear(arm_lib, pose_cls, g)
    if not arm_ok:
        return None, arm_reason

    return plan, None


def build_grasp_and_exit_segments(lane_index: int, plan: RecoveryPath) -> list[BaseSegment]:
    """Build full post-scan execution sequence: return -> oblique grasp -> lift -> pivot -> carry -> place -> exit."""
    g = LANES[lane_index]
    ar = g["arm_routes"]
    stowed = np.array(ar["pregrasp"][0][:3], dtype=float)
    pregrasp_q = np.array(ar["pregrasp"][1][:3], dtype=float)
    grip_q = np.array(ar["close_on_rim"][1][:3], dtype=float)
    lifted_q = np.array(ar["lift_front"][1][:3], dtype=float)

    sx, sy, sa_deg = g["stage"]
    sa = math.radians(sa_deg)
    scan_pose = np.array([sx - LOOK_BACK, sy, sa + math.pi], dtype=float)
    look_pose = np.array([sx, sy, sa + math.pi], dtype=float)
    stage_pose = np.array([sx, sy, sa], dtype=float)

    pickup_pose = np.array([plan.pickup[0], plan.pickup[1], math.radians(plan.pickup[2])], dtype=float)
    aligned_pose = np.array([plan.aligned[0], plan.aligned[1], math.radians(plan.aligned[2])], dtype=float)
    place_pose = np.array([g["place"][0], g["place"][1], math.radians(g["place"][2])], dtype=float)
    exit_pose = np.array([g["exit"][0], g["exit"][1], math.radians(g["exit"][2])], dtype=float)

    return [
        BaseSegment(
            phase=Phase.RETURN_FROM_SCAN,
            start=scan_pose,
            end=look_pose,
            duration=segment_duration(scan_pose, look_pose, v_lin=0.35, a_lin=0.60) + 0.15,
            arm_start=stowed,
            arm_end=stowed,
            v_lin=0.35,
            a_lin=0.60,
        ),
        BaseSegment(
            phase=Phase.TURN_TO_APPROACH,
            start=look_pose,
            end=stage_pose,
            duration=segment_duration(look_pose, stage_pose) + 0.25,
            arm_start=stowed,
            arm_end=stowed,
        ),
        BaseSegment(
            phase=Phase.OBLIQUE_APPROACH,
            start=stage_pose,
            end=pickup_pose,
            duration=segment_duration(stage_pose, pickup_pose, v_lin=APPROACH_SPEED, a_lin=APPROACH_ACCEL) + 0.30,
            arm_start=stowed,
            arm_end=stowed,
            v_lin=APPROACH_SPEED,
            a_lin=APPROACH_ACCEL,
        ),
        BaseSegment(
            phase=Phase.PREGRASP_CHECK,
            start=pickup_pose,
            end=pickup_pose,
            duration=0.30,  # Settle before checking pre-grasp alignment guard
            arm_start=stowed,
            arm_end=stowed,
        ),
        BaseSegment(
            phase=Phase.PREGRASP,
            start=pickup_pose,
            end=pickup_pose,
            duration=float(g["fast_pre"]),
            arm_start=stowed,
            arm_end=pregrasp_q,
            arm_phase_key="pregrasp",
        ),
        BaseSegment(
            phase=Phase.GRIP_CLOSE,
            start=pickup_pose,
            end=pickup_pose,
            duration=float(g["fast_turn"]["close_on_rim"]),
            arm_start=pregrasp_q,
            arm_end=grip_q,
            arm_phase_key="close_on_rim",
        ),
        BaseSegment(
            phase=Phase.LIFT,
            start=pickup_pose,
            end=pickup_pose,
            duration=float(g["fast_turn"]["lift_front"]),
            arm_start=grip_q,
            arm_end=lifted_q,
            arm_phase_key="lift_front",
            basket_held=True,
        ),
        BaseSegment(
            phase=Phase.PIVOT_ALIGN,
            start=pickup_pose,
            end=aligned_pose,
            duration=segment_duration(
                pickup_pose,
                aligned_pose,
                v_lin=CARRY_SPEED,
                a_lin=CARRY_ACCEL,
                v_ang=min(LOADED_TURN_V, SPIN_V),
                a_ang=min(LOADED_TURN_A, SPIN_A),
                min_s=0.10,
            )
            + (0.25 if abs(plan.angle) > 1e-4 else 0.0),
            arm_start=lifted_q,
            arm_end=lifted_q,
            basket_held=True,
            v_lin=CARRY_SPEED,
            a_lin=CARRY_ACCEL,
            v_ang=min(LOADED_TURN_V, SPIN_V),
            a_ang=min(LOADED_TURN_A, SPIN_A),
        ),
        BaseSegment(
            phase=Phase.CARRY_TO_HEAD,
            start=aligned_pose,
            end=place_pose,
            duration=segment_duration(aligned_pose, place_pose, v_lin=CARRY_SPEED, a_lin=CARRY_ACCEL) + 0.30,
            arm_start=lifted_q,
            arm_end=lifted_q,
            basket_held=True,
            v_lin=CARRY_SPEED,
            a_lin=CARRY_ACCEL,
        ),
        BaseSegment(
            phase=Phase.LOWER_PLACE,
            start=place_pose,
            end=place_pose,
            duration=float(g["fast_turn"]["lower_front"]),
            arm_start=lifted_q,
            arm_end=grip_q,
            arm_phase_key="lower_front",
            basket_held=True,
        ),
        BaseSegment(
            phase=Phase.RELEASE_GRIP,
            start=place_pose,
            end=place_pose,
            duration=float(g["fast_turn"]["release_rim"]),
            arm_start=grip_q,
            arm_end=pregrasp_q,
            arm_phase_key="release_rim",
        ),
        BaseSegment(
            phase=Phase.STOW_ARM,
            start=place_pose,
            end=place_pose,
            duration=float(g["fast_turn"]["stow_with_supply"]),
            arm_start=pregrasp_q,
            arm_end=stowed,
            arm_phase_key="stow_with_supply",
        ),
        BaseSegment(
            phase=Phase.EXIT_TRENCH,
            start=place_pose,
            end=exit_pose,
            duration=segment_duration(place_pose, exit_pose, v_lin=COURSE["speed"], a_lin=COURSE["accel"]) + 0.25,
            arm_start=stowed,
            arm_end=stowed,
            v_lin=float(COURSE["speed"]),
            a_lin=float(COURSE["accel"]),
        ),
    ]
