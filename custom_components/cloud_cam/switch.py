"""Switch platform for the Cloud Cam integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import API_WITH_STATUS_LIGHT
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the status light switch, if the camera's firmware has it."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_STATUS_LIGHT:
        async_add_entities([CloudCamStatusLight(coordinator)])


class CloudCamStatusLight(CloudCamEntity, SwitchEntity):
    """Whether the front light shows that the stream is in use.

    Off keeps the light dark while somebody is watching; the camera still
    flashes it when something is wrong.
    """

    _attr_translation_key = "status_light"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "status_light")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.status_light

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the light show that the stream is in use."""
        await self.coordinator.async_write(
            self.coordinator.client.set_status_light(True)
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Keep the light dark while the stream is in use."""
        await self.coordinator.async_write(
            self.coordinator.client.set_status_light(False)
        )
