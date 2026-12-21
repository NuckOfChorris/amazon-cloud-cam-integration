"""One H.264 key frame made into a JPEG picture.

The camera hands out pictures as it has them: a key frame of its stream, or
the start of a clip. Home Assistant wants a JPEG, and ffmpeg makes it. The
same for the first picture of a clip that is kept as a file.
"""

from __future__ import annotations

import asyncio
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import suppress
from pathlib import Path
from typing import Final

from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.core import HomeAssistant

from .const import LOGGER

# Seconds ffmpeg gets to turn a key frame into a JPEG picture.
STILL_TIMEOUT: Final = 15.0
# ffmpeg's JPEG quality, 2 (best) to 31.
STILL_QUALITY: Final = 3


async def async_jpeg(
    hass: HomeAssistant, frame: bytes, width: int | None, height: int | None
) -> bytes | None:
    """Turn one H.264 key frame into a JPEG picture with ffmpeg; None if that fails."""
    return await _async_first_picture(hass, ["-f", "h264", "-i", "pipe:0"], frame, width, height)


async def async_jpeg_of_file(
    hass: HomeAssistant, video: Path, width: int | None, height: int | None
) -> bytes | None:
    """Make a JPEG picture of how a video file begins; None if that fails."""
    return await _async_first_picture(hass, ["-i", str(video)], None, width, height)


async def _async_first_picture(
    hass: HomeAssistant,
    source: list[str],
    data: bytes | None,
    width: int | None,
    height: int | None,
) -> bytes | None:
    """Have ffmpeg make a JPEG of the first picture of its input."""
    size = []
    if width or height:
        # Fit inside what was asked for, keep the shape, even numbers.
        size = [
            "-vf",
            f"scale={width or -2}:{height or -2}:force_original_aspect_ratio=decrease"
            ":force_divisible_by=2",
        ]
    try:
        process = await asyncio.create_subprocess_exec(
            get_ffmpeg_manager(hass).binary,
            "-hide_banner",
            "-loglevel",
            "error",
            *source,
            "-frames:v",
            "1",
            *size,
            "-q:v",
            str(STILL_QUALITY),
            "-f",
            "image2pipe",
            "-c:v",
            "mjpeg",
            "pipe:1",
            stdin=DEVNULL if data is None else PIPE,
            stdout=PIPE,
            stderr=DEVNULL,
        )
    except OSError as err:
        LOGGER.debug("ffmpeg could not be started for a still picture: %s", err)
        return None
    try:
        async with asyncio.timeout(STILL_TIMEOUT):
            jpeg, _ = await process.communicate(data)
    except TimeoutError:
        return None
    finally:
        # Still running here means a timeout or a cancelled request.
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    return jpeg if process.returncode == 0 and jpeg else None
