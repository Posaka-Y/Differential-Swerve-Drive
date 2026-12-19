"""Counterexample generator only. CPU planar loads, no firmware or command output."""
from itertools import product

import numpy as np

from tools.localization.benchmark_perimeter import BEAMS, MOUNT, SIZE, SPAN, grid, replay
from tools.localization.core import rotate
from tools.localization.perimeter import PerimeterMatcher, ProjectedFusion


def load_case(mu, mass_ratio, limit, seed):
    """SI. Vary planar translational and yaw inertia against fixed force/torque requests."""
    rng = np.random.default_rng(seed)
    stamps = np.arange(0., 7., .01)
    times = np.arange(.2, 6.9, .025)
    truth = np.zeros((len(stamps), 3))
    truth[0] = [2., .1, 0.]
    velocity = np.zeros(3)
    for i, t in enumerate(stamps[:-1]):
        # Two seconds of opposing commands, then rest. Planar friction circle
        # and drive force saturation are independent limits on acceleration.
        sign = float(1 <= t < 2) - float(2 <= t < 3)
        request = np.array([-.62, .45, .48]) * sign
        force = 10. * (request - velocity)
        force[:2] /= max(1., np.linalg.norm(force[:2]) / min(mu * 9.81 * mass_ratio, limit))
        force[2] = np.clip(force[2], -limit, limit)
        velocity += .01 * force / mass_ratio
        truth[i+1] = truth[i] + .01 * velocity
    # An imperfect odometer whose error changes with distance travelled.
    ds = np.cumsum(np.linalg.norm(np.diff(truth[:, :2], axis=0, prepend=truth[:1, :2]), axis=1))
    measured = truth + ds[:, None] * [.005, -.012, .003]
    beam_t = times[:, None] + np.linspace(0., SPAN, len(BEAMS))
    x, y, yaw = (np.interp(beam_t, stamps, a) for a in truth.T)
    origin = np.stack((x, y), axis=-1) + rotate([MOUNT.x, MOUNT.y], yaw)
    rays = rotate([1., 0.], yaw - BEAMS)
    lengths = (np.copysign(SIZE / 2, rays) - origin) / np.where(rays != 0, rays, 1e-12)
    lengths[rays == 0] = np.inf
    dist = lengths.min(axis=2)
    incidence = np.take_along_axis(abs(rays), lengths.argmin(axis=2)[..., None], axis=2)[..., 0]
    dist += rng.normal(0., .009, dist.shape) + .003 * dist + .010 * (1 - incidence)
    # Foreground occluder over a 30 degree sector, no change to the stored map.
    dist[(times > 1.4) & (times < 2.6), 410:530] = .47
    ref = np.stack([np.interp(times[1::2] + SPAN / 2, stamps, a) for a in truth.T], axis=1)
    return stamps, measured, times, dist, truth[0], 1., [4.], ref, None


if __name__ == "__main__":
    field = grid()
    for index, case in enumerate(product([.15, .6], [.75, 1.5], [1.4, 5.])):
        data = load_case(*case, 601 + index)
        for name, matcher, fusion in [("grid", field, None),
                                      ("ekf", PerimeterMatcher(SIZE), ProjectedFusion())]:
            result = replay(data, matcher, fusion=fusion, delay=.06, drop=.3, seed=501 + index)
            x, y, yaw = result["stops"][0]
            print(index, name, np.hypot(x, y), abs(yaw), result["motion"][2], *result["jump"])
