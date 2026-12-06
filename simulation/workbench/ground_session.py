"""Run one Options-armed profile through the mini PC's grounded bench runner."""
import json
import math
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile

from pull_straight import ROOT

STORE = ROOT / ".local/sim-real-lab/ground"
DEFAULT_REPO = "~/Desktop/Differential-Swerve-Drive"
DIRECTIONS = {
    "forward": (1, 0),
    "backward": (-1, 0),
    "left": (1, 90),
    "right": (1, -90),
    "forward_left": (1, 45),
    "forward_right": (1, -45),
    "backward_left": (-1, -45),
    "backward_right": (-1, 45),
}
WHEEL_CAPS = (20, 30, 40, 60, 80, 100)
WHEEL_RADIUS_M = 0.0325
# Nominal project geometry in central_firmware/include/control/swerve_coordinator.h.
MODULE_RADIUS_M = 0.250
MM_PER_RPM_S = math.tau * WHEEL_RADIUS_M * 1000 / 60
# RC DriveMode dwell before a spin command takes effect.
SPIN_MODE_DWELL_S = 0.15
MAP_SWEEP_DEG = 360.0
RUN_LINE = re.compile(r"== float bench logs: (\.local/manual-rc/\d{8}-\d{6}-grounded-[A-Za-z0-9]+)")
FILES = ("manual.jsonl", "lidar.jsonl", "lidar.out", "run_config.json", "float-report.json",
         "restart-leave.log", "dry/dry.jsonl")
SSH_OPTIONS = ("-oBatchMode=yes", "-oConnectTimeout=8", "-oServerAliveInterval=15",
               "-oServerAliveCountMax=3")

IDLE_LINE = "== SimSync central idle motor_en=0"
PROVENANCE_LINE = "== SimSync control "
COUNTS_LINE = "== SimSync ODOM_COUNTS="
READBACK = """
import json
from pathlib import Path
import serial

try:
    port, = Path('/dev/serial/by-id').glob('*Central_V2*')
    with serial.Serial(str(port), 115200, timeout=.3, exclusive=True) as link:
        for _ in range(12):
            try:
                row = json.loads(link.readline())
            except ValueError:
                continue
            if isinstance(row, dict) and row.get('monitor') == 2:
                if row.get('port') == 'idle' and row.get('motor_en') == 0:
                    print('== SimSync central idle motor_en=0', flush=True)
                    break
        else:
            raise RuntimeError('central idle / motor_en=0 unavailable')
except (OSError, RuntimeError, ValueError) as error:
    print(f'central readback: {error}', flush=True)
"""

# The runner itself owns all drive commands. Check the available profile loader
# before asking it to reboot the central controller.
LAUNCH = r"""
set -eu
umask 077
case "$1" in "~/"*) cd -- "$HOME/${1#\~/}" ;; *) cd -- "$1" ;; esac
shift
mkdir -p .local/simsync
exec 9>.local/simsync/hardware.lock
flock -n 9 || { echo "SimSync hardware session already running"; exit 1; }
plan=$(mktemp .local/simsync/ground-plan-XXXXXX.json)
trap 'rm -f -- "$plan"' EXIT
cat > "$plan"
test -x tools/linux/float_bench_session.sh
grep -q -- '--grounded-profile' tools/linux/float_bench_session.sh
PYTHONPATH=tools/linux .venv/bin/python -c \
    'import sys; from float_profile import load_profile; load_profile(sys.argv[1], int(sys.argv[2]), grounded=True)' \
    "$plan" "$1"
.venv/bin/python - <<'PY_PROVENANCE'
from hashlib import sha256
import json
from pathlib import Path
import subprocess

files = (
    'tools/linux/float_bench_session.sh', 'tools/linux/float_profile.py',
    'tools/linux/canable_rc.py', 'tools/linux/central_v2_rc.py',
    'tools/linux/central_v2_dry_check.py', 'tools/linux/central_v2_restart.sh',
    'tools/linux/odom_feedback.py', 'tools/linux/dualsense_control.py',
    'tools/linux/lidar_wall_capture.py', 'tools/odom/sensor_v2.py',
    'central_firmware/build/canable-rc/libcanable_rc_bridge.so',
    '.local/firmware/config/canable-rc-alignment.json',
)
revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
hashes = {name: sha256(Path(name).read_bytes()).hexdigest() for name in files if Path(name).is_file()}
print('== SimSync control ' + json.dumps(dict(commit=revision, sha256=hashes)), flush=True)
PY_PROVENANCE
counts=0
if grep -q -- '--odom-counts' tools/linux/float_bench_session.sh; then counts=1; fi
echo "== SimSync ODOM_COUNTS=$counts"
status=0
ODOM_COUNTS="$counts" tools/linux/float_bench_session.sh "$1" "$plan" "$2" grounded "$3" </dev/null || status=$?
.venv/bin/python - <<'PY_READBACK'
""" + READBACK + """
PY_READBACK
exit "$status"
"""

