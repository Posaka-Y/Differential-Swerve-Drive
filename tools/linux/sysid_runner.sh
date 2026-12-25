#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/../.."
if [[ " $* " != *" --dry-plan "* && " $* " != *" --help "* ]]; then
    source /opt/ros/jazzy/setup.bash
    source ros2_ws/install/setup.bash
fi
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_DOMAIN_ID="${DSD_OB_DOMAIN:-94}"
export PYTHONPATH="$PWD:$PWD/ros2_ws/src/dsd_ros2:${PYTHONPATH:-}"
exec python3 -m tools.sysid_runner "$@"
