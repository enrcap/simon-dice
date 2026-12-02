"""Geometric, temporal gesture recognition. No camera or game dependency.

All timestamps are captured with the same monotonic clock as the audio player.
Coordinates and names are anatomical; mirroring belongs exclusively to the view.
"""
from __future__ import annotations

import math
from statistics import median

from .models import Gesture, GestureEvent, Point, Pose, Settings


SIDES = ("left", "right")
CORE_POINTS = tuple(
    f"{side}_{joint}"
    for side in SIDES
    for joint in ("shoulder", "wrist", "hip")
)


def _angle(a: Point, b: Point, c: Point, aspect: float = 1.0) -> float:
    u, v = ((a.x - b.x) * aspect, a.y - b.y), ((c.x - b.x) * aspect, c.y - b.y)
    return _vector_angle(u, v)


def _vector_angle(u, v):
    denominator = math.hypot(*u) * math.hypot(*v)
    if not math.isfinite(denominator) or denominator < 1e-8:
        return 0.0
    cosine = max(-1.0, min(1.0, sum(a * b for a, b in zip(u, v)) / denominator))
    return math.degrees(math.acos(cosine))


class GestureRecognizer:
    def __init__(self, player_id: int, settings: Settings):
        self.player_id, self.settings = player_id, settings
        self.calibrated = False
        # Unlike instantaneous joint visibility, this also records whether a
        # movement could have begun while hidden. Pass it to the game engine.
        self.reliable = False
        self.calibration_error = "Colócate de pie con los brazos relajados"
        self.reference_hip_y = 0.0
        self.torso_size = 0.0
        self._standing_legs = {}
        self._last_hip_y: float | None = None
        self._smooth: dict[str, Point] = {}
        self._last_time: float | None = None
        self._last_visible_at: float | None = None
        self._armed = False
        self._rest_since: float | None = None
        self._candidate: Gesture | None = None
        self._arm_started: dict[str, float] = {}
        self._squat_started: float | None = None
        self._raised: set[str] = set()
        self._held_since: float | None = None
        self._candidate_confidence = 1.0

    def visible(self, pose: Pose | None) -> bool:
        return pose is not None and self._pose_confidence(pose) >= self.settings.confidence

    @staticmethod
    def _confidence(pose: Pose, *names: str) -> float:
        confidence = 1.0
        for name in names:
            joint = pose.points.get(name)
            if (joint is None or not (0.005 <= joint.x <= 0.995 and 0.005 <= joint.y <= 0.995)
                    or not math.isfinite(joint.confidence)):
                return 0.0
            confidence = min(confidence, joint.confidence)
        return confidence

    def _leg_confidence(self, pose: Pose, side: str) -> float:
        return self._confidence(pose, f"{side}_hip", f"{side}_knee", f"{side}_ankle")

    def _pose_confidence(self, pose: Pose) -> float:
        return min(self._confidence(pose, *CORE_POINTS),
                   max(self._leg_confidence(pose, side) for side in SIDES))

    @staticmethod
    def _hip_y(points: dict[str, Point]) -> float:
        return (points["left_hip"].y + points["right_hip"].y) / 2

    @staticmethod
    def _torso(points: dict[str, Point]) -> float:
        shoulder_y = (points["left_shoulder"].y + points["right_shoulder"].y) / 2
        return GestureRecognizer._hip_y(points) - shoulder_y

    @staticmethod
    def _leg_geometry(pose: Pose, side: str):
        names = [f"{side}_{joint}" for joint in ("hip", "knee", "ankle")]
        hip, knee, ankle = (pose.points[name] for name in names)
        angle = _angle(hip, knee, ankle, pose.aspect)
        depth_angle = None
        if all(name in pose.world for name in names):
            a, b, c = (pose.world[name] for name in names)
            angle_3d = _vector_angle(tuple(x - y for x, y in zip(a, b)),
                                     tuple(x - y for x, y in zip(c, b)))
            if angle_3d > 0:
                depth_angle = angle_3d
        return angle, depth_angle, ankle.y - hip.y, ankle.y

    def is_rest(self, pose: Pose | None) -> bool:
        if not self.visible(pose):
            return False
        points = pose.points
        torso = self.torso_size if self.calibrated else self._torso(points)
        if torso < 0.06:
            return False
        arms_down = all(points[f"{s}_wrist"].y > points[f"{s}_shoulder"].y + .32 * torso
                        for s in ("left", "right"))
        if not self.calibrated:
            if any(self._leg_confidence(pose, side) < self.settings.confidence for side in SIDES):
                return False
            legs = (self._leg_geometry(pose, side) for side in SIDES)
            return arms_down and all(angle > 150 and (depth is None or depth > 145)
                                     for angle, depth, _, _ in legs)
        standing = False
        for side in SIDES:
            if self._leg_confidence(pose, side) < self.settings.confidence:
                continue
            angle, depth, _, _ = self._leg_geometry(pose, side)
            ref_angle, ref_depth, _, _ = self._standing_legs[side]
            if angle >= ref_angle - 15 and (depth is None or ref_depth is None or depth >= ref_depth - 17):
                standing = True
        near_reference = abs(self._hip_y(points) - self.reference_hip_y) < .17 * torso
        return arms_down and standing and near_reference

    def calibrate(self, poses: list[Pose]) -> bool:
        """Accept a stable neutral sample; a rejected sample never erases calibration."""
        valid = [p for p in poses if self.is_rest(p)
                 and all(self._leg_confidence(p, side) >= self.settings.confidence for side in SIDES)]
        if len(valid) < 10 or valid[-1].timestamp - valid[0].timestamp < .3:
            self.calibration_error = "Mantén brazos abajo y cuerpo completo visible"
            return False
        torso = median(self._torso(p.points) for p in valid)
        hips = [self._hip_y(p.points) for p in valid]
        if torso < .06 or max(hips) - min(hips) > .18 * torso:
            self.calibration_error = "Quédate quieto para calibrar la postura"
            return False
        self.reference_hip_y, self.torso_size = median(hips), torso
        for side in SIDES:
            angles, depths, heights, feet = zip(*(self._leg_geometry(p, side) for p in valid))
            depths = [d for d in depths if d is not None]
            self._standing_legs[side] = (median(angles), median(depths) if depths else None,
                                         median(heights), median(feet))
        self.calibrated = True
        self.reliable = True
        self.calibration_error = ""
        self._smooth.clear()
        self._clear_motion()
        self._armed = True
        self._rest_since = valid[-1].timestamp
        self._last_time = None
        self._last_visible_at = None
        self._last_hip_y = None
        return True

    def _clear_motion(self) -> None:
        self._candidate = self._held_since = self._squat_started = None
        self._arm_started.clear()
        self._raised.clear()

    def _reset_uncertain(self) -> None:
        self._clear_motion()
        self._rest_since = None
        self._armed = False
        self.reliable = False
        self._last_hip_y = None
        self._smooth.clear()

    def _hand_height(self, pose: Pose, side: str) -> float:
        return (pose.points[f"{side}_shoulder"].y - pose.points[f"{side}_wrist"].y) / self.torso_size

    def _record_onsets(self, pose: Pose, now: float) -> None:
        # Use unsmoothed joints for timing. Bending the legs or moving the
        # other arm cannot start this hand's gesture before the audio ends.
        for side in SIDES:
            if self._hand_height(pose, side) >= -.32:
                self._arm_started.setdefault(side, now)
        if self._squat_started is None and self._hip_y(pose.points) - self.reference_hip_y >= .10 * self.torso_size:
            self._squat_started = now

    def _onset(self, gesture: Gesture, now: float) -> float:
        if gesture == Gesture.SQUAT:
            return now if self._squat_started is None else self._squat_started
        sides = SIDES if gesture == Gesture.BOTH else (gesture.value,)
        return min(self._arm_started.get(side, now) for side in sides)

    def _squat_confidence(self, pose: Pose) -> float:
        torso = self.torso_size
        if self._hip_y(pose.points) - self.reference_hip_y < .20 * torso:
            return 0.0
        evidence = 0.0
        for side in SIDES:
            confidence = self._leg_confidence(pose, side)
            if confidence < self.settings.confidence:
                continue
            angle, depth, height, foot = self._leg_geometry(pose, side)
            ref_angle, ref_depth, ref_height, ref_foot = self._standing_legs[side]
            shortening = ref_height - height
            bent = ref_angle - angle >= 14 and 0 < angle < 158
            if depth is not None and ref_depth is not None:
                bent |= ref_depth - depth >= 14 and depth < 158
            # In a frontal view, projected joints can stay aligned even as the
            # thigh moves towards the camera. A planted foot plus clear leg
            # shortening recovers that case and rejects whole-body translation.
            planted = abs(foot - ref_foot) <= .14 * torso
            if shortening >= .16 * torso and (bent or (planted and shortening >= .27 * torso)):
                evidence = max(evidence, confidence)
        return evidence

    def _classify(self, pose: Pose, *, rising: bool) -> tuple[Gesture | None, float]:
        confidence = self._pose_confidence(pose)
        heights = {side: self._hand_height(pose, side) for side in SIDES}
        # Enter above the shoulder and tolerate a few pixels of jitter once up.
        self._raised = {side for side, height in heights.items()
                        if height >= (.015 if side in self._raised else .06)}
        squat_confidence = self._squat_confidence(pose)
        if squat_confidence and not rising and max(heights.values()) <= .45:
            return Gesture.SQUAT, min(confidence, squat_confidence)
        if len(self._raised) == 2:
            return Gesture.BOTH, confidence
        if "left" in self._raised and heights["right"] <= .025:
            return Gesture.LEFT, confidence
        if "right" in self._raised and heights["left"] <= .025:
            return Gesture.RIGHT, confidence
        return None, confidence

    def update(self, pose: Pose | None, now: float) -> list[GestureEvent]:
        """Emit once per excursion from rest, preserving a visible onset.

        A unilateral rise waits for both_grace before confirmation, allowing it
        to become BOTH with the original onset. No second event occurs until
        both arms and knees return to the calibrated neutral posture.
        """
        if not self.calibrated:
            return []
        if self._last_time is not None and now <= self._last_time:
            return []
        gap = self._last_time is not None and now - self._last_time > self.settings.visibility_grace
        self._last_time = now
        if not self.visible(pose):
            if (self._armed and self._candidate is not None and self._last_visible_at is not None
                    and now - self._last_visible_at <= .12):
                self.reliable = False
                self._held_since = None
                return []
            self._reset_uncertain()
            return []
        if gap:
            self._reset_uncertain()
        hip_y = self._hip_y(pose.points)
        rising = self._last_hip_y is not None and self._last_hip_y - hip_y > .025 * self.torso_size
        self._last_hip_y = hip_y
        raw_rest = self.is_rest(pose)
        interrupted = not self.reliable and self._candidate is not None
        if interrupted and (raw_rest or now - self._last_visible_at > .12):
            self._reset_uncertain()
            interrupted = False
        self._last_visible_at = now
        if self._armed:
            self._record_onsets(pose, now)
        alpha = min(1.0, max(.01, self.settings.smoothing))
        current = {}
        for key, point in pose.points.items():
            previous = self._smooth.get(key, point)
            if min(point.confidence, previous.confidence) < self.settings.confidence:
                previous = point
            current[key] = Point(alpha * point.x + (1 - alpha) * previous.x,
                                 alpha * point.y + (1 - alpha) * previous.y,
                                 point.confidence)
        self._smooth = current
        smooth_pose = Pose(current, now, self.player_id, pose.aspect, pose.world)
        if raw_rest and self.is_rest(smooth_pose):
            if self._rest_since is None:
                self._rest_since = now
            if now - self._rest_since >= self.settings.rest_seconds:
                self._armed = True
                self.reliable = True
                self._clear_motion()
            return []
        self._rest_since = None
        if not self._armed:
            return []
        detected, confidence = self._classify(smooth_pose, rising=rising)
        if interrupted:
            if detected != self._candidate:
                self._reset_uncertain()
                return []
            self.reliable = True
        if detected is None:
            # Do not count discontinuous holds as a stable confirmation.
            self._held_since = None
            return []
        if self._candidate is None:
            self._candidate = detected
            self._held_since = now
            self._candidate_confidence = confidence
        elif detected != self._candidate:
            self._candidate = detected
            self._held_since = now
            self._candidate_confidence = min(self._candidate_confidence, confidence)
        elif self._held_since is None:
            self._held_since = now
        else:
            self._candidate_confidence = min(self._candidate_confidence, confidence)
        enough_hold = now - self._held_since >= self.settings.hold_seconds
        enough_grace = (detected not in (Gesture.LEFT, Gesture.RIGHT)
                        or now - self._held_since >= self.settings.both_grace)
        if enough_hold and enough_grace:
            event = GestureEvent(self.player_id, detected, self._onset(detected, now), now,
                                 self._candidate_confidence)
            self._armed = False
            return [event]
        return []
