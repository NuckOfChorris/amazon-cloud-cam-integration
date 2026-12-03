"""The motion zones editor: a page on which the zones are drawn on the picture.

A camera ignores motion in up to a few rectangles of its picture. Typing
them as numbers is clumsy, so the integration brings a page of its own:
it shows the camera's picture, the zones are drawn and moved on it with the
mouse or a finger, and they are stored on the camera from there.

The page is a panel that is in no menu (`/cloud-cam-zones/<entry id>`): the
Motion zones dialog links to it. It talks to the integration through the
WebSocket commands below, which administrators alone may use.
"""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Final

import probatio

from homeassistant.components import websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration

from .api import CloudCamError, Zone, format_zone, parse_zone
from .const import API_WITH_ZONES, DOMAIN
from .coordinator import CloudCamCoordinator
from .picture import async_jpeg

# Where the page is found in Home Assistant, and the element that draws it.
PANEL_URL_PATH: Final = "cloud-cam-zones"
PANEL_ELEMENT: Final = "cloud-cam-zones-panel"
# Where the page's script is served from, and its file.
STATIC_URL: Final = "/cloud_cam_static"
STATIC_DIR: Final = "frontend"
PANEL_FILE: Final = "cloud-cam-zones.js"
# Pixels: how wide the picture is made for the page.
PICTURE_WIDTH: Final = 1280
PICTURE_MIME_TYPE: Final = "image/jpeg"

WS_CAMERAS: Final = "cloud_cam/zones/cameras"
WS_GET: Final = "cloud_cam/zones/get"
WS_PICTURE: Final = "cloud_cam/zones/picture"
WS_SET: Final = "cloud_cam/zones/set"
ERR_NO_PICTURE: Final = "no_picture"
ERR_CAMERA: Final = "camera_failed"


def zones_editor_path(entry_id: str) -> str:
    """Return the address of a camera's zones page inside Home Assistant."""
    return f"/{PANEL_URL_PATH}/{entry_id}"


def zones_from_lists(value: Any, most: int) -> tuple[Zone, ...]:
    """Return the zones the page sent: lists of left, top, width, height in per cent.

    Raises ValueError for anything but whole numbers that describe
    rectangles inside the picture, and for more zones than the camera takes.
    """
    if not isinstance(value, list) or len(value) > most:
        raise ValueError("too many zones, or no list")
    zones = []
    for zone in value:
        if not isinstance(zone, list) or not all(type(part) is int for part in zone):
            raise ValueError("a zone is four whole numbers")
        # The rules for a typed zone are the rules for a drawn one.
        zones.append(parse_zone(format_zone(tuple(zone))))
    return tuple(zones)


def _coordinator(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> CloudCamCoordinator | None:
    """Return the camera a command names; None, with the error sent, if there is none."""
    entry = hass.config_entries.async_get_entry(msg["entry_id"])
    if (
        entry is None
        or entry.domain != DOMAIN
        or entry.state is not ConfigEntryState.LOADED
    ):
        connection.send_error(
            msg["id"], websocket_api.ERR_NOT_FOUND, "No such camera is set up"
        )
        return None
    if entry.runtime_data.info.api < API_WITH_ZONES:
        connection.send_error(
            msg["id"],
            websocket_api.ERR_NOT_SUPPORTED,
            "This camera's firmware has no motion zones",
        )
        return None
    return entry.runtime_data


@websocket_api.websocket_command({probatio.Required("type"): WS_CAMERAS})
@websocket_api.require_admin
@callback
def ws_cameras(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """List the cameras that are set up, and whether each has motion zones."""
    connection.send_result(
        msg["id"],
        [
            {
                "entry_id": entry.entry_id,
                "title": entry.title,
                "zones": entry.runtime_data.info.api >= API_WITH_ZONES,
            }
            for entry in hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
        ],
    )


@websocket_api.websocket_command(
    {probatio.Required("type"): WS_GET, probatio.Required("entry_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Read a camera's zones from the camera, and what the page shows beside them."""
    if (coordinator := _coordinator(hass, connection, msg)) is None:
        return
    try:
        status = await coordinator.client.get_status()
    except CloudCamError as err:
        connection.send_error(msg["id"], ERR_CAMERA, str(err))
        return
    registry = er.async_get(hass)
    camera_id = coordinator.info.id
    connection.send_result(
        msg["id"],
        {
            "title": coordinator.config_entry.title,
            "zones": [list(zone) for zone in status.motion_zones or ()],
            "max": status.motion_zones_max or 0,
            "privacy": bool(status.privacy),
            # For showing on the page what the detector sees right now.
            "motion_entity_id": registry.async_get_entity_id(
                "binary_sensor", DOMAIN, f"{camera_id}_motion"
            ),
            "motion_level_entity_id": registry.async_get_entity_id(
                "sensor", DOMAIN, f"{camera_id}_motion_level"
            ),
        },
    )


@websocket_api.websocket_command(
    {probatio.Required("type"): WS_PICTURE, probatio.Required("entry_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_picture(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Hand out the camera's picture as it is now, for drawing on."""
    if (coordinator := _coordinator(hass, connection, msg)) is None:
        return
    try:
        frame = await coordinator.client.get_snapshot()
    except CloudCamError as err:
        connection.send_error(msg["id"], ERR_NO_PICTURE, str(err))
        return
    jpeg = await async_jpeg(hass, frame, PICTURE_WIDTH, None)
    if jpeg is None:
        connection.send_error(
            msg["id"], ERR_NO_PICTURE, "The camera's picture could not be read"
        )
        return
    connection.send_result(
        msg["id"],
        {"content_type": PICTURE_MIME_TYPE, "data": base64.b64encode(jpeg).decode()},
    )


@websocket_api.websocket_command(
    {
        probatio.Required("type"): WS_SET,
        probatio.Required("entry_id"): str,
        probatio.Required("zones"): list,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_set(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Store the zones on the camera and answer with what the camera then has."""
    if (coordinator := _coordinator(hass, connection, msg)) is None:
        return
    try:
        status = await coordinator.client.get_status()
        zones = zones_from_lists(msg["zones"], status.motion_zones_max or 0)
        await coordinator.client.set_motion_zones(zones)
        status = await coordinator.client.get_status()
    except ValueError as err:
        connection.send_error(msg["id"], websocket_api.ERR_INVALID_FORMAT, str(err))
        return
    except CloudCamError as err:
        connection.send_error(msg["id"], ERR_CAMERA, str(err))
        return
    await coordinator.async_request_refresh()
    connection.send_result(
        msg["id"], {"zones": [list(zone) for zone in status.motion_zones or ()]}
    )


async def async_setup_zones_editor(hass: HomeAssistant) -> None:
    """Make the zones page and its commands known to Home Assistant."""
    # Imported here: it brings the whole frontend with it, which nothing
    # else in this module needs (its tests least of all).
    from homeassistant.components import panel_custom  # noqa: PLC0415

    for command in (ws_cameras, ws_get, ws_picture, ws_set):
        websocket_api.async_register_command(hass, command)
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(
                STATIC_URL, str(Path(__file__).parent / STATIC_DIR), cache_headers=False
            )
        ]
    )
    integration = await async_get_integration(hass, DOMAIN)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_URL_PATH,
        webcomponent_name=PANEL_ELEMENT,
        # A new version of the integration is a new address: no browser
        # goes on with the script of the version before.
        module_url=f"{STATIC_URL}/{PANEL_FILE}?v={integration.version}",
        require_admin=True,
    )
