"""Additional Central diagnostic fields shared by ROS and standalone readers."""
import math
import time
from collections import deque

from tools.constants.control_gains import GAINS, GAINS_HASH, YAW6, YAW6_HASH
from tools.link import dsd_link as link


class Telemetry:
    def __init__(self, transport):
        self.transport = transport
        self.raw = deque(maxlen=10)
        self.bus_off = self.reasons = None
        self.upper = None
        self.led = None
        self.control = None
        self.peers = None
        self.first_odom_fault = None
        self.first_tx_fault = None
        self.odom_link = None
        self.drive_link = None
        self.trace_status = None
        self.residual = None

    def synchronize(self, sync, tx, central_rx, central_tx, rx):
        sync.update(tx, central_rx, central_tx, rx)
        self.residual = sync.residuals[-1][1] if sync.residuals else None

    def observe(self, kind, us, *v):
        if kind == link.IMU_ODOM_RAW:
            self.raw.append((us, v[-1], all(map(math.isfinite, v[:-1]))))
        elif kind == link.UPPER_STATE:
            self.upper = v[-1]
        elif kind == link.DRIVE_STATE:
            self.bus_off = v[-1]
            self.reasons = v[15:18]
        elif kind == link.CONTROL_DIAG:
            self.control = us, *v
        elif kind == link.LED_DIAG:
            self.led = us, *v
        elif kind == link.PEER_DIAG:
            if self.peers and self.peers[1][3] != v[3]:
                # 0x88 has no boot field. Do not use the previous sender's
                # counters during a BOOT change, even while they look fresh.
                self.odom_link = None
            if self.first_tx_fault and self.first_tx_fault[1] != v[3]:
                self.first_tx_fault = None
            self.peers = us, v
        elif kind == link.ODOM_FAULT and self.first_odom_fault is None:
            self.first_odom_fault = (us, *v)
        elif kind == link.ODOM_LINK_DIAG:
            self.odom_link = (us, *v)
        elif kind == link.ODOM_TX_FAULT and v[0]:
            if not self.first_tx_fault or self.first_tx_fault[1] != v[0]:
                self.first_tx_fault = (us, *v)
        elif kind == link.TRACE_STATUS:
            self.trace_status = (us, *v)
        elif kind == link.DRIVE_LINK_DIAG:
            self.drive_link = (us, *v)

    def fields(self, us, sync, build=None):
        fields = dict(transport=self.transport, gains_status="unreported")
        if self.control and 0 <= us-self.control[0] < 1_500_000:
            _, tag, *values = self.control
            layout = link.LAYOUT[link.CONTROL_DIAG]
            profile = (YAW6_HASH, YAW6) if build in (0xd907aa09, 0x6c341bc2, 0x5d8efb4a, 0x7f64ec67, 0x9af64f34) else (GAINS_HASH, GAINS)
            expected = layout.unpack(layout.pack(0, profile[0], *profile[1].values()))
            match = (tag, *values) == expected[1:]
            fields.update(gains_status="match" if match else "mismatch", gains_hash=f"{tag:08x}")
            fields.update(zip(GAINS, values))
        if self.trace_status and 0 <= us-self.trace_status[0] < 250_000:
            fields.update(zip(("trace_queue_bytes", "trace_peak_bytes", "trace_drops",
                               "trace_retries", "trace_usb_failures"), self.trace_status[1:6]))
        if self.drive_link and 0 <= us - self.drive_link[0] < 250_000:
            at, losses, *items = self.drive_link
            fields.update(drive_link_age_ms=(us-at)//1000, can3_rx_loss_events=losses)
            for i in range(3):
                name = f"drive{i+1}"
                fields[name+"_sequence_gaps"] = items[i]
                fields[name+"_hello_age_us"] = items[3+i]
                fields[name+"_state_age_us"] = items[6+i]
                fields[name+"_mismatch"] = items[9+i]
        if self.odom_link and 0 <= us - self.odom_link[0] < 1_000_000:
            at, arbitration, errors, retries, drops, rx_losses = self.odom_link
            fields.update(odom_link_age_ms=(us-at)//1000, odom_tx_alst=arbitration,
                          odom_tx_errors=errors, odom_tx_retries=retries, odom_tx_drops=drops,
                          can1_rx_loss_events=rx_losses)
        if self.first_odom_fault:
            names = ("at_us", "gap_us", "yaw_age_us", "imu_age_us", "cause", "yaw_seq",
                     "wheel_seq", "yaw_flags", "quality")
            fields.update(("odom_fault_"+k, v) for k, v in zip(names, self.first_odom_fault))
        if self.first_tx_fault and (not self.peers or self.peers[1][3] == self.first_tx_fault[1]):
            at, boot, age, seq, detail, tsr, esr, tec, rec = self.first_tx_fault
            fields.update(odom_tx_fault_rx_us=at, odom_tx_fault_boot=boot,
                          odom_tx_fault_age_us=age, odom_tx_fault_seq=seq,
                          odom_tx_fault_id=0x300 + (detail & 3), odom_tx_fault_retries=(detail >> 2) & 3,
                          odom_tx_fault_reason=detail >> 4, odom_tx_fault_tsr=tsr,
                          odom_tx_fault_esr=esr, odom_tx_fault_tec=tec, odom_tx_fault_rec=rec)
        if self.peers is not None:
            at, values = self.peers
            mask = values[-1] if 0 <= us-at < 250_000 else 0
            fields["peer_mask"] = mask
            fields["peer_age_ms"] = (us-at)//1000
            for i, name in enumerate(("drive1", "drive2", "drive3", "odom")):
                fields[name+"_boot"] = values[i] if mask & (1 << i) else 0
                fields[name+"_tag"] = f"{values[4+i]:08x}" if mask & (1 << i) else "unknown"
        if self.upper is not None:
            fields["upper_guard_state"] = self.upper
        if self.bus_off is not None:
            fields.update({f"drive{i}_reason": r for i, r in enumerate(self.reasons, 1)})
            fields["bus_off"] = self.bus_off
        if self.led is not None:
            at, tag, session, seq, age, display, flags, rejects, requested = self.led
            current = 0 <= us - at < 500_000
            # Expire against the last CAN STATUS, including time spent without new USB LED_DIAG.
            age += (us - at) // 1000
            fresh = current and age < 500 and (flags & 9) == 9 and session != 0 and seq != 0
            fields.update(led_fresh=int(fresh), led_requested=requested if current else -1,
                          led_age_ms=age if fresh else -1,
                          led_theme=int(bool(flags & 16)) if fresh else -1,
                          led_display=display if fresh else -1, led_seq=seq if fresh else 0,
                          led_rejects=rejects if fresh else -1,
                          led_tag=f"{tag:08x}" if fresh and tag else "unknown")
        if sync and sync.samples and sync.residuals:
            rtt, t, _ = sync.samples[-1]
            fields["sync_rtt_us"] = round(rtt, 3)
            fields["sync_age_ms"] = int((time.monotonic_ns()/1000 - t)/1000)
            fields["sync_raw_us"] = self.residual
            fields["sync_us"] = sync.filtered_residual_us
        if self.raw:
            fields.update(raw_age_ms=(us-self.raw[-1][0])//1000,
                          quality=self.raw[-1][1],
                          raw_finite=int(all(row[2] for row in self.raw)))
            if len(self.raw) > 1:
                periods = [b[0]-a[0] for a, b in zip(self.raw, list(self.raw)[1:])]
                fields.update(min_us=min(periods), max_us=max(periods))
        return fields
