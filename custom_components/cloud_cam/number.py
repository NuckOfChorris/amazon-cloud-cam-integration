"""Number platform for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import MIC_VOLUME_MAX, SPEAKER_VOLUME_MAX, CloudCamClient, CloudCamStatus
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

VOLUME_MIN = 0
VOLUME_STEP = 1


@dataclass(frozen=True, kw_only=True)
class CloudCamNumberEntityDescription(NumberEntityDescription):
    """A volume of the camera: where to read it and how to set it."""

    value_fn: Callable[[CloudCamStatus], int]
    set_fn: Callable[[CloudCamClient, int], Awaitable[None]]


NUMBERS: tuple[CloudCamNumberEntityDescription, ...] = (
    CloudCamNumberEntityDescription(
        key="speaker_volume",
        translation_key="speaker_volume",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.SLIDER,
        native_min_value=VOLUME_MIN,
        native_max_value=SPEAKER_VOLUME_MAX,
        native_step=VOLUME_STEP,
        value_fn=lambda status: status.speaker_volume,
        set_fn=CloudCamClient.set_speaker_volume,
    ),
    CloudCamNumberEntityDescription(
        key="mic_volume",
        translation_key="mic_volume",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.SLIDER,
        native_min_value=VOLUME_MIN,
        native_max_value=MIC_VOLUME_MAX,
        native_step=VOLUME_STEP,
        value_fn=lambda status: status.mic_volume,
        set_fn=CloudCamClient.set_mic_volume,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the volume sliders."""
    async_add_entities(
        CloudCamNumber(entry.runtime_data, description) for description in NUMBERS
    )


class CloudCamNumber(CloudCamEntity, NumberEntity):
    """A volume of the camera, shown as the camera reports it."""

    entity_description: CloudCamNumberEntityDescription

    def __init__(
        self,
        coordinator: CloudCamCoordinator,
        description: CloudCamNumberEntityDescription,
    ) -> None:
        """Set up the number."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> int:
        """Return the camera's own value."""
        return self.entity_description.value_fn(self.coordinator.data)

    async def async_set_native_value(self, value: float) -> None:
        """Send the new value to the camera."""
        await self.coordinator.async_write(
            self.entity_description.set_fn(self.coordinator.client, round(value))
        )
