"""Run field localization alongside the interactive PhysX drive."""

import ctypes
import math

import numpy as np

from competition_localization import MOUNT, SCAN_HEIGHT_M, Localizer, Odom, Pose, Scan, field_hits, timber_map
from drive import DEFAULT_LIBRARY, chassis_heading
from odom_roller_contact import JOINTS

FORWARD_MOUNT = Pose(0., 0., -MOUNT.yaw).compose(MOUNT)
ENCODER_COUNTS_PER_RAD = np.array([-1., -1., 1.]) * (8192 / math.tau)


class KeyboardLocalization:
    def __init__(self, bench, map_start):
        from omni.physx import get_physx_scene_query_interface

        self.art = bench.articulation
        self.step_ms = round(bench.dt * 1000)
        self.joints = [self.art.shared_metatype.dof_names.index(name) for name in JOINTS]
        self.query = get_physx_scene_query_interface()
        self.start = Pose(*map_start[:2], math.radians(map_start[2]))
        self.bearings = np.radians(np.linspace(90., -90., 181))
        self.rng = np.random.default_rng(72)
        self.localizer = Localizer(timber_map(), FORWARD_MOUNT)
        self.api = ctypes.CDLL(str(DEFAULT_LIBRARY.with_name("libdsd_sim_f405.so")))
        self.api.dsd_f405_create.restype = ctypes.c_void_p
        self.api.dsd_f405_destroy.argtypes = [ctypes.c_void_p]
        self.api.dsd_f405_destroy.restype = None
        self.api.dsd_trial_pose.argtypes = [ctypes.c_void_p, ctypes.c_uint64, ctypes.POINTER(ctypes.c_int32),
                                           ctypes.c_uint, ctypes.c_float, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
        self.api.dsd_trial_pose.restype = ctypes.c_uint32
        self.handle = None
        self.generation = 0

    def close(self):
        if self.handle is not None:
            self.api.dsd_f405_destroy(self.handle)
            self.handle = None

    def reset(self):
        self.close()
        self.handle = self.api.dsd_f405_create()
        if not self.handle:
            raise MemoryError("F405 state allocation failed")
        self.generation += 1
        self.tick = 0
        self.rotation = np.zeros(3)
        self.counts = np.zeros(3, dtype=int)
        self.previous = self.art.get_dof_positions()[0, self.joints].astype(float)
        self.delta = (ctypes.c_int32 * 3)()
        self.pose = (ctypes.c_float * 3)()
        _, yaw_rate = chassis_heading(self.art, 0.)
        self.fault = self.api.dsd_trial_pose(self.handle, 0, self.delta, 1, math.radians(yaw_rate), 0, self.pose)
        forward = Pose(self.start.x, self.start.y, self.start.yaw + MOUNT.yaw)
        self.localizer.initialize(self.odom_sample(), forward)
        self.status = ("F405 + LiDAR  |  Waiting for scan", "")

    def odom_sample(self):
        return Odom(self.tick / 1000, (self.generation, 0, 5),
                    Pose(self.pose[0] / 1000, self.pose[1] / 1000, self.pose[2]))

    def step(self):
        if self.fault:
            self.status = (f"F405 fault 0x{self.fault:x}", "")
            return
        current = self.art.get_dof_positions()[0, self.joints].astype(float)
        increment = (current - self.previous + math.pi) % math.tau - math.pi
        yaw, rate = chassis_heading(self.art, 0.)
        rate = math.radians(rate)
        # J4/J5/J6, in the production input order and with the established CAD signs.
        for substep in range(1, self.step_ms + 1):
            self.tick += 1
            angle = self.rotation + increment * (substep / self.step_ms)
            total = np.rint(angle * ENCODER_COUNTS_PER_RAD).astype(int)
            self.delta[:] = (total - self.counts).tolist()
            self.counts = total
            self.fault = self.api.dsd_trial_pose(self.handle, self.tick * 1000, self.delta,
                                                self.tick % 20 == 0, rate, 0, self.pose)
            if self.fault:
                self.status = (f"F405 fault 0x{self.fault:x}", "")
                return
        self.rotation += increment
        self.previous = current
        if self.tick % 20:
            return
        sample = self.odom_sample()
        self.localizer.add_odom(sample)
        if self.tick % 100:
            return
        x, y = self.art.get_root_transforms()[0, :2].tolist()
        body = Pose(x, y, math.radians(yaw))
        laser = body.compose(MOUNT)
        ranges, _ = field_hits(self.query, laser, SCAN_HEIGHT_M, bearings=self.bearings)
        ranges += self.rng.normal(0., .012, len(ranges))
        scan = Scan(sample.stamp, self.bearings[0], self.bearings[1] - self.bearings[0], 0., .1, 6., ranges)
        match = self.localizer.match_scan(scan, sample.stamp)
        estimate = self.localizer.estimate(sample.stamp)
        pose = estimate.map_T_base
        truth = self.start.compose(body)
        error = 1000 * math.hypot(pose.x - truth.x, pose.y - truth.y)
        heading = math.degrees(math.remainder(pose.yaw, math.tau))
        self.status = (f"F405 + LiDAR  |  {estimate.status}  |  scan {match.reason}",
                       f"Map  X {pose.x:.2f} m  Y {pose.y:.2f} m  yaw {heading:+.1f}°  |  Sim error {error:.0f} mm")
        if self.tick % 1000 == 0:
            print("LOCALIZATION:", *self.status, flush=True)
