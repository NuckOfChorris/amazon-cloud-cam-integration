"""Diagnostics for the Cloud Cam integration."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant

from .coordinator import CloudCamConfigEntry

# "id" and "name" carry the camera's MAC address.
TO_REDACT = {CONF_HOST, CONF_PASSWORD, CONF_USERNAME, "id", "name"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: CloudCamConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a camera."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "info": async_redact_data(asdict(coordinator.info), TO_REDACT),
        "status": asdict(coordinator.data),
        "health": None if coordinator.health is None else asdict(coordinator.health),
        "recording": (
            None if coordinator.recording is None else asdict(coordinator.recording)
        ),
    }
