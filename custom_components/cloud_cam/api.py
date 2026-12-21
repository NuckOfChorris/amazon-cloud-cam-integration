"""Client for the control service of a Cloud Cam running local firmware."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
import hashlib
from http import HTTPStatus
import re
from typing import Any, Final
from urllib.parse import quote

import httpx2
from nacl.public import Box, PrivateKey, PublicKey
from nacl.utils import random as random_bytes

# Seconds.
CONNECT_TIMEOUT: Final = 5.0
REQUEST_TIMEOUT: Final = 10.0
PLAY_TIMEOUT: Final = 30.0
UPLOAD_TIMEOUT: Final = 180.0
# How often a read is asked when the camera closes the connection unanswered.
REQUEST_ATTEMPTS: Final = 2

SPEAKER_VOLUME_MAX: Final = 100
MIC_VOLUME_MAX: Final = 12
IR_LEVEL_MAX: Final = 100
MOTION_SENSITIVITY_MAX: Final = 100
# The encoder's settings, as the camera takes them: kbit/s, frames between
# two key frames, frames a second.
BITRATE_MIN: Final = 200
BITRATE_MAX: Final = 8000
KEY_FRAME_DISTANCE_MIN: Final = 5
KEY_FRAME_DISTANCE_MAX: Final = 300
FRAME_RATE_MIN: Final = 1
FRAME_RATE_MAX: Final = 30
# One of the three parts of a colour.
COLOUR_MAX: Final = 255
# A motion zone is left, top, width and height in per cent of the picture.
ZONE_PARTS: Final = 4
PER_CENT: Final = 100
# Seconds the camera gets to hand over a still picture.
SNAPSHOT_TIMEOUT: Final = 15.0
# Megabytes of its storage that a camera's clips may take.
RECORD_SPACE_MIN: Final = 20
RECORD_SPACE_MAX: Final = 400
# Megabytes of its memory that clips kept for a collector may take.
RECORD_MEMORY_MIN: Final = 16
RECORD_MEMORY_MAX: Final = 64
# Where the camera puts a clip, as it names the three ways: its own storage;
# its memory, from which a collector (Home Assistant) fetches each clip and
# deletes it; or its storage, from which a collector copies.
RECORD_TO_CAMERA: Final = "camera"
RECORD_TO_COLLECTOR: Final = "collector"
RECORD_TO_BOTH: Final = "both"
RECORD_TO_MODES: Final = (RECORD_TO_CAMERA, RECORD_TO_COLLECTOR, RECORD_TO_BOTH)
# Where a clip lies on the camera, as its list says.
CLIP_IN_MEMORY: Final = "memory"
CLIP_ON_STORAGE: Final = "storage"
# Seconds for which a collector may say that it is there.
COLLECTOR_SECONDS_MIN: Final = 10
COLLECTOR_SECONDS_MAX: Final = 3600
# Seconds the camera gets to hand over a clip (tens of megabytes).
CLIP_TIMEOUT: Final = 120.0
# A clip's name: seconds since 1970 at its start, frames, milliseconds long.
CLIP_NAME_RE: Final = re.compile(r"(\d{1,10})-(\d{1,10})-(\d{1,10})")
# The frame rate taken for a clip whose name gives no length.
CLIP_FRAME_RATE_DEFAULT: Final = 30.0
# The most of a clip's start that is read in search of the end of its first
# picture: the camera keeps no key frame larger than half of this.
CLIP_START_MAX_BYTES: Final = 2 * 1024 * 1024
# H.264 with start codes: what begins a unit, where its kind is found, and
# the kind that is a slice of a key frame.
H264_START_CODE: Final = b"\x00\x00\x01"
H264_KIND_MASK: Final = 0x1F
H264_KIND_KEY_SLICE: Final = 5
MILLISECONDS: Final = 1000

type Zone = tuple[int, int, int, int]

# A Wi-Fi network's name is 1 to 32 bytes; a WPA2 password 8 to 63 characters.
WIFI_SSID_MAX_BYTES: Final = 32
WIFI_PASSWORD_MIN: Final = 8
WIFI_PASSWORD_MAX: Final = 63
# How WPA2 turns a password and a network name into its 256-bit key.
WPA2_KDF_HASH: Final = "sha1"
WPA2_KDF_ROUNDS: Final = 4096
WPA2_KEY_BYTES: Final = 32
# What the camera says became of a request to store or remove a network.
WIFI_RESULT_STORED: Final = "stored"
WIFI_RESULT_REMOVED: Final = "removed"
NIGHT_VISION_MODES: Final = ("auto", "day", "night")

# The camera's id: its Wi-Fi MAC as 12 lower-case hex digits.
CAMERA_ID_RE: Final = re.compile(r"[0-9a-f]{12}")

PATH_INFO: Final = "/info"
PATH_STATUS: Final = "/status"
PATH_SPEAKER_VOLUME: Final = "/speaker-volume"
PATH_MIC_VOLUME: Final = "/mic-volume"
PATH_NIGHT_VISION: Final = "/night-vision"
PATH_PLAY: Final = "/play"
PATH_STOP: Final = "/stop"
PATH_STATUS_LIGHT: Final = "/status-light"
PATH_IR_FIXED: Final = "/ir-fixed"
PATH_IR_LEVEL: Final = "/ir-level"
PATH_IDENTIFY: Final = "/identify"
PATH_CLAIM: Final = "/claim"
PATH_UPDATE: Final = "/update"
PATH_MOTION: Final = "/motion"
PATH_MOTION_SENSITIVITY: Final = "/motion-sensitivity"
PATH_WIFI: Final = "/wifi"
PATH_FLIP: Final = "/flip"
PATH_MIRROR: Final = "/mirror"
PATH_BITRATE: Final = "/bitrate"
PATH_KEY_FRAME_DISTANCE: Final = "/key-frame-distance"
PATH_FRAME_RATE: Final = "/frame-rate"
PATH_PRIVACY: Final = "/privacy"
PATH_LIGHT: Final = "/light"
PATH_LIGHT_COLOUR: Final = "/light-colour"
PATH_HEALTH: Final = "/health"
PATH_TIME: Final = "/time"
PATH_MOTION_ZONES: Final = "/motion-zones"
PATH_SNAPSHOT: Final = "/snapshot"
PATH_RECORD: Final = "/record"
PATH_RECORD_SPACE: Final = "/record-space"
PATH_CLIPS: Final = "/clips"
PATH_RECORD_TO: Final = "/record-to"
PATH_RECORD_FALLBACK: Final = "/record-fallback"
PATH_RECORD_MEMORY: Final = "/record-memory"
PATH_COLLECTOR: Final = "/collector"
PATH_SSH: Final = "/ssh"
PATH_SOUND_ADVANCE: Final = "/sound-advance"
# Milliseconds by which the camera marks the stream's sound earlier.
SOUND_ADVANCE_MIN: Final = 0
SOUND_ADVANCE_MAX: Final = 500
PATH_SECOND_STREAM: Final = "/second-stream"
PATH_SECOND_SIZE: Final = "/second-size"
PATH_SECOND_FRAME_RATE: Final = "/second-frame-rate"
PATH_SECOND_BITRATE: Final = "/second-bitrate"
# The second stream's sizes, as the camera names them; its frames a second
# and its bit rate in kbit/s, as the camera takes them.
SECOND_SIZES: Final = ("640x360", "1280x720")
SECOND_FRAME_RATE_MIN: Final = 1
SECOND_FRAME_RATE_MAX: Final = 15
SECOND_BITRATE_MIN: Final = 100
SECOND_BITRATE_MAX: Final = 2000
PATH_WATCHDOG: Final = "/watchdog"
# The kinds of sound the camera can listen for, as it names them in its
# answers; the setting of each is at /sound-<kind, with dashes>.
SOUND_KINDS: Final = ("baby_cry", "dog_bark", "glass_break", "smoke_alarm", "anomaly")
PATH_SOUND_PREFIX: Final = "/sound-"
# What the camera says of its network and its picture in /health.
HEALTH_DOWN: Final = "down"

# What the camera's updater says it is doing (GET /update, "state").
UPDATE_STATE_IDLE: Final = "idle"
UPDATE_STATE_CHECKING: Final = "checking"
UPDATE_STATE_WRITING: Final = "writing"
UPDATE_STATE_RESTARTING: Final = "restarting"
UPDATE_STATE_REFUSED: Final = "refused"
UPDATE_STATE_FAILED: Final = "failed"
UPDATE_BUSY_STATES: Final = (
    UPDATE_STATE_CHECKING,
    UPDATE_STATE_WRITING,
    UPDATE_STATE_RESTARTING,
)
# What became of the last update it installed ("last_result").
UPDATE_RESULT_TRIAL: Final = "trial"
UPDATE_RESULT_INSTALLED: Final = "installed"
UPDATE_RESULT_NOT_RUNNING: Final = "not-running"

CONTENT_TYPE_TEXT: Final = "text/plain"
CONTENT_TYPE_WAV: Final = "audio/wav"
CONTENT_TYPE_BINARY: Final = "application/octet-stream"


class CloudCamError(Exception):
    """Base class for Cloud Cam errors."""


class CloudCamAuthError(CloudCamError):
    """The camera rejected the user name or password."""


class CloudCamConnectionError(CloudCamError):
    """The camera could not be reached."""


class CloudCamClaimWindowClosed(CloudCamError):
    """The camera takes a claim only for a few minutes after its button is pressed."""


class CloudCamAlreadyClaimed(CloudCamError):
    """The camera already has a login."""


class CloudCamResponseError(CloudCamError):
    """The camera gave an answer other than the expected one."""

    def __init__(self, message: str, status: int | None = None) -> None:
        """Keep the HTTP status, if there was one."""
        super().__init__(message)
        self.status = status


@dataclass(frozen=True, slots=True)
class CloudCamInfo:
    """The answer of /info."""

    id: str
    name: str
    model: str
    firmware: str
    rtsp_port: int
    api: int
    # The path of the second, small stream on the same port; None with
    # firmware that has none.
    rtsp_second_path: str | None = None
    # The release's number ("1.0"). None with firmware from before 1.0, which
    # only has its image's name ("bench28").
    version: str | None = None

    @property
    def release(self) -> str:
        """What to call this firmware in front of people."""
        return self.version or self.firmware


@dataclass(frozen=True, slots=True)
class CloudCamUpdateState:
    """The answer of GET /update."""

    # idle, checking, writing, restarting, refused or failed.
    state: str
    # Why, for refused and failed.
    detail: str
    # The image of the update file in hand, if any.
    name: str
    # How many update files the updater has taken up since the camera
    # started: it changes when a file that was sent is being looked at.
    seq: int
    # The last update that was installed, the slot it went to, and what
    # became of it: trial, installed or not-running.
    last_name: str
    last_slot: str
    last_result: str


@dataclass(frozen=True, slots=True)
class CloudCamClaimState:
    """The answer of GET /claim."""

    # The camera has no login and waits to be given one.
    unclaimed: bool
    # Its button was pressed recently: a claim is accepted now.
    window: bool
    # Its public key for the claim (64 hex digits), empty when claimed.
    key: str


@dataclass(frozen=True, slots=True)
class CloudCamStatus:
    """The answer of /status."""

    playing: bool
    speaker_volume: int
    mic_volume: int
    night_vision: str
    # Not reported by older firmware (api 1): None then.
    viewers: int | None = None
    status_light: bool | None = None
    # Not reported before api 4: None then.
    ir_fixed: bool | None = None
    ir_level: int | None = None
    # Not reported before api 6: None then.
    motion_sensitivity: int | None = None
    # Not reported before api 7: None then.
    # Whether the picture is in night vision now, and the light sensor's
    # reading in lux; each None too when the camera cannot tell (no picture).
    night: bool | None = None
    light_level: int | None = None
    flip: bool | None = None
    mirror: bool | None = None
    bitrate: int | None = None
    key_frame_distance: int | None = None
    frame_rate: int | None = None
    # Picture and microphone switched off.
    privacy: bool | None = None
    # The front light used as a lamp, and its colour (red, green, blue; the
    # brightness is in the numbers).
    light: bool | None = None
    light_colour: tuple[int, int, int] | None = None
    # Not reported before api 8: None then.
    # The areas in which motion is ignored, and how many the camera takes.
    motion_zones: tuple[Zone, ...] | None = None
    motion_zones_max: int | None = None
    # Not reported before api 9: None then.
    # Whether motion is recorded on the camera, and the megabytes for it.
    record: bool | None = None
    record_space: int | None = None
    # Not reported before api 14: None then.
    # Where clips go (one of RECORD_TO_MODES), whether they go to the
    # camera's storage while no collector is there, and the megabytes of
    # memory for clips that wait for a collector.
    record_to: str | None = None
    record_fallback: bool | None = None
    record_memory: int | None = None
    # Not reported before api 10: None then.
    # Maintenance access (the SSH server) as set, and whether it runs for an
    # hour because the button was pressed three times.
    ssh: bool | None = None
    ssh_button: bool | None = None
    # The camera's button was pressed in the last five minutes.
    button_pressed: bool | None = None
    # Whether the camera restarts what stays away (Wi-Fi, its services, itself).
    watchdog: bool | None = None
    # The kinds of sound it listens for.
    sounds: frozenset[str] | None = None
    # Not reported before api 11: None then.
    # Whether the camera serves a second, small stream, its size (one of
    # SECOND_SIZES), frames a second and bit rate in kbit/s.
    second_stream: bool | None = None
    second_size: str | None = None
    second_frame_rate: int | None = None
    second_bitrate: int | None = None
    # Not reported before api 12: None then.
    # Milliseconds by which the stream's sound is marked earlier than the
    # camera's video chip marks it.
    sound_advance: int | None = None


@dataclass(frozen=True, slots=True)
class CloudCamSound:
    """One kind of sound, as /motion reports it."""

    # Heard now (the camera holds it for ten seconds after its end).
    heard: bool
    # How often it has begun since the camera's stream started.
    count: int


@dataclass(frozen=True, slots=True)
class CloudCamClip:
    """A clip of motion that the camera keeps."""

    name: str
    # Seconds since 1970 at its start, by the camera's clock.
    start: int
    frames: int
    milliseconds: int
    # Bytes on the camera.
    size: int
    # CLIP_IN_MEMORY or CLIP_ON_STORAGE; None from firmware that only has
    # the storage (before api 14).
    where: str | None = None

    @property
    def frame_rate(self) -> float:
        """Return the clip's frames a second: its data does not say."""
        if not self.milliseconds or not self.frames:
            return CLIP_FRAME_RATE_DEFAULT
        return self.frames * MILLISECONDS / self.milliseconds


