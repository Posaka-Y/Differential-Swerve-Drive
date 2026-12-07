"""Offline any-angle planning for a circular footprint in a static 2D field.

Positions and distances are in metres. Poses are (x, y, yaw_deg).
"""
from __future__ import annotations

import argparse
import heapq
import json
import math
from dataclasses import asdict, dataclass, replace
from functools import lru_cache

from path_planner import ArcSegment, PathConstraints, QuinticBezierCornerSegment, TimeOptimalTrajectory, Waypoint


Point = tuple[float, float]
_EPS = 1e-10


class PathPlanningError(ValueError):
    """The requested route could not be represented by a collision-free path."""


@dataclass(frozen=True)
class RectObstacle:
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    name: str = ''

    def __post_init__(self):
        _validate_bounds((self.x_min, self.x_max, self.y_min, self.y_max))

    def distance(self, x, y):
        return math.hypot(max(self.x_min - x, x - self.x_max, 0.0),
                          max(self.y_min - y, y - self.y_max, 0.0))


@dataclass(frozen=True)
class CircleObstacle:
    cx: float
    cy: float
    radius: float
    name: str = ''

    def __post_init__(self):
        if not all(map(math.isfinite, (self.cx, self.cy, self.radius))) or self.radius < 0:
            raise ValueError('circle requires a finite center and nonnegative radius')

    def distance(self, x, y):
        return math.hypot(x - self.cx, y - self.cy) - self.radius


def _validate_bounds(bounds):
    xmin, xmax, ymin, ymax = bounds
    if not all(map(math.isfinite, bounds)) or xmin >= xmax or ymin >= ymax:
        raise ValueError('bounds must contain finite, increasing axis limits')


def _segment_hits_box(p0, p1, bounds):
    enter, leave = 0.0, 1.0
    for start, end, low, high in zip(p0, p1, bounds[::2], bounds[1::2]):
        delta = end - start
        if delta == 0.0:
            if not low <= start <= high:
                return False
            continue
        t0, t1 = sorted(((low - start) / delta, (high - start) / delta))
        enter, leave = max(enter, t0), min(leave, t1)
        if enter > leave:
            return False
    return True


def _segment_distance(point, p0, p1):
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:
        return math.dist(point, p0)
    t = ((point[0] - p0[0]) * dx + (point[1] - p0[1]) * dy) / length_sq
    t = min(1.0, max(0.0, t))
    return math.dist(point, (p0[0] + t * dx, p0[1] + t * dy))


@dataclass(frozen=True)
class FieldMap:
    bounds: tuple[float, float, float, float]
    obstacles: tuple[RectObstacle | CircleObstacle, ...] = ()
    robot_radius_m: float = 0.30
    margin_m: float = 0.05

    def __post_init__(self):
        _validate_bounds(self.bounds)
        for value in (self.robot_radius_m, self.margin_m, self.buffer_m):
            if not math.isfinite(value) or value < 0.0:
                raise ValueError('robot radius and margin must be finite and nonnegative')
        object.__setattr__(self, 'bounds', tuple(self.bounds))
        object.__setattr__(self, 'obstacles', tuple(self.obstacles))

    @property
    def buffer_m(self):
        return self.robot_radius_m + self.margin_m

    def clearance_m(self, x, y):
        """Clearance to the closest wall or obstacle beyond radius and margin."""
        xmin, xmax, ymin, ymax = self.bounds
        clearance = min(x - xmin, xmax - x, y - ymin, ymax - y)
        for obstacle in self.obstacles:
            clearance = min(clearance, obstacle.distance(x, y))
        return clearance - self.buffer_m

    def is_point_free(self, x, y):
        return math.isfinite(x) and math.isfinite(y) and self.clearance_m(x, y) > _EPS

    def is_segment_free(self, p0: Point, p1: Point):
        if not self.is_point_free(*p0) or not self.is_point_free(*p1):
            return False
        r = self.buffer_m + _EPS
        for obstacle in self.obstacles:
            if isinstance(obstacle, CircleObstacle):
                if _segment_distance((obstacle.cx, obstacle.cy), p0, p1) <= obstacle.radius + r:
                    return False
                continue
            xmin, xmax, ymin, ymax = obstacle.x_min, obstacle.x_max, obstacle.y_min, obstacle.y_max
            # The rounded rectangle is the union of two strips and four disks.
            if (_segment_hits_box(p0, p1, (xmin - r, xmax + r, ymin, ymax))
                    or _segment_hits_box(p0, p1, (xmin, xmax, ymin - r, ymax + r))):
                return False
            if any(_segment_distance((x, y), p0, p1) <= r
                   for x in (xmin, xmax) for y in (ymin, ymax)):
                return False
        return True

    def to_dict(self):
        return {
            'bounds': list(self.bounds),
            'robot_radius_m': self.robot_radius_m,
            'margin_m': self.margin_m,
            'obstacles': [
                dict(asdict(o), type='rectangle' if isinstance(o, RectObstacle) else 'circle')
                for o in self.obstacles
            ],
        }

    @classmethod
    def from_dict(cls, data):
        types = {'rectangle': RectObstacle, 'circle': CircleObstacle}
        obstacles = []
        for raw in data.get('obstacles', ()):
            fields = dict(raw)
            kind = fields.pop('type')
            if kind not in types:
                raise ValueError(f'unknown obstacle type {kind!r}')
            obstacles.append(types[kind](**fields))
        return cls(tuple(data['bounds']), tuple(obstacles),
                   data.get('robot_radius_m', 0.30), data.get('margin_m', 0.05))

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, source):
        return cls.from_dict(json.loads(source))


