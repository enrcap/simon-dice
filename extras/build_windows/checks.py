"""Checks the delivered runtime, including bundled native DLLs and pose model."""
import json
from pathlib import Path
import time
import wave

from extras.voz.phrases import RECORDINGS


def _verify_wave_player(sample: Path):
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtMultimedia import QMediaPlayer

    player = QMediaPlayer()
    loop = QEventLoop()
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(loop.quit)
    terminal = {QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.InvalidMedia}
    player.mediaStatusChanged.connect(lambda status: loop.quit() if status in terminal else None)
    player.setSource(QUrl.fromLocalFile(str(sample)))
    if player.mediaStatus() not in terminal:
        timer.start(5000)
        loop.exec()
    if player.mediaStatus() != QMediaPlayer.MediaStatus.LoadedMedia:
        raise RuntimeError(f"El reproductor no pudo cargar la voz: {player.errorString()}")
    player.setSource(QUrl())


def verify_runtime(root: Path, assets: Path, camera_index=None):
    report = {"ok": False, "camera_requested": camera_index is not None}
    try:
        import cv2
        import mediapipe as mp
        import numpy as np
        from PySide6.QtTextToSpeech import QTextToSpeech
        speech = QTextToSpeech()
        report["spanish_voices"] = [loc.name() for loc in speech.availableLocales()
                                    if loc.name().startswith("es")]
        for name in RECORDINGS.values():
            with wave.open(str(assets / "extras" / "voz" / "grabaciones" / name), "rb") as clip:
                if clip.getnframes() == 0:
                    raise RuntimeError(f"Grabación vacía: {name}")
        report["recorded_phrases"] = len(RECORDINGS)
        _verify_wave_player(assets / "extras" / "voz" / "grabaciones" / "simon_squat.wav")
        report["wave_player_ready"] = True
        report["opencv"] = cv2.__version__
        report["mediapipe"] = mp.__version__
        options = mp.tasks.vision.PoseLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(assets / "models" / "pose_landmarker_full.task")),
            running_mode=mp.tasks.vision.RunningMode.VIDEO, num_poses=2,
        )
        with mp.tasks.vision.PoseLandmarker.create_from_options(options) as model:
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((360, 640, 3), dtype=np.uint8))
            model.detect_for_video(image, 1)
            model.detect_for_video(image, 100)
        report["pose_model_loaded"] = True
        if camera_index is not None:
            from src.camera import CameraWorker
            camera = CameraWorker(camera_index, assets / "models" / "pose_landmarker_full.task")
            camera.start()
            frames, people, latest_delay = 0, 0, None
            start = time.monotonic()
            try:
                while time.monotonic() - start < 8:
                    packet = camera.latest()
                    if packet is None:
                        time.sleep(.02)
                        continue
                    if packet.error:
                        raise RuntimeError(packet.error)
                    frames += 1
                    people = max(people, len(packet.poses))
                    latest_delay = round((time.monotonic() - packet.timestamp) * 1000, 1)
                    report["resolution"] = list(packet.image.shape[1::-1])
            finally:
                camera.stop()
            report["camera"] = {"index": camera_index, "frames": frames,
                                "max_people": people, "last_delay_ms": latest_delay}
            if frames < 3:
                raise RuntimeError("No se han recibido suficientes imágenes de la webcam")
        report["ok"] = True
    except Exception as exc:
        report["error"] = str(exc)
    output = root / "outputs"
    output.mkdir(exist_ok=True, parents=True)
    (output / "comprobacion_runtime.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
