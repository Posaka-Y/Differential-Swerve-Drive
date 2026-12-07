"""Embed an occupancy map and saved trajectory data in a standalone viewer."""

import argparse
import base64
import json
import struct
import zlib
from pathlib import Path

from course_map_io import load_grid, read_metadata


def chunk(kind, data):
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


def script_json(data):
    return json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")


def export_overlay(map_path, source_view, output, calibration_path=None, label=None):
    _, settings, (x, y), resolution = read_metadata(map_path)
    width, height, pixels = load_grid(map_path, settings)
    palette = bytes(172 if i == 0 else 41 if i == 254 else 24 for i in range(256))
    pixels = pixels.translate(palette)
    rows = b"".join(b"\0" + pixels[i : i + width] for i in range(0, len(pixels), width))
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )
    data = {
        "image": "data:image/png;base64," + base64.b64encode(png).decode(),
        "x": x,
        "y": y,
        "width": width * resolution,
        "height": height * resolution,
        "label": label or f"{resolution * 1000:g} mm地図",
    }
    if calibration_path is not None:
        calibration = json.loads(calibration_path.read_text())
        data["references"] = [
            {
                "label": name,
                "point": [calibration[key]["x_m"], calibration[key]["y_m"]],
                "color": color,
                "labelOffset": offset,
            }
            for key, name, color, offset in [
                ("laser_pose", "地図作成時のLiDAR原点", "#f1d67c", 15),
                ("center_pose", "地図作成時の機体中心", "#e6eaf0", -9),
            ]
        ]

    template = Path(__file__).with_name("trajectory_viewer.html").read_text()
    start = '<script type="application/json" id="example-data">'
    _, found, remainder = source_view.read_text().partition(start)
    embedded, closed, _ = remainder.partition("</script>")
    if not found or not closed:
        raise ValueError("source viewer has no embedded trajectory data")
    data_marker = start + "null"
    map_marker = '<script type="application/json" id="example-map">'
    if template.count(data_marker) != 1 or template.count(map_marker + "null") != 1:
        raise ValueError("viewer template is missing embedded data placeholders")
    view = template.replace(data_marker, start + script_json(json.loads(embedded)))
    view = view.replace(map_marker + "null", map_marker + script_json(data))
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as destination:
        destination.write(view)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True, help="course map YAML")
    parser.add_argument(
        "--source-view",
        type=Path,
        required=True,
        help="HTML with embedded trajectory data",
    )
    parser.add_argument("--output", type=Path, required=True, help="new output HTML")
    parser.add_argument(
        "--calibration",
        type=Path,
        help="JSON with optional LiDAR/body reference markers",
    )
    parser.add_argument("--label", help="map label in the view")
    args = parser.parse_args()
    try:
        export_overlay(
            args.map, args.source_view, args.output, args.calibration, args.label
        )
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
