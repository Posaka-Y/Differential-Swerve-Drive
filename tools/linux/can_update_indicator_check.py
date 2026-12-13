#!/usr/bin/env python3
"""Exercise the common tape indicator over both buses using INFO only.

The running applications ignore INFO. This test sends no executable payload,
BOOT, WAVE, BEGN, DATA, DONE, RUN, trajectory or power-enable request.
"""
import argparse
import json
from pathlib import Path
import secrets
import time

from central_v2_rc import CentralV2Bus, reserve_subscription_counter
from drive_can_update import Maintenance, ROOT
from led_can_update import LedBus, LedUpdater
from odom_can_update import OdomBus, OdomUpdater


def test_indicator(node, updater, seconds=2.5):
    bus = updater.bus
    token = secrets.randbelow(0xffffffff) + 1
    phases = []
    active = 0
    observed_at = -1
    start = time.monotonic()
    send_at = start
    end = start + seconds
    while time.monotonic() < end + 2.5:
        now = time.monotonic()
        if now < end and now >= send_at:
            updater.send(node, b'INFO', token)
            send_at = now + .25
        updater.receive()
        if bus.status_at == observed_at:
            continue
        observed_at = bus.status_at
        s = bus.status
        if s.get('motor_en') != 0 or s.get('estop_n') != 0 or s.get('led_fresh') != 1:
            raise RuntimeError('lost motor-off, loop or LED freshness')
        display = s.get('led_display')
        if display not in (13, 15):
            raise RuntimeError(f'alert or unexpected LED display {display}')
        if not phases or phases[-1][0] != display:
            phases.append((display, round(now-start, 3)))
        if display == 13:
            active += 1
        elif active and now < end:
            raise RuntimeError(f'indicator dropped while active on node {node}')
        elif active >= 2 and now > end:
            return dict(node=node, phases=phases, update_reports=active, motor_en=0,
                        **updater.monitor_stats())
    raise TimeoutError(f'node {node}: expected fresh display 13 followed by 15, saw {phases}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--motor-power-off', action='store_true', required=True)
    parser.add_argument('--robot-root', type=Path, default=ROOT)
    parser.add_argument('--node', type=int, choices=(1,2,3,4,6), action='append')
    a = parser.parse_args()
    port, = Path('/dev/serial/by-id').glob('*Central_V2*')
    for node in a.node or [1,2,3,4,6]:
        if node <= 3:
            bus = CentralV2Bus(str(port), reserve_subscription_counter(a.robot_root)[0])
            updater = Maintenance(bus)
        elif node == 4:
            bus = OdomBus(port)
            updater = OdomUpdater(bus)
        else:
            bus = LedBus(port)
            updater = LedUpdater(bus)
        try:
            if node <= 3:
                end = time.monotonic() + 2
                while time.monotonic() < end and not bus.status:
                    bus.recv(.005)
                updater.check_power()
            if any(bus.status.get(k) != v for k,v in [('led_fresh',1), ('led_display',15),
                                                      ('motor_en',0), ('estop_n',0)]):
                raise RuntimeError('expected fresh power-off LED display and healthy loop')
            print(json.dumps(test_indicator(node, updater)), flush=True)
        finally:
            if node <= 3:
                bus.shutdown()
            else:
                bus.close()


if __name__ == '__main__':
    main()
