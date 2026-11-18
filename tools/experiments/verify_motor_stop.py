import sys,json,math
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,'tools/experiments')
from robstride_swing import MotorLink,confirm_disabled
p=Path(sys.argv[1])
suffix=sys.argv[2] if len(sys.argv)>2 else ''
with (p/f'stop-readback{suffix}.jsonl').open('x') as log:
    bus=MotorLink(SimpleNamespace(port='COM13',baud=921600,motor_id=1),log)
    try:
        state=confirm_disabled(bus)
        current=bus.read(0x701A)
        position=bus.read(0x7019)
        gains={name:bus.read(index) for name,index in [('position_kp',0x701E),('velocity_kp',0x701F),('velocity_ki',0x7020)]}
    finally:bus.port.close()
origin=json.loads(Path('experiments/2026-11-19_swing/config/fixture-zero-02.json').read_text())
result={'disable':state,'current_a':current,'position_rad':position,'zero_error_deg':math.degrees(position-origin['position_rad']),'gains':gains}
(p/f'stop-readback{suffix}.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result,indent=2))
assert state['confirmed'] and abs(current)<.05
assert abs(gains['position_kp']-30)<1e-4 and abs(gains['velocity_kp']-5)<1e-4 and abs(gains['velocity_ki']-.02)<1e-4
