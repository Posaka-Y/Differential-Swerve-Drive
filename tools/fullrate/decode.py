"""Reconstruct one trial from the original MCAP; no connection to hardware."""
import csv
import json
import struct
import sys
from pathlib import Path

from tools.current_size import records
from tools.fullrate.trace import Trace
from tools.usb_margin import Decoder, reads
from tools.log_competition.drive.board.check import inverse


class Stream:
    def __init__(self):
        self.pending=None
        self.end=None
        self.rows=[]
        self.blocks=self.splits=self.firsts=self.bad=self.gaps=0
        self.wire=0

    def accept(self, tail, data, rx):
        self.wire+=len(data)
        if self.end is not None:
            raise ValueError('data after trailer')
        if tail:
            if not self.pending or len(data)!=32 or self.pending[0][1:5]!=data[:4]:
                self.bad+=1
                return
            head,rx=self.pending
            self.pending=None
            data=head+data[4:]
            self.splits+=1
        else:
            if self.pending:
                self.bad+=1
                self.pending=None
            if len(data)==24:
                tag,*self.end=struct.unpack('<6I',data)
                if tag!=240:raise ValueError('trailer')
                return
            if len(data) not in (32,48,64):raise ValueError('DLC')
        code=data[0]
        rows=code-128 if 129<=code<=132 else 5
        n=code if rows==5 else 8+16*rows
        if not 24<=n<=88:raise ValueError('length')
        if n>63 and not tail:
            if len(data)!=64:raise ValueError('split header')
            self.pending=(data,rx)
            return
        if n+1>len(data) or any(data[n+1:]):raise ValueError('length/padding')
        raw=data[1:1+n]
        if rows==5:
            if n!=88 and (n<29 or 29+(sum((b&15)+(b>>4) for b in raw[25:29])+1)//2!=n):
                raise ValueError('residual length')
            raw=inverse(raw,1)
        ms,applied,flags=struct.unpack_from('<IHH',raw)
        self.firsts+=flags>>15
        if bool(flags&32768)!=bool(not self.blocks):self.bad+=1
        self.blocks+=1
        for k in range(rows):
            t=(ms+k)&0xffffffff
            if self.rows and (t-self.rows[-1][0])&0xffffffff!=1:self.gaps+=1
            values=struct.unpack_from('<6h2H',raw,8+k*16)
            self.rows.append((t,applied,k,rx,(flags>>(10+k))&1,(flags>>(2*k))&1,(flags>>(2*k+1))&1,*values))

    def result(self):
        a=self.rows
        ok=bool(a and self.firsts==1 and not self.pending and not self.gaps and not self.bad
                and self.end and self.end[:4]==[len(a),a[-1][0],0,0])
        return dict(continuous=ok,records=len(a),blocks=self.blocks,splits=self.splits,
                    first_ms=a[0][0] if a else None,end=self.end,gap_events=self.gaps,bad=self.bad,
                    wire_bytes=self.wire,not_enqueued=sum(1-r[4] for r in a),
                    no_fresh=[sum(1-r[j] for r in a) for j in (5,6)],
                    max_abs_rpm=[max((abs(r[j]) for r in a),default=None) for j in (11,12)])


def raw_batches(path):
    with path.open("rb") as f:
        while chunk := f.read(4096):
            yield None, chunk


def batches(folder):
    raw = folder/"fullrate.usb"
    if raw.exists():
        return raw_batches(raw)
    return reads(next((folder/"bag").glob("*.mcap")))


def analyze(folder):
    trace=Trace()
    streams=[Stream() for _ in range(3)]
    decoder=Decoder()
    status=[]
    links=[]
    capture = None
    if (folder/"fullrate.usb").exists():
        capture = json.loads((folder/"fullrate_capture.json").read_text())
    for _,raw in batches(folder):
        for p in decoder.feed(raw):
            for kind,d in records(p):
                trace.accept(kind,d)
                if kind==0x96:status.append(struct.unpack('<Q6I',d))
                if kind==0x8a:links.append(struct.unpack_from('<4I',d,8))
                if kind!=0x92:continue
                rx,ident,n=struct.unpack_from('<QHB',d)
                if ident>>4 in (0x5e,0x5f) and 1<=ident%16<=3:
                    if n!=len(d)-11:raise ValueError('CAN length')
                    streams[ident%16-1].accept(ident>=0x5f0,d[11:],rx)
    alignment=trace.export(folder, streams, capture and capture["binding"])
    with (folder/"usb_fifo.csv").open("w",newline="") as f:
        w=csv.writer(f)
        w.writerow("central_us queued_bytes peak_bytes dropped retries usb_failures reserved".split())
        w.writerows(status)
    info=dict(alignment=alignment,capture=capture,decoder_errors=decoder.drops,first_status=status[:1],last_status=status[-1:],
              links=links[:1]+links[-1:],units=[s.result() for s in streams])
    for unit,s in enumerate(streams,1):
        with (folder/f'motor_{unit}.csv').open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow('drive_ms block_applied16 index block_rx_us cmd_enqueued fresh1 fresh2 cmd1 cmd2 feedback1 feedback2 rpm1 rpm2 angle1 angle2'.split())
            w.writerows(s.rows)
    (folder/'fullrate.json').write_text(json.dumps(info,indent=2)+'\n')
    print(json.dumps(info,indent=2))
    if capture is not None and (capture["error"] or capture["dropped_batches"] or not capture["binding"]):
        return False
    if decoder.drops or decoder.buf or alignment["errors"] or alignment["missing"]:
        return False
    if capture and capture.get("central_tag") not in (None, "23bc4eee") and (not status or alignment["tick_drops"]):
        return False
    if status and (any(q[3] for q in status) or not alignment["commands"]):
        return False
    if (capture and capture.get("mode")=="burst") or (not capture and trace.bursts):
        return all(any(r[0]==i and r[4] for r in trace.bursts) for i in range(1,4))
    return all(s.result()['continuous'] for s in streams)


if __name__=='__main__':
    folder = Path(sys.argv[1])
    ok = analyze(folder)
    # Postflight only. Keep the existing machine-readable stdout and decoder status.
    if (folder / "result.json").is_file():
        try:
            from tools.trial_diagnostics.report import analyze as diagnose, summarize
            print(summarize(diagnose(folder)), file=sys.stderr)
        except Exception as exc:  # noqa: BLE001 - optional report must not change decode status
            print(f"診断レポート未生成  {exc}", file=sys.stderr)
    sys.exit(0 if ok else 1)
