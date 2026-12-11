#!/usr/bin/env python3
"""Run one real-robot test from a profile JSON instead of editing code.

  .venv/bin/python tools/linux/run_profile.py manual_rc_600
  .venv/bin/python tools/linux/run_profile.py PROFILE --set drive.steer_accel_ff=1.2 --set args.central_v2_wheel_rpm=300
  .venv/bin/python tools/linux/run_profile.py PROFILE --dry-run     # validate and print the command only
  .venv/bin/python tools/linux/run_profile.py PROFILE --check       # restart Central V2 + de-energized check only

The effective profile (after --set) is saved as <run>/profile.json and handed
to canable_rc.py, which applies runner constants, C++ bridge limits, heading
hold gains and the drive G474 RAM overrides, and logs them with their digests.
Startup is the same as the earlier session scripts: one runner at a time,
Central V2 soft restart, de-energized dry check, then the operator arms with
Options. Logs are zstd-compressed (manual.jsonl.zst) unless --plain-log.
See docs/software/TEST_PROFILES.md.
"""
import argparse
import fcntl
import hashlib
import json
import os
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import logio  # noqa: E402
import tuning  # noqa: E402

PYTHON = ROOT / '.venv/bin/python'
ROS_PYTHON = [str(ROOT / '.local/ros2/run'), 'python']
RUNS = ROOT / '.local/manual-rc'
PROFILES = HERE / 'profiles'
LAUNCHER_DEFAULTS = dict(restart_central=True, dry_check=True, lidar=False, float_report=None, compress=True)
TRACKED = ('tools/linux/canable_rc.py', 'tools/linux/tuning.py', 'tools/linux/float_profile.py',
           'tools/linux/central_v2_rc.py', 'tools/linux/odom_feedback.py',
           'central_firmware/build/canable-rc/libcanable_rc_bridge.so')


def file_sha256(path):
    try:
        return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
    except OSError:
        return None


