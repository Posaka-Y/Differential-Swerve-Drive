"""Describe natural temperature/bias variation; evaluate a held-out interval.

First 20 seconds train a constant bias; the following 60 seconds validate it.
No firmware parameters are changed and no temperature compensation is fitted.
"""
import argparse
import csv
import json
import math
from pathlib import Path
from statistics import mean,pstdev


def integrated_yaw(rows,bias_deg_s):
    angle=0.
    for a,b in zip(rows,rows[1:]):
        dt=(b['capture_us']-a['capture_us'])/1e6
        assert 0<dt<.1,'Noncontinuous validation interval'
        gyro=-(a['value']['gyro_urad_s'][2]+b['value']['gyro_urad_s'][2])*.5*180/math.pi/1e6
        angle+=(gyro-bias_deg_s)*dt
    return angle


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('samples');ap.add_argument('--output-directory',required=True);a=ap.parse_args()
    rows=[json.loads(line) for line in Path(a.samples).read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    imu=[r for r in rows if r['id']=='0x314'];raw=[r for r in rows if r['id']=='0x344'];quality=[r for r in rows if r['id']=='0x354']
    assert imu and raw and quality
    t0=imu[0]['capture_us'];elapsed=lambda r:(r['capture_us']-t0)/1e6
    assert elapsed(imu[-1])>=175,'Recording is too short'
    for x,y in zip(imu,imu[1:]):assert 0<y['capture_us']-x['capture_us']<100000,'Capture timing discontinuity'
    train=[r for r in imu if elapsed(r)<20];validation=[r for r in imu if 20<=elapsed(r)<80]
    training_counts=[r['value']['counts_J4_J5_J6'] for r in raw if 0<=elapsed(r)<20]
    assert train and validation and training_counts
    stationary=all(max(v[i] for v in training_counts)==min(v[i] for v in training_counts) for i in range(3))
    assert stationary,'Training counts changed; do not infer stationary bias'
    assert all(not r['value']['flags']&1 for r in quality),'Pose fault reported'
    candidate={axis:mean(r['value']['gyro_urad_s'][i] for r in train) for i,axis in enumerate('xyz')}
    candidate_yaw=-candidate['z']*180/math.pi/1e6
    old_bias_rows=[r for r in quality if r['value']['flags']&4];assert old_bias_rows
    old_bias=old_bias_rows[0]['value']['gyro_bias_urad_s']*180/math.pi/1e6
    old_angle=integrated_yaw(validation,old_bias);new_angle=integrated_yaw(validation,candidate_yaw)
    duration=(validation[-1]['capture_us']-validation[0]['capture_us'])/1e6
    held_out=[]
    for lo,hi in ((20,80),(80,140),(140,180)):
        part=[r for r in imu if lo<=elapsed(r)<hi]
        if len(part)<2:continue
        span=(part[-1]['capture_us']-part[0]['capture_us'])/1e6
        wheel_part=[r['value']['counts_J4_J5_J6'] for r in raw if lo<=elapsed(r)<hi]
        wheel_ranges=[max(v[i] for v in wheel_part)-min(v[i] for v in wheel_part) for i in range(3)] if wheel_part else None
        angle=integrated_yaw(part,candidate_yaw)
        held_out.append({'interval_s':[lo,hi],'duration_s':span,'residual_deg':angle,
                         'residual_deg_per_min':angle*60/span,'wheel_count_ranges_J4_J5_J6':wheel_ranges})
    windows=[]
    for start in range(0,180,20):
        samples=[r for r in imu if start<=elapsed(r)<start+20]
        if not samples:continue
        temperatures=[r['value']['temperature_c'] for r in samples]
        yaw=[-r['value']['gyro_urad_s'][2]*180/math.pi/1e6 for r in samples]
        windows.append({'start_s':start,'end_s':min(start+20,elapsed(imu[-1])),'samples':len(samples),
                        'mean_temperature_c':mean(temperatures),'min_temperature_c':min(temperatures),'max_temperature_c':max(temperatures),
                        'mean_yaw_bias_deg_s':mean(yaw),'yaw_std_deg_s':pstdev(yaw)})
    temperatures=[r['value']['temperature_c'] for r in imu]
    result={'scope':'Natural temperature observation with stationary tilted pose. Association is not a calibrated temperature law.',
            'duration_s':elapsed(imu[-1]),'temperature_min_c':min(temperatures),'temperature_max_c':max(temperatures),
            'temperature_span_c':max(temperatures)-min(temperatures),'windows_20s':windows,
            'window_mean_temperature_span_c':max(w['mean_temperature_c'] for w in windows)-min(w['mean_temperature_c'] for w in windows),
            'training_samples':len(train),'training_interval_s':[0,20],'training_count_stationary':stationary,
            'candidate_sensor_gyro_bias_urad_s':candidate,'candidate_body_yaw_bias_deg_s':candidate_yaw,
            'validation_samples':len(validation),'validation_interval_s':[20,80],'validation_duration_s':duration,
            'existing_firmware_bias_deg_s':old_bias,'existing_bias_residual_deg':old_angle,
            'candidate_bias_residual_deg':new_angle,'existing_bias_residual_deg_per_min':old_angle*60/duration,
            'candidate_bias_residual_deg_per_min':new_angle*60/duration,
            'held_out_intervals':held_out,
            'candidate_applied_to_firmware':False,'temperature_compensation_fitted':False}
    dest=Path(a.output_directory);dest.mkdir(parents=True,exist_ok=True)
    (dest/'temperature-analysis.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    with (dest/'temperature-windows.csv').open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(windows[0]));writer.writeheader();writer.writerows(windows)
    lines=['# 温度・ジャイロ偏りの3分観測','',
           f"観測時間{result['duration_s']:.3f}秒、温度範囲{min(temperatures):.2f}〜{max(temperatures):.2f}℃。自然温度変化のみ。",'',
           f"20秒平均温度の変化幅は{result['window_mean_temperature_span_c']:.3f}℃。瞬時温度のばらつきと区別する。",'',
           '| 区間 秒 | 平均温度 ℃ | yaw平均偏り °/s |','|---|---:|---:|']
    for w in windows:lines.append(f"| {w['start_s']}〜{w['end_s']:.0f} | {w['mean_temperature_c']:.3f} | {w['mean_yaw_bias_deg_s']:.6f} |")
    lines.extend(['','最初の20秒だけで一定biasを求め、重ならない20〜80秒を評価した。',
        f"既存biasによる残留角: {old_angle:.4f}°、20秒bias候補による残留角: {new_angle:.4f}° / {duration:.3f}秒。",'',
        '候補は未適用。同一記録の校正区間と評価区間は分離したが、同一セッション内の短時間試験であり、別起動・別温度・長時間での性能保証ではない。',
        '温度と時間が一緒に変わる観測なので、温度の因果関係や補正式を確定しない。加速度は水平校正に使用しない。'])
    lines.extend(['','| 独立評価区間 秒 | 残留角 ° | 換算 °/分 | 輪count変動 J4/J5/J6 |','|---|---:|---:|---|'])
    for part in held_out:lines.append(f"| {part['interval_s'][0]}〜{part['interval_s'][1]} | {part['residual_deg']:.4f} | {part['residual_deg_per_min']:.4f} | {part['wheel_count_ranges_J4_J5_J6']} |")
    (dest/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
