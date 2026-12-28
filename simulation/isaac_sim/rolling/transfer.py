"""Sensor-only handoff. An anonymous track is chosen once, never by a plant ID."""

from dataclasses import replace

import numpy as np

from .approach import DIRECT_END, SCAN_END, Cue, rays_at
from .intercept import RunningPickup
from .lidar_tracks import ScanTracks
from .search_route import Footprint, choose, obstacles
from .sequence import AGE, POS, SPEED, Track


class SearchPickup(RunningPickup):
    """Only Transfer may search through empty frames, above the ball."""

    allow_empty_before_lock = True

    def settled(self, arm, xy, velocity):
        # A large visual correction can swing through zero relative
        # speed while the arm is still approaching the edge of its gate.
        # Leave half the error budget for the transient during lowering.
        return (
            np.linalg.norm(arm.xy - xy) <= POS * 0.5
            and np.linalg.norm(arm.velocity - velocity) <= SPEED * 0.5
        )


def report(cue):
    return {
        "xy": cue.xy.tolist(),
        "velocity": cue.velocity.tolist(),
        "stamp": cue.stamp,
        "frames": cue.frames,
        "rms_mm": 1000 * cue.rms,
    }


class Transfer:
    def __init__(self, *, motion_prior=False, early_camera=False):
        self.tracks = ScanTracks(motion_prior=motion_prior)
        self.early_camera = early_camera
        self.track = self.route = None
        self.until = SCAN_END
        self.first = None
        self.preview = None
        self.visual_seed = None
        self.corrected = False
        self.log = {"near_scans": 0, "refreshed": False, "camera_replan": False}

    def scan(self, stamp, hits, now):
        self.tracks.update(stamp, hits)
        if self.route is None:
            return
        self.log["near_scans"] += 1
        if self.track.ambiguous:
            return "ambiguous_scan"
        if now + 0.025 <= self.until:
            return
        # The selected track must still be continuous. Never transfer to
        # another ID just because it is now closer to the predicted point.
        if any(tr is self.track for tr in self.tracks.items) and self.track.usable(now):
            latest = self.track.cue
            # The windows overlap, so this is an uncertainty weighting, not
            # an assumption of two independent measurements. Compare position
            # uncertainty at the planned handoff, not at the last beam.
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
                    refreshed=True, near=report(latest), weight=float(weight), fused=report(blended)
                )

    def plan(self, scan, robot, as_of=SCAN_END):
        self.log["plan_at_s"] = as_of
        self.log["occluded_obstacles"] = len(self.tracks.lost)
        self.log["candidates"] = [{"track": tr.key, **report(tr.cue)} for tr in self.tracks.candidates(as_of)]
        self.track, self.route = choose(scan, self.tracks, robot, as_of, reserve_motion=self.early_camera)
        if self.route is None:
            return None
        # Take a second fix before yaw leaves the front 180 degree sector.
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

    def can_bypass(self, route, robot):
        origin = rays_at(route, SCAN_END)[1][0]
        blind = list(self.tracks.blind_returns(origin, SCAN_END, robot.radius))
        self.log["unconfirmed_nearby"] = len(blind)
        return Footprint(robot).clear_path(
            route, SCAN_END, DIRECT_END, [*obstacles(self.tracks, robot), *blind]
        )

    def look_ahead(self, pickup, frame, now):
        """Observe while the arm is still high. Only the approach may change.

        This never grants a descent. The normal camera sequence still needs
        its own full observation window and confirmation of the same ball.
        """
        if frame is None:
            return None
        if (
            frame.generation != pickup.generation
            or not 0 <= now - frame.stamp <= AGE
            or not np.isfinite(frame.gap)
            or frame.gap < 0.10
            or any(np.shape(p) != (2,) or not np.isfinite(p).all() for p in frame.points)
        ):
            return "invalid_preview"
        if self.preview is None:
            seed = self.cue.at(frame.stamp)
            near = [p for p in frame.points if np.linalg.norm(p - seed) <= 0.080]
            if len(near) > 1:
                return "ambiguous_preview"
            if not near or np.linalg.norm(near[0] - seed) > 0.060:
                return None
            if any(np.linalg.norm(q.at(frame.stamp) - near[0]) < 0.085 for q in self.route.neighbors):
                return "ambiguous_preview"
            self.preview = Track(seed)
        tr = self.preview
        if error := tr.observe(frame):
            # No target has been committed until a coherent optical track
            # exists. Once locked, a negative observation is terminal.
            if tr.ready or self.visual_seed is not None or error in ("invalid", "ambiguous"):
                return "preview_" + error
            self.preview = None
            return None
        if tr.ready and tr.baseline >= 0.18 and self.visual_seed is None:
            estimate = Cue(tr.xy, tr.velocity, tr.stamp, len(tr.points), 0.0)
            self.visual_seed = estimate
            self.log["preview"] = report(estimate)
            self.log["preview_correction_mm"] = float(1000 * np.linalg.norm(tr.xy - self.cue.at(tr.stamp)))
            # The arm can absorb the remaining lateral error, so try a
            # smaller base correction if the full one would overload the
            # steering. Every option must clear the measured sphere itself.
            self.log["preview_replan"] = False
            for fraction in (1.0, 0.75, 0.5, 0.25):
                for duration in (0.78, 1.12):
                    settle = max(self.route.focus + 0.04, now + duration)
                    if self.route.update(now, settle, estimate, fraction=fraction):
                        self.log.update(preview_replan=True, preview_fraction=fraction)
                        return None
        return None

    def optical(self, pickup, frame, arm, now):
        """Allow bounded high-Z search only before the first unique observation."""
        if self.first is None:
            elapsed = now - self.route.focus
            if elapsed > 0.55:
                pickup.stop(now, "no_colour")
                return None
            if frame is None:
                return None
            if not 0 <= now - frame.stamp <= AGE or not np.isfinite(frame.gap) or frame.gap < 0.10:
                pickup.stop(now, "invalid_handoff")
                return None
            if any(np.shape(q) != (2,) or not np.isfinite(q).all() for q in frame.points):
                pickup.stop(now, "invalid_handoff")
                return None
            seed = (self.visual_seed or self.cue).at(frame.stamp)
            if self.visual_seed is not None and (
                frame.stamp - self.preview.stamp > AGE
                or not any(np.linalg.norm(p - self.preview.at(frame.stamp)) <= POS for p in frame.points)
            ):
                pickup.stop(now, "preview_lost")
                return None
            candidates = [q for q in frame.points if np.linalg.norm(q - seed) <= 0.080]
            if not candidates:
                # Extend a little to expose the far edge below the nozzle.
                arm.view_r = min(0.290, 0.266 + 0.060 * elapsed)
                return replace(frame, points=())
            if len(candidates) > 1 or any(
                np.linalg.norm(cue.at(frame.stamp) - candidates[0]) < 0.085 for cue in self.route.neighbors
            ):
                pickup.stop(now, "ambiguous")
                return None
            self.first = frame.stamp
            self.log.update(
                first_rgb_s=frame.stamp,
                first_correction_mm=float(1000 * np.linalg.norm(candidates[0] - seed)),
                first_height_mm=float(frame.gap * 1000),
            )
            pickup.track.seed = seed
            pickup.track.xy = seed
            if np.linalg.norm(candidates[0] - seed) > 0.060:
                pickup.stop(now, "handoff_miss")
                return None
        return frame

    def refine(self, pickup, now):
        if self.corrected or pickup.phase != "align" or pickup.track.baseline < 0.25:
            return
        self.corrected = True
        tr = pickup.track
        correction = Cue(tr.xy, tr.velocity, tr.stamp, len(tr.points), 0.0)
        self.log["optical"] = report(correction)
        self.log["camera_replan"] = self.route.update(now, now + 0.85, correction)