def first_picture_end(h264: bytes | bytearray) -> int | None:
    """Return where a clip's first picture ends, or None if that is not in the data yet.

    A clip begins with a key frame: the two parameter sets, then the key
    frame's slices. Whatever unit comes after those slices belongs to the
    second picture.
    """
    seen_key_slice = False
    at = h264.find(H264_START_CODE)
    while at >= 0:
        kind_at = at + len(H264_START_CODE)
        if kind_at >= len(h264):
            return None
        if h264[kind_at] & H264_KIND_MASK == H264_KIND_KEY_SLICE:
            seen_key_slice = True
        elif seen_key_slice:
            # A start code may be written with one more zero in front.
            return at - 1 if at and h264[at - 1] == 0 else at
        at = h264.find(H264_START_CODE, kind_at)
    return None


@dataclass(frozen=True, slots=True)
class CloudCamRecording:
    """How much the camera has recorded: what /clips says about all clips together."""

    # Clips on the camera.
    clips: int
    # Bytes those on its storage take, of the megabytes that the recording
    # space allows.
    used: int
    # Bytes those in its memory take; None from firmware that keeps none there.
    memory_used: int | None = None
    # The clips themselves, newest first.
    items: tuple[CloudCamClip, ...] = ()


def clip_from_name(name: str, size: int, where: str | None = None) -> CloudCamClip:
    """Return what a clip's name says about it. Raises ValueError for another name."""
    match = CLIP_NAME_RE.fullmatch(name)
    if match is None:
        raise ValueError(name)
    start, frames, milliseconds = (int(part) for part in match.groups())
    return CloudCamClip(
        name=name,
        start=start,
        frames=frames,
        milliseconds=milliseconds,
        size=size,
        where=where,
    )


