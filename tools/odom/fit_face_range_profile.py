"""Fit signed residual range biases from stationary captures of named surveyed faces."""
import argparse
import json
from pathlib import Path


from measure_wall_returns import measure, recorded_scans
from range_calibration import RangeCalibration


def fit_profile(manifest, directory, read_scans=recorded_scans):
    """Combine valid beams per named face after applying the route's base calibration."""
    low, high = manifest['incidence_band_deg']
    if not 0 < low < high < 90:
        raise ValueError('Expected an incidence band strictly inside (0, 90) degrees')
    calibration = RangeCalibration.from_profile_metadata(manifest['base_calibration'])
    totals = {}
    for capture in manifest['captures']:
        name = capture['face']
        if not isinstance(name, str) or not name.strip():
            raise ValueError('Expected a named map face')
        report = measure(read_scans(directory/capture['path']), capture['distance_m'],
                         capture['normal_deg'], capture['sector_deg'], [low,high],
                         calibration=calibration)
        cell = report['incidence_bins'][1]
        count, bias_sum = totals.get(name, (0, 0.))
        n = cell['returns']
        totals[name] = (count+n, bias_sum + (n*cell['radial_bias_mm']/1000 if n else 0.))
    if not totals or any(count == 0 for count,_ in totals.values()):
        raise ValueError('Need valid in-band returns for each requested face')
    return dict(base_calibration=calibration.metadata(), incidence_band_deg=[low,high],
                radial_bias_m_by_face={name:total/n for name,(n,total) in totals.items()},
                returns_by_face={name:n for name,(n,_) in totals.items()})


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    args = parser.parse_args()
    result = fit_profile(json.loads(args.manifest.read_text()),args.manifest.parent)
    print(json.dumps(result,allow_nan=False,indent=2))
