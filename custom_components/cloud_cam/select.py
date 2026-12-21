"""Select platform for the Cloud Cam integration."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import NIGHT_VISION_MODES, RECORD_TO_MODES, SECOND_SIZES
from .const import API_WITH_ARCHIVE, API_WITH_SECOND_STREAM
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the night vision select, and the second stream's size if the firmware has one."""
    coordinator = entry.runtime_data
    async_add_entities([CloudCamNightVisionSelect(coordinator)])
    if coordinator.info.api >= API_WITH_SECOND_STREAM:
        async_add_entities([CloudCamSecondSizeSelect(coordinator)])
    if coordinator.info.api >= API_WITH_ARCHIVE:
        async_add_entities([CloudCamRecordToSelect(coordinator)])


class CloudCamRecordToSelect(CloudCamEntity, SelectEntity):
    """Where the camera's clips go: its own storage, Home Assistant, or both.

    "collector" is the camera's word for whoever fetches its clips; here
    that is Home Assistant, and the option is shown under that name. With
    it the camera keeps a clip in its memory until Home Assistant has it.
    """

    _attr_translation_key = "record_to"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(RECORD_TO_MODES)

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the select."""
        super().__init__(coordinator, "record_to")

    @property
    def current_option(self) -> str | None:
        """Return the camera's own setting."""
        return self.coordinator.data.record_to

    async def async_select_option(self, option: str) -> None:
        """Send the new place to the camera."""
        await self.coordinator.async_write(
            self.coordinator.client.set_record_to(option)
        )


class CloudCamSecondSizeSelect(CloudCamEntity, SelectEntity):
    """The size of the camera's second, small stream."""

    _attr_translation_key = "second_size"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(SECOND_SIZES)

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the select."""
        super().__init__(coordinator, "second_size")

    @property
    def current_option(self) -> str | None:
        """Return the camera's own setting."""
        return self.coordinator.data.second_size

    async def async_select_option(self, option: str) -> None:
        """Send the new size to the camera."""
        await self.coordinator.async_write(
            self.coordinator.client.set_second_size(option)
        )


class CloudCamNightVisionSelect(CloudCamEntity, SelectEntity):
    """The camera's night vision mode, shown as the camera reports it."""

    _attr_translation_key = "night_vision"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(NIGHT_VISION_MODES)

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the select."""
        super().__init__(coordinator, "night_vision")

    @property
    def current_option(self) -> str:
        """Return the camera's own mode."""
        return self.coordinator.data.night_vision

    async def async_select_option(self, option: str) -> None:
        """Send the new mode to the camera."""
        await self.coordinator.async_write(
            self.coordinator.client.set_night_vision(option)
        )
