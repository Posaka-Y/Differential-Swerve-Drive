"""Composite the timed Japanese captions and encode portable 1080p H.264 files."""

import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from PIL import Image
from story import FPS, SHOTS
from titles import H, Titles, W

# (label, first included frame, count). The short cut shows all four releases.
SHORT = [
    ("cover", 16, 66),
    ("module", 9, 60),
    ("cross", 1, 330),
    ("pickup", 47, 75),
    ("lift", 12, 57),
    ("drop", 40, 60),
    ("red09", 9, 58),
    ("red10", 4, 58),
    ("red11", 31, 69),
    ("finale", 46, 67),
]
assert sum(length for _, _, length in SHORT) == 30 * FPS
FULL = [(name, 1, shot.frames) for name, shot in SHOTS.items()]
DRIVE = [item for item in FULL if SHOTS[item[0]].source != "opening"]
FIELD = [item for item in FULL if SHOTS[item[0]].source == "opening"]
CUTS = {
    "full": ("OB会 | 差動スワーブの8の字走行と球回収", "swerve-ob.mp4", FULL),
    "short": ("差動スワーブ | 30秒ダイジェスト", "swerve-30s.mp4", SHORT),
    "drive": (
        "差動スワーブ | 8の字走行",
        "01-figure-eight.mp4",
        [x for x in DRIVE if x[0] not in ("cover", "parallel")],
    ),
    "field": ("差動スワーブ | 開幕4球の回収", "02-opening.mp4", FIELD),
    "parallel": ("差動スワーブ | 48走の比較", "03-parallel.mp4", [x for x in DRIVE if x[0] == "parallel"]),
}
MARKERS = {
    "cover": "差動スワーブ",
    "module": "駆動と操舵",
    "parallel": "48走の並列試験",
    "baseline": "基準設定",
    "cross": "8の字走行",
    "offset": "静止後の位置差",
    "clear": "開幕4球",
    "pickup": "1球目の回収",
    "second": "2球目",
    "third": "3球目",
    "around": "4球目",
    "finale": "収納の確認",
}


def source(work, label, frame):
    return work / "frames" / label / f"f{frame:04d}.png"


def compose(work, titles, label, frame, short=False):
    with Image.open(source(work, label, frame)) as raw:
        assert raw.size == (W, H)
        back = raw.convert("RGBA")
    return Image.alpha_composite(back, titles.overlay(label, frame, short)).convert("RGB")


def chapters(title, items):
    out = [";FFMETADATA1", f"title={title}"]
    markers, count = [], 0
    for label, start, n in items:
        if label in MARKERS:
            markers.append((count, MARKERS[label]))
        count += n
    if items != SHORT:
        for (begin, name), (end, _) in zip(markers, markers[1:] + [(count, "")]):
            out.extend(("[CHAPTER]", f"TIMEBASE=1/{FPS}", f"START={begin}", f"END={end}", f"title={name}"))
    return "\n".join(out) + "\n"


def encode(work, destination, titles, cut):
    title, filename, items = CUTS[cut]
    for label, start, count in items:
        assert start + count - 1 <= SHOTS[label].frames
        for f in range(start, start + count):
            if not source(work, label, f).is_file():
                raise FileNotFoundError(source(work, label, f))
    with TemporaryDirectory(dir=work) as temp:
        metadata = Path(temp) / "chapters.txt"
        metadata.write_text(chapters(title, items))
        result = Path(temp) / filename
        cmd = [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-nostdin",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{W}x{H}",
            "-r",
            str(FPS),
            "-i",
            "pipe:0",
            "-f",
            "ffmetadata",
            "-i",
            str(metadata),
            "-map",
            "0:v:0",
            "-map_metadata",
            "1",
            "-map_chapters",
            "1",
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-threads",
            "6",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            "-profile:v",
            "high",
            "-level",
            "4.1",
            "-x264-params",
            "colorprim=bt709:transfer=bt709:colormatrix=bt709",
            "-maxrate",
            "32M",
            "-bufsize",
            "40M",
            "-vf",
            "scale=out_color_matrix=bt709:out_range=tv,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
            "-movflags",
            "+faststart",
            str(result),
        ]
        with subprocess.Popen(cmd, stdin=subprocess.PIPE) as proc:
            for label, start, count in items:
                print(filename, label, start, count, flush=True)
                for f in range(start, start + count):
                    image = compose(work, titles, label, f, cut == "short")
                    proc.stdin.write(image.tobytes())
            proc.stdin.close()
            if proc.wait():
                raise RuntimeError("video encoding failed")
        result.replace(destination / filename)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("work", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("cut", nargs="+", choices=["cover", *CUTS])
    args = ap.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    titles = Titles(args.work)
    for part in args.cut:
        if part == "cover":
            compose(args.work, titles, "cover", 28).save(args.output / "title.png")
        else:
            encode(args.work, args.output, titles, part)
