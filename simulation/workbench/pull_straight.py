"""Fetch a finished mini PC straight run using OpenSSH SFTP and evaluate it locally."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / ".local/sim-real-lab/straight"


def collect(host, remote_dir, evaluator, store):
    if not re.fullmatch(r"(?:[\w.-]+@)?[\w][\w.-]*", host) or host.startswith("-"):
        raise ValueError("Use an SSH config alias or user@hostname")
    if not remote_dir or any(c in remote_dir for c in '\n\r\x00"\\*?[]'):
        raise ValueError("Invalid remote run directory")
    sys.path.insert(0, str(evaluator.resolve()))
    from trajectory_evaluate import evaluate, jsonl

    store.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=store) as scratch:
        folder = Path(scratch)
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
        names = set(transfer(enter + "ls -1\n"))
        pairs = [("straight-drive.jsonl", "straight-lidar.jsonl"), ("roundtrip.jsonl", "lidar.jsonl")]
        files = next((pair for pair in pairs if names.issuperset(pair)), None)
        if files is None:
            raise ValueError("指定フォルダに直動・LiDARログの組がありません")
        transfer(enter + "".join(f"get {name}\n" for name in files))
        drive, lidar = (folder / name for name in files)
        if not any(r.get("event") == "straight_end" for r in jsonl(drive)):
            raise ValueError("straight_end がありません。試験終了後に再取得してください")
        report = evaluate(drive, lidar)
        hashes = {}
        for name in files:
            with (folder / name).open("rb") as stream:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(chunk)
                hashes[name] = digest.hexdigest()
        evaluator_hashes = {name: hashlib.sha256((evaluator / name).read_bytes()).hexdigest()
                            for name in ("trajectory_evaluate.py", "local_pose.py", "lidar_front_profile.py")}
        report["simsync"] = dict(source="mini PC", sha256=hashes, evaluator_sha256=evaluator_hashes)
        (folder / "evaluation.json").write_text(json.dumps(report, allow_nan=False))
        key = hashlib.sha256(json.dumps(report["simsync"], sort_keys=True).encode()).hexdigest()
        destination = store / key
        try:
            folder.rename(destination)
        except OSError:
            if not (destination / "evaluation.json").is_file():
                raise
        return destination / "evaluation.json"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("remote_dir", help="absolute path or path relative to the SSH login directory")
    parser.add_argument("--evaluator-dir", type=Path, default=ROOT / "tools/linux")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(collect(args.host, args.remote_dir, args.evaluator_dir, STORE))
    except (OSError, ValueError, subprocess.CalledProcessError, ImportError) as error:
        parser.exit(1, f"{error}\n")
