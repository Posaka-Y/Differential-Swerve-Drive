#!/usr/bin/env bash
# Run from any directory on the mini PC. Default check has no actuator command path.
set -eo pipefail
cd "$(dirname "$0")/../.."
if [[ ${1:-} == dev ]]; then shift; exec python3 -m tools.dev_drive "$@"; fi
ob_pythonpath="$PWD:$PWD/ros2_ws/src/dsd_ros2"
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_DOMAIN_ID="${DSD_OB_DOMAIN:-94}"
if [[ ${1:-check} == sim ]]; then
    export DSD_OB_TRACE=1
    cmake -S central_firmware -B central_firmware/build/host
    cmake --build central_firmware/build/host --target sil_bridge_cli -j4
    if [[ ! -f /opt/ros/jazzy/setup.bash ]]; then
        export PYTHONPATH="$ob_pythonpath:${PYTHONPATH:-}"
        exec bash simulation/isaac_sim/run_ros2.sh --python -m unittest discover -s ros2_ws/src/dsd_ros2/test -p test_upper_dm_sil.py -v
    fi
fi
source /opt/ros/jazzy/setup.bash
source ros2_ws/install/setup.bash
# The installed ROS overlay prepends its site-packages. Keep the checked-out
# bridge and tools at the same revision even before the next overlay build.
export PYTHONPATH="$ob_pythonpath:${PYTHONPATH:-}"
if [[ ${1:-check} == sim ]]; then
    exec python3 -m unittest discover -s ros2_ws/src/dsd_ros2/test -p test_upper_dm_sil.py -v
fi
exec python3 -m tools.ob_demo "$@"