def _clips(data: dict[str, Any]) -> list[CloudCamClip]:
    """Return the clips in the camera's list, newest first.

    Raises KeyError, TypeError or ValueError for a list that is not one.
    """
    clips = []
    for item in data["clips"]:
        where = item.get("where")
        with suppress(ValueError):
            clips.append(
                clip_from_name(
                    str(item["name"]),
                    int(item["bytes"]),
                    None if where is None else str(where),
                )
            )
    return sorted(clips, key=lambda clip: clip.start, reverse=True)


@dataclass(frozen=True, slots=True)
class CloudCamHealth:
    """The answer of /health."""

    # Seconds since the camera started.
    uptime: int
    # Seconds since 1970 by the camera's own clock, which starts in the past
    # at every restart, and whether the camera lets it be set.
    time: int
    clock_settable: bool
    # Degrees Celsius on its board; None without a reading.
    temperature: float | None
    # Memory that is free or only used as cache, in kB.
    memory_free: int
    # Per cent of its RAM disk in use; None without a reading.
    tmp_used: int | None
    # Not reported before api 10: None then, and whenever the camera's own
    # watchdog says nothing.
    # The firmware slot that is running: "a" or "b".
    slot: str | None = None
    # How often the stream's pipeline was started since the camera was.
    stream_starts: int | None = None
    # "up", "down" or "unused" (no Wi-Fi network stored); "up", "down" or
    # "private".
    network: str | None = None
    picture: str | None = None
    # Whether the camera's storage still answers a read: "up" or "down".
    # None with firmware before release 1.6, which does not look.
    storage: str | None = None
    # Kilobytes written to the camera's storage since it started (firmware
    # 1.7 on), and the per cent of its life the storage chip says are used:
    # None when the chip gives no estimate, as older kinds do not.
    storage_written: int | None = None
    storage_life_used: int | None = None
    # kB free for the camera's own files (settings, clips) and the size of
    # the part of its storage that holds them, from firmware 1.8 on.
    storage_free: int | None = None
    storage_size: int | None = None
    # What the camera's watchdog has done since the camera started: Wi-Fi and
    # the control service started again, logs cut back; how many times in a
    # row it has restarted the camera; the last thing it did, in its words.
    wifi_restarts: int | None = None
    service_restarts: int | None = None
    logs_trimmed: int | None = None
    restarts_in_a_row: int | None = None
    watchdog_last: str | None = None


