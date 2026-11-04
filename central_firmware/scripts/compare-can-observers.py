"""Compare a listen-only CANable against Teensy raw RX counters. No motion TX."""
from pathlib import Path
import argparse
import json
import struct
import sys
import threading
import time
import can

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "tools/usb"))
from teensy_monitor import MonitorClient


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--teensy", default="COM10")
    ap.add_argument("--canable", required=True)
    ap.add_argument("--seconds", type=float, default=15)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    if not 3 <= a.seconds <= 120:
        ap.error("seconds must be 3..120")
    a.output.mkdir(parents=True, exist_ok=True)
    timing = can.BitTimingFd.from_sample_point(f_clock=80000000,
        nom_bitrate=1000000, nom_sample_point=80,
        data_bitrate=2000000, data_sample_point=75)
    bus = can.Bus(interface="slcan", channel=a.canable, timing=timing,
                  sleep_after_open=0.1, timeout=0.005, listen_only=False)
    # Adapter configuration only. Never emit a CAN data frame from this sniffer.
    # This CANable firmware uses M1 + O for silent mode; standard SLCAN L is
    # unsupported. No bus.send() is used, including during initialization.
    bus.close();bus._write("A0");bus._write("M1");bus.open()
    stop = threading.Event()
    frames = {i: [] for i in (1, 2, 3)}
    errors = []
    counts = dict(other=0, error_frames=0, invalid=0)

    def sniff():
        try:
            with (a.output / "canable.jsonl").open("w", encoding="utf-8") as log:
                while not stop.is_set():
                    m = bus.recv(0.01)
                    if m is None:
                        continue
                    if m.is_error_frame:
                        counts["error_frames"] += 1
                        continue
                    uid = m.arbitration_id - 0x2b0
                    if uid not in frames:
                        counts["other"] += 1
                        continue
                    if m.is_extended_id or m.is_remote_frame or not m.is_fd or not m.bitrate_switch or len(m.data) != 64:
                        counts["invalid"] += 1
                        continue
                    boot = struct.unpack_from("<Q", m.data, 16)[0]
                    seq = struct.unpack_from("<I", m.data, 24)[0]
                    value = dict(host_s=time.monotonic(), unit_id=uid,
                                 boot=f"{boot:016x}", seq=seq, data_hex=bytes(m.data).hex())
                    frames[uid].append(value)
                    log.write(json.dumps(value) + "\n")
        except Exception as exc:
            errors.append(repr(exc))

    worker = threading.Thread(target=sniff, daemon=True)
    worker.start()
    client = None
    try:
        client = MonitorClient(a.teensy, a.output / "teensy.jsonl")
        hello = client.call("hello")
        assert hello["motion_capable"] is False
        assert client.call("monitor_reset")["code"] == "MONITOR_RESET"
        baseline = len(client.records)
        client.poll(a.seconds)
        observed = client.records[baseline:]
    finally:
        stop.set();worker.join(timeout=1)
        if client:
            client.close()
        bus.shutdown()
    assert not errors and not worker.is_alive(), errors
    results = []
    for uid in (1, 2, 3):
        snapshots = [x for x in observed if x.get("type") == "drive_state" and
                     x["unit_id"] == uid and x.get("rx_count", 0)]
        if len(snapshots) < 2:
            results.append(dict(unit_id=uid, status="no comparable Teensy snapshots"))
            continue
        first, last = snapshots[0], snapshots[-1]
        if first["boot"] != last["boot"]:
            results.append(dict(unit_id=uid, status="boot changed; segment separately"))
            continue
        low, high = first["rx_seq"], last["rx_seq"]
        seqs = {x["seq"] for x in frames[uid] if x["boot"] == last["boot"] and low < x["seq"] <= high}
        produced = high - low
        central = last["rx_count"] - first["rx_count"]
        results.append(dict(unit_id=uid, boot=last["boot"], first_seq=low, last_seq=high,
            produced=produced, teensy_received=central, canable_received=len(seqs),
            teensy_missing=produced-central, canable_missing=produced-len(seqs),
            max_teensy_rx_gap_ms=last["rx_gap_max_ms"],
            last_fresh=last["fresh"], captured_sniffer_states=len(frames[uid])))
    summary = dict(hello=hello, duration_s=a.seconds, counts=counts,
        sniffer_mode="CANable M1 silent/O; no CAN data TX", comparison=results)
    (a.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary))
    assert all(x.get("captured_sniffer_states", 0) for x in results), "CANable did not observe every drive node"


if __name__ == "__main__":
    main()
