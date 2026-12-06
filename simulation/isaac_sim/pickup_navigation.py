"""Fixed-heading translation with a fixed arm pose in a static box map."""
from heapq import heappop, heappush
from itertools import product

import numpy as np


def forbidden_origins(geometry, obstacles, base_z, margin=.005):
    """Inflate each obstacle by the robot parts that overlap its height."""
    centers, half = geometry
    low, high = centers-half-margin, centers+half+margin
    low[:, 2] += base_z-.015  # allow downward lift tracking error
    high[:, 2] += base_z
    rectangles = []
    for lo, hi in obstacles:
        active = (low[:, 2] <= hi[2]) & (high[:, 2] >= lo[2])
        if active.any():
            rectangles.append((lo[:2]-high[active,:2].max(axis=0),
                               hi[:2]-low[active,:2].min(axis=0)))
    return rectangles


def intersects(start, end, low, high):
    """Closed interval slab test over the entire translation segment."""
    enter, leave = 0., 1.
    for x, dx, lo, hi in zip(start, end-start, low, high):
        if dx == 0:
            if x < lo or x > hi:
                return False
        else:
            a, b = (lo-x)/dx, (hi-x)/dx
            enter, leave = max(enter,min(a,b)), min(leave,max(a,b))
            if enter > leave:
                return False
    return True


def drive_path(start, goal, rectangles):
    def clear(a,b):
        return not any(intersects(a,b,lo,hi) for lo,hi in rectangles)

    if clear(start,goal):
        return [goal]
    if not clear(start,start) or not clear(goal,goal):
        return []
    nodes = [start,goal]
    for low, high in rectangles:
        for corner in product(*zip(low-.001, high+.001)):
            point = np.array(corner)
            if clear(point,point):
                nodes.append(point)
    cost, parent = {0:0.}, {}
    queue = [(0.,0)]
    while queue:
        length, i = heappop(queue)
        if i == 1:
            path = []
            while i:
                path.append(nodes[i])
                i = parent[i]
            return path[::-1]
        if length > cost[i]:
            continue
        for j, node in enumerate(nodes):
            total = length + np.linalg.norm(node-nodes[i])
            if total < cost.get(j,float('inf')) and clear(nodes[i],node):
                cost[j], parent[j] = total, i
                heappush(queue,(total,j))
    return []