@dataclass(frozen=True, slots=True)
class CloudCamMotion:
    """The answer of /motion."""

    # Whether something moves in the picture; None when the camera's
    # detector is not running.
    motion: bool | None
    # How often motion has started since the camera's stream did.
    count: int
    # How much, 0 to about 250: the highest of the last two seconds.
    level: int
    # The kinds of sound the camera listens for, each with what it hears.
    # None when its sound detector is not running, and before api 10.
    sounds: dict[str, CloudCamSound] | None = None


@dataclass(frozen=True, slots=True)
class CloudCamWifi:
    """The answer of GET /wifi."""

    # "off" when Wi-Fi is not running, else what the camera's Wi-Fi software
    # says: scanning, associating, completed (connected), ...
    state: str
    # Which stored network it is connected to (an index into networks).
    current: int | None
    address: str
    # Received strength in dBm.
    signal: int | None
    # The stored networks' names, preferred first, and the same names as the
    # camera gives them (hexadecimal): a name need not be text.
    networks: list[str] = field(default_factory=list)
    networks_hex: list[str] = field(default_factory=list)
    max_networks: int = 0
    # Requests handled so far, and what became of the last.
    seq: int = 0
    result: str = ""
    # The camera's public key for a request (64 hex digits).
    key: str = ""


def _optional[_T](data: dict[str, Any], key: str, kind: Callable[[Any], _T]) -> _T | None:
    """Return a value the camera may leave out or give as null."""
    return None if data.get(key) is None else kind(data[key])


def _sounds_enabled(data: dict[str, Any]) -> frozenset[str] | None:
    """Return the kinds of sound /status says are listened for; None before api 10."""
    if f"sound_{SOUND_KINDS[0]}" not in data:
        return None
    return frozenset(kind for kind in SOUND_KINDS if data.get(f"sound_{kind}") is True)


def _sounds_heard(data: Any) -> dict[str, CloudCamSound] | None:
    """Return what /motion says of each kind of sound; None when it says nothing."""
    if not isinstance(data, dict):
        return None
    return {
        kind: CloudCamSound(
            heard=bool(data[kind]["heard"]), count=int(data[kind]["count"])
        )
        for kind in SOUND_KINDS
        if kind in data
    }


def _colour(text: str) -> tuple[int, int, int]:
    """Return a colour the camera gave as six hex digits."""
    if len(text) != 6:
        raise ValueError(text)
    value = int(text, 16)
    return value >> 16 & COLOUR_MAX, value >> 8 & COLOUR_MAX, value & COLOUR_MAX


def parse_zone(text: str) -> Zone:
    """Return one zone from "left, top, width, height" in per cent.

    Raises ValueError when it is not four whole numbers that describe a
    rectangle inside the picture.
    """
    parts = [part.strip() for part in text.split(",")]
    if len(parts) != ZONE_PARTS or not all(part.isdecimal() for part in parts):
        raise ValueError(text)
    left, top, width, height = (int(part) for part in parts)
    if width < 1 or height < 1 or left + width > PER_CENT or top + height > PER_CENT:
        raise ValueError(text)
    return left, top, width, height


def format_zone(zone: Zone) -> str:
    """Return a zone as it is typed: "left, top, width, height"."""
    return ", ".join(str(part) for part in zone)


def _zones(text: str) -> tuple[Zone, ...]:
    """Return the zones the camera gave as "l,t,w,h;l,t,w,h"."""
    return tuple(parse_zone(zone) for zone in text.split(";") if zone)


def wpa2_key(ssid: str, password: str) -> str:
    """Return the key WPA2 uses for this network, as hex. Slow: not for the event loop."""
    return hashlib.pbkdf2_hmac(
        WPA2_KDF_HASH, password.encode(), ssid.encode(), WPA2_KDF_ROUNDS, WPA2_KEY_BYTES
    ).hex()


def _ssid_from_hex(name: str) -> str:
    """Return a network name the camera gave in hexadecimal as text."""
    return bytes.fromhex(name).decode("utf-8", "replace")


def _url_host(host: str) -> str:
    """Return a host ready for a URL (an IPv6 address needs brackets)."""
    return f"[{host}]" if ":" in host else host


def rtsp_url(
    host: str, port: int, username: str, password: str, path: str = "/"
) -> str:
    """Return the URL of the camera's stream, login included.

    With a path: that of its second, small stream.
    """
    login = f"{quote(username, safe='')}:{quote(password, safe='')}"
    return f"rtsp://{login}@{_url_host(host)}:{port}/{path.lstrip('/')}"


async def _claim_request(
    client: httpx2.AsyncClient,
    host: str,
    port: int,
    method: str,
    content: bytes | None = None,
) -> httpx2.Response:
    """Send a request to /claim, the one path that takes no login."""
    try:
        return await client.request(
            method,
            f"http://{_url_host(host)}:{port}{PATH_CLAIM}",
            content=content,
            headers={"Connection": "close"},
            timeout=httpx2.Timeout(REQUEST_TIMEOUT, connect=CONNECT_TIMEOUT),
        )
    except (httpx2.HTTPError, httpx2.InvalidURL) as err:
        raise CloudCamConnectionError(str(err) or type(err).__name__) from err


async def async_get_claim_state(
    client: httpx2.AsyncClient, host: str, port: int
) -> CloudCamClaimState:
    """Ask a camera whether it has a login, without having one."""
    response = await _claim_request(client, host, port, "GET")
    if response.status_code != HTTPStatus.OK:
        # Firmware from before claiming existed answers 401 here.
        return CloudCamClaimState(unclaimed=False, window=False, key="")
    try:
        data = response.json()
        return CloudCamClaimState(
            unclaimed=bool(data["unclaimed"]),
            window=bool(data["window"]),
            key=str(data["key"]),
        )
    except (KeyError, TypeError, ValueError) as err:
        raise CloudCamResponseError(f"Unexpected answer from {PATH_CLAIM}") from err