PRESETS = {
    # The rear wall spans x; the open end at y=0.8 is the planning boundary.
    'u_frame_obstacle': (
        FieldMap((0, 1.8, 0, 0.8), (CircleObstacle(0.9, 0.03, 0.025, 'virtual obstacle'),)),
        (0.42, 0.39, 0.0), (1.38, 0.39, 0.0),
    ),
    'field_slalom': (
        FieldMap((0, 4, 0, 3), (
            RectObstacle(0.95, 1.2, 0, 1.55, 'lower barrier'),
            CircleObstacle(2.0, 2.75, 0.40, 'upper barrier'),
            RectObstacle(2.75, 2.98, 0, 1.45, 'lower gate'),
        )),
        (0.48, 0.6, 0.0), (3.55, 0.65, 30.0),
    ),
}


def preset_field_map(name):
    return PRESETS[name][0]


def _grid_route(field, start, goal, resolution):
    xmin, xmax, ymin, ymax = field.bounds
    r = field.buffer_m
    width, height = xmax - xmin - 2 * r, ymax - ymin - 2 * r
    nx, ny = math.ceil(width / resolution), math.ceil(height / resolution)
    dx, dy = width / nx, height / ny
    ox, oy = xmin + r + dx / 2, ymin + r + dy / 2

    @lru_cache(maxsize=None)
    def point(node):
        i, j = node
        return ox + i * dx, oy + j * dy

    source, target = (-1, 0), (-1, 1)

    def nearby(p):
        fx, fy = (p[0] - ox) / dx, (p[1] - oy) / dy
        return {(i, j) for i in range(math.floor(fx) - 1, math.floor(fx) + 3)
                for j in range(math.floor(fy) - 1, math.floor(fy) + 3)
                if 0 <= i < nx and 0 <= j < ny and field.is_segment_free(p, point((i, j)))}

    starts, goals = nearby(start), nearby(goal)

    def neighbors(node):
        if node == source:
            yield from sorted(starts)
            return
        if node in goals:
            yield target
        i, j = node
        for a in range(max(0, i - 1), min(nx, i + 2)):
            for b in range(max(0, j - 1), min(ny, j + 2)):
                candidate = a, b
                if candidate != node and field.is_segment_free(point(node), point(candidate)):
                    yield candidate

    points = {source: start, target: goal}
    costs = {source: 0.0}
    parents = {}
    queue = [(math.dist(start, goal), 0.0, source)]
    while queue:
        _, cost, node = heapq.heappop(queue)
        if cost != costs[node]:
            continue
        if node == target:
            route = [goal]
            while node != source:
                node = parents[node]
                route.append(points[node])
            return route[::-1]
        for candidate in neighbors(node):
            xy = points[candidate] if candidate in points else point(candidate)
            distance = cost + math.dist(points[node], xy)
            if distance < costs.get(candidate, math.inf):
                costs[candidate] = distance
                points[candidate] = xy
                parents[candidate] = node
                heapq.heappush(queue, (distance + math.dist(xy, goal), distance, candidate))
    raise PathPlanningError(f'no collision-free route at grid resolution {resolution:g} m')


def _shortcut(field, route):
    # Minimize segments among visible subsequences of this route, then length.
    scores = [(0, 0.0)]
    parents = [0]
    for end in range(1, len(route)):
        score, parent = min(
            ((scores[i][0] + 1, scores[i][1] + math.dist(route[i], route[end])), i)
            for i in range(end) if field.is_segment_free(route[i], route[end])
        )
        scores.append(score)
        parents.append(parent)
    result = [route[-1]]
    index = len(route) - 1
    while index:
        index = parents[index]
        result.append(route[index])
    return result[::-1]


