"""Fit a constant radial bias to repeated stationary views of one planar wall."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares


def fit(angles, scans, sector):
    angles, scans = np.asarray(angles), np.asarray(scans)
    if scans.ndim != 2 or scans.shape[1:] != angles.shape or len(scans) < 5:
        raise ValueError('Expected repeated scans on the same bearing grid')
    finite = np.isfinite(scans) & (scans > 0)
    keep = ((angles >= np.deg2rad(sector[0])) & (angles <= np.deg2rad(sector[1]))
            & (finite.sum(axis=0) >= .8*len(scans)))
    if keep.sum() < 20:
        raise ValueError('Too few consistently visible wall rays')
    beams = np.column_stack((np.cos(angles[keep]),np.sin(angles[keep])))
    r = np.nanmedian(np.where(finite[:,keep],scans[:,keep],np.nan),axis=0)
    # A plane with unit normal n and distance d predicts r = 1/(beam @ (n/d)) + bias.
    initial = np.linalg.lstsq(beams,1/r,rcond=None)[0]
    def residual(v, rays, measured):
        return 1/np.maximum(.01,rays@v[:2])+v[2]-measured
    guess = np.r_[initial,0.]
    for refinement in (False,True):
        result = least_squares(residual,guess,args=(beams,r),loss='soft_l1',f_scale=.003)
        guess = result.x
        if not result.success:
            raise ValueError('Wall fit did not converge')
        if not refinement:
            inlier = abs(result.fun) <= .015
            if inlier.sum() < max(20,.8*len(r)):
                raise ValueError('Selected sector does not support one planar wall')
            beams, r = beams[inlier], r[inlier]
    projection = beams @ guess[:2]
    if np.any(projection <= .01):
        raise ValueError('Invalid fitted wall orientation')
    nuisance = -beams/projection[:,None]**2
    # Only the constant residual orthogonal to distance and normal identifies bias.
    distinctive = 1.-nuisance@np.linalg.lstsq(nuisance,np.ones(len(r)),rcond=None)[0]
    leverage = np.linalg.norm(distinctive)
    if leverage < 1.:
        raise ValueError('Wall angular span too narrow to distinguish bias from distance')
    return dict(range_bias_m=float(guess[2]),wall_distance_m=float(1/np.linalg.norm(guess[:2])),
                rays=len(r),scans=len(scans),wall_rmse_mm=float(1000*np.mean(result.fun**2)**.5),
                bias_leverage=float(leverage))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stationary_npz',type=Path)
    parser.add_argument('--wall-sector',nargs=2,type=float,required=True,metavar=('MIN_DEG','MAX_DEG'))
    args=parser.parse_args()
    with np.load(args.stationary_npz) as data:
        try:
            print(json.dumps(fit(data['angles'],data['ranges'],args.wall_sector),allow_nan=False))
        except ValueError as exc:
            parser.error(str(exc))
