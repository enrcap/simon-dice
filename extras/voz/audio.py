"""Speech completion, never an estimated timer, opens a real response window."""
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtTextToSpeech import QTextToSpeech

from .phrases import INTRO, RECORDINGS
from .voice import recording_lead_in





class Audio(QObject):
    started = Signal(str, float)
    finished = Signal(str, float)
    failed = Signal(str)

    def __init__(self, cache: Path, silent=False, parent=None, recordings: Path | None = None):
        super().__init__(parent)
        self.silent = silent
        self.token = None
        self._started = False
        self.generation = 0
        self.recordings = {text: (recordings / name).resolve() for text, name in RECORDINGS.items()
                           if recordings is not None and (recordings / name).is_file()}
        self._recording_leads = {text: recording_lead_in(path) for text, path in self.recordings.items()} if not silent else {}
        self._lead_in_ms = 0
        self._active_player = None
        self._warming = False
        self.player = QMediaPlayer(self) if self.recordings and not silent else None
        self.command_player = QMediaPlayer(self) if self.player else None
        if self.player:
            for player in (self.player, self.command_player):
                player.setAudioOutput(QAudioOutput(player))
                player.mediaStatusChanged.connect(lambda status, p=player: self._media_status(p, status))
                player.playbackStateChanged.connect(lambda state, p=player: self._playback_state(p, state))
                player.positionChanged.connect(lambda position, p=player: self._playback_position(p, position))
                player.errorOccurred.connect(lambda error, message, p=player: self._media_error(p, message))
            QTimer.singleShot(0, self, self._warm_up)
        self.speech = QTextToSpeech(self) if not silent and len(self.recordings) < len(RECORDINGS) else None
        self.spanish = []
        if self.speech:
            self.speech.stateChanged.connect(self._state)
            self.spanish = [loc for loc in self.speech.availableLocales() if loc.name().startswith("es")]
            if self.spanish:
                self.speech.setLocale(next((loc for loc in self.spanish if loc.name() == "es_ES"), self.spanish[0]))
            self.speech.setRate(-0.12)
        self.watchdog = QTimer(self)
        self.watchdog.setSingleShot(True)
        self.watchdog.timeout.connect(self._audio_timeout)
        from importlib.util import find_spec

        self.effects = {}
        if find_spec("extras.sonidos") is not None:
            from extras.sonidos.effects import create_effects
            self.effects = create_effects(cache, self.silent, self)

    @property
    def available(self):
        return self.silent or len(self.recordings) == len(RECORDINGS) or self._windows_available

    @property
    def _windows_available(self):
        return bool(self.spanish) and self.speech.state() != QTextToSpeech.State.Error

    def _warm_up(self):
        if self.token or self.player.audioOutput().device().isNull():
            return
        if INTRO in self.recordings:
            self._load(self.player, self.recordings[INTRO])
        # Initialise the decoder and audio output while the players calibrate.
        clip = min(self.recordings.values(), key=lambda path: path.stat().st_size)
        self._warming = True
        self.command_player.audioOutput().setMuted(True)
        self._load(self.command_player, clip)

    def _stop_warm_up(self):
        if self._warming:
            self._warming = False
            self.command_player.stop()
            self.command_player.audioOutput().setMuted(False)

    @staticmethod
    def _load(player, path):
        source = QUrl.fromLocalFile(str(path))
        if player.source() != source:
            player.setSource(source)

    def prepare_command(self, text):
        if self.command_player and self._active_player is not self.command_player and text in self.recordings:
            self._stop_warm_up()
            self._load(self.command_player, self.recordings[text])

    def say(self, text, token, *, rate=1.0):
        self.stop()
        self.token = token
        if self.silent:
            generation = self.generation
            QTimer.singleShot(round(700 / rate), lambda: self._complete() if generation == self.generation else None)
            self._mark_started()
            return
        if self.player and text in self.recordings:
            player = self.command_player if token == "command" else self.player
            if player.audioOutput().device().isNull():
                self._fail("Windows no detecta un dispositivo de salida de audio.")
                return
            self._stop_warm_up()
            self.watchdog.start(2500)
            self._active_player = player
            self._lead_in_ms = self._recording_leads[text]
            player.setPlaybackRate(rate)
            source = QUrl.fromLocalFile(str(self.recordings[text]))
            if player.source() != source:
                player.setSource(source)
            elif player.mediaStatus() in (QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.EndOfMedia):
                player.play()
            elif player.mediaStatus() == QMediaPlayer.MediaStatus.InvalidMedia:
                player.setSource(QUrl())
                player.setSource(source)
            return
        if not self._windows_available:
            self._fail("No se encuentra la frase grabada ni una voz de respaldo en español.")
            return
        self.watchdog.start(20000)
        self.speech.setRate(-0.12 + (rate - 1.0) * .5)
        self.speech.say(text)

    def _state(self, state):
        if not self.token or self._active_player:
            return
        if state == QTextToSpeech.State.Speaking:
            self._mark_started()
        elif state == QTextToSpeech.State.Ready and self._started:
            self._complete()
        elif state == QTextToSpeech.State.Error:
            self._fail(self.speech.errorString())

    def _playback_state(self, player, state):
        if player is self._active_player and not self._lead_in_ms and state == QMediaPlayer.PlaybackState.PlayingState:
            self._mark_started()

    def _playback_position(self, player, position):
        if player is not self._active_player or self._started or not self._lead_in_ms:
            return
        if position >= self._lead_in_ms and player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            elapsed = (position - self._lead_in_ms) / (1000 * player.playbackRate())
            self._mark_started(time.monotonic() - elapsed)

    def _mark_started(self, started_at=None):
        if self._started:
            return
        self._started = True
        if not self.silent:
            self.watchdog.start(20000)
        self.started.emit(self.token, time.monotonic() if started_at is None else started_at)

    def _media_status(self, player, status):
        # Let Qt finish changing the source before starting it or advancing the game.
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            QTimer.singleShot(0, self, lambda: self._play_loaded(player))
            return
        if status != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        if self._warming and player is self.command_player:
            self._warming = False
            player.audioOutput().setMuted(False)
        elif player is self._active_player and self._started:
            generation = self.generation
            end = time.monotonic()
            QTimer.singleShot(0, self, lambda: self._complete(end) if generation == self.generation else None)

    def _play_loaded(self, player):
        if player.mediaStatus() != QMediaPlayer.MediaStatus.LoadedMedia:
            return
        if (self._warming and player is self.command_player) or (player is self._active_player and not self._started):
            player.play()

    def _media_error(self, player, message):
        if player is self._active_player:
            self._fail(f"No se pudo reproducir la frase grabada. {message}")
        elif player is self.command_player:
            self._stop_warm_up()

    def _audio_timeout(self):
        issue = "no terminó" if self._started else "no arrancó"
        self._fail(f"El audio {issue}. Revisa el dispositivo de salida.")

    def _complete(self, end=None):
        token = self.token
        self.token = None
        self._active_player = None
        self._started = False
        self.watchdog.stop()
        if token:
            self.finished.emit(token, time.monotonic() if end is None else end)

    def _fail(self, message):
        self.stop()
        self.failed.emit(message)

    def stop(self):
        player = self._active_player
        speech_active = self.token is not None and player is None
        self.generation += 1
        self.token = None
        self._started = False
        self._active_player = None
        self.watchdog.stop()
        if player:
            player.stop()
        if speech_active and self.speech:
            self.speech.stop()

    def effect(self, name):
        if name in self.effects:
            self.effects[name].play()

    def close(self):
        self.stop()
        self._stop_warm_up()
        if self.player:
            self.player.setSource(QUrl())
            self.command_player.setSource(QUrl())
        for effect in self.effects.values():
            effect.stop()
            effect.setSource(QUrl())
