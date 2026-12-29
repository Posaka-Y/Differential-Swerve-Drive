#!/usr/bin/env bash
# 使い方: multi_run.sh hold|repeat30|speeds|all true|false
# 走行中はメモリ上に記録し、終了後にSSDへ移して照合する。SSDの書込み待ちで記録が止まるのを避ける。
preset=${1:?種類を指定} execute=${2:?true または false}
d="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$d/.."
root="$HOME/Desktop/Differential-Swerve-Drive"
dest="$root/.local/firmware/tests"
(cd "$d" && sha256sum -c --quiet SHA256SUMS) || exit 2
fuser /dev/dsd-central && { echo "中央ポート使用中"; exit 3; }
source /opt/ros/jazzy/setup.bash
source trace-install/setup.bash
export ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST ROS_DOMAIN_ID=93 DSD_MULTI="$preset"
export PYTHONPATH="$d/$preset:$PWD:$HOME/Desktop/dsd-sync-20261216:${PYTHONPATH:-}"
# 12 MB/s の想定で期限いっぱいの記録が収まることを確認する。
need=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["deadline_s"]*12*1024)' "$d/$preset/plan.json") || exit 4
free=$(df --output=avail /dev/shm | tail -1)
avail=$(awk '/MemAvailable/{print $2}' /proc/meminfo)
if ((free < need || avail < need + 2097152)); then echo "メモリの空き不足"; exit 5; fi
export DSD_RECORD_DIR
DSD_RECORD_DIR=$(mktemp -d /dev/shm/multi-a-rec-XXXXXX) || exit 6
save() {
    trap '' HUP INT TERM
    local f bad=0
    for f in "$DSD_RECORD_DIR"/*/; do
        [ -d "$f" ] || continue
        f=${f%/}
        if cp -a "$f" "$dest/" && sync -f "$dest" && diff -rq "$f" "$dest/${f##*/}"; then
            rm -rf "$f"; echo "保存 $dest/${f##*/}"
        else
            bad=1; echo "保存失敗。元データ $f を残しています"
        fi
    done
    ((bad)) || rmdir "$DSD_RECORD_DIR"
}
trap save EXIT
trap 'exit 129' HUP
ros2 launch "$d/multi.launch.py" execute:="$execute"
echo "EXIT=$?"
