"""Read-only discovery of the existing mini PC operating checkout and recorded setup."""
import json
from pathlib import Path
import re
import shlex
import subprocess

from experiment import ROOT, STORE


HOST_NAME = re.compile(r"(?:[\w][\w.-]*@)?[\w][\w.-]*", re.ASCII)
ARCHIVE = "origin/logs/2026-12-02-ground"
DISTANCE = ("wall_m", "normal_deg", "launcher_drive_tag", "launcher_sha256")
PROBE = r"""
import hashlib
import json
from pathlib import Path
import sys

expected = Path.home() / "Desktop/Differential-Swerve-Drive"
previous = Path(sys.argv[1]) if sys.argv[1] else expected
for path in dict.fromkeys((previous, expected)):
    shell = path / "tools/linux/float_bench_session.sh"
    if not (path / ".git").exists() or not shell.is_file():
        continue
    records = path / ".local/manual-rc"
    try:
        recent = sorted(records.glob("*/run_config.json"), reverse=True)[:24]
    except OSError:
        recent = []
    last = None
    for item in recent:
        try:
            if item.is_symlink() or item.stat().st_size > 65536:
                continue
            data = json.loads(item.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            last = dict(data=data, run=item.parent.name)
            break
    if sys.argv[2] == "local" and not last:
        continue
    launcher = path / ".local/simsync/run.sh"
    digest = (hashlib.sha256(launcher.read_bytes()).hexdigest()
              if launcher.is_file() and launcher.stat().st_size <= 1048576 else None)
    reviewed = {}
    manifest = path / ".local/sim-real-lab/motion-session.json"
    try:
        if manifest.is_file() and manifest.stat().st_size <= 65536:
            site_config = json.loads(manifest.read_text())
            if (isinstance(site_config, dict) and site_config.get("repo") == str(path.resolve())):
                for field in ("wall_m", "normal_deg", "launcher_drive_tag", "launcher_sha256"):
                    if field in site_config:
                        reviewed[field] = site_config[field]
    except (OSError, ValueError):
        pass
    print(json.dumps(dict(repo=str(path.resolve()), last=last,
                          launcher_sha256=digest, reviewed_distance=reviewed), ensure_ascii=False))
    break
"""


def _read(path):
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _ssh_alias(store):
    candidate_paths = (
        store / "straight-ssh.json",
        Path.home() / "Desktop/Differential-Swerve-Drive/.local/sim-real-lab/straight-ssh.json",
    )
    for path in candidate_paths:
        host = _read(path).get("host")
        if isinstance(host, str) and HOST_NAME.fullmatch(host):
            return host
    return "simsync-minipc"


def _probe(host, repo, *, local_proof_required):
    python = ["python3", "-I", "-c", PROBE, repo, "local" if local_proof_required else "site"]
    if host:
        ssh = ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=3", "-oStrictHostKeyChecking=yes",
               "-oUpdateHostKeys=no", "-oControlMaster=no", "-oControlPath=none", "-oPermitLocalCommand=no"]
        identity = Path.home() / ".ssh/id_ed25519_simsync"
        if identity.is_file():
            ssh += ["-i", str(identity)]
        command = [*ssh, host, shlex.join(python)]
    else:
        command = python
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=6)
    except (OSError, subprocess.TimeoutExpired):
        return {}, "timeout"
    if result.returncode:
        error = result.stderr.lower()
        if "resolve hostname" in error:
            return {}, "hostname"
        if "host key" in error:
            return {}, "identity"
        return {}, "unreachable"
    try:
        observed = json.loads(result.stdout)
        if isinstance(observed, dict) and Path(observed.get("repo", "")).is_absolute():
            return observed, ""
    except (TypeError, ValueError):
        pass
    return {}, "checkout"


