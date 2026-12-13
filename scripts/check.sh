#!/usr/bin/env sh
# One-shot local verification (Linux / mini PC). Builds nothing that is flashed.
#   scripts/check.sh            host tests + Python tests + ARM debug build
#   scripts/check.sh --no-arm   skip the cross build (no arm-none-eabi-gcc needed)
# Exit status is non-zero if any step fails; a summary is printed at the end.
set -u
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
arm=1
for arg in "$@"; do
  case "$arg" in
    --no-arm) arm=0 ;;
    *) echo "Usage: $0 [--no-arm]" >&2; exit 2 ;;
  esac
done
generator=""
command -v ninja >/dev/null 2>&1 && generator="-G Ninja"
python="$root/.venv/bin/python"
[ -x "$python" ] || python=python3

failed=""
step() {
  name=$1; shift
  printf '\n=== %s ===\n' "$name"
  if "$@"; then echo "--- $name: PASS"; else echo "--- $name: FAIL"; failed="$failed $name"; fi
}
central() {
  # shellcheck disable=SC2086
  cmake -S "$root/central_firmware" -B "$root/central_firmware/build/host-check" $generator >/dev/null &&
  cmake --build "$root/central_firmware/build/host-check" &&
  ctest --test-dir "$root/central_firmware/build/host-check" --output-on-failure &&
  # The Python runner/tests load this exact library; rebuild it so they never test a stale .so.
  cmake -S "$root/central_firmware" -B "$root/central_firmware/build/canable-rc" $generator >/dev/null &&
  cmake --build "$root/central_firmware/build/canable-rc" --target canable_rc_bridge
}
python_tests() {
  (cd "$root/tools/linux" && "$python" -m unittest test_canable_rc test_dualsense_control test_rc_timing test_analyze_rc_units test_odom_feedback test_odom_leg_analysis test_runlog test_auto_straight test_auto_loop_report test_course_maps test_trajectory_evaluate test_path_planner test_trajectory_follower test_tuning test_drive_can_update test_drive_can_recovery test_odom_can_update)
}
localization_tests() {
  if "$python" -c 'import numpy' >/dev/null 2>&1; then
    runner="$python"
  elif [ -x "$root/.local/ros2/run" ]; then
    runner="$root/.local/ros2/run"
    set -- python
  else
    printf '%s\n' 'SKIP: NumPy and the ROS 2 environment are unavailable'
    return 0
  fi
  PYTHONPATH="$root/ros2/src/swerve_localization:$root/tools/linux" "$runner" "$@" -m unittest discover \
    -s "$root/ros2/src/swerve_localization/test"
}
optimization_tests() {
  if [ -x "$root/.local/optuna/bin/python" ]; then
    (cd "$root/tools/linux" && "$root/.local/optuna/bin/python" -m unittest test_straight_optuna)
  else
    printf '%s\n' 'SKIP: dedicated Optuna environment unavailable'
  fi
}
arm_build() { "$root/firmware/scripts/build.sh" debug; }

step firmware-host "$root/firmware/scripts/test-host.sh"
step central-host central
step python python_tests
step localization-core localization_tests
step straight-optuna optimization_tests
[ "$arm" = 1 ] && step firmware-arm arm_build

printf '\n'
if [ -n "$failed" ]; then echo "CHECK FAILED:$failed"; exit 1; fi
echo "CHECK PASS"
