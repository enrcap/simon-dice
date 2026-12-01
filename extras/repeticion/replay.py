"""Short, bounded, in-memory JPEG replay with pose metadata."""
from collections import deque
from dataclasses import dataclass

from src.models import Pose


@dataclass(frozen=True)
class ReplayFrame:
    timestamp: float
    jpeg: bytes
    poses: dict[int, Pose]
    fps: float = 0.0

    def decode(self):
        import cv2
        import numpy as np
        return cv2.imdecode(np.frombuffer(self.jpeg, dtype=np.uint8), cv2.IMREAD_COLOR)


class ReplayBuffer:
    def __init__(self, seconds: float = 5, max_frames: int = 100):
        self.seconds = seconds
        self.frames = deque(maxlen=max_frames)
        self.last_timestamp = float("-inf")

    def clear(self):
        self.frames.clear()
        self.last_timestamp = float("-inf")

    def add(self, image, poses: dict[int, Pose], timestamp: float, *, fps=0.0):
        import cv2
        if image is None or timestamp <= self.last_timestamp:
            return
        # 20 fps bounds CPU cost and memory independently of camera frame rate.
        if timestamp - self.last_timestamp < 0.05:
            return
        height, width = image.shape[:2]
        if width > 960:
            image = cv2.resize(image, (960, max(1, round(height * 960 / width))))
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            return
        snapshot = {pid: Pose(dict(pose.points), pose.timestamp, pose.player_id,
                              aspect=pose.aspect, world=dict(pose.world))
                    for pid, pose in poses.items()}
        self.frames.append(ReplayFrame(timestamp, encoded.tobytes(), snapshot, fps))
        self.last_timestamp = timestamp
        while self.frames and timestamp - self.frames[0].timestamp > self.seconds:
            self.frames.popleft()

    def clip(self, center: float, before: float = 2, after: float = 0.6) -> list[ReplayFrame]:
        return [frame for frame in self.frames
                if center - before <= frame.timestamp <= center + after]
