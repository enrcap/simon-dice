import math
import struct
import wave

from PySide6.QtCore import QUrl
from PySide6.QtMultimedia import QSoundEffect


def _bell_samples(rate):
    """Two rising, struck tones with decaying, slightly inharmonic overtones."""
    partials = ((1, .62, .18), (2.01, .24, .11), (2.76, .10, .07), (4.12, .04, .045))
    for i in range(round(.8 * rate)):
        sample = 0.0
        for fundamental, delay in ((659.25, 0), (987.77, .13)):
            t = i / rate - delay
            if t >= 0:
                sample += min(t / .004, 1) * sum(
                    gain * math.exp(-t / decay) * math.sin(2 * math.pi * fundamental * partial * t)
                    for partial, gain, decay in partials
                )
        tail = min(1, (.8 - i / rate) / .035)
        yield struct.pack("<h", int(15500 * tail * sample))


def create_effects(cache, silent, parent):
    effects = {}
    if silent:
        return effects
    cache.mkdir(parents=True, exist_ok=True)
    notes_by_effect = {"tick": [660], "turn": [932], "success": [523, 659, 784], "out": [392, 294],
                       "end": [523, 659, 784, 1046], "bell": None}
    for name, notes in notes_by_effect.items():
        path = cache / (name + ".wav")
        if not path.exists():
            with wave.open(str(path), "wb") as wav:
                wav.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
                if notes is None:
                    wav.writeframes(b"".join(_bell_samples(22050)))
                else:
                    samples = []
                    for hz in notes:
                        for i in range(2600):
                            envelope = min(i / 150, (2600 - i) / 400, 1)
                            samples.append(struct.pack("<h", int(6500 * envelope * math.sin(2 * math.pi * hz * i / 22050))))
                    wav.writeframes(b"".join(samples))
        effect = QSoundEffect(parent)
        effect.setSource(QUrl.fromLocalFile(str(path)))
        effect.setVolume(0.65 if name == "turn" else 0.4)
        effects[name] = effect
    return effects
