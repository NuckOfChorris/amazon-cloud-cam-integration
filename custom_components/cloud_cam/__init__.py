"""The Cloud Cam integration: an Amazon Cloud Cam running local firmware."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_RTSP_PORT
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.UPDATE,
]


async def async_setup_entry(hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
    """Set up a camera: read its values, never send any."""
    coordinator = CloudCamCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    if entry.data.get(CONF_RTSP_PORT) != coordinator.info.rtsp_port:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_RTSP_PORT: coordinator.info.rtsp_port}
        )

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
    """Unload a camera."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
