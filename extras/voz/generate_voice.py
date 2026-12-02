"""Regenera los WAV distribuidos con Piper; no se usa durante una partida."""
import argparse
from pathlib import Path
import sys
import wave

import numpy as np
from piper import PiperVoice, SynthesisConfig

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from extras.voz.phrases import RECORDINGS
from extras.voz.voice import voice_lead_in


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path, help="Modelo es_ES-davefx-medium.onnx con su JSON al lado")
    parser.add_argument("--missing-only", action="store_true", help="Genera solo los archivos que faltan")
    args = parser.parse_args()
    voice = PiperVoice.load(args.model)
    config = SynthesisConfig(length_scale=.97, volume=.86)
    target = ROOT / "extras" / "voz" / "grabaciones"
    target.mkdir(exist_ok=True)
    for text, name in RECORDINGS.items():
        if args.missing_only and (target / name).is_file():
            continue
        spoken = text if text[-1] in ".!?" else text + "."
        chunks = list(voice.synthesize(spoken, syn_config=config))
        rate = chunks[0].sample_rate
        samples = np.concatenate([chunk.audio_int16_array for chunk in chunks])
        audible = np.flatnonzero(np.abs(samples.astype(np.int32)) > 260)
        if not len(audible):
            raise ValueError(f"Frase sin audio: {name}")
        # Retain the natural onset and leave a short tail after speech.
        tail = .012 if name.startswith(("simon_", "trampa_")) else .08
        samples = samples[max(0, audible[0] - int(.04 * rate)):audible[-1] + 1 + int(tail * rate)]
        with wave.open(str(target / name), "wb") as out:
            out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
            out.writeframes(voice_lead_in(rate) + samples.astype("<i2", copy=False).tobytes())
        print(f"{name}: {len(samples) / rate:.2f} s")


if __name__ == "__main__":
    main()
