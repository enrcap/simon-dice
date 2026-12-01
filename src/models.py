from dataclasses import dataclass, field
from enum import Enum


class Gesture(str, Enum):
    LEFT = "left"
    RIGHT = "right"
    BOTH = "both"
    SQUAT = "squat"


GESTURE_LABELS = {
    Gesture.LEFT: "mano izquierda", Gesture.RIGHT: "mano derecha",
    Gesture.BOTH: "las dos manos", Gesture.SQUAT: "agacharse",
}


@dataclass(frozen=True)
class Point:
    x: float
    y: float
    confidence: float = 1.0


@dataclass
class Pose:
    points: dict[str, Point]
    timestamp: float
    player_id: int = 0
    # Width / height restores Euclidean angles from normalized image axes.
    aspect: float = 1.0
    # Optional depth estimates from the same RGB frame, in meters.
    world: dict[str, tuple[float, float, float]] = field(default_factory=dict)


@dataclass(frozen=True)
class GestureEvent:
    player_id: int
    gesture: Gesture
    started_at: float
    confirmed_at: float
    confidence: float


@dataclass(frozen=True)
class Command:
    gesture: Gesture
    valid: bool

    @property
    def phrase(self) -> str:
        if self.valid:
            return {Gesture.LEFT: "Simón dice que levantes la mano izquierda",
                    Gesture.RIGHT: "Simón dice que levantes la mano derecha",
                    Gesture.BOTH: "Simón dice que levantes las dos manos",
                    Gesture.SQUAT: "Simón dice que te agaches"}[self.gesture]
        return {Gesture.LEFT: "Levanta la mano izquierda",
                Gesture.RIGHT: "Levanta la mano derecha",
                Gesture.BOTH: "Levanta las dos manos",
                Gesture.SQUAT: "Agáchate"}[self.gesture]


@dataclass
class Settings:
    players: int = 2
    response_seconds: float = 3.2
    minimum_response: float = 0.5
    speedup: bool = True
    hold_seconds: float = 0.20
    both_grace: float = 0.30
    rest_seconds: float = 0.25
    confidence: float = 0.60
    smoothing: float = 0.5
    visibility_grace: float = 0.35
    min_coverage: float = 0.85
    seed: int = 42
    mirror: bool = True
    camera: int = 0
    sequence_path: str = ""


@dataclass
class PlayerResult:
    player_id: int
    eliminated: bool
    reason: str
    event: GestureEvent | None = None


@dataclass
class RoundResult:
    round_number: int
    command: Command
    players: dict[int, PlayerResult] = field(default_factory=dict)
    invalid: bool = False
    reason: str = ""
