"""Summarize a stationary ODOM log, including tilted-pose trials."""
import argparse
import json
import math
from pathlib import Path
from statistics import mean, pstdev


def describe(values):
    return {'mean':mean(values),'stddev':pstdev(values),'min':min(values),'max':max(values)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('samples');parser.add_argument('--output',required=True)
    args=parser.parse_args();path=Path(args.samples)
    rows=[json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
    streams={ident:[r for r in rows if r['id']==ident] for ident in ('0x304','0x314','0x324','0x344','0x354')}
    assert all(streams.values()),'Missing streams'
    poses,imus,health,raw,quality=[streams[k] for k in streams]
    capture_seconds=(imus[-1]['capture_us']-imus[0]['capture_us'])/1e6
    assert capture_seconds>0
    stats={}
    for group,unit,factor in [('gyro_urad_s','deg_s',180/math.pi/1e6),('accel_um_s2','m_s2',1e-6)]:
        stats[group]={'unit':unit,'axes':{axis:describe([r['value'][group][i]*factor for r in imus]) for i,axis in enumerate('xyz')}}
    gravity=[math.sqrt(sum((x/1e6)**2 for x in r['value']['accel_um_s2'])) for r in imus]
    accelmean=[mean([r['value']['accel_um_s2'][i]/1e6 for r in imus]) for i in range(3)]
    gravitymean=math.sqrt(sum(x*x for x in accelmean))
    angle_from_sensor_minus_z=math.degrees(math.acos(max(-1,min(1,-accelmean[2]/gravitymean))))
    angles=[0.,0.,0.];yaw_corrected=0.;max_gap=0.
    bias=[r for r in quality if r['value']['flags']&4]
    initial_bias=bias[0]['value']['gyro_bias_urad_s'] if bias else None
    for previous,current in zip(imus,imus[1:]):
        dt=(current['capture_us']-previous['capture_us'])/1e6
        assert dt>0;max_gap=max(max_gap,dt)
        for i in range(3):
            avg=(previous['value']['gyro_urad_s'][i]+current['value']['gyro_urad_s'][i])*.5
            angles[i]+=avg*dt*180/math.pi/1e6
        if initial_bias is not None:
            avg=-(previous['value']['gyro_urad_s'][2]+current['value']['gyro_urad_s'][2])*.5
            yaw_corrected+=(avg-initial_bias)*dt*180/math.pi/1e6
    half=imus[len(imus)//2]['capture_us']
    yaw_halves=[mean([-r['value']['gyro_urad_s'][2]*180/math.pi/1e6 for r in imus if (r['capture_us']<half)==early]) for early in (True,False)]
    count_ranges={}
    for i,name in enumerate(('J4','J5','J6')):
        values=[r['value']['counts_J4_J5_J6'][i] for r in raw]
        count_ranges[name]={'start':values[0],'end':values[-1],'min':min(values),'max':max(values),'net_change':values[-1]-values[0]}
    summary={'scope':'Stationary tilted-pose observation; not a level acceleration calibration or driving accuracy test',
             'continuous_imu_timing':max_gap<=.1,
             'imu_duration_s':capture_seconds,'sample_counts':{k:len(v) for k,v in streams.items()},
             'gyro_and_accel':stats,'accel_magnitude_m_s2':describe(gravity),
             'mean_accel_angle_from_sensor_minus_z_deg':angle_from_sensor_minus_z,
             'temperature_c':describe([r['value']['temperature_c'] for r in imus]),
             'integrated_raw_gyro_deg':dict(zip('xyz',angles)),
             'firmware_yaw_bias_deg_s':None if initial_bias is None else initial_bias*180/math.pi/1e6,
             'integrated_body_yaw_after_existing_bias_deg':None if initial_bias is None else yaw_corrected,
             'body_yaw_rate_first_last_half_deg_s':yaw_halves,'max_imu_capture_gap_s':max_gap,
             'encoder_counts':count_ranges,
             'pose_ranges':{key:describe([r['value'][key] for r in poses]) for key in ('x_mm','y_mm','yaw_deg')},
             'invalid_pose_samples':sum(r['value']['validity']!=63 for r in poses),
             'health_error_samples':sum(bool(r['value']['errors']) for r in health),
             'quality_fault_samples':sum(bool(r['value']['flags']&1) for r in quality),
             'rotation_inconsistency_samples':sum(bool(r['value']['flags']&8) for r in quality),
             'max_step_us':max(r['value']['max_dt_us'] for r in quality),
             'rejected_steps_final':quality[-1]['value']['rejected'],
             'bias_stationary_sample_count':quality[-1]['value']['stationary_samples']}
    destination=Path(args.output);destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(summary,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,indent=2))


if __name__=='__main__':main()
