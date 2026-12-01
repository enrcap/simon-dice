"""Capture and inference workers; UI never waits for camera or model loading."""
from dataclasses import dataclass
import json
from pathlib import Path
import threading
import time

from .camera_open import open_camera
from .models import Point, Pose


LANDMARK_NAMES = {
    0: "nose", 11: "left_shoulder", 12: "right_shoulder",
    13: "left_elbow", 14: "right_elbow", 15: "left_wrist",
    16: "right_wrist", 23: "left_hip", 24: "right_hip",
    25: "left_knee", 26: "right_knee", 27: "left_ankle",
    28: "right_ankle",
}


@dataclass
class FramePacket:
    image: object
    poses: list[Pose]
    timestamp: float
    error: str = ""
    calibration_status: str = ""
    card_number: int | None = None
    card_contour: object = None
    pose_ready: bool = True





class CameraWorker:
    def __init__(self, camera: int, model_path: Path, players: int = 2, *,
                 calibration_path: Path | None = None, require_cards=False):
        self.camera = camera
        self.model_path = Path(model_path)
        self.players = players
        self.calibration_path = Path(calibration_path) if calibration_path is not None else None
        self._pose_allowed = threading.Event()
        self._pose_ready = threading.Event()
        if not require_cards:
            self._pose_allowed.set()
        self._stop = threading.Event()
        self._condition = threading.Condition()
        self._pending = None
        self._output = None
        self._threads = []

    def start(self):
        if self._threads:
            return
        self._stop.clear()
        self._threads = [threading.Thread(target=self._capture, daemon=True,
                                         name="SimonCapture"),
                         threading.Thread(target=self._inference, daemon=True,
                                         name="SimonPose")]
        for thread in self._threads:
            thread.start()

    def stop(self):
        self._stop.set()
        with self._condition:
            self._condition.notify_all()
        for thread in self._threads:
            thread.join(timeout=1.0)

    def latest(self) -> FramePacket | None:
        with self._condition:
            packet = self._output
            self._output = None
            return packet

    def allow_pose(self):
        self._pose_allowed.set()

    def _take_pending(self):
        with self._condition:
            self._condition.wait_for(lambda: self._pending is not None or self._stop.is_set(),
                                     timeout=0.25)
            if self._stop.is_set():
                return None
            pending, self._pending = self._pending, None
            return pending

    def _publish(self, packet):
        with self._condition:
            if not self._stop.is_set():
                if packet.pose_ready:
                    self._pose_ready.set()
                self._output = packet

    def _fail(self, message):
        with self._condition:
            self._output = FramePacket(None, [], time.monotonic(), message)
            self._stop.set()
            self._condition.notify_all()

    def _load_calibration(self):
        if self.calibration_path is None:
            return None, "Sin perfil de calibración óptica"
        try:
            record = json.loads(self.calibration_path.read_text(encoding="utf-8"))
            if not isinstance(record, dict):
                raise ValueError("el perfil no es un objeto JSON")
            return record, ""
        except FileNotFoundError:
            return None, "Sin perfil de calibración óptica"
        except (OSError, ValueError):
            return None, "No se pudo leer el perfil de calibración óptica"

    def _capture(self):
        camera = None
        try:
            import cv2
            camera = open_camera(self.camera)
            calibration, calibration_status = self._load_calibration()
            resolution = None
            maps = None
            while not self._stop.is_set():
                ok, frame = camera.read()
                captured_at = time.monotonic()
                if not ok or frame is None:
                    raise RuntimeError("Cámara desconectada o sin imagen")
                if calibration is not None and frame.shape[1::-1] != resolution:
                    resolution = frame.shape[1::-1]
                    try:
                        from calibration.profile import _calibration_maps
                        maps = _calibration_maps(calibration, self.camera, resolution)
                        calibration_status = "Calibración óptica aplicada"
                    except (TypeError, ValueError, cv2.error) as exc:
                        maps = None
                        calibration_status = f"Sin corrección óptica: {exc}"
                if maps is not None:
                    frame = cv2.remap(frame, *maps, cv2.INTER_LINEAR)
                with self._condition:
                    if self._stop.is_set():
                        break
                    self._pending = (frame, captured_at, calibration_status)
                    # Keep the live preview moving while imports, model loading
                    # and the first inference run on the other thread. Switch
                    # atomically to pose packets so capture cannot overwrite one.
                    if self._pose_allowed.is_set() and not self._pose_ready.is_set():
                        self._output = FramePacket(frame, [], captured_at,
                                                   calibration_status=calibration_status,
                                                   pose_ready=False)
                    self._condition.notify_all()
        except Exception as exc:
            self._fail(f"Cámara: {exc}")
        finally:
            if camera is not None:
                camera.release()

    def _read_cards(self):
        from .patterns import detectar_tarjeta

        while not self._stop.is_set() and not self._pose_allowed.is_set():
            pending = self._take_pending()
            if pending is not None:
                frame, timestamp, calibration_status = pending
                number, contour = detectar_tarjeta(frame)
                self._publish(FramePacket(frame, [], timestamp, calibration_status=calibration_status,
                                          card_number=number, card_contour=contour, pose_ready=False))

    def _inference(self):
        try:
            if not self._pose_allowed.is_set():
                self._read_cards()
            if self._stop.is_set():
                return
            import cv2
            import mediapipe as mp
            if not self.model_path.is_file():
                raise RuntimeError("Falta el modelo de pose. Ejecuta instalar.bat o tools/download_model.py.")
            options = mp.tasks.vision.PoseLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(self.model_path)),
                running_mode=mp.tasks.vision.RunningMode.VIDEO,
                num_poses=max(2, self.players),
                min_pose_detection_confidence=0.5,
                min_pose_presence_confidence=0.5,
                min_tracking_confidence=0.5,
                output_segmentation_masks=False,
            )
            last_ms = -1
            origin = time.monotonic()
            with mp.tasks.vision.PoseLandmarker.create_from_options(options) as detector:
                while not self._stop.is_set():
                    pending = self._take_pending()
                    if pending is None:
                        continue
                    frame, timestamp, calibration_status = pending
                    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                    image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                    stamp_ms = max(last_ms + 1, int((timestamp - origin) * 1000))
                    last_ms = stamp_ms
                    result = detector.detect_for_video(image, stamp_ms)
                    poses = []
                    for i, landmarks in enumerate(result.pose_landmarks):
                        points = {}
                        for index, name in LANDMARK_NAMES.items():
                            joint = landmarks[index]
                            visibility = joint.visibility if joint.visibility is not None else 0.0
                            presence = joint.presence if joint.presence is not None else 0.0
                            confidence = min(visibility, presence)
                            if not (0 <= joint.x <= 1 and 0 <= joint.y <= 1):
                                confidence = 0.0
                            points[name] = Point(joint.x, joint.y, confidence)
                        world = {}
                        if i < len(result.pose_world_landmarks):
                            for index, name in LANDMARK_NAMES.items():
                                if name.endswith(("_hip", "_knee", "_ankle")):
                                    joint = result.pose_world_landmarks[i][index]
                                    world[name] = (joint.x, joint.y, joint.z)
                        poses.append(Pose(points, timestamp, aspect=frame.shape[1] / frame.shape[0], world=world))
                    self._publish(FramePacket(frame, poses, timestamp, calibration_status=calibration_status))
        except Exception as exc:
            self._fail(f"Estimación de pose: {exc}")
