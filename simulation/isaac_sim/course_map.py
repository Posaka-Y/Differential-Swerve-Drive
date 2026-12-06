"""Use the saved trinary ROS course grid for USD geometry and LiDAR intersections."""

from dataclasses import dataclass
import math

import numpy as np


def rotate(x, y, yaw_deg):
    angle = math.radians(yaw_deg)
    c, s = math.cos(angle), math.sin(angle)
    return c * x - s * y, s * x + c * y


@dataclass(frozen=True)
class CourseMap:
    occupied: np.ndarray
    known_free: np.ndarray
    origin: tuple
    resolution: float
    start: tuple
    mount: tuple

    @classmethod
    def load(cls, path, start, mount):
        from course_map_io import load_grid, read_metadata

        _, settings, origin, resolution = read_metadata(path)
        width, height, pixels = load_grid(path, settings)
        grid = np.frombuffer(pixels, dtype=np.uint8).reshape(height, width)[::-1]
        if not all(map(math.isfinite, (*start, *mount))):
            raise ValueError("Map start and LiDAR mount must be finite")
        return cls(grid == 0, grid == 254, origin, resolution, tuple(start), tuple(mount))

    def map_pose(self, pose):
        x, y = rotate(*pose[:2], self.start[2])
        return self.start[0] + x, self.start[1] + y, self.start[2] + pose[2]

    def cell(self, x, y):
        col = math.floor((x - self.origin[0]) / self.resolution)
        row = math.floor((y - self.origin[1]) / self.resolution)
        rows, cols = self.occupied.shape
        return (row, col) if 0 <= row < rows and 0 <= col < cols else None

    def scan(self, pose, bearings, max_range=6.0):
        """Traverse grid boundaries exactly. Unknown cells terminate the ray without a return."""
        x, y, yaw = self.map_pose(pose)
        lx, ly = rotate(*self.mount[:2], yaw)
        x, y = x + lx, y + ly
        ranges = np.full(len(bearings), np.inf)
        cell = self.cell(x, y)
        if cell is None or not self.known_free[cell]:
            return ranges
        angles = bearings + math.radians(yaw + self.mount[2])
        dx, dy = np.cos(angles), np.sin(angles)
        # Snap the numerical residue of cardinal angles to zero.
        dx = np.where(abs(dx) < 1e-14, 0.0, dx)
        dy = np.where(abs(dy) < 1e-14, 0.0, dy)
        row, col = (np.full(len(bearings), n, dtype=np.int64) for n in cell)
        sx, sy = np.sign(dx).astype(np.int64), np.sign(dy).astype(np.int64)
        with np.errstate(divide="ignore"):
            delta_x = self.resolution / abs(dx)
            delta_y = self.resolution / abs(dy)
        tx = np.full(len(bearings), np.inf)
        ty = np.full(len(bearings), np.inf)
        np.divide(self.origin[0] + (col + (sx > 0)) * self.resolution - x, dx,
                  out=tx, where=dx != 0)
        np.divide(self.origin[1] + (row + (sy > 0)) * self.resolution - y, dy,
                  out=ty, where=dy != 0)
        active = np.arange(len(bearings))
        rows, cols = self.occupied.shape
        while len(active):
            x_first = tx[active] <= ty[active]
            y_first = ty[active] <= tx[active]
            distance = np.minimum(tx[active], ty[active])
            col[active] += np.where(x_first, sx[active], 0)
            row[active] += np.where(y_first, sy[active], 0)
            tx[active] += np.where(x_first, delta_x[active], 0.)
            ty[active] += np.where(y_first, delta_y[active], 0.)
            inside = ((row[active] >= 0) & (row[active] < rows)
                      & (col[active] >= 0) & (col[active] < cols) & (distance <= max_range))
            active, distance = active[inside], distance[inside]
            indices = row[active], col[active]
            hit = self.occupied[indices]
            ranges[active[hit]] = distance[hit]
            active = active[self.known_free[indices]]
        return ranges

    def wall_rectangles(self):
        """Merge identical occupied runs vertically, preserving every occupied cell."""
        spans = {}
        for row, cells in enumerate(self.occupied):
            edges = np.flatnonzero(np.diff(np.r_[False, cells, False]))
            now = set(zip(edges[::2], edges[1::2]))
            for span in sorted(spans.keys() - now):
                yield *span, spans.pop(span), row
            for span in now:
                spans.setdefault(span, row)
        for span in sorted(spans):
            yield *span, spans[span], len(self.occupied)

    def export_usd(self, path, wall_height=.60):
        from pxr import Gf, Usd, UsdGeom, UsdPhysics

        stage = Usd.Stage.CreateNew(str(path))
        UsdGeom.SetStageMetersPerUnit(stage, 1.0)
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        root = UsdGeom.Xform.Define(stage, "/Course")
        stage.SetDefaultPrim(root.GetPrim())

        def box(name, x_lo, x_hi, y_lo, y_hi, z_lo, z_hi, color):
            cube = UsdGeom.Cube.Define(stage, "/Course/" + name)
            cube.CreateSizeAttr(1)
            cube.AddTranslateOp().Set(Gf.Vec3d(
                self.origin[0] + (x_lo + x_hi) * self.resolution / 2,
                self.origin[1] + (y_lo + y_hi) * self.resolution / 2,
                (z_lo + z_hi) / 2,
            ))
            cube.AddScaleOp().Set(Gf.Vec3d(
                (x_hi - x_lo) * self.resolution, (y_hi - y_lo) * self.resolution, z_hi - z_lo
            ))
            cube.CreateDisplayColorAttr([Gf.Vec3f(*color)])
            UsdPhysics.CollisionAPI.Apply(cube.GetPrim())

        rows, cols = self.occupied.shape
        box("Floor", 0, cols, 0, rows, -.1, 0., (.36, .38, .4))
        for index, extents in enumerate(self.wall_rectangles()):
            box(f"Occupied_{index}", *extents, 0., wall_height, (.62, .66, .72))
        stage.GetRootLayer().Save()
