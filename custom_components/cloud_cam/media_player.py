"""Media player platform for the Cloud Cam integration: the camera's speaker."""

from __future__ import annotations

import asyncio
from asyncio.subprocess import DEVNULL, PIPE
from contextlib import suppress
from http import HTTPStatus
import struct
from typing import Any, Final

from homeassistant.components import media_source
from homeassistant.components.ffmpeg import get_ffmpeg_manager
from homeassistant.components.media_player import (
    ATTR_MEDIA_EXTRA,
    BrowseMedia,
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerEntityFeature,
    MediaPlayerState,
    MediaType,
    async_process_play_media_url,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import SPEAKER_VOLUME_MAX, CloudCamResponseError
from .const import DOMAIN, LOGGER
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

# What the camera is sent: mono, 16 kHz, signed 16-bit PCM in a WAV file.
WAV_CHANNELS: Final = 1
WAV_SAMPLE_RATE: Final = 16000
WAV_CODEC: Final = "pcm_s16le"
# 240 s in that format is 7.68 MB, inside the camera's limit of 8 MB.
MAX_SOUND_SECONDS: Final = 240
# Seconds ffmpeg gets to fetch and convert the media.
CONVERT_TIMEOUT: Final = 60.0
# Seconds the camera gets to end a sound before the next one is sent.
STOP_SETTLE_SECONDS: Final = 0.5
# Bytes of one second of sound in the format above (16-bit samples).
WAV_BYTES_PER_SECOND: Final = WAV_SAMPLE_RATE * WAV_CHANNELS * 2
# Seconds after the calculated end of a sound at which the camera is asked
# whether it has finished, so the speaker does not show "playing" until the
# next regular poll.
END_OF_SOUND_MARGIN: Final = 1.5

# Key of the play_media "extra" data: a volume (0-100) for this one sound.
EXTRA_VOLUME: Final = "volume"

RIFF_HEADER_SIZE: Final = 12
CHUNK_HEADER_SIZE: Final = 8
CHUNK_SIZE_OFFSET: Final = 4
# Sizes ffmpeg leaves in the header when its output cannot be rewound.
UNSET_WAV_SIZES: Final = (0, 0xFFFFFFFF)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the speaker."""
    async_add_entities([CloudCamSpeaker(entry.runtime_data)])


def _conversion_failed() -> HomeAssistantError:
    """Return the error for media that could not be turned into sound."""
    return HomeAssistantError(
        translation_domain=DOMAIN, translation_key="conversion_failed"
    )


async def _async_convert_to_wav(hass: HomeAssistant, url: str) -> bytes:
    """Fetch media and convert it to the camera's WAV format with ffmpeg."""
    try:
        process = await asyncio.create_subprocess_exec(
            get_ffmpeg_manager(hass).binary,
            "-hide_banner",
            "-loglevel",
            "error",
            "-nostdin",
            "-i",
            url,
            "-vn",
            "-map_metadata",
            "-1",
            "-ac",
            str(WAV_CHANNELS),
            "-ar",
            str(WAV_SAMPLE_RATE),
            "-c:a",
            WAV_CODEC,
            "-t",
            str(MAX_SOUND_SECONDS),
            "-f",
            "wav",
            "pipe:1",
            stdin=DEVNULL,
            stdout=PIPE,
            stderr=PIPE,
        )
    except OSError as err:
        raise _conversion_failed() from err
    try:
        async with asyncio.timeout(CONVERT_TIMEOUT):
            wav, stderr = await process.communicate()
    except TimeoutError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="conversion_timeout"
        ) from err
    finally:
        # Still running here means a timeout or a cancelled action.
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()
    if process.returncode != 0:
        LOGGER.debug("ffmpeg: %s", stderr.decode(errors="replace").strip())
        raise _conversion_failed()
    return wav


def _with_wav_sizes(wav: bytes) -> bytes:
    """Fill in the RIFF and data chunk sizes that ffmpeg left unset.

    Written to a pipe, ffmpeg cannot go back to the header once the length
    is known.
    """
    if (
        len(wav) < RIFF_HEADER_SIZE
        or wav[:4] != b"RIFF"
        or wav[8:RIFF_HEADER_SIZE] != b"WAVE"
    ):
        raise _conversion_failed()
    fixed = bytearray(wav)
    if struct.unpack_from("<I", fixed, CHUNK_SIZE_OFFSET)[0] in UNSET_WAV_SIZES:
        struct.pack_into("<I", fixed, CHUNK_SIZE_OFFSET, len(fixed) - CHUNK_HEADER_SIZE)
    position = RIFF_HEADER_SIZE
    while position + CHUNK_HEADER_SIZE <= len(fixed):
        size_position = position + CHUNK_SIZE_OFFSET
        size = struct.unpack_from("<I", fixed, size_position)[0]
        data_start = position + CHUNK_HEADER_SIZE
        if fixed[position:size_position] == b"data":
            if size in UNSET_WAV_SIZES:
                struct.pack_into("<I", fixed, size_position, len(fixed) - data_start)
            if len(fixed) == data_start:
                break
            return bytes(fixed)
        # Chunks are padded to an even length.
        position = data_start + size + (size & 1)
    raise _conversion_failed()


