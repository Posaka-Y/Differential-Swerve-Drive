"""Speed demand for a distance leg, shared by the real runner and SimSync."""
import math

RAMP_THRESHOLD_RPM = 100.0
RAMP_RATE_RPM_S = 80.0
APPROACH_RPM = 10.0
METRES_PER_DEMAND_RPM_SECOND = math.tau * 0.0325 / (60 * 1.1)


def distance_rpm(cruise_rpm, elapsed_s, remaining_m, *,
                 accel_rpm_s=RAMP_RATE_RPM_S, brake_rpm_s=RAMP_RATE_RPM_S):
    """Limit launch by elapsed time and braking by distance to the stop point."""
    if cruise_rpm < RAMP_THRESHOLD_RPM:
        return cruise_rpm
    braking_rpm = math.sqrt(APPROACH_RPM ** 2
                            + 2 * brake_rpm_s * max(0.0, remaining_m)
                            / METRES_PER_DEMAND_RPM_SECOND)
    return min(cruise_rpm, accel_rpm_s * max(0.0, elapsed_s), braking_rpm)


def ramp_timeout_allowance(cruise_rpm):
    return 2 * cruise_rpm / RAMP_RATE_RPM_S if cruise_rpm >= RAMP_THRESHOLD_RPM else 0
