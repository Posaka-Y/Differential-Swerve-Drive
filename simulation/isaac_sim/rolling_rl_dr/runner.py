"""Closed-loop DR-PPO runner preserving every safety guard of rolling.driveby.

Never modifies any file in ``rolling/``. Reuses the exact ``Audit``,
``SearchPickup``, ``MovingArm``, ``MovingFeedback``, ``ScanTracks``,
``WallScale``, ``first_returns``, ``observe``, ``photograph``, and
``fast_route.choose_fast`` implementations and identical pass/fail criteria.
"""

from __future__ import annotations

import ctypes
import math
import time
from collections import deque
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from rolling import fast_route
from rolling.approach import (
    ACQUIRE,
    DIRECT_END,
    DIRECT_GATE,
    END,
    GATE,
    R_PICK,
    SCAN_END,
    Cue,
    bypass,
    first_returns,
    observe,
    scan_path,
)
from rolling.arm import DT
from rolling.bench import GENERATION
from rolling.driveby import IDX, NAMES, Options, display_name, photograph
from rolling.intercept import BlockedStep, MovingArm, MovingFeedback
from rolling.lidar_tracks import WallScale
from rolling.search_route import Footprint, choose as py_choose, obstacles as raw_obstacles
from rolling.sequence import AGE, CARRY, DWELL, POS, SPEED
from rolling.transfer import SearchPickup, Transfer, report as cue_report
from scipy.interpolate import CubicHermiteSpline

from .features import planner_observations


def _track_mean_time(tr) -> float:
    if not tr.samples:
        return float(tr.cue.stamp)
    return float(np.mean([t for t, _ in tr.samples]))


def _choose_with_rl(scan, tracks, robot, as_of, *, reserve_motion: bool, extra_margin: float, cost_bias: np.ndarray, use_fast: bool = True):
    """Select the best feasible route using C++ fast_route with RL safety margin & cost bias."""
    cand_tracks = tracks.candidates(as_of)
    if not cand_tracks:
        return None, None
    others = raw_obstacles(tracks, robot)
    # Apply uncertainty-aware safety margin inflation ONLY (>= original margin, never smaller)
    if extra_margin > 0.0:
        inflated = []
        for c in others:
            inflated.append(replace(c, margin=max(float(c.margin), float(extra_margin))))
        # Map track cues to their inflated counterparts for obstacle exclusion
        cue_map = {id(old): new for old, new in zip(others, inflated)}
        others = inflated
    else:
        cue_map = {id(c): c for c in others}

    if use_fast:
        try:
            lib = fast_route.load_library()
            hull, fp = fast_route.get_footprint(robot)
            best = None
            for i, tr in enumerate(cand_tracks):
                # Build a single-candidate request so we can score with RL cost_bias
                req = fast_route.RollingSearchRequest()
                scan_end = float(scan.x[-1])
                req.scan_end = scan_end
                for order in range(3):
                    val = scan(scan_end, order)
                    for d in range(3):
                        req.scan_end_state[order][d] = float(val[d])
                req.reach = float(robot.reach0 + R_PICK)
                req.side = float(robot.side)
                req.reserve_motion = 1 if reserve_motion else 0

                nobs = min(len(others), fast_route.ROLLING_MAX_OBSTACLES)
                req.num_obstacles = nobs
                obs_idx = -1
                mapped_cue = cue_map.get(id(tr.cue), tr.cue)
                for j in range(nobs):
                    req.obstacles[j] = fast_route._cue_to_c(others[j])
                    if others[j] is mapped_cue:
                        obs_idx = j

                req.num_candidates = 1
                req.candidates[0] = fast_route.RollingCandidate(
                    cue=fast_route._cue_to_c(tr.cue),
                    sigma_v=float(tr.sigma_v),
                    obstacle_index=obs_idx,
                    track_index=0,
                )
                res = fast_route.RollingSearchResult()
                rc = lib.rolling_route_choose(ctypes.byref(req), ctypes.byref(fp), ctypes.byref(res))
                if rc == 0 and res.found:
                    total_cost = float(res.cost) + float(cost_bias[i])
                    if best is None or total_cost < best[0]:
                        best = (total_cost, i, tr, res)
            if best is None:
                return None, None
            _, _, tr, res = best
            mapped_sel = cue_map.get(id(tr.cue), tr.cue)
            track, plan = fast_route.reconstruct_rendezvous(scan, [tr], others, hull, robot, res)
            if plan is not None:
                plan.neighbors = [c for c in others if c is not mapped_sel and c is not tr.cue]
            return track, plan
        except FileNotFoundError:
            pass
    # Fallback to Python search_route.choose if C++ library unavailable
    return py_choose(scan, tracks, robot, as_of, reserve_motion=reserve_motion)