COLLECT = r"""
set -eu
case "$1" in "~/"*) cd -- "$HOME/${1#\~/}" ;; *) cd -- "$1" ;; esac
cd -- "$2"
shift 2
files=()
for name do
    if [[ -f "$name" && ! -L "$name" ]]; then files+=("$name"); fi
done
tar -cf - -- "${files[@]}"
"""


def bounded_number(request, key, low, high, *, exclusive_min=False):
    value = request.get(key)
    if (type(value) not in (int, float) or not low <= value <= high
            or (exclusive_min and value == low)):
        inequality = "<" if exclusive_min else "≤"
        raise ValueError(f"{low} {inequality} {key} ≤ {high} を指定してください")
    return float(value)


def build_ground_plan(request):
    """Return (plan, wheel cap) in the mini PC's float_profile format."""
    motion, direction = request.get("motion"), request.get("direction")
    seconds = bounded_number(request, "seconds", 0.5, 20)
    if motion == "translate" and isinstance(direction, str) and direction in DIRECTIONS:
        rpm = bounded_number(request, "rpm", 0, 100, exclusive_min=True)
        sign, degrees = DIRECTIONS[direction]
        travel = (rpm / 60 * 2 * math.pi * WHEEL_RADIUS_M) * seconds
        if travel > 2.0:
            raise ValueError("指令速度と時間から求めた移動距離は2 m以内を指定してください")
        steps = []
        if degrees:
            steps.append(dict(kind="steer", deg=degrees, seconds=1.5))
        steps.append(dict(kind="drive", rpm=sign * rpm, deg=degrees, seconds=seconds))
        max_travel = max(0.4, travel)
        max_yaw = 10
        caps = WHEEL_CAPS
    elif motion == "spin" and direction in ("left", "right"):
        # Central V2 positive spin RPM is clockwise. Use a cap at most 40
        # so runner and profile normalize RPM by the same quantity.
        rpm = bounded_number(request, "rpm", 6, 40)
        steps = [dict(kind="spin", rpm=-rpm if direction == "left" else rpm, seconds=seconds)]
        max_travel, max_yaw = 0.4, 120
        caps = WHEEL_CAPS[:3]
    elif motion == "map_sweep" and direction in ("forward", "backward"):
        # Full-turn spins at the start and turn-around points for a 360° map,
        # with straight out-and-back legs between them.
        rpm = bounded_number(request, "rpm", 6, 40)
        spin_rpm = bounded_number({"spin_rpm": 30.0, **request}, "spin_rpm", 24, 40)
        spin_direction = request.get("spin_direction", "left")
        if spin_direction not in ("left", "right"):
            raise ValueError("旋回方向には left または right を指定してください")
        travel = (rpm / 60 * 2 * math.pi * WHEEL_RADIUS_M) * seconds
        if travel > 2.0:
            raise ValueError("指令速度と時間から求めた移動距離は2 m以内を指定してください")
        omega_deg_s = math.degrees((spin_rpm * MM_PER_RPM_S) / (MODULE_RADIUS_M * 1000))
        spin_seconds = round(MAP_SWEEP_DEG / omega_deg_s + SPIN_MODE_DWELL_S, 3)
        if spin_seconds > 20.0:
            raise ValueError("1回転の所要時間は20秒以内になる旋回RPMを指定してください")
        sign = DIRECTIONS[direction][0]
        # Central V2 positive spin RPM is clockwise.
        spin = dict(kind="spin", rpm=-spin_rpm if spin_direction == "left" else spin_rpm,
                    seconds=spin_seconds)
        turn = [spin, dict(kind="rest", seconds=1.0), dict(kind="steer", deg=0, seconds=1.5)]
        steps = [
            *turn,
            dict(kind="drive", rpm=sign * rpm, deg=0, seconds=seconds),
            dict(kind="rest", seconds=1.5),
            *(dict(step) for step in turn),
            dict(kind="drive", rpm=-sign * rpm, deg=0, seconds=seconds),
        ]
        # Odometry yaw accumulates two full turns; the runner's remainder(yaw, 360)
        # heading guard cannot bound it, so the heading guard is intentionally off.
        max_travel, max_yaw = max(0.4, travel), 180
        caps = WHEEL_CAPS[:3]
    else:
        raise ValueError("接地走行の種類と方向を指定してください")
    demand = max(rpm, spin_rpm) if motion == "map_sweep" else rpm
    cap = request.get("wheel_cap_rpm")
    if cap is None:
        cap = next(limit for limit in caps if demand <= limit)
    if type(cap) is not int or cap not in caps or cap < demand:
        raise ValueError(f"輪速上限は {caps} のうち指令RPM以上を指定してください")
    if motion == "spin" and rpm / cap < 0.3:
        raise ValueError("旋回指令は輪速上限の30%以上を指定してください")
    if motion == "map_sweep" and spin_rpm / cap < 0.3:
        raise ValueError("旋回指令は輪速上限の30%以上を指定してください")
    # Ground profile recomputes the bound via sin/cos; round up to avoid
    # a last-bit mismatch when the bound comes from the command itself.
    max_travel = min(2.0, math.ceil(max_travel * 1000) / 1000)
    steps += [dict(kind="rest", seconds=2)]
    return dict(steps=steps, max_travel_m=max_travel, max_yaw_deg=max_yaw), cap


