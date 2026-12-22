#!/usr/bin/env bash
# Write the central G474 over USB DFU (mini PC only).
#
# usage: flash_central_dfu.sh <port> <image.bin> <new work dir outside Git> --yes
#        flash_central_dfu.sh --restore <port> <before.bin> <new work dir> --yes
#        flash_central_dfu.sh --recover <usb path, e.g. 1-1.3> <image.bin> <new work dir> --yes
#   Write and recover need DSD_EXPECT_SHA256=<release build_id> (firmware/releases/*/manifest.json).
#   Restore needs the backup's own work directory (dfu-target.txt identifies the board).
#   <port>     current CDC port of the central (/dev/dsd-central or /dev/serial/by-id/...)
#   --restore  write back a full-flash backup, application area only (boot journal kept)
#   --recover  board already sitting in ROM DFU at that USB path (no CDC to start from)
#
# Preconditions (confirm on site before running): motor power isolated, coil released
# (`motor_en=0`), no bridge or runner holding the port. Both entry paths refuse while the coil is on.
# Steps: resolve the board's USB path -> enter ROM DFU (V2 `reboot-dfu` or V3 1200 bps touch) ->
# use only the DFU device at that same path -> back up all 512 KiB -> check the boot journal ->
# write the application area -> read back all 512 KiB and compare -> leave DFU -> wait for the
# central CDC to re-enumerate at the same path.
# Both journal pages (from 0x0807E800) and the calibration page are never written: boot IDs must
# not be reused (docs/communication/OPERATION_AND_SIM_CONTRACT.md).
set -euo pipefail
mode=write
case ${1:-} in --restore|--recover) mode=${1#--}; shift ;; esac
target=${1:?port or usb path} source=$(realpath "${2:?image}") work=${3:?work directory}
[[ ${4:-} == --yes ]] || { echo "Confirm power isolation on site, then rerun with --yes" >&2; exit 2; }
[[ -e $work ]] && { echo "refusing existing $work" >&2; exit 2; }
command -v dfu-util >/dev/null || { echo "install dfu-util" >&2; exit 2; }
mkdir -p "$work"
work=$(realpath "$work")
exec > >(tee "$work/flash.log") 2>&1
APP_END=$((0x7E800))  # BOOT journal and CALIB pages follow

usb_path() {  # sysfs USB port path ("1-1.3") of a tty
    local dev
    dev=$(udevadm info --query=path --name="$1") || return 1
    sed -E 's#.*/([0-9]+-[0-9.]+)/[0-9]+-[0-9.]+:[0-9.]+/.*#\1#' <<<"$dev"
}
dfu_at() { dfu-util -l 2>/dev/null | grep '0483:df11' | grep -F "path=\"$1\"" | grep -q 'alt=0'; }
any_dfu() { dfu-util -l 2>/dev/null | grep -q '0483:df11'; }

# Image checks: released hash, sane vector table, USB-capable central build, application area
# only, padded to double words.
python3 - "$mode" "$source" "$work/program.bin" "$APP_END" "${DSD_EXPECT_SHA256:-}" <<'EOF'
import hashlib, struct, sys
mode, src, out, app_end, expect = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5]
d = open(src, "rb").read()
if mode == "restore":
    if len(d) != 512 * 1024:
        sys.exit("restore expects a 512 KiB full-flash backup")
    d = d[:app_end].rstrip(b"\xff")
else:
    if hashlib.sha256(d).hexdigest() != expect.lower():
        sys.exit("SHA-256 differs from DSD_EXPECT_SHA256 (take it from the release manifest)")
    if b"DSD Central V3" not in d:
        sys.exit("image lacks the USB descriptor 'DSD Central V3' (built without TinyUSB?)")
if not 8 <= len(d) <= app_end:
    sys.exit(f"image size {len(d)} outside the application area")
sp, reset = struct.unpack_from("<II", d)
if not (0x20000000 < sp <= 0x20018000 and sp % 4 == 0 and reset & 1 and
        0x08000000 <= reset - 1 < 0x08000000 + len(d)):
    sys.exit(f"implausible vector table: SP {sp:#x}, reset {reset:#x}")
# The G474 programs 64-bit double words; pad with erased bytes.
open(out, "wb").write(d + b"\xff" * (-len(d) % 8))
EOF
sha256sum "$source" "$work/program.bin" | tee "$work/image.sha256"
image=$work/program.bin

if [[ $mode == recover ]]; then
    path=$target
    dfu_at "$path" || { echo "no ROM DFU device at USB path $path" >&2; exit 1; }
    [[ $(dfu-util -l 2>/dev/null | grep -F "path=\"$path\"" | grep -c '0483:df11.*alt=0') == 1 ]] ||
        { echo "need exactly one ROM DFU flash interface at $path" >&2; exit 1; }
