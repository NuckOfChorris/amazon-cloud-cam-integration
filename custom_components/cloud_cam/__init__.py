"""The Cloud Cam integration: an Amazon Cloud Cam running local firmware."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .clips import CloudCamClipThumbnailView, CloudCamClipView
from .const import API_WITH_MOTION, CONF_RTSP_PORT, DOMAIN
from .coordinator import (
    CloudCamConfigEntry,
    CloudCamCoordinator,
    CloudCamMotionCoordinator,
)
from .restart import async_check_restart
from .zones import async_setup_zones_editor

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CAMERA,
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SIREN,
    Platform.SWITCH,
    Platform.UPDATE,
]


CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all cameras share: their clips, the clips' pictures, the zones page."""
    hass.http.register_view(CloudCamClipView())
    hass.http.register_view(CloudCamClipThumbnailView())
    await async_setup_zones_editor(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
    """Set up a camera: read its values, never send any."""
    coordinator = CloudCamCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()

    if entry.data.get(CONF_RTSP_PORT) != coordinator.info.rtsp_port:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_RTSP_PORT: coordinator.info.rtsp_port}
        )

    if coordinator.info.api >= API_WITH_MOTION:
        coordinator.motion = CloudCamMotionCoordinator(hass, entry, coordinator.client)
        # Not the "first refresh" that fails the set-up: a camera whose
        # detector is not answering yet is still a camera.
        await coordinator.motion.async_refresh()

    entry.runtime_data = coordinator
    # Installed since Home Assistant started? Then say that it wants a restart.
    async_check_restart(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
    """Unload a camera."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
