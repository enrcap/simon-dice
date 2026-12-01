"""Deterministic Simón Dice rules, independent of UI, audio and pose models."""
from __future__ import annotations

import random
from importlib import import_module
from importlib.util import find_spec

from .models import Command, Gesture, GestureEvent, GESTURE_LABELS, PlayerResult, RoundResult, Settings


WRONG_REASONS = {
    Gesture.LEFT: "Levantó la mano izquierda",
    Gesture.RIGHT: "Levantó la mano derecha",
    Gesture.BOTH: "Levantó las dos manos",
    Gesture.SQUAT: "Se agachó",
}
CONFIRMATION_MOTION_MARGIN = .25


def _optional(name):
    if find_spec("extras") is None or find_spec("extras." + name) is None:
        return None
    return import_module("extras." + name)


def _allowed_players():
    return _practice.PLAYER_COUNTS if _practice else (2,)


_difficulty = _optional('dificultad')
_practice = _optional('practica')


class GameEngine:
    def __init__(self, settings: Settings, commands: list[Command] | None = None):
        if settings.players not in _allowed_players():
            raise ValueError("Selecciona uno o dos jugadores")
        if settings.response_seconds <= 0 or settings.minimum_response <= 0:
            raise ValueError("El tiempo de respuesta debe ser positivo")
        if commands is not None and not commands:
            raise ValueError("La secuencia no puede estar vacía")
        self.settings = settings
        self.commands = list(commands) if commands is not None else None
        self.start()

    def start(self) -> None:
        self.alive = set(range(1, self.settings.players + 1))
        self.round_number = 0
        self.streak = 0
        self.finished = False
        self.winner: int | None = None
        self.command: Command | None = None
        self.response_duration = self.settings.response_seconds
        self.audio_end: float | None = None
        self.scoring_start: float | None = None
        self.deadline: float | None = None
        self.confirmation_deadline: float | None = None
        self._rng = random.Random(self.settings.seed)
        self._cursor = 0
        self._recent_gestures: list[Gesture] = []
        self._pending_command: Command | None = None
        self._events: dict[int, list[GestureEvent]] = {}
        self._early_gestures: dict[int, Gesture] = {}
        self._observations: dict[int, list[tuple[float, bool]]] = {}
        self._result: RoundResult | None = None
        self._active = False

    @property
    def _difficulty_progress(self):
        return _difficulty.progress(self.settings, self.streak) if _difficulty else 0.0

    def upcoming_command(self) -> Command:
        if self.commands:
            return self.commands[self._cursor % len(self.commands)]
        if self._pending_command is None:
            available = _difficulty.available_gestures(Gesture, self._recent_gestures) if _difficulty else list(Gesture)
            trap_probability = _difficulty.trap_probability(self._difficulty_progress) if _difficulty else .28
            self._pending_command = Command(self._rng.choice(available), self._rng.random() >= trap_probability)
        return self._pending_command

    def next_command(self) -> Command:
        if self.finished:
            raise ValueError("La partida ha terminado")
        if self._active:
            raise ValueError("Resuelve la ronda actual antes de pedir otra")
        if self._result is None or not self._result.invalid:
            self.round_number += 1
        self.command = self.upcoming_command()
        if not self.commands:
            self._recent_gestures = [*self._recent_gestures[-1:], self.command.gesture]
        self._pending_command = None
        self._cursor += 1
        self.response_duration = (_difficulty.response_duration(self.settings, self._difficulty_progress)
                                  if _difficulty else self.settings.response_seconds)
        self.audio_end = self.scoring_start = self.deadline = self.confirmation_deadline = None
        self._result = None
        return self.command

    @property
    def speech_rate(self):
        return _difficulty.speech_rate(self.settings, self.round_number) if _difficulty else 1.0

    def begin_response(self, audio_end: float, *, command_started_at: float | None = None) -> None:
        if self.command is None or self._active or self.finished:
            raise ValueError("No hay una orden pendiente de abrir")
        self.audio_end = audio_end
        self.scoring_start = audio_end
        if not self.command.valid and command_started_at is not None:
            self.scoring_start = min(command_started_at, audio_end)
        self.deadline = audio_end + self.response_duration
        # A visible onset can precede the confirming pose and its stable hold.
        # One-hand disambiguation and the hold run together in the recognizer.
        self.confirmation_deadline = (self.deadline + max(self.settings.hold_seconds, self.settings.both_grace)
                                      + CONFIRMATION_MOTION_MARGIN)
        self._events = {p: [] for p in self.alive}
        self._early_gestures.clear()
        self._observations = {p: [] for p in self.alive}
        self._active = True

    def observe(self, player_id: int, visible: bool, now: float) -> None:
        if not self._active or player_id not in self.alive or now < self.scoring_start:
            return
        observations = self._observations[player_id]
        if observations and now < observations[-1][0]:
            return
        if observations and now == observations[-1][0]:
            observations[-1] = (now, bool(visible))
        else:
            observations.append((now, bool(visible)))

    def handle_event(self, event: GestureEvent) -> bool:
        """Record a gesture and report whether it is eligible for scoring."""
        if not self._active or event.player_id not in self.alive:
            return False
        if (event.started_at > self.deadline
                or event.confirmed_at > self.confirmation_deadline
                or event.confirmed_at < event.started_at
                or event.confidence < self.settings.confidence):
            return False
        if event.started_at < self.scoring_start:
            if self.command.valid:
                self._early_gestures[event.player_id] = event.gesture
            return False
        self._events[event.player_id].append(event)
        return True

    def _visibility_issue(self, player_id: int) -> str:
        observations = self._observations[player_id]
        # Missing observations are missing evidence, never an implicit visible pose.
        start, end = self.scoring_start, self.deadline
        in_window = [(stamp, visible) for stamp, visible in observations if stamp <= end]
        if in_window and not in_window[-1][1]:
            # Even a short loss at the deadline can hide a last-second response.
            # Recovery after the deadline cannot retrospectively prove it absent.
            return f"Jugador {player_id} sin visibilidad fiable al cerrar la ronda"
        coverage = 0.0
        longest_missing = 0.0
        missing_run = 0.0
        previous_time, previous_visible = start, False
        for sample_time, visible in observations + [(end, False)]:
            sample_time = min(end, max(start, sample_time))
            duration = sample_time - previous_time
            if duration < 0:
                continue
            # An unobserved gap larger than tolerance invalidates evidence even
            # when both endpoint samples happened to contain a confident pose.
            if duration > self.settings.visibility_grace:
                missing_run += duration
                longest_missing = max(longest_missing, missing_run)
            elif previous_visible:
                coverage += duration
                missing_run = 0.0
            else:
                missing_run += duration
                longest_missing = max(longest_missing, missing_run)
            previous_time, previous_visible = sample_time, visible
            if sample_time >= end:
                break
        ratio = coverage / (end - start)
        if longest_missing > self.settings.visibility_grace or ratio < self.settings.min_coverage:
            return f"Jugador {player_id} fuera de cuadro o con articulaciones ocultas"
        if in_window and self.command.valid and not self._events[player_id]:
            # Loss of evidence while a started movement could still confirm
            # cannot support an elimination for missing the order.
            last_seen = in_window[-1][0]
            for stamp, visible in observations[len(in_window):]:
                if min(stamp, self.confirmation_deadline) - last_seen > self.settings.visibility_grace:
                    return f"Jugador {player_id} sin visibilidad fiable al confirmar la ronda"
                if stamp >= self.confirmation_deadline:
                    break
                if visible:
                    last_seen = stamp
        return ""

    def resolve(self, now: float) -> RoundResult:
        if self._result is not None:
            return self._result
        if not self._active or now < self.confirmation_deadline:
            raise ValueError("La ventana de confirmación todavía no ha terminado")
        result = RoundResult(self.round_number, self.command)
        for player_id in sorted(self.alive):
            if not self.command.valid and any(e.gesture == self.command.gesture for e in self._events[player_id]):
                # Once a trap is confirmed, later loss of visibility cannot undo it.
                continue
            issue = self._visibility_issue(player_id)
            if issue:
                result.invalid, result.reason = True, issue
                result.players = {p: PlayerResult(p, False, "Ronda anulada: sin eliminación")
                                  for p in sorted(self.alive)}
                self._active = False
                self._result = result
                return result
        for player_id in sorted(self.alive):
            events = sorted(self._events[player_id], key=lambda e: e.confirmed_at)
            if self.command.valid:
                wrong = next((e for e in events if e.gesture != self.command.gesture), None)
                correct = next((e for e in events if e.gesture == self.command.gesture), None)
                if wrong:
                    decision = PlayerResult(player_id, True, WRONG_REASONS[wrong.gesture], wrong)
                elif correct:
                    decision = PlayerResult(player_id, False, "Gesto correcto", correct)
                elif player_id in self._early_gestures:
                    label = GESTURE_LABELS[self._early_gestures[player_id]].capitalize()
                    decision = PlayerResult(player_id, True, f"{label} antes de la señal")
                else:
                    decision = PlayerResult(player_id, True, "Tiempo agotado")
            else:
                trap = next((e for e in events if e.gesture == self.command.gesture), None)
                decision = PlayerResult(player_id, trap is not None,
                                        "Cayó en la orden trampa" if trap else "Evitó la trampa", trap)
            result.players[player_id] = decision
        self.alive.difference_update(p for p, result in result.players.items() if result.eliminated)
        if self.alive:
            self.streak += 1
        self.finished = (not self.alive or (self.settings.players == 2 and len(self.alive) == 1))
        self.winner = next(iter(self.alive)) if self.finished and len(self.alive) == 1 else None
        self._active = False
        self._result = result
        return result
