"""Clips recorded by a camera, made playable.

The camera keeps a clip as plain H.264, exactly the data of its stream. A
browser wants an MP4 file. This view fetches a clip from the camera when it
is asked for, has ffmpeg put it into an MP4 file without encoding anything
again, and keeps the last few such files in the system's temporary directory.
"""

from __future__ import annotations

import asyncio
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import suppress
from http import HTTPStatus
from pathlib import Path
import tempfile
from typing import Final

from aiohttp import web

from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.components.http import HomeAssistantView
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from .api import CLIP_NAME_RE, CloudCamError, clip_from_name
from .const import API_WITH_CLIPS, DOMAIN, LOGGER

CLIP_MIME_TYPE: Final = "video/mp4"
CLIP_URL: Final = "/api/cloud_cam/clip/{entry_id}/{name}.mp4"
# The directory, inside the system's temporary one, for the MP4 files, and
# how many are kept: opening one more removes the one opened longest ago.
CACHE_DIR: Final = "cloud_cam_clips"
CACHE_FILES: Final = 16
# Seconds ffmpeg gets to put a clip into an MP4 file.
REMUX_TIMEOUT: Final = 60.0
# An MP4 file a browser can begin to play before it has all of it.
MP4_FLAGS: Final = "frag_keyframe+empty_moov+default_base_moof"


def clip_url(entry_id: str, name: str) -> str:
    """Return the address of a clip's MP4 file inside Home Assistant."""
    return CLIP_URL.format(entry_id=entry_id, name=name)


def _cache_path(entry_id: str, name: str) -> Path:
    return Path(tempfile.gettempdir()) / CACHE_DIR / f"{entry_id}-{name}.mp4"


def _prune(keep: Path) -> None:
    """Remove all but the newest MP4 files. Blocking."""
    files = sorted(
        (path for path in keep.parent.glob("*.mp4") if path != keep),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for path in files[CACHE_FILES - 1 :]:
        with suppress(OSError):
            path.unlink()


async def _async_remux(
    hass: HomeAssistant, h264: bytes, frame_rate: float, target: Path
) -> bool:
    """Put a clip's H.264 into an MP4 file with ffmpeg; False if that fails."""
    beside = target.with_suffix(".new")
    await hass.async_add_executor_job(
        lambda: target.parent.mkdir(parents=True, exist_ok=True)
    )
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
        return False
    finally:
        # Still running here means a timeout or a cancelled request.
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process.returncode != 0:
        return False

    def _finish() -> None:
        beside.replace(target)
        _prune(target)

    await hass.async_add_executor_job(_finish)
    return True


class CloudCamClipView(HomeAssistantView):
    """One clip of one camera, as an MP4 file."""

    url = CLIP_URL
    name = "api:cloud_cam:clip"

    def __init__(self) -> None:
        """Set up the view."""
        # One clip is fetched and converted at a time.
        self._lock = asyncio.Lock()

    async def get(
        self, request: web.Request, entry_id: str, name: str
    ) -> web.StreamResponse:
        """Hand out the clip, fetching it from the camera if it is not kept."""
        hass: HomeAssistant = request.app["hass"]
        entry = hass.config_entries.async_get_entry(entry_id)
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.state is not ConfigEntryState.LOADED
            or entry.runtime_data.info.api < API_WITH_CLIPS
            or not CLIP_NAME_RE.fullmatch(name)
        ):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        path = _cache_path(entry_id, name)
        async with self._lock:
            if not await hass.async_add_executor_job(path.is_file):
                clip = clip_from_name(name, 0)
                try:
                    h264 = await entry.runtime_data.client.get_clip(name)
                except CloudCamError as err:
                    LOGGER.debug("The clip %s could not be fetched: %s", name, err)
                    return web.Response(status=HTTPStatus.NOT_FOUND)
                if not await _async_remux(hass, h264, clip.frame_rate, path):
                    return web.Response(status=HTTPStatus.INTERNAL_SERVER_ERROR)
        return web.FileResponse(path, headers={"Content-Type": CLIP_MIME_TYPE})
