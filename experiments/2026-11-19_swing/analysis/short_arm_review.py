"""Offline 400 mm planning and preserved 480 mm excursion comparison.

No hardware access. No calibration fit or clock/phase alignment is performed.
Existing inputs are read only; output must be a new file.
"""
import argparse
import hashlib
import json
import math
import statistics
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    source = BASE / 'processed/session-close-20261118.json'
    data = json.loads(source.read_text(encoding='utf-8'))
    target = json.loads((BASE / 'config/deployment-speed-target-20261118.json').read_text(encoding='utf-8'))
    groups = {}
    fields = ('J4_angle_span_deg', 'wheel_pair_angle_span_deg', 'gyro_S0_corrected_angle_span_deg')
    for name, prefix in [('B', 'mvp05-B-'), ('E', 'mvp05-E-'), ('V1', 'mvp06-V1-'), ('V3', 'mvp06-V3-')]:
        trials = [r for r in data['trials'] if r['label'].startswith(prefix)]
        if not trials:
            raise ValueError(f'Missing group {name}')
        groups[name] = {'labels': [r['label'] for r in trials], 'sensor_to_motor_span_ratios': {}}
        for field in fields:
            ratios = [r[field] / r['motor_angle_span_deg'] for r in trials]
            groups[name]['sensor_to_motor_span_ratios'][field] = {
                'mean': statistics.mean(ratios), 'sample_sd': statistics.stdev(ratios),
                'min': min(ratios), 'max': max(ratios)}
    rows = []
    for speed in (0.3, 0.5, 1.0, 2.0, target['wheel_peripheral_speed_mps']):
        for wheel, lever in [('J4', 0.400), ('J5/J6', 0.080)]:
            omega = speed / lever
            alpha = math.pi * omega ** 2 / (2 * math.radians(25))
            ramp = math.pi * omega / (2 * alpha)
            rows.append({'wheel': wheel, 'rolling_speed_mps': speed,
                         'projected_lever_m': lever, 'required_omega_radps': omega,
                         'minimum_alpha_radps2_at_25deg_no_cruise': alpha,
                         'acceleration_ramp_seconds_at_minimum': ramp,
                         '50Hz_intervals_per_acceleration_ramp': ramp * 50})
    report = {
        'status': 'Offline planning only; User confirmed pivot-to-J4 definition, then corrected length to 400mm; actual coordinates require remeasurement.',
        'source': str(source.relative_to(BASE)),
        'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'old_480mm_data': {'groups': groups,
            'interpretation': 'Excursion ratios are separate extrema, not synchronized residuals or calibration factors. B/E kept separate; no fitting. Motor angle is a comparison reference, not independently validated truth. Bias and timing can affect gyro excursion.'},
        'new_400mm_plan': {
            'J4_speed_ratio_to_480mm_at_same_omega': 400 / 480,
            'J4_omega_ratio_at_same_linear_speed': 480 / 400,
            'J4_minimum_alpha_ratio_at_same_linear_speed_and_angle': (480 / 400) ** 2,
            'J4_mps_at_deployment_geometric_yaw_limit': 0.400 * target['pure_yaw_speed_radps'],
            'longitudinal_mps_at_deployment_geometric_yaw_limit': 0.080 * target['pure_yaw_speed_radps'],
            'J4_encoder_count_distance_design_mm': math.pi * 58 / 8192,
            'J4_angle_per_count_design_deg': math.degrees(math.pi * 58 / 8192 / 400),
            'rows': rows,
            'limitations': 'Sine acceleration profile; each leg is 0 to +25deg or reverse. Equality leaves no cruise. These are requirements, not permitted commands, mechanical ratings or reached speeds. 50Hz interval counts are sampling diagnostics, not acceptance thresholds.'}}
    with args.output.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    for name, group in groups.items():
        print(name, {k: round(v['mean'], 5) for k, v in group['sensor_to_motor_span_ratios'].items()})
    print('Full-speed requirements:', rows[-2:])


if __name__ == '__main__':
    main()
