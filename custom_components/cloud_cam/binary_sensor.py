"""Binary sensor platform for the Cloud Cam integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import API_WITH_PICTURE, API_WITH_STATUS_LIGHT
from .coordinator import (
    CloudCamConfigEntry,
    CloudCamCoordinator,
    CloudCamMotionCoordinator,
)
from .entity import CloudCamEntity, CloudCamMotionEntity

ATTR_VIEWERS = "viewers"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the "stream in use" sensor, if the camera's firmware reports it."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_STATUS_LIGHT:
        async_add_entities([CloudCamStreamInUse(coordinator)])
    if coordinator.motion is not None:
        async_add_entities([CloudCamMotionSensor(coordinator, coordinator.motion)])
    if coordinator.info.api >= API_WITH_PICTURE:
        async_add_entities([CloudCamNight(coordinator)])


class CloudCamNight(CloudCamEntity, BinarySensorEntity):
    """On while the picture is in night vision (black and white, infrared).

    What the camera is doing now, whether it chose so itself or was told to
    by "Night vision". Unknown while there is no picture.
    """

    _attr_translation_key = "night"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "night")

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera says it is in night vision."""
        return self.coordinator.data.night


class CloudCamMotionSensor(CloudCamMotionEntity, BinarySensorEntity):
    """On while something moves in the camera's picture.

    The camera decides; it holds "motion" for ten seconds after the last
    movement. Unknown while the camera's detector is not running.
    """

    _attr_translation_key = "motion"
    _attr_device_class = BinarySensorDeviceClass.MOTION

    def __init__(
        self, camera: CloudCamCoordinator, coordinator: CloudCamMotionCoordinator
    ) -> None:
        """Set up the sensor."""
        super().__init__(camera, coordinator, "motion")

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera reports motion."""
        return self.coordinator.data.motion


class CloudCamStreamInUse(CloudCamEntity, BinarySensorEntity):
    """On while at least one client is taking the camera's stream.

    Home Assistant itself is such a client whenever the picture is open
    somewhere, and for a short while after.
    """

    _attr_translation_key = "stream_in_use"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "stream_in_use")

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera reports a viewer."""
        viewers = self.coordinator.data.viewers
        return None if viewers is None else viewers > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return how many clients are taking the stream."""
        return {ATTR_VIEWERS: self.coordinator.data.viewers}
