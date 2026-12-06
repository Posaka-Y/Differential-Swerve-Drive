"""Offline J4 scale observations from measured steering and passive odometry on one clock."""
import numpy as np


def steering_scale_observations(odom_t, odom_pose, odom_ready, steer_t, steer_rad, steer_ready, pivots, *, wheel_speed_mps=None,
                                imu_samples=None, inertial_window_ends=None):
    """Return window end (s), availability (s), scale correction, and its angle derivative (/rad).

    All timestamps are relative to the same capture origin. Angles are measured from
    body forward toward left. Pivots are (forward, left) metres in wheel column order.
    The derivative is with respect to a common steering zero error in radians.
    With signed wheel speeds (m/s along each measured angle), use rolling distance
    and append its derivative with respect to a common fractional speed error.
    Optional IMU inputs are (capture seconds, leveled interval-mean forward/left
    acceleration in m/s², ready seconds). Accepted substitutions can be logged
    in inertial_window_ends. All windows share the odometry time origin.
    A missing steering triplet may be omitted from the stream.
    """
    odom_t, odom_pose, odom_ready, steer_t, steer_rad, steer_ready, pivots = (
        np.asarray(v, dtype=float) for v in (odom_t, odom_pose, odom_ready, steer_t,
                                             steer_rad, steer_ready, pivots))
    for t, ready in ((odom_t, odom_ready), (steer_t, steer_ready)):
        if (t.ndim != 1 or ready.shape != t.shape or not np.isfinite(t).all()
                or not np.isfinite(ready).all() or np.any(np.diff(t) <= 0)
                or np.any(ready < t-1e-9)):
            raise ValueError('Expected increasing capture times and valid receipt times on one clock')
    if (odom_pose.shape != (len(odom_t), 3) or steer_rad.shape != (len(steer_t), 3)
            or pivots.shape != (3, 2) or not all(np.isfinite(v).all() for v in (odom_pose, steer_rad, pivots))):
        raise ValueError('Expected finite odometry, measured angles and three pivot positions')
    columns = 4
    if wheel_speed_mps is not None:
        wheel_speed_mps = np.asarray(wheel_speed_mps, dtype=float)
        if wheel_speed_mps.shape != steer_rad.shape or not np.isfinite(wheel_speed_mps).all():
            raise ValueError('Expected three finite signed wheel speeds per steering timestamp')
        columns = 5
    inertial = None
    if imu_samples is not None:
        if wheel_speed_mps is None:
            raise ValueError('Inertial comparison requires signed wheel speeds')
        from tools.odom.wheel_inertial_reference import WheelInertialReference
        inertial = WheelInertialReference(odom_t, odom_pose, odom_ready, imu_samples)
    rows = []
    if len(odom_t) < 2 or len(steer_t) < 2:
        return np.empty((0, columns))
    yaw = np.unwrap(odom_pose[:, 2])
    stop = min(odom_t[-1], steer_t[-1])
    # Anchor at 100 ms boundaries of the shared clock. Do not count a return twice
    # as an independent interval displacement when feedback resumes after a gap.
    first = int(np.ceil(10*max(odom_t[0], steer_t[0])-1e-8))
    for window in range(first, int(np.floor(10*stop+1e-8))):
        start, end = window*.1, (window+1)*.1
        o = _bracket(odom_t, start, end, .050)
        s = _bracket(steer_t, start, end, .030)
        if o is None or s is None:
            continue
        ready = max(end, odom_ready[o].max(), steer_ready[s].max())
        if ready-end > .100+1e-9:
            continue
        # Integrate sin and cos over the window, including the interpolated edges.
        t = steer_t[s]
        inside = (t > start+1e-9) & (t < end-1e-9)
        knots = np.r_[start, t[inside], end]
        angles = np.unwrap(steer_rad[s], axis=0)
        at = np.stack([np.interp(knots, t, v) for v in angles.T], axis=1)
        dt = np.diff(knots)[:, None]
        sin, cos = np.sin(at), np.cos(at)
        sn = np.sum(.5*(sin[:-1]+sin[1:])*dt, axis=0)
        cs = np.sum(.5*(cos[:-1]+cos[1:])*dt, axis=0)
        projection = cs if wheel_speed_mps is None else sn
        if np.min(abs(projection)) < .03:
            continue
        t = odom_t[o]
        displacement = np.array([np.diff(np.interp([start,end], t, v))[0] for v in odom_pose[o,:2].T])
        angles = np.interp([start,end], t, yaw[o])
        mid = angles.mean()
        omega = (angles[1]-angles[0])/.1
        forward = displacement @ [np.cos(mid),np.sin(mid)]/.1
        left = displacement @ [-np.sin(mid),np.cos(mid)]/.1
        j4_speed = left+.200*omega
        if abs(j4_speed) <= 1.:
            continue
        pivot_forward = forward-omega*pivots[:,1]
        if wheel_speed_mps is None:
            pivot_left = pivot_forward*sn/cs
            angle_derivative = pivot_forward*(1+(sn/cs)**2)
        else:
            speeds = np.stack([np.interp(knots, steer_t[s], v) for v in wheel_speed_mps[s].T], axis=1)
            distance = np.sum(.5*(speeds[1:]+speeds[:-1])*dt, axis=0)
            pivot_left = (distance-pivot_forward*cs)/sn
            angle_derivative = pivot_forward-pivot_left*cs/sn
        wheel_left = pivot_left-omega*pivots[:,0]
        middle = np.argsort(wheel_left)[1]
        left_estimate = wheel_left[middle]
        agrees = np.ptp(wheel_left) <= .045
        sensitivities = [angle_derivative[middle]]
        if wheel_speed_mps is not None:
            sensitivities.append(distance[middle]/sn[middle])
        replacement = None
        if inertial is not None:
            direction_left = None
            if np.min(abs(cs)) >= .03:
                from_angles = pivot_forward*sn/cs - omega*pivots[:,0]
                if np.ptp(from_angles) <= .045:
                    direction_left = float(np.median(from_angles))
            ready, replacement = inertial.compare(window, ready, mid, forward, left_estimate,
                                                  sensitivities, agrees, direction_left)
            if replacement is not None:
                left_estimate, sensitivities = replacement
        fraction = (left_estimate-left)/j4_speed
        if (agrees or replacement is not None) and abs(fraction) <= .045:
            rows.append((end, ready, fraction, *(np.asarray(sensitivities)/j4_speed)))
            if replacement is not None and inertial_window_ends is not None:
                inertial_window_ends.append(end)
    return np.asarray(rows, dtype=float).reshape(-1, columns)


def _bracket(times, start, end, max_gap):
    left = np.searchsorted(times, start+1e-9, side='right')-1
    right = np.searchsorted(times, end-1e-9)
    if left < 0 or right >= len(times) or np.any(np.diff(times[left:right+1]) > max_gap+1e-9):
        return None
    return slice(left,right+1)
