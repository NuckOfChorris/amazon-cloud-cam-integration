"""Constants for the Cloud Cam integration."""

from __future__ import annotations

import logging
from typing import Final

DOMAIN: Final = "cloud_cam"
LOGGER: Final = logging.getLogger(__package__)

MANUFACTURER: Final = "Amazon"
MODEL: Final = "Cloud Cam (PB04JL)"

CONF_RTSP_PORT: Final = "rtsp_port"

# From this version of the camera's control service on, /status reports the
# viewers and the status light, and /status-light and /identify exist.
API_WITH_STATUS_LIGHT: Final = 2

DEFAULT_PORT: Final = 8555

# Seconds between two reads of the camera's status.
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300

# The camera's id is its Wi-Fi MAC; the Ethernet MAC differs in this one bit
# of the first octet.
ETHERNET_MAC_FIRST_OCTET_XOR: Final = 0x02
