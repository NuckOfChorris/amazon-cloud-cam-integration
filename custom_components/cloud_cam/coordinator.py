"""Data update coordinator for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import timedelta
from time import time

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

from .archive import CloudCamArchive
from .api import (
    CloudCamAuthError,
    CloudCamClient,
    CloudCamError,
    CloudCamHealth,
    CloudCamInfo,
    CloudCamMotion,
    CloudCamRecording,
    CloudCamStatus,
    CloudCamWifi,
)
from .const import (
    API_WITH_CLIPS,
    API_WITH_PICTURE,
    API_WITH_WIFI,
    CLOCK_TOLERANCE,
    CONF_MOTION_INTERVAL,
    CONF_SET_CLOCK,
    DEFAULT_MOTION_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_SET_CLOCK,
    DOMAIN,
    INFO_REFRESH_READS,
    LOGGER,
)

type CloudCamConfigEntry = ConfigEntry[CloudCamCoordinator]


class CloudCamMotionCoordinator(DataUpdateCoordinator[CloudCamMotion]):
    """Ask the camera every few seconds whether something moves.

    A read of its own, much more often than the camera's other values: the
    answer is small, and motion is the one thing that must not arrive late.
    """

    def __init__(
        self, hass: HomeAssistant, entry: CloudCamConfigEntry, client: CloudCamClient
    ) -> None:
        """Set up the polling interval."""
        self.client = client
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title} motion",
            update_interval=timedelta(
                seconds=entry.options.get(CONF_MOTION_INTERVAL, DEFAULT_MOTION_INTERVAL)
            ),
        )

    async def _async_update_data(self) -> CloudCamMotion:
        """Read the camera's motion state."""
        try:
            return await self.client.get_motion()
        except CloudCamError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="cannot_reach",
                translation_placeholders={"error": str(err)},
            ) from err


class CloudCamCoordinator(DataUpdateCoordinator[CloudCamStatus]):
    """Read the camera's values; write only when asked to."""

    config_entry: CloudCamConfigEntry
    info: CloudCamInfo
    # Set at set-up when the camera's firmware reports motion.
    motion: CloudCamMotionCoordinator | None = None
    # Set by the firmware entity while it sees an update through: the camera
    # changing under us is then its business.
    installing: bool = False
    # How the camera itself is, and its Wi-Fi: read with its values when its
    # firmware reports them. None when it does not, or when that read failed.
    health: CloudCamHealth | None = None
    wifi: CloudCamWifi | None = None
    # How much it has recorded, from firmware that records.
    recording: CloudCamRecording | None = None
    # Its clips kept in Home Assistant: set at set-up when the camera's
    # firmware can record for a collector.
    archive: CloudCamArchive | None = None
    _reads_since_info: int = 0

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
        self._reads_since_info += 1
        if not self.installing and (
            not self.last_update_success
            or self._reads_since_info >= INFO_REFRESH_READS
        ):
            await self._async_look_for_new_firmware()
        status = await self._async_read(self.client.get_status())
        await self._async_read_health()
        return status

    async def _async_read_health(self) -> None:
        """Read the camera's health and Wi-Fi; set its clock when it is out.

        None of this may fail the read of the camera's values: a camera that
        answers /status is there.
        """
        self.health = self.wifi = self.recording = None
        if self.info.api >= API_WITH_CLIPS:
            try:
                self.recording = await self.client.get_recording()
            except CloudCamError as err:
                LOGGER.debug("The camera's clips could not be counted: %s", err)
        if self.info.api >= API_WITH_WIFI:
            try:
                self.wifi = await self.client.get_wifi()
            except CloudCamError as err:
                LOGGER.debug("The camera's Wi-Fi state could not be read: %s", err)
        if self.info.api < API_WITH_PICTURE:
            return
        try:
            self.health = await self.client.get_health()
            now = int(time())
            if (
                self.config_entry.options.get(CONF_SET_CLOCK, DEFAULT_SET_CLOCK)
                and self.health.clock_settable
                and abs(self.health.time - now) > CLOCK_TOLERANCE
            ):
                await self.client.set_time(now)
                LOGGER.debug(
                    "%s: clock set (it was %d s out)",
                    self.config_entry.title,
                    self.health.time - now,
                )
        except CloudCamError as err:
            LOGGER.debug("The camera's health could not be read: %s", err)

    async def _async_look_for_new_firmware(self) -> None:
        """Read what the camera is again; set the entry up afresh if it changed.

        The camera may have been given other firmware while we were not
        looking: its entities and abilities are then no longer what we set up.
        """
        info = await self._async_read(self.client.get_info())
        self._reads_since_info = 0
        if info.id != self.config_entry.unique_id:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="wrong_device"
            )
        if (info.firmware, info.api) != (self.info.firmware, self.info.api):
            LOGGER.info(
                "%s now runs %s (was %s): setting it up again",
                self.config_entry.title,
                info.firmware,
                self.info.firmware,
            )
            self.info = info
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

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
