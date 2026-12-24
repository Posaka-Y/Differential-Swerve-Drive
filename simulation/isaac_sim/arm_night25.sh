#!/bin/bash
# Run once after the host build and Lab probe. No persistent user settings.
set -euo pipefail
cd "$(dirname "$0")/../.."
unit=dsd-trench-20261225
lab=$(sed -n 's/^DSD_LAB_PYTHON="\(.*\)"$/\1/p' "$HOME/.config/dsd-f405-nightly.conf")
test -x "$lab"
test "$(date +%s)" -lt "$(date -d '2026-12-25 00:00:00 JST' +%s)"
git cat-file blob 70d7df866a8fd9819ef3f2c5a39bfce425542de6 >tmp/night25/fifo.py
sha256sum simulation/isaac_sim/{night25*,run_night25.sh,trench_lead.py,trench_lidar.py,trench_night_plan.py,upper_explore.py,upper_load.py,wheel_load.py,v3_field_lab.py,night_review_api.py,v3_macro_review.py} \
  config/{control_gains,robot_constants}.json tmp/{r5,r6}.so tmp/night25/{fifo.py,lab/build/libdsd_sim_f405.so} \
  output/sim-review/night-20261225/{plan,contract}.md output/sim-review/upper-load-20261223/{explore,closed_check,summary}.csv \
  ros2_ws/src/dsd_ros2/dsd_ros2/trajectory.py tools/fullrate/{identify_response,trench_delay,trench_yaw}.py >tmp/night25/inputs.sha256
args=(--user --working-directory="$PWD" --setenv="DSD_LAB_PYTHON=$lab"
      -p MemoryMax=32G -p CPUQuota=2000% -p KillMode=control-group -p TimeoutStopSec=5s)
cmd=(/usr/bin/systemd-inhibit --what=idle:sleep --mode=block --who=DSD-night25 --why=Overnight-simulation
     /usr/bin/taskset -c 0-19 /bin/bash simulation/isaac_sim/run_night25.sh)
systemd-run "${args[@]}" --wait --collect "${cmd[@]}" check
if [[ ${1:-} == check ]]; then exit 0; fi
test "${1:-}" = schedule
systemd-run --user --unit="$unit-stop" --on-calendar='2026-12-25 05:59:50 Asia/Tokyo' --timer-property=AccuracySec=1s \
   /usr/bin/systemctl --user stop "$unit.service"
systemd-run "${args[@]}" --unit="$unit" --on-calendar='2026-12-25 00:00:00 Asia/Tokyo' --timer-property=AccuracySec=1s \
    -p RuntimeMaxSec=5h55min "${cmd[@]}"
systemctl --user list-timers --all "$unit*"
