"""The firmware file that Home Assistant keeps for the cameras.

An update file is made and signed by the cameras' owner (the firmware
project's ``update_sign.py``). Home Assistant only stores the last one that
was uploaded and hands it to a camera when asked: the camera itself checks
the signature and decides whether to install it.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
from typing import Final

from homeassistant.core import HomeAssistant

from .const import DOMAIN

# The update file: these 16 bytes, a 64-byte signature, a 256-byte manifest
# of "key=value" lines padded with zero bytes, then the image. Behind the
# image there may be the release's notes: a line that marks them, then text.
# The notes are for people (the Firmware entity shows them); a camera is
# sent the file without them.
MAGIC: Final = b"CLOUDCAM-UPDATE1"
SIGNATURE_BYTES: Final = 64
MANIFEST_BYTES: Final = 256
HEADER_BYTES: Final = len(MAGIC) + SIGNATURE_BYTES + MANIFEST_BYTES
MANIFEST_NAME_KEY: Final = "name"
# The release's number, in update files from 1.0 on.
MANIFEST_VERSION_KEY: Final = "version"
# How many bytes the image has.
MANIFEST_SIZE_KEY: Final = "size"
NOTES_MARK: Final = b"\nCLOUDCAM-NOTES1\n"
NOTES_MAX_BYTES: Final = 16 * 1024
# The smallest update a camera takes (no image is under 1 MiB), and the
# largest (12 MiB of image and the header's page).
MIN_BYTES: Final = 1024 * 1024
MAX_BYTES: Final = 12 * 1024 * 1024 + 4096
# An image's name as the cameras report it under "firmware".
NAME_RE: Final = re.compile(r"[A-Za-z0-9._-]{1,15}")
VERSION_RE: Final = re.compile(r"[A-Za-z0-9.-]{1,20}")
# The number in an image's name ("bench107": 107). The cameras count by it:
# their updater refuses a lower one than it runs.
NUMBER_RE: Final = re.compile(r"[A-Za-z]+([0-9]{1,6})")

# Inside Home Assistant's configuration directory.
FIRMWARE_DIR: Final = "cloud_cam"
FIRMWARE_FILE: Final = "firmware.ccupdate"
FIRMWARE_SUFFIX: Final = ".ccupdate"

# Sent when another firmware file has been stored.
SIGNAL_FIRMWARE_STORED: Final = f"{DOMAIN}_firmware_stored"


class FirmwareFileError(Exception):
    """The file is not an update file for these cameras."""


@dataclass(frozen=True, slots=True)
class StoredFirmware:
    """The update file that is kept: what it calls itself and how big it is."""

    # The image's name ("bench100"): what a camera compares and reports as
    # "firmware".
    name: str
    size: int
    # The release's number ("1.0"); None in files from before 1.0.
    version: str | None = None
    # The release's notes, when the file carries them.
    notes: str | None = None
    # How much of the file a camera is sent (the header and the image); None:
    # all of it.
    payload_bytes: int | None = None

    @property
    def release(self) -> str:
        """What to call this firmware in front of people."""
        return self.version or self.name


def image_number(name: str) -> int | None:
    """Return the number in an image's name, or None when it has none."""
    match = NUMBER_RE.match(name)
    return int(match.group(1)) if match else None


def is_older(name: str, than: str) -> bool:
    """Say whether the image called ``name`` is older than the one called ``than``.

    Only when both names have a number and the first is the lower one. Names
    without a number say nothing about order.
    """
    one, other = image_number(name), image_number(than)
    return one is not None and other is not None and one < other


def payload(update_file: bytes) -> bytes:
    """Return what a camera is sent of an update file: it without its notes."""
    stored = describe_bytes(update_file)
    if stored.payload_bytes is None:
        return update_file
    return update_file[: stored.payload_bytes]


def firmware_path(hass: HomeAssistant) -> Path:
    """Return where the update file is kept."""
    return Path(hass.config.path(FIRMWARE_DIR, FIRMWARE_FILE))


def describe_bytes(update_file: bytes) -> StoredFirmware:
    """Say what an update file calls itself, from the file's own bytes."""
    return _describe_header(
        update_file[:HEADER_BYTES],
        len(update_file),
        lambda start: update_file[start : start + len(NOTES_MARK) + NOTES_MAX_BYTES + 1],
    )


def _describe(path: Path) -> StoredFirmware:
    """Read what an update file calls itself. Blocking."""
    size = path.stat().st_size
    with path.open("rb") as file:
        header = file.read(HEADER_BYTES)

        def tail(start: int) -> bytes:
            file.seek(start)
            return file.read(len(NOTES_MARK) + NOTES_MAX_BYTES + 1)

        return _describe_header(header, size, tail)


def _describe_header(header: bytes, size: int, tail) -> StoredFirmware:
    if len(header) != HEADER_BYTES or not header.startswith(MAGIC):
        raise FirmwareFileError("not an update file")
    manifest = header[len(MAGIC) + SIGNATURE_BYTES :].split(b"\0", 1)[0]
    name = version = None
    image_bytes = None
    for line in manifest.decode("ascii", "replace").splitlines():
        key, _, value = line.partition("=")
        if key == MANIFEST_NAME_KEY and name is None and NAME_RE.fullmatch(value):
            name = value
        elif key == MANIFEST_VERSION_KEY and VERSION_RE.fullmatch(value):
            version = value
        elif key == MANIFEST_SIZE_KEY and image_bytes is None and value.isdecimal() and len(value) < 10:
            image_bytes = int(value)
    # The release's notes: only what follows the image exactly where the
    # manifest says the image ends, and starts with the mark.
    notes = None
    payload_bytes = None
    if image_bytes is not None and HEADER_BYTES + image_bytes < size:
        rest = tail(HEADER_BYTES + image_bytes)
        if rest.startswith(NOTES_MARK):
            text = rest[len(NOTES_MARK) :]
            if len(text) > NOTES_MAX_BYTES:
                raise FirmwareFileError("the update file's notes are too long")
            if HEADER_BYTES + image_bytes + len(NOTES_MARK) + len(text) != size:
                raise FirmwareFileError("not the size of an update file")
            notes = text.decode("utf-8", "replace").strip() or None
            payload_bytes = HEADER_BYTES + image_bytes
            size = payload_bytes
    if not MIN_BYTES <= size <= MAX_BYTES:
        raise FirmwareFileError("not the size of an update file")
    if name is None:
        raise FirmwareFileError("the update file does not name its image")
    return StoredFirmware(
        name=name, size=size, version=version, notes=notes, payload_bytes=payload_bytes
    )


def read_stored(path: Path) -> StoredFirmware | None:
    """Return what the kept update file is, or None when there is none. Blocking."""
    try:
        return _describe(path)
    except (OSError, FirmwareFileError):
        return None


def store(source: Path, target: Path) -> StoredFirmware:
    """Keep an uploaded update file in place of the one before. Blocking."""
    try:
        firmware = _describe(source)
    except OSError as err:
        raise FirmwareFileError("the upload could not be read") from err
    target.parent.mkdir(parents=True, exist_ok=True)
    beside = target.with_suffix(".new")
    shutil.copyfile(source, beside)
    beside.replace(target)
    return firmware
