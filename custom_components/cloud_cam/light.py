"""Light platform for the Cloud Cam integration: the front light as a lamp."""

from __future__ import annotations

from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import COLOUR_MAX
from .const import API_WITH_PICTURE
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

WHITE = (COLOUR_MAX, COLOUR_MAX, COLOUR_MAX)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the lamp, if the camera's firmware has it."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_PICTURE:
        async_add_entities([CloudCamLamp(coordinator)])


class CloudCamLamp(CloudCamEntity, LightEntity):
    """The camera's front light, shining steadily in a colour of your choice.

    The camera stores one colour whose three numbers hold the brightness as
    well. While the lamp is on it takes the place of "stream in use"; a
    fault, privacy and "identify" still show.
    """

    _attr_translation_key = "lamp"
    _attr_color_mode = ColorMode.RGB
    _attr_supported_color_modes = {ColorMode.RGB}

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the lamp."""
        super().__init__(coordinator, "lamp")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.light

    @property
    def brightness(self) -> int | None:
        """Return the brightness: the largest of the stored colour's numbers."""
        colour = self.coordinator.data.light_colour
        return None if colour is None else max(colour)

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """Return the stored colour at full brightness."""
        colour = self.coordinator.data.light_colour
        if colour is None:
            return None
        brightest = max(colour)
        if not brightest:
            return WHITE
        return (
            round(colour[0] * COLOUR_MAX / brightest),
            round(colour[1] * COLOUR_MAX / brightest),
            round(colour[2] * COLOUR_MAX / brightest),
        )

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the lamp on, in another colour or brightness when asked."""
        rgb = kwargs.get(ATTR_RGB_COLOR) or self.rgb_color or WHITE
        # A lamp that was stored black comes on at full brightness.
        brightness = kwargs.get(ATTR_BRIGHTNESS) or self.brightness or COLOUR_MAX
        colour = (
            round(rgb[0] * brightness / COLOUR_MAX),
            round(rgb[1] * brightness / COLOUR_MAX),
            round(rgb[2] * brightness / COLOUR_MAX),
        )
        client = self.coordinator.client

        async def _switch_on() -> None:
            if colour != self.coordinator.data.light_colour:
                await client.set_light_colour(colour)
            await client.set_light(True)

        await self.coordinator.async_write(_switch_on())

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the lamp off; the camera keeps the colour."""
        await self.coordinator.async_write(self.coordinator.client.set_light(False))
