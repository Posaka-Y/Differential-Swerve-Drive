"""Decode legacy tick layouts and index FR01 block heads. No device access."""
import csv
import struct

from tools.link import dsd_link as link


def command(kind, data):
    full = kind == link.TRACE_TICK
    base, stride = (56, 48) if full else (32, 32)
    if len(data) != base + stride*3:
        raise ValueError("invalid central trace length")
    us, epoch, seq = struct.unpack_from("<QQI", data)
    staged, committed, permitted, mask = data[base-4:base]
    if not committed or not permitted:
        return None
    if staged != 7 or not seq:
        raise ValueError("partial command reported as committed")
    wheels = []
    for i in range(3):
        offset = base + stride*i
        ref = struct.unpack_from("<5i", data, offset)
        applied = struct.unpack_from("<I", data, offset + (24 if full else 20))[0]
        wheels.append((*ref, applied))
    return us, epoch, seq, mask, wheels


def unwrap(previous, low):
    # Only consecutive block heads from an intact stream, not every motor row.
    if previous is None:
        return low
    delta = (low-previous) & 0xffff
    if delta >= 0x8000:
        raise ValueError("reversed or ambiguous applied sequence")
    return previous + delta


class Trace:
    def __init__(self):
        self.tx = []
        self.commands = {}
        self.epoch = None
        self.events = []
        self.bursts = []
        self.errors = 0
        self.ticks = []
        self.boot = None
        self.diag = [0]*3
        self.missed = [0]*3

    def accept(self, kind, data):
        if kind == link.HELLO:
            role, _, _, boot, _ = link.LAYOUT[link.HELLO].unpack(data)
            if role == 1:
                if self.boot is not None and self.boot != boot:
                    raise ValueError("split logs by central boot")
                self.boot = boot
        if kind == link.TRACE_TX:
            self.tx.append(link.LAYOUT[kind].unpack(data))
        elif kind in (link.TRACE_TICK, link.TRACE_SHORT):
            row = command(kind, data)
            full = kind == link.TRACE_TICK
            base = 56 if full else 32
            dt, work, drops = struct.unpack_from("<III" if full else "<HHI",data,20)
            self.ticks.append((kind,*struct.unpack_from("<QQI",data),dt,work,drops,*data[base-4:base]))
            if row:
                us, epoch, seq, mask, wheels = row
                if self.epoch is None:
                    self.epoch = epoch
                if self.epoch != epoch or seq in self.commands:
                    raise ValueError("mixed epoch or duplicate command")
                self.commands[seq] = (us, mask, wheels)
        elif kind == link.TRACE_CAN:
            us, ident, n = struct.unpack_from("<QHB", data)
            if n != len(data)-11:
                raise ValueError("bad trace CAN size")
            if 0x5a1 <= ident <= 0x5a3 and n == 64:
                i = ident - 0x5a1
                self.diag[i] += 1
                self.missed[i] = max(self.missed[i], struct.unpack_from("<H", data, 69)[0])
                if data[72] & 128:
                    ms, applied = struct.unpack_from("<II", data, 11)
                    self.events.append((us, i+1, ms, applied))
                if data[72] & 48:
                    self.errors += 1
            if 0x5b1 <= ident <= 0x5b3 and n == 48:
                ms, low, valid = struct.unpack_from("<IHH", data, 11)
                for j in range(5):
                    self.bursts.append((ident-0x5b0, (ms+j)&0xffffffff, low, j,
                                        int(j==0 and bool(valid&0x8000)), (valid>>(10+j))&1,
                                        (valid>>(2*j))&1, (valid>>(2*j+1))&1,
                                        *struct.unpack_from("<4h", data, 19+8*j)))

    def export(self, folder, streams, binding):
        if binding and self.boot is not None and binding[0] != self.boot:
            raise ValueError("central boot differs from capture")
        if binding and self.epoch is not None and binding[1] != self.epoch:
            raise ValueError("command epoch differs from capture")
        if self.tx:
            with (folder/"can3_tx.csv").open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(("us command elapsed_us gap_us peak_us id reason frame count slot "
                            "TXBRP TXBTO TXBCF TXFQS PSR ECR TXBAR").split())
                w.writerows(self.tx)
        missing = max(self.commands, default=0) - len(self.commands)
        matches = [0]*3
        with (folder/"applied.csv").open("w", newline="") as f:
            w = csv.writer(f)
            w.writerow("unit drive_ms sequence central_us mask steer_mdeg rate_mdeg_s accel_mdeg_s2 rpm_milli rpm_milli_s state_applied".split())
            if self.commands:
                for i, stream in enumerate(streams):
                    previous = None
                    for ms, low, index, *_ in stream.rows:
                        if index:
                            continue
                        seq = unwrap(previous, low)
                        previous = seq
                        if seq not in self.commands:
                            self.errors += 1
                            continue
                        us, mask, wheels = self.commands[seq]
                        w.writerow((i+1, ms, seq, us, mask, *wheels[i]))
                        matches[i] += 1
        for name, columns, rows in (
            ("central_ticks", "type us epoch sequence period_us work_us drops staged committed permitted mask", self.ticks),
            ("rpm_events", "central_us unit drive_ms applied", self.events),
            ("burst", "unit drive_ms applied16 index trigger sent fresh1 fresh2 cmd1 cmd2 feedback1 feedback2", self.bursts),
        ):
            with (folder/(name+".csv")).open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(columns.split())
                w.writerows(rows)
        return dict(tick_drops=max((row[6] for row in self.ticks),default=0), commands=len(self.commands), missing=missing, matched=matches,
                    errors=self.errors, rpm_events=len(self.events), diagnostics=self.diag,
                    diag_missed=self.missed, burst_rows=len(self.bursts))
