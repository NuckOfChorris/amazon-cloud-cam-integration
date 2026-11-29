"""Sounds the integration makes itself, for the camera's speaker.

Nothing is stored on the camera or in a file: each sound is worked out when
it is asked for and sent like any other (a WAV file to the camera's /play).
"""

from __future__ import annotations

from array import array
import io
import math
import sys
from typing import Final
import wave

# What the camera is sent: mono, 16 kHz, signed 16-bit samples.
SAMPLE_RATE: Final = 16000
CHANNELS: Final = 1
SAMPLE_BYTES: Final = 2
# Of the loudest a sample can be. The speaker distorts at full scale.
LEVEL: Final = 0.7
FULL_SCALE: Final = 32767

TONE_SIREN: Final = "siren"
TONE_ALARM: Final = "alarm"
TONE_CHIME: Final = "chime"
TONES: Final = (TONE_SIREN, TONE_ALARM, TONE_CHIME)

# The siren: a tone that rises from one pitch to the other in each cycle.
# Their mean times the cycle's length is a whole number, so the cycles join
# without a click.
SIREN_LOW_HZ: Final = 600
SIREN_HIGH_HZ: Final = 1400
SIREN_CYCLE_SECONDS: Final = 1.0
# The alarm: two pitches in turn, each for a whole number of waves.
ALARM_PITCHES_HZ: Final = (960, 770)
ALARM_PITCH_SECONDS: Final = 0.5
# The chime: two notes, each struck and left to die away. It is played once,
# whatever duration was asked for.
CHIME_NOTES_HZ: Final = (659.26, 523.25)
CHIME_NOTE_SECONDS: Final = 0.9
CHIME_OVERTONE: Final = 0.3
# Seconds in which a struck note falls to 1/e of its loudness.
CHIME_DECAY_SECONDS: Final = 0.3


def _samples(values: list[float]) -> bytes:
    """Return samples from -1 to 1 as 16-bit little-endian bytes."""
    data = array("h", (round(value * LEVEL * FULL_SCALE) for value in values))
    if sys.byteorder != "little":
        data.byteswap()
    return data.tobytes()


def _siren_cycle() -> bytes:
    count = round(SIREN_CYCLE_SECONDS * SAMPLE_RATE)
    values = []
    phase = 0.0
    for i in range(count):
        pitch = SIREN_LOW_HZ + (SIREN_HIGH_HZ - SIREN_LOW_HZ) * i / count
        phase += 2 * math.pi * pitch / SAMPLE_RATE
        values.append(math.sin(phase))
    return _samples(values)


def _alarm_cycle() -> bytes:
    count = round(ALARM_PITCH_SECONDS * SAMPLE_RATE)
    return _samples(
        [
            math.sin(2 * math.pi * pitch * i / SAMPLE_RATE)
            for pitch in ALARM_PITCHES_HZ
            for i in range(count)
        ]
    )


def _chime() -> bytes:
    count = round(CHIME_NOTE_SECONDS * SAMPLE_RATE)
    values = []
    for pitch in CHIME_NOTES_HZ:
        for i in range(count):
            t = i / SAMPLE_RATE
            wave_now = math.sin(2 * math.pi * pitch * t) + CHIME_OVERTONE * math.sin(
                4 * math.pi * pitch * t
            )
            values.append(
                wave_now / (1 + CHIME_OVERTONE) * math.exp(-t / CHIME_DECAY_SECONDS)
            )
    return _samples(values)


def make_sound(tone: str, seconds: int) -> bytes:
    """Return a WAV file of the tone. Slow: not for the event loop."""
    if tone == TONE_CHIME:
        data = _chime()
    else:
        cycle = _alarm_cycle() if tone == TONE_ALARM else _siren_cycle()
        wanted = seconds * SAMPLE_RATE * SAMPLE_BYTES
        data = (cycle * (wanted // len(cycle) + 1))[:wanted]
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(CHANNELS)
        file.setsampwidth(SAMPLE_BYTES)
        file.setframerate(SAMPLE_RATE)
        file.writeframes(data)
    return out.getvalue()


def sound_seconds(tone: str, seconds: int) -> float:
    """Return how long the tone lasts when this many seconds are asked for."""
    if tone == TONE_CHIME:
        return CHIME_NOTE_SECONDS * len(CHIME_NOTES_HZ)
    return float(seconds)
