#!/usr/bin/env bash
# Write central_v3_g474.bin to the central G474 over USB DFU (mini PC only).
# usage: flash_central_dfu.sh <port> <central_v3_g474.bin> <new work directory outside Git> [--yes]
#   <port>  current CDC port of the central, e.g. /dev/serial/by-id/usb-cafe_Central_V2_CAN_FD_Monitor-if00
# Preconditions (confirm on site before running): motor power isolated, coil released
# (`motor_en=0`), no bridge or runner holding the port. Both entry paths refuse while the coil is on.
# Steps: enter ROM DFU (V2 `reboot-dfu`, or V3 1200 bps touch) -> back up all 512 KiB ->
# write the image at 0x08000000 -> read back all 512 KiB and compare -> leave DFU.
# The backup (before.bin) restores the previous firmware with: dfu-util -a 0 -d 0483:df11 -s 0x08000000 -D before.bin
set -euo pipefail
port=${1:?port} image=$(realpath "${2:?image}") work=${3:?work directory}
[[ ${4:-} == --yes ]] || { echo "Confirm power isolation on site, then rerun with --yes" >&2; exit 2; }
[[ -e $work ]] && { echo "refusing existing $work" >&2; exit 2; }
command -v dfu-util >/dev/null || { echo "install dfu-util" >&2; exit 2; }
mkdir -p "$work"
work=$(realpath "$work")
exec > >(tee "$work/flash.log") 2>&1
size=$(stat -c %s "$image")
(( size > 0 && size <= 0x7F000 )) || { echo "image size $size outside the application area" >&2; exit 1; }
sha256sum "$image" | tee "$work/image.sha256"
# The G474 programs 64-bit double words; pad with erased bytes so the ROM loader
# does not fill the last word with stale buffer contents.
python3 -c 'import sys; d=open(sys.argv[1],"rb").read(); open(sys.argv[2],"wb").write(d+b"\xff"*(-len(d)%8))' \
    "$image" "$work/program.bin"
image=$work/program.bin
size=$(stat -c %s "$image")
dfu() { dfu-util -a 0 -d 0483:df11 "$@"; }
in_dfu() { dfu-util -l 2>/dev/null | grep -q '0483:df11'; }

if ! in_dfu; then
    model=$(udevadm info --query=property --name="$port" | sed -n 's/^ID_MODEL=//p')
    echo "entering DFU from $model"
    python3 - "$port" "$model" <<'EOF'
import sys, time, serial
port, model = sys.argv[1:]
if "Central_V2" in model:
    with serial.Serial(port, 115200, timeout=1, exclusive=True) as s:
        s.write(b"reboot-dfu\n")
        s.flush()
        time.sleep(0.5)
        try:
            reply = s.read(200)
        except serial.SerialException:
            reply = b""  # it already reset into the ROM loader
        if reply:
            sys.exit(f"V2 refused reboot-dfu (coil on?): {reply!r}")
else:
    try:
        serial.Serial(port, 1200, exclusive=True).close()  # V3 dfu touch
    except serial.SerialException:
        pass  # the device may drop off the bus while closing
EOF
    for _ in $(seq 50); do in_dfu && break; sleep 0.2; done
    in_dfu || { echo "no DFU device: coil on, or the firmware has no USB DFU entry" >&2; exit 1; }
fi
dfu-util -l | grep '0483:df11' | tee "$work/dfu-target.txt"

dfu -s 0x08000000:524288 -U "$work/before.bin" >"$work/backup.log"
python3 - "$work/before.bin" <<'EOF'
import sys
b = open(sys.argv[1], "rb").read()
assert len(b) == 512 * 1024, len(b)
journal = b[0x7F000:0x7F800]
used = sum(journal[i:i + 16] != b"\xff" * 16 for i in range(0, 2048, 16))
print(f"boot journal records used: {used}/128")
if used >= 127:
    sys.exit("boot journal at 0x0807F000 is full; central V3 would not start. Erase that page first.")
EOF
sha256sum "$work/before.bin" | tee "$work/before.sha256"

dfu -s 0x08000000 -D "$image" >"$work/program.log"
dfu -s 0x08000000:524288 -U "$work/after.bin" >"$work/readback.log"
python3 - "$image" "$work/before.bin" "$work/after.bin" <<'EOF'
import sys
image, before, after = (open(p, "rb").read() for p in sys.argv[1:])
end = (len(image) + 2047) // 2048 * 2048  # DfuSe erases whole 2 KiB pages
ok = after[:len(image)] == image and after[len(image):end] == b"\xff" * (end - len(image)) and after[end:] == before[end:]
print("readback", "matches image and untouched remainder" if ok else "MISMATCH")
sys.exit(0 if ok else 1)
EOF
dfu -s 0x08000000:leave >"$work/leave.log" 2>&1 || true  # the device leaves before answering
echo "done: $work"
