"""Ventana básica del núcleo: vídeo, acceso y partida en texto."""
import argparse
from collections import deque
from pathlib import Path
import sys
import time

import cv2

ROOT = Path(__file__).resolve().parents[1]
TITLE = "Simon dice | Esc: salir"
class Partida:
    """Adapta los fotogramas del núcleo al motor de juego en texto."""

    def __init__(self, mirror):
        from .gestures import GestureRecognizer
        from .game import GameEngine
        from .models import Settings
        from .tracker import TorsoTracker

        self.settings = Settings(mirror=mirror, speedup=False)
        self.tracker = TorsoTracker(2, mirror=mirror)
        self.players = {p: GestureRecognizer(p, self.settings) for p in (1, 2)}
        self.samples = {p: deque(maxlen=15) for p in self.players}
        self.engine = GameEngine(self.settings)
        self.status = "Colocaos en las zonas iniciales, de pie y con los brazos abajo."
        self.ready = False
        self.result_until = 0
        self.poses = {}

    def process(self, packet):
        stamp = packet.timestamp
        self.poses = self.tracker.update(packet.poses, stamp)
        if self.tracker.ambiguous:
            self.__init__(self.settings.mirror)
            self.status = "Colocaos de nuevo en las zonas iniciales."
            return
        active = self.engine.deadline is not None and self.engine._active
        required = self.engine.alive
        ready = bool(required)
        for player in required:
            recognizer = self.players[player]
            pose = self.poses.get(player)
            visible = recognizer.visible(pose)
            if not recognizer.calibrated:
                if visible:
                    self.samples[player].append(pose)
                    if len(self.samples[player]) == 15:
                        recognizer.calibrate(list(self.samples[player]))
                else:
                    self.samples[player].clear()
            events = recognizer.update(pose, stamp)
            ready &= recognizer.calibrated and recognizer.is_rest(pose) and recognizer.reliable
            if active:
                self.engine.observe(player, visible and recognizer.reliable, stamp)
                for event in events:
                    self.engine.handle_event(event)
        self.ready = ready and not active and not self.engine.finished and stamp >= self.result_until
        if active:
            if stamp >= self.engine.confirmation_deadline:
                result = self.engine.resolve(stamp)
                decisions = " | ".join(f"J{p}: {r.reason}" for p, r in result.players.items())
                self.status = result.reason if result.invalid else decisions
                if self.engine.finished and self.engine.winner:
                    self.status = f"Gana J{self.engine.winner}. " + self.status
                self.result_until = stamp + 1
            else:
                remaining = max(0, self.engine.deadline - stamp)
                self.status = f"{self.engine.command.phrase}  {remaining:.1f} s"
        elif self.ready:
            self.status = "Listos. Pulsa ESPACIO para la siguiente orden."

    def start_round(self, stamp):
        if self.ready:
            self.engine.next_command()
            self.engine.begin_response(stamp)
            self.ready = False


def label(image, text, line=0):
    text = text.encode("ascii", errors="replace").decode()
    at = (12, 28 + line * 30)
    cv2.putText(image, text, at, cv2.FONT_HERSHEY_SIMPLEX, .65, (0, 0, 0), 4)
    cv2.putText(image, text, at, cv2.FONT_HERSHEY_SIMPLEX, .65, (255, 255, 255), 1)


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if "--arcade" in argv:
        from extras.interfaz_arcade.launcher import main as arcade
        return arcade([arg for arg in argv if arg != "--arcade"])
    parser = argparse.ArgumentParser(description="Simón dice con webcam")
    parser.add_argument("--camera", type=int, default=0, choices=range(10))
    parser.add_argument("--sin-espejo", action="store_true")
    parser.add_argument("--debug", action="store_true", help="Activa el salto de tarjetas con P")
    parser.add_argument("--arcade", action="store_true")
    args = parser.parse_args(argv)
    from .camera import CameraWorker
    profile = ROOT / "calibration" / "parametros.json"
    model = ROOT / "models" / "pose_landmarker_full.task"
    mirror = not args.sin_espejo
    from .decoder import Acceso
    from .patterns import zona_tarjeta
    access = Acceso()
    game = Partida(mirror) if (ROOT / "src" / "gestures.py").is_file() else None
    camera = CameraWorker(args.camera, model, calibration_path=profile, require_cards=True)
    stamps = deque(maxlen=30)
    camera.start()
    last_image = None
    last_received = time.monotonic()
    from .tracker import draw_poses
    poses = {}
    try:
        while True:
            packet = camera.latest()
            if packet is not None and packet.error:
                raise RuntimeError(packet.error)
            if packet is not None:
                last_received = time.monotonic()
                last_image = packet.image
                stamps.append(packet.timestamp)
            if time.monotonic() - last_received > 20:
                raise RuntimeError("No llegan imágenes recientes de la webcam.")
            if last_image is None:
                time.sleep(.01)
                continue
            image = last_image.copy()
            if mirror and access is None:
                image = cv2.flip(image, 1)
            if len(stamps) > 1 and stamps[-1] > stamps[0]:
                label(image, f"FPS {(len(stamps) - 1) / (stamps[-1] - stamps[0]):.1f}")
            if access is not None:
                x1, y1, x2, y2 = zona_tarjeta(image)
                cv2.rectangle(image, (x1, y1), (x2, y2), (0, 215, 255), 2)
                if packet is not None:
                    number = packet.card_number
                    if access.actualizar(number, packet.timestamp):
                        access = None
                        camera.allow_pose()
                if access is not None:
                    label(image, f"{len(access.secuencia)}/4  {access.aviso}", 1)
            elif packet is not None and not packet.pose_ready:
                label(image, "Preparando deteccion corporal...", 1)
            else:
                if packet is not None:
                    poses = dict(enumerate(packet.poses, 1))
                    if game is not None:
                        game.process(packet)
                draw_poses(image, game.poses if game is not None else poses, mirror)
                if game is not None:
                    label(image, game.status, 1)
            cv2.imshow(TITLE, image)
            key = cv2.waitKey(1) & 255
            if key in (27, ord("q")) or cv2.getWindowProperty(TITLE, cv2.WND_PROP_VISIBLE) < 1:
                return 0
            if access is not None and key == ord("r"):
                access = Acceso()
            if access is not None and args.debug and key == ord("p"):
                access = None
                camera.allow_pose()
            if access is None and game is not None and key == 32:
                game.start_round(time.monotonic())
    except (RuntimeError, cv2.error) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        camera.stop()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    raise SystemExit(main())
