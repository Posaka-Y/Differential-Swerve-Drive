"""Integrate leveled planar IMU interval means on a shared capture clock."""
import numpy as np


def _window_displacements(odom_t, odom_pose, odom_ready, imu_t, acceleration, imu_ready):
    """Return 100 ms odometry-frame displacements, readiness and continuity segment by window index."""
    imu_t, acceleration, imu_ready = (np.asarray(v, dtype=float) for v in (imu_t, acceleration, imu_ready))
    if (imu_t.ndim != 1 or acceleration.shape != (len(imu_t), 2) or imu_ready.shape != imu_t.shape
            or not all(np.isfinite(v).all() for v in (imu_t, acceleration, imu_ready))
            or np.any(np.diff(imu_t) <= 0) or np.any(imu_ready < imu_t-1e-9)):
        raise ValueError('Expected finite level accelerations and valid IMU acquisition and receipt times')
    result = {}
    if len(imu_t) < 2 or len(odom_t) < 2:
        return result
    # Acceleration is the interval mean ending at imu_t[i]. Resolve its direction at the midpoint.
    dt = np.diff(imu_t)
    mid = imu_t[:-1]+dt*.5
    hi = np.searchsorted(odom_t, mid-1e-9)
    inside = (mid >= odom_t[0]-1e-9) & (hi < len(odom_t))
    hi = np.minimum(hi,len(odom_t)-1)
    on_sample = np.abs(odom_t[hi]-mid) <= 1e-9
    lo = np.maximum(0, hi - (~on_sample).astype(int))
    valid = inside & (dt <= .030+1e-9) & (odom_t[hi]-odom_t[lo] <= .050+1e-9)
    ready = np.maximum.reduce([imu_ready[1:], odom_ready[hi], odom_ready[lo]])
    yaw = np.interp(mid, odom_t, np.unwrap(odom_pose[:,2]))
    c, s = np.cos(yaw), np.sin(yaw)
    ax, ay = acceleration[1:].T
    dv = np.column_stack((c*ax-s*ay, s*ax+c*ay))*dt[:,None]
    # Restart relative velocity after each gap. The later comparison removes its unknown offset.
    for seg, idx in enumerate(np.split(np.arange(len(imu_t)),np.flatnonzero(~valid)+1)):
        if len(idx) < 2:
            continue
        t = imu_t[idx]
        intervals = idx[1:]-1
        v = np.vstack((np.zeros(2), np.cumsum(dv[intervals],axis=0)))
        displ = np.vstack((np.zeros(2), np.cumsum(.5*(v[:-1]+v[1:])*dt[intervals,None],axis=0)))
        available = np.maximum.accumulate(np.r_[imu_ready[idx[0]], ready[intervals]])
        first = int(np.ceil(10*t[0]-1e-8))
        last = int(np.floor(10*t[-1]+1e-8))
        boundaries = np.arange(first, last+1)*.1
        positions = np.column_stack([np.interp(boundaries, t, axis) for axis in displ.T])
        upper = np.searchsorted(t, boundaries[1:]-1e-9)
        for w, move, end, received in zip(range(first,last), np.diff(positions,axis=0),
                                          boundaries[1:], available[upper], strict=True):
            result[w] = move, max(end, received), seg
    return result


class WheelInertialReference:
    """Compare rolling velocity with short-term inertial motion in a continuous odometry frame."""

    def __init__(self, odom_t, pose, odom_ready, imu_samples):
        self.windows = _window_displacements(odom_t, pose, odom_ready, *imu_samples)
        self.history = []

    def compare(self, window, ready, yaw, forward, wheel_left, sensitivity, agrees, direction_left):
        """Return availability and an optional replacement (left speed, calibration sensitivities)."""
        if window not in self.windows:
            return ready, None
        start, end = window*.1, (window+1)*.1
        move, available, segment = self.windows[window]
        if available > end+.100+1e-9:
            return ready, None
        forward_axis = np.array([np.cos(yaw), np.sin(yaw)])
        left_axis = np.array([-np.sin(yaw), np.cos(yaw)])
        difference = forward*forward_axis + wheel_left*left_axis - move/.1
        self.history = [sample for sample in self.history if sample[0] >= start-1.6 and sample[1] == segment]
        prior = [(value, jac) for stamp, _, value, jac in self.history if stamp <= start-.15]
        if agrees:
            self.history.append((end, segment, difference, np.outer(left_axis,sensitivity)))
        if (len(prior) < 3 or direction_left is None
                or (agrees and abs(direction_left-wheel_left) <= .035)):
            return ready, None

        values, jacobians = map(np.asarray, zip(*prior))
        center = np.median(values,axis=0)
        ready = max(ready, available)
        if agrees and abs((difference-center) @ left_axis) <= .035:
            return ready, None
        replacement = float((move/.1+center) @ left_axis)
        # Confirm the inertial estimate with the direction from steering alone;
        # a common speed error can leave all three rolling estimates in agreement.
        if abs(direction_left-replacement) > .035:
            return ready, None
        # A component-wise median can select different windows for the two axes.
        # Carry the derivatives of exactly those middle samples into the EKF.
        order = np.argsort(values, axis=0)
        middle = order[(len(prior)-1)//2:len(prior)//2+1]
        derivative = jacobians[middle, np.arange(2)].mean(axis=0)
        return ready, (replacement, left_axis @ derivative)
