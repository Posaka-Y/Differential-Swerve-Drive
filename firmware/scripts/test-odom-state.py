"""Read-only ODOM acquisition. Sends only finite telemetry subscription requests."""
import argparse,json,struct,time,zlib
from collections import Counter
from pathlib import Path
import can,libusb_package
from usb.backend import libusb1
from gs_usb.gs_usb import GsUsb
from gs_usb.gs_usb_frame import GsUsbFrame,GS_USB_NONE_ECHO_ID
from gs_usb.constants import GS_CAN_MODE_ONE_SHOT

SIZES={0x304:(1,32),0x314:(2,32),0x324:(3,16),0x344:(5,24),0x354:(6,24)}
def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--serial',required=True);ap.add_argument('--seconds',type=float,default=10);ap.add_argument('--output',required=True);a=ap.parse_args()
    if not 1<=a.seconds<=600:ap.error('seconds must be 1..600')
    assert libusb1.get_backend(find_library=libusb_package.find_library)
    devices=[d for d in GsUsb.scan() if d.gs_usb.serial_number==a.serial];assert len(devices)==1
    dev=devices[0];timing=can.BitTiming.from_sample_point(f_clock=dev.device_capability.fclk_can,bitrate=1000000,sample_point=75)
    dev.set_timing(1,timing.tseg1-1,timing.tseg2,timing.sjw,timing.brp)
    pending={};lastseq={};counts=Counter();latest={};errors=Counter();ident=None;boot=None;hostseq=0;poses=[];first={};seq_gaps=Counter()
    output=Path(a.output);output.parent.mkdir(parents=True,exist_ok=True)
    started=time.monotonic();next_request=started
    try:
        dev.start(flags=GS_CAN_MODE_ONE_SHOT)
        # An interrupted reader can leave old frames in USB buffers. Drain while
        # making no requests, longer than the node's 500ms subscription lease.
        drain_until=time.monotonic()+.65
        while time.monotonic()<drain_until:
            dev.read(GsUsbFrame(),timeout_ms=5)
        started=time.monotonic();next_request=started
        with output.open('w',encoding='utf-8') as log:
            while time.monotonic()-started<a.seconds:
                now=time.monotonic()
                if now>=next_request:
                    hostseq+=1;dev.send(GsUsbFrame(can_id=0x6b4,data=list(b'OD2\x01'+struct.pack('<I',hostseq))));next_request=now+.1
                rx=GsUsbFrame()
                if not dev.read(rx,timeout_ms=5):continue
                if rx.echo_id!=GS_USB_NONE_ECHO_ID:continue
                if rx.is_error_frame:errors['can_error']+=1;continue
                if rx.is_extended_id or rx.is_remote_frame or rx.can_dlc!=8:continue
                rid=rx.arbitration_id;d=bytes(rx.data[:8])
                if rid==0x6c4:ident=d.hex();continue
                if rid not in SIZES:continue
                tag,index=struct.unpack_from('<HB',d);kind,n=SIZES[rid];total=n+36;fragments=(total+4)//5
                if index==0:pending[rid]=(tag,0,bytearray(),now)
                if rid not in pending:continue
                oldtag,nextindex,b,t0=pending[rid]
                if now-t0>=.020 or tag!=oldtag or index!=nextindex:
                    errors['assembly']+=1;pending.pop(rid,None);continue
                b.extend(d[3:]);pending[rid]=(tag,index+1,b,t0)
                if index+1<fragments:continue
                pending.pop(rid,None)
                if any(b[total:]) or zlib.crc32(b[:total-4])!=struct.unpack_from('<I',b,total-4)[0]:errors['crc_padding']+=1;continue
                major,k,length,nodeboot,seq,capture,epoch,config=struct.unpack_from('<BBHQIQII',b)
                if major!=2 or k!=kind or length!=n or (seq&65535)!=tag or not nodeboot:errors['header']+=1;continue
                if boot is None:boot=nodeboot
                if nodeboot!=boot:errors['boot_changed']+=1;continue
                if rid in lastseq:
                    if seq<=lastseq[rid]:errors['sequence']+=1;continue
                    seq_gaps[rid]+=seq-lastseq[rid]-1
                lastseq[rid]=seq;payload=b[32:32+n]
                if kind==1:
                    x,y,yaw,vx,vy,w,flags,valid=struct.unpack('<iiiiiiII',payload)
                    value={'x_mm':x/10,'y_mm':y/10,'yaw_deg':yaw/1000,'vx_mm_s':vx,'vy_mm_s':vy,'yaw_deg_s':w/1000,'flags':flags,'validity':valid};poses.append((x/10,y/10,yaw/1000))
                elif kind==2:
                    values=struct.unpack('<iiiiiihHI',payload);value={'gyro_urad_s':values[:3],'accel_um_s2':values[3:6],'temperature_c':values[6]/100,'frame':values[7],'validity':values[8]}
                elif kind==3:
                    status,error,mv,temp,dropped=struct.unpack('<IIHhI',payload);value={'status':status,'errors':error,'voltage_mv':None if mv==65535 else mv,'temperature_c':None if temp==-32768 else temp/100,'dropped':dropped}
                elif kind==5:value={'counts_J4_J5_J6':struct.unpack('<qqq',payload)}
                else:
                    flags,dt,rejected,residual,bias,stationary=struct.unpack('<IIIiiI',payload);value={'flags':flags,'max_dt_us':dt,'rejected':rejected,'yaw_residual_urad_s':residual,'gyro_bias_urad_s':bias,'stationary_samples':stationary}
                counts[hex(rid)]+=1;latest[hex(rid)]=value;first.setdefault(hex(rid),value)
                log.write(json.dumps({'id':hex(rid),'boot':nodeboot,'sequence':seq,'capture_us':capture,'frame_epoch':epoch,'config_revision':config,'value':value})+'\n')
    finally:dev.stop()
    summary={'duration_s':time.monotonic()-started,'boot':boot,'ident':ident,'samples':dict(counts),'decode_errors':dict(errors),'sequence_gaps':{hex(k):v for k,v in seq_gaps.items()},'first':first,'latest':latest}
    if poses:summary['observed_pose_range']={name:[min(p[i] for p in poses),max(p[i] for p in poses)] for i,name in enumerate(('x_mm','y_mm','yaw_deg'))}
    Path(str(output)+'.summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2))
    assert counts['0x304']>a.seconds*70 and counts['0x324']>0 and counts['0x354']>0 and ident and not errors, 'Acquisition/transport validation failed'
    assert latest['0x304']['validity']==63 and latest['0x354']['rejected']==0,'Estimator reports invalid input; inspect logs'
if __name__=='__main__':main()
