#!/bin/bash
# One-shot local comparison. No checkout, device, deploy or network data fetch.
set -euo pipefail
cd "$(dirname "$0")/../.."
export LOGS="$HOME/Desktop/Differential-Swerve-Drive/.local/logs"
export PYTHONPATH=.:ros2_ws/src/dsd_ros2:simulation/isaac_sim
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1
export TZ=Asia/Tokyo
unset OPENAI_API_KEY
exec 9>tmp/night25/lock
flock -n 9
exec >>tmp/night25/run.log 2>&1
date -Is
sha256sum --quiet -c tmp/night25/inputs.sha256
python=tmp/nightenv/bin/python
if [[ ${1:-} == check ]]; then
  "$python" -c 'import night25 as n; assert not n.read_plan(n.RESERVATION)["enabled"]; print(n.night_resources.measure(n.TMP))'
  "$DSD_LAB_PYTHON" -c 'import isaaclab,v3_field_lab; v3_field_lab.data_root(None)'
  exit 0
fi
left=$(( $(date -d '2026-12-25 05:49:00' +%s) - $(date +%s) ))
(( left > 0 && left <= 20940 ))
exec timeout --signal=TERM --kill-after=5s "${left}s" "$python" -u simulation/isaac_sim/night25.py run
