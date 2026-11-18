"""Read-only comparison of motor trials and raw wheel/gyro excursions.

Excursions do not require clock alignment. Gyro bias is estimated from the first
stationary second of each recording, not independently calibrated. Wheel yaw
uses existing body geometry; J4-only angle assumes tangency at the configured
fixture radius. Old derived summaries are preserved when geometry is corrected.
"""
import csv
import argparse
import json
import math
from pathlib import Path
import numpy as np

BASE = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=BASE/'processed'/'cascade-batch-summary.json')
    args = parser.parse_args()
    geometry = json.loads((BASE/'config'/'fixture-geometry-20261118.json').read_text())
    radius = float(geometry['effective_transverse_lever_arm_mm_if_tangential'])
    if not math.isfinite(radius) or radius<=0: raise ValueError('Invalid fixture radius')
    out = []
    for path in sorted((BASE/'processed').glob('ripple-cb*.json')):
        label = path.stem.removeprefix('ripple-')
        mdir = BASE/'raw'/('motor-'+label)
        sdir = BASE/'raw'/('sensor-'+label)
        metrics = json.loads(path.read_text())
        config = json.loads((mdir/'settings.json').read_text())
        motor = [json.loads(line) for line in (mdir/'motor.jsonl').read_text().splitlines()]
        samples = [r for r in motor if 'segment' in r]
        sensor = list(csv.DictReader((sdir/'samples.csv').open()))
        counts = np.array([[int(r['count_'+j]) for j in ('J4','J5','J6')] for r in sensor])
        # Drop repeated IMU records before integrating its own timestamp.
        t, indices = np.unique([int(r['imu_us']) for r in sensor], return_index=True)
        t = (t-t[0])/1e6
        gyro = np.array([int(sensor[i]['gz_raw']) for i in indices])*2000/32768
        bias = float(np.median(gyro[t<1.]))
        corrected = -(gyro-bias)
        gyro_angle = np.r_[0., np.cumsum(np.diff(t)*(corrected[:-1]+corrected[1:])/2)]
        mm_count = 58*math.pi/8192
        wheel_yaw = -(counts[:,1]+counts[:,2])*mm_count/160
        j4_angle = -counts[:,0]*mm_count/radius
        actual = np.array([r['actual_rad'] for r in samples])
        out.append({
            'label': label,
            'settings': {k: config.get(k) for k in ('current_limit','kp','velocity_kp','vmax','amax','control_amax','speed_limit')},
            'motor': metrics['motor'], 'sensor_ripple': metrics['sensor'],
            'sequence_complete': any(r.get('result')=='sequence_complete' for r in motor),
            'motor_span_deg': float(np.degrees(np.ptp(actual))),
            'wheel_count_spans_J4_J5_J6': np.ptp(counts,axis=0).tolist(),
            'J4_angle_span_deg_assuming_tangent': float(np.degrees(np.ptp(j4_angle))),
            'wheel_pair_yaw_span_deg_design_geometry': float(np.degrees(np.ptp(wheel_yaw))),
            'gyro_initial_1s_bias_degps': bias,
            'gyro_bias_corrected_angle_span_deg': float(np.ptp(gyro_angle)),
            'sensor_missed': json.loads((sdir/'header.json').read_text())['missed'],
            'correction_speed_clamp_fraction': sum(abs(r['velocity_unclamped_radps'])>config['speed_limit'] for r in samples)/len(samples)
        })
    report = {'limitations': __doc__, 'fixture_geometry': geometry, 'trials': out}
    dest = args.output
    with dest.open('x') as stream:
        json.dump(report,stream,indent=2);stream.write('\n')
    for r in out:
        m=r['motor']
        print(r['label'], 'max/RMSdeg', round(m['max_abs_error_deg'],3),round(m['rms_error_deg'],3),
              'motor/gyro_span',round(r['motor_span_deg'],3),round(r['gyro_bias_corrected_angle_span_deg'],3),
              'J4/pair_span',round(r['J4_angle_span_deg_assuming_tangent'],3),round(r['wheel_pair_yaw_span_deg_design_geometry'],3))


if __name__=='__main__':
    main()
