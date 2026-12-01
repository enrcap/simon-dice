from collections import deque
import json
import math
from pathlib import Path
import time

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog,
    QFormLayout, QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
    QPushButton, QProgressBar, QSpinBox, QVBoxLayout, QWidget)

from .arcade import ArcadeBoard, ArcadeMark, BLUE, GREEN, PLAYER_COLORS, RED, YELLOW, font, register_fonts, stylesheet
from extras.voz.audio import Audio
from src.decoder import CLAVE, Acceso
from src.processing import zona_tarjeta
from src.game import GameEngine
from src.gestures import GestureRecognizer
from src.models import Command, Gesture, GESTURE_LABELS, Settings
from extras.voz.phrases import AUDIO_TEST, DRAW, INTRO, PRACTICE_END, RESET, WINNERS

class ReplayBuffer:
    def __init__(self, **kwargs):
        pass

    def clear(self):
        pass

    def add(self, *args, **kwargs):
        pass

    def clip(self, *args, **kwargs):
        return []


class SessionLog:
    def __init__(self, *args):
        pass

    def write(self, *args, **kwargs):
        pass

    def close(self):
        pass

from extras.simulador.simulation import background, synthetic_pose, interpolate
from src.tracker import TorsoTracker
from .video_widget import VideoWidget
from src.camera import CameraWorker

