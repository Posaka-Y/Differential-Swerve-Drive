"""Explicit contactor commissioning; no drive commands, MCU enforces deadline."""
import argparse
import json
import time
from pathlib import Path
from teensy_monitor import MonitorClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--seconds', type=float, default=20)
    parser.add_argument('--subscription-after', type=int)
    args = parser.parse_args()
    if not 1 <= args.seconds <= 300:
        parser.error('seconds must be 1..300')
    client = MonitorClient(args.port, args.output, allow_coil_bench=True)
    result, observed = {}, []
    try:
        hello = client.call('hello')
        assert hello.get('purpose') == 'coil_only_bench' and hello.get('coil_bench_capable')
        assert not hello['motion_capable'] and hello['selftest'] == 0 and hello['motor_en'] == 0
        result['hello'] = hello
        if args.subscription_after is not None:
            result['reset'] = client.call('monitor_reset', subscription_after=args.subscription_after)
        for _ in range(4):
            client.call('coil_heartbeat')
            client.poll(.03)
        health = client.latest[('central_state', None)]
        assert health['estop_n'] == 0 and not health['coil_used'], 'Loop open or attempt already consumed'
        result['arm'] = client.call('coil_arm')
        print(json.dumps({'arm': result['arm']}), flush=True)
        assert result['arm']['motor_en'] == 1, 'Contactor enable rejected'
        start, report_at = time.monotonic(), 0
        while time.monotonic() - start < args.seconds:
            client.call('coil_heartbeat')
            client.poll(.025)
            health = client.latest.get(('central_state', None))
            if health:
                observed.append(dict(health))
                if time.monotonic() - report_at >= 10:
                    report_at = time.monotonic()
                    print(json.dumps({k:health.get(k) for k in ('ms','motor_en','estop_n','coil_reason','led_active_display','coil_fault_bits')}), flush=True)
    except KeyboardInterrupt:
        result['host_interrupted'] = True
    finally:
        try:
            result['stop'] = client.call('coil_stop')
            client.poll(.2)
            result['final'] = client.latest.get(('central_state', None))
        finally:
            result['health'] = observed
            result['enabled_seen'] = any(x['motor_en'] for x in observed)
            result['estop_trip_seen'] = any(x['coil_reason'] == 1 and x['motor_en'] == 0 for x in observed)
            client.close()
            args.output.with_suffix('.summary.json').write_text(json.dumps(result, indent=2)+'\n')
            print(json.dumps({k:v for k,v in result.items() if k != 'health'}), flush=True)


if __name__ == '__main__':
    main()
