"""Static map from the competition field's flat, world-coordinate USDA meshes."""
import ast
import math
from array import array
from pathlib import Path
import re

from nav_msgs.msg import OccupancyGrid
from rclpy.node import Node

from tools.link import dsd_link
from . import qos, run

ROOT = Path(dsd_link.__file__).resolve().parents[2]
FIELD = ROOT / "simulation/isaac_sim/fields/kantou_haru_robocon_2027.usda"
RESOLUTION = 0.015


def rectangles(path=FIELD):
    # The exporter writes untransformed meshes and single-line float3[] extents.
    field = path.read_text().split('def Xform "Field"', 1)[1]
    floor, timber = field.split('def Xform "Timber"', 1)
    timber = timber.split("\n    }", 1)[0]

    def bounds(line):
        (x, y, _), (right, top, _) = ast.literal_eval(line)
        if not (x < right and y < top):
            raise ValueError("invalid field extent")
        return x, y, right, top

    extent = r"float3\[\] extent = (.+)"
    base, = re.findall(extent, floor.split('def Mesh "Floor"', 1)[1])
    walls = [bounds(line) for line in re.findall(extent, timber)]
    if len(walls) != 16 or "xformOp:" in floor + timber:
        raise ValueError("expected 16 untransformed timber meshes")
    return bounds(base), walls


def field_grid(path=FIELD):
    (x, y, right, top), walls = rectangles(path)
    grid = OccupancyGrid()
    grid.header.frame_id = "map"
    info = grid.info
    info.resolution = RESOLUTION
    info.origin.position.x, info.origin.position.y = float(x), float(y)
    info.origin.orientation.w = 1.
    info.width = math.ceil((right-x)/RESOLUTION)
    info.height = math.ceil((top-y)/RESOLUTION)
    data = array("b", [0]) * (info.width * info.height)
    # Occupy every cell with positive-area overlap, including partial outer cells.
    for left, bottom, right, top in walls:
        lo = math.floor((left-x)/RESOLUTION)
        hi = math.ceil((right-x)/RESOLUTION)
        for row in range(math.floor((bottom-y)/RESOLUTION), math.ceil((top-y)/RESOLUTION)):
            start = row * info.width
            data[start+lo:start+hi] = array("b", [100]) * (hi-lo)
    grid.data = data
    return grid


class FieldMap(Node):
    def __init__(self, **kwargs):
        super().__init__("dsd_field_map", **kwargs)
        grid = field_grid()
        self.publisher = self.create_publisher(OccupancyGrid, "/map", qos.QOS_LATCHED)
        grid.header.stamp = grid.info.map_load_time = self.get_clock().now().to_msg()
        self.publisher.publish(grid)


def main():
    run(FieldMap)
