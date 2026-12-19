"""Feed wheel counts and causal gyro samples to the shared F405 estimator."""

import ctypes
import math

import numpy as np

from odom_roller_contact import JOINTS

COUNTS_PER_RAD = np.asarray([-1, -1, 1]) * (8192 / math.tau)


def gyro_stride(hz):
    """One tick is 1 ms. Preserve the legacy 20 ms sample-and-hold on old jobs."""
    if type(hz) is not int or hz not in (50, 1000):
        raise ValueError("gyro_hz must be 50 or 1000")
    return 1000 // hz


class TranslationOdometry:
    def __init__(self, library, view, lanes, stack, *, gyro_hz=50):
        self.gyro_stride = gyro_stride(gyro_hz)
        self.lanes = lanes
        self.dofs = [view.shared_metatype.dof_names.index(name) for name in JOINTS]
        lib = ctypes.CDLL(str(library))
        lib.dsd_f405_create.restype = ctypes.c_void_p
        lib.dsd_f405_destroy.argtypes = [ctypes.c_void_p]
        lib.dsd_trial_pose.argtypes = [ctypes.c_void_p, ctypes.c_uint64,
                                      ctypes.POINTER(ctypes.c_int32), ctypes.c_uint,
                                      ctypes.c_float, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
        lib.dsd_trial_pose.restype = ctypes.c_int
        if lib.odom_selftest() or lib.odom_gyro_selftest():
            raise RuntimeError("F405 self-test failed")
        self.handles = []
        for _ in lanes:
            handle = lib.dsd_f405_create()
            if not handle:
                raise MemoryError("F405 state allocation failed")
            stack.callback(lib.dsd_f405_destroy, handle)
            self.handles.append(handle)
        self.pose_step = lib.dsd_trial_pose
        self._speed = getattr(lib, "dsd_trial_speed_mps", None)
        if self._speed is not None:
            self._speed.argtypes = [ctypes.c_void_p]
            self._speed.restype = ctypes.c_float
        self.delta = (ctypes.c_int32 * 3)()
        self.pose_buffer = (ctypes.c_float * 3)()
        self.pose = np.zeros((len(lanes), 3))
        self.rotation = np.zeros_like(self.pose)
        self.counts = np.zeros_like(self.pose, dtype=np.int64)
        self.fault = np.zeros(len(lanes), dtype=bool)
        self.tick = 0
        self.previous = None
        self.yaw_rate = np.zeros(len(lanes))

    def speeds_mps(self):
        if self._speed is None:
            raise RuntimeError("Rebuild dsd_sim_f405 for the grounded speed check")
        return np.array([self._speed(handle) for handle in self.handles])

    def update(self, joints, yaw_rate):
        angles = joints[np.ix_(self.lanes, self.dofs)]
        initialize = self.previous is None
        if not initialize:
            self.rotation += (angles - self.previous + math.pi) % math.tau - math.pi
            self.tick += 1
        self.previous = angles
        counts = np.rint(self.rotation * COUNTS_PER_RAD).astype(np.int64)
        deltas = counts - self.counts
        self.counts = counts
        gyro_update = self.tick % self.gyro_stride == 0
        if gyro_update:
            self.yaw_rate = yaw_rate[self.lanes]
        for index, handle in enumerate(self.handles):
            self.delta[:] = deltas[index]
            self.fault[index] |= bool(self.pose_step(handle, self.tick * 1000, self.delta, gyro_update,
                                                    self.yaw_rate[index], initialize, self.pose_buffer))
            self.pose[index] = self.pose_buffer