def plan_waypoints(field_map, start_xy, goal_xy, *, start_yaw_deg=0.0,
                   goal_yaw_deg=0.0, grid_res_m=0.05):
    """Return waypoints with continuous shortest-turn yaw.

    Search the 8-connected grid, then minimize turns over visible subsequences
    of the resulting route. Finer grids can resolve narrower passages.
    """
    if not math.isfinite(grid_res_m) or grid_res_m <= 0:
        raise ValueError('grid_res_m must be finite and positive')
    if not all(map(math.isfinite, (start_yaw_deg, goal_yaw_deg))):
        raise ValueError('endpoint yaw must be finite')
    start, goal = tuple(start_xy), tuple(goal_xy)
    for label, point in (('start', start), ('goal', goal)):
        if not field_map.is_point_free(*point):
            raise PathPlanningError(f'{label} lies outside free space: {point}')
    if math.dist(start, goal) < 1e-6:
        raise PathPlanningError('start and goal are too close for a translational trajectory')
    route = [start, goal]
    if not field_map.is_segment_free(start, goal):
        route = _shortcut(field_map, _grid_route(field_map, start, goal, grid_res_m))

    distances = [0.0]
    for p0, p1 in zip(route, route[1:]):
        distances.append(distances[-1] + math.dist(p0, p1))
    dyaw = math.remainder(goal_yaw_deg - start_yaw_deg, 360.0)
    return [Waypoint(*p, start_yaw_deg + dyaw * s / distances[-1])
            for p, s in zip(route, distances)]


def _arc_is_free(field, arc):
    pending = [(arc.s0, arc.s1)]
    if any(not field.is_point_free(*arc.eval(s)[:2]) for s in (arc.s0, arc.s1)):
        return False
    while pending:
        low, high = pending.pop()
        mid = (low + high) / 2
        point = arc.eval(mid)[:2]
        if not field.is_point_free(*point):
            return False
        # Clearance is 1-Lipschitz. Every point of this interval is within
        # half its arc length of the midpoint, even between sampled positions.
        half = (high - low) / 2
        if field.clearance_m(*point) > half + _EPS:
            continue
        if half <= _EPS or not low < mid < high:
            return False
        pending.extend(((low, mid), (mid, high)))
    return True


def plan_trajectory(field_map, start_pose, goal_pose, constraints=None, *,
                    default_corner_radius_m=0.20, grid_res_m=0.05, ds_m=0.005):
    """Build a timed trajectory and certify its entire centerline in C-space."""
    if not math.isfinite(default_corner_radius_m) or default_corner_radius_m < 0:
        raise ValueError('default_corner_radius_m must be finite and nonnegative')
    if not math.isfinite(ds_m) or ds_m <= 0:
        raise ValueError('ds_m must be finite and positive')
    if not isinstance(constraints, PathConstraints):
        constraints = PathConstraints.from_dict(constraints)
    constraints = replace(constraints, default_corner_radius_m=default_corner_radius_m)
    waypoints = plan_waypoints(field_map, start_pose[:2], goal_pose[:2],
                               start_yaw_deg=start_pose[2], goal_yaw_deg=goal_pose[2],
                               grid_res_m=grid_res_m)
    while True:
        trajectory = TimeOptimalTrajectory(waypoints, constraints, ds_m=ds_m)
        path = trajectory.path
        unsafe_corners = []
        for segment in path.segments:
            if isinstance(segment, (ArcSegment, QuinticBezierCornerSegment)):
                if not _arc_is_free(field_map, segment):
                    center_s = (segment.s0 + segment.s1) / 2
                    index = min(range(1, len(waypoints) - 1),
                                key=lambda i: abs(path.waypoint_s[i] - center_s))
                    unsafe_corners.append(index)
            elif not field_map.is_segment_free(segment.eval(segment.s0)[:2],
                                               segment.eval(segment.s1)[:2]):
                raise PathPlanningError('generated straight segment intersects occupied space')
        if not unsafe_corners:
            return trajectory
        for i in unsafe_corners:
            radius = waypoints[i].corner_radius_m
            if radius is None:
                radius = default_corner_radius_m
            waypoints[i] = replace(waypoints[i], corner_radius_m=radius / 2 if radius > 1e-5 else 0.0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    demo = commands.add_parser('demo')
    demo.add_argument('--preset', choices=PRESETS, default='field_slalom')
    args = parser.parse_args(argv)
    field, start, goal = PRESETS[args.preset]
    try:
        trajectory = plan_trajectory(field, start, goal)
    except PathPlanningError as exc:
        parser.error(str(exc))
    path = trajectory.path
    # Sample each segment at 1 mm or finer, including geometric junctions.
    clearance = math.inf
    for segment in path.segments:
        steps = max(1, math.ceil(segment.length / 0.001))
        for i in range(steps + 1):
            xy = segment.eval(segment.s0 + segment.length * i / steps)[:2]
            clearance = min(clearance, field.clearance_m(*xy))
    print(f'{args.preset}: waypoints={len(path.waypoints)}, length={path.total_length_m:.3f} m, '
          f'duration={trajectory.duration_s:.3f} s, '
          f'minimum sampled C-space clearance={clearance:.6f} m')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
