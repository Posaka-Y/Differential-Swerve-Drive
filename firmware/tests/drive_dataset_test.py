"""Dataset semantic regression: wire fixture, missing values, clocks, units, gaps."""
from pathlib import Path
import csv,json,math,struct,sys,uuid
import importlib.util
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from drive_dataset import IDENT,export_episode

root=Path(__file__).resolve().parents[1]/'build'/'dataset-tests'/uuid.uuid4().hex
root.mkdir(parents=True)
fixture=bytes.fromhex('0807060504030201 40302010 d2040000 70a0feff 00000080 e8030000 20a10700 00000080 40ed 0080 60f0 a00f 0080 f401 ff1f ffff ff0f 1dff 017f02ff 206cfbff')
assert len(fixture)==IDENT.size==64
values=IDENT.unpack(fixture)
assert values[3]==-90000 and values[8]==-4800 and values[10]==-4000 and values[23]==-300000
log=root/'fixture.jsonl';packets=[]
for seq,t in zip((16,17,19),(4294966000,3704,8704)):
    d=bytearray(fixture);struct.pack_into('<II',d,8,seq,t)
    packets.append(json.dumps(dict(t=0,id='0x2f1',hex=d.hex())))
log.write_text('\n'.join(packets)+'\n')
m=export_episode(log,root/'dataset')
assert m['source_mode']=='native_ident200Hz' and m['rows']==3
assert m['quality']['sequence_gaps']==1 and m['quality']['invalid_measurement_rows']==3
assert m['quality']['min_dt_s']==m['quality']['max_dt_s']==.005
rows=list(csv.DictReader((root/'dataset/samples.csv').open()))
assert [float(r['time_s']) for r in rows]==[0,.005,.01]
assert rows[0]['steer_angle_rad']==rows[0]['motor2_velocity_rad_s']==''
assert float(rows[0]['motor1_current_command_A_nominal'])==-4.8828125
assert float(rows[0]['motor1_temperature_K'])==302.15
assert abs(float(rows[0]['motor1_rotor_angle_wrapped_rad'])-2*math.pi*8191/8192)<1e-9
assert rows[0]['motor1_rotor_raw_count']=='8191' and rows[0]['motor2_rotor_raw_count']==''
assert m['capture_status']=='interrupted_or_unverified'
spec=importlib.util.spec_from_file_location('capture',Path(__file__).resolve().parents[1]/'scripts/test-drive-closed.py')
capture=importlib.util.module_from_spec(spec);spec.loader.exec_module(capture)
assert not capture.before_node_deadline(90000000,0,90000)
assert capture.before_node_deadline(89989000,0,90000)
assert not capture.before_node_deadline(89990000,0,90000)
assert not capture.before_node_deadline((0xffffff00+90000000)&0xffffffff,0xffffff00,90000)
print('PASS:64byte fixture, invalid/units, uint32 clock wrap, sequence gap, no false completion')
print('PASS:node deadline independent of host clock, edge tolerance and uint32 wrap')
