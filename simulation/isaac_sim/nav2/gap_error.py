"""Attribute endpoint displacement error during a scan outage using offline truth."""
import argparse
import json
from pathlib import Path

import numpy as np


def rotate(v, a):
    x, y = v.T
    return np.column_stack((np.cos(a)*x-np.sin(a)*y, np.sin(a)*x+np.cos(a)*y))


def attribute(motion, replay, start, end):
    times = np.asarray(replay['t'])
    i = np.flatnonzero(np.isclose(times, start, atol=1e-8, rtol=0)).item()
    initial = np.asarray(replay['amcl'][i])
    idx = np.rint(np.array([start, end])/motion['dt']).astype(int)
    period = round(.01/motion['dt'])
    odom, truth = (np.array(motion[key])[idx[0]:idx[1]+1:period] for key in ('f405','truth'))
    seed = np.asarray(motion['initial'])
    truth[:, :2] = rotate(truth[:,:2], seed[2])+seed[:2]
    truth[:, 2] += seed[2]
    body = rotate(np.diff(odom[:,:2],axis=0), -odom[:-1,2])
    truth_delta = truth[-1,:2]-truth[0,:2]
    translated = rotate(body, truth[:-1,2]).sum(axis=0)
    start_yaw_error = initial[2]-truth[0,2]
    rotated = rotate(body, truth[:-1,2]+start_yaw_error).sum(axis=0)
    propagated = rotate(body, initial[2]+odom[:-1,2]-odom[0,2]).sum(axis=0)
    terms = dict(initial_xy=initial[:2]-truth[0,:2], body_translation=translated-truth_delta,
                 initial_yaw=rotated-translated, relative_yaw=propagated-rotated,
                 total=initial[:2]+propagated-truth[-1,:2])
    return {k:(1000*v).round(2).tolist() for k,v in terms.items()}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('motion',type=Path)
    parser.add_argument('replay',type=Path)
    parser.add_argument('start',type=float)
    parser.add_argument('end',type=float)
    args=parser.parse_args()
    print(json.dumps(attribute(json.loads(args.motion.read_text()),json.loads(args.replay.read_text()),
                               args.start,args.end)))
