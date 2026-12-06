#!/usr/bin/env bash
set -euo pipefail

script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python="${ISAAC_SIM_PYTHON:-$HOME/isaacsim-env/bin/python}"
sdk="$("$python" -c 'from pathlib import Path; from importlib.util import find_spec; print(Path(find_spec("isaacsim").origin).resolve().parent)')"
runtime="$sdk/exts/isaacsim.ros2.core/jazzy"
if [[ ! -d "$runtime/rclpy/rclpy" || ! -d "$runtime/lib" ]]; then
    printf 'Isaac Sim Jazzy runtime not found under %s\n' "$runtime" >&2
    exit 1
fi

export ROS_DISTRO=jazzy ROS_VERSION=2 ROS_PYTHON_VERSION=3
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-96}"
export ROS_AUTOMATIC_DISCOVERY_RANGE="${ROS_AUTOMATIC_DISCOVERY_RANGE:-LOCALHOST}"
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export LD_LIBRARY_PATH="$runtime/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PYTHONPATH="$runtime/rclpy${PYTHONPATH:+:$PYTHONPATH}"
export AMENT_PREFIX_PATH="$runtime${AMENT_PREFIX_PATH:+:$AMENT_PREFIX_PATH}"

case "${1:-}" in
    --python)
        shift
        exec "$python" "$@"
        ;;
    --cli)
        shift
        exec "$python" -c 'import sys; from ros2cli.cli import main; sys.argv[0] = "ros2"; raise SystemExit(main())' "$@"
        ;;
esac
exec "$python" "$script_dir/drive.py" --ros2 "$@"