def _archive_config(repo):
    git = ["git", "-C", str(repo)]
    try:
        commit = subprocess.check_output([*git, "rev-parse", "--verify", ARCHIVE + "^{commit}"],
                                         stderr=subprocess.DEVNULL, text=True, timeout=2).strip()
        names = subprocess.check_output([*git, "ls-tree", "-r", "--name-only", commit],
                                         stderr=subprocess.DEVNULL, text=True, timeout=2)
        paths = sorted((p for p in names.splitlines() if p.startswith("logs/2026-12-02-ground/runs/")
                        and p.endswith("/run_config.json")), reverse=True)
        if paths:
            data = json.loads(subprocess.check_output([*git, "cat-file", "blob", f"{commit}:{paths[0]}"],
                                                       stderr=subprocess.DEVNULL, text=True, timeout=2))
            if isinstance(data, dict):
                return dict(data=data, run=Path(paths[0]).parent.name, source="archive")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def _recorded(last):
    if not isinstance(last, dict) or not isinstance(last.get("data"), dict):
        return {}
    data = last["data"]
    fields = {}
    body = data.get("configuration") or data.get("body")
    if isinstance(body, str) and 0 < len(body.strip()) <= 120 and not any(c in body for c in "\0\r\n"):
        fields["body"] = body.strip()
    tag = data.get("drive_tag")
    if isinstance(tag, str) and re.fullmatch(r"[a-fA-F0-9]{8}", tag):
        fields["drive_tag"] = tag.lower()
    return fields


def discover(store=STORE, repo=ROOT):
    """Return an unsaved preview and identify recorded setup values explicitly."""
    saved = _read(store / "motion-session.json")
    previous = saved.get("repo", "")
    if not isinstance(previous, str) or not Path(previous).is_absolute():
        previous = ""
    host = saved.get("host")
    if not isinstance(host, str) or (host and not HOST_NAME.fullmatch(host)):
        host = _ssh_alias(store)
    if host:
        observed, failure = _probe(host, previous, local_proof_required=False)
        if not observed:
            local, _ = _probe("", "", local_proof_required=True)
            if local:
                observed, host = local, ""
    else:
        observed, failure = _probe("", previous, local_proof_required=not previous)

    recorded = observed.get("last") or _archive_config(repo)
    recorded_fields = _recorded(recorded)
    recorded_label = None
    if recorded_fields:
        source = "保存済みアーカイブ" if recorded.get("source") == "archive" else "mini PCの試験ログ"
        recorded_label = f"{source}の最終記録（{recorded.get('run', '日時不明')}）。現在の機体と駆動版は現地で確認してください。"
    if not observed:
        reasons = {
            "hostname": "mini PCの接続名を解決できませんでした。",
            "timeout": "接続先から応答がありませんでした。",
            "identity": "mini PCのSSH接続先を照合できませんでした。",
            "checkout": "足回り試験が入った運転フォルダを確認できませんでした。",
        }
        reason = reasons.get(failure, "mini PCに接続できませんでした。")
        draft = {"host": host, **recorded_fields}
        message = reason + " mini PCでSimSyncを開いて再度探すと、その端末の設定を確認できます。"
        if saved:
            message += " 現在の保存設定を表示しています。"
            draft = {}
        return dict(config=None, draft=draft, message=message, recorded=recorded_label)

    same_checkout = observed["repo"] == previous and host == saved.get("host")
    preview = {"host": host, "repo": observed["repo"], **recorded_fields}
    if same_checkout:
        for key in ("body", "drive_tag", "site_id", "test_stage", "drive_origin", "drive_polarity"):
            if key in saved:
                preview.setdefault(key, saved[key])
    from distance_session import validate_distance_installation
    reviewed = observed.get("reviewed_distance") or {}
    for candidate in (saved if same_checkout else {}, reviewed):
        digest = candidate.get("launcher_sha256")
        if not isinstance(digest, str) or digest.lower() != observed.get("launcher_sha256"):
            continue
        try:
            validate_distance_installation({**preview, **candidate, "body": preview.get("body"),
                                            "drive_tag": candidate.get("launcher_drive_tag")})
        except ValueError:
            continue
        preview.update({key: candidate[key] for key in DISTANCE})
        break
    message = "mini PCの運転フォルダを確認しました。内容を確認して保存してください。"
    if same_checkout and saved.get("launcher_sha256") and "launcher_sha256" not in preview:
        message += " 距離往復のランナーを照合できなかったため、候補には時間指定試験の設定を表示しています。"
    return dict(config=preview, draft=preview, message=message, recorded=recorded_label)
