"""Update platform for the Cloud Cam integration: the camera's firmware.

Home Assistant keeps one update file (uploaded through the integration's
options). When it names another image than the one a camera runs, and not
an older one, that camera's Firmware entity offers it, with the release's
notes when the file carries them. Installing sends the file; the camera
checks its signature, writes its spare slot, restarts into the new image on
trial and confirms it once it works. If the new image does not work the
camera returns to the old one by itself, and the install ends with an error
that says so.
"""

from __future__ import annotations

import asyncio
from time import monotonic
from typing import Any

from homeassistant.components.update import (
    UpdateDeviceClass,
    UpdateEntity,
    UpdateEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import (
    UPDATE_BUSY_STATES,
    UPDATE_RESULT_INSTALLED,
    UPDATE_RESULT_NOT_RUNNING,
    UPDATE_RESULT_TRIAL,
    UPDATE_STATE_CHECKING,
    UPDATE_STATE_FAILED,
    UPDATE_STATE_REFUSED,
    UPDATE_STATE_RESTARTING,
    UPDATE_STATE_WRITING,
    CloudCamAuthError,
    CloudCamError,
    CloudCamUpdateState,
)
from .const import (
    API_WITH_UPDATE,
    DOMAIN,
    LOGGER,
    UPDATE_FAILURES_MEAN_RESTART,
    UPDATE_POLL_INTERVAL,
    UPDATE_POLL_INTERVAL_AWAY,
    UPDATE_TIMEOUT,
)
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity
from .firmware import (
    SIGNAL_FIRMWARE_STORED,
    FirmwareFileError,
    StoredFirmware,
    describe_bytes,
    firmware_path,
    is_older,
    payload,
    read_stored,
)

# How far an install is, in per cent, for the progress bar.
PROGRESS_SENDING = 5
PROGRESS_SENT = 10
PROGRESS_CHECKING = 20
PROGRESS_WRITING = 35
PROGRESS_RESTARTING = 50
PROGRESS_TRIAL = 80
PROGRESS_BY_STATE = {
    UPDATE_STATE_CHECKING: PROGRESS_CHECKING,
    UPDATE_STATE_WRITING: PROGRESS_WRITING,
    UPDATE_STATE_RESTARTING: PROGRESS_RESTARTING,
}

ATTR_LAST_UPDATE = "last_update"
ATTR_LAST_RESULT = "last_result"

BYTES_PER_MEGABYTE = 1_000_000


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the firmware entity, if the camera's firmware takes updates."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_UPDATE:
        async_add_entities([CloudCamFirmwareUpdate(coordinator)])


class CloudCamFirmwareUpdate(CloudCamEntity, UpdateEntity):
    """The camera's firmware, and the update file kept for it."""

    _attr_translation_key = "firmware"
    _attr_device_class = UpdateDeviceClass.FIRMWARE
    _attr_supported_features = (
        UpdateEntityFeature.INSTALL
        | UpdateEntityFeature.PROGRESS
        | UpdateEntityFeature.RELEASE_NOTES
    )

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the entity."""
        super().__init__(coordinator, "firmware")
        self._stored: StoredFirmware | None = None
        self._last: CloudCamUpdateState | None = None
        self._installing = False

    async def async_added_to_hass(self) -> None:
        """Look at the kept update file, now and whenever another is stored."""
        await super().async_added_to_hass()
        await self._async_read_stored()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass, SIGNAL_FIRMWARE_STORED, self._async_firmware_stored
            )
        )
        try:
            self._last = await self.coordinator.client.get_update_state()
        except CloudCamError:
            self._last = None

    async def _async_read_stored(self) -> None:
        self._stored = await self.hass.async_add_executor_job(
            read_stored, firmware_path(self.hass)
        )

    @callback
    def _async_firmware_stored(self) -> None:
        self.hass.async_create_task(self._async_stored_changed())

    async def _async_stored_changed(self) -> None:
        await self._async_read_stored()
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """Stay available while the camera restarts into a new image."""
        return self._installing or super().available

    @property
    def installed_version(self) -> str:
        """Return the firmware the camera runs: its number, or its image's name before 1.0."""
        return self.coordinator.info.release

    @property
    def _offered(self) -> StoredFirmware | None:
        """Return the kept update file when it is something to install.

        Not when it is the image that runs, and not when it is an older one:
        the camera counts by the number in an image's name and refuses a
        lower one itself (unless its button was just pressed, and then the
        firmware project's own tool is the way).
        """
        stored = self._stored
        running = self.coordinator.info.firmware
        if stored is None or stored.name == running or is_older(stored.name, running):
            return None
        return stored

    @property
    def latest_version(self) -> str:
        """Return the kept update file's release when it is on offer, or what is running."""
        offered = self._offered
        return self.installed_version if offered is None else offered.release

    def version_is_newer(self, latest_version: str, installed_version: str) -> bool:
        """Offer whatever latest_version has let through.

        Release numbers are not compared as text here ("1.10" against
        "1.9"); what is older is decided by the images' numbers above.
        """
        return latest_version != installed_version

    async def async_release_notes(self) -> str | None:
        """Return the notes that the update file on offer carries."""
        offered = self._offered
        return None if offered is None else offered.notes

    @property
    def release_summary(self) -> str | None:
        """Say what would be installed."""
        if self._offered is None:
            return None
        megabytes = self._stored.size / BYTES_PER_MEGABYTE
        return (
            f"Update file {self._stored.release} ({megabytes:.1f} MB), uploaded in "
            "the integration's options. The camera checks its signature, "
            "restarts, and returns to the present firmware by itself if the "
            "new one does not work."
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return what became of the last update the camera installed."""
        if self._last is None or not self._last.last_name:
            return None
        return {
            ATTR_LAST_UPDATE: self._last.last_name,
            ATTR_LAST_RESULT: self._last.last_result,
        }

    @callback
    def _async_progress(self, percentage: int) -> None:
        if self._attr_update_percentage != percentage:
            self._attr_update_percentage = percentage
            self.async_write_ha_state()

    async def async_install(
        self, version: str | None, backup: bool, **kwargs: Any
    ) -> None:
        """Send the kept update file to the camera and see it through."""
        if self._installing:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="update_busy"
            )
        if self.coordinator.data.privacy:
            # The camera keeps a new image only when it has seen it work,
            # picture included, and says no itself while it has none.
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="update_privacy"
            )
        path = firmware_path(self.hass)
        await self._async_read_stored()
        if self._stored is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="update_no_file"
            )
        try:
            blob = await self.hass.async_add_executor_job(path.read_bytes)
            # what is sent is what is named: both from the same bytes, and
            # without the notes, which are not for the camera
            blob = payload(blob)
            name = describe_bytes(blob).name
        except (OSError, FirmwareFileError) as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="update_no_file"
            ) from err
        self._installing = True
        self.coordinator.installing = True
        self._attr_in_progress = True
        self._attr_update_percentage = PROGRESS_SENDING
        self.async_write_ha_state()
        try:
            await self._async_send_and_follow(name, blob)
        finally:
            self._installing = False
            self.coordinator.installing = False
            self._attr_in_progress = False
            self._attr_update_percentage = None
            self.async_write_ha_state()
        # The camera is another one now (firmware, perhaps new abilities):
        # set the entry up afresh.
        self.hass.config_entries.async_schedule_reload(
            self.coordinator.config_entry.entry_id
        )

    async def _async_send_and_follow(self, name: str, blob: bytes) -> None:
        client = self.coordinator.client
        firmware_before = self.coordinator.info.firmware
        try:
            before = await client.get_update_state()
            if before.state in UPDATE_BUSY_STATES:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="update_busy"
                )
            await client.send_update(blob)
        except CloudCamAuthError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except CloudCamError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        self._async_progress(PROGRESS_SENT)

        # What follows must not take a hiccup of the network for a restart, nor
        # what the camera remembers of an EARLIER update for the fate of this
        # one. The camera has restarted when its updater's count of files has
        # gone back (it starts at 0), when it reports another firmware, or
        # when it stopped answering after it had said "restarting".
        deadline = monotonic() + UPDATE_TIMEOUT
        max_seq = before.seq
        restarted = False
        restarting_seen = False
        failures = 0
        while monotonic() < deadline:
            await asyncio.sleep(
                UPDATE_POLL_INTERVAL_AWAY
                if restarted or restarting_seen or failures
                else UPDATE_POLL_INTERVAL
            )
            try:
                info = await client.get_info()
                state = await client.get_update_state()
            except CloudCamAuthError as err:
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="auth_failed"
                ) from err
            except CloudCamError as err:
                failures += 1
                if restarting_seen or failures >= UPDATE_FAILURES_MEAN_RESTART:
                    self._async_progress(PROGRESS_RESTARTING)
                LOGGER.debug("No answer from the camera during its update: %s", err)
                continue
            had_been_silent = failures > 0
            failures = 0
            self._last = state
            if (
                state.seq < max_seq
                or info.firmware != firmware_before
                or (restarting_seen and had_been_silent)
            ):
                restarted = True
            max_seq = max(max_seq, state.seq)
            if not restarted:
                if state.seq == before.seq:
                    continue  # our file has not been taken up yet
                if state.state in (UPDATE_STATE_REFUSED, UPDATE_STATE_FAILED):
                    raise HomeAssistantError(
                        translation_domain=DOMAIN,
                        translation_key="update_refused",
                        translation_placeholders={"detail": state.detail},
                    )
                if state.state == UPDATE_STATE_RESTARTING:
                    restarting_seen = True
                if state.state in PROGRESS_BY_STATE:
                    self._async_progress(PROGRESS_BY_STATE[state.state])
                continue
            # The camera is back from a restart.
            if state.last_name != name:
                # It restarted, and its note of the last update is not ours:
                # it never got as far as installing this one.
                raise HomeAssistantError(
                    translation_domain=DOMAIN, translation_key="update_interrupted"
                )
            if state.last_result == UPDATE_RESULT_NOT_RUNNING:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="update_went_back",
                    translation_placeholders={
                        "name": self._stored.release if self._stored else name,
                        "firmware": info.release,
                    },
                )
            if state.last_result == UPDATE_RESULT_INSTALLED and info.firmware == name:
                return
            if state.last_result == UPDATE_RESULT_TRIAL:
                self._async_progress(PROGRESS_TRIAL)
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="update_timeout"
        )
