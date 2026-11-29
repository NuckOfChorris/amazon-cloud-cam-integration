"""Button platform for the Cloud Cam integration."""

from __future__ import annotations

from homeassistant.components.button import ButtonDeviceClass, ButtonEntity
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
    """Add the identify button, if the camera's firmware has it."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_STATUS_LIGHT:
        async_add_entities([CloudCamIdentifyButton(coordinator)])


class CloudCamIdentifyButton(CloudCamEntity, ButtonEntity):
    """Flash the camera's front light, to tell one camera from another."""

    _attr_device_class = ButtonDeviceClass.IDENTIFY
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the button."""
        super().__init__(coordinator, "identify")

    async def async_press(self) -> None:
        """Ask the camera to flash its light."""
        await self.coordinator.async_write(self.coordinator.client.identify())
