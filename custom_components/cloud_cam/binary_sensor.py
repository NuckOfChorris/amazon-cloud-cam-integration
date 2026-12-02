"""Binary sensor platform for the Cloud Cam integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import HEALTH_DOWN, SOUND_KINDS
from .const import (
    API_WITH_PICTURE,
    API_WITH_SOUNDS,
    API_WITH_STATUS_LIGHT,
    CONF_PROBLEM_TEMPERATURE,
    CONF_PROBLEM_TMP_USED,
    DEFAULT_PROBLEM_TEMPERATURE,
    DEFAULT_PROBLEM_TMP_USED,
)
from .coordinator import (
    CloudCamConfigEntry,
    CloudCamCoordinator,
    CloudCamMotionCoordinator,
)
from .entity import CloudCamEntity, CloudCamMotionEntity

ATTR_VIEWERS = "viewers"
ATTR_COUNT = "count"
ATTR_REASONS = "reasons"
# What the "Problem" sensor names as its reasons.
REASON_PICTURE = "no_picture"
REASON_NETWORK = "no_network_address"
REASON_STORAGE = "storage_not_answering"
REASON_RESTARTS = "restarted_itself"
REASON_TEMPERATURE = "hot"
REASON_TMP = "ram_disk_full"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the "stream in use" sensor, if the camera's firmware reports it."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_STATUS_LIGHT:
        async_add_entities([CloudCamStreamInUse(coordinator)])
    if coordinator.motion is not None:
        async_add_entities([CloudCamMotionSensor(coordinator, coordinator.motion)])
    if coordinator.info.api >= API_WITH_PICTURE:
        async_add_entities([CloudCamNight(coordinator)])
    if coordinator.info.api >= API_WITH_SOUNDS:
        async_add_entities([CloudCamProblem(coordinator)])
        if coordinator.motion is not None:
            async_add_entities(
                CloudCamSoundSensor(coordinator, coordinator.motion, kind)
                for kind in SOUND_KINDS
            )


class CloudCamProblem(CloudCamEntity, BinarySensorEntity):
    """On when the camera says, or shows, that something is not well.

    The reasons are in the attribute: no picture although privacy is off, no
    network address, the camera having restarted itself to recover, its
    board hotter or its RAM disk fuller than the limits in the options.
    Unknown while the camera's health cannot be read.
    """

    _attr_translation_key = "problem"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "problem")

    def _reasons(self) -> list[str] | None:
        """Return what is not well; None when the camera's health is not known."""
        health = self.coordinator.health
        if health is None:
            return None
        options = self.coordinator.config_entry.options
        reasons = []
        if health.picture == HEALTH_DOWN:
            reasons.append(REASON_PICTURE)
        if health.network == HEALTH_DOWN:
            reasons.append(REASON_NETWORK)
        if health.storage == HEALTH_DOWN:
            reasons.append(REASON_STORAGE)
        if health.restarts_in_a_row:
            reasons.append(REASON_RESTARTS)
        if health.temperature is not None and health.temperature >= options.get(
            CONF_PROBLEM_TEMPERATURE, DEFAULT_PROBLEM_TEMPERATURE
        ):
            reasons.append(REASON_TEMPERATURE)
        if health.tmp_used is not None and health.tmp_used >= options.get(
            CONF_PROBLEM_TMP_USED, DEFAULT_PROBLEM_TMP_USED
        ):
            reasons.append(REASON_TMP)
        return reasons

    @property
    def is_on(self) -> bool | None:
        """Return whether there is a reason."""
        reasons = self._reasons()
        return None if reasons is None else bool(reasons)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the reasons, and the last thing the camera did about it."""
        health = self.coordinator.health
        return {
            ATTR_REASONS: self._reasons() or [],
            "last_action": None if health is None else health.watchdog_last,
        }


class CloudCamSoundSensor(CloudCamMotionEntity, BinarySensorEntity):
    """On while the camera hears one kind of sound.

    The camera decides; it holds a sound for ten seconds after its end.
    Unknown while the camera does not listen for this kind ("Listen for
    ..." is off) or its detector is not running.
    """

    _attr_device_class = BinarySensorDeviceClass.SOUND

    def __init__(
        self,
        camera: CloudCamCoordinator,
        coordinator: CloudCamMotionCoordinator,
        kind: str,
    ) -> None:
        """Set up the sensor."""
        super().__init__(camera, coordinator, f"heard_{kind}")
        self._attr_translation_key = f"heard_{kind}"
        self._kind = kind

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera reports this sound."""
        sounds = self.coordinator.data.sounds
        if sounds is None or self._kind not in sounds:
            return None
        return sounds[self._kind].heard

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return how often the sound has begun since the stream started."""
        sounds = self.coordinator.data.sounds
        if sounds is None or self._kind not in sounds:
            return {ATTR_COUNT: None}
        return {ATTR_COUNT: sounds[self._kind].count}


class CloudCamNight(CloudCamEntity, BinarySensorEntity):
    """On while the picture is in night vision (black and white, infrared).

    What the camera is doing now, whether it chose so itself or was told to
    by "Night vision". Unknown while there is no picture.
    """

    _attr_translation_key = "night"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "night")

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera says it is in night vision."""
        return self.coordinator.data.night


class CloudCamMotionSensor(CloudCamMotionEntity, BinarySensorEntity):
    """On while something moves in the camera's picture.

    The camera decides; it holds "motion" for ten seconds after the last
    movement. Unknown while the camera's detector is not running.
    """

    _attr_translation_key = "motion"
    _attr_device_class = BinarySensorDeviceClass.MOTION

    def __init__(
        self, camera: CloudCamCoordinator, coordinator: CloudCamMotionCoordinator
    ) -> None:
        """Set up the sensor."""
        super().__init__(camera, coordinator, "motion")

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera reports motion."""
        return self.coordinator.data.motion


class CloudCamStreamInUse(CloudCamEntity, BinarySensorEntity):
    """On while at least one client is taking the camera's stream.

    Home Assistant itself is such a client whenever the picture is open
    somewhere, and for a short while after.
    """

    _attr_translation_key = "stream_in_use"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "stream_in_use")

    @property
    def is_on(self) -> bool | None:
        """Return whether the camera reports a viewer."""
        viewers = self.coordinator.data.viewers
        return None if viewers is None else viewers > 0

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return how many clients are taking the stream."""
        return {ATTR_VIEWERS: self.coordinator.data.viewers}