class CloudCamSpeaker(CloudCamEntity, MediaPlayerEntity):
    """The camera's speaker: plays one sound at a time."""

    _attr_translation_key = "speaker"
    _attr_device_class = MediaPlayerDeviceClass.SPEAKER
    _attr_supported_features = (
        MediaPlayerEntityFeature.PLAY_MEDIA
        | MediaPlayerEntityFeature.STOP
        | MediaPlayerEntityFeature.VOLUME_SET
        | MediaPlayerEntityFeature.VOLUME_STEP
        | MediaPlayerEntityFeature.BROWSE_MEDIA
        | MediaPlayerEntityFeature.MEDIA_ANNOUNCE
    )

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the speaker."""
        super().__init__(coordinator, "speaker")
        self._cancel_end_check: CALLBACK_TYPE | None = None

    async def async_will_remove_from_hass(self) -> None:
        """Drop the pending end-of-sound check."""
        self._async_cancel_end_check()
        await super().async_will_remove_from_hass()

    @callback
    def _async_cancel_end_check(self) -> None:
        """Forget the end-of-sound check, if one is waiting."""
        if self._cancel_end_check is not None:
            self._cancel_end_check()
            self._cancel_end_check = None

    @callback
    def _async_check_at_end(self, sound_seconds: float) -> None:
        """Read the camera's state once the sound just sent should be over."""

        async def _async_refresh(_now: Any) -> None:
            self._cancel_end_check = None
            await self.coordinator.async_request_refresh()

        self._async_cancel_end_check()
        self._cancel_end_check = async_call_later(
            self.hass, sound_seconds + END_OF_SOUND_MARGIN, _async_refresh
        )

    @property
    def state(self) -> MediaPlayerState:
        """Return whether the camera reports a sound playing."""
        if self.coordinator.data.playing:
            return MediaPlayerState.PLAYING
        return MediaPlayerState.IDLE

    @property
    def volume_level(self) -> float:
        """Return the camera's own speaker volume (0..1)."""
        return self.coordinator.data.speaker_volume / SPEAKER_VOLUME_MAX

    async def async_set_volume_level(self, volume: float) -> None:
        """Send the new speaker volume to the camera."""
        await self.coordinator.async_write(
            self.coordinator.client.set_speaker_volume(
                round(volume * SPEAKER_VOLUME_MAX)
            )
        )

    async def async_media_stop(self) -> None:
        """Stop the sound that is playing."""
        self._async_cancel_end_check()
        await self.coordinator.async_write(self.coordinator.client.stop())

    async def async_play_media(
        self, media_type: MediaType | str, media_id: str, **kwargs: Any
    ) -> None:
        """Play media, text-to-speech included, through the speaker.

        The camera plays one sound at a time, so every sound is handled like
        an announcement (with or without `announce`): it replaces a sound that
        is still playing, and nothing is resumed afterwards.
        """
        if media_source.is_media_source_id(media_id):
            media = await media_source.async_resolve_media(
                self.hass, media_id, self.entity_id
            )
            media_id = media.url
        url = async_process_play_media_url(self.hass, media_id)
        wav = _with_wav_sizes(await _async_convert_to_wav(self.hass, url))
        volume = kwargs.get(ATTR_MEDIA_EXTRA, {}).get(EXTRA_VOLUME)
        await self.coordinator.async_write(self._async_play(wav, volume))
        self._async_check_at_end(len(wav) / WAV_BYTES_PER_SECOND)

    async def _async_play(self, wav: bytes, volume: int | None) -> None:
        """Send a sound; if one is still playing, stop it and send once more."""
        client = self.coordinator.client
        try:
            await client.play(wav, volume)
        except CloudCamResponseError as err:
            if err.status != HTTPStatus.CONFLICT:
                raise
            await client.stop()
            await asyncio.sleep(STOP_SETTLE_SECONDS)
            await client.play(wav, volume)

    async def async_browse_media(
        self,
        media_content_type: MediaType | str | None = None,
        media_content_id: str | None = None,
    ) -> BrowseMedia:
        """Browse the media sources for sound."""
        return await media_source.async_browse_media(
            self.hass,
            media_content_id,
            content_filter=lambda item: item.media_content_type.startswith("audio/"),
        )
