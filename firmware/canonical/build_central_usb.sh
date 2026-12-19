#!/usr/bin/env bash
# Build the flashable central_v3_g474 with USB CDC (TinyUSB), plus the other three apps.
# usage: firmware/canonical/build_central_usb.sh <deps> [--can-relay]
#   <deps> holds tinyusb (86ad6e56c1700e85f1c5678607a762cfe3aa2f47), cmsis-g4
#   (f4ee399953e3b5c437788526e93b10efa5fad4fa) and cmsis-core (CMSIS_5 2b7495b8535bdcb306dac29b9ded4cfb679d7e5c),
#   the same pins as the Central V2 monitor build.
# Output: firmware/build/canonical-arm/central_v3_g474.{bin,elf,map}. Building does not flash.
set -euo pipefail
cd "$(dirname "$0")"
deps=$(realpath "${1:?usage: build_central_usb.sh <deps with tinyusb, cmsis-g4, cmsis-core>}")
case "${2:-}" in
    "") dest=../build/canonical-arm ;;
    --can-relay) dest=../build/canonical-relay ;;
    *) echo "expected --can-relay or no second argument" >&2; exit 2 ;;
esac
for d in tinyusb/src/tusb.h cmsis-g4/Include/stm32g474xx.h cmsis-core/CMSIS/Core/Include/core_cm4.h; do
    [[ -f $deps/$d ]] || { echo "missing $deps/$d" >&2; exit 2; }
done
bin=${ARM_TOOLCHAIN_BIN:-}
if [[ -z $bin ]]; then
    bin=$(dirname "$(command -v arm-none-eabi-gcc || echo ../../tmp/arm-toolchain/usr/bin/arm-none-eabi-gcc)")
fi
bin=$(realpath "$bin")
out=$(realpath -m "$dest/tinyusb")
rm -rf "$out"
mkdir -p "$out"
usb=$deps/tinyusb/src
cfg=$(realpath tinyusb)
cflags=(-std=gnu11 -mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard -Os
        -ffunction-sections -fdata-sections -DSTM32G474xx
        -I"$cfg" -I"$usb" -I"$deps/cmsis-g4/Include" -I"$deps/cmsis-core/CMSIS/Core/Include")
if [[ -d "$bin/../include/newlib" ]]; then cflags+=(-isystem "$bin/../include/newlib"); fi
objs=()
for src in tusb.c common/tusb_fifo.c device/usbd.c device/usbd_control.c class/cdc/cdc_device.c \
           portable/st/stm32_fsdev/dcd_stm32_fsdev.c; do
    obj="$out/$(basename "$src" .c).o"
    "$bin/arm-none-eabi-gcc" "${cflags[@]}" -c "$usb/$src" -o "$obj"
    objs+=("$obj")
done
"$bin/arm-none-eabi-ar" rcs "$out/libtusb.a" "${objs[@]}"
ARM_TOOLCHAIN_BIN=$bin DSD_USE_TINYUSB=1 TINYUSB_INCLUDE=$usb TINYUSB_CONFIG_DIR=$cfg TINYUSB_LIB=$out/libtusb.a \
    bash ./build_all_arm.sh "${2:-}"
grep -q 'tud_task' "$dest/central_v3_g474.symbols" || { echo "USB not linked" >&2; exit 1; }
