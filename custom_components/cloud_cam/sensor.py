"""Sensor platform for the Cloud Cam integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    LIGHT_LUX,
    PERCENTAGE,
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfInformation,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .const import (
    API_WITH_ARCHIVE,
    API_WITH_CLIPS,
    API_WITH_PICTURE,
    API_WITH_SOUNDS,
    API_WITH_WIFI,
)
from .coordinator import (
    CloudCamConfigEntry,
    CloudCamCoordinator,
    CloudCamMotionCoordinator,
)
from .entity import CloudCamEntity, CloudCamMotionEntity

# The camera's start is worked out from its running time at each read, which
# moves it by a second now and then. Only a start that differs by more than
# this many seconds from the one shown is another start.
RESTART_TOLERANCE = 60


def _wifi_network(coordinator: CloudCamCoordinator) -> str | None:
    """Return the name of the Wi-Fi network the camera is connected to."""
    wifi = coordinator.wifi
    if wifi is None or wifi.current is None or wifi.current >= len(wifi.networks):
        return None
    return wifi.networks[wifi.current]


@dataclass(frozen=True, kw_only=True)
class CloudCamSensorEntityDescription(SensorEntityDescription):
    """A reading of the camera: where it is found, and from which firmware on."""

    value_fn: Callable[[CloudCamCoordinator], StateType]
    min_api: int
    # Readings that only some firmware or some hardware gives: the sensor is
    # made when this says the camera has it.
    exists_fn: Callable[[CloudCamCoordinator], bool] = lambda coordinator: True


# The camera counts its recording space in megabytes of 1024 x 1024 bytes.
BYTES_PER_MEGABYTE = 1024 * 1024

SENSORS: tuple[CloudCamSensorEntityDescription, ...] = (
    CloudCamSensorEntityDescription(
        key="recording_used",
        translation_key="recording_used",
        state_class=SensorStateClass.MEASUREMENT,
        # The unit of "Recording space", counted as the camera counts it,
        # so that the two can be read side by side.
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=1,
        value_fn=lambda coordinator: (
            None
            if coordinator.recording is None
            else round(coordinator.recording.used / BYTES_PER_MEGABYTE, 1)
        ),
        min_api=API_WITH_CLIPS,
    ),
    CloudCamSensorEntityDescription(
        key="clips",
        translation_key="clips",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda coordinator: (
            None if coordinator.recording is None else coordinator.recording.clips
        ),
        min_api=API_WITH_CLIPS,
    ),
    CloudCamSensorEntityDescription(
        key="archive_used",
        translation_key="archive_used",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=1,
        value_fn=lambda coordinator: (
            None
            if coordinator.archive is None or coordinator.archive.used is None
            else round(coordinator.archive.used / BYTES_PER_MEGABYTE, 1)
        ),
        min_api=API_WITH_ARCHIVE,
    ),
    CloudCamSensorEntityDescription(
        key="archive_clips",
        translation_key="archive_clips",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda coordinator: (
            None if coordinator.archive is None else coordinator.archive.count
        ),
        min_api=API_WITH_ARCHIVE,
    ),
    CloudCamSensorEntityDescription(
        key="light_level",
        device_class=SensorDeviceClass.ILLUMINANCE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=LIGHT_LUX,
        value_fn=lambda coordinator: coordinator.data.light_level,
        min_api=API_WITH_PICTURE,
    ),
    CloudCamSensorEntityDescription(
        key="temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.temperature
        ),
        min_api=API_WITH_PICTURE,
    ),
    CloudCamSensorEntityDescription(
        key="memory_free",
        translation_key="memory_free",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.KILOBYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.memory_free
        ),
        min_api=API_WITH_PICTURE,
    ),
    CloudCamSensorEntityDescription(
        key="tmp_used",
        translation_key="tmp_used",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.tmp_used
        ),
        min_api=API_WITH_PICTURE,
    ),
    CloudCamSensorEntityDescription(
        key="storage_written",
        translation_key="storage_written",
        device_class=SensorDeviceClass.DATA_SIZE,
        # since the camera's start: Home Assistant's statistics add the
        # starts up, which is the point (how hard the firmware is on the chip)
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.KILOBYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=1,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.storage_written
        ),
        min_api=API_WITH_PICTURE,
        exists_fn=lambda coordinator: (
            coordinator.health is not None
            and coordinator.health.storage_written is not None
        ),
    ),
    CloudCamSensorEntityDescription(
        key="storage_free",
        translation_key="storage_free",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfInformation.KILOBYTES,
        suggested_unit_of_measurement=UnitOfInformation.MEGABYTES,
        suggested_display_precision=0,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.storage_free
        ),
        min_api=API_WITH_PICTURE,
        exists_fn=lambda coordinator: (
            coordinator.health is not None
            and coordinator.health.storage_free is not None
        ),
    ),
    CloudCamSensorEntityDescription(
        key="storage_life_used",
        translation_key="storage_life_used",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.storage_life_used
        ),
        min_api=API_WITH_PICTURE,
        exists_fn=lambda coordinator: (
            coordinator.health is not None
            and coordinator.health.storage_life_used is not None
        ),
    ),
    CloudCamSensorEntityDescription(
        key="stream_starts",
        translation_key="stream_starts",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.stream_starts
        ),
        min_api=API_WITH_SOUNDS,
    ),
    CloudCamSensorEntityDescription(
        key="firmware_slot",
        translation_key="firmware_slot",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.slot
        ),
        min_api=API_WITH_SOUNDS,
    ),
    CloudCamSensorEntityDescription(
        key="watchdog_last",
        translation_key="watchdog_last",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda coordinator: (
            None if coordinator.health is None else coordinator.health.watchdog_last
        ),
        min_api=API_WITH_SOUNDS,
    ),
    CloudCamSensorEntityDescription(
        key="wifi_signal",
        device_class=SensorDeviceClass.SIGNAL_STRENGTH,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda coordinator: (
            None if coordinator.wifi is None else coordinator.wifi.signal
        ),
        min_api=API_WITH_WIFI,
    ),
    CloudCamSensorEntityDescription(
        key="wifi_network",
        translation_key="wifi_network",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_wifi_network,
        min_api=API_WITH_WIFI,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the readings that the camera's firmware reports."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        CloudCamSensor(coordinator, description)
        for description in SENSORS
        if coordinator.info.api >= description.min_api
        and description.exists_fn(coordinator)
    ]
    if coordinator.info.api >= API_WITH_PICTURE:
        entities.append(CloudCamLastRestart(coordinator))
    if coordinator.motion is not None:
        entities.append(CloudCamMotionLevel(coordinator, coordinator.motion))
    async_add_entities(entities)


class CloudCamSensor(CloudCamEntity, SensorEntity):
    """A reading of the camera, shown as the camera reports it."""

    entity_description: CloudCamSensorEntityDescription

    def __init__(
        self,
        coordinator: CloudCamCoordinator,
        description: CloudCamSensorEntityDescription,
    ) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> StateType:
        """Return the camera's reading."""
        return self.entity_description.value_fn(self.coordinator)


