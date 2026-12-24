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
case "${1:-}" in
    --can-apps) out=../build/canonical-can ;;
    --can-relay)
        [[ ${DSD_USE_TINYUSB:-0} == 1 ]] || { echo "use build_central_usb.sh <deps> --can-relay" >&2; exit 2; }
        out=../build/canonical-relay ;;
    "") ;;
    *) echo "usage: $0 [--can-apps]" >&2; exit 2 ;;
esac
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
g474=(../src/platform/{clock,gpio,drive_can_boot_journal,fdcan_fd_bench,system_stm32g4xx}.c
      ../src/platform/startup_stm32g4xx.s ../src/protocol/{drive_v2,sensor_codec}.c)
f405=(../src/blink_f405/startup.s)
compact=../src/protocol/can1_compact_v2b.c

build() {
    local name=$1 linker=$2 src obj key
    shift 2
    local objects=() compiler=()
    for src in "$@"; do
        # Escape underscores first so directory separators stay unambiguous.
        key=${src//_/_u}
        obj="$out/$name-${key//\//_s}.o"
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
    local link=("$arm-gcc" "${cpu[@]}" -T"../linker/$linker.ld" -nostdlib
        -Wl,--gc-sections,--fatal-warnings,-z,noexecstack -Wl,-Map="$out/$name.map"
        "${objects[@]}" "${libs[@]}" -Wl,--start-group -lm -lc -lgcc -Wl,--end-group -o "$out/$name.elf")
    if [[ $linker == *_V3_CAN || ($name == central_v3_g474 && $out == ../build/canonical-relay) ]]; then
        # Hash with only the tag word zeroed. The second link fills the tag in both ELF and BIN.
        "${link[@]}" -Wl,--defsym=__v3_tag=0
        "$arm-objcopy" -O binary "$out/$name.elf" "$out/$name.bin"
        local build_id
        build_id=$(sha256sum "$out/$name.bin" | cut -d' ' -f1)
        printf '%s\n' "$build_id" > "$out/$name.build_id"
        "${link[@]}" -Wl,--defsym=__v3_tag=0x"${build_id:0:8}"
    else
        "${link[@]}"
    fi
    "$arm-nm" "$out/$name.elf" > "$out/$name.symbols"
    if grep -E ' (malloc|_malloc_r|_Zn[aw].*|__cxa_throw)$' "$out/$name.symbols"; then exit 1; fi
    "$arm-objcopy" -O binary "$out/$name.elf" "$out/$name.bin"
    "$arm-size" "$out/$name.elf"
    sha256sum "$out/$name.bin"
}
if [[ ${1:-} == --can-apps ]]; then
    common=(../src/platform/can_application.c ../src/protocol/{upd1,sensor_codec}.c)
    flags+=(-DDSD_DRIVE_CAN_APP)
    build drive_v3_can_g474 STM32G474RE_V3_CAN drive_v3_{app,main}.c fullrate_codec.c "${common[@]}" \
        ../src/platform/{clock,gpio,drive_can_boot_journal,fdcan_fd_bench,system_stm32g4xx}.c \
        ../src/platform/startup_stm32g4xx.s ../src/protocol/drive_v2.c \
        ../src/platform/{amt22,calibration_flash}.c ../src/config/{steer_calibration,unit_control_defaults}.c \
        ../src/control/{unit_controller,can_fault_policy}.c
    flags[-1]=-DDSD_ODOM_CAN_APP
    build odom_v3_can_f405 STM32F405RG_V3_CAN odom_v3_{app,main}.c "${common[@]}" \
        "${f405[@]}" "$compact" ../src/platform/odom_f405.c ../src/{odometry,odom_gyro,odom_quality}.c
    exit 0
fi
if [[ ${1:-} != --can-relay ]]; then
build drive_v3_g474 STM32G474RE_JIG drive_v3_{app,main}.c "${g474[@]}" \
    ../src/platform/{amt22,calibration_flash}.c ../src/config/{steer_calibration,unit_control_defaults}.c \
    ../src/control/{unit_controller,can_fault_policy}.c
build odom_v3_f405 STM32F405RG_BLINK odom_v3_{app,main}.c "${f405[@]}" "$compact" \
    ../src/platform/odom_f405.c ../src/{odometry,odom_gyro,odom_quality}.c
build upper_v3_f405 STM32F405RG_BLINK upper_v3_{app,main}.c "${f405[@]}" "$compact" \
    ../upper_body/{axis_servo,upper_canonical_core}.c
fi
usb=()
if [[ ${1:-} == --can-relay ]]; then
    case "${DSD_TRAJECTORY_PREVIEW_MS:-0}" in
        0) ;;
        20|40) flags+=("-DDSD_TRAJECTORY_PREVIEW_MS=${DSD_TRAJECTORY_PREVIEW_MS}") ;;
        *) echo "expected preview 0, 20 or 40 ms" >&2; exit 2 ;;
    esac
    case "${DSD_TRAJECTORY_LEAD_MS:-0}" in
        0) ;;
        40) [[ ${DSD_TRAJECTORY_PREVIEW_MS:-0} == 40 ]] || { echo "lead requires 40 ms feedback" >&2; exit 2; }
            flags+=(-DDSD_TRAJECTORY_LEAD_MS=40) ;;
        *) echo "expected lead 0 or 40 ms" >&2; exit 2 ;;
    esac
    case "${DSD_YAW6:-0}" in
        0) ;;
        1) [[ ${DSD_TRAJECTORY_LEAD_MS:-0} == 40 ]] || { echo "yaw6 requires FF40" >&2; exit 2; }
            flags+=(-DDSD_YAW6=1) ;;
        *) echo "expected DSD_YAW6 0 or 1" >&2; exit 2 ;;
    esac
    # Pin admission to the two application binaries from this exact source tree.
    bash ./build_all_arm.sh --can-apps
    drive_tag=$(cut -c1-8 ../build/canonical-can/drive_v3_can_g474.build_id)
    if [[ ${DSD_DRIVE_R6:-0} == 1 ]]; then
        # Keep canonical-can ELF/BIN paired. Pin relay admission to the archived image.
        drive_tag=$(python3 - <<'PYTHON'
import hashlib, pathlib, struct
data = pathlib.Path("../releases/drive-v3-can-20261223-r6/artifacts/drive_v3_can_g474.bin").read_bytes()
if hashlib.sha256(data).hexdigest() != "d2771e4d17001600e6a93fbca8f9d390de7083001b1d190a7b5a425eb941cfe8":
    raise SystemExit("drive R6 SHA mismatch")
print("%08x" % struct.unpack_from("<I", data, 0x21c)[0])
PYTHON
)
    fi
    odom_tag=$(cut -c1-8 ../build/canonical-can/odom_v3_can_f405.build_id)
    flags+=(-DDSD_CAN_RELAY "-DDSD_FIELD_DRIVE_TAG=0x${drive_tag}U" "-DDSD_FIELD_ODOM_TAG=0x${odom_tag}U")
    usb+=(central_v3_service.cpp ../src/protocol/upd1.c "$central"/src/control/rotation_trial.cpp)
fi
if [[ ${DSD_USE_TINYUSB:-0} == 1 ]]; then
    flags+=(-DDSD_USE_TINYUSB=1 -isystem "${TINYUSB_INCLUDE:?}" -I"${TINYUSB_CONFIG_DIR:?}")
    usb+=(central_v3_usb.c "${TINYUSB_LIB:?}")
fi
build central_v3_g474 STM32G474RE_JIG central_v3_{app,main}.cpp "${g474[@]}" "$compact" \
    "$central"/src/control/{central_rt_core,central_fusion,operation_controller,swerve_coordinator}.cpp \
    "$central"/src/protocol/host_bin_v3.cpp "${usb[@]}"
