"""A clip's H.264 put into an MP4 file with ffmpeg, without encoding anything again."""

from __future__ import annotations

import asyncio
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import suppress
from pathlib import Path
from typing import Final

from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.core import HomeAssistant

from .const import LOGGER

# Seconds ffmpeg gets to put a clip into an MP4 file.
REMUX_TIMEOUT: Final = 60.0
# An MP4 file a browser can begin to play before it has all of it.
MP4_FLAGS: Final = "frag_keyframe+empty_moov+default_base_moof"
# The ending of the file that is written first and then given its name.
UNFINISHED_SUFFIX: Final = ".new"


async def async_remux(
    hass: HomeAssistant, h264: bytes, frame_rate: float, target: Path
) -> bool:
    """Put a clip's H.264 into the MP4 file named; False if that fails.

    The file appears under its name only when it is complete.
    """
    beside = target.with_suffix(UNFINISHED_SUFFIX)
    await hass.async_add_executor_job(
        lambda: target.parent.mkdir(parents=True, exist_ok=True)
    )

    def _give_up() -> None:
        with suppress(OSError):
            beside.unlink()

    try:
        process = await asyncio.create_subprocess_exec(
            get_ffmpeg_manager(hass).binary,
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            # The data carries no times: the clip's name gave its frame rate.
            "-r",
            f"{frame_rate:.3f}",
            "-f",
            "h264",
            "-i",
            "pipe:0",
            "-c",
            "copy",
            "-movflags",
            MP4_FLAGS,
            "-f",
            "mp4",
            str(beside),
            stdin=PIPE,
            stdout=DEVNULL,
            stderr=DEVNULL,
        )
    except OSError as err:
        LOGGER.debug("ffmpeg could not be started for a clip: %s", err)
        return False
    try:
        async with asyncio.timeout(REMUX_TIMEOUT):
            await process.communicate(h264)
    except TimeoutError:
        pass
    finally:
        # Still running here means a timeout or a cancelled request.
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process.returncode != 0:
        await hass.async_add_executor_job(_give_up)
        return False

    def _finish() -> bool:
        try:
            if not beside.stat().st_size:
                _give_up()
                return False
            beside.replace(target)
        except OSError:
            _give_up()
            return False
        return True

    return await hass.async_add_executor_job(_finish)
