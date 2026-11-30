"""Shared catalogue for the game and its offline voice recording tool."""
from src.models import Command, Gesture


INTRO = "Espera a que termine la frase. Si oyes Simón dice, haz el gesto."
RESET = "Vuelve a la posición inicial."
AUDIO_TEST = "Prueba de audio. Simón dice que levantes las dos manos."
PRACTICE_END = "Fin de la práctica. Mira tu puntuación en la pantalla."
DRAW = "¡Empate! Eliminación simultánea."
WINNERS = {player: f"¡Gana el jugador {player}!" for player in (1, 2)}

RECORDINGS = {Command(gesture, valid).phrase: f"{'simon' if valid else 'trampa'}_{gesture.value}.wav"
              for gesture in Gesture for valid in (True, False)}
RECORDINGS.update({INTRO: "inicio.wav", RESET: "reposo.wav", AUDIO_TEST: "prueba.wav",
                   PRACTICE_END: "fin_practica.wav", DRAW: "empate.wav",
                   WINNERS[1]: "gana_1.wav", WINNERS[2]: "gana_2.wav"})