else
    path=$(usb_path "$target") || { echo "cannot resolve $target" >&2; exit 1; }
    [[ $path =~ ^[0-9]+-[0-9.]+$ ]] || { echo "unexpected USB path '$path' for $target" >&2; exit 1; }
    # Never pick up some other board that already waits in DFU.
    any_dfu && { echo "another device is already in DFU; disconnect it or use --recover" >&2; exit 1; }
    model=$(udevadm info --query=property --name="$target" | sed -n 's/^ID_MODEL=//p')
    echo "entering DFU from $model at USB path $path"
    python3 - "$target" "$model" <<'EOF'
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
elif "DSD_Central_V3" in model:
    try:
        serial.Serial(port, 1200, exclusive=True).close()  # V3 dfu touch
    except serial.SerialException:
        pass  # the device may drop off the bus while closing
else:
    sys.exit(f"{port} is not a central ({model})")
EOF
    for _ in $(seq 50); do dfu_at "$path" && break; sleep 0.2; done
    dfu_at "$path" || { echo "no DFU device at $path: coil on, or no USB DFU entry" >&2; exit 1; }
fi
dfu() { dfu-util -a 0 -d 0483:df11 -p "$path" "$@"; }
dfu-util -l 2>/dev/null | grep '0483:df11' | grep -F "path=\"$path\"" | tee "$work/dfu-target.txt"
serial=$(grep -m1 -o 'serial="[^"]*"' "$work/dfu-target.txt")
grep -q '@Internal Flash   /0x08000000/256\*02Kg' "$work/dfu-target.txt" ||
    { echo "flash layout is not 256 x 2 KiB (DBANK=1 required by the boot journal)" >&2; exit 1; }
if [[ $mode == restore ]]; then
    origin=$(dirname "$source")/dfu-target.txt
    [[ -f $origin && $(grep -m1 -o 'serial="[^"]*"' "$origin") == "$serial" ]] ||
        { echo "backup $source was not taken from this board ($serial)" >&2; exit 1; }
fi

dfu -s 0x08000000:524288 -U "$work/before.bin" >"$work/backup.log"
python3 - "$work/before.bin" <<'EOF'
import sys
b = open(sys.argv[1], "rb").read()
assert len(b) == 512 * 1024, len(b)
# Match drive_can_boot_journal.c. Torn writes consume slots but cannot advance the ID.
import struct
highest = 0
for name, start in (("primary", 0x7F000), ("alternate", 0x7E800)):
    used = 0
    for i in range(128):
        record = b[start + 16*i:start + 16*(i+1)]
        if record == b"\xff" * 16:
            continue
        used = i + 1
        value, inverse = struct.unpack("<QQ", record)
        if value ^ inverse == 0xffffffffffffffff:
            highest = max(highest, value)
    print(f"{name}: free={128-used}/128")
print(f"boot journal: highest={highest}")
if highest == 0xffffffffffffffff:
    sys.exit("boot ID exhausted")
EOF
sha256sum "$work/before.bin" | tee "$work/before.sha256"

dfu -s 0x08000000 -D "$image" >"$work/program.log"
dfu -s 0x08000000:524288 -U "$work/after.bin" >"$work/readback.log"
python3 - "$image" "$work/before.bin" "$work/after.bin" <<'EOF'
import sys
image, before, after = (open(p, "rb").read() for p in sys.argv[1:])
end = (len(image) + 2047) // 2048 * 2048  # DfuSe erases whole 2 KiB pages
ok = after[:len(image)] == image and after[len(image):end] == b"\xff" * (end - len(image)) \
    and after[end:] == before[end:]
print("readback", "matches image and untouched remainder" if ok else "MISMATCH")
sys.exit(0 if ok else 1)
EOF
dfu -s 0x08000000:leave >"$work/leave.log" 2>&1 || true  # the device leaves before answering
for _ in $(seq 50); do
    for tty in /sys/bus/usb/devices/"$path":1.0/tty/tty*; do
        [[ -e $tty ]] && break 2
    done
    sleep 0.2
done
tty=$(ls /sys/bus/usb/devices/"$path":1.0/tty 2>/dev/null | head -1)
[[ -n $tty ]] || { echo "central did not re-enumerate as CDC at $path" >&2; exit 1; }
# sysfs can expose the tty before udev has populated ID_MODEL and the persistent alias.
model=
for _ in $(seq 30); do
    model=$(udevadm info --query=property --name="/dev/$tty" 2>/dev/null | sed -n 's/^ID_MODEL=//p') || model=
    [[ -n $model ]] && break
    sleep 0.1
done
[[ -n $model && $(usb_path "/dev/$tty") == "$path" ]] ||
    { echo "CDC identity is missing or the USB path changed" >&2; exit 1; }
echo "re-enumerated /dev/$tty: $model"
[[ $mode == restore || $model == DSD_Central_V3 ]] || { echo "unexpected model after flashing" >&2; exit 1; }
echo "done: $work (next: HELLO/constants check through the bridge)"
