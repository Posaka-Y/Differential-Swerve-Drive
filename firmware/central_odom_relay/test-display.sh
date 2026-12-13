#!/usr/bin/env bash
# Exercise the exact Central overlay and the real F303 state machine together.
set -euo pipefail
cd "$(dirname "$0")/../.."
dir=firmware/central_odom_relay
mkdir -p firmware/build
tmp=$(mktemp -d firmware/build/display-test-XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
git -C "$(git rev-parse --show-toplevel)" archive d32fbddd0ac200bd5a70031e0191b45dbedbc27f firmware central_firmware | tar xf - -C "$tmp"
for file in baseline relay led indicator; do
    patch -s -d "$tmp" -p1 --fuzz=0 < "$dir/$file.patch"
done
cc -std=c11 -Wall -Wextra -Werror -Ifirmware/include -c firmware/src/led_f303/led_status.c -o "$tmp/led.o"
c++ -std=c++14 -Wall -Wextra -Werror -DCENTRAL_V2_LED_POWER_OFF=1 \
    -I"$tmp/firmware/include" -I"$tmp/firmware/include/central_v2_monitor" -I"$tmp/central_firmware/include" \
    -Ifirmware/include -I"$dir" "$tmp/firmware/src/central_v2_led_indicator.cpp" "$dir/test-display.cpp" "$tmp/led.o" -o "$tmp/test"
"$tmp/test"
