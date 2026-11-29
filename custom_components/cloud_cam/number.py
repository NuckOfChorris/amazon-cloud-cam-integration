"""Number platform for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import (
    IR_LEVEL_MAX,
    MIC_VOLUME_MAX,
    MOTION_SENSITIVITY_MAX,
    SPEAKER_VOLUME_MAX,
    CloudCamClient,
    CloudCamStatus,
)
from .const import API_WITH_INFRARED, API_WITH_MOTION
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

VOLUME_MIN = 0
VOLUME_STEP = 1
# The oldest version of the camera's control service: every number that
# names no other is there from this one on.
API_FIRST = 1


@dataclass(frozen=True, kw_only=True)
class CloudCamNumberEntityDescription(NumberEntityDescription):
    """A number of the camera: where to read it and how to set it."""

    value_fn: Callable[[CloudCamStatus], int | None]
    set_fn: Callable[[CloudCamClient, int], Awaitable[None]]
    min_api: int = API_FIRST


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
    CloudCamNumberEntityDescription(
        key="ir_level",
        translation_key="ir_level",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.SLIDER,
        native_min_value=VOLUME_MIN,
        native_max_value=IR_LEVEL_MAX,
        native_step=VOLUME_STEP,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda status: status.ir_level,
        set_fn=CloudCamClient.set_ir_level,
        min_api=API_WITH_INFRARED,
    ),
    CloudCamNumberEntityDescription(
        key="motion_sensitivity",
        translation_key="motion_sensitivity",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.SLIDER,
        native_min_value=VOLUME_MIN,
        native_max_value=MOTION_SENSITIVITY_MAX,
        native_step=VOLUME_STEP,
        value_fn=lambda status: status.motion_sensitivity,
        set_fn=CloudCamClient.set_motion_sensitivity,
        min_api=API_WITH_MOTION,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sliders that the camera's firmware has."""
    coordinator = entry.runtime_data
    async_add_entities(
        CloudCamNumber(coordinator, description)
        for description in NUMBERS
        if coordinator.info.api >= description.min_api
    )


class CloudCamNumber(CloudCamEntity, NumberEntity):
    """A number of the camera, shown as the camera reports it."""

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
    def native_value(self) -> int | None:
        """Return the camera's own value."""
        return self.entity_description.value_fn(self.coordinator.data)

    async def async_set_native_value(self, value: float) -> None:
        """Send the new value to the camera."""
        await self.coordinator.async_write(
            self.entity_description.set_fn(self.coordinator.client, round(value))
        )
