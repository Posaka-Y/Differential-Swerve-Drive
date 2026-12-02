"""Run the existing supervised mini PC session, then package its logs for SimSync."""
import argparse
from datetime import datetime
import gzip
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid

from pull_straight import ROOT, STORE, collect_local, digest, select


def archive(run, parent):
    parent.mkdir(parents=True, exist_ok=True)
    files = select({p.name for p in run.iterdir() if p.is_file()})
    destination = parent / run.name
    with tempfile.TemporaryDirectory(dir=parent) as temp:
        stage = Path(temp) / "run"
        stage.mkdir()
        for name in files:
            if name.endswith(".jsonl"):
                with (run / name).open("rb") as src, (stage / (name + ".gz")).open("wb") as dst:
                    with gzip.GzipFile(filename="", fileobj=dst, mode="wb", mtime=0) as compressed:
                        shutil.copyfileobj(src, compressed)
            else:
                shutil.copyfile(run / name, stage / name)
        if destination.exists():
            if ({p.name: digest(p) for p in stage.iterdir()} !=
                    {p.name: digest(p) for p in destination.iterdir() if p.is_file()}):
                raise ValueError(f"同名の別ログがあります: {destination}")
        else:
            stage.rename(destination)
    return destination


def start(args):
    repo = args.repo.resolve()
    base = repo / ".local/simsync"
    launcher = base / "run.sh"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.name):
        raise ValueError("試行名には英数字、ハイフン、下線を指定してください")
    plan = args.plan.resolve(strict=True)
    json.loads(plan.read_text())
    if not all(map(math.isfinite, (args.wall_m, args.normal_deg))) or args.wall_m <= 0:
        raise ValueError("実測した右壁距離・法線を指定してください")
    name = args.name + "-" + uuid.uuid4().hex[:8]
    metadata = dict(started=datetime.now().astimezone().isoformat(), plan_sha256=digest(plan),
                    launcher_sha256=digest(launcher), wall_m=args.wall_m, normal_deg=args.normal_deg,
                    control_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip(),
                    control_files={p.name: digest(p) for p in (repo / "tools/linux").glob("*.py")})
    print(f"現地ランナーを起動します。試行名 {name}　停止は手元の○／非常停止", flush=True)
    plan_arg = os.path.relpath(plan, repo)
    result = subprocess.run([str(launcher), name, plan_arg, str(args.wall_m), str(args.normal_deg)], cwd=repo)
    matches = [p for p in base.glob("*_" + name) if p.is_dir()]
    if len(matches) != 1:
        raise ValueError(f"ランナー終了値 {result.returncode}。{base} で試行 {name} のログを確認してください")
    run, = matches
    metadata.update(ended=datetime.now().astimezone().isoformat(), launcher_exit=result.returncode)
    (run / "session.json").write_text(json.dumps(metadata, indent=2) + "\n")
    print(f"実機ログ {run}", flush=True)
    return run, result.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    launch = sub.add_parser("start", help="mini PC の現地ランナーを1回実行")
    launch.add_argument("name")
    launch.add_argument("plan", type=Path)
    launch.add_argument("wall_m", type=float)
    launch.add_argument("normal_deg", type=float)
    launch.add_argument("--repo", type=Path, default=Path.cwd(), help="現地の運転checkout")
    done = sub.add_parser("finish", help="取得済みの試行を保存・再評価")
    done.add_argument("run", type=Path)
    for command in (launch, done):
        command.add_argument("--log-root", type=Path, help="圧縮ログの保存先（ログ用worktree等）")
        command.add_argument("--evaluator-dir", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.command == "start":
            run, status = start(args)
            evaluator = args.repo / "tools/linux"
        else:
            run, status = args.run.resolve(), 0
            evaluator = ROOT / "tools/linux"
        if args.log_root:
            print("Git用ログ", archive(run, args.log_root), flush=True)
        print("評価", collect_local(run, args.evaluator_dir or evaluator, STORE))
        return status
    except (OSError, ValueError, ImportError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
