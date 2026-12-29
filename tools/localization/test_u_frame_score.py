import math

import numpy as np

from tools.localization import u_frame_score as u

# U frame around the departure: back face 0.46 m ahead, sides 0.50 m left/right.
REFERENCE = [
    u.Face(np.array([1.0, 0.0]), .46, .98, np.array([.46, 0.0])),
    u.Face(np.array([0.0, 1.0]), .50, .28, np.array([.32, .50])),
    u.Face(np.array([0.0, -1.0]), .50, .28, np.array([.32, -.50])),
]


def seen_from(pose, faces=REFERENCE):
    out = []
    for face in faces:
        normal, distance = u.predict(face, pose)
        center = u.rot(-pose[2]) @ (face.center - np.asarray(pose[:2]))
        out.append(u.Face(normal, distance, face.length, center))
    return out


def test_three_faces_recover_full_pose():
    truth = np.array([-.004, .009, math.radians(.3)])
    pose = u.solve(u.associate(REFERENCE, seen_from(truth), np.zeros(3)))
    assert np.allclose(pose, truth, atol=1e-9)


def test_back_face_only_gives_x_and_yaw():
    truth = np.array([-1.5, .012, math.radians(.2)])
    pose = u.solve(u.associate(REFERENCE, seen_from(truth, REFERENCE[:1]), truth + [.01, -.02, 0]))
    assert math.isnan(pose[1])
    assert abs(pose[0] - truth[0]) < 1e-3          # small yaw couples a sub-mm term into X
    assert abs(pose[2] - truth[2]) < 1e-9


def test_side_face_without_overlap_is_not_used():
    # A side line seen far behind the reference segment (other part of the arm).
    far = [u.Face(np.array([0.0, 1.0]), .50, .40, np.array([-1.2 + 1.5, .50]))]
    pairs = u.associate(REFERENCE[1:2], far, np.array([-1.5, 0.0, 0.0]))
    assert pairs == []


def test_two_non_parallel_faces_fall_back_to_one_axis():
    truth = np.array([-.003, .02, 0.0])
    pose = u.solve(u.associate(REFERENCE, seen_from(truth, REFERENCE[:2]), np.zeros(3)))
    assert math.isnan(pose[1]) and abs(pose[0] - truth[0]) < 1e-9


def test_inconsistent_faces_are_rejected():
    measured = seen_from(np.zeros(3))
    measured[1] = u.Face(measured[1].normal, measured[1].distance + .05, measured[1].length, measured[1].center)
    assert u.solve(u.associate(REFERENCE, measured, np.zeros(3))) is None


def test_report_groups_by_condition():
    rows = [dict(order=i, condition=c, closure_xy_mm=v, closure_yaw_deg=0.0, far_scale=1.0, far_yaw_diff_deg=None)
            for i, (c, v) in enumerate([("off", 4.0), ("on", 1.0), ("on", 2.0), ("off", 6.0)], 1)]
    out = u.report(rows)
    assert out["off"]["runs"] == [1, 4] and out["off"]["closure_xy_mm"]["mean"] == 5.0
    assert out["on"]["closure_xy_mm"]["n"] == 2 and "far_yaw_diff_deg" not in out["on"]
