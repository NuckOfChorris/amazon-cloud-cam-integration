"""Number platform for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.number import (
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfDataRate,
    UnitOfInformation,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import (
    BITRATE_MAX,
    BITRATE_MIN,
    FRAME_RATE_MAX,
    FRAME_RATE_MIN,
    IR_LEVEL_MAX,
    KEY_FRAME_DISTANCE_MAX,
    KEY_FRAME_DISTANCE_MIN,
    MIC_VOLUME_MAX,
    MOTION_SENSITIVITY_MAX,
    RECORD_SPACE_MAX,
    RECORD_SPACE_MIN,
    SECOND_BITRATE_MAX,
    SECOND_BITRATE_MIN,
    SECOND_FRAME_RATE_MAX,
    SECOND_FRAME_RATE_MIN,
    SOUND_ADVANCE_MAX,
    SOUND_ADVANCE_MIN,
    SPEAKER_VOLUME_MAX,
    CloudCamClient,
    CloudCamStatus,
)
from .const import (
    API_WITH_CLIPS,
    API_WITH_INFRARED,
    API_WITH_MOTION,
    API_WITH_PICTURE,
    API_WITH_SECOND_STREAM,
    API_WITH_SOUND_ADVANCE,
)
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
    CloudCamNumberEntityDescription(
        key="bitrate",
        translation_key="bitrate",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        native_min_value=BITRATE_MIN,
        native_max_value=BITRATE_MAX,
        native_step=VOLUME_STEP,
        native_unit_of_measurement=UnitOfDataRate.KILOBITS_PER_SECOND,
        value_fn=lambda status: status.bitrate,
        set_fn=CloudCamClient.set_bitrate,
        min_api=API_WITH_PICTURE,
    ),
    CloudCamNumberEntityDescription(
        key="frame_rate",
        translation_key="frame_rate",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.SLIDER,
        native_min_value=FRAME_RATE_MIN,
        native_max_value=FRAME_RATE_MAX,
        native_step=VOLUME_STEP,
        value_fn=lambda status: status.frame_rate,
        set_fn=CloudCamClient.set_frame_rate,
        min_api=API_WITH_PICTURE,
    ),
    CloudCamNumberEntityDescription(
        key="key_frame_distance",
        translation_key="key_frame_distance",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        native_min_value=KEY_FRAME_DISTANCE_MIN,
        native_max_value=KEY_FRAME_DISTANCE_MAX,
        native_step=VOLUME_STEP,
        value_fn=lambda status: status.key_frame_distance,
        set_fn=CloudCamClient.set_key_frame_distance,
        min_api=API_WITH_PICTURE,
    ),
    CloudCamNumberEntityDescription(
        key="record_space",
        translation_key="record_space",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        native_min_value=RECORD_SPACE_MIN,
        native_max_value=RECORD_SPACE_MAX,
        native_step=VOLUME_STEP,
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        value_fn=lambda status: status.record_space,
        set_fn=CloudCamClient.set_record_space,
        min_api=API_WITH_CLIPS,
    ),
    CloudCamNumberEntityDescription(
        key="second_frame_rate",
        translation_key="second_frame_rate",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.SLIDER,
        native_min_value=SECOND_FRAME_RATE_MIN,
        native_max_value=SECOND_FRAME_RATE_MAX,
        native_step=VOLUME_STEP,
        value_fn=lambda status: status.second_frame_rate,
        set_fn=CloudCamClient.set_second_frame_rate,
        min_api=API_WITH_SECOND_STREAM,
    ),
    CloudCamNumberEntityDescription(
        key="second_bitrate",
        translation_key="second_bitrate",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        native_min_value=SECOND_BITRATE_MIN,
        native_max_value=SECOND_BITRATE_MAX,
        native_step=VOLUME_STEP,
        native_unit_of_measurement=UnitOfDataRate.KILOBITS_PER_SECOND,
        value_fn=lambda status: status.second_bitrate,
        set_fn=CloudCamClient.set_second_bitrate,
        min_api=API_WITH_SECOND_STREAM,
    ),
    CloudCamNumberEntityDescription(
        key="sound_advance",
        translation_key="sound_advance",
        entity_category=EntityCategory.CONFIG,
        mode=NumberMode.BOX,
        native_min_value=SOUND_ADVANCE_MIN,
        native_max_value=SOUND_ADVANCE_MAX,
        native_step=VOLUME_STEP,
        native_unit_of_measurement=UnitOfTime.MILLISECONDS,
        value_fn=lambda status: status.sound_advance,
        set_fn=CloudCamClient.set_sound_advance,
        min_api=API_WITH_SOUND_ADVANCE,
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
