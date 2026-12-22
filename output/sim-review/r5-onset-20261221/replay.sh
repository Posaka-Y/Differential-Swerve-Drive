#!/usr/bin/env bash
# Offline only. Use the same host libraries as the regression tests.
set -euo pipefail
cd "$(dirname "$0")/../../.."
D=output/sim-review/r5-onset-20261221
H=central_firmware/build/host
T=$(mktemp -d)
trap 'rm -f "$T/drive" "$T/legacy"; rmdir "$T"' EXIT
cmake -S central_firmware -B "$H" >/dev/null
cmake --build "$H" --target canonical_drive sil_plant -j4 >/dev/null
cc -std=c11 -Ifirmware/canonical -Ifirmware/include -Icentral_firmware/include \
  "$D/drive_onset.c" "$H/libcanonical_drive.a" -Wl,--wrap=unit_controller_update -lm -o "$T/drive"
g++ -std=c++17 -Icentral_firmware/sil -Icentral_firmware/include -I"$H/sil/firmware/include" -Ifirmware/include \
  "$D/legacy_onset.cpp" "$H/sil/libsil_plant.a" "$H/libdifferential_swerve_central_core.a" -o "$T/legacy"
"$T/drive"
"$T/legacy"
