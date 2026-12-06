"""Collect and evaluate a finished straight session from SFTP, Git or a local folder."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / ".local/sim-real-lab/straight"
PAIRS = (("straight-drive.jsonl", "straight-lidar.jsonl"), ("roundtrip.jsonl", "lidar.jsonl"))
OPTIONAL = ("plan.json", "session.json")


def select(names):
    for pair in PAIRS:
        files = [next((n for n in (base, base + ".gz") if n in names), None) for base in pair]
        if all(files):
            return files + [n for n in OPTIONAL if n in names]
    raise ValueError("指定フォルダに直動・LiDARログの組がありません")


def digest(path):
    with path.open("rb") as stream:
        h = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
        return h.hexdigest()


def finish(fetch, evaluator, store):
    sys.path.insert(0, str(evaluator.resolve()))
    from trajectory_evaluate import evaluate, jsonl
    store.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=store) as scratch:
        folder = Path(scratch)
        files = fetch(folder)
        drive, lidar = (folder / name for name in files[:2])
        if not any(r.get("event") == "straight_end" for r in jsonl(drive)):
            raise ValueError("straight_end がありません。元ログを保管し、終了状態を確認してください")
        report = evaluate(drive, lidar)
        hashes = {name: digest(folder / name) for name in files}
        dependencies = ("trajectory_evaluate.py", "local_pose.py", "lidar_front_profile.py")
        report["simsync"] = dict(source="mini PC", sha256=hashes,
                                 evaluator_sha256={name: digest(evaluator / name) for name in dependencies})
        key = hashlib.sha256(json.dumps(report["simsync"], sort_keys=True).encode()).hexdigest()
        (folder / "evaluation.json").write_text(json.dumps(report, allow_nan=False))
        destination = store / key
        try:
            folder.rename(destination)
        except OSError:
            if not (destination / "evaluation.json").is_file():
                raise
        return destination / "evaluation.json"


def collect(host, remote_dir, evaluator, store):
    if not re.fullmatch(r"(?:[\w.-]+@)?[\w][\w.-]*", host) or host.startswith("-"):
        raise ValueError("Use an SSH config alias or user@hostname")
    if not remote_dir or any(c in remote_dir for c in '\n\r\x00"\\*?[]'):
        raise ValueError("Invalid remote run directory")

    def fetch(folder):
        identity = Path.home() / ".ssh/id_ed25519_simsync"
        key_args = ["-i", str(identity)] if identity.is_file() else []
        def transfer(batch):
            result = subprocess.run(["sftp", *key_args, "-oBatchMode=yes", "-oConnectTimeout=8",
                                     "-oServerAliveInterval=15", "-oServerAliveCountMax=3", "-b", "-", host],
                                    cwd=folder, input=batch, text=True, capture_output=True)
            if result.returncode:
                raise ValueError(result.stderr.strip() or "SFTP transfer failed")
            return result.stdout.splitlines()

        enter = f'cd "{remote_dir}"\n'
        files = select(set(transfer(enter + "ls -1\n")))
        transfer(enter + "".join(f"get {name}\n" for name in files))
        return files
    return finish(fetch, evaluator, store)


def collect_git(ref, directory, evaluator, store, repo=ROOT):
    git = ["git", "-C", str(repo)]
    commit = subprocess.check_output([*git, "rev-parse", "--verify", "--end-of-options",
                                      ref + "^{commit}"], text=True).strip()
    tree = commit + ":" + directory.strip("/")
    def fetch(folder):
        names = subprocess.check_output([*git, "ls-tree", "-z", "--name-only", tree]).split(b"\0")
        files = select({os.fsdecode(n) for n in names})
        for name in files:
            with (folder / name).open("wb") as out:
                subprocess.run([*git, "cat-file", "blob", commit + ":" + "/".join(
                    filter(None, (directory.strip("/"), name)))], stdout=out, check=True)
        return files
    return finish(fetch, evaluator, store)


def collect_local(directory, evaluator, store):
    def fetch(folder):
        files = select({p.name for p in directory.iterdir() if p.is_file()})
        for name in files:
            shutil.copyfile(directory / name, folder / name)
        return files
    return finish(fetch, evaluator, store)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", nargs="?", help="SSH host (default mode)")
    parser.add_argument("directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--git", metavar="REF", help="read a fetched Git reference")
    mode.add_argument("--local", action="store_true")
    parser.add_argument("--evaluator-dir", type=Path, default=ROOT / "tools/linux")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.git:
            report = collect_git(args.git, args.directory, args.evaluator_dir, STORE)
        elif args.local:
            report = collect_local(Path(args.directory), args.evaluator_dir, STORE)
        elif args.host:
            report = collect(args.host, args.directory, args.evaluator_dir, STORE)
        else:
            parser.error("SSH host, --git REF or --local required")
        print(report)
    except (OSError, ValueError, subprocess.CalledProcessError, ImportError) as error:
        parser.exit(1, f"{error}\n")