class RLTransfer(Transfer):
    """Sensor-only Transfer enhanced with PlannerPolicy (or C++ fast_route for baseline)."""

    def __init__(
        self,
        *,
        motion_prior: bool = False,
        early_camera: bool = False,
        planner_policy=None,
        use_fast: bool = True,
    ):
        super().__init__(
            motion_prior=False if planner_policy is not None else motion_prior,
            early_camera=early_camera,
        )
        self.planner_policy = planner_policy
        self.use_fast = use_fast
        self._last_v_scale = 1.0
        self._last_common_sub = 0.0
        self._last_v_common = np.zeros(2, dtype=float)

    def _filter_cue(self, tr, v_scale: float, common_sub: float, v_common: np.ndarray) -> Cue:
        c = tr.cue
        v_base = c.velocity - common_sub * v_common
        v_new = v_scale * v_base
        spd = float(np.linalg.norm(v_new))
        if spd > 0.16:
            v_new = v_new * (0.16 / spd)
        elif spd < 0.003 and spd < 2.0 * tr.sigma_v:
            v_new = np.zeros(2, dtype=float)
        t_mean = _track_mean_time(tr)
        xy_mean = c.xy - (c.stamp - t_mean) * c.velocity
        p_new = xy_mean + (c.stamp - t_mean) * v_new
        return Cue(p_new, v_new, c.stamp, c.frames, c.rms, margin=c.margin)

    def plan(self, scan, robot, as_of=SCAN_END):
        self.log["plan_at_s"] = as_of
        self.log["occluded_obstacles"] = len(self.tracks.lost)
        cand_tracks = self.tracks.candidates(as_of)
        self.log["candidates"] = [{"track": tr.key, **cue_report(tr.cue)} for tr in cand_tracks]

        if self.planner_policy is None:
            if self.use_fast:
                try:
                    self.track, self.route = fast_route.choose_fast(
                        scan, self.tracks, robot, as_of, reserve_motion=self.early_camera
                    )
                except FileNotFoundError:
                    self.track, self.route = py_choose(
                        scan, self.tracks, robot, as_of, reserve_motion=self.early_camera
                    )
            else:
                self.track, self.route = py_choose(
                    scan, self.tracks, robot, as_of, reserve_motion=self.early_camera
                )
        else:
            obs, v_common = planner_observations(cand_tracks, as_of)
            act = self.planner_policy.act(obs, has_common=len(cand_tracks) >= 2, record=True)
            self._last_v_common = v_common
            # Filter candidate cues using the sensor-only policy before route search
            orig_cues = [tr.cue for tr in cand_tracks]
            for i, tr in enumerate(cand_tracks):
                tr.cue = self._filter_cue(tr, float(act["v_scale"][i]), float(act["common_sub"][i]), v_common)
            self.early_camera = bool(act["early_camera"])
            self.log["rl_planner"] = {
                "extra_margin_mm": float(act["extra_margin"] * 1000.0),
                "early_camera": self.early_camera,
                "early_score": float(act["early_score"]),
                "v_scale": [float(v) for v in act["v_scale"]],
                "common_sub": [float(v) for v in act["common_sub"]],
                "cost_bias": [float(v) for v in act["cost_bias"]],
            }
            self.track, self.route = _choose_with_rl(
                scan,
                self.tracks,
                robot,
                as_of,
                reserve_motion=self.early_camera,
                extra_margin=float(act["extra_margin"]),
                cost_bias=act["cost_bias"],
                use_fast=self.use_fast,
            )
            if self.track is not None:
                idx_sel = cand_tracks.index(self.track)
                self._last_v_scale = float(act["v_scale"][idx_sel])
                self._last_common_sub = float(act["common_sub"][idx_sel])
            else:
                # Restore original cues for bypass obstacle checking
                for tr, oc in zip(cand_tracks, orig_cues):
                    tr.cue = oc

        if self.route is None:
            return None
        self.until = SCAN_END + 0.60
        self.cue = self.track.cue
        self.initial_sigma = self.track.sigma_v
        self.log.update(
            track=self.track.key,
            turn=self.route.via is not None,
            bearing_deg=float(np.degrees(self.route.angle)),
            spin=self.route.spin,
            focus=self.route.focus,
            exit=self.route.exit,
        )
        return self.cue

    def scan(self, stamp, hits, now):
        self.tracks.update(stamp, hits)
        if self.route is None:
            return None
        self.log["near_scans"] += 1
        if self.track.ambiguous:
            return "ambiguous_scan"
        if now + 0.025 <= self.until:
            return None
        if any(tr is self.track for tr in self.tracks.items) and self.track.usable(now):
            if self.planner_policy is not None:
                latest = self._filter_cue(
                    self.track, self._last_v_scale, self._last_common_sub, self._last_v_common
                )
            else:
                latest = self.track.cue
            first = self.cue
            old_error = self.initial_sigma * (self.route.focus - first.stamp)
            new_error = self.track.sigma_v * (self.route.focus - latest.stamp)
            weight = old_error**2 / (old_error**2 + new_error**2)
            blended = Cue(
                (1 - weight) * first.at(latest.stamp) + weight * latest.xy,
                (1 - weight) * first.velocity + weight * latest.velocity,
                latest.stamp,
                latest.frames,
                latest.rms,
            )
            if self.route.update(now, self.route.focus, blended):
                self.cue = blended
                self.log.update(
                    refreshed=True, near=cue_report(latest), weight=float(weight), fused=cue_report(blended)
                )
        return None


