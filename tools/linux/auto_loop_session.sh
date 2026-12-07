#!/bin/bash
# One supervised automatic straight session (docs/testing/AUTO_STRAIGHT_LOOP.md).
#
#   tools/linux/auto_loop_session.sh <plan.json> <name> [front_stop_m] [rpm_cap]
#
# Sequence: Central V2 soft restart (no write) -> excitation-off dry check ->
# LiDAR wall capture with UDP guard -> runner waits for the HUMAN Options press
# -> automatic round trips -> STOP + power off -> verify idle -> run directory
# -> trial report.
# The human watches the robot the whole time with DualSense Circle (remote stop)
# and the hardware E-stop within reach. Nothing restarts automatically after a stop.
set -euo pipefail
cd "$(dirname "$0")/../.."
plan=$1
name=$2
front_stop=${3:-0.60}
rpm_cap=${4:-40}
port=47811
positioning=()
if [[ ${AUTO_POSITION_RIGHT:-0} == 1 ]]; then positioning=(--auto-position-right); fi
odom_counts=()
if [[ ${ODOM_COUNTS:-0} == 1 ]]; then odom_counts=(--odom-counts); fi
stamp=$(date +%Y%m%d-%H%M%S)
dir=.local/auto-loop/${stamp}_${name}
mkdir -p "$dir/dry"
cp "$plan" "$dir/plan.json"
echo "== session $dir"

tools/linux/central_v2_restart.sh "$dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$dir/dry" "${odom_counts[@]}"

.local/ros2/run python tools/linux/lidar_wall_capture.py --output "$PWD/$dir/lidar.jsonl" \
    --wall-bearing "${WALL_BEARING_DEG:-39}" --guard-udp $port > "$dir/lidar.out" 2>&1 &
lidar_pid=$!
cleanup() { kill -INT $lidar_pid 2>/dev/null || true; wait $lidar_pid 2>/dev/null || true; }
trap cleanup EXIT
for n in $(seq 1 50); do grep -q lidar_start "$dir/lidar.out" 2>/dev/null && break; sleep .2; done
grep lidar_start "$dir/lidar.out" || { echo "LiDAR did not start"; exit 1; }

echo "== robot ready: press Options to energize (Circle = stop, E-stop always in reach)"
set +e
(cd tools/linux && ../../.venv/bin/python canable_rc.py --central-v2 --run --units 1 2 3 --tag 4b498a81 \
    --central-v2-wheel-rpm "$rpm_cap" --odom-yaw-sign -1 --auto-plan "../../$dir/plan.json" \
    "${positioning[@]}" "${odom_counts[@]}" --guard-udp $port --front-stop-m "$front_stop" --auto-leg-timeout-margin-s "${LEG_TIMEOUT_MARGIN_S:-3}" --output "../../$dir/roundtrip.jsonl")
runner_exit=$?
set -e
cleanup
trap - EXIT

python3 - <<'PY'
from pathlib import Path
import json, serial
port,=Path('/dev/serial/by-id').glob('*Central_V2*')
with serial.Serial(str(port),115200,timeout=.3,exclusive=True) as link:
    for _ in range(30):
        try: row=json.loads(link.readline())
        except ValueError: continue
        print('central', {k: row.get(k) for k in ('port', 'motor_en', 'estop_n')})
        assert row.get('motor_en') == 0, 'POWER STILL ON'
        break
PY
grep '"event"' "$dir/roundtrip.jsonl" | grep -E 'auto_trial_start|auto_leg_end|straight_end|auto_done' | cut -c1-200 || true
echo "runner exit $runner_exit"

.venv/bin/python tools/linux/runlog.py convert "$dir/roundtrip.jsonl" --out "$dir/run" \
    --alignment .local/firmware/config/canable-rc-alignment.json --lidar "$dir/lidar.jsonl" --lidar-mount-yaw-deg 0 \
    --note "auto session $name, plan $(basename "$plan")"
.venv/bin/python tools/linux/auto_loop_report.py "$dir/run" --score-only | tee "$dir/report.txt"
echo "== done: $dir"
