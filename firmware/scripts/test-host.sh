#!/usr/bin/env sh
# Build and run every firmware host unit test (registered in firmware/tests/CMakeLists.txt).
# Usage: firmware/scripts/test-host.sh [build-dir]   (default: firmware/build/host)
set -eu

firmware_root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
build_dir="${1:-$firmware_root/build/host}"

generator=""
command -v ninja >/dev/null 2>&1 && generator="-G Ninja"
# shellcheck disable=SC2086
cmake -S "$firmware_root/tests" -B "$build_dir" $generator >/dev/null
cmake --build "$build_dir"
ctest --test-dir "$build_dir" --output-on-failure