def run_episode(
    plant,
    robot,
    start,
    core,
    *,
    eye=None,
    options=Options(adaptive=True),
    audit=None,
    trace=None,
    planner_policy=None,
    arm_policy=None,
    paired: bool = False,
    replay=None,
    use_fast: bool = True,
    chassis_disturbance=None,
    arm_trace: list | None = None,
):
    """Run one closed-loop adaptive pickup episode with identical safety guards to driveby.run."""
    if not options.adaptive:
        raise ValueError("rolling_rl_dr.runner requires adaptive=True")
    blue = plant.blue
    arm = MovingArm(robot, start, core)
    drive = plant.drive
    arm.seat_shift = drive.shift if drive else 0.0
    arm.initial_gap -= arm.seat_shift
    history = deque(maxlen=5)
    rng = np.random.default_rng(options.seed)
    camera_rng = np.random.default_rng(options.seed + 1_000_000) if paired else rng
    wall_rng = np.random.default_rng(options.seed + 2_000_000)
    fit = WallScale() if options.wall_fit else None
    scale = 1.0
    calibration_count = 0
    scan = scan_path(start, wide=True)
    transfer = RLTransfer(
        motion_prior=options.motion_prior,
        early_camera=options.early_camera,
        planner_policy=planner_policy,
        use_fast=use_fast,
    )
    solve_at = round(SCAN_END - options.plan_ahead_ms * 0.001, 6)
    arm.view_gap, arm.view_r = 0.145, 0.266
    idx = IDX
    cue = route = pickup = None
    scans = []
    shots = 0
    pending = deque()
    phase = "scan"
    events = [(0.0, phase)]
    score = {
        "success": False,
        "target": None,
        "options": asdict(options),
        "rgb": eye is not None,
        "events": events,
        "reason": None,
    }
    dwell = []
    if replay is not None:
        score["recorded_motion"] = {"run": replay.name, "start_s": float(replay.start)}
    min_speed = math.inf
    grasp_travel = 0.0
    peak_error = peak_relative = 0.0
    peak_lift_drift = 0.0
    last = arm.pose
    previous_xyz = None
    previous_tip = arm.tip
    last_image = None
    direct = False
    gate, end, focus = GATE, END, ACQUIRE

    for i in range(round(22.0 / DT) + 1):
        now = round(i * DT, 6)
        pose = arm.pose
        if drive:
            arm.dock, arm.twist = drive.state()
            pose = np.r_[arm.dock, drive.upper.position()[:3]]
            arm.tip = drive.tip()
            drive.peak_fk = max(
                drive.peak_fk, float(np.linalg.norm(arm.tip - arm.fk(pose[3:]) + [0.0, 0.0, drive.shift]))
            )
            arm.vxy = (arm.tip[:2] - previous_tip[:2]) / DT if i else np.zeros(2)
            history.append((now, arm.dock, arm.twist))
        xyz, vel = plant.state()
        target = xyz[idx]
        if audit is not None:
            why = audit.check(last, pose, xyz, now, plant.held)
            if why:
                score["reason"] = why
                break
        if now >= focus and not direct and not score.get("raised_s"):
            min_speed = min(min_speed, float(np.linalg.norm(arm.twist[:2])))
            if now > focus:
                grasp_travel += float(np.linalg.norm(pose[:2] - last[:2]))

        calibrating = fit is not None and calibration_count < 16
        beam_start = (0.35 + calibration_count * 0.025) if calibrating else (0.75 + len(scans) * 0.025)
        if beam_start + 0.01251 <= now <= (transfer.until if not direct else SCAN_END):
            view = (
                CubicHermiteSpline(*map(np.asarray, zip(*history)))
                if drive
                else (route.entry if route else scan)
            )
            args = first_returns(
                view,
                beam_start,
                xyz - vel * (now - beam_start),
                vel,
                plant.baskets,
                wall_rng if calibrating else rng,
                options.scan_noise,
                options.loss,
            )
            if options.fault == "no_lidar" or not np.isfinite(args[0]).any():
                score["reason"] = "missing_scan"
                break
            measured = args[0] * (1.0 + options.range_bias)
            if calibrating:
                fit.add(beam_start, measured, args[1])
                calibration_count += 1
                if calibration_count == 16:
                    scale = fit.finish()
                    score["wall_fit"] = {"count": len(fit.estimates), "scale": scale}
            else:
                hits = observe(
                    view,
                    beam_start,
                    measured / scale,
                    args[1],
                    wide=True,
                    error=replay.at(beam_start) if replay is not None else None,
                )
                if options.fault == "no_candidate":
                    hits = []
                scans.append(hits)
            if not calibrating:
                conflict = transfer.scan(beam_start, hits, now)
                if trace is not None:
                    trace.setdefault("lidar", []).append(
                        {
                            "t": now,
                            "first_beam": beam_start,
                            "hits": [[float(stamp), *xy.tolist()] for stamp, xy in hits],
                            "tracks": [
                                {
                                    "track": tr.key,
                                    "xy": tr.cue.at(now).tolist(),
                                    "velocity": tr.cue.velocity.tolist(),
                                    "fresh": bool(tr.usable(now)),
                                }
                                for tr in transfer.tracks.items
                            ],
                        }
                    )
                if conflict:
                    score["reason"] = conflict
                    phase = "skip"
                    events.append((now, phase))
                    break

        if now == solve_at:
            started = time.perf_counter()
            cue = transfer.plan(scan, robot, now)
            score["search"] = transfer.log
            if options.plan_ahead_ms:
                score["solve_ms"] = 1000 * (time.perf_counter() - started)

        if now == SCAN_END:
            score["scans"] = len(scans)
            direct = options.direct or cue is None
            if cue is not None:
                score["cue"] = {
                    "xy": cue.xy.tolist(),
                    "velocity": cue.velocity.tolist(),
                    "stamp": cue.stamp,
                    "frames": cue.frames,
                    "rms_mm": 1000 * cue.rms,
                }
            if direct:
                route = bypass(scan)
                if not transfer.can_bypass(route, robot):
                    score["reason"] = "blocked_bypass"
                    phase = "skip"
                    events.append((now, phase))
                    break
                phase = "direct"
            else:
                route = transfer.route
                focus, arm.exit, gate, end = route.focus, route.exit, route.gate, route.end
                distances = np.linalg.norm(xyz[:, :2] - cue.at(now), axis=1)
                idx = plant.target = int(np.argmin(distances))
                score["target"] = display_name(NAMES[idx], blue)
                score["identity_valid"] = bool(distances[idx] < 0.030 and (distances < 0.030).sum() == 1)
                if audit is not None:
                    audit.target, audit.focus = idx, focus
                target = xyz[idx]
                pickup = SearchPickup(cue.at(focus), GENERATION, deadline=5.8)
                phase = "approach"
            events.append((now, phase))

        path = route if route is not None else scan
        ref = None
        frame = None
        error = float(np.linalg.norm(arm.tip[:2] - target[:2]))
        measured = (target[:2] - previous_xyz[idx, :2]) / DT if previous_xyz is not None else vel[idx, :2]
        relative = float(np.linalg.norm(arm.vxy - measured))
        if direct and now >= DIRECT_GATE and phase != "bypass":
            phase = "bypass"
            events.append((now, phase))

        # Use transfer.early_camera (which RLTransfer can set dynamically per episode)
        camera_start = round(focus - 1.20, 6) if transfer.early_camera else focus
        if now >= camera_start and not direct:
            if now == focus:
                score["cue_error_mm"] = float(1000 * np.linalg.norm(cue.at(now) - target[:2]))
                score["near_error_mm"] = float(1000 * np.linalg.norm(transfer.cue.at(now) - target[:2]))
            stamp = camera_start + options.phase + shots / 30
            if stamp <= now + 1e-9:
                stamp = min(now, stamp)
                observed = xyz + (previous_xyz - xyz) * ((now - stamp) / DT)
                shot, image = photograph(
                    arm,
                    eye,
                    blue,
                    stamp,
                    (now - DT, last),
                    (now, pose),
                    observed,
                    pickup.track.ready,
                    options,
                    camera_rng,
                    drive.shift if drive else 0.0,
                )
                pending.append((stamp + options.latency, shot))
                if trace is not None:
                    trace["camera"].append(
                        {
                            "t": stamp,
                            "file": image,
                            "raised": shot.raised,
                            "points": [p.tolist() for p in shot.points],
                        }
                    )
                shots += 1
            if pending and pending[0][0] <= now + 1e-9:
                _, frame = pending.popleft()
                last_image = frame.stamp
            if now < focus:
                if reason := transfer.look_ahead(pickup, frame, now):
                    score["reason"] = reason
                    phase = "skip"
                    events.append((now, phase))
            elif not pickup.finished:
                frame = transfer.optical(pickup, frame, arm, now)
                gen = (2, 1, 0) if options.fault == "generation" and now >= ACQUIRE + 0.85 else GENERATION
                safe = not (options.fault == "stop" and now >= ACQUIRE + 0.85)
                fb = MovingFeedback(
                    arm.tip[:2],
                    arm.vxy,
                    arm.tip[2] - robot.radius,
                    gen,
                    0.010,
                    False,
                    safe,
                    pose=arm.dock,
                    twist=arm.twist,
                    stamp=now,
                )
                left = max(0.0, DWELL - (now - pickup.events[-1][0])) if phase == "seat" else DWELL
                ref = pickup.tick(
                    now,
                    fb,
                    frame,
                    lambda xy, v, z, plan=route, window=left: arm.future(plan, xy, v, z, window),
                )
                transfer.refine(pickup, now)
                if frame and pickup.phase in ("align", "descend", "seat"):
                    errors = np.linalg.norm(xyz[:, :2] - pickup.track.at(now), axis=1)
                    if errors.argmin() != idx or errors[idx] > 0.030:
                        score["identity_valid"] = False
                if pickup.phase in ("acquire", "align") and now + arm.descent_time(fb.gap) + DWELL > arm.exit:
                    pickup.stop(now, "arc_end")
                    ref = None
                if pickup.phase != phase:
                    phase = pickup.phase
                    events.append((now, phase))
                    if phase == "descend":
                        score["descent_s"] = now
                    if phase == "seat":
                        score.update(
                            contact_s=now,
                            contact_body_m_s=float(np.linalg.norm(arm.twist[:2])),
                            contact_yaw_rad_s=float(arm.twist[2]),
                            contact_ball_m_s=float(np.linalg.norm(vel[idx, :2])),
                            contact_xy_m=target[:2].tolist(),
                            contact_error_mm=1000 * error,
                            open_loop_mm=1000 * float(np.linalg.norm(cue.at(now) - target[:2])),
                            range_only_mm=1000 * float(np.linalg.norm(transfer.cue.at(now) - target[:2])),
                            observed_mm=1000 * float(np.linalg.norm(pickup.track.at(now) - target[:2])),
                        )
                    if (
                        phase == "probe"
                        and len(dwell) >= round(DWELL / DT)
                        and all(dx <= POS and dv <= SPEED and dz <= 0.001 for dx, dv, dz in dwell)
                        and options.fault != "empty"
                    ):
                        plant.catch(arm.tip, pose)
                    if phase == "carried":
                        score["raised_s"] = now
                        score["raised_mm"] = float(1000 * (target[2] - robot.radius))
                if pickup.reason:
                    score["reason"] = pickup.reason
                if phase in ("probe", "lift") and pickup.lock_xy is not None:
                    peak_lift_drift = max(peak_lift_drift, float(np.linalg.norm(arm.tip[:2] - pickup.lock_xy)))
                if arm_policy is not None and ref is not None and phase in ("align", "descend"):
                    dv = np.asarray(arm_policy(now, fb, ref, pose[3], phase), dtype=float)
                    if dv.shape != (2,) or not np.isfinite(dv).all() or np.linalg.norm(dv) > 0.020001:
                        score["reason"] = "invalid_residual"
                        break
                    ref = replace(ref, velocity=ref.velocity + dv)
                if arm_trace is not None and phase in ("align", "descend", "seat", "probe", "lift"):
                    arm_trace.append((now, phase, error, relative, peak_lift_drift))
                if phase in ("descend", "seat", "probe") and not plant.held:
                    peak_error = max(peak_error, error)
                    peak_relative = max(peak_relative, relative)
                if phase == "seat":
                    dwell.append((error, relative, abs(arm.tip[2] - target[2])))
            if pickup.phase == "carried":
                if (
                    last_image is None
                    or now - last_image > AGE
                    or (frame and not frame.raised)
                    or abs(arm.tip[2] - robot.radius - CARRY) > 0.003
                ):
                    score["reason"] = "carry_lost"
                ref = arm.carry(pickup.grip_local)
                if now >= gate and phase != "enter":
                    phase = "enter"
                    events.append((now, phase))

        if trace is not None:
            trace["frames"].append(
                {
                    "t": now,
                    "pose": pose.tolist(),
                    "tip": arm.tip.tolist(),
                    "balls": xyz.tolist(),
                    "phase": phase,
                    "held": plant.held,
                    "velocity": arm.twist.tolist(),
                    "wheels": drive.wheels() if drive else None,
                    "velocity_ball": vel[idx].tolist(),
                    "tip_velocity": arm.vxy.tolist(),
                    "estimate": pickup.track.at(now).tolist()
                    if pickup and pickup.track.ready and phase in ("align", "descend", "seat")
                    else None,
                }
            )
        if score["reason"] or now >= (DIRECT_END if direct else end) - 1e-8:
            break
        last = pose
        previous_tip = arm.tip
        previous_xyz = xyz
        next_pose = path(now + DT)
        next_twist = path(now + DT, 1)
        if chassis_disturbance is not None and not drive and not direct and now >= focus:
            dp, dv_c = chassis_disturbance.offset(now + DT)
            next_pose = next_pose + dp
            next_twist = next_twist + dv_c
        try:
            arm.move(
                ref,
                next_pose,
                next_twist,
                compensate=options.fault != "no_compensation",
                bypass=direct,
            )
        except BlockedStep as err:
            score.update(reason="arm_clearance", rejected_step=str(err))
            phase = "stop"
            events.append((now, phase))
            break
        plant.advance(last, arm.pose, now, path, phase)

    score.update(
        end_s=now,
        frames=shots,
        final=phase,
        min_body_m_s=None if not np.isfinite(min_speed) else min_speed,
        peak_error_mm=peak_error * 1000,
        peak_relative_mm_s=peak_relative * 1000,
        peak_lift_drift_mm=peak_lift_drift * 1000,
        dwell_count=len(dwell),
        dwell_error_mm=max((v[0] * 1000 for v in dwell), default=None),
        dwell_slip_mm_s=max((v[1] * 1000 for v in dwell), default=None),
        final_ball_m=target.tolist(),
        end_pose=pose.tolist(),
    )
    if audit is not None:
        score["audit"] = audit.summary()
        if (
            not score["reason"]
            and phase in ("enter", "bypass")
            and (
                audit.entry_depth is None
                or audit.entry_depth <= 0
                or audit.minima.get("trench_side", 0.0) <= 0
            )
        ):
            score["reason"] = "entry_incomplete"
    if drive:
        score["wheel_model"] = drive.summary()
    score["bypassed"] = bool(phase == "bypass" and not plant.held and not score["reason"])
    score["success"] = bool(
        phase == "enter"
        and plant.held
        and not score["reason"]
        and score.get("identity_valid", True)
        and min_speed > 0.05
        and target[2] - robot.radius >= CARRY - 0.002
        and score["raised_mm"] >= 99.0
        and peak_error <= POS
        and peak_relative <= SPEED
    )
    score["moving_ball"] = bool(score["success"] and score.get("contact_ball_m_s", 0.0) > 0.005)
    if drive and "raised_s" in score:
        score["grasp_travel_m"] = grasp_travel
        if score["success"] and grasp_travel <= 0.30:
            score.update(reason="short_travel", success=False, moving_ball=False)
    return score
