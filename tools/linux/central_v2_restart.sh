#!/bin/bash
# Soft-restart Central V2 through USB DFU *without writing* (verifies idle and
# power OFF first). The operator-hold RC image allows one excitation per boot.
#   tools/linux/central_v2_restart.sh <log_dir>
# DFU_UTIL defaults to the dfu-util unpacked during Central V2 bring-up.
set -eu
run_dir=$1
dfu=${DFU_UTIL:-tmp/central-v2-dfu/pkg/usr/bin/dfu-util}
serial_number=${CENTRAL_V2_DFU_SERIAL:-383637573435}
python3 - <<'PY'
from pathlib import Path
import json, serial
port,=Path('/dev/serial/by-id').glob('*Central_V2*')
with serial.Serial(str(port),115200,timeout=.2,exclusive=True) as link:
    for _ in range(12):
        try: row=json.loads(link.readline())
        except ValueError: continue
        if row.get('monitor')==2 and row.get('port')=='idle':
            assert row['motor_en']==0
            print('Idle and power OFF verified', flush=True)
            break
    else:
        raise SystemExit('Idle state missing')
    link.write(b'reboot-dfu\n')
    link.flush()
PY
for n in $(seq 1 25); do lsusb -d 0483:df11 >/dev/null && break; sleep .2; done
# The leave request sometimes fails with LIBUSB_ERROR_BUSY right after enumeration; retry it
# (still no write: the address only selects where the bootloader jumps).
for attempt in 1 2 3; do
    sleep 1
    "$dfu" -d 0483:df11 -S "$serial_number" -a 0 -s 0x08000000:leave >> "$run_dir/restart-leave.log" 2>&1 || true
    for n in $(seq 1 30); do if lsusb -d cafe:4001 >/dev/null; then exit 0; fi; sleep .2; done
    lsusb -d 0483:df11 >/dev/null || break
done
echo "Central V2 did not come back" >&2
exit 1
