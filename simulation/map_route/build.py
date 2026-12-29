"""Bundle a ROS trinary map and the offline planner into a standalone review."""

import argparse
import hashlib
import itertools
import json
import math
from pathlib import Path

import yaml
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent


def read_map(path):
    meta = yaml.safe_load(path.read_text(encoding="utf-8"))
    x, y, yaw = meta["origin"]
    scale = meta["resolution"]
    low, high = meta["free_thresh"], meta["occupied_thresh"]
    if (
        meta.get("mode", "trinary") != "trinary"
        or meta["negate"] not in (0, 1)
        or not all(map(math.isfinite, (scale, x, y, yaw)))
        or scale <= 0
        or not 0 <= low < high <= 1
    ):
        raise ValueError("Expected a metric trinary occupancy map")
    with Image.open(path.parent / meta["image"]) as image:
        if image.mode not in ("L", "1") or "transparency" in image.info:
            raise ValueError("Use a grayscale map without alpha")
        raster = image.convert("L").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    # Encode only the three cell states, in increasing map-local Y order.
    values = [v / 255 if meta["negate"] else 1 - v / 255 for v in range(256)]
    cells = raster.point([2 if v < low else 0 if v > high else 1 for v in values]).tobytes()
    return encode(image.width, image.height, scale, [x, y, yaw], cells)


def encode(width, height, scale, origin, cells):
    runs = [[state, sum(1 for _ in group)] for state, group in itertools.groupby(cells)]
    result = dict(width=width, height=height, resolution=scale, origin=origin, runs=runs)
    result["sha256"] = hashlib.sha256(json.dumps(result).encode()).hexdigest()
    return result


def competition():
    """Rasterize the fixed USD timber. Movable objects stay removable in the review."""
    from pxr import Usd, UsdGeom

    path = HERE.parent / "isaac_sim/fields/kantou_haru_robocon_2027.usda"
    stage = Usd.Stage.Open(str(path))
    cache = UsdGeom.BBoxCache(0, [UsdGeom.Tokens.default_])

    def bounds(prim):
        box = cache.ComputeWorldBound(prim).ComputeAlignedRange()
        if box.IsEmpty():
            raise ValueError(f"Missing geometry for {prim.GetPath()}")
        return box.GetMin(), box.GetMax()

    scale = 0.01
    _, high = bounds(stage.GetPrimAtPath("/Field/Floor"))
    w, h = (math.ceil(v / scale) for v in high[:2])
    image = Image.new("L", (w, h), 2)
    draw = ImageDraw.Draw(image)
    for wall in stage.GetPrimAtPath("/Field/Timber").GetChildren():
        low, high = bounds(wall)
        # Cover every cell intersected by the wall, including partial cells.
        draw.rectangle(
            [
                *(math.floor(v / scale) for v in low[:2]),
                *(math.ceil(v / scale) - 1 for v in high[:2]),
            ],
            fill=0,
        )
    objects = []
    for group in ("Baskets", "Supplies"):
        for prim in stage.GetPrimAtPath("/Field/" + group).GetChildren():
            low, high = bounds(prim)
            x, y = ((low[i] + high[i]) / 2 for i in range(2))
            radius = max(high[i] - low[i] for i in range(2)) / 2
            objects.append([round(x, 6), round(y, 6), math.ceil(radius * 1e5) / 1e5])
    if len(objects) != 36:
        raise ValueError("Expected 6 baskets and 30 balls")
    return dict(
        map=encode(w, h, scale, [0, 0, 0], image.tobytes()),
        start=[0.68, 0.65, 0],
        goal=[2.78, 2.481, 270],
        obstacles=objects,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("map", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--start", type=float, nargs=3)
    parser.add_argument("--goal", type=float, nargs=3)
    parser.add_argument("--obstacle", type=float, nargs=3, action="append")
    parser.add_argument(
        "--competition", action="store_true", help="include the competition USD scenario in HTML"
    )
    args = parser.parse_args()
    if args.map == Path("competition"):
        data = competition()
    elif args.map.suffix == ".json":
        data = json.loads(args.map.read_text(encoding="utf-8"))
    else:
        data = dict(map=read_map(args.map), start=[0, 0, 0], goal=[3, 0, 0], obstacles=[])
    for key, value in (("start", args.start), ("goal", args.goal), ("obstacles", args.obstacle)):
        if value is not None:
            data[key] = value
    if args.competition:
        if args.output.suffix != ".html":
            parser.error("--competition requires HTML output")
        data["competition"] = competition()
    encoded = json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    if args.output.resolve() == args.map.resolve():
        parser.error("Output must be separate from the input map")
    if args.output.suffix == ".json":
        body = encoded
    elif args.output.suffix == ".html":
        body = (HERE / "review.html").read_text(encoding="utf-8")
        body = body.replace("/*CONFIG*/", "const saved = " + encoded + ";")
        for name in ("planner.js", "review.js"):
            body = body.replace(f"/*{name}*/", (HERE / name).read_text(encoding="utf-8"))
    else:
        parser.error("Use .html or .json")
    args.output.write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()
