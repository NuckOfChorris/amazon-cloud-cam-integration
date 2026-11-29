"""Siren platform for the Cloud Cam integration: sounds from the camera's speaker."""

from __future__ import annotations

import asyncio
from typing import Any, Final

from homeassistant.components.siren import (
    ATTR_DURATION,
    ATTR_TONE,
    ATTR_VOLUME_LEVEL,
    SirenEntity,
    SirenEntityFeature,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .api import SPEAKER_VOLUME_MAX
from .const import (
    CONF_SIREN_DURATION,
    DEFAULT_SIREN_DURATION,
    DOMAIN,
    MAX_SIREN_DURATION,
    MIN_SIREN_DURATION,
)
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity
from .sounds import TONE_SIREN, TONES, make_sound, sound_seconds

# Seconds the camera gets to end a sound before the next one is sent.
STOP_SETTLE_SECONDS: Final = 0.5
# Seconds after the calculated end of a sound at which the camera is asked
# whether it has finished, so the siren does not show "on" until the next
# regular poll.
END_OF_SOUND_MARGIN: Final = 1.5


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the siren."""
    async_add_entities([CloudCamSiren(entry.runtime_data)])


class CloudCamSiren(CloudCamEntity, SirenEntity):
    """A siren, an alarm or a chime from the camera's speaker.

    The sound is made by Home Assistant and sent to the camera like any
    other; it is "on" while the camera says its speaker is playing.
    """

    _attr_translation_key = "siren"
    _attr_available_tones = list(TONES)
    _attr_supported_features = (
        SirenEntityFeature.TURN_ON
        | SirenEntityFeature.TURN_OFF
        | SirenEntityFeature.TONES
        | SirenEntityFeature.DURATION
        | SirenEntityFeature.VOLUME_SET
    )

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the siren."""
        super().__init__(coordinator, "siren")
        self._cancel_end_check: CALLBACK_TYPE | None = None

    @property
    def is_on(self) -> bool:
        """Return whether the camera's speaker is playing."""
        return self.coordinator.data.playing

    async def async_will_remove_from_hass(self) -> None:
        """Forget the look at the end of a sound."""
        self._forget_end_check()

    def _forget_end_check(self) -> None:
        if self._cancel_end_check is not None:
            self._cancel_end_check()
            self._cancel_end_check = None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Make the sound and send it to the camera."""
        tone = kwargs.get(ATTR_TONE, TONE_SIREN)
        if tone not in TONES:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="unknown_tone",
                translation_placeholders={"tone": str(tone), "tones": ", ".join(TONES)},
            )
        seconds = kwargs.get(ATTR_DURATION) or self.coordinator.config_entry.options.get(
            CONF_SIREN_DURATION, DEFAULT_SIREN_DURATION
        )
        seconds = max(MIN_SIREN_DURATION, min(MAX_SIREN_DURATION, round(seconds)))
        level = kwargs.get(ATTR_VOLUME_LEVEL)
        volume = None if level is None else round(level * SPEAKER_VOLUME_MAX)
        wav = await self.hass.async_add_executor_job(make_sound, tone, seconds)
        client = self.coordinator.client
        was_playing = self.coordinator.data.playing

        async def _play() -> None:
            if was_playing:
                await client.stop()
                await asyncio.sleep(STOP_SETTLE_SECONDS)
            await client.play(wav, volume)

        self._forget_end_check()
        await self.coordinator.async_write(_play())

        @callback
        def _look_again(_now: Any) -> None:
            self._cancel_end_check = None
            self.hass.async_create_task(self.coordinator.async_request_refresh())

        self._cancel_end_check = async_call_later(
            self.hass, sound_seconds(tone, seconds) + END_OF_SOUND_MARGIN, _look_again
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop what the speaker is playing."""
        self._forget_end_check()
        await self.coordinator.async_write(self.coordinator.client.stop())
