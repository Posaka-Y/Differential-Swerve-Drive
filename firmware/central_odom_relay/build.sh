#!/usr/bin/env bash
# Reproduce the deployed Central V2 source and apply only the listed relay changes.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
cd "$root"
patches=firmware/central_odom_relay
deps=$(realpath "${1:?supply directory containing cmsis-core, cmsis-g4 and tinyusb}")
mkdir -p firmware/build
out=$(mktemp -d firmware/build/relay-XXXXXXXX)
git -C "$(git rev-parse --show-toplevel)" archive d32fbddd0ac200bd5a70031e0191b45dbedbc27f firmware central_firmware | tar xf - -C "$out"
for change in baseline relay led; do
    patch -d "$out" -p1 --fuzz=0 < "$patches/$change.patch"
done
case "${2:-}" in
    --indicator)
        patch -d "$out" -p1 --fuzz=0 < "$patches/indicator.patch"
        cp "$patches/update_display.h" "$out/firmware/include/central_v2_monitor/"
        ;;
    "") ;;
    *) echo "Usage: build.sh <dependencies> [--indicator]" >&2; exit 2 ;;
esac
cmake -S "$out/firmware" -B "$out/firmware/build/relay" -G Ninja \
    -DCMAKE_TOOLCHAIN_FILE="$PWD/$out/firmware/cmake/arm-none-eabi-gcc.cmake" \
    -DFETCHCONTENT_SOURCE_DIR_CMSIS_CORE="$deps/cmsis-core" \
    -DFETCHCONTENT_SOURCE_DIR_CMSIS_G4="$deps/cmsis-g4" \
    -DFETCHCONTENT_SOURCE_DIR_TINYUSB="$deps/tinyusb" \
    -DCENTRAL_V2_USB_MONITOR=ON -DCENTRAL_V2_LED_INDICATOR=ON -DCENTRAL_V2_LED_POWER_OFF=ON \
    -DCENTRAL_V2_BATTERY=ON -DCENTRAL_V2_RC_BENCH=ON \
    -DCENTRAL_V2_RC_POWER_HOLD=ON -DCENTRAL_V2_RC_WHEEL_LIMIT_RPM=1200
cmake --build "$out/firmware/build/relay" --target central_v2_monitor.elf
sha256sum "$out/firmware/build/relay/central_v2_monitor.bin"
