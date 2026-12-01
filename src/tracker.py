"""Asignación inicial por zonas y asociación conservadora del torso.

Las coordenadas siempre conservan la lateralidad anatómica del detector.
El espejo se usa solamente al elegir la zona inicial en pantalla.
"""
from dataclasses import dataclass
from itertools import permutations
from math import hypot

from .models import Point, Pose


TORSO = ("left_shoulder", "right_shoulder", "left_hip", "right_hip")


@dataclass
class _Track:
    center: tuple[float, float]
    timestamp: float
    points: dict[str, Point]


class TorsoTracker:
    def __init__(self, players: int = 2, mirror: bool = True,
                 smoothing: float = 0.5, confidence: float = 0.6):
        if players not in (1, 2):
            raise ValueError("Se admite uno o dos jugadores")
        self.players = players
        self.mirror = mirror
        self.smoothing = max(0.0, min(1.0, smoothing))
        self.confidence = confidence
        self.reset()

    def reset(self):
        self.tracks: dict[int, _Track] = {}
        self.issue = ""
        self.ambiguous = False

    def _center(self, pose):
        points = [pose.points.get(name) for name in TORSO]
        if any(p is None or p.confidence < self.confidence or
               not (0 <= p.x <= 1 and 0 <= p.y <= 1) for p in points):
            return None
        return (sum(p.x for p in points) / 4, sum(p.y for p in points) / 4)

    def _assign(self, player, pose, center):
        previous = self.tracks.get(player)
        # Never reuse an absent/low-confidence joint; a lost wrist stays lost.
        smooth = {}
        for name, point in pose.points.items():
            old = previous.points.get(name) if previous else None
            if (old is not None and point.confidence >= self.confidence
                    and old.confidence >= self.confidence
                    and pose.timestamp - previous.timestamp < 0.3):
                a = self.smoothing
                smooth[name] = Point(a * point.x + (1-a) * old.x,
                                     a * point.y + (1-a) * old.y,
                                     point.confidence)
            else:
                smooth[name] = point
        result = Pose(smooth, pose.timestamp, player, aspect=pose.aspect, world=pose.world)
        self.tracks[player] = _Track(center, pose.timestamp, smooth)
        return result

    def update(self, poses: list[Pose], now: float) -> dict[int, Pose]:
        self.issue = ""
        if self.ambiguous:
            self.issue = "Identidades ambiguas: volved a configuración para reasignar zonas"
            return {}
        candidates = [(pose, self._center(pose)) for pose in poses]
        candidates = [(pose, center) for pose, center in candidates if center is not None]
        if len(candidates) > self.players:
            # An extra person could steal a track; do not guess in this frame.
            self.issue = "Hay personas extra en el encuadre"
            return {}
        if len(candidates) == 2:
            a, b = candidates[0][1], candidates[1][1]
            if hypot(a[0] - b[0], a[1] - b[1]) < 0.13:
                self.ambiguous = bool(self.tracks)
                self.issue = "Jugadores demasiado juntos; separad los torsos"
                return {}

        assigned = {}
        remaining = list(range(len(candidates)))
        known = sorted(self.tracks)
        if known and remaining:
            # Exhaustive matching is tiny (at most 2!); score only feasible edges.
            choices = []
            for count in range(min(len(known), len(remaining)), 0, -1):
                for ids in permutations(known, count):
                    for indexes in permutations(remaining, count):
                        pairs = tuple(zip(ids, indexes))
                        cost = 0.0
                        valid = True
                        for player, index in pairs:
                            track = self.tracks[player]
                            center = candidates[index][1]
                            distance = hypot(center[0] - track.center[0],
                                             center[1] - track.center[1])
                            gap = max(0, now - track.timestamp)
                            # Long occlusions cannot justify unbounded jumps.
                            gate = min(0.26, 0.12 + gap * 0.22)
                            if distance > gate:
                                valid = False
                                break
                            cost += distance
                        if valid:
                            choices.append((cost, tuple(sorted(pairs))))
                if choices:
                    break
            choices = sorted(set(choices))
            if choices:
                if len(choices) > 1 and choices[1][0] - choices[0][0] < 0.045:
                    self.ambiguous = True
                    self.issue = "Seguimiento ambiguo; volved a configurar las zonas"
                    return {}
                for player, index in choices[0][1]:
                    pose, center = candidates[index]
                    assigned[player] = self._assign(player, pose, center)
                    remaining.remove(index)

        # New identities can only be created in unoccupied initial zones.
        for index in remaining:
            pose, center = candidates[index]
            screen_x = 1 - center[0] if self.mirror else center[0]
            if self.players == 1:
                player = 1
            elif screen_x < 0.45:
                player = 1
            elif screen_x > 0.55:
                player = 2
            else:
                continue
            if player not in self.tracks:
                assigned[player] = self._assign(player, pose, center)
        missing = [p for p in range(1, self.players + 1) if p not in assigned]
        if missing:
            self.issue = " / ".join(f"Jugador {p} fuera de cuadro o torso no visible" for p in missing)
        return assigned



def draw_poses(image, poses, mirror):
    """Dibuja la caja y articulaciones fiables sobre la imagen de vista."""
    import cv2
    height, width = image.shape[:2]
    for player, pose in poses.items():
        points = [(int((1 - p.x if mirror else p.x) * width), int(p.y * height))
                  for p in pose.points.values() if p.confidence >= .6]
        if not points:
            continue
        xs, ys = zip(*points)
        color = (40, 210, 50) if player == 1 else (255, 160, 30)
        cv2.rectangle(image, (min(xs), min(ys)), (max(xs), max(ys)), color, 2)
        cv2.putText(image, f"J{player}", (min(xs), max(20, min(ys) - 6)),
                    cv2.FONT_HERSHEY_SIMPLEX, .6, color, 2)
        for point in points:
            cv2.circle(image, point, 3, color, -1)
