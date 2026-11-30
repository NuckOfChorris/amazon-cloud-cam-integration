"""Camera platform for the Cloud Cam integration."""

from __future__ import annotations

import asyncio
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import suppress
from typing import Final

from homeassistant.components.camera import (
    Camera,
    CameraEntityCapabilities,
    CameraEntityFeature,
)
from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.components.stream import CONF_RTSP_TRANSPORT
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import CloudCamError, rtsp_url
from .const import (
    API_WITH_PICTURE,
    API_WITH_SECOND_STREAM,
    API_WITH_ZONES,
    CONF_RTSP_PORT,
    LOGGER,
)
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

# The camera serves RTSP over TCP only.
RTSP_TRANSPORT = "tcp"
# Seconds ffmpeg gets to turn the camera's key frame into a JPEG picture.
STILL_TIMEOUT: Final = 15.0
# ffmpeg's JPEG quality, 2 (best) to 31.
STILL_QUALITY: Final = 3


async def _async_jpeg(
    hass: HomeAssistant, frame: bytes, width: int | None, height: int | None
) -> bytes | None:
    """Turn one H.264 key frame into a JPEG picture with ffmpeg; None if that fails."""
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
            "-f",
            "h264",
            "-i",
            "pipe:0",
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
            stdin=PIPE,
            stdout=PIPE,
            stderr=DEVNULL,
        )
    except OSError as err:
        LOGGER.debug("ffmpeg could not be started for a still picture: %s", err)
        return None
    try:
        async with asyncio.timeout(STILL_TIMEOUT):
            jpeg, _ = await process.communicate(frame)
    except TimeoutError:
        return None
    finally:
        # Still running here means a timeout or a cancelled request.
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    return jpeg if process.returncode == 0 and jpeg else None


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the camera, and its second stream if the firmware can serve one."""
    coordinator = entry.runtime_data
    async_add_entities([CloudCamCamera(coordinator)])
    if (
        coordinator.info.api >= API_WITH_SECOND_STREAM
        and coordinator.info.rtsp_second_path
    ):
        async_add_entities([CloudCamSecondCamera(coordinator)])


class CloudCamSecondCamera(CloudCamEntity, Camera):
    """The camera's second, small stream (H.264 picture, Opus sound).

    The same view as the camera's own stream, at the size, frame rate and bit
    rate set with the entities of the same name. Only there while "Second
    stream" is on; its still pictures are taken from it.
    """

    _attr_translation_key = "second_stream"
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the camera and its stream options."""
        super().__init__(coordinator, "second_stream_camera")
        Camera.__init__(self)
        self.stream_options[CONF_RTSP_TRANSPORT] = RTSP_TRANSPORT

    @property
    def available(self) -> bool:
        """Return whether the camera serves the second stream now."""
        data = self.coordinator.data
        return super().available and bool(data.second_stream) and not data.privacy

    @property
    def use_stream_for_stills(self) -> bool:
        """Take still pictures from the stream: the camera keeps none of this one."""
        return True

    async def stream_source(self) -> str:
        """Return the second stream's URL, login included."""
        data = self.coordinator.config_entry.data
        return rtsp_url(
            data[CONF_HOST],
            data[CONF_RTSP_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            self.coordinator.info.rtsp_second_path or "/",
        )


class CloudCamCamera(CloudCamEntity, Camera):
    """The camera's stream (H.264 picture, Opus sound)."""

    _attr_name = None
    _attr_supported_features = CameraEntityFeature.STREAM
    # The camera's stream has a channel back to its speaker (the ONVIF
    # backchannel, G.711), which Home Assistant's WebRTC server uses: with
    # this the picture's dialog gets its "talk" button.
    _attr_camera_entity_capabilities = CameraEntityCapabilities(two_way_audio=True)

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the camera and its stream options."""
        super().__init__(coordinator, "camera")
        Camera.__init__(self)
        self.stream_options[CONF_RTSP_TRANSPORT] = RTSP_TRANSPORT
        if coordinator.info.api >= API_WITH_PICTURE:
            # "Off" is the camera's privacy setting.
            self._attr_supported_features |= CameraEntityFeature.ON_OFF
        # The last key frame that was fetched and the pictures made of it, so
        # that several cards asking at once cost one conversion.
        self._still_lock = asyncio.Lock()
        self._still_frame: bytes | None = None
        self._stills: dict[tuple[int | None, int | None], bytes] = {}

    @property
    def is_on(self) -> bool:
        """Return whether the camera has its picture switched on."""
        return not self.coordinator.data.privacy

    async def async_turn_off(self) -> None:
        """Switch picture and microphone off (privacy)."""
        await self.coordinator.async_write(self.coordinator.client.set_privacy(True))

    async def async_turn_on(self) -> None:
        """Switch picture and microphone on again."""
        await self.coordinator.async_write(self.coordinator.client.set_privacy(False))

    @property
    def use_stream_for_stills(self) -> bool:
        """Take still pictures from the stream, unless the camera hands them out.

        Newer firmware keeps its latest key frame for the asking, so a still
        picture no longer needs Home Assistant to hold the stream open.
        """
        return self.coordinator.info.api < API_WITH_ZONES

    async def async_camera_image(
        self, width: int | None = None, height: int | None = None
    ) -> bytes | None:
        """Return a still picture: the camera's latest key frame as a JPEG."""
        if self.coordinator.data.privacy:
            return None
        try:
            frame = await self.coordinator.client.get_snapshot()
        except CloudCamError as err:
            LOGGER.debug("No still picture from the camera: %s", err)
            return None
        async with self._still_lock:
            if frame != self._still_frame:
                self._still_frame = frame
                self._stills = {}
            key = (width, height)
            if key not in self._stills:
                jpeg = await _async_jpeg(self.hass, frame, width, height)
                if jpeg is None:
                    return None
                self._stills[key] = jpeg
            return self._stills[key]

    async def stream_source(self) -> str:
        """Return the stream's URL, login included."""
        data = self.coordinator.config_entry.data
        return rtsp_url(
            data[CONF_HOST],
            data[CONF_RTSP_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
        )
