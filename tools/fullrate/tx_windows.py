"""Join CAN3 transmit events to central ticks, preserving sparse observations."""
from bisect import bisect_right
from collections import Counter
import struct

from tools.current_size import records
from tools.fullrate.usb_mcap import indexed
from tools.link import dsd_link as link

REASONS = ("peak", "deadline", "unsent", "enqueue", "estop", "bus-off",
           "late-complete", "next-tick")


def packets(folder):
    decoder = link.Decoder()
    for _, data in indexed(folder):
        for packet in decoder.feed(data):
            yield from records(packet)
    if decoder.drops:
        raise ValueError("USB decode drops")


def report(stream, binding):
    ticks, states, flags, events, power = {}, {}, {}, [], set()
    traffic = Counter()
    arrivals, retries = [], []
    loss_windows = []
    peak = None
    for kind, data in stream:
        if kind == link.HELLO:
            role, _, _, boot, _ = link.LAYOUT[kind].unpack(data)
            if role == 1 and boot != binding[0]:
                raise ValueError("central boot mismatch")
        elif kind in (link.TRACE_TICK, link.TRACE_SHORT):
            us, epoch, cmd = struct.unpack_from("<QQI", data)
            if epoch != binding[1]:
                raise ValueError("trace epoch mismatch")
            full = kind == link.TRACE_TICK
            dt, work = struct.unpack_from("<II" if full else "<HH", data, 20)
            loss = struct.unpack_from("<I", data, 32)[0] if full else None
            applied = [struct.unpack_from("<I", data, (80+48*i if full else 52+32*i))[0]
                       for i in range(3)]
            ticks[us] = cmd, applied, loss, dt, work
        elif kind == link.STATE_FAST:
            s = link.LAYOUT[kind].unpack(data)
            states[s[0]] = s[7:9]
        elif kind == link.DRIVE_STATE:
            d = link.LAYOUT[kind].unpack(data)
            flags[d[0]] = "/".join(f"{v:02x}" for v in d[13:16])
        elif kind == link.TRACE_POWER:
            power.add(struct.unpack_from("<Q", data)[0])
        elif kind == link.TRACE_STATUS:
            retries.append(link.LAYOUT[kind].unpack(data)[4])
        elif kind == link.TRACE_CAN:
            at, ident, n = struct.unpack_from("<QHB", data)
            arrivals.append(at)
            traffic[f"{ident:03x}/{n}"] += 1
        elif kind == link.TRACE_TX:
            row = link.LAYOUT[kind].unpack(data)
            peak = row[4]
            if row[6]:
                events.append(row)
    arrivals.sort()
    if not ticks:
        return ""
    times = sorted(ticks)
    ready = next((us for us in sorted(states) if states[us][0] == 2), None)
    origin = ready if ready is not None else times[0]
    centers = set()
    last = last_us = previous = None
    for i, us in enumerate(times):
        loss = ticks[us][2]
        if loss is not None:
            if last is not None and loss != last:
                centers.add(i)
                loss_windows.append((last_us, us))
            last, last_us = loss, us
        if us in states:
            state = states[us][0]
            if state in (4, 5) and previous != state:
                centers.add(i)
            previous = state
    details = {}
    for stamp, cmd, elapsed, gap, high, ident, why, index, count, slot, *regs in events:
        i = max(0, bisect_right(times, stamp)-1)
        centers.add(i)
        reason = REASONS[why] if why < len(REASONS) else str(why)
        details.setdefault(i, []).append(
            f"@{stamp} cmd={cmd} {reason} {index}/{count} id={ident:03x} "
            f"elapsed={elapsed} gap={gap} peak={high} slot={slot:x} "
            + "/".join(f"{v:08x}" for v in regs)
            + (f" pending=0x{slot & (regs[0] | regs[6]):x} bto=0x{slot & regs[1]:x}"
               f" bcf=0x{slot & regs[2]:x}" if slot.bit_count() > 1 else ""))

    def count(start, end):
        return bisect_right(arrivals, end)-bisect_right(arrivals, start)

    durations = [t[3] for t in ticks.values() if t[3]]
    output = [f"boot/epoch={binding} zero={'Ready' if ready is not None else 'first tick (Ready unknown)'} "
              f"us={origin} peak_us={peak} ticks={len(times)} max_work_us={max(t[4] for t in ticks.values())}",
              f"period_us={min(durations, default=None)}..{max(durations, default=None)} "
              f"power_at_window_start={sum(a in power for a, b in loss_windows)}/{len(loss_windows)} "
              f"trace_CAN_per_loss_window={[count(a, b) for a, b in loss_windows]} "
              f"trace_retries={retries[:1]}..{retries[-1:]}",
              f"CAN id/bytes counts {dict(sorted(traffic.items()))}",
              "ms cmd applied1/2/3 flags1/2/3 tx_losses period_us work_us state/reason power trace_CAN_to_next_tick "
              "event_us cmd reason frame id elapsed_us gap_us peak_us slot BRP/BTO/BCF/FQS/PSR/ECR/BAR"]
    selected = sorted({j for i in centers for j in range(max(0, i-6), min(len(times), i+5))})
    for i in selected:
        us = times[i]
        cmd, applied, loss, dt, work = ticks[us]
        state = "/".join(map(str, states[us])) if us in states else "-"
        output.append(f"{(us-origin)/1000:.3f} {cmd} {'/'.join(map(str, applied))} "
                      f"{flags.get(us, '-')} {loss if loss is not None else '-'} {dt} {work} "
                      f"{state} {int(us in power)} "
                      f"{count(us, times[i+1]) if i+1 < len(times) else '-'} "
                      + " | ".join(details.get(i, [])))
    return "\n".join(output)+"\n"
