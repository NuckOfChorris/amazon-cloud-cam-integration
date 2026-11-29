"""Camera platform for the Cloud Cam integration."""

from __future__ import annotations

from homeassistant.components.camera import Camera, CameraEntityFeature
from homeassistant.components.stream import CONF_RTSP_TRANSPORT
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import rtsp_url
from .const import CONF_RTSP_PORT
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity

# The camera serves RTSP over TCP only.
RTSP_TRANSPORT = "tcp"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the camera."""
    async_add_entities([CloudCamCamera(entry.runtime_data)])


class CloudCamCamera(CloudCamEntity, Camera):
    """The camera's stream (H.264 picture, Opus sound)."""

    _attr_name = None
    _attr_supported_features = CameraEntityFeature.STREAM

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the camera and its stream options."""
        super().__init__(coordinator, "camera")
        Camera.__init__(self)
        self.stream_options[CONF_RTSP_TRANSPORT] = RTSP_TRANSPORT

    @property
    def use_stream_for_stills(self) -> bool:
        """Take still pictures from the stream."""
        return True

    async def stream_source(self) -> str:
        """Return the stream's URL, login included."""
        data = self.coordinator.config_entry.data
        return rtsp_url(
            data[CONF_HOST],
            data[CONF_RTSP_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
        )