class GameWindow(QMainWindow):
    def __init__(self, root: Path, assets: Path, simulate=False, smoke=False, debug=False):
        super().__init__()
        self.root, self.assets = root, assets
        self.settings = Settings()
        self.access = None
        self.calibration_file = None
        self.worker = None
        self.log = None
        self.engine = None
        self.phase = "setup"
        self.poses = {}
        self.latest_timestamp = 0.0
        self.frame_times = deque(maxlen=31)
        self.fps = 0.0
        self.last_packet_wall = time.monotonic()
        self.frame = None
        self.recognizers = {}
        self.samples = {}
        self.ready_since = None
        self.pose_loading = False
        self.phase_until = 0
        self.attempt_id = 0
        self.events_during_phrase = []
        self.observations_during_phrase = []
        self.command_started_at = None
        self.preview_gesture = None
        self.last_result = None
        self.replay_frames = []
        self.replay_started = None
        self.buffer = ReplayBuffer(seconds=15, max_frames=180)
        self.last_buffer_time = 0
        self.sim_actions = {1: "rest", 2: "rest"}
        self.sim_current = {}
        self.smoke = smoke
        self.debug = debug
        self.simulation_active = False
        self.setWindowTitle("Simón Dice · Arcade")
        self.resize(1440, 900)
        self.setMinimumSize(1060, 740)
        register_fonts(assets)
        self.setStyleSheet(stylesheet(assets))
        self._build_ui(simulate)
        self.audio = Audio(root / "outputs" / "audio", silent=smoke, parent=self, recordings=assets / "extras" / "voz" / "grabaciones")
        self.audio.started.connect(self._audio_started)
        self.audio.finished.connect(self._audio_finished)
        self.audio.failed.connect(self._audio_error)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(25)
        self.shortcuts = []
        for key, fn in [("F11", self.toggle_fullscreen), ("Escape", self.escape), ("Space", self._space), ("R", self._replay_or_reset_access)]:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(fn)
            self.shortcuts.append(shortcut)
        if simulate:
            QTimer.singleShot(50, self.connect_camera)

    @staticmethod
    def _label(text, role):
        label = QLabel(text)
        label.setObjectName(role)
        return label

    @staticmethod
    def _property(widget, name, value):
        if widget.property(name) != value:
            widget.setProperty(name, value)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def _build_ui(self, simulate):
        container = QWidget()
        container.setObjectName("appRoot")
        self.setCentralWidget(container)
        outer = QVBoxLayout(container)
        outer.setContentsMargins(24, 16, 24, 12)
        outer.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(14)
        header.addWidget(ArcadeMark())
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(self._label("CONSOLA DE GESTOS", "eyebrow"))
        title = self._label("SIMÓN DICE", "title")
        title.setFont(font("Space Grotesk", 40, QFont.Weight.Bold, -1.4))
        titles.addWidget(title)
        header.addLayout(titles)
        header.addStretch()
        self.badge = self._label("●  CONFIGURACIÓN", "badge")
        header.addWidget(self.badge, 0, Qt.AlignmentFlag.AlignVCenter)
        fullscreen = QPushButton("Pantalla completa")
        fullscreen.setToolTip("F11 · Pantalla completa")
        fullscreen.clicked.connect(self.toggle_fullscreen)
        header.addWidget(fullscreen)
        outer.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(16)
        self._build_settings(simulate)
        body.addLayout(self._build_camera_column(), 7)
        body.addWidget(self._build_console(), 4)
        outer.addLayout(body, 1)

        footer = QHBoxLayout()
        footer.addWidget(self._label("SIMÓN / ARCADE", "eyebrow"))
        footer.addStretch()
        footer.addWidget(self._label("F11  Pantalla completa     ·     Espacio  Empezar     ·     R  Repetir / Reiniciar clave     ·     Esc  Configuración", "muted"))
        outer.addLayout(footer)

    def _build_camera_column(self):
        column = QVBoxLayout()
        column.setSpacing(10)
        stage = QFrame()
        stage.setObjectName("stage")
        view = QVBoxLayout(stage)
        view.setContentsMargins(14, 11, 14, 14)
        view.setSpacing(9)
        heading = QHBoxLayout()
        heading.addWidget(self._label("Cámara", "sectionTitle"))
        heading.addStretch()
        self.camera_tag = self._label("●  SIN SEÑAL", "tag")
        heading.addWidget(self.camera_tag)
        view.addLayout(heading)
        self.video = VideoWidget()
        view.addWidget(self.video, 1)
        self.calibration_note = self._label("", "muted")
        self.calibration_note.setWordWrap(True)
        self.calibration_note.hide()
        view.addWidget(self.calibration_note)
        column.addWidget(stage, 1)

        cards = QHBoxLayout()
        cards.setSpacing(10)
        self.cards = {}
        for player, color in PLAYER_COLORS.items():
            card = QFrame()
            card.setObjectName("playerCard")
            layout = QVBoxLayout(card)
            layout.setContentsMargins(13, 10, 13, 10)
            layout.setSpacing(4)
            identity = QHBoxLayout()
            identity.setSpacing(8)
            led = QFrame()
            led.setFixedSize(8, 8)
            led.setStyleSheet(f"background: {color}; border-radius: 4px;")
            identity.addWidget(led)
            identity.addWidget(self._label(f"JUGADOR {player:02d}", "eyebrow"))
            identity.addStretch()
            layout.addLayout(identity)
            status = self._label("Esperando al jugador", "sectionTitle")
            status.setWordWrap(True)
            detail = self._label("Brazos abajo · de pie", "muted")
            detail.setWordWrap(True)
            layout.addWidget(status)
            layout.addWidget(detail)
            self.cards[player] = (card, status, detail)
            cards.addWidget(card, 1)
        column.addLayout(cards)

        self.setup_bar = QFrame()
        self.setup_bar.setObjectName("setupBar")
        quick = QHBoxLayout(self.setup_bar)
        quick.setContentsMargins(12, 8, 12, 8)
        quick.addWidget(self._label("MODO", "eyebrow"))
        self.mode = QComboBox()
        self.mode.addItems(["Duelo · 2 jugadores", "Práctica · 1 jugador"])
        self.mode.setAccessibleName("Modalidad")
        quick.addWidget(self.mode, 1)
        quick.addWidget(self._label("CÁMARA", "eyebrow"))
        self.camera_index = QSpinBox()
        self.camera_index.setRange(0, 9)
        self.camera_index.setFixedWidth(62)
        self.camera_index.setAccessibleName("Cámara")
        quick.addWidget(self.camera_index)
        self.connect_button = QPushButton("Conectar / aplicar")
        self.connect_button.clicked.connect(self.connect_camera)
        quick.addWidget(self.connect_button)
        column.addWidget(self.setup_bar)

        self.sim_panel = QFrame()
        self.sim_panel.setObjectName("setupBar")
        sim_layout = QHBoxLayout(self.sim_panel)
        sim_layout.setContentsMargins(12, 7, 12, 7)
        sim_layout.addWidget(self._label("SIMULACIÓN", "eyebrow"))
        self.sim_boxes = {}
        for player in (1, 2):
            box = QComboBox()
            box.setAccessibleName(f"Simular jugador {player}")
            for label, action in [("Reposo", "rest"), ("Mano izquierda", "left"), ("Mano derecha", "right"),
                                  ("Dos manos", "both"), ("Agacharse", "squat"), ("Brazo oculto", "hidden"),
                                  ("Fuera de cuadro", "missing")]:
                box.addItem(label, action)
            box.currentIndexChanged.connect(lambda _, p=player, b=box: self.sim_actions.__setitem__(p, b.currentData()))
            sim_layout.addWidget(self._label(f"J{player}", "muted"))
            sim_layout.addWidget(box, 1)
            self.sim_boxes[player] = box
        column.addWidget(self.sim_panel)
        self.sim_panel.setVisible(self.simulate.isChecked())
        return column

    def _build_console(self):
        console = QFrame()
        console.setObjectName("console")
        console.setMinimumWidth(338)
        console.setMaximumWidth(540)
        layout = QVBoxLayout(console)
        layout.setContentsMargins(15, 11, 15, 14)
        layout.setSpacing(9)
        heading = QHBoxLayout()
        heading.addWidget(self._label("Tablero", "sectionTitle"))
        heading.addStretch()
        heading.addWidget(self._label(f"{len(Gesture)} GESTOS", "tag"))
        layout.addLayout(heading)
        self.board = ArcadeBoard()
        layout.addWidget(self.board, 1)

        self.command_panel = QFrame()
        self.command_panel.setObjectName("commandPanel")
        command_layout = QVBoxLayout(self.command_panel)
        command_layout.setContentsMargins(13, 10, 13, 12)
        command_layout.setSpacing(5)
        self.phase_label = self._label("01  /  PREPARA EL ESPACIO", "eyebrow")
        self.command_label = self._label("Todo listo para jugar", "command")
        self.command_label.setWordWrap(True)
        self.hint = self._label("Colócate de pie con los brazos relajados y el cuerpo completo visible.", "muted")
        self.hint.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Tiempo restante")
        for widget in (self.phase_label, self.command_label, self.hint, self.progress):
            command_layout.addWidget(widget)
        layout.addWidget(self.command_panel)

        self.setup_actions = QWidget()
        actions = QVBoxLayout(self.setup_actions)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(7)
        self.start_button = QPushButton("Empezar partida")
        self.start_button.setObjectName("primary")
        self.start_button.setEnabled(False)
        self.start_button.clicked.connect(self.start_game)
        actions.addWidget(self.start_button)
        secondary = QHBoxLayout()
        self.audio_button = QPushButton("Probar audio")
        self.audio_button.clicked.connect(lambda: self.audio.say(AUDIO_TEST, "test"))
        secondary.addWidget(self.audio_button, 1)
        settings = QPushButton("Ajustes")
        settings.clicked.connect(self.settings_dialog.exec)
        secondary.addWidget(settings, 1)
        actions.addLayout(secondary)
        self.access_actions = QWidget()
        access_layout = QVBoxLayout(self.access_actions)
        access_layout.setContentsMargins(0, 0, 0, 0)
        access_layout.setSpacing(7)
        access_buttons = QHBoxLayout()
        access_buttons.setSpacing(7)
        card_sheet = QPushButton("Abrir tarjetas")
        card_sheet.clicked.connect(self._open_card_sheet)
        access_buttons.addWidget(card_sheet, 1)
        reset_access = QPushButton("Reiniciar clave")
        reset_access.clicked.connect(self._reset_access)
        access_buttons.addWidget(reset_access, 1)
        access_layout.addLayout(access_buttons)
        self.skip_access_button = QPushButton("Probar juego directamente")
        self.skip_access_button.setObjectName("primary")
        self.skip_access_button.clicked.connect(self._unlock_access)
        access_layout.addWidget(self.skip_access_button)
        self.skip_access_button.setVisible(self.debug)
        actions.addWidget(self.access_actions)
        self.access_actions.hide()
        layout.addWidget(self.setup_actions)

        self.match_actions = QWidget()
        controls = QHBoxLayout(self.match_actions)
        controls.setContentsMargins(0, 0, 0, 0)
        self.config_button = QPushButton("Configuración")
        self.config_button.clicked.connect(self.back_to_setup)
        controls.addWidget(self.config_button, 1)
        self.replay_button = QPushButton("Repetir · 0,5×")
        self.replay_button.clicked.connect(self.play_replay)
        self.replay_button.setEnabled(False)
        controls.addWidget(self.replay_button, 1)
        layout.addWidget(self.match_actions)
        self.match_actions.hide()
        return console

    def _build_settings(self, simulate):
        self.settings_dialog = QDialog(self)
        self.settings_dialog.setWindowTitle("Ajustes de partida · Simón Dice")
        self.settings_dialog.setMinimumWidth(390)
        dialog = QVBoxLayout(self.settings_dialog)
        dialog.setContentsMargins(20, 16, 20, 16)
        dialog.setSpacing(10)
        dialog.addWidget(self._label("PERSONALIZA LA PARTIDA", "eyebrow"))
        dialog.addWidget(self._label("Ajustes", "command"))
        self.controls = QWidget()
        form = QFormLayout(self.controls)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(8)
        self.duration = QDoubleSpinBox()
        self.duration.setRange(1.5, 8)
        self.duration.setValue(Settings.response_seconds)
        self.duration.setSingleStep(.25)
        self.duration.setSuffix(" s")
        self.hold = QDoubleSpinBox()
        self.hold.setRange(.1, .6)
        self.hold.setValue(.2)
        self.hold.setSingleStep(.05)
        self.hold.setSuffix(" s")
        self.grace = QDoubleSpinBox()
        self.grace.setRange(.15, .6)
        self.grace.setValue(.3)
        self.grace.setSingleStep(.05)
        self.grace.setSuffix(" s")
        self.seed = QSpinBox()
        self.seed.setRange(0, 999999)
        self.seed.setValue(int(time.time()) % 100000)
        self.speedup = QCheckBox("Dificultad progresiva")
        self.speedup.setChecked(True)
        self.mirror = QCheckBox("Vista en espejo")
        self.mirror.setChecked(True)
        self.simulate = QCheckBox("Usar jugadores simulados")
        self.simulate.setChecked(simulate)
        for name, field in [("Respuesta inicial", self.duration), ("Confirmación", self.hold),
                            ("Margen de dos manos", self.grace), ("Semilla", self.seed)]:
            form.addRow(name, field)
        for checkbox in (self.speedup, self.mirror, self.simulate):
            form.addRow(checkbox)
        self.calibration_choice = self._label("Perfil de calibración del proyecto", "muted")
        self.calibration_choice.setWordWrap(True)
        choose_calibration = QPushButton("Cargar calibración…")
        choose_calibration.clicked.connect(self._choose_calibration)
        default_calibration = QPushButton("Usar perfil del proyecto")
        default_calibration.clicked.connect(self._clear_calibration)
        calibration_buttons = QHBoxLayout()
        calibration_buttons.addWidget(choose_calibration)
        calibration_buttons.addWidget(default_calibration)
        form.addRow(calibration_buttons)
        form.addRow(self.calibration_choice)
        self.sequence_path = ""
        self.sequence_button = QPushButton("Cargar secuencia…")
        self.sequence_button.clicked.connect(self.load_sequence)
        self.sequence_label = self._label("Órdenes aleatorias reproducibles", "muted")
        self.sequence_label.setWordWrap(True)
        self.clear_sequence = QPushButton("Usar aleatorias")
        self.clear_sequence.clicked.connect(self._clear_sequence)
        sequence = QHBoxLayout()
        sequence.addWidget(self.sequence_button)
        sequence.addWidget(self.clear_sequence)
        form.addRow(sequence)
        form.addRow(self.sequence_label)
        dialog.addWidget(self.controls)
        rule = self._label("Con «Simón dice», haz el gesto al aparecer «¡Ahora!». En una trampa, evita el gesto desde que se lanza la orden. Izquierda y derecha son las de tu cuerpo.", "muted")
        rule.setWordWrap(True)
        dialog.addWidget(rule)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = QPushButton("Cerrar")
        close.clicked.connect(self.settings_dialog.reject)
        buttons.addWidget(close)
        apply = QPushButton("Aplicar ajustes")
        apply.setObjectName("primary")
        apply.clicked.connect(self._apply_settings_dialog)
        buttons.addWidget(apply)
        dialog.addLayout(buttons)

    def _apply_settings_dialog(self):
        self.settings_dialog.accept()
        self.connect_camera()

    def _clear_sequence(self):
        self.sequence_path = ""; self.sequence_label.setText("Órdenes aleatorias reproducibles")

    def _choose_calibration(self):
        path, _ = QFileDialog.getOpenFileName(self.settings_dialog, "Perfil de calibración",
                                              str(self._calibration_path().parent), "JSON (*.json)")
        if path:
            self.calibration_file = Path(path)
            self.calibration_choice.setText(self.calibration_file.name)

    def _clear_calibration(self):
        self.calibration_file = None
        self.calibration_choice.setText("Perfil de calibración del proyecto")

    def _calibration_path(self):
        if self.calibration_file is not None:
            return self.calibration_file
        profile = self.root / "calibration" / "parametros.json"
        return profile if profile.is_file() else self.assets / "calibration" / "parametros.json"

    def load_sequence(self):
        parent = self.settings_dialog if self.settings_dialog.isVisible() else self
        path, _ = QFileDialog.getOpenFileName(parent, "Secuencia fija", str(self.assets / "extras" / "dificultad" / "sequences"), "JSON (*.json)")
        if path:
            try:
                self._read_commands(path)
                self.sequence_path = path; self.sequence_label.setText(Path(path).name)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, "Secuencia no válida", str(exc))

    @staticmethod
    def _read_commands(path):
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        if not isinstance(data, list) or not data: raise ValueError("La secuencia debe ser una lista no vacía.")
        commands = []
        for item in data:
            if not isinstance(item, dict) or type(item.get("valid")) is not bool: raise ValueError("Cada orden necesita gesture y valid (true/false).")
            commands.append(Command(Gesture(item["gesture"]), item["valid"]))
        return commands

    def _read_settings(self):
        return Settings(players=2 if self.mode.currentIndex() == 0 else 1,
            camera=self.camera_index.value(), mirror=self.mirror.isChecked(),
            response_seconds=self.duration.value(), hold_seconds=self.hold.value(), both_grace=self.grace.value(),
            speedup=self.speedup.isChecked(), seed=self.seed.value(), sequence_path=self.sequence_path)

    def connect_camera(self):
        self.back_to_setup()
        self.settings = self._read_settings()
        self.simulation_active = self.simulate.isChecked()
        self.tracker = TorsoTracker(self.settings.players, mirror=self.settings.mirror,
            smoothing=1.0, confidence=self.settings.confidence)
        # Recognition smooths once; tracking keeps the raw capture onset intact.
        self.recognizers = {p: GestureRecognizer(p, self.settings) for p in range(1, self.settings.players + 1)}
        self.samples = {p: deque(maxlen=45) for p in self.recognizers}
        self.video.players = self.settings.players; self.video.mirror = self.settings.mirror
        self.cards[2][0].setVisible(self.settings.players == 2)
        self.sim_panel.setVisible(self.simulate.isChecked()); self.sim_boxes[2].setEnabled(self.settings.players == 2)
        self.buffer.clear(); self.last_packet_wall = time.monotonic(); self.latest_timestamp = 0
        self.ready_since = None
        self.sim_current = {}
        if self.simulation_active:
            self.frame = background()
            self.hint.setText("SIMULACIÓN: elige gestos en los controles de la derecha. No utiliza la cámara.")
        else:
            model = self.assets / "models" / "pose_landmarker_full.task"
            if not model.is_file():
                self.hint.setText("Falta el modelo de pose. Ejecuta instalar.bat para descargarlo."); return
            self.worker = CameraWorker(self.settings.camera, model, self.settings.players,
                                       calibration_path=self._calibration_path(), require_cards=True)
            self.phase = "access"
            self.video.mirror = self.video.zones = False
            self.start_button.hide()
            self.audio_button.setEnabled(False)
            self.access_actions.show()
            for card, _, _ in self.cards.values():
                card.hide()
            self._reset_access()
            self.worker.start()

    def _open_card_sheet(self):
        path = self.assets / "assets" / "cards" / "tarjetas.png"
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(self, "Tarjetas", f"No se pudo abrir la hoja de tarjetas.\n{path}")

    def _reset_access(self):
        if self.phase != "access":
            return
        self.access = Acceso()
        self.badge.setText("●  ACCESO BLOQUEADO")
        self.command_label.setText("Muestra las tarjetas")
        self._refresh_access()

    def _refresh_access(self):
        count = len(self.access.secuencia)
        self.phase_label.setText(f"ACCESO  /  {count} DE {len(CLAVE)} TARJETAS")
        self.hint.setText(self.access.aviso + ". Presenta la silueta del monumento completa.")
        self.progress.setValue(1000 * count // len(CLAVE))

    def _process_access(self, packet):
        self._measure_fps()
        self.latest_timestamp = packet.timestamp
        unlocked = self.access.actualizar(packet.card_number, packet.timestamp)
        if unlocked:
            self._unlock_access()
        else:
            self.video.caption = "COLOCA UNA TARJETA COMPLETA DENTRO DEL RECUADRO"
            self.video.card_region = zona_tarjeta(packet.image)
            self.video.card_contour = packet.card_contour
            self.video.set_frame(packet.image, {}, fps=self.fps)
            self._refresh_access()

    def _unlock_access(self):
        if self.phase != "access" or self.worker is None:
            return
        self.phase = "setup"
        self.access = None
        self.pose_loading = True
        self.video.card_region = self.video.card_contour = None
        self.frame_times.clear()
        self.fps = 0.0
        self.latest_timestamp = 0.0
        self.last_packet_wall = time.monotonic()
        self.video.mirror = self.settings.mirror
        self.video.zones = True
        self.access_actions.hide()
        self.start_button.show()
        self.audio_button.setEnabled(True)
        for player, (card, _, _) in self.cards.items():
            card.setVisible(player <= self.settings.players)
        self.badge.setText("●  CONFIGURACIÓN")
        self.phase_label.setText("ACCESO CONCEDIDO")
        self.command_label.setText("De pie, con los brazos relajados.")
        self.hint.setText("Preparando la detección de pose. Colócate en tu zona.")
        self.progress.setValue(0)
        self.worker.allow_pose()

    def _process_pose_preview(self, packet):
        self._measure_fps()
        self.frame = packet.image
        self.latest_timestamp = packet.timestamp
        self.video.caption = "CÁMARA EN DIRECTO · PREPARANDO DETECCIÓN CORPORAL"
        self.video.set_frame(packet.image, {}, fps=self.fps)
        self.hint.setText("Preparando la detección corporal. La cámara sigue en directo; espera un momento.")

    def back_to_setup(self):
        if hasattr(self, "audio"): self.audio.stop()
        if self.worker: self.worker.stop(); self.worker = None
        if self.log: self.log.close(); self.log = None
        self.phase = "setup"; self.engine = None; self.ready_since = None
        self.pose_loading = False
        self.access = None
        self.access_actions.hide()
        self.calibration_note.hide()
        self.start_button.show()
        self.simulation_active = False
        self.recognizers = {}; self.poses = {}; self.replay_started = None
        self.setup_bar.show()
        self.setup_actions.show()
        self.match_actions.hide()
        self.controls.setEnabled(True); self.connect_button.setEnabled(True); self.audio_button.setEnabled(True)
        self.start_button.setEnabled(False); self.video.zones = True; self.video.highlights = {}; self.video.eliminated = set()
        self.video.clear_frame()
        self.frame_times.clear()
        self.fps = 0.0
        self.preview_gesture = None
        for player, (card, status, detail) in self.cards.items():
            card.setVisible(player <= self.settings.players)
            self._property(card, "out", False)
            self._property(card, "detected", False)
            status.setText("Esperando al jugador")
            detail.setText("Brazos abajo · de pie")
        self.badge.setText("●  CONFIGURACIÓN"); self.phase_label.setText("01  /  PREPARA EL ESPACIO")
        self.command_label.setText("De pie, con los brazos relajados.")
        self.hint.setText("Conecta la cámara o aplica los ajustes para calibrar."); self.progress.setValue(0)

    def start_game(self):
        if self.access is not None:
            return
        if self.phase != "setup" or not self.ready_since or time.monotonic() - self.ready_since < 1.2:
            self.hint.setText("Primero aplica los ajustes y espera a que todos estén calibrados y en reposo."); return
        if self.settings != self._read_settings() or self.simulation_active != self.simulate.isChecked():
            self.hint.setText("Has cambiado ajustes. Pulsa «Conectar / aplicar» antes de empezar."); return
        if not self.audio.available:
            self._audio_error("No se encuentra el audio del juego. Comprueba que esté la carpeta de voz."); return
        try:
            commands = self._read_commands(self.sequence_path) if self.sequence_path else None
            self.engine = GameEngine(self.settings, commands)
            self.engine.start()
            self.log = SessionLog(self.root / "outputs", self.settings)
        except (ValueError, OSError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "No se puede comenzar", str(exc)); return
        self.log.write("session_mode", simulated=self.simulation_active, silent=self.smoke)
        self.attempt_id = 0; self.last_result = None; self.replay_frames = []; self.replay_button.setEnabled(False)
        self.setup_bar.hide()
        self.setup_actions.hide()
        self.match_actions.show()
        self.controls.setEnabled(False); self.connect_button.setEnabled(False); self.audio_button.setEnabled(False); self.start_button.setEnabled(False)
        self.phase = "instructions"; self.video.zones = False
        self.badge.setText("●  PRÁCTICA · RACHA 0" if self.settings.players == 1 else "●  PARTIDA EN CURSO")
        self.command_label.setText("Escucha primero. Reacciona después.")
        self.audio.say(INTRO, "intro")

    def _audio_started(self, token, audio_start):
        if token == "command" and self.phase == "speaking":
            self.command_started_at = audio_start
            self.command_label.setText(self.engine.command.phrase)
            self.hint.setText("El turno se abre al terminar la frase.")
            self.log.write("command", attempt_id=self.attempt_id, round_number=self.engine.round_number,
                           command=self.engine.command, started_at=audio_start, speech_rate=self.engine.speech_rate)
            self._refresh_console(audio_start)

    def _audio_finished(self, token, audio_end):
        if token == "intro" and self.phase == "instructions": self._reset_phase()
        elif token == "final" and self.phase == "finished": self.audio.effect("end")
        elif token == "command" and self.phase == "speaking":
            self.engine.begin_response(audio_end, command_started_at=self.command_started_at)
            self.phase = "response"; self.phase_label.setText(f"RONDA {self.engine.round_number:02d}  /  TU TURNO")
            self.command_label.setText("¡Ahora!")
            self.hint.setText(self.engine.command.phrase)
            self.audio.effect("turn")
            for player in self.engine.alive:
                self.cards[player][2].setText("Turno activo")
            self.log.write("response_open", attempt_id=self.attempt_id, audio_end=audio_end,
                           scoring_start=self.engine.scoring_start, deadline=self.engine.deadline,
                           confirmation_deadline=self.engine.confirmation_deadline, command=self.engine.command)
            for observation in self.observations_during_phrase:
                self.engine.observe(*observation)
            self.observations_during_phrase.clear()
            for event in self.events_during_phrase:
                self._handle_response_event(event)
            self.events_during_phrase.clear()
            self._refresh_console(audio_end)

    def _handle_response_event(self, event):
        label = GESTURE_LABELS[event.gesture].capitalize()
        if self.engine.handle_event(event):
            self._property(self.cards[event.player_id][0], "detected", True)
            self.cards[event.player_id][2].setText(f"Detectado: {label.lower()}")
        elif self.engine.command.valid and event.started_at < self.engine.audio_end:
            self.cards[event.player_id][2].setText(f"{label} antes de la señal. Vuelve a reposo y repite.")

    def _audio_error(self, message):
        if self.phase not in ("setup", "paused"): self._pause(message)
        else: self.hint.setText(message)

    def _pause(self, message):
        self.phase = "paused"; self.badge.setText("●  PARTIDA PAUSADA")
        self.command_label.setText("No se decidirá esta ronda.")
        retry = " Vuelve a configuración y reconecta." if self.engine else " Pulsa «Conectar / aplicar» para reintentar."
        self.hint.setText(message + retry)
        self.video.caption = "CAPTURA PAUSADA"
        self.video.update()
        if self.log: self.log.write("paused", attempt_id=self.attempt_id, reason=message)

    def _reset_phase(self):
        self.phase = "reset"; self.ready_since = None; self.video.highlights = {}; self.video.zones = False
        self.phase_label.setText("PREPARADOS  /  VUELTA A REPOSO")
        self.command_label.setText("Brazos abajo. Vuelve a ponerte de pie.")
        self.hint.setText("La siguiente ronda comienza cuando todos estén listos.")
        self.progress.setValue(0)
        self.audio.prepare_command(self.engine.upcoming_command().phrase)
        self.audio.say(RESET, "reset")

    def _next_command(self):
        self.engine.next_command(); self.attempt_id += 1
        self.phase = "speaking"
        self.events_during_phrase.clear()
        self.observations_during_phrase.clear()
        self.command_started_at = None
        self.phase_label.setText(f"RONDA {self.engine.round_number:02d}  /  ESCUCHA")
        self.command_label.setText("Preparando la orden…")
        for player in self.engine.alive:
            self._property(self.cards[player][0], "detected", False)
            self.cards[player][2].setText("Espera a la señal")
        self.audio.say(self.engine.command.phrase, "command", rate=self.engine.speech_rate)

    def _tick(self):
        now = time.monotonic()
        if self.recognizers and self.phase != "paused":
            if self.simulation_active and self.frame is not None:
                self.sim_current = {p: interpolate(self.sim_current.get(p), synthetic_pose(p, now, self.sim_actions[p], self.settings.mirror, self.settings.players))
                                    for p in self.recognizers if self.sim_actions[p] != "missing"}
                poses = list(self.sim_current.values())
                self._process_frame(self.frame, poses, now)
            elif self.worker:
                packet = self.worker.latest()
                if packet is not None:
                    self.last_packet_wall = now
                    if packet.error:
                        self._pause(packet.error)
                    elif packet.image is not None:
                        if self.calibration_note.text() != packet.calibration_status:
                            self.calibration_note.setText(packet.calibration_status)
                        self.calibration_note.setVisible(bool(packet.calibration_status))
                        if self.phase == "access":
                            self._process_access(packet)
                        elif not packet.pose_ready:
                            self._process_pose_preview(packet)
                        elif self.phase != "setup" and now - packet.timestamp > .8:
                            self._pause("La imagen llega con demasiado retraso para evaluar gestos.")
                        else:
                            if self.pose_loading:
                                self.pose_loading = False
                                self.hint.setText("Detección corporal lista. Colócate de pie en tu zona, con los brazos relajados.")
                            self._process_frame(packet.image, packet.poses, packet.timestamp)
                elif now - self.last_packet_wall > (20 if not self.latest_timestamp else 2):
                    self._pause("No llegan imágenes recientes de la cámara.")
        if self.phase in ("setup", "reset") and self.recognizers:
            required = self.engine.alive if self.engine else set(self.recognizers)
            ready = not self.pose_loading and now - self.latest_timestamp < .5 and all(p in self.poses and self.recognizers[p].calibrated and self.recognizers[p].is_rest(self.poses[p]) for p in required)
            if ready:
                if self.ready_since is None: self.ready_since = now
            else: self.ready_since = None
            stable = self.ready_since is not None and now - self.ready_since >= 1.2
            if self.phase == "setup":
                self.start_button.setEnabled(stable)
                if stable: self.hint.setText("Todos listos. Prueba el audio y pulsa «Empezar partida».")
            elif stable and self.audio.token is None:
                if self.settings.players == 1 and self.engine.round_number:
                    self._next_command()
                else:
                    self.phase = "countdown"; self.phase_until = now + 3; self.last_count = None
                    self.command_label.setText("Prepárate")
        if self.phase == "countdown":
            if now - self.latest_timestamp >= .5 or not all(self.recognizers[p].is_rest(self.poses.get(p)) for p in self.engine.alive): self._reset_phase()
            elif now >= self.phase_until: self._next_command()
            else:
                count = math.ceil(self.phase_until - now)
                if count != self.last_count: self.audio.effect("tick"); self.last_count = count
        if self.phase == "response":
            remaining = max(0, self.engine.deadline - now)
            self.progress.setValue(int(1000 * remaining / self.engine.response_duration))
            if remaining:
                self.phase_label.setText(f"RONDA {self.engine.round_number:02d}  /  {remaining:.1f} s")
            else:
                self.phase_label.setText(f"RONDA {self.engine.round_number:02d}  /  TIEMPO CERRADO")
                self.command_label.setText("Comprobando gestos…")
            # Read the final confirmation frame before deciding, including camera inference time.
            if min(now, self.latest_timestamp) >= self.engine.confirmation_deadline:
                self._resolve(now)
        if self.replay_started is not None:
            elapsed = (now - self.replay_started) * .5
            target = self.replay_frames[0].timestamp + elapsed
            if target > self.replay_frames[-1].timestamp:
                self.replay_started = None; self.video.highlights = {}
            else:
                frame = min(self.replay_frames, key=lambda f: abs(f.timestamp - target))
                self.video.caption = "REPETICIÓN  ·  0,5×  ·  ARTICULACIONES DE LA DECISIÓN EN AMARILLO"
                self.video.set_frame(frame.decode(), frame.poses, fps=frame.fps)
        if self.phase == "result" and now >= self.phase_until and self.replay_started is None:
            if self.engine.finished: self._finish()
            else: self._reset_phase()
        self._refresh_console(now)

    def _refresh_console(self, now):
        phase = self.phase
        self._property(self.badge, "accent", "pause" if phase == "paused" else "setup" if phase == "setup" else "live")
        self._property(self.command_panel, "active", phase == "response" and now < self.engine.deadline)
        if phase == "paused" or not (self.worker or self.simulation_active):
            camera_text = "●  SIN SEÑAL"
        elif self.simulation_active:
            camera_text = "●  SIMULACIÓN"
        else:
            camera_text = "●  EN DIRECTO" if self.latest_timestamp else "●  CONECTANDO"
        if self.camera_tag.text() != camera_text:
            self.camera_tag.setText(camera_text)

        if phase == "access":
            self.board.present(f"{len(self.access.secuencia)}/{len(CLAVE)}", "TARJETAS", accent=YELLOW)
        elif phase == "countdown":
            count = max(0, math.ceil(self.phase_until - now))
            self.board.present(str(count), "PREPÁRATE", accent=YELLOW, progress=(self.phase_until - now) / 3)
        elif phase == "speaking":
            gesture = self.engine.command.gesture if self.command_started_at is not None else None
            self.board.present(f"{self.engine.round_number:02d}", "ESCUCHA", gesture=gesture, strength=.85)
        elif phase == "response":
            remaining = max(0, self.engine.deadline - now)
            clock = f"{remaining:.1f}".replace(".", ",")
            accent = YELLOW if remaining < .7 else BLUE
            caption = "SEGUNDOS" if remaining else "COMPROBANDO"
            self.board.present(clock, caption, gesture=self.engine.command.gesture,
                               progress=remaining / self.engine.response_duration, accent=accent)
        elif phase == "result":
            result = self.last_result
            if result.invalid:
                self.board.present("OTRA", "RONDA ANULADA", accent=YELLOW)
            elif any(player.eliminated for player in result.players.values()):
                self.board.present("FIN", "RONDA", gesture=result.command.gesture, strength=.9, accent=RED)
            else:
                self.board.present("BIEN", "RONDA SUPERADA", celebrate=True, accent=GREEN)
        elif phase == "finished":
            detail = f"RACHA {self.engine.streak}" if self.settings.players == 1 else "PARTIDA CERRADA"
            self.board.present("FIN", detail)
        elif phase == "paused":
            self.board.present("PAUSA", "CAPTURA", accent=YELLOW)
        elif phase == "reset":
            self.board.present("LISTO", "VUELVE A REPOSO")
        elif phase == "setup" and self.preview_gesture and now < self.preview_gesture[1]:
            self.board.present("SIMÓN", "GESTO DETECTADO", gesture=self.preview_gesture[0])
        else:
            detail = "TODO LISTO" if self.start_button.isEnabled() else f"{len(Gesture):02d} GESTOS"
            self.board.present("SIMÓN", detail)

    def _measure_fps(self):
        now = time.monotonic()
        if self.frame_times and now <= self.frame_times[-1]:
            return
        self.frame_times.append(now)
        if len(self.frame_times) > 1:
            self.fps = (len(self.frame_times) - 1) / (now - self.frame_times[0])

    def _process_frame(self, frame, raw_poses, timestamp):
        self._measure_fps()
        self.frame = frame; self.latest_timestamp = timestamp
        self.poses = self.tracker.update(raw_poses, timestamp)
        if self.tracker.ambiguous:
            self._pause(self.tracker.issue)
            return
        for player, recognizer in self.recognizers.items():
            pose = self.poses.get(player)
            visible = recognizer.visible(pose)
            if self.phase == "setup" and not recognizer.calibrated:
                if pose is not None and recognizer.visible(pose):
                    self.samples[player].append(pose)
                    if len(self.samples[player]) >= 15: recognizer.calibrate(list(self.samples[player]))
                else: self.samples[player].clear()
            events = recognizer.update(pose, timestamp)
            # The player can report speech onset between position updates.
            # The engine filters buffered captures by their own timestamps.
            speaking = self.phase == "speaking"
            if self.phase == "response" or (speaking and not self.engine.command.valid):
                observation = (player, visible and recognizer.reliable, timestamp)
                if self.phase == "response":
                    self.engine.observe(*observation)
                else:
                    self.observations_during_phrase.append(observation)
            for event in events:
                if self.log: self.log.write("gesture", attempt_id=self.attempt_id, event=event)
                if speaking: self.events_during_phrase.append(event)
                if self.phase == "response": self._handle_response_event(event)
                if self.phase == "setup":
                    self.preview_gesture = (event.gesture, event.confirmed_at + .85)
                    self.cards[player][2].setText("Detectado: " + GESTURE_LABELS[event.gesture])
            if self.phase in ("setup", "reset", "countdown", "instructions", "speaking", "response"):
                if self.engine and player not in self.engine.alive: continue
                if not visible:
                    status = "Fuera de cuadro / poca visibilidad"
                elif not recognizer.calibrated:
                    status = "Calibrando postura inicial…"
                else:
                    status = "Listo · en reposo" if recognizer.is_rest(pose) else "Siguiendo movimiento"
                self.cards[player][1].setText(status)
                if not recognizer.calibrated:
                    self.cards[player][2].setText(getattr(recognizer, "calibration_error", "") or "De pie · muñecas, caderas y tobillos visibles")
                elif self.phase == "setup" and not self.cards[player][2].text().startswith("Detectado:"):
                    self.cards[player][2].setText("Postura inicial calibrada")
        if timestamp - self.last_buffer_time >= 1 / 12:
            self.buffer.add(frame, self.poses, timestamp, fps=self.fps); self.last_buffer_time = timestamp
        if self.replay_started is None:
            self.video.caption = self.tracker.issue or "IZQUIERDA Y DERECHA SEGÚN TU CUERPO"
            self.video.set_frame(frame, self.poses, fps=self.fps)

    def _resolve(self, now):
        result = self.engine.resolve(now); self.last_result = result
        self.log.write("round_result", attempt_id=self.attempt_id, result=result)
        practice = self.settings.players == 1
        self.phase = "result"; self.phase_until = now + (1.5 if practice and not self.engine.finished else 4)
        self.phase_label.setText(f"RONDA {result.round_number:02d}  /  RESULTADO")
        self.progress.setValue(0)
        if result.invalid:
            self.command_label.setText("Ronda anulada. Nadie queda eliminado.")
            self.hint.setText(result.reason); self.audio.effect("out")
            for player in self.engine.alive:
                self.cards[player][1].setText("Continúa · ronda anulada")
                self.cards[player][2].setText(result.reason)
            return
        eliminated = [r for r in result.players.values() if r.eliminated]
        self.video.eliminated.update(r.player_id for r in eliminated)
        for player, outcome in result.players.items():
            self._property(self.cards[player][0], "out", outcome.eliminated)
            self.cards[player][1].setText("ELIMINADO" if outcome.eliminated else "SIGUE EN JUEGO")
            self.cards[player][2].setText(outcome.reason)
        self.command_label.setText("Resultado de la ronda")
        self.hint.setText("  ·  ".join(f"J{p}: {r.reason}" for p, r in result.players.items()))
        if practice:
            self.badge.setText(f"●  PRÁCTICA · RACHA {self.engine.streak}")
        if eliminated:
            self.audio.effect("out")
        else:
            self.audio.effect("bell" if len(result.players) == 2 else "success")
        if eliminated:
            events = [r.event for r in eliminated if r.event]
            center = min(e.started_at for e in events) if events else self.engine.deadline - .5
            last = max(e.confirmed_at for e in events) if events else center
            self.replay_frames = self.buffer.clip(center, before=1, after=max(.7, last - center + .7))
            self.replay_button.setEnabled(bool(self.replay_frames))
            self.play_replay()

    def play_replay(self):
        if not self.replay_frames or self.phase not in ("result", "finished"): return
        self.replay_started = time.monotonic()
        self.video.highlights = {p: r.event.gesture for p, r in self.last_result.players.items() if r.eliminated and r.event}
        self.phase_until = self.replay_started + max(4, 2 * (self.replay_frames[-1].timestamp - self.replay_frames[0].timestamp))

    def _finish(self):
        self.phase = "finished"; self.badge.setText("●  PARTIDA TERMINADA")
        self.phase_label.setText("FIN DE PARTIDA")
        if self.settings.players == 1: text = f"Has superado {self.engine.streak} rondas consecutivas."
        elif self.engine.winner is None: text = DRAW
        else: text = WINNERS[self.engine.winner]
        self.command_label.setText(text)
        self.hint.setText("Puedes ver la repetición o volver a configuración para jugar de nuevo.")
        self.audio.say(PRACTICE_END if self.settings.players == 1 else text, "final")
        self.log.write("game_end", winner=self.engine.winner, streak=self.engine.streak)

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def escape(self):
        if self.isFullScreen(): self.showNormal()
        else: self.back_to_setup()

    def _space(self):
        if self.phase == "setup": self.start_game()

    def _replay_or_reset_access(self):
        if self.phase == "access":
            self._reset_access()
        else:
            self.play_replay()

    def closeEvent(self, event):
        self.timer.stop(); self.audio.close()
        if self.worker: self.worker.stop()
        if self.log: self.log.close()
        event.accept()
