"""Prepare an offline, projector-only archive after all movie checks have passed."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from edit import CUTS, FPS, FULL, SHORT
from story import SHOTS


def read(f):
    return json.loads(f.read_text())


def sha(f):
    with f.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def package(work, out):
    verified = []
    files = [out / "title.png"]
    for key, (_, file, edits) in CUTS.items():
        result = read(work / f"qa-{key}.json")
        path = out / file
        if (
            sha(path) != result["sha256"]
            or result["frames"] != sum(n for _, _, n in edits)
            or result["file"] != file
            or result["fps"] != FPS
        ):
            raise ValueError(f"verification no longer matches {file}")
        verified.append(result)
        files.append(path)
    checks = read(work / "blender-validation.json")
    assert [row["shot"] for row in checks] == list(SHOTS)
    assert sum(row["frames"] for row in checks) == sum(n for _, _, n in FULL)
    assert sum(n for _, _, n in SHORT) == 30 * FPS
    main = read(work / "tuned.json")
    ref = read(work / "reference.json")
    other = read(work / "offset.json")
    grid = read(work / "parallel.json")
    assert main["contract"] == ref["contract"] == other["contract"] == grid["contract"]
    assert len(grid["rows"]) == 48
    compact = {
        "movies": verified,
        "title_sha256": sha(files[0]),
        "drive": {
            "contract": main["contract"],
            "runs": [
                {k: run[k] for k in ("batch", "lane", "gyro_hz", "trace_sha256", "lane_input", "score")}
                for run in (ref, main, other)
            ],
        },
        "parallel": {
            "batch": grid["source"],
            "sha256": grid["sha256"],
            "runs": len(grid["rows"]),
            "reached": sum(row["finished"] for row in grid["rows"]),
            "passed": sum(row["success"] for row in grid["rows"]),
        },
        "opening": read(work / "opening.json"),
        "scene_validation": checks,
    }
    (out / "verification.json").write_text(json.dumps(compact, indent=2) + "\n")
    # The archive is for the room PC. Do not include raw traces, the CAD or host paths.
    sheet = (out / "README.md").read_text()
    speech = sheet.split("## 30秒で話すなら\n\n> ", 1)[1].split("\n\n", 1)[0]
    lines = sheet.split("## 本編の話しどころ", 1)[1].split("## 試験の出典", 1)[0].splitlines()
    guide = [
        "差動スワーブ　OB会上映用",
        "",
        "動画はすべて日本語字幕付き・音声なしです。解凍して再生してください。",
        "",
    ]
    for item in verified:
        title = next(title for title, filename, _ in CUTS.values() if filename == item["file"])
        guide.append(f"{item['file']}    {item['seconds']:g}秒    {title.split(' | ')[-1]}")
    guide.extend(
        ["title.png    上映前のタイトル画面", "", "30秒で話すなら", "", speech, "", "本編の話しどころ", ""]
    )
    for line in lines:
        if line.startswith("| ") and line[2].isdigit():
            _, clock, text, _ = line.split("|")
            guide.append(clock.strip() + "　" + text.strip())
    guide.extend(
        [
            "",
            "走行はIsaac Labのシミュレーションです。数値は各試行の結果で、実機の達成値ではありません。",
            "競技映像は開幕の押し出しを箱形車体で計算し、以降の車体とアームは計画軌道を再生しています。",
            "保持中の球は先端位置に拘束し、解放後の落下・反発はPhysXで計算しました。",
        ]
    )
    with TemporaryDirectory(dir=out) as directory:
        target = Path(directory) / "swerve-screening.zip"
        with ZipFile(target, mode="w", compression=ZIP_STORED) as zipout:
            for path in files:
                zipout.write(path, arcname=path.name)
            zipout.writestr(
                "上映メモ.txt", ("\r\n".join(guide) + "\r\n").encode("utf-8-sig"), compress_type=ZIP_DEFLATED
            )
        with ZipFile(target) as check:
            if check.testzip() is not None:
                raise ValueError("damaged archive")
            for path in files:
                assert hashlib.sha256(check.read(path.name)).hexdigest() == sha(path)
            assert len([line for line in guide if line[:1].isdigit() and ":" in line[:5]]) == 8
        print(f"{target.name}   {target.stat().st_size / 1e6:.1f} MB   {len(files) + 1} files")
        target.replace(out / target.name)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    package(args.work, args.output)
