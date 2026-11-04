"""Export verified HEX/BIN packages for Git; excludes ELF/MAP and device data."""
import argparse
import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="append", required=True,
                        help="directory name under output/firmware/releases")
    args = parser.parse_args()
    target = ROOT / "firmware/releases"
    target.mkdir(exist_ok=True)
    index_path = target / "CURRENT.json"
    index = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else dict(schema_version=1, roles={})
    for name in args.release:
        if Path(name).name != name or "/" in name or "\\" in name:
            parser.error("release must be a directory name")
        source = ROOT / "output/firmware/releases" / name
        old = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
        dest = target / name
        if dest.exists():
            raise SystemExit(f"Refusing overwrite: {dest}")
        dest.mkdir()
        artifacts = {}
        for relative, info in old["artifacts"].items():
            if Path(relative).suffix not in (".hex", ".bin"):
                continue
            p = source / relative
            assert sha(p) == info["sha256"] and p.stat().st_size == info["bytes"], p
            q = dest / relative
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, q)
            artifacts[relative] = info
        assert artifacts, name
        shutil.copyfile(source / "config.json", dest / "config.json")
        assert sha(dest / "config.json") == old["config_sha256"], name
        keys = ("schema_version", "release_id", "firmware_version", "role", "purpose",
                "hardware_profile", "hardware_revision", "created_utc", "state", "build_id",
                "embedded_build_tag", "config_version", "config_sha256", "protocol", "validation",
                "limits", "toolchain", "dependencies", "environment")
        manifest = {key: old[key] for key in keys if key in old}
        manifest.update(artifacts=artifacts, distribution="portable Git package",
                        source_commit_at_build=old.get("source_commit"),
                        built_from_dirty_worktree=old.get("dirty", True),
                        source_snapshot_sha256=old.get("snapshot_sha256"),
                        omitted="ELF/MAP, local paths, full source snapshot, device Flash/calibration and raw logs")
        (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        for filename in ("CHANGELOG.md", "ERRATA.md"):
            if (source / filename).exists():
                shutil.copyfile(source / filename, dest / filename)
        entries = [f"{sha(p)}  {p.relative_to(dest).as_posix()}" for p in sorted(dest.rglob("*")) if p.is_file()]
        (dest / "SHA256SUMS").write_text("\n".join(entries) + "\n", encoding="utf-8")
        role = old["role"]
        index["roles"][role] = dict(release_id=name, manifest=f"{name}/manifest.json",
                                    build_id=old["build_id"], state=old.get("state"))
    index["updated_utc"] = datetime.now(timezone.utc).isoformat()
    index["scope"] = "Latest recorded images; inspect validation/purpose before use. No automatic flash."
    index_path.write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"portable_releases": args.release, "index": index_path.relative_to(ROOT).as_posix()}))


if __name__ == "__main__":
    main()
