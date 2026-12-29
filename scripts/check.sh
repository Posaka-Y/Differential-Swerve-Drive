#!/usr/bin/env bash
set -uo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=".:ros2_ws/src/dsd_ros2${PYTHONPATH:+:$PYTHONPATH}"
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-93}"

ros_python() {
    bash simulation/isaac_sim/run_ros2.sh --python "$@"
}

fast() {
    # The URDF joint-order test imports the real ROS bridge.
    local python=ros_python
    if python3 -c 'import rclpy' 2>/dev/null; then python=python3; fi
    "$python" -m unittest -v tools.constants.test_robot_constants \
        tools.constants.test_camera_calibration tools.constants.test_urdf_tf_contract \
        tools.linux.test_v3_preflight tools.link.test_dsd_link
}

cpp() {
    local build=tmp/check-central-host
    if [[ -L tmp || -L $build || $build -ef central_firmware/build/host ]]; then
        echo "Refusing non-isolated build directory: $build" >&2
        return 1
    fi
    cmake -S central_firmware -B "$build" &&
        cmake --build "$build" --parallel 4 &&
        ctest --test-dir "$build" --output-on-failure --no-tests=error
}

run_stage() {
    case "$1" in
        fast) fast ;;
        cpp) cpp ;;
        ros2) ros_python -m unittest discover -s ros2_ws/src/dsd_ros2/test -v ;;
        arm) bash firmware/canonical/build_all_arm.sh ;;
    esac
}

usage() {
    echo "Usage: $0 [--fast (default) | --cpp | --ros2 | --arm | --all]"
}

if (( $# > 1 )); then usage >&2; exit 2; fi
option=${1:---fast}
case "$option" in
    --all) stages=(fast cpp ros2 arm) ;;
    --fast|--cpp|--ros2|--arm) stages=("${option#--}") ;;
    --help|-h) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
esac

status=0
rows=()
for stage in "${stages[@]}"; do
    printf '\n== %s ==\n' "$stage"
    start=$SECONDS
    if run_stage "$stage"; then
        result=PASS
    else
        result=FAIL
        status=1
    fi
    rows+=("$stage" "$result" "$((SECONDS - start))s")
done
printf '\n%-10s %-8s %s\n' Stage Result Time
printf '%-10s %-8s %s\n' "${rows[@]}"
exit "$status"
