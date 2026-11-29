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
# From this version on, /status reports the infrared setting, and /ir-fixed
# and /ir-level exist.
API_WITH_INFRARED: Final = 4

# Claiming: Home Assistant gives an unclaimed camera a login of its own making.
CLAIM_USERNAME: Final = "hass"
# Bytes of randomness in the password (it comes out about 43 characters long).
CLAIM_PASSWORD_BYTES: Final = 32
# Seconds the camera gets to start its services again with the new login.
CLAIM_SETTLE_TIMEOUT: Final = 40
CLAIM_SETTLE_INTERVAL: Final = 1.0

DEFAULT_PORT: Final = 8555

# Seconds between two reads of the camera's status.
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300

# The camera's id is its Wi-Fi MAC; the Ethernet MAC differs in this one bit
# of the first octet.
ETHERNET_MAC_FIRST_OCTET_XOR: Final = 0x02
