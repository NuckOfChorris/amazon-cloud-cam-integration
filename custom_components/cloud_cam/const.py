"""Constants for the Cloud Cam integration."""

from __future__ import annotations

import logging
from typing import Final

DOMAIN: Final = "cloud_cam"

# The service a camera announces itself with; the same text is in manifest.json.
ZEROCONF_TYPE: Final = "_cloudcam._tcp.local."
# The repair that asks for a restart of Home Assistant after a first install.
ISSUE_RESTART_REQUIRED: Final = "restart_required"
LOGGER: Final = logging.getLogger(__package__)

MANUFACTURER: Final = "Amazon"
MODEL: Final = "Cloud Cam (PB04JL)"

CONF_RTSP_PORT: Final = "rtsp_port"
CONF_MOTION_INTERVAL: Final = "motion_interval"
CONF_SET_CLOCK: Final = "set_clock"
CONF_SIREN_DURATION: Final = "siren_duration"
CONF_PROBLEM_TEMPERATURE: Final = "problem_temperature"
CONF_PROBLEM_TMP_USED: Final = "problem_tmp_used"

# From this version of the camera's control service on, /status reports the
# viewers and the status light, and /status-light and /identify exist.
API_WITH_STATUS_LIGHT: Final = 2
# From this version on the camera takes firmware updates: /update.
API_WITH_UPDATE: Final = 3
# From this version on, /status reports the infrared setting, and /ir-fixed
# and /ir-level exist.
API_WITH_INFRARED: Final = 4
# From this version on the camera keeps a list of Wi-Fi networks: /wifi.
API_WITH_WIFI: Final = 5
# From this version on the camera reports motion: /motion, and the motion
# sensitivity in /status.
API_WITH_MOTION: Final = 6
# From this version on: the picture settings (flip, mirror, bitrate, key-frame
# distance, frame rate), privacy, the front light as a lamp, /health, /time,
# and night, light_level in /status.
API_WITH_PICTURE: Final = 7
# From this version on: areas of the picture in which motion is ignored
# (/motion-zones), and a still picture without the stream (/snapshot).
API_WITH_ZONES: Final = 8
# From this version on the camera can keep clips of motion on its own
# storage: /record, /record-space, /clips.
API_WITH_CLIPS: Final = 9
# From this version on: maintenance access (the SSH server) can be switched
# off (/ssh), the camera looks after itself (/watchdog, and more in /health),
# and it can listen for kinds of sound (/sound-..., "sounds" in /motion).
API_WITH_SOUNDS: Final = 10
# From this version on the camera can serve a second, small stream beside
# its own: /second-stream, /second-size, /second-frame-rate, /second-bitrate.
API_WITH_SECOND_STREAM: Final = 11
# From this version on the stream's sound can be marked earlier against the
# picture: /sound-advance.
API_WITH_SOUND_ADVANCE: Final = 12

# From this version on the camera can keep clips for a collector: /record-to,
# /record-fallback, /record-memory, /collector, and "where" in /clips. Home
# Assistant is that collector (archive.py).
API_WITH_ARCHIVE: Final = 14

# The archive of a camera's clips in Home Assistant: how many gigabytes it
# may take and how many days a clip is kept, whichever ends a clip first.
CONF_ARCHIVE_SIZE: Final = "archive_size"
CONF_ARCHIVE_DAYS: Final = "archive_days"
DEFAULT_ARCHIVE_SIZE: Final = 1.0
MIN_ARCHIVE_SIZE: Final = 0.1
MAX_ARCHIVE_SIZE: Final = 1000.0
ARCHIVE_SIZE_STEP: Final = 0.1
DEFAULT_ARCHIVE_DAYS: Final = 365
MIN_ARCHIVE_DAYS: Final = 1
MAX_ARCHIVE_DAYS: Final = 3650
# Where it lies: this folder of Home Assistant's media directory, with one
# folder per camera inside, named as the camera names itself: this prefix
# and the last digits of its id.
ARCHIVE_DIR: Final = "cloud_cam"
ARCHIVE_FOLDER_PREFIX: Final = "cloudcam-"
ARCHIVE_FOLDER_ID_DIGITS: Final = 6
# The camera is told that its collector is there for this many reads of its
# status ahead, and never for less than this many seconds.
COLLECTOR_READS: Final = 3
COLLECTOR_SECONDS_AT_LEAST: Final = 60
# A clip's small picture for the media browser: how wide it is made (pixels;
# the height follows the picture's shape).
CLIP_THUMBNAIL_WIDTH: Final = 320

# Claiming: Home Assistant gives an unclaimed camera a login of its own making.
CLAIM_USERNAME: Final = "hass"
# Bytes of randomness in the password (it comes out about 43 characters long).
CLAIM_PASSWORD_BYTES: Final = 32
# Seconds the camera gets to start its services again with the new login.
CLAIM_SETTLE_TIMEOUT: Final = 40
CLAIM_SETTLE_INTERVAL: Final = 1.0

DEFAULT_PORT: Final = 8555

# A firmware update. Seconds between two looks at the camera while it checks
# and writes, and while it is away restarting.
UPDATE_POLL_INTERVAL: Final = 1.0
UPDATE_POLL_INTERVAL_AWAY: Final = 3.0
# This many looks without an answer mean that the camera is restarting.
UPDATE_FAILURES_MEAN_RESTART: Final = 3
# Seconds an install may take in all. A new image that does not work gets
# three starts of five minutes each before the camera returns to the old one.
UPDATE_TIMEOUT: Final = 30 * 60
# The camera's firmware is read again after this many reads of its status
# (and whenever it has been away), in case it was updated by other means.
INFO_REFRESH_READS: Final = 20

# Seconds between two reads of the camera's status.
DEFAULT_SCAN_INTERVAL: Final = 30
MIN_SCAN_INTERVAL: Final = 5
MAX_SCAN_INTERVAL: Final = 300

# Seconds between two reads of the camera's motion state. The camera holds
# "motion" for ten seconds after the last movement, so nothing is missed at
# any interval shorter than that.
DEFAULT_MOTION_INTERVAL: Final = 2
MIN_MOTION_INTERVAL: Final = 1
MAX_MOTION_INTERVAL: Final = 9

# The camera has no clock that survives a restart. Unless switched off in the
# options, Home Assistant sets it whenever it is this many seconds out.
DEFAULT_SET_CLOCK: Final = True
CLOCK_TOLERANCE: Final = 5

# The siren: seconds a sound lasts when the action names no duration. The
# longest sound the camera takes in one piece is a little over four minutes.
DEFAULT_SIREN_DURATION: Final = 30
MIN_SIREN_DURATION: Final = 1
MAX_SIREN_DURATION: Final = 240

# The "Problem" sensor: from this temperature of the camera's board (degrees
# Celsius) and from this much of its RAM disk in use (per cent) it is on.
DEFAULT_PROBLEM_TEMPERATURE: Final = 75
MIN_PROBLEM_TEMPERATURE: Final = 40
MAX_PROBLEM_TEMPERATURE: Final = 100
DEFAULT_PROBLEM_TMP_USED: Final = 80
MIN_PROBLEM_TMP_USED: Final = 10
MAX_PROBLEM_TMP_USED: Final = 100

# Storing or removing a Wi-Fi network: seconds between two looks at the
# camera's answer, and how long to wait for it.
WIFI_RESULT_INTERVAL: Final = 0.5
WIFI_RESULT_TIMEOUT: Final = 15

# The camera's id is its Wi-Fi MAC; the Ethernet MAC differs in this one bit
# of the first octet.
ETHERNET_MAC_FIRST_OCTET_XOR: Final = 0x02