class CloudCamLastRestart(CloudCamEntity, SensorEntity):
    """When the camera last started, from how long it says it has been running."""

    _attr_translation_key = "last_restart"
    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "last_restart")
        self._started: datetime | None = None

    @property
    def native_value(self) -> datetime | None:
        """Return the camera's start, steady between two restarts."""
        health = self.coordinator.health
        if health is None:
            return self._started
        started = dt_util.utcnow().replace(microsecond=0) - timedelta(
            seconds=health.uptime
        )
        if (
            self._started is None
            or abs((started - self._started).total_seconds()) > RESTART_TOLERANCE
        ):
            self._started = started
        return self._started


class CloudCamMotionLevel(CloudCamMotionEntity, SensorEntity):
    """How much moves in the picture, as the camera's detector measures it.

    0 when nothing moves, to about 250; the highest value of the last two
    seconds. For choosing a motion sensitivity, and for automations that
    want more than "motion or not".
    """

    _attr_translation_key = "motion_level"
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(
        self, camera: CloudCamCoordinator, coordinator: CloudCamMotionCoordinator
    ) -> None:
        """Set up the sensor."""
        super().__init__(camera, coordinator, "motion_level")

    @property
    def native_value(self) -> int | None:
        """Return the detector's level; unknown while it is not running."""
        data = self.coordinator.data
        return None if data.motion is None else data.level
