#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
sim=false
spec=
baseline=
bag=
out=
while (($#)); do
    case "$1" in
        --sim) sim=true ;;
        --spec) spec=$(realpath -- "${2:?missing spec}"); shift ;;
        --baseline) baseline=$(realpath -- "${2:?missing baseline}"); shift ;;
        --eval-only) bag=$(realpath -- "${2:?missing bag}"); shift ;;
        --out-dir) out=$(realpath -m -- "${2:?missing output directory}"); shift ;;
        *) echo "Usage: $0 [--sim] [--spec YAML] [--baseline BAG_OR_JSON] [--out-dir DIR] [--eval-only BAG]" >&2; exit 2 ;;
    esac
    shift
done
out=${out:-"$PWD/trial-$(date +%Y%m%d-%H%M%S-%N)"}
mkdir -p -- "$out"
export PYTHONPATH="$root${PYTHONPATH:+:$PYTHONPATH}"
rc=0
if [[ -z $bag ]]; then
    spec=${spec:-"$root/ros2_ws/src/dsd_ros2/config/trials/hold.yaml"}
    bag=$(mktemp -d "$out/recording-XXXXXXXX")
    # Foreground launch receives the terminal interrupt and flushes rosbag first.
    trap ':' INT
    (cd "$bag" && exec ros2 launch dsd_ros2 robot.launch.py mode:=trial \
        "trial_config:=$spec" bag_profile:=control "sim:=$sim" "gamepad:=$sim") || rc=$?
    trap - INT
fi
args=("$bag" --out "$out/eval")
if [[ -n $spec ]]; then args+=(--spec "$spec"); fi
if [[ -n $baseline ]]; then args+=(--baseline "$baseline"); fi
python3 -m tools.bagpack eval "${args[@]}"
cat "$out/eval/eval_report.md"
exit "$rc"
