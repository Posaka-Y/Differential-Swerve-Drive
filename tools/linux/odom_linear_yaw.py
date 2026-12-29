"""Opt-in arc-length yaw for the quarter-circle comparison. Other plans are unchanged."""
import math
import path_planner


class LinearYawAlongPath:
    def __init__(self, length, yaw_start_deg, yaw_end_deg):
        self.length = length
        self.start = math.radians(yaw_start_deg)
        self.slope = math.radians(yaw_end_deg - yaw_start_deg) / length

    def eval_full(self, s):
        return self.start + self.slope * min(self.length, max(0.0, s)), self.slope, 0.0

    def eval(self, s):
        return self.eval_full(s)[:2]


def install():
    original = path_planner.plan_from_dict
    if getattr(original, "_odom_linear_yaw", False):
        return

    def plan_from_dict(raw):
        mode = raw.get('yaw_profile') if isinstance(raw, dict) else None
        if mode is None:
            return original(raw)
        if mode != 'linear_arc_length':
            raise ValueError('Unknown yaw_profile')
        traj = original({key: val for key, val in raw.items() if key != 'yaw_profile'})
        path = traj.path
        start, end = path.waypoints[0].yaw_deg, path.waypoints[-1].yaw_deg
        if path.stop_s or not math.isclose(abs(end - start), 90., abs_tol=1e-5):
            raise ValueError('This test adapter expects a smooth 90 degree arc')
        traj.yaw_profile = LinearYawAlongPath(path.total_length_m, start, end)
        traj.s_grid, traj.v_grid, traj.t_grid = traj._solve_profile()
        traj.duration_s = traj.t_grid[-1]
        return traj

    plan_from_dict._odom_linear_yaw = True
    path_planner.plan_from_dict = plan_from_dict