def command(host, script, *args):
    local = ["bash", "-c", script, "simsync", *args]
    if not host:
        return local
    identity = Path.home() / ".ssh/id_ed25519_simsync"
    key = ["-i", str(identity)] if identity.is_file() else []
    return ["ssh", *key, *SSH_OPTIONS, "-T", host, shlex.join(local)]


def collect_files(host, repo, remote, run, files=FILES):
    with tempfile.TemporaryFile() as archive:
        result = subprocess.run(command(host, COLLECT, repo, remote, *files),
                                stdin=subprocess.DEVNULL, stdout=archive, stderr=subprocess.PIPE)
        if result.returncode:
            raise OSError(result.stderr.decode(errors="replace").strip() or "ログを取得できません")
        archive.seek(0)
        with tarfile.open(fileobj=archive) as bundle:
            for item in bundle:
                if item.name in files and item.isfile():
                    destination = run / item.name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with bundle.extractfile(item) as source, destination.open("xb") as target:
                        shutil.copyfileobj(source, target)


def inspect_manual(path):
    reason = None
    odom = dict(first_pose=None, last_pose=None, encoder_samples=0)
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(row, dict):
                    continue
                if row.get("event") == "manual_end":
                    reason = row.get("reason")
                record = row.get("odom_rec")
                if not isinstance(record, dict):
                    continue
                if record.get("id") == "0x304":
                    pose = {name: record.get(name) for name in
                            ("boot", "frame_epoch", "config_revision", "sequence", "capture_us")}
                    if odom["first_pose"] is None:
                        odom["first_pose"] = pose
                    odom["last_pose"] = pose
                elif record.get("id") == "0x344":
                    odom["encoder_samples"] += 1
    return (reason if isinstance(reason, str) and reason else None), odom


