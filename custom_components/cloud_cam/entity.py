"""Base entity for the Cloud Cam integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import (
    CONNECTION_NETWORK_MAC,
    DeviceInfo,
    format_mac,
)
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, ETHERNET_MAC_FIRST_OCTET_XOR, MANUFACTURER, MODEL
from .coordinator import CloudCamCoordinator, CloudCamMotionCoordinator

# Hex digits of one MAC octet.
_OCTET_DIGITS = 2


def _network_macs(camera_id: str) -> set[str]:
    """Return the camera's Wi-Fi and Ethernet MAC, both derived from its id."""
    first_octet = int(camera_id[:_OCTET_DIGITS], 16) ^ ETHERNET_MAC_FIRST_OCTET_XOR
    ethernet_id = f"{first_octet:02x}{camera_id[_OCTET_DIGITS:]}"
    return {format_mac(camera_id), format_mac(ethernet_id)}


def _device_info(coordinator: CloudCamCoordinator) -> DeviceInfo:
    """Return the device a camera's entities belong to."""
    info = coordinator.info
    return DeviceInfo(
        identifiers={(DOMAIN, info.id)},
        connections={(CONNECTION_NETWORK_MAC, mac) for mac in _network_macs(info.id)},
        manufacturer=MANUFACTURER,
        model=MODEL,
        model_id=info.model,
        name=coordinator.config_entry.title,
        sw_version=info.firmware,
    )


class CloudCamEntity(CoordinatorEntity[CloudCamCoordinator]):
    """An entity of one camera."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CloudCamCoordinator, key: str) -> None:
        """Set the unique id and the device this entity belongs to."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.info.id}_{key}"
        self._attr_device_info = _device_info(coordinator)


class CloudCamMotionEntity(CoordinatorEntity[CloudCamMotionCoordinator]):
    """An entity of one camera that follows its motion state."""

    _attr_has_entity_name = True

    def __init__(
        self,
        camera: CloudCamCoordinator,
        coordinator: CloudCamMotionCoordinator,
        key: str,
    ) -> None:
        """Set the unique id and the device this entity belongs to."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{camera.info.id}_{key}"
        self._attr_device_info = _device_info(camera)