def git(*args):
    try:
        return subprocess.run(['git', '-C', str(ROOT), *args], capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def launcher_options(profile):
    options = dict(LAUNCHER_DEFAULTS)
    unknown = set(profile.get('launcher', {})) - set(options)
    if unknown:
        raise tuning.ProfileError(f'unknown launcher options: {sorted(unknown)}')
    options.update(profile.get('launcher', {}))
    for name in ('restart_central', 'dry_check', 'lidar', 'compress'):
        if type(options[name]) is not bool:
            raise tuning.ProfileError(f'launcher.{name} must be true or false')
    if options['float_report'] is not None and type(options['float_report']) is not bool:
        raise tuning.ProfileError('launcher.float_report must be true, false or null (auto)')
    return options


def runner_command(profile, run_dir, profile_path, compress):
    args = dict(profile.get('args', {}))
    tag = profile.get('drive_tag') or args.get('tag')
    if not tag:
        raise tuning.ProfileError('drive_tag is required')
    args['tag'] = tag
    output = run_dir / ('manual.jsonl.zst' if compress else 'manual.jsonl')
    return [str(PYTHON), '-u', str(HERE / 'canable_rc.py'), *tuning.argv(args),
            '--output', str(output), '--profile', str(profile_path)], output


def check_pins(profile):
    for path, expected in profile.get('pin', {}).items():
        actual = file_sha256(path)
        if actual != expected:
            raise SystemExit(f'pinned file changed: {path} sha256 {actual} != {expected}')


def ros_has_zstd():
    try:
        return subprocess.run([*ROS_PYTHON, '-c', 'import zstandard'], capture_output=True,
                              timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('profile', help='JSON path or a built-in profile name')
    parser.add_argument('--set', action='append', default=[], metavar='SECTION.NAME=VALUE',
                        help='override one value for this run only (JSON value), e.g. drive.steer_accel_ff=1.2')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--dry-run', action='store_true', help='validate and print the command; no hardware')
    mode.add_argument('--check', action='store_true', help='run the de-energized check only, restarting Central V2 by default')
    parser.add_argument('--plain-log', action='store_true', help='write manual.jsonl uncompressed')
    parser.add_argument('--label', help='extra run directory label')
    a = parser.parse_args(argv)
    profile_input = a.profile
    a.profile = Path(profile_input)
    if profile_input == a.profile.stem and not a.profile.exists():
        builtin = PROFILES / f'{profile_input}.json'
        if builtin.is_file():
            a.profile = builtin
    try:
        profile = tuning.load(a.profile)
        if a.set:
            profile = tuning.with_overrides(profile, a.set)
        options = launcher_options(profile)
    except tuning.ProfileError as exc:
        parser.error(str(exc))
    if a.check:
        options['dry_check'] = True
    compress = options['compress'] and not a.plain_log
    if compress and not logio.available():
        parser.error('zstd logs need: .venv/bin/pip install zstandard (or pass --plain-log)')
    label = '-'.join(x for x in (profile['name'], a.label) if x).replace('/', '_').replace(' ', '_')

    placeholder = Path('<run>')
    try:
        import canable_rc

        command, _ = runner_command(profile, placeholder, placeholder / 'profile.json', compress)
        canable_rc.main(command[3:], preflight_profile=profile)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))

    if a.dry_run:
        print(json.dumps(profile, indent=2, ensure_ascii=False))
        print('profile sha256', tuning.sha256(profile))
        print('drive digest  ', f'{tuning.drive_digest(tuning.drive_overrides(profile)):08x}',
              f'({len(profile.get("drive", {}))} overrides)')
        print('launcher      ', options)
        print('runner        ', shlex.join(command))
        return 0

    check_pins(profile)
    RUNS.mkdir(parents=True, exist_ok=True)
    with (RUNS / 'runner.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('another profile run holds .local/manual-rc/runner.lock')
        return run_locked(a, profile, options, compress, label)


def run_locked(a, profile, options, compress, label):
    if subprocess.run(['pgrep', '-f', r'python[^ ]* (-u )?\S*canable_rc\.py '], capture_output=True).returncode == 0:
        raise SystemExit('An RC runner is already active')

    run_dir = Path(tempfile.mkdtemp(prefix=time.strftime('%Y%m%d-%H%M%S-') + label + '-', dir=RUNS))
    profile_path = run_dir / 'profile.json'
    profile_path.write_text(json.dumps(profile, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    command, output = runner_command(profile, run_dir, profile_path, compress)
    config = dict(profile=a.profile.as_posix(), name=profile['name'], sha256=tuning.sha256(profile),
                  overrides=a.set, drive_tag=profile.get('drive_tag'),
                  drive_digest=f'{tuning.drive_digest(tuning.drive_overrides(profile)):08x}',
                  git_commit=git('rev-parse', 'HEAD'), git_dirty=bool(git('status', '--porcelain', '--untracked-files=no')),
                  files={path: file_sha256(path) for path in TRACKED}, command=command, launcher=options,
                  started_utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()))
    (run_dir / 'run_config.json').write_text(json.dumps(config, indent=2, ensure_ascii=False) + '\n')
    print(f'== profile run logs: {run_dir.relative_to(ROOT)}', flush=True)

    env = dict(os.environ, PYTHONPATH=str(HERE))
    if options['restart_central']:
        subprocess.run([str(HERE / 'central_v2_restart.sh'), str(run_dir)], check=True, cwd=ROOT)
        time.sleep(2)
    if options['dry_check']:
        (run_dir / 'dry').mkdir()
        subprocess.run([str(PYTHON), str(HERE / 'central_v2_dry_check.py'), str(run_dir / 'dry'),
                        '--drive-tag', command[command.index('--tag') + 1]], check=True, cwd=ROOT, env=env)
    if a.check:
        return 0

    lidar = None
    if options['lidar']:
        lidar_name = 'lidar.jsonl.zst' if compress and ros_has_zstd() else 'lidar.jsonl'
        if compress and lidar_name == 'lidar.jsonl':
            print('== ROS python lacks zstandard; lidar.jsonl stays uncompressed', flush=True)
        lidar = subprocess.Popen([*ROS_PYTHON, str(HERE / 'lidar_wall_capture.py'), '--output', str(run_dir / lidar_name)],
                                 cwd=ROOT, stdout=(run_dir / 'lidar.out').open('w'), stderr=subprocess.STDOUT,
                                 start_new_session=True)
    status = 0
    runner = None
    try:
        with (run_dir / 'console.log').open('w') as console:
            runner = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
            for line in runner.stdout:
                sys.stdout.write(line)
                sys.stdout.flush()
                console.write(line)
            status = runner.wait()
    except KeyboardInterrupt:
        if runner is None:
            raise
        runner.send_signal(signal.SIGINT)
        status = runner.wait()
    finally:
        if lidar is not None:
            os.killpg(lidar.pid, signal.SIGINT)
            try:
                lidar.wait(10)
            except subprocess.TimeoutExpired:
                os.killpg(lidar.pid, signal.SIGKILL)
    report = options['float_report']
    if report is None:
        report = bool(profile.get('args', {}).get('float_profile'))
    if report and logio.exists(output):
        subprocess.run([str(PYTHON), str(HERE / 'float_bench_report.py'), str(output),
                        '--json', str(run_dir / 'float-report.json')], cwd=ROOT, env=env)
    sizes = {p.name: p.stat().st_size for p in run_dir.iterdir() if p.is_file()}
    print(f'== run finished status={status} logs={run_dir.relative_to(ROOT)} '
          f'manual={sizes.get(output.name, 0)} B', flush=True)
    return status


if __name__ == '__main__':
    sys.exit(main())
