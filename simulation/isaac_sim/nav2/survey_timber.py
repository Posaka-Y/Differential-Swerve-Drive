"""Estimate one rigid bay's placement from stationary scans at a known map pose."""
import numpy as np

from calibrate_lidar import rotation
from timber_faces import TimberFaces
from high_speed_timing import ANGLES


def _survey_group(edges, selected, scans, reference_pose, mount, required_rank, min_heading_info=3., angles=ANGLES):
    if not selected.any():
        raise ValueError('Unknown timber bay')
    vertices = np.asarray(edges)[selected].reshape(-1, 2)
    center = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
    model = TimberFaces(edges,angles)
    model.candidate &= selected
    fits = []
    for ranges in scans:
        pose = np.array(reference_pose,dtype=float)
        for _ in range(2):
            pose, rank, heading = model.match(pose,mount,ranges,min_heading_info=min_heading_info)
            if rank < required_rank or not heading:
                break
        else:
            # The apparent sensor pose in the nominal bay frame and its known
            # map pose define the transform from nominal timber to physical timber.
            angle = reference_pose[2]-pose[2]
            shift = rotation(angle) @ (center-pose[:2]) + reference_pose[:2]-center
            fits.append([*shift, np.rad2deg(angle)])
    return fits


def survey_bay(edges, names, bay, scans, reference_pose, mount, angles=ANGLES):
    selected = np.array([name.startswith(bay+'_') for name in names])
    fits = _survey_group(edges,selected,scans,reference_pose,mount,2,angles=angles)
    if len(fits) < 5:
        raise ValueError('Need five stationary scans with two independent faces of the selected bay')
    return np.median(fits,axis=0), len(fits)


def survey_members(edges, names, bay, scans, reference_pose, mount, angles=ANGLES):
    offsets = {}
    for member in sorted({name.split('/')[0] for name in names if name.startswith(bay+'_')}):
        selected = np.array([name.startswith(member+'/') for name in names])
        # A fixed viewpoint supplies repeated range measurements for the same
        # lever arms. Reserve half the batch for losses to clipping/occlusion.
        required_scans = max(5,(len(scans)+1)//2)
        fits = _survey_group(edges,selected,scans,reference_pose,mount,1,3./required_scans,angles)
        if len(fits) < required_scans:
            continue
        # The location along the member is unobservable from one long face.
        delta = np.median(fits,axis=0)
        segments = np.asarray(edges)[selected]
        vectors = segments[:,2:]-segments[:,:2]
        tangent = vectors[np.argmax(np.linalg.norm(vectors,axis=1))]
        tangent = tangent/np.linalg.norm(tangent)
        delta[:2] -= tangent*(tangent @ delta[:2])
        offsets[member] = delta.tolist()
    if not offsets:
        raise ValueError('No timber member with five usable stationary headings')
    return offsets

if __name__ == '__main__':
    import argparse
    import json
    from pathlib import Path
    from competition_speed_replay import cross_section
    from tools.odom.range_calibration import RangeCalibration

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stationary_npz',type=Path)
    parser.add_argument('--bay',required=True,choices=('Bay1','Bay2','Bay3'))
    parser.add_argument('--jig',type=float,nargs=3,required=True,metavar=('X_M','Y_M','YAW_DEG'))
    parser.add_argument('--mount',type=float,nargs=3,required=True,metavar=('X_M','Y_M','YAW_DEG'))
    parser.add_argument('--height',type=float,default=.0398)
    parser.add_argument('--range-calibration',type=Path,help='Independent flat-wall range calibration JSON')
    args = parser.parse_args()
    calibration = RangeCalibration.load(args.range_calibration) if args.range_calibration else RangeCalibration()
    if not np.isfinite([*args.jig,*args.mount,args.height]).all() or not 0 < args.height < .065:
        parser.error('Expected finite poses and a scan height within the ball cross section')
    names = []
    edges,_ = cross_section(args.height,names)
    def pose(values):
        return np.array([*values[:2], np.deg2rad(values[2])])
    with np.load(args.stationary_npz) as data:
        ranges = calibration.apply(data['ranges'])
        ranges[ranges<=0] = np.inf
        offsets = survey_members(edges,names,args.bay,ranges,pose(args.jig),pose(args.mount),data['angles'])
        print(json.dumps(dict(survey=dict(bay=args.bay,members=offsets,**calibration.metadata()),
                              frame=str(data['frame']),scans=len(data['ranges'])),allow_nan=False))
