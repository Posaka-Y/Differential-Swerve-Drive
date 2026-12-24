# /// script
# requires-python = ">=3.11"
# dependencies = ["mcap", "numpy", "scipy", "pyyaml"]
# ///
"""Read-only first pass. Run from the repository root with uv run tools/review_log.py ID."""
import argparse
import hashlib
import json
import re
import subprocess
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def roots():
    common = subprocess.check_output(
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT, text=True
    ).strip()
    return {ROOT / ".local", Path(common).parent / ".local"}


def resolve(key, locations):
    if Path(key).exists():
        return Path(key).resolve()
    found = set()
    for local in locations:
        if key == "upper-r":
            found.update(p.resolve() for p in (local / "firmware/tests").glob("*upper-sysid/r_basic")
                         if (p / "run_manifest.json").is_file())
        elif re.fullmatch(r"(?:\d{8}_)?\d{6}", key):
            for folder in (local / "logs", local / "firmware/tests"):
                for p in folder.glob(f"*{key}*"):
                    if p.is_dir() and re.search(rf"(?<!\d){key}(?!\d)", p.name):
                        found.add(p.resolve())
    if len(found) != 1:
        raise ValueError(f"{key}: 候補{len(found)}件。試験パスを指定してください。{sorted(map(str, found))}")
    return found.pop()


def unsealed(path):
    from tools.trial_diagnostics.report import sealed
    for p in (path, *path.parents):
        if p.name and sealed(p):
            raise ValueError("封印ログは対象外")
    return path


def upper(folder, out):
    from tools.upper_sysid_r_diagnosis import diagnose
    meta = json.loads((folder / "run_manifest.json").read_text())
    if meta.get("suite") != "r-basic":
        raise ValueError("上半身の自動同定は r-basic のみ対応")
    archive = ROOT / "output/handoff/ob-demo-20261219"
    ref = json.loads((archive / "manifest.json").read_text())["roles"]["upper"]
    if (meta.get("firmware_tag") != "0x" + ref["recorded_id"]
            or hashlib.sha256((archive / ref["reference"]).read_bytes()).hexdigest() != ref["sha256"]):
        raise ValueError("R収録版または保存BINが参照版と不一致")
    report = diagnose(folder)
    if report["overflow_captures"]:
        clean = diagnose(folder, exclude_overflow=True)
        if clean["holdout"] != report["holdout"]:
            raise ValueError("検証区間が変化したため比較不可")
        report["clean_train"] = clean["train"]
        report["clean_candidate"] = clean["candidate"]
    report["firmware_tag"] = meta.get("firmware_tag")
    (out / "upper.json").write_text(json.dumps(report, indent=2, allow_nan=False))
    print("上半身R", report["firmware_tag"], "core", report["core_sha256_12"],
          "未学習", len(report["holdout"]), "overflow", report["overflow_captures"])
    for name in ("baseline", "candidate", "clean_candidate"):
        if name not in report:
            continue
        row = report[name]
        print(name, f"{row['pos_rmse_mm']:.3f} mm / {row['vel_rmse_mm_s']:.3f} mm/s",
              "モデル判定", row["gate_pass"])


def capture(folder, session, out=None):
    path = folder / "fullrate/fullrate_capture.json"
    if not path.exists():
        return "fullrate メタデータなし"
    meta = json.loads(path.read_text())
    if not session or meta.get("binding") != session:
        return "fullrate 照合保留（boot/epoch 不一致または不明）"
    if out is not None and (path.parent / "fullrate.index").exists():
        from tools.fullrate.tx_windows import packets, report as tx_report
        try:
            table = tx_report(packets(path.parent), session)
            if table:
                (out / "tx_windows.txt").write_text(table)
                print("送信・停止窓", out / "tx_windows.txt")
        except (OSError, ValueError, struct.error) as exc:
            print("送信窓は照合保留", exc)
    return (f"中央 {meta.get('central_tag')} boot/epoch {session} "
            f"USB dropped_batches={meta.get('dropped_batches')} error={meta.get('error')}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", help="試験パス、HHMMSS、YYYYMMDD_HHMMSS、upper-r")
    parser.add_argument("--baseline")
    parser.add_argument("--spec", type=Path)
    args = parser.parse_args()
    locations = roots()
    path = unsealed(resolve(args.trial, locations))
    root = ROOT / "tmp/log-review"
    root.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix=path.stem+"-", dir=root))
    print("入力", path, "\n出力", out, flush=True)
    if path.suffix == ".mcap" or any(path.rglob("*.mcap")):
        from tools.bagpack.evaluate import evaluate
        baseline = unsealed(resolve(args.baseline, locations)) if args.baseline else None
        report = evaluate(path, out, spec=args.spec, baseline=baseline, sysid=False)
        folder = path.parent if path.is_file() else path
        if (folder / "metadata.yaml").exists():
            folder = folder.parent
        note = capture(folder, report.get("session"), out)
        (out / "capture.txt").write_text(note+"\n")
        print(note)
        print((out / "eval_report.md").read_text())
        if (folder / "result.json").exists() and (folder / "bag").is_dir():
            from tools.trial_diagnostics.report import analyze, summarize
            print(summarize(analyze(folder, out / "diagnostics")))
    elif args.baseline or args.spec:
        parser.error("--baseline / --spec はMCAP専用")
    elif any((path / name).exists() for name in ("rc.jsonl", "manual.jsonl", "counts.jsonl")):
        for cmd in (["summary", path, "--out", out], ["events", path]):
            subprocess.run([sys.executable, "-m", "tools.runlog", *cmd], cwd=ROOT, check=True)
        print((out / "summary.md").read_text())
    elif (path / "run_manifest.json").exists():
        upper(path, out)
    else:
        raise ValueError("対応する記録なし。入力形式と収録完了を確認してください")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
