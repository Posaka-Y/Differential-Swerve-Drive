"""Exercise pickup with projected synthetic RGB, URDF FK and the upper-board C planner."""
import argparse
import math
from pathlib import Path

import cv2
import numpy as np

from perception.ak_camera import distort
from ball_pickup import Frame, PickupStopped, pickup
from camp_deposit_bench import CatcherPlanner, RADIUS, RobotBounds, Field, RIM, HEIGHT
from plan_arm_tip import Planner
from pickup_navigation import drive_path, forbidden_origins, intersects
from functools import lru_cache
from itertools import product
from keyboard_arm import KeyboardArm
from upper_motion import DEFAULT_URDF, DEFAULT_ASSET, LINKS
from upper_camera import CAMERA_TO_LINK_USD, DIAGONAL_FOV_DEG


@lru_cache(maxsize=1)
def robot_bounds():
    return RobotBounds()


class Bench(CatcherPlanner):
    ball_radius = RADIUS
    search_z = .195

    def __init__(self, library, distance, color, obstacles=(), scan_length=.50, theta_deg=-200):
        self.body = KeyboardArm(DEFAULT_URDF, DEFAULT_ASSET).body
        self.planner = Planner(library)
        self.q = np.array([math.radians(theta_deg), .0, .24, .0])
        self.base_xy = np.zeros(2)
        self.base_z = .0338
        self.now = 0.
        self.color = color
        self.events = []
        self.travel = 0.
        self.suction = False
        parking = self.q.copy()
        parking[2] = .29
        self.parking_xy = self.ball_local(parking)[:2]
        self.direction = self.parking_xy / np.linalg.norm(self.parking_xy)
        self.ball = np.r_[self.direction*distance, RADIUS]
        self.permitted = True
        self.obstacles = [(np.asarray(lo, dtype=float), np.asarray(hi, dtype=float))
                          for lo,hi in obstacles]
        if any(lo.shape != (3,) or hi.shape != (3,) or not np.all(np.isfinite([lo,hi]))
               or np.any(lo > hi) for lo,hi in self.obstacles):
            raise ValueError('invalid field box')
        self.scan_length = scan_length
        self.scan_path = None
        self.rectangles = []

    def nearby(self, base_xy):
        origin = np.r_[base_xy,self.base_z]
        # All moving parts of this CAD model fit within one metre of base_link.
        boxes = [(lo-origin,hi-origin) for lo,hi in self.obstacles
                 if np.all(lo <= origin+1.) and np.all(hi >= origin-1.)]
        # Preserve coverage when a row of supplies exceeds the on-board budget.
        # Merge the pair with the smallest enclosing diagonal first.
        while len(boxes) > 8:
            best = None
            for i, (lo,hi) in enumerate(boxes):
                for j in range(i):
                    lower = np.minimum(lo,boxes[j][0])
                    upper = np.maximum(hi,boxes[j][1])
                    span = np.linalg.norm(upper-lower)
                    if best is None or span < best[0]:
                        best = span,i,j,(lower,upper)
            _,i,j,merged = best
            boxes.pop(i)
            boxes[j] = merged
        return boxes

    def drive_rectangles(self, obstacles):
        if not obstacles:
            return []
        bounds = robot_bounds()
        fixed = bounds.fixed
        frames = self.body.world(self.q)
        moving = bounds.boxes(frames, np.eye(3), np.zeros(3))
        keepouts = list(self.body.chassis_keepouts.values())
        keepouts.extend(box.placed(frames[link]) for link,box in self.body.moving_proxies.values())
        proxies = ([box.center for box in keepouts], [np.abs(box.axes)@box.half for box in keepouts])
        geometry = tuple(np.vstack(parts) for parts in zip(fixed,moving,proxies))
        return forbidden_origins(geometry, obstacles, self.base_z)

    def advance(self):
        if not self.permitted:
            raise PickupStopped('permission lost')
        self.now += .02

    def follow_arm(self, route):
        for start, goal in zip(route, route[1:]):
            if not self.planner.clear(start, goal, self.nearby(self.base_xy)):
                raise PickupStopped('arm segment blocked')
            steps = max(1, math.ceil(max(abs(goal-start)/np.array([.018,.002,.0024,.002]))))
            for n in range(1, steps+1):
                self.advance()
                self.q = start + (goal-start)*n/steps

    def raise_to_search(self):
        self.events.append('raise')
        if any(intersects(self.base_xy,self.base_xy,lo,hi)
               for lo,hi in self.drive_rectangles(self.obstacles)):
            raise PickupStopped('initial field clearance lost')
        goal = self.q.copy()
        goal[1] = self.search_z
        self.follow_arm([self.q, goal])

    def capture(self):
        self.advance()
        link = self.body.world(self.q)[LINKS[-2]].copy()
        link[:3, 3] += np.r_[self.base_xy, self.base_z]
        camera = link @ np.array(CAMERA_TO_LINK_USD).reshape(4,4).T
        x,y,z = camera[:3,:3].T @ (self.ball-camera[:3,3])
        w,h = 672,380
        image = np.zeros((h,w,3), np.uint8)
        f = math.hypot(w,h)/(2*math.tan(math.radians(DIAGONAL_FOV_DEG)/2))
        if z < 0:
            uv = (round((w-1)/2-f*x/z), round((h-1)/2+f*y/z))
            cv2.circle(image, uv, round(-f*RADIUS/z),
                       (230,0,0) if self.color == 'red' else (0,0,230), -1)
        return Frame(distort(image), self.now, link)

    def translate(self, delta):
        if abs(self.q[1]-self.search_z) > .001:
            raise PickupStopped('search height lost')
        if any(intersects(self.base_xy,self.base_xy+delta,lo,hi) for lo,hi in self.rectangles):
            raise PickupStopped('base segment blocked')
        self.advance()
        self.base_xy += delta
        self.travel += np.linalg.norm(delta)

    def scan_step(self):
        if self.scan_path is None:
            self.rectangles = self.drive_rectangles(self.obstacles)
            self.scan_path = drive_path(self.base_xy, self.base_xy+self.scan_length*self.direction, self.rectangles)
        if not self.scan_path:
            return False
        delta = self.scan_path[0]-self.base_xy
        distance = np.linalg.norm(delta)
        if distance <= .005:
            self.scan_path.pop(0)
            self.translate(delta)
        else:
            self.translate(delta*(.005/distance))
        return True

    def stop_base(self):
        self.events.append('stopped')
        self.advance()

    def plan_catch(self, target):
        try:
            return self.catcher_route(self.q, target-np.r_[self.base_xy,self.base_z], self.nearby(self.base_xy))
        except ValueError:
            return []

    def reposition(self, target):
        self.events.append('base approach')
        self.rectangles = self.drive_rectangles([*self.obstacles,
                                                (target-RADIUS,target+RADIUS)])
        # After motion the same high camera must still see the target.
        frame = self.body.world(self.q)[LINKS[-2]] @ np.array(CAMERA_TO_LINK_USD).reshape(4,4).T
        f = math.hypot(672,380)/(2*math.tan(math.radians(DIAGONAL_FOV_DEG)/2))
        # At low Z, a partly retracted rail can intersect the chassis keepouts.
        parking_radii = (.29, .26, .23, .22, .21, .20, .19, .17, .14)
        parking_angles = (0, -10, 10, -25, 25, -30, 30, -35, 35, -40, 40, -45, 45, -50, 50)
        for radius, angle in product(parking_radii, parking_angles):
            q = self.q.copy()
            q[0] += math.radians(angle)
            q[2] = radius
            goal = target[:2]-self.ball_local(q)[:2]
            x,y,z = frame[:3,:3].T @ (target-np.r_[goal,self.base_z]-frame[:3,3])
            if z >= 0 or (abs(x)+RADIUS)*f >= -z*335 or (abs(y)+RADIUS)*f >= -z*189:
                continue
            route = drive_path(self.base_xy, goal, self.rectangles)
            if not route:
                continue
            try:
                self.catcher_route(self.q,target-np.r_[goal,self.base_z],self.nearby(goal))
            except ValueError:
                continue
            for point in route:
                delta = point-self.base_xy
                steps = max(1, math.ceil(np.linalg.norm(delta)/.005))
                for _ in range(steps):
                    self.translate(delta/steps)
            return
        raise PickupStopped('no clear approach pose or route')

    def start_suction(self):
        self.advance()
        self.events.append('suction')
        self.suction = True

    def confirm_held(self):
        self.advance()
        center = self.ball_local(self.q)+np.r_[self.base_xy,self.base_z]
        return self.suction and np.linalg.norm(center-self.ball) < .005

    def stop_motion(self):
        self.events.append('end')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--competition', action='store_true',
                        help='Exercise a Blue08 pickup in the competition field box map')
    parser.add_argument('--library', required=True, type=Path)
    args = parser.parse_args()
    lib = args.library
    if args.competition:
        field = Field()
        ball = field.supplies['Blue08']
        io = Bench(lib,.72,'blue',scan_length=.20)
        origin = ball-io.ball
        boxes = list(field.walls)
        for p in field.camps.values():
            boxes.append((p-[RIM,RIM,0], p+[RIM,RIM,HEIGHT]))
        boxes.extend((p-RADIUS,p+RADIUS) for name,p in field.supplies.items() if name != 'Blue08')
        io.obstacles = [(a-origin,b-origin) for a,b in boxes]
        point = pickup(io,'blue')
        print(f'Blue08: {len(boxes)} field boxes, travel {io.travel:.3f} m, '
              f'centre error {1000*np.linalg.norm(point-io.ball):.2f} mm')
        return
    # Use theta=-110 deg where floor-height pickup (r=0.29, z=-0.155) clears the
    # lowered-LiDAR chassis keepouts in arm_model.inc without base reposition.
    for distance, color, expected_base in ((.48,'red',False), (.78,'blue',True)):
        io = Bench(lib, distance, color, theta_deg=-110)
        point = pickup(io, color)
        assert ('base approach' in io.events) == expected_base
        print(color, io.events, f'travel {io.travel:.3f} m, centre error {1000*np.linalg.norm(point-io.ball):.2f} mm')


if __name__ == '__main__':
    main()
