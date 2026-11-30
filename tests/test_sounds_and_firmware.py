"""The sounds the integration makes, and its reading of an update file's header."""

from __future__ import annotations

import io
import struct
import wave

import pytest

from custom_components.cloud_cam import firmware, sounds


@pytest.mark.parametrize("tone", [sounds.TONE_SIREN, sounds.TONE_ALARM])
@pytest.mark.parametrize("seconds", [1, 3, 30])
def test_a_tone_is_as_long_as_asked(tone: str, seconds: int) -> None:
    with wave.open(io.BytesIO(sounds.make_sound(tone, seconds))) as file:
        assert file.getnchannels() == sounds.CHANNELS
        assert file.getsampwidth() == sounds.SAMPLE_BYTES
        assert file.getframerate() == sounds.SAMPLE_RATE
        assert file.getnframes() == seconds * sounds.SAMPLE_RATE
    assert sounds.sound_seconds(tone, seconds) == seconds


def test_the_chime_is_played_once_whatever_is_asked() -> None:
    short, long = sounds.make_sound(sounds.TONE_CHIME, 1), sounds.make_sound(sounds.TONE_CHIME, 60)
    assert short == long
    with wave.open(io.BytesIO(short)) as file:
        assert file.getnframes() / file.getframerate() == pytest.approx(
            sounds.sound_seconds(sounds.TONE_CHIME, 60)
        )


@pytest.mark.parametrize("tone", [sounds.TONE_SIREN, sounds.TONE_ALARM])
def test_the_cycles_join_without_a_click(tone: str) -> None:
    """No step from one sample to the next is larger across a join than inside a cycle."""
    with wave.open(io.BytesIO(sounds.make_sound(tone, 4))) as file:
        samples = struct.unpack(f"<{file.getnframes()}h", file.readframes(file.getnframes()))
    steps = [abs(b - a) for a, b in zip(samples, samples[1:])]
    one_second = sounds.SAMPLE_RATE
    inside = max(steps[10 : one_second - 10])
    assert max(steps) <= inside * 1.05
    assert max(abs(sample) for sample in samples) <= sounds.FULL_SCALE * sounds.LEVEL + 1


def _update_file(name: bytes, size: int = firmware.MIN_BYTES, magic: bytes = firmware.MAGIC) -> bytes:
    manifest = (b"name=" + name + b"\nsize=1\nsha512=00\n").ljust(firmware.MANIFEST_BYTES, b"\0")
    header = magic + bytes(firmware.SIGNATURE_BYTES) + manifest
    return header + bytes(size - len(header))


def test_an_update_file_says_what_it_is() -> None:
    stored = firmware.describe_bytes(_update_file(b"bench25"))
    assert (stored.name, stored.size) == ("bench25", firmware.MIN_BYTES)
    # from before 1.0: no number, called by its image's name
    assert (stored.version, stored.release) == (None, "bench25")


def test_an_update_file_from_1_0_on_says_its_number() -> None:
    stored = firmware.describe_bytes(_update_file(b"bench100\nversion=1.0"))
    assert (stored.name, stored.version, stored.release) == ("bench100", "1.0", "1.0")
    # a number that is not plain text is left out, the file is still an update file
    stored = firmware.describe_bytes(_update_file(b"bench100\nversion=1.0 <b>"))
    assert (stored.name, stored.version, stored.release) == ("bench100", None, "bench100")


@pytest.mark.parametrize(
    "blob",
    [
        b"",
        _update_file(b"bench25", size=firmware.MIN_BYTES - 1),
        _update_file(b"bench25", magic=b"CLOUDCAM-UPDATE2"),
        _update_file(b"has a space"),
        _update_file(b""),
        _update_file(b"x" * 16),
    ],
)
def test_what_is_not_an_update_file(blob: bytes) -> None:
    with pytest.raises(firmware.FirmwareFileError):
        firmware.describe_bytes(blob)
