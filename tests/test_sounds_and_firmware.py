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


def _with_notes(notes: bytes, image: int = firmware.MIN_BYTES) -> bytes:
    manifest = (b"name=bench107\nsize=%d\nsha512=00\nversion=1.7\n" % image).ljust(firmware.MANIFEST_BYTES, b"\0")
    return firmware.MAGIC + bytes(firmware.SIGNATURE_BYTES) + manifest + bytes(image) + firmware.NOTES_MARK + notes


def test_an_update_file_can_carry_its_notes() -> None:
    blob = _with_notes("- One thing\n- Another, with an accent: caf\u00e9\n".encode())
    stored = firmware.describe_bytes(blob)
    assert stored.notes == "- One thing\n- Another, with an accent: caf\u00e9"
    assert (stored.name, stored.release) == ("bench107", "1.7")
    # the size is the size of what a camera gets
    assert stored.size == stored.payload_bytes == firmware.HEADER_BYTES + firmware.MIN_BYTES
    sent = firmware.payload(blob)
    assert len(sent) == stored.payload_bytes and firmware.NOTES_MARK not in sent
    assert firmware.describe_bytes(sent).notes is None


def test_a_file_without_notes_is_sent_whole() -> None:
    blob = _update_file(b"bench25")
    assert firmware.describe_bytes(blob).payload_bytes is None
    assert firmware.payload(blob) == blob


def test_the_largest_image_may_still_carry_notes() -> None:
    blob = _with_notes(b"x" * firmware.NOTES_MAX_BYTES, image=firmware.MAX_BYTES - firmware.HEADER_BYTES)
    assert len(firmware.payload(blob)) == firmware.MAX_BYTES


def test_notes_that_are_too_long_are_refused() -> None:
    with pytest.raises(firmware.FirmwareFileError):
        firmware.describe_bytes(_with_notes(b"x" * (firmware.NOTES_MAX_BYTES + 1)))


def test_what_follows_the_image_and_is_not_notes_is_left_in() -> None:
    # not ours to cut off: the camera refuses a file of the wrong length itself
    blob = _with_notes(b"")[: -len(firmware.NOTES_MARK)] + b"0123456789ABCDEFG"
    stored = firmware.describe_bytes(blob)
    assert stored.notes is None and stored.payload_bytes is None
    assert firmware.payload(blob) == blob


@pytest.mark.parametrize(
    ("name", "than", "older"),
    [
        ("bench103", "bench106", True),
        ("bench106", "bench103", False),
        ("bench106", "bench106", False),
        ("bench28", "bench100", True),
        ("bench103x", "bench106", True),
        ("bench106", "bench103x", False),
        ("other", "bench106", False),
        ("bench106", "other", False),
    ],
)
def test_which_image_is_older(name: str, than: str, older: bool) -> None:
    assert firmware.is_older(name, than) is older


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
