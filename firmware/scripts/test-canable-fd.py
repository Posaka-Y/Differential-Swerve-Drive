"""CANable FD smoke test against output-disabled unit_fd_diag_g474.

Only diagnostic echo ID0x6E4 is sent. No actuator commands.
"""
import argparse,json,struct,time
import can
import serial

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--port',required=True);ap.add_argument('--count',type=int,default=10);a=ap.parse_args()
    if not 1<=a.count<=20:ap.error('count must be 1..20')
    with serial.Serial(a.port,115200,timeout=.1) as port:
        port.reset_input_buffer();port.write(b'C\rV\r');port.flush();version=port.read(512).decode('ascii',errors='replace')
    assert 'b158aa7' in version,repr(version)
    print(json.dumps({'firmware':version.strip(),'nominal':1000000,'data':2000000,'BRS':True}),flush=True)
    timing=can.BitTimingFd.from_sample_point(f_clock=80000000,nom_bitrate=1000000,nom_sample_point=80,data_bitrate=2000000,data_sample_point=75)
    bus=can.Bus(interface='slcan',channel=a.port,timing=timing,sleep_after_open=.1,timeout=.01)
    sent=matched=0;failures=[];heartbeats=0
    try:
        bus.close();bus._write('A0');bus._write('M0');bus.open()
        until=time.monotonic()+.1
        while time.monotonic()<until:bus.recv(.01)
        for length in (8,12,16,20,24,32,48,64):
            successes=0
            for repeat in range(a.count):
                seq=sent+1;payload=struct.pack('<I',seq)+bytes((i+length+repeat)&255 for i in range(length-4))
                bus.send(can.Message(arbitration_id=0x6e4,is_extended_id=False,is_fd=True,bitrate_switch=True,data=payload));sent+=1
                deadline=time.monotonic()+.5;ok=False
                while time.monotonic()<deadline:
                    message=bus.recv(.02)
                    if message is None:continue
                    if message.arbitration_id==0x6e6:heartbeats+=1;continue
                    if message.arbitration_id==0x6e5 and bytes(message.data)==payload and message.dlc==length and message.is_fd and message.bitrate_switch and not message.is_extended_id:
                        ok=True;matched+=1;successes+=1;break
                if not ok:failures.append({'seq':seq,'length':length})
            print(json.dumps({'length':length,'matched':successes,'sent':a.count}),flush=True)
            if successes==0:break
    finally:bus.shutdown()
    print(json.dumps({'sent':sent,'matched':matched,'failures':failures,'heartbeats':heartbeats}),flush=True)
    assert sent==8*a.count and matched==sent,'FD/BRS echo failed'
if __name__=='__main__':main()
