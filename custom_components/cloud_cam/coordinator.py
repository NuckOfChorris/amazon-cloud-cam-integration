"""Data update coordinator for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    CONF_HOST,
    CONF_PASSWORD,
    CONF_PORT,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.httpx_client import get_async_client
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    CloudCamAuthError,
    CloudCamClient,
    CloudCamError,
    CloudCamInfo,
    CloudCamStatus,
)
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, LOGGER

type CloudCamConfigEntry = ConfigEntry[CloudCamCoordinator]


class CloudCamCoordinator(DataUpdateCoordinator[CloudCamStatus]):
    """Read the camera's values; write only when asked to."""

    config_entry: CloudCamConfigEntry
    info: CloudCamInfo

    def __init__(self, hass: HomeAssistant, entry: CloudCamConfigEntry) -> None:
        """Set up the client and the polling interval."""
        self.client = CloudCamClient(
            get_async_client(hass),
            entry.data[CONF_HOST],
            entry.data[CONF_PORT],
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
        )
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )

    async def _async_read[_T](self, request: Awaitable[_T]) -> _T:
        """Read from the camera, turning its errors into coordinator errors."""
        try:
            return await request
        except CloudCamAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except CloudCamError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_reach",
                translation_placeholders={"error": str(err)},
            ) from err

    async def _async_setup(self) -> None:
        """Read what the camera is; runs each time the entry is set up."""
        info = await self._async_read(self.client.get_info())
        if info.id != self.config_entry.unique_id:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="wrong_device"
            )
        self.info = info

    async def _async_update_data(self) -> CloudCamStatus:
        """Read the camera's current values."""
        return await self._async_read(self.client.get_status())

    async def async_write(self, request: Awaitable[None]) -> None:
        """Send one change to the camera, then read back the camera's own values."""
        try:
            await request
        except CloudCamAuthError as err:
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except CloudCamError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        # Not async_request_refresh: that one waits out a cooldown, and the
        # entities would show the old value in the meantime.
        await self.async_refresh()
