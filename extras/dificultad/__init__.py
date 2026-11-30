"""Progresión y selección de órdenes del juego completo."""
MAX_DIFFICULTY_ROUND = 10


def progress(settings, streak):
    steps = MAX_DIFFICULTY_ROUND - 1
    return min(streak, steps) / steps if settings.speedup else 0.0


def trap_probability(progress):
    return .28 + .12 * progress


def available_gestures(gestures, recent):
    return [gesture for gesture in gestures if gesture not in recent]


def response_duration(settings, progress):
    initial = settings.response_seconds
    minimum = min(initial, settings.minimum_response)
    return initial * (1 - progress) + minimum * progress


def speech_rate(settings, round_number):
    if not settings.speedup:
        return 1.0
    return min(1.35, 1.0 + .04 * max(0, round_number - 1))
