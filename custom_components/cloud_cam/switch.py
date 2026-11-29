"""Switch platform for the Cloud Cam integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import (
    API_WITH_CLIPS,
    API_WITH_INFRARED,
    API_WITH_PICTURE,
    API_WITH_STATUS_LIGHT,
)
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches that the camera's firmware has."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_STATUS_LIGHT:
        async_add_entities([CloudCamStatusLight(coordinator)])
    if coordinator.info.api >= API_WITH_INFRARED:
        async_add_entities([CloudCamInfraredFixed(coordinator)])
    if coordinator.info.api >= API_WITH_PICTURE:
        async_add_entities(
            [
                CloudCamPrivacy(coordinator),
                CloudCamFlip(coordinator),
                CloudCamMirror(coordinator),
            ]
        )
    if coordinator.info.api >= API_WITH_CLIPS:
        async_add_entities([CloudCamRecord(coordinator)])


class CloudCamRecord(CloudCamEntity, SwitchEntity):
    """Whether the camera keeps clips of motion on its own storage.

    On: while something moves, the picture is also written to a clip on the
    camera, from just before the movement until ten seconds after it. The
    clips are in the media browser; the oldest make room for the newest.
    """

    _attr_translation_key = "record"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "record")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.record

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Record motion."""
        await self.coordinator.async_write(self.coordinator.client.set_record(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop recording motion; the clips stay."""
        await self.coordinator.async_write(self.coordinator.client.set_record(False))


class CloudCamPrivacy(CloudCamEntity, SwitchEntity):
    """Picture and microphone switched off.

    On: the camera ends its stream and starts no other, so nothing on it
    reads the picture or the microphone; its front light is steady red. The
    speaker and every setting go on working.
    """

    _attr_translation_key = "privacy"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "privacy")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.privacy

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch picture and microphone off."""
        await self.coordinator.async_write(self.coordinator.client.set_privacy(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch picture and microphone on again."""
        await self.coordinator.async_write(self.coordinator.client.set_privacy(False))


class CloudCamFlip(CloudCamEntity, SwitchEntity):
    """The picture upside down. With "Mirror picture": turned half round, for a camera hung from a ceiling."""

    _attr_translation_key = "flip"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "flip")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.flip

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the picture upside down."""
        await self.coordinator.async_write(self.coordinator.client.set_flip(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the picture the right way up."""
        await self.coordinator.async_write(self.coordinator.client.set_flip(False))


class CloudCamMirror(CloudCamEntity, SwitchEntity):
    """The picture left to right."""

    _attr_translation_key = "mirror"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "mirror")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.mirror

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Mirror the picture."""
        await self.coordinator.async_write(self.coordinator.client.set_mirror(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Show the picture as it is."""
        await self.coordinator.async_write(self.coordinator.client.set_mirror(False))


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


class CloudCamInfraredFixed(CloudCamEntity, SwitchEntity):
    """Whether the infrared LEDs are held at the level of the slider.

    Off leaves their brightness to the camera, which steps it by itself at
    night. On holds them at "Infrared brightness" whenever it is night.
    """

    _attr_translation_key = "ir_fixed"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "ir_fixed")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.ir_fixed

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Hold the infrared LEDs at the set level."""
        await self.coordinator.async_write(self.coordinator.client.set_ir_fixed(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Leave the infrared LEDs to the camera."""
        await self.coordinator.async_write(self.coordinator.client.set_ir_fixed(False))