def run_ground(request, log=print):
    """Start once, stream mini PC output, and preserve the operator session result."""
    plan, cap = build_ground_plan(request)
    host = request.get("host", "simsync-minipc")
    repo = request.get("repo", DEFAULT_REPO)
    body = request.get("body")
    tag = request.get("drive_tag")
    if not isinstance(host, str) or (host and not re.fullmatch(r"(?:[\w.-]+@)?[\w][\w.-]*", host)):
        raise ValueError("SSH接続名を指定してください")
    if not isinstance(repo, str) or not repo or any(ch in repo for ch in "\r\n\0"):
        raise ValueError("mini PCの作業フォルダを指定してください")
    if not isinstance(body, str) or not body.strip() or len(body) > 120 or any(ch in body for ch in "\r\n\0"):
        raise ValueError("機体構成を120文字以内で指定してください")
    if not isinstance(tag, str) or not re.fullmatch(r"[0-9a-f]{8}", tag):
        raise ValueError("駆動タグには英小文字の16進数8桁を指定してください")
    run_dir = request.get("run_dir")
    if run_dir is None:
        STORE.mkdir(parents=True, exist_ok=True)
        run = Path(tempfile.mkdtemp(prefix="ground-", dir=STORE))
    else:
        if not isinstance(run_dir, str) or not Path(run_dir).is_absolute():
            raise ValueError("試行ログの保存先に絶対パスを指定してください")
        run = Path(run_dir)
        run.mkdir(parents=True, mode=0o700, exist_ok=True)
    plan_text = json.dumps(plan, allow_nan=False) + "\n"
    with (run / "plan.json").open("x", encoding="utf-8") as stream:
        stream.write(plan_text)
    remote, idle, provenance, counts_requested = None, False, None, None
    log("接地ランナーを起動します。現地のOptionsで開始し、○または非常停止で停止します。")
    with (run / "runner.log").open("x", encoding="utf-8") as stream:
        with subprocess.Popen(command(host, LAUNCH, repo, str(cap), tag, body.strip()), text=True,
                              encoding="utf-8", errors="replace", stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
            try:
                process.stdin.write(plan_text)
                process.stdin.close()
            except BrokenPipeError:
                pass
            for line in process.stdout:
                stream.write(line)
                stream.flush()
                message = line.rstrip()
                match = RUN_LINE.fullmatch(message)
                if match:
                    remote = match[1]
                if message == IDLE_LINE:
                    idle = True
                if message in (COUNTS_LINE + "0", COUNTS_LINE + "1"):
                    counts_requested = message.endswith("1")
                if message.startswith(PROVENANCE_LINE):
                    try:
                        provenance = json.loads(message[len(PROVENANCE_LINE):])
                    except ValueError:
                        pass
                log(message)
            status = process.wait()
    collection_error = None
    if remote:
        try:
            collect_files(host, repo, remote, run)
        except (OSError, tarfile.TarError) as error:
            collection_error = str(error)
            log(collection_error)
    reason, odom = inspect_manual(run / "manual.jsonl")
    odom["encoder_counts_requested"] = counts_requested
    if reason == "float profile completed" and status == 0 and idle:
        outcome = "completed"
    elif reason and reason != "float profile completed":
        outcome = "stopped"
    elif remote or (host and status == 255):
        outcome = "unknown"
    else:
        outcome = "failed"
    if not reason:
        reason = "manual_end が取得できませんでした" if remote else "接地ランナーが試行を開始できませんでした"
    result = dict(outcome=outcome, stop_reason=reason, exit_code=status, idle_verified=idle,
                  wheel_cap_rpm=cap, run_dir=str(run), remote_run_dir=remote,
                  paths={str(p.relative_to(run)): str(p) for p in run.rglob("*") if p.is_file()},
                  collection_error=collection_error, provenance=provenance, odom=odom,
                  motion=request["motion"], direction=request["direction"],
                  rpm=request["rpm"], seconds=request["seconds"], drive_tag=tag, body=body.strip())
    result["paths"]["session.json"] = str(run / "session.json")
    (run / "session.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result
