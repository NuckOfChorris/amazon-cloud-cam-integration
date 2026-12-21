"""The Cloud Cam integration: an Amazon Cloud Cam running local firmware."""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .archive import CloudCamArchive, async_forget
from .clips import CloudCamClipThumbnailView, CloudCamClipView
from .const import API_WITH_ARCHIVE, API_WITH_MOTION, CONF_RTSP_PORT, DOMAIN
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

    if coordinator.info.api >= API_WITH_ARCHIVE:
        # Home Assistant keeps the camera's clips when the camera's own
        # setting says so: looked at after every read of the camera.
        coordinator.archive = CloudCamArchive(hass, entry, coordinator)
        await coordinator.archive.async_load()
        entry.async_on_unload(
            coordinator.async_add_listener(coordinator.archive.async_start)
        )
        coordinator.archive.async_start()

    entry.runtime_data = coordinator
    # Installed since Home Assistant started? Then say that it wants a restart.
    async_check_restart(hass)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)


async def async_unload_entry(hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
    """Unload a camera."""
    await hass.config_entries.async_unload_platforms_or_raise(entry, PLATFORMS)
    if entry.runtime_data.archive is not None:
        # The camera then records to its own storage until we are back.
        await entry.runtime_data.archive.async_leave()


async def async_remove_entry(hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
    """Forget what was remembered of a camera that is removed; its kept clips stay."""
    await async_forget(hass, entry.entry_id)
