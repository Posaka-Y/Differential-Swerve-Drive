"""CPU-only deployment precision and continuity checks on serialized planner packets."""
import math
import unittest

import numpy as np

from dsd_ros2 import planner_node as pl
from tools.link import dsd_link as link


def errors(path, origin=0j):
    # Evaluate the same float32 polynomials as TrajectoryChunkQueue::evaluate.
    start = 60000
    stamps = np.arange(-20000, math.ceil(path.duration*1e6)+20000, 1000)
    records = [link.SEGMENT.unpack_from(
        pl.chunk(path, i+1, 1, int(start+t), start, origin), link.CHUNK.size)
        for i, t in enumerate(stamps)]
    _, x, vx, ax, jx, y, vy, ay, jy, yaw, w, alpha = np.asarray(records, np.float32).T
    poses = np.array([[r.position.real+origin.real, r.position.imag+origin.imag, r.yaw]
                      for r in (path.sample(t*1e-6) for t in stamps)])
    maximum = np.zeros(4)
    for ms in range(1, 21):
        t = np.float32(1000*ms)*np.float32(1e-6)
        p = np.stack([x+t*(vx+t*(ax/2+t*jx/6)), y+t*(vy+t*(ay/2+t*jy/6)),
                      yaw+t*(w+t*alpha/2)], axis=1)
        assert p.dtype == np.float32
        delta = p[:-ms]-poses[ms:]
        maximum[:2] = np.maximum(maximum[:2], [np.hypot(*delta[:,:2].T).max(), abs(delta[:,2]).max()])
        if ms == 20:
            jumps = p[:-ms]-np.stack([x,y,yaw],axis=1)[ms:]
            maximum[2:] = [np.hypot(*jumps[:,:2].T).max(), abs(jumps[:,2]).max()]
    return len(stamps)-20, maximum*1000


class WireTest(unittest.TestCase):
    def test_turn_boundaries(self):
        for name, points in [
            ("pure", [(0,0,3), (0,0,-3), (0,0,3)]),
            ("mixed", [(0,0,0), (1,1,math.pi/2), (0,0,0)]),
            ("short", [(0,0,0), (.2,0,.2), (.2,.2,.2), (.2,.2,0)]),
            ("straight", [(0,0,0), (.2,0,0)]),
        ]:
            path = pl.WaypointTrajectory(points)
            count, values = errors(path)
            print(name, count, values)
            self.assertTrue((values < 1).all())
            if name == "pure":
                self.assertEqual(values[0], 0)
            if name == "short":
                print("large origin", errors(path, 100000+100000j))


if __name__ == "__main__":
    unittest.main()
