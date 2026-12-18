#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
bin=${ARM_TOOLCHAIN_BIN:-}
if [[ -z $bin ]]; then
    bin=$(dirname "$(command -v arm-none-eabi-gcc || echo ../../tmp/arm-toolchain/usr/bin/arm-none-eabi-gcc)")
fi
arm="$bin/arm-none-eabi"
"$arm-gcc" -dumpfullversion
out=../build/canonical-arm
mkdir -p "$out"
central=../../central_firmware
cpu=(-mcpu=cortex-m4 -mthumb -mfpu=fpv4-sp-d16 -mfloat-abi=hard)
flags=(-Os -Wall -Wextra -Wpedantic -Werror -ffunction-sections -fdata-sections
       -I../include -I../upper_body -I"$central/include")
libs=()
if [[ -d "$bin/../include/newlib" ]]; then
    flags+=(-isystem "$bin/../include/newlib")
    libs+=(-L"$bin/../lib/arm-none-eabi/newlib/thumb/v7e-m+fp/hard")
fi
g474=(../src/platform/{clock,gpio,drive_jig_boot,fdcan_fd_bench,system_stm32g4xx}.c
      ../src/platform/startup_stm32g4xx.s ../src/protocol/{drive_v2,sensor_codec}.c)
f405=(../src/blink_f405/startup.s)
compact=../src/protocol/can1_compact_v2b.c

build() {
    local name=$1 linker=$2 src obj
    shift 2
    local objects=() compiler=()
    for src in "$@"; do
        obj="$out/$name-$(basename "$src").o"
        case "$src" in
            *.cpp) compiler=("$arm-g++" -std=c++17 -fno-exceptions -fno-rtti -fno-threadsafe-statics) ;;
            *.c) compiler=("$arm-gcc" -std=c11) ;;
            *.s) compiler=("$arm-gcc") ;;
            *.a|*.o) objects+=("$src"); continue ;;
            *) echo "Unsupported input $src" >&2; exit 1 ;;
        esac
        "${compiler[@]}" "${cpu[@]}" "${flags[@]}" -c "$src" -o "$obj"
        objects+=("$obj")
    done
    "$arm-gcc" "${cpu[@]}" -T"../linker/$linker.ld" -nostdlib -Wl,--gc-sections,--fatal-warnings,-z,noexecstack \
        -Wl,-Map="$out/$name.map" "${objects[@]}" "${libs[@]}" -Wl,--start-group -lm -lc -lgcc -Wl,--end-group -o "$out/$name.elf"
    "$arm-nm" "$out/$name.elf" > "$out/$name.symbols"
    if grep -E ' (malloc|_malloc_r|_Zn[aw].*|__cxa_throw)$' "$out/$name.symbols"; then exit 1; fi
    "$arm-objcopy" -O binary "$out/$name.elf" "$out/$name.bin"
    "$arm-size" "$out/$name.elf"
    sha256sum "$out/$name.bin"
}
build drive_v3_g474 STM32G474RE_JIG drive_v3_{app,main}.c "${g474[@]}" \
    ../src/platform/{amt22,calibration_flash}.c ../src/config/{steer_calibration,unit_control_defaults}.c \
    ../src/control/{unit_controller,can_fault_policy}.c
build odom_v3_f405 STM32F405RG_BLINK odom_v3_{app,main}.c "${f405[@]}" "$compact" \
    ../src/platform/odom_f405.c ../src/{odometry,odom_gyro,odom_quality}.c
build upper_v3_f405 STM32F405RG_BLINK upper_v3_{app,main}.c "${f405[@]}" "$compact" \
    ../upper_body/{axis_servo,upper_canonical_core}.c
usb=()
if [[ ${DSD_USE_TINYUSB:-0} == 1 ]]; then
    flags+=(-DDSD_USE_TINYUSB=1 -isystem "${TINYUSB_INCLUDE:?}" -I"${TINYUSB_CONFIG_DIR:?}")
    usb+=(central_v3_usb.c "${TINYUSB_LIB:?}")
fi
build central_v3_g474 STM32G474RE_JIG central_v3_{app,main}.cpp "${g474[@]}" "$compact" \
    "$central"/src/control/{central_rt_core,central_fusion,operation_controller,swerve_coordinator}.cpp \
    "$central"/src/protocol/host_bin_v3.cpp "${usb[@]}"
