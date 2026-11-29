"""Binary sensor platform for the Cloud Cam integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import API_WITH_STATUS_LIGHT
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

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
