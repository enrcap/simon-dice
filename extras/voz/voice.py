"""The quiet lead-in that gives the audio output time to wake before speech."""
from functools import lru_cache
import math
import struct
import wave


LEAD_IN_MS = 540


@lru_cache(maxsize=4)
def voice_lead_in(sample_rate):
    duration = LEAD_IN_MS / 1000
    samples = bytearray()
    for frame in range(round(duration * sample_rate)):
        elapsed = frame / sample_rate
        fade = min(1.0, elapsed / .012, (duration - elapsed) / .025)
        envelope = fade * (.25 + .75 * math.exp(-elapsed / .13))
        tone = math.sin(math.tau * 523 * elapsed) + .18 * math.sin(math.tau * 1046 * elapsed)
        samples.extend(struct.pack("<h", round(1800 * envelope * tone)))
    return bytes(samples)


def recording_lead_in(path):
    """Older or replacement recordings can start directly with speech."""
    try:
        with wave.open(str(path), "rb") as clip:
            if clip.getnchannels() == 1 and clip.getsampwidth() == 2:
                lead = voice_lead_in(clip.getframerate())
                if clip.getnframes() > len(lead) // 2 and clip.readframes(len(lead) // 2) == lead:
                    return LEAD_IN_MS
    except (OSError, EOFError, wave.Error):
        pass
    return 0
