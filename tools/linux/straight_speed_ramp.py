"""Speed demand for a distance leg, shared by the real runner and SimSync."""
import math

RAMP_THRESHOLD_RPM = 100.0
RAMP_RATE_RPM_S = 80.0
APPROACH_RPM = 10.0
METRES_PER_DEMAND_RPM_SECOND = math.tau * 0.0325 / (60 * 1.1)


def _launch_rpm(cruise_rpm, elapsed_s, accel_rpm_s, s_curve_s):
    t = max(0.0, elapsed_s)
    if s_curve_s <= 0.0:
        return min(cruise_rpm, accel_rpm_s * t)
    t_ramp = cruise_rpm / accel_rpm_s
    t_j = min(s_curve_s, t_ramp)
    t_total = t_ramp + t_j
    if t >= t_total:
        return cruise_rpm
    if t < t_j:
        return 0.5 * (accel_rpm_s / t_j) * t * t
    if t < t_ramp:
        return accel_rpm_s * (t - 0.5 * t_j)
    rem_t = t_total - t
    return cruise_rpm - 0.5 * (accel_rpm_s / t_j) * rem_t * rem_t


def _braking_rpm(remaining_m, brake_rpm_s, s_curve_s):
    d = max(0.0, remaining_m)
    if s_curve_s <= 0.0:
        return math.sqrt(APPROACH_RPM ** 2
                         + 2 * brake_rpm_s * d / METRES_PER_DEMAND_RPM_SECOND)
    dv_j = 0.5 * brake_rpm_s * s_curve_s
    d_j = METRES_PER_DEMAND_RPM_SECOND * (
        APPROACH_RPM * s_curve_s + (brake_rpm_s * s_curve_s * s_curve_s) / 6.0
    )
    if d <= 0.0:
        return APPROACH_RPM
    if d < d_j:
        return APPROACH_RPM + dv_j * ((d / d_j) ** (2.0 / 3.0))
    v_j = APPROACH_RPM + dv_j
    return math.sqrt(v_j * v_j + 2 * brake_rpm_s * (d - d_j) / METRES_PER_DEMAND_RPM_SECOND)


def distance_rpm(cruise_rpm, elapsed_s, remaining_m, *,
                 accel_rpm_s=RAMP_RATE_RPM_S, brake_rpm_s=RAMP_RATE_RPM_S, s_curve_s=0.0):
    """Limit launch by elapsed time and braking by distance to the stop point."""
    if cruise_rpm < RAMP_THRESHOLD_RPM:
        return cruise_rpm
    launch = _launch_rpm(cruise_rpm, elapsed_s, accel_rpm_s, s_curve_s)
    braking = _braking_rpm(remaining_m, brake_rpm_s, s_curve_s)
    return min(cruise_rpm, launch, braking)


def ramp_timeout_allowance(cruise_rpm):
    return 2 * cruise_rpm / RAMP_RATE_RPM_S if cruise_rpm >= RAMP_THRESHOLD_RPM else 0
