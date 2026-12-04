"""Read loopback sensor mirrors and publish map observations for a supervised trial."""
import argparse
import base64
from collections import deque
import json
import math
from pathlib import Path
import selectors
import socket
import time

import numpy as np

from .home_landmark import HomeLandmark
from .lidar_clearance import IMMEDIATE_MARGIN_M, ClusteredClearance, point_segment_distances
from .origin_return import ORIGIN_RETURN_MAX_DISTANCE_M
from .point_goal_map import GoalMap
from .scan_map import (Odometry, ScanModel, compose, icp, key_poses, load_map,
                       neighbor_keys, read_metadata, relative, rotate, tile_cache)


def bind(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", port))
    sock.setblocking(False)
    return sock


class PointMonitor:
    def __init__(self, map_path, seed, goal, clearance, *, origin_return=False, via=None, home=None,
                 fixed_odom_anchor=False, clustered_clearance=False):
        self.grid = GoalMap(map_path)
        self.goal = np.array(goal)
        self.via = None if via is None else np.array(via)
        self.seed = np.array((seed[0], seed[1], math.radians(seed[2])))
        prefix = map_path.with_name("point-map")
        self.meta = read_metadata(prefix)
        keys = load_map(prefix, self.meta)
        self.origin_return = origin_return
        self.fixed_odom_anchor = fixed_odom_anchor
        self.home = home
        self.home_match_at = None
        self.home_T_odom = None
        self.home_matches = 0
        self.centers = key_poses(keys)
        self.tiles = tile_cache(keys)
        self.tile_key = None
        self.tile = None
        self.clearance = clearance
        self.clustered_clearance = ClusteredClearance(clearance) if clustered_clearance else None
        self.samples = deque(maxlen=80)
        self.generation = None
        self.map_T_odom = None
        self.model = None

    def add_odom(self, record):
        gen = (record["boot"], record["frame_epoch"], record["config_revision"])
        value = record["value"]
        stamp = record["received_monotonic_s"]
        if self.generation is not None and self.generation != gen:
            raise RuntimeError("F405 generation changed")
        if value["validity"] & 63 != 63 or not value["flags"] & 2:
            self.invalidate_odom()
            return
        pose = np.array((value["x_mm"] / 1000, value["y_mm"] / 1000,
                         math.radians(value["yaw_deg"])))
        twist = (value["vx_mps"], value["vy_mps"], math.radians(value["yaw_degps"]))
        if not all(map(math.isfinite, (stamp, *pose, *twist))):
            self.invalidate_odom()
            return
        if self.samples and stamp <= self.samples[-1][0]:
            return
        self.generation = gen
        if self.map_T_odom is None:
            self.map_T_odom = compose(self.seed, relative(pose, np.zeros(3)))
        self.samples.append((stamp, pose, twist))

    def invalidate_odom(self):
        self.samples.clear()
        if self.clustered_clearance is not None:
            self.clustered_clearance.reset()

    def scan(self, scan, now):
        stamp = scan["t"]
        if len(self.samples) < 2 or not 0 <= now - stamp < .15:
            return None
        ranges = np.frombuffer(base64.b64decode(scan["ranges_mm"], validate=True), "<i2") * .001
        geometry = (scan["angle_min"], scan["angle_increment"], len(ranges))
        if self.model is None:
            self.geometry = geometry
            bearing = geometry[0] + geometry[1] * np.arange(geometry[2])
            self.model = ScanModel(bearing, np.array(self.meta["mount"]["translation_xy_m"]),
                                   self.meta["deskew"], self.meta["scan_duration_s"],
                                   self.meta["time_offset_s"])
        elif geometry != self.geometry:
            raise RuntimeError("LiDAR geometry changed")
        stamps, poses, _ = zip(*self.samples)
        if not 0 <= now - stamps[-1] < .08:
            return None
        odom = Odometry(np.array(stamps), np.array(poses))
        prior = odom.at(stamp + self.model.time_offset_s)
        if prior is None:
            return None
        points = self.model.coordinates(stamp, ranges, odom, prior)
        if points is None:
            return None
        view = abs(self.model.bearing) <= math.radians(95)
        point_range = (ranges > .35) & (ranges < self.meta.get("max_range_m", 6.0)) & view
        span = np.linalg.norm(points[2:] - points[:-2], axis=1)
        smooth = point_range[:-2] & point_range[1:-1] & point_range[2:] & (span > .001) & (span < .14)
        cloud = points[1:-1][smooth]
        prediction = compose(self.map_T_odom, prior)
        corrected = prediction
        rms = None
        if not self.fixed_odom_anchor:
            if len(cloud) < 60:
                return None
            center = prediction[:2] if self.origin_return else self.seed[:2]
            tile_key = tuple(np.floor(center / .40).astype(int))
            if tile_key != self.tile_key:
                self.tile_key = tile_key
                tile_center = (np.asarray(tile_key) + .5) * .40 if self.origin_return else self.seed[:2]
                indices = neighbor_keys(self.centers, tile_center, 1.75, len(self.centers))
                self.tile = self.tiles(indices)
            match, rms, _ = icp(self.tile, cloud, prediction, correction_m=.045, correction_rad=.06)
            if match is None:
                return None
            corrected = (prediction + match) * .5
            self.map_T_odom = compose(corrected, relative(prior, np.zeros(3)))
        current = compose(self.map_T_odom, poses[-1])
        if self.origin_return:
            safe_map = self.grid.segment_clearance(current[:2], self.goal, distance_limit=ORIGIN_RETURN_MAX_DISTANCE_M)
        else:
            safe_map = self.grid.segment_clearance(current[:2], self.goal)
        turn_map = self.grid.segment_clearance(current[:2], current[:2])
        beams = np.flatnonzero(view & (ranges >= .08))
        if not len(beams):
            if self.clustered_clearance is not None:
                self.clustered_clearance.reset()
            return None
        obstacle = points[beams]
        clustered = None
        if self.clustered_clearance is not None:
            clustered = self.clustered_clearance.update(stamp, obstacle, beams, prior)

        def clearance_to(pose, goal):
            target = rotate(goal - pose[:2], -pose[2])
            if clustered is not None:
                return clustered.distances(target)
            distance = float(point_segment_distances(obstacle, np.zeros(2), target).min())
            return distance, distance

        safe_scan, raw_scan = clearance_to(corrected, self.goal)
        turn_scan, raw_turn = clearance_to(corrected, corrected[:2])
        home_status = {}
        if self.home is not None:
            home_pose = self.home.match(points[point_range], corrected)
            if home_pose is not None:
                if self.home_match_at is None or stamp - self.home_match_at > .35:
                    self.home_matches = 0
                    self.home_T_odom = None
                if self.home_T_odom is not None:
                    predicted_home = compose(self.home_T_odom, prior)
                    if np.linalg.norm(home_pose[:2] - predicted_home[:2]) > .06:
                        return None
                    home_pose = .3 * home_pose + .7 * predicted_home
                self.home_T_odom = compose(home_pose, relative(prior, np.zeros(3)))
                self.home_match_at = stamp
                self.home_matches += 1
            if self.home_matches >= 5 and stamp - self.home_match_at < .25:
                home_status = dict(home_pose=compose(self.home_T_odom, poses[-1]).tolist(),
                                   home_matches=self.home_matches)
                home_scan, raw_home = clearance_to(compose(self.home_T_odom, prior), self.goal)
                safe_scan, raw_scan = min(safe_scan, home_scan), min(raw_scan, raw_home)
        raw_status = {} if clustered is None else dict(scan_clearance_raw_m=raw_scan, turn_scan_raw_m=raw_turn)
        via_status = {}
        if self.via is not None:
            via_map = self.grid.segment_clearance(current[:2], self.via, distance_limit=4.0)
            via_scan, raw_via = clearance_to(corrected, self.via)
            if clustered is not None:
                raw_status["via_scan_raw_m"] = raw_via
            via_status = dict(via=self.via.tolist(), via_clear=min(via_map, via_scan) >= self.clearance,
                              via_map_m=via_map, via_scan_m=via_scan)
        return dict(**via_status, **home_status, **raw_status, pose=current.tolist(), odom_pose=poses[-1].tolist(),
                    turn_clear=min(turn_map, turn_scan) >= self.clearance,
                    turn_map_m=turn_map, turn_scan_m=turn_scan,
                    twist=self.samples[-1][2], odom_at=stamps[-1],
                    match_at=stamp + self.model.time_offset_s, generation=self.generation,
                    goal=self.goal.tolist(), clear=min(safe_map, safe_scan) >= self.clearance,
                    map_clearance_m=safe_map, scan_clearance_m=safe_scan, rms_m=rms)


def scan_clearance(obstacle, corrected, goal):
    """Shortest LiDAR return distance to the centerline in the scan frame."""
    target = rotate(goal - corrected[:2], -corrected[2])
    return float(point_segment_distances(obstacle, np.zeros(2), target).min())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--seed", nargs=3, type=float, required=True, metavar=("X", "Y", "YAW_DEG"))
    parser.add_argument("--goal", nargs=2, type=float, required=True)
    parser.add_argument("--odom-port", type=int, required=True)
    parser.add_argument("--scan-port", type=int, required=True)
    parser.add_argument("--output-port", type=int, required=True)
    parser.add_argument("--clearance", type=float, required=True)
    parser.add_argument("--origin-return", action="store_true")
    parser.add_argument("--via", nargs=2, type=float, metavar=("X", "Y"))
    parser.add_argument("--home-landmark", type=Path)
    parser.add_argument("--clustered-clearance", action="store_true",
                        help="Validate isolated LiDAR returns by beam geometry and consecutive scans")
    parser.add_argument("--fixed-odom-anchor", "--stationary-turn", action="store_true",
                        help="Keep the surveyed initial pose and track subsequent motion with F405")
    args = parser.parse_args()
    if args.via is not None and not args.origin_return:
        parser.error("--via requires --origin-return")
    if args.fixed_odom_anchor and (not args.origin_return or args.via not in (None, [1., 0.])
                                  or args.home_landmark):
        parser.error("--fixed-odom-anchor requires a stationary turn or a 1 m round trip")
    if args.clustered_clearance and (not math.isfinite(args.clearance)
                                     or args.clearance <= IMMEDIATE_MARGIN_M):
        parser.error(f"--clustered-clearance requires a finite clearance greater than {IMMEDIATE_MARGIN_M:g} m")
    home = HomeLandmark(**json.loads(args.home_landmark.read_text())) if args.home_landmark else None
    monitor = PointMonitor(args.map, args.seed, args.goal, args.clearance,
                           origin_return=args.origin_return, via=args.via, home=home,
                           fixed_odom_anchor=args.fixed_odom_anchor, clustered_clearance=args.clustered_clearance)
    last_scan = last_log = 0.
    pending = None
    with (bind(args.odom_port) as odom, bind(args.scan_port) as scan,
          socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender, selectors.DefaultSelector() as sel):
        sel.register(odom, selectors.EVENT_READ)
        sel.register(scan, selectors.EVENT_READ)
        while True:
            for key, _ in sel.select(.025):
                for _ in range(100):
                    try:
                        packet = json.loads(key.fileobj.recv(16384))
                    except BlockingIOError:
                        break
                    if key.fileobj is odom:
                        monitor.add_odom(packet["odom_rec"])
                    elif pending is None and packet["t"] - last_scan >= .036:
                        pending = packet
            if pending is None or not monitor.samples:
                continue
            now = time.monotonic()
            stamp = pending["t"]
            # Keep this scan until odometry brackets the end of the sweep.
            if monitor.samples[-1][0] < stamp and now - stamp < .08:
                continue
            last_scan = stamp
            result = monitor.scan(pending, now)
            pending = None
            if result is not None:
                sender.sendto(json.dumps(result).encode(), ("127.0.0.1", args.output_port))
                if now - last_log >= .5:
                    print(json.dumps(result), flush=True)
                    last_log = now


if __name__ == "__main__":
    main()
