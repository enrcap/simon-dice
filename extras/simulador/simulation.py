"""Explicit synthetic input for rehearsals; not evidence of camera accuracy."""
import numpy as np

from src.models import Point, Pose


def synthetic_pose(player, timestamp, action="rest", mirror=True, players=2):
    display_x = (0.27 if player == 1 else 0.73) if players == 2 else 0.5
    x = 1 - display_x if mirror else display_x
    # Facing camera: anatomical left is on the raw image's right.
    p = {"nose": Point(x, .18)}
    for side, dx in [("left", .055), ("right", -.055)]:
        p[side + "_shoulder"] = Point(x + dx, .30)
        p[side + "_elbow"] = Point(x + dx * 1.5, .43)
        p[side + "_wrist"] = Point(x + dx * 1.6, .55)
        p[side + "_hip"] = Point(x + dx * .7, .55)
        p[side + "_knee"] = Point(x + dx * .7, .73)
        p[side + "_ankle"] = Point(x + dx * .7, .92)
    if action in ("left", "both"):
        p["left_wrist"] = Point(x + .09, .10)
        p["left_elbow"] = Point(x + .12, .23)
    if action in ("right", "both"):
        p["right_wrist"] = Point(x - .09, .10)
        p["right_elbow"] = Point(x - .12, .23)
    if action == "squat":
        for key, point in list(p.items()):
            if not key.endswith(("knee", "ankle")):
                p[key] = Point(point.x, point.y + .15)
        p["left_knee"] = Point(x + .13, .78)
        p["right_knee"] = Point(x - .13, .78)
    if action == "hidden":
        p["left_wrist"] = Point(x + .1, .5, .1)
    return Pose(p, timestamp, player, aspect=1280 / 720)


def interpolate(previous, target):
    """Move synthetic bodies continuously instead of teleporting the hips."""
    if previous is None:
        return target
    alpha = min(1, max(0, (target.timestamp - previous.timestamp) / .12))
    points = {}
    for key, point in target.points.items():
        old = previous.points.get(key, point)
        points[key] = Point(old.x + alpha * (point.x - old.x),
                            old.y + alpha * (point.y - old.y), point.confidence)
    return Pose(points, target.timestamp, target.player_id, target.aspect)


def background():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    frame[:] = (27, 24, 18)
    for row in range(720):
        frame[row, :, :] += int(12 * row / 720)
    return frame
