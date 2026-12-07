"""Fill unknown baseline cells with observations from a same-grid map."""

import argparse
import json
from pathlib import Path

from course_map_io import load_grid, read_metadata, write_map


def merge_maps(baseline, extension, output):
    metadata, settings, origin, resolution = read_metadata(baseline)
    _, other_settings, other_origin, other_resolution = read_metadata(extension)
    width, height, old = load_grid(baseline, settings)
    other_width, other_height, new = load_grid(extension, other_settings)
    if (width, height, origin, resolution) != (
        other_width,
        other_height,
        other_origin,
        other_resolution,
    ):
        raise ValueError(
            "baseline and extension must share dimensions, origin and resolution"
        )
    for key in ("mode", "negate", "occupied_thresh", "free_thresh"):
        if settings.get(key) != other_settings.get(key):
            raise ValueError(f"baseline and extension disagree on {key}")

    combined = bytes(b if a == 205 else a for a, b in zip(old, new))
    summary = {
        "added_occupied": sum(a == 205 and b == 0 for a, b in zip(old, new)),
        "added_free": sum(a == 205 and b == 254 for a, b in zip(old, new)),
        "conflicts_kept_from_original": sum(
            a != b and 205 not in (a, b) for a, b in zip(old, new)
        ),
        "baseline_observed": len(old) - old.count(205),
        "final_observed": len(combined) - combined.count(205),
    }
    write_map(output, width, height, combined, metadata)
    (output / "merge-summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline", type=Path, required=True, help="baseline map YAML"
    )
    parser.add_argument(
        "--extension", type=Path, required=True, help="extension map YAML"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="new output directory"
    )
    args = parser.parse_args()
    try:
        print(merge_maps(args.baseline, args.extension, args.output))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