async def async_claim(
    client: httpx2.AsyncClient, host: str, port: int, username: str, password: str
) -> None:
    """Give an unclaimed camera its login.

    The login is encrypted to the key the camera hands out (NaCl box), so it
    is not readable on the network. The camera accepts it only for a few
    minutes after its button was pressed.
    """
    state = await async_get_claim_state(client, host, port)
    if not state.unclaimed:
        raise CloudCamAlreadyClaimed("The camera already has a login")
    if not state.window:
        raise CloudCamClaimWindowClosed("Press the button on the camera first")
    try:
        camera_key = PublicKey(bytes.fromhex(state.key))
    except (ValueError, TypeError) as err:
        raise CloudCamResponseError("The camera gave no usable key") from err
    ours = PrivateKey.generate()
    nonce = random_bytes(Box.NONCE_SIZE)
    sealed = Box(ours, camera_key).encrypt(f"{username}\n{password}".encode(), nonce)
    body = f"{bytes(ours.public_key).hex()}\n{nonce.hex()}\n{sealed.ciphertext.hex()}\n"
    response = await _claim_request(client, host, port, "POST", body.encode())
    if response.status_code == HTTPStatus.FORBIDDEN:
        raise CloudCamClaimWindowClosed("Press the button on the camera first")
    if response.status_code == HTTPStatus.CONFLICT:
        raise CloudCamAlreadyClaimed("The camera already has a login")
    if response.status_code != HTTPStatus.OK:
        raise CloudCamResponseError(
            f"POST {PATH_CLAIM} answered {response.status_code}", response.status_code
        )


