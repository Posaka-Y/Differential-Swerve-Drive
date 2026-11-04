"""Version-independent SI datasets for drive plant identification; standard library only."""
import csv,hashlib,json,math,shutil,statistics,struct
from pathlib import Path

IDENT=struct.Struct('<QII5i6h3H6Bi')
STATE=struct.Struct('<QQQIIIiiiiiHHI')
TAU=2*math.pi

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def angular_mdeg(v):return None if v==-2147483648 else v*math.pi/180000
def angular_rpm(v):return None if v in (-32768,-2147483648) else v*TAU/60
def raw_current(v):return None if v==-32768 else v
def finite_u16(v):return None if v==65535 else v
def temperature(v):return None if v==255 else v+273.15

def export_episode(log,output,release=None,condition='repaired periodic mechanical catching; lifted unit'):
    log=Path(log);out=Path(output)
    if out.exists():raise FileExistsError('Dataset exists; never overwrite')
    packets=[];events=[];incomplete=0
    capture=log.read_bytes()
    for line in capture.decode('utf-8').splitlines():
        try:r=json.loads(line)
        except json.JSONDecodeError:incomplete+=1;continue
        if 'program_update_accepted' in r:events.append(r['program_update_accepted'])
        packets.append((int(r['id'],16),bytes.fromhex(r['hex'])))
    native=[IDENT.unpack(d) for ident,d in packets if 0x2f1<=ident<=0x2f3 and len(d)==64]
    legacy=[STATE.unpack(d) for ident,d in packets if 0x2b1<=ident<=0x2b3 and len(d)==64]
    diags=[d for ident,d in packets if 0x2d1<=ident<=0x2d3 and len(d)==64]
    units={ident&15 for ident,d in packets if 0x2f1<=ident<=0x2f3 or 0x2b1<=ident<=0x2b3}
    if len(units)!=1:raise ValueError('Split capture by logical unit before export')
    samples=native or legacy
    if not samples:raise ValueError('No native IDENT or legacy STATE')
    boots={s[0] if native else s[2] for s in samples}
    if len(boots)!=1:raise ValueError('Split capture by node boot before export')
    raw_times=[s[2] if native else s[5] for s in samples];seqs=[s[1] if native else s[3] for s in samples]
    times=[raw_times[0]]
    for a,b in zip(raw_times,raw_times[1:]):
        dt=(b-a)&0xffffffff
        if dt>=0x80000000:raise ValueError('Node timestamp regressed')
        times.append(times[-1]+dt)
    active=[bool(s[20]&1) if native else bool(s[11]&1) for s in samples]
    first=next((i for i,v in enumerate(active) if v),0);origin=times[first]
    origin_raw=raw_times[first]
    def rel(us):return (((us-origin_raw+0x80000000)&0xffffffff)-0x80000000)/1e6
    parsed_diags=[]
    for d in diags:
        q=struct.unpack_from('<hhhhhh',d,32);valid=struct.unpack_from('<I',d,60)[0]
        parsed_diags.append(dict(time_s=rel(struct.unpack_from('<I',d,28)[0]),
            steer_mode_command_raw=q[0],drive_mode_command_raw=q[1],motor1_feedback_current_raw=raw_current(q[2]),
            motor2_feedback_current_raw=raw_current(q[3]),steer_integral_raw=raw_current(q[4]) if valid&16 else None,
            drive_integral_raw=raw_current(q[5]) if valid&32 else None,max_temperature_K=temperature(d[46]),
            amt_age_s=None if struct.unpack_from('<H',d,50)[0]==65535 else struct.unpack_from('<H',d,50)[0]/1e6,
            motor1_age_s=None if struct.unpack_from('<H',d,52)[0]==65535 else struct.unpack_from('<H',d,52)[0]/1e6,
            motor2_age_s=None if struct.unpack_from('<H',d,54)[0]==65535 else struct.unpack_from('<H',d,54)[0]/1e6,
            validity=valid))
    parsed_diags.sort(key=lambda d:d['time_s']);di=0;rows=[]
    for i,s in enumerate(samples):
        t=(times[i]-origin)/1e6
        while di+1<len(parsed_diags) and parsed_diags[di+1]['time_s']<=t:di+=1
        diag=parsed_diags[di] if parsed_diags and 0<=t-parsed_diags[di]['time_s']<=.025 else None
        if native:
            flags=s[20];rpm=[None if v==-32768 else v for v in s[8:10]];cmd=list(s[10:12]);fb=[raw_current(v) for v in s[12:14]]
            angle=angular_mdeg(s[7]);ref=[angular_mdeg(v) for v in s[3:6]]
            wheel_ref=None if s[6]==-2147483648 else s[6]/1000*TAU/60
            accel_ref=None if s[23]==-2147483648 else s[23]/1000*TAU/60
            rotor_raw=[finite_u16(v) for v in s[14:16]]
            rotor=[None if v is None else v*TAU/8192 for v in rotor_raw]
            amt=finite_u16(s[16]);temps=[temperature(v) for v in s[17:19]]
            period=None if s[19]==255 else s[19]/1000;ages=[None if v==255 else v/1000 for v in s[21:23]]
            valid=flags&0x5e==0x5e
        else:
            flags=s[11];rpm=[None if v==-2147483648 else v/1000 for v in s[9:11]]
            cmd=[diag['steer_mode_command_raw']+diag['drive_mode_command_raw'],diag['steer_mode_command_raw']-diag['drive_mode_command_raw']] if diag else [None,None]
            fb=[diag['motor1_feedback_current_raw'],diag['motor2_feedback_current_raw']] if diag else [None,None]
            angle=angular_mdeg(s[6]);ref=[None]*3;wheel_ref=accel_ref=None;rotor=[None,None];rotor_raw=[None,None];amt=None;temps=[None,None];period=None
            ages=[diag['motor1_age_s'],diag['motor2_age_s']] if diag else [None,None];valid=s[12]&25==25
        motor_w=[None if v is None else v*TAU/60 for v in rpm]
        valid=bool(valid and angle is not None and None not in rpm)
        wheel=None if None in motor_w else (motor_w[0]-motor_w[1])*.5/19*(32/11)
        steer_rate=None if None in motor_w else (motor_w[0]+motor_w[1])*.5/19*(8/11)
        rows.append(dict(time_s=t,node_time_s=times[i]/1e6,sample_sequence=seqs[i],active=active[i],sample_valid=valid,
            steer_angle_rad=angle,steer_velocity_from_rotors_rad_s=steer_rate,wheel_velocity_rad_s=wheel,
            motor1_velocity_rad_s=motor_w[0],motor2_velocity_rad_s=motor_w[1],
            motor1_rotor_angle_wrapped_rad=rotor[0],motor2_rotor_angle_wrapped_rad=rotor[1],
            motor1_rotor_raw_count=rotor_raw[0],motor2_rotor_raw_count=rotor_raw[1],
            steer_reference_rad=ref[0],steer_velocity_ff_rad_s=ref[1],steer_acceleration_ff_rad_s2=ref[2],
            wheel_reference_rad_s=wheel_ref,wheel_acceleration_reference_rad_s2=accel_ref,
            motor1_current_command_raw=cmd[0],motor2_current_command_raw=cmd[1],
            motor1_current_command_A_nominal=None if cmd[0] is None else cmd[0]*20/16384,
            motor2_current_command_A_nominal=None if cmd[1] is None else cmd[1]*20/16384,
            motor1_feedback_current_raw=fb[0],motor2_feedback_current_raw=fb[1],
            motor1_temperature_K=temps[0],motor2_temperature_K=temps[1],amt_raw_count=amt,control_period_s=period,
            motor1_source_age_s=ages[0],motor2_source_age_s=ages[1],
            legacy_diag_age_s=t-diag['time_s'] if diag and not native else None,validity_flags=flags))
    summary_path=Path(str(log)+'.summary.json');summary=json.loads(summary_path.read_text()) if summary_path.exists() else None
    if any(b<=a for a,b in zip(seqs,seqs[1:])):raise ValueError('Sequence regressed')
    complete=bool(summary and summary['last_result']['reason']==2 and not summary['last_state']['flags']&1 and
                  all(abs(v)<=19 for v in summary['last_state']['rpm']) and
                  len(samples)==summary.get('ident_frames' if native else 'states',-1) and
                  (not summary.get('program') or len(summary.get('program_updates',[]))==len(summary['program'])-1))
    dt=[(b-a)/1e6 for a,b in zip(times,times[1:])]
    sequence_gaps=sum(b-a-1 for a,b in zip(seqs,seqs[1:]))
    if sequence_gaps<0:raise ValueError('Sequence regressed')
    metadata=dict(schema='drive-sim2real/1',source_mode='native_ident200Hz' if native else 'legacy_state200Hz_diag50Hz',
        condition=condition,capture_status='complete' if complete else 'interrupted_or_unverified',
        rows=len(rows),active_rows=sum(active),logical_unit=list(units)[0],boot_count=1,source_sha256=hashlib.sha256(capture).hexdigest(),
        exporter_sha256=sha(Path(__file__)),
        control_profile=summary.get('profile') if summary else None,
        encoder_resolution=dict(AMT_counts_per_rev=4096,C620_rotor_counts_per_rev=8192),
        flags_definition=({'0':'active','1':'AMT fresh','2':'motor1 fresh','3':'motor2 fresh','4':'calibrated','5':'reference valid','6':'angle initialized'} if native else {'0':'output permitted','1':'target fresh','2':'AMT fresh','3':'motor1 fresh','4':'motor2 fresh','5':'calibrated','6':'ESTOP latched'}),
        timestamp=dict(source='node monotonic clock',resolution_s=.001,origin='first active snapshot, edge uncertainty<=one5ms observation interval',host_clock_not_synchronized=True),
        quality=dict(sequence_gaps=sequence_gaps,incomplete_json_lines=incomplete,min_dt_s=min(dt),max_dt_s=max(dt),
            median_dt_s=statistics.median(dt),observation_gaps_over7p5ms=sum(v>.0075 for v in dt),invalid_measurement_rows=sum(not r['sample_valid'] for r in rows)),
        kinematics=dict(motor_internal_ratio_used_by_control=19.0,steer_common_ratio=8/11,wheel_differential_ratio=32/11,
            steer='(motor1+motor2)/2/19 *8/11',wheel='(motor1-motor2)/2/19 *32/11',wheel_radius_m=None),
        unavailable=dict(torque_constant_Nm_per_A=None,inertia_kg_m2=None,DC_bus_voltage_V=None,ground_contact=False,
            wheel_absolute_position='not independently measured',motor_feedback_current_A='raw retained; absolute conversion not calibrated'),
        current=dict(command_A_per_raw=20/16384,meaning='nominal C620 torque-current command, not DC bus current or torqueNm'),
        observation_notes=['C620 latest values are asynchronous; ages are firmware receive ages, not sensor-conversion timestamps','Rotor angle is wrapped; avoid naive half-turn unwrap near the sampling limit',
            '200Hz current snapshots are not a complete1kHz current-command transcript',
            'Native input/output are one software snapshot, sensor ages remain distinct' if native else 'Legacy currents held from preceding50Hz diag up to25ms; reference fields intentionally blank; commands reconstructed with<=1raw rounding',
            'Empty CSV cell means invalid/unavailable; never replace it with zero'],
        sources=dict(current_command='https://rm-static.djicdn.com/tem/17348/RoboMaster%20C620%20Brushless%20DC%20Motor%20Speed%20Controller%20V1.01.pdf',
            SI_joint_units='https://docs.isaacsim.omniverse.nvidia.com/6.0.1/py/source/extensions/isaacsim.sensors.physics.nodes/docs/ogn/OgnIsaacReadJointState.html'))
    out.mkdir(parents=True)
    def write_csv(name,data):
        if not data:return
        with (out/name).open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader()
            for r in data:w.writerow({k:round(v,9) if isinstance(v,float) else v for k,v in r.items()})
    write_csv('samples.csv',rows);write_csv('controller_diagnostics.csv',parsed_diags)
    event_rows=[dict(time_s=rel(e['node_us']),wheel_goal_rad_s=e['goal']['wheel_rpm']*TAU/60,
        steer_offset_rad=e['goal']['steer_offset_deg']*math.pi/180,time_uncertainty_s=.005) for e in events]
    if summary and any(active):event_rows.insert(0,dict(time_s=0,wheel_goal_rad_s=summary['wheel_request']*TAU/60,steer_offset_rad=summary['angle_request']*math.pi/180,time_uncertainty_s=.005))
    write_csv('accepted_goals.csv',event_rows)
    if summary and summary.get('program'):(out/'program.json').write_text(json.dumps(summary['program'],indent=2)+'\n')
    if release:
        relpath=Path(release);manifest=json.loads((relpath/'manifest.json').read_text());config=json.loads((relpath/'config.json').read_text())
        if summary and summary.get('info') and summary['info']['tag']!=manifest['embedded_build_tag']:raise ValueError('Firmware dataset source mismatch')
        metadata['firmware']={k:manifest[k] for k in ('firmware_version','build_id','config_sha256','snapshot_sha256')};metadata['config']=config
        for name in ('src/control/unit_controller.c','src/control/drive_closed.c','src/control/motion_profile.c','src/config/unit_control_defaults.c',
                     'include/control/unit_controller.h','include/control/drive_closed.h','include/control/drive_jog.h','include/control/motion_profile.h','include/config/unit_control_defaults.h'):
            src=relpath/'source/firmware'/name;dst=out/'control_core'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,dst)
    dictionary={k:dict(unit=('rad/s^2' if 'rad_s2' in k else 'rad/s' if 'rad_s' in k else 'rad' if k.endswith('_rad') else 's' if k.endswith('_s') else 'K' if k.endswith('_K') else 'A nominal' if '_A_nominal' in k else 'raw/count/flag'),source='native snapshot' if native else 'legacy; see metadata') for k in rows[0]}
    for k in ('active','sample_valid'):dictionary[k]['unit']='bool'
    dictionary['validity_flags']['unit']='bitfield'
    dictionary['steer_velocity_from_rotors_rad_s']['source']='derived common-mode rotor velocity, not independent AMT differentiation'
    dictionary['wheel_velocity_rad_s']['source']='derived differential-mode rotor velocity; no independent wheel encoder'
    (out/'metadata.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
    (out/'data_dictionary.json').write_text(json.dumps(dictionary,indent=2)+'\n',encoding='utf-8')
    (out/'README.md').write_text('''# Drive data for Isaac Sim identification

Use samples.csv: seconds, radians, rad/s, rad/s², temperaturesK. Empty cells are missing/invalid.
Start with sample_valid=true. active distinguishes permitted control from zero-current idle/coast.
All time is node-local. Source sensor ages and1ms timestamp resolution are explicit in metadata.
Angles of motor rotors are wrapped; steering angle is continuous. Wheel speed is derived from the two motors.
Current command in A is a nominal C620 mapping. Feedback remains raw. No measured torqueNm is invented.
Actual wheel position, load inertia, motorKt and bus voltage are not supplied.
If both inertia and motorKt are unknown, the logs alone do not identify each uniquely; use CAD/inertia or a calibrated actuator parameter.

control_core contains the exact portable controller from this release when available. Its inputs use deg/rpm,
so convert once at the SI boundary. Run core at1ms; observations are at5ms. Do not couple physics to renderFPS.
Map logical steer/wheel/motor1/motor2 to your model joint names; model-specific joint names are not guessed.

Legacy datasets have50Hz held currents and no native reference trace; they are labelled separately.
Do not blend pre-repair and post-repair episodes without retaining the condition tag.
See metadata.json for source references, assumptions, firmware/config hashes and quality.
''',encoding='utf-8')
    export_tools=out/'export_tools';export_tools.mkdir()
    for name in ('drive_dataset.py','export-drive-dataset.py','test-drive-closed.py'):
        shutil.copyfile(Path(__file__).parent/name,export_tools/name)
    manifest={p.relative_to(out).as_posix():dict(sha256=sha(p),bytes=p.stat().st_size) for p in out.rglob('*') if p.is_file()}
    (out/'manifest.json').write_text(json.dumps(dict(schema='drive-dataset-manifest/1',files=manifest),indent=2)+'\n')
    return metadata
