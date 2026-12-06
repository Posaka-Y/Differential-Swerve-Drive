"""Compare angular-rate projections to the projected chassis heading in a PhysX log."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation


def compare(log, end):
    dt = log['dt']
    attitude = np.asarray(log['attitude_xyzw_world_omega'])
    truth = np.asarray(log['truth'])
    if attitude.shape != (len(truth), 7) or not dt <= end <= (len(truth)-1)*dt:
        raise ValueError('Expected a matching orientation/rate sample per physics tick and an in-range endpoint')
    times = np.arange(len(truth))*dt
    rotations = Rotation.from_quat(attitude[:, :4]).as_matrix()
    forward, vertical = rotations[:, :, 0], rotations[:, :, 2]
    omega = attitude[:, 4:]
    projected = np.sum(forward[:, :2]**2, axis=1)
    if np.min(projected) < .01:
        raise ValueError('Projected chassis heading approaches a singularity')
    derivative = np.cross(omega, forward)
    yaw_rate = (forward[:, 0]*derivative[:, 1]-forward[:, 1]*derivative[:, 0])/projected
    rates = dict(world_z=omega[:, 2], body_z=np.sum(vertical*omega, axis=1), projected=yaw_rate)
    # Isolate rotation by using the same true body displacement in every comparison.
    delta = np.diff(truth[:, 0]+1j*truth[:, 1])
    body = delta*np.exp(-1j*truth[:-1, 2])
    result = {}
    for key, rate in rates.items():
        yaw = np.r_[0., np.cumsum((rate[:-1]+rate[1:])*.5*dt)]
        pos_error = np.r_[0j, np.cumsum(body*np.exp(1j*yaw[:-1])-delta)]
        i = int(round(end/dt))
        result[key] = dict(yaw_error_deg=float(np.rad2deg(yaw[i]-truth[i, 2])),
                           horizontal_error_mm=float(1000*abs(pos_error[i])),
                           peak_mm=float(1000*np.max(abs(pos_error[times <= end+1e-9]))))
    i = int(round(end/dt))
    cumulative = np.rad2deg(np.r_[0., np.cumsum(.5*(yaw_rate[:-1]+yaw_rate[1:])*dt)] - truth[:, 2])
    peak = np.argmax(abs(cumulative[:i+1]))
    result['drift'] = dict(peak_time_s=float(times[peak]), signed_peak_deg=float(cumulative[peak]))
    # Compare the same pose differences for every lag, excluding the edges.
    margin = round(.003/dt)
    ticks = np.arange(margin, i-margin)
    if len(ticks):
        measured = np.diff(truth[:, 2])/dt
        midpoint = .5*(yaw_rate[:-1]+yaw_rate[1:])
        result['drift']['lag_rmse_deg_s'] = {
            f'{lag*dt*1000:+g}ms': float(np.rad2deg(np.mean((midpoint[ticks+lag]-measured[ticks])**2)**.5))
            for lag in range(-margin, margin+1)}
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('motion', type=Path)
    parser.add_argument('--end', type=float, default=4.5)
    args = parser.parse_args()
    print(json.dumps(compare(json.loads(args.motion.read_text())['straight'], args.end)))
