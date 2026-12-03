#!/bin/bash
# Record a supervised mapping pass using the existing Central V2 manual policy.
set -euo pipefail
mount=$(realpath -- "${1:?LiDAR mount profile required}")
tag=${2:?Verified drive firmware tag required}
[[ $# == 2 && $tag =~ ^[a-fA-F0-9]{8}$ ]] || exit 2
cd "$(dirname "$0")/../.."
umask 077
mkdir -p .local/simsync .local/map-capture
exec 9>.local/simsync/hardware.lock
flock -n 9 || { echo "別の実機試験を実行中です" >&2; exit 1; }
dir=$(mktemp -d ".local/map-capture/$(date +%Y%m%d-%H%M%S)-XXXXXX")
cp -- "$mount" "$dir/mount.json"
orientation=$(python3 - "$dir/mount.json" <<'PY'
import json, math, sys
with open(sys.argv[1]) as f:
    p = json.load(f)
assert isinstance(p["id"], str) and p["id"].strip()
assert type(p["mount_inverted"]) is bool
assert len(p["translation_xy_m"]) == 2 and all(map(math.isfinite, p["translation_xy_m"]))
assert p["leveled_yaw_deg"] == 0, "この収録ランナーは車体と同じ前方を向くLiDAR用です"
print("inverted" if p["mount_inverted"] else "upright")
PY
)
lidar_flags=()
if [[ $orientation == upright ]]; then lidar_flags=(--upright); fi

echo "== map capture: $dir"
mkdir "$dir/dry"
tools/linux/central_v2_restart.sh "$dir"
sleep 2
PYTHONPATH=tools/linux .venv/bin/python tools/linux/central_v2_dry_check.py "$dir/dry" --tag "$tag"
.local/ros2/run python tools/linux/lidar_wall_capture.py --output "$PWD/$dir/lidar.jsonl" \
    "${lidar_flags[@]}" > "$dir/lidar.out" 2>&1 &
lidar_pid=$!
cleanup() {
    kill -INT "$lidar_pid" 2>/dev/null || true
    wait "$lidar_pid" 2>/dev/null || true
}
trap cleanup EXIT
for ((i=0; i<50; i++)); do
    grep -q lidar_start "$dir/lidar.out" && break
    kill -0 "$lidar_pid" 2>/dev/null || break
    sleep .2
done
grep -q lidar_start "$dir/lidar.out" || { echo "LiDARの収録を開始できません" >&2; exit 1; }

echo "Optionsで開始。正面で1秒静止し、左・右・正面で各1秒静止。約50 cm進み、繰り返してください。終了は○。"
status=0
.venv/bin/python tools/linux/canable_rc.py --central-v2 --central-v2-manual \
    --run --units 1 2 3 --tag "$tag" --central-v2-wheel-rpm 30 --manual-heading-profile pi \
    --central-v2-spin-feedback --odom-yaw-sign -1 --seconds 180 --output "$dir/manual.jsonl" || status=$?
cleanup
trap - EXIT

PYTHONPATH=simulation/workbench .venv/bin/python - "$dir" "$status" <<'PY'
import json, sys
from pathlib import Path
from ground_session import IDLE_LINE, READBACK
from contextlib import redirect_stdout
from io import StringIO

report = StringIO()
with redirect_stdout(report):
    exec(READBACK, {})
print(report.getvalue(), end="")
if IDLE_LINE not in report.getvalue():
    raise SystemExit("停止の読戻しを確認できません")
directory = Path(sys.argv[1])
if int(sys.argv[2]):
    raise SystemExit("運転が中断しました。収録ログを保持しました")
with (directory / "manual.jsonl").open() as stream:
    finished = any(row.get("event") == "manual_end" and row.get("reason") == "DualSense Circle pressed"
                   for row in map(json.loads, stream))
if not finished:
    raise SystemExit("○で終了した収録のみ地図作成に使用できます")
(directory / "capture-complete").touch(exist_ok=False)
PY
echo "== map capture complete: $dir"