class CloudCamClient:
    """Talk to one camera's control service."""

    def __init__(
        self,
        client: httpx2.AsyncClient,
        host: str,
        port: int,
        username: str,
        password: str,
    ) -> None:
        """Set up the client; nothing is sent yet."""
        self._client = client
        self._base_url = f"http://{_url_host(host)}:{port}"
        self._username = username
        self._password = password
        # Kept between requests: it reuses the camera's last challenge, so a
        # request needs a second round only when that challenge has expired.
        self._auth = self._new_auth()
        # The camera answers one request per connection; send them in turn.
        self._lock = asyncio.Lock()

    def _new_auth(self) -> httpx2.DigestAuth:
        """Return a login that has no challenge from the camera yet."""
        return httpx2.DigestAuth(self._username, self._password)

    async def _request(
        self,
        method: str,
        path: str,
        *,
        content: bytes | None = None,
        content_type: str | None = None,
        params: dict[str, Any] | None = None,
        timeout: float = REQUEST_TIMEOUT,
        expected: HTTPStatus = HTTPStatus.OK,
    ) -> httpx2.Response:
        """Send one request and return the camera's answer if it is the expected one."""
        # The camera closes the connection after each answer; say so up front
        # so that no connection is kept for reuse.
        headers = {"Connection": "close"}
        if content_type is not None:
            headers["Content-Type"] = content_type
        try:
            async with self._lock:
                for attempt in range(REQUEST_ATTEMPTS):
                    try:
                        response = await self._client.request(
                            method,
                            f"{self._base_url}{path}",
                            content=content,
                            params=params,
                            headers=headers,
                            auth=self._auth,
                            timeout=httpx2.Timeout(timeout, connect=CONNECT_TIMEOUT),
                        )
                    except httpx2.RemoteProtocolError:
                        # The camera closes a connection on which no request
                        # has come for five seconds, which a Home Assistant
                        # that is busy starting can take. A read is asked
                        # again; a change is never sent twice.
                        if method != "GET" or attempt + 1 == REQUEST_ATTEMPTS:
                            raise
                    else:
                        break
        except (httpx2.HTTPError, httpx2.InvalidURL) as err:
            raise CloudCamConnectionError(str(err) or type(err).__name__) from err
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            raise CloudCamAuthError("The camera rejected the user name or password")
        if response.status_code != expected:
            raise CloudCamResponseError(
                f"{method} {path} answered {response.status_code}",
                response.status_code,
            )
        return response

    async def _get_json(self, path: str) -> dict[str, Any]:
        """Return the JSON object the camera answers with."""
        response = await self._request("GET", path)
        try:
            data = response.json()
        except ValueError as err:
            raise CloudCamResponseError(f"{path} did not answer with JSON") from err
        if not isinstance(data, dict):
            raise CloudCamResponseError(f"{path} did not answer with an object")
        return data

    async def get_info(self) -> CloudCamInfo:
        """Read what the camera is."""
        data = await self._get_json(PATH_INFO)
        try:
            info = CloudCamInfo(
                id=data["id"],
                name=str(data["name"]),
                model=str(data["model"]),
                firmware=str(data["firmware"]),
                rtsp_port=int(data["rtsp_port"]),
                api=int(data["api"]),
                rtsp_second_path=_optional(data, "rtsp_second_path", str),
                # (an empty text is what a camera says that has no number)
                version=_optional(data, "version", str) or None,
            )
        except (KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(f"Unexpected answer from {PATH_INFO}") from err
        if not isinstance(info.id, str) or not CAMERA_ID_RE.fullmatch(info.id):
            raise CloudCamResponseError(f"Unexpected id from {PATH_INFO}")
        return info

    async def get_status(self) -> CloudCamStatus:
        """Read the camera's current values."""
        data = await self._get_json(PATH_STATUS)
        try:
            return CloudCamStatus(
                playing=bool(data["playing"]),
                speaker_volume=int(data["speaker_volume"]),
                mic_volume=int(data["mic_volume"]),
                night_vision=str(data["night_vision"]),
                viewers=None if data.get("viewers") is None else int(data["viewers"]),
                status_light=(
                    None
                    if data.get("status_light") is None
                    else bool(data["status_light"])
                ),
                ir_fixed=(
                    None if data.get("ir_fixed") is None else bool(data["ir_fixed"])
                ),
                ir_level=(
                    None if data.get("ir_level") is None else int(data["ir_level"])
                ),
                motion_sensitivity=(
                    None
                    if data.get("motion_sensitivity") is None
                    else int(data["motion_sensitivity"])
                ),
                night=_optional(data, "night", bool),
                light_level=_optional(data, "light_level", int),
                flip=_optional(data, "flip", bool),
                mirror=_optional(data, "mirror", bool),
                bitrate=_optional(data, "bitrate", int),
                key_frame_distance=_optional(data, "key_frame_distance", int),
                frame_rate=_optional(data, "frame_rate", int),
                privacy=_optional(data, "privacy", bool),
                light=_optional(data, "light", bool),
                light_colour=_optional(data, "light_colour", _colour),
                motion_zones=_optional(data, "motion_zones", _zones),
                motion_zones_max=_optional(data, "motion_zones_max", int),
                record=_optional(data, "record", bool),
                record_space=_optional(data, "record_space", int),
                record_to=_optional(data, "record_to", str),
                record_fallback=_optional(data, "record_fallback", bool),
                record_memory=_optional(data, "record_memory", int),
                ssh=_optional(data, "ssh", bool),
                ssh_button=_optional(data, "ssh_button", bool),
                button_pressed=_optional(data, "button_pressed", bool),
                watchdog=_optional(data, "watchdog", bool),
                sounds=_sounds_enabled(data),
                second_stream=_optional(data, "second_stream", bool),
                second_size=_optional(data, "second_size", str),
                second_frame_rate=_optional(data, "second_frame_rate", int),
                second_bitrate=_optional(data, "second_bitrate", int),
                sound_advance=_optional(data, "sound_advance", int),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(
                f"Unexpected answer from {PATH_STATUS}"
            ) from err

    async def _put_text(self, path: str, value: str) -> None:
        """Set one value on the camera."""
        await self._request(
            "PUT", path, content=value.encode(), content_type=CONTENT_TYPE_TEXT
        )

    async def set_speaker_volume(self, volume: int) -> None:
        """Set the speaker volume (0-100), used from the next sound on."""
        await self._put_text(PATH_SPEAKER_VOLUME, str(volume))

    async def set_mic_volume(self, volume: int) -> None:
        """Set the microphone volume (0-12)."""
        await self._put_text(PATH_MIC_VOLUME, str(volume))

    async def set_night_vision(self, mode: str) -> None:
        """Set night vision to auto, day or night."""
        await self._put_text(PATH_NIGHT_VISION, mode)

    async def play(self, wav: bytes, volume: int | None = None) -> None:
        """Play a 16-bit PCM WAV file, optionally at a volume for this sound only.

        Raises CloudCamResponseError with status 409 while a sound is playing.
        """
        # Log in afresh with a small request first: the upload then carries a
        # login the camera accepts, and the sound is sent only once.
        self._auth = self._new_auth()
        await self.get_status()
        await self._request(
            "POST",
            PATH_PLAY,
            content=wav,
            content_type=CONTENT_TYPE_WAV,
            params=None if volume is None else {"volume": volume},
            timeout=PLAY_TIMEOUT,
        )

    async def set_status_light(self, on: bool) -> None:
        """Let the front light show that the stream is in use, or keep it dark."""
        await self._put_text(PATH_STATUS_LIGHT, "on" if on else "off")

    async def set_ir_fixed(self, on: bool) -> None:
        """Hold the infrared LEDs at the set level, or leave them to the camera."""
        await self._put_text(PATH_IR_FIXED, "on" if on else "off")

    async def set_ir_level(self, level: int) -> None:
        """Set the infrared LEDs' level (0-100), used while it is held."""
        await self._put_text(PATH_IR_LEVEL, str(level))

    async def set_flip(self, on: bool) -> None:
        """Turn the picture upside down, or back."""
        await self._put_text(PATH_FLIP, "on" if on else "off")

    async def set_mirror(self, on: bool) -> None:
        """Turn the picture left to right, or back."""
        await self._put_text(PATH_MIRROR, "on" if on else "off")

    async def set_bitrate(self, bitrate: int) -> None:
        """Set the encoder's target in kbit/s."""
        await self._put_text(PATH_BITRATE, str(bitrate))

    async def set_key_frame_distance(self, frames: int) -> None:
        """Set how many frames lie between two key frames."""
        await self._put_text(PATH_KEY_FRAME_DISTANCE, str(frames))

    async def set_frame_rate(self, frames: int) -> None:
        """Set the encoder's frames a second."""
        await self._put_text(PATH_FRAME_RATE, str(frames))

    async def set_privacy(self, on: bool) -> None:
        """Switch picture and microphone off, or on again."""
        await self._put_text(PATH_PRIVACY, "on" if on else "off")

    async def set_light(self, on: bool) -> None:
        """Use the front light as a lamp, or stop."""
        await self._put_text(PATH_LIGHT, "on" if on else "off")

    async def set_light_colour(self, colour: tuple[int, int, int]) -> None:
        """Set the lamp's colour (red, green, blue; the brightness is in the numbers)."""
        await self._put_text(PATH_LIGHT_COLOUR, "{:02x}{:02x}{:02x}".format(*colour))

    async def set_motion_zones(self, zones: tuple[Zone, ...]) -> None:
        """Set the areas in which motion is ignored; none takes them all away."""
        await self._put_text(
            PATH_MOTION_ZONES,
            ";".join(",".join(str(part) for part in zone) for zone in zones),
        )

    async def set_record(self, on: bool) -> None:
        """Record motion on the camera, or stop."""
        await self._put_text(PATH_RECORD, "on" if on else "off")

    async def set_record_space(self, megabytes: int) -> None:
        """Set how many megabytes the camera's clips may take."""
        await self._put_text(PATH_RECORD_SPACE, str(megabytes))

    async def set_record_to(self, mode: str) -> None:
        """Set where the camera puts its clips: one of RECORD_TO_MODES."""
        if mode not in RECORD_TO_MODES:
            raise CloudCamResponseError("Not a place for clips")
        await self._put_text(PATH_RECORD_TO, mode)

    async def set_record_fallback(self, on: bool) -> None:
        """Let clips go to the camera's storage while no collector is there, or not."""
        await self._put_text(PATH_RECORD_FALLBACK, "on" if on else "off")

    async def set_record_memory(self, megabytes: int) -> None:
        """Set how many megabytes of memory the clips for a collector may take."""
        await self._put_text(PATH_RECORD_MEMORY, str(megabytes))

    async def set_collector(self, seconds: int) -> None:
        """Tell the camera that a collector of its clips is there for so long.

        0: it leaves. The camera keeps clips in its memory only while one is there.
        """
        if seconds and not COLLECTOR_SECONDS_MIN <= seconds <= COLLECTOR_SECONDS_MAX:
            raise CloudCamResponseError("Not a time a collector can say")
        await self._put_text(PATH_COLLECTOR, str(seconds))

    async def delete_clip(self, name: str) -> None:
        """Delete a clip from the camera."""
        if not CLIP_NAME_RE.fullmatch(name):
            raise CloudCamResponseError("Not a clip's name")
        await self._request("DELETE", f"{PATH_CLIPS}/{name}")

    async def set_sound_advance(self, milliseconds: int) -> None:
        """Set how much earlier the stream's sound is marked against the picture."""
        await self._put_text(PATH_SOUND_ADVANCE, str(milliseconds))

    async def set_second_stream(self, on: bool) -> None:
        """Serve the second, small stream, or stop. The stream starts again."""
        await self._put_text(PATH_SECOND_STREAM, "on" if on else "off")

    async def set_second_size(self, size: str) -> None:
        """Set the second stream's size: one of SECOND_SIZES."""
        if size not in SECOND_SIZES:
            raise CloudCamResponseError("Not a size of the second stream")
        await self._put_text(PATH_SECOND_SIZE, size)

    async def set_second_frame_rate(self, frames: int) -> None:
        """Set the second stream's frames a second."""
        await self._put_text(PATH_SECOND_FRAME_RATE, str(frames))

    async def set_second_bitrate(self, bitrate: int) -> None:
        """Set the second stream's target in kbit/s."""
        await self._put_text(PATH_SECOND_BITRATE, str(bitrate))

    async def set_ssh(self, on: bool) -> None:
        """Switch maintenance access (the camera's SSH server) on or off."""
        await self._put_text(PATH_SSH, "on" if on else "off")

    async def set_watchdog(self, on: bool) -> None:
        """Let the camera restart what stays away, or not."""
        await self._put_text(PATH_WATCHDOG, "on" if on else "off")

    async def set_sound(self, kind: str, on: bool) -> None:
        """Listen for a kind of sound, or stop. The stream starts again."""
        if kind not in SOUND_KINDS:
            raise CloudCamResponseError("Not a kind of sound")
        await self._put_text(
            PATH_SOUND_PREFIX + kind.replace("_", "-"), "on" if on else "off"
        )

    async def get_clips(self) -> list[CloudCamClip]:
        """Return the clips the camera keeps, newest first."""
        data = await self._get_json(PATH_CLIPS)
        try:
            return _clips(data)
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(
                f"Unexpected answer from {PATH_CLIPS}"
            ) from err

    async def get_recording(self) -> CloudCamRecording:
        """Return how many clips the camera keeps and how much room they take."""
        data = await self._get_json(PATH_CLIPS)
        try:
            items = tuple(_clips(data))
            return CloudCamRecording(
                clips=len(items),
                used=int(data["used"]),
                memory_used=_optional(data, "memory_used", int),
                items=items,
            )
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(
                f"Unexpected answer from {PATH_CLIPS}"
            ) from err

    async def get_clip(self, name: str) -> bytes:
        """Return a clip as the camera keeps it: H.264 with start codes."""
        if not CLIP_NAME_RE.fullmatch(name):
            raise CloudCamResponseError("Not a clip's name")
        response = await self._request(
            "GET", f"{PATH_CLIPS}/{name}", timeout=CLIP_TIMEOUT
        )
        return response.content

    async def get_clip_first_picture(self, name: str) -> bytes:
        """Return the start of a clip, as far as its first picture goes.

        The camera has no request for a part of a clip. The whole clip is
        asked for and the connection is closed as soon as the first picture
        is here, which the camera takes as the end of the download.
        """
        if not CLIP_NAME_RE.fullmatch(name):
            raise CloudCamResponseError("Not a clip's name")
        path = f"{PATH_CLIPS}/{name}"
        start = bytearray()
        try:
            async with (
                self._lock,
                self._client.stream(
                    "GET",
                    f"{self._base_url}{path}",
                    headers={"Connection": "close"},
                    auth=self._auth,
                    timeout=httpx2.Timeout(REQUEST_TIMEOUT, connect=CONNECT_TIMEOUT),
                ) as response,
            ):
                if response.status_code == HTTPStatus.UNAUTHORIZED:
                    raise CloudCamAuthError(
                        "The camera rejected the user name or password"
                    )
                if response.status_code != HTTPStatus.OK:
                    raise CloudCamResponseError(
                        f"GET {path} answered {response.status_code}",
                        response.status_code,
                    )
                async for part in response.aiter_bytes():
                    start += part
                    end = first_picture_end(start)
                    if end is not None:
                        return bytes(start[:end])
                    if len(start) >= CLIP_START_MAX_BYTES:
                        raise CloudCamResponseError(
                            f"No end of a first picture at the start of {path}"
                        )
        except (httpx2.HTTPError, httpx2.InvalidURL) as err:
            raise CloudCamConnectionError(str(err) or type(err).__name__) from err
        # The clip ended first: a clip of one picture is all first picture.
        return bytes(start)

    async def get_snapshot(self) -> bytes:
        """Return the stream's latest key frame: a small H.264 file of one picture."""
        response = await self._request("GET", PATH_SNAPSHOT, timeout=SNAPSHOT_TIMEOUT)
        return response.content

    async def get_health(self) -> CloudCamHealth:
        """Read how the camera itself is."""
        data = await self._get_json(PATH_HEALTH)
        try:
            tmp_used = int(data["tmp_used"])
            return CloudCamHealth(
                uptime=int(data["uptime"]),
                time=int(data["time"]),
                clock_settable=bool(data.get("clock_settable")),
                temperature=_optional(data, "temperature", float),
                memory_free=int(data["memory_free"]),
                tmp_used=tmp_used if tmp_used >= 0 else None,
                slot=_optional(data, "slot", str),
                stream_starts=_optional(data, "stream_starts", int),
                network=_optional(data, "network", str),
                picture=_optional(data, "picture", str),
                storage=_optional(data, "storage", str),
                storage_written=_optional(data, "storage_written", int),
                storage_life_used=_optional(data, "storage_life_used", int),
                storage_free=_optional(data, "storage_free", int),
                storage_size=_optional(data, "storage_size", int),
                wifi_restarts=_optional(data, "wifi_restarts", int),
                service_restarts=_optional(data, "service_restarts", int),
                logs_trimmed=_optional(data, "logs_trimmed", int),
                restarts_in_a_row=_optional(data, "restarts_in_a_row", int),
                watchdog_last=_optional(data, "watchdog_last", str),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(
                f"Unexpected answer from {PATH_HEALTH}"
            ) from err

    async def set_time(self, seconds: int) -> None:
        """Set the camera's clock (seconds since 1970)."""
        await self._put_text(PATH_TIME, str(seconds))

    async def get_motion(self) -> CloudCamMotion:
        """Read whether something moves in the picture."""
        data = await self._get_json(PATH_MOTION)
        try:
            return CloudCamMotion(
                motion=None if data["motion"] is None else bool(data["motion"]),
                count=int(data.get("count", 0)),
                level=int(data.get("level", 0)),
                sounds=_sounds_heard(data.get("sounds")),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(
                f"Unexpected answer from {PATH_MOTION}"
            ) from err

    async def set_motion_sensitivity(self, sensitivity: int) -> None:
        """Set the motion detector's sensitivity (0 off, to 100)."""
        await self._put_text(PATH_MOTION_SENSITIVITY, str(sensitivity))

    async def get_wifi(self) -> CloudCamWifi:
        """Read the camera's stored Wi-Fi networks and how Wi-Fi is."""
        data = await self._get_json(PATH_WIFI)
        try:
            return CloudCamWifi(
                state=str(data["state"]),
                current=None if data.get("current") is None else int(data["current"]),
                address=str(data.get("address", "")),
                signal=None if data.get("signal") is None else int(data["signal"]),
                networks=[_ssid_from_hex(str(name)) for name in data["networks"]],
                networks_hex=[str(name) for name in data["networks"]],
                max_networks=int(data.get("max", 0)),
                seq=int(data.get("seq", 0)),
                result=str(data.get("result", "")),
                key=str(data["key"]),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(f"Unexpected answer from {PATH_WIFI}") from err

    async def _wifi_request(self, key: str, text: str) -> None:
        """Send the camera a request about its Wi-Fi networks, sealed to its key.

        The name and key of a network are nobody else's business, and the
        login alone does not keep them from somebody listening.
        """
        try:
            camera_key = PublicKey(bytes.fromhex(key))
        except (ValueError, TypeError) as err:
            raise CloudCamResponseError("The camera gave no usable key") from err
        ours = PrivateKey.generate()
        nonce = random_bytes(Box.NONCE_SIZE)
        sealed = Box(ours, camera_key).encrypt(text.encode(), nonce)
        body = (
            f"{bytes(ours.public_key).hex()}\n{nonce.hex()}\n{sealed.ciphertext.hex()}\n"
        )
        await self._request(
            "POST",
            PATH_WIFI,
            content=body.encode(),
            content_type=CONTENT_TYPE_TEXT,
            expected=HTTPStatus.ACCEPTED,
        )

    async def add_wifi(
        self, wifi: CloudCamWifi, ssid: str, wpa2_key_hex: str, country: str | None
    ) -> None:
        """Have the camera store a network beside those it has.

        wifi is what get_wifi() just returned: its key seals the request, and
        its "seq" ties the request to the list as it is now (the camera
        refuses one made for an earlier state). wpa2_key_hex comes from
        wpa2_key(): the password itself is not sent. The camera only says
        that it has received the request; what became of it shows in
        get_wifi() once "seq" has changed.
        """
        text = f"add\n{wifi.seq}\n{ssid.encode().hex()}\n{wpa2_key_hex}"
        if country:
            text += f"\n{country}"
        await self._wifi_request(wifi.key, text)

    async def remove_wifi(self, wifi: CloudCamWifi, ssid_hex: str) -> None:
        """Have the camera forget one stored entry of a network (name in hexadecimal)."""
        await self._wifi_request(wifi.key, f"remove\n{wifi.seq}\n{ssid_hex}")

    async def get_update_state(self) -> CloudCamUpdateState:
        """Read what the camera's updater is doing and what it did last."""
        data = await self._get_json(PATH_UPDATE)
        try:
            return CloudCamUpdateState(
                state=str(data["state"]),
                detail=str(data.get("detail", "")),
                name=str(data.get("name", "")),
                seq=int(data.get("seq", 0)),
                last_name=str(data.get("last_name", "")),
                last_slot=str(data.get("last_slot", "")),
                last_result=str(data.get("last_result", "")),
            )
        except (KeyError, TypeError, ValueError) as err:
            raise CloudCamResponseError(
                f"Unexpected answer from {PATH_UPDATE}"
            ) from err

    async def send_update(self, update_file: bytes) -> None:
        """Hand the camera a signed update file.

        The camera only says that it has received it. Whether it installs
        it shows in get_update_state() afterwards: wait for "seq" to change.
        """
        # Log in afresh with a small request first: the upload then carries a
        # login the camera accepts, and the file is sent only once.
        self._auth = self._new_auth()
        await self.get_status()
        await self._request(
            "POST",
            PATH_UPDATE,
            content=update_file,
            content_type=CONTENT_TYPE_BINARY,
            timeout=UPLOAD_TIMEOUT,
            expected=HTTPStatus.ACCEPTED,
        )

    async def identify(self) -> None:
        """Flash the front light for a few seconds."""
        await self._request("POST", PATH_IDENTIFY)

    async def stop(self) -> None:
        """Stop the sound that is playing, if any."""
        await self._request("POST", PATH_STOP)
