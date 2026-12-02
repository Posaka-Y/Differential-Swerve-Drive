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
source tools/linux/drive_session_tag.sh
plan=$1
name=$2
front_stop=${3:-0.60}
rpm_cap=${4:-40}
drive_tag=$(expected_drive_tag)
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
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$dir/dry" --drive-tag "$drive_tag" "${odom_counts[@]}"

.local/ros2/run python tools/linux/lidar_wall_capture.py --output "$PWD/$dir/lidar.jsonl" \
    --wall-bearing "${WALL_BEARING_DEG:-39}" --guard-udp $port > "$dir/lidar.out" 2>&1 &
lidar_pid=$!
cleanup() { kill -INT $lidar_pid 2>/dev/null || true; wait $lidar_pid 2>/dev/null || true; }
trap cleanup EXIT
for n in $(seq 1 50); do grep -q lidar_start "$dir/lidar.out" 2>/dev/null && break; sleep .2; done
grep lidar_start "$dir/lidar.out" || { echo "LiDAR did not start"; exit 1; }

echo "== robot ready: press Options to energize (Circle = stop, E-stop always in reach)"
set +e
(cd tools/linux && ../../.venv/bin/python drive_rc.py --run --units 1 2 3 --tag "$drive_tag" \
    --central-v2-wheel-rpm "$rpm_cap" --odom-yaw-sign -1 --auto-plan "../../$dir/plan.json" \
    "${positioning[@]}" "${odom_counts[@]}" --guard-udp $port --front-stop-m "$front_stop" --auto-leg-timeout-margin-s "${LEG_TIMEOUT_MARGIN_S:-3}" --output "../../$dir/roundtrip.jsonl")
runner_exit=$?
set -e
cleanup
trap - EXIT

idle_exit=0
.venv/bin/python - <<'PY' || idle_exit=$?
from pathlib import Path
import json, serial
port,=Path('/dev/serial/by-id').glob('*Central_V2*')
with serial.Serial(str(port),115200,timeout=.3,exclusive=True) as link:
    link.reset_input_buffer()
    for _ in range(30):
        try: row=json.loads(link.readline())
        except ValueError: continue
        if not isinstance(row, dict) or row.get('monitor') != 2:
            continue
        print('central', {k: row.get(k) for k in ('port', 'motor_en', 'estop_n')})
        if row.get('port') != 'idle' or row.get('motor_en') != 0:
            raise SystemExit('Central V2 idle and motor power OFF were not confirmed')
        break
    else:
        raise SystemExit('No Central V2 monitor status received after the run')
PY
grep '"event"' "$dir/roundtrip.jsonl" | grep -E 'auto_trial_start|auto_leg_end|straight_end|auto_done' | cut -c1-200 || true
echo "runner exit $runner_exit"

.venv/bin/python tools/linux/runlog.py convert "$dir/roundtrip.jsonl" --out "$dir/run" \
    --alignment .local/firmware/config/canable-rc-alignment.json --lidar "$dir/lidar.jsonl" --lidar-mount-yaw-deg 0 \
    --note "auto session $name, plan $(basename "$plan")"
.venv/bin/python tools/linux/auto_loop_report.py "$dir/run" --score-only | tee "$dir/report.txt"
if (( runner_exit )); then exit "$runner_exit"; fi
if (( idle_exit )); then exit "$idle_exit"; fi
echo "== done: $dir"
