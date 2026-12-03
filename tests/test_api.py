"""The client of the camera's control service, against made-up answers."""

from __future__ import annotations

import json

import httpx2
import pytest

from custom_components.cloud_cam import api
from custom_components.cloud_cam.api import (
    CloudCamAuthError,
    CloudCamClient,
    CloudCamConnectionError,
    CloudCamResponseError,
    clip_from_name,
    format_zone,
    parse_zone,
    rtsp_url,
    wpa2_key,
)

# What firmware at version 9 of the control service answers to /status.
STATUS_9 = {
    "playing": False,
    "speaker_volume": 60,
    "mic_volume": 10,
    "night_vision": "auto",
    "viewers": 2,
    "status_light": True,
    "ir_fixed": False,
    "ir_level": 50,
    "motion": False,
    "motion_sensitivity": 66,
    "motion_level": 0,
    "motion_zones": "0,0,100,20;60,50,40,50",
    "motion_zones_max": 4,
    "night": None,
    "light_level": 57,
    "flip": False,
    "mirror": True,
    "bitrate": 3146,
    "key_frame_distance": 30,
    "frame_rate": 30,
    "privacy": False,
    "light": True,
    "light_colour": "402000",
    "record": True,
    "record_space": 200,
}
# And what the first firmware answered.
STATUS_1 = {
    "playing": True,
    "speaker_volume": 70,
    "mic_volume": 6,
    "night_vision": "night",
}


def client_for(handler) -> CloudCamClient:
    """Return a client whose requests are answered by the handler."""
    return CloudCamClient(
        httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        "192.0.2.10",
        8555,
        "user",
        "made-up",
    )


def answers(routes: dict[tuple[str, str], httpx2.Response], seen: list | None = None):
    """Return a handler that answers each (method, path) as the table says."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append((request.method, request.url.path, request.content))
        return routes.get(
            (request.method, request.url.path), httpx2.Response(404, text="{}")
        )

    return handler


@pytest.mark.parametrize(
    ("text", "zone"),
    [
        ("0,0,100,25", (0, 0, 100, 25)),
        (" 60, 50 ,40,50 ", (60, 50, 40, 50)),
        ("99,99,1,1", (99, 99, 1, 1)),
    ],
)
def test_parse_zone(text: str, zone: tuple[int, int, int, int]) -> None:
    assert parse_zone(text) == zone
    assert parse_zone(format_zone(zone)) == zone


@pytest.mark.parametrize(
    "text",
    ["", "0,0,100", "0,0,100,25,1", "a,b,c,d", "0,0,0,10", "0,0,10,0", "50,0,51,10",
     "0,95,10,6", "-1,0,5,5", "0.5,0,5,5", "0;0;5;5"],
)
def test_parse_zone_refuses(text: str) -> None:
    with pytest.raises(ValueError):
        parse_zone(text)


def test_clip_from_name() -> None:
    clip = clip_from_name("1796000000-360-12000", 1_500_000)
    assert (clip.start, clip.frames, clip.milliseconds, clip.size) == (
        1796000000,
        360,
        12000,
        1_500_000,
    )
    assert clip.frame_rate == pytest.approx(30.0)
    # A clip without a length is given the usual rate, not a division by zero.
    assert clip_from_name("1796000000-0-0", 0).frame_rate == api.CLIP_FRAME_RATE_DEFAULT


@pytest.mark.parametrize(
    "name", ["", "1-2", "1-2-3-4", "a-b-c", "../x", "1-2-3.h264", "12345678901-1-1"]
)
def test_clip_from_name_refuses(name: str) -> None:
    with pytest.raises(ValueError):
        clip_from_name(name, 0)


def test_wpa2_key() -> None:
    # The test vector of IEEE 802.11i, annex H.4.
    assert (
        wpa2_key("IEEE", "password")
        == "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e"
    )


def test_rtsp_url_quotes_the_login() -> None:
    assert rtsp_url("192.0.2.10", 8554, "us er", "p@ss/w:rd") == (
        "rtsp://us%20er:p%40ss%2Fw%3Ard@192.0.2.10:8554/"
    )
    assert rtsp_url("2001:db8::1", 8554, "u", "p") == "rtsp://u:p@[2001:db8::1]:8554/"


async def test_status_of_new_firmware() -> None:
    client = client_for(answers({("GET", "/status"): httpx2.Response(200, json=STATUS_9)}))
    status = await client.get_status()
    assert status.viewers == 2
    assert status.motion_zones == ((0, 0, 100, 20), (60, 50, 40, 50))
    assert status.motion_zones_max == 4
    assert status.night is None
    assert status.light_level == 57
    assert status.mirror is True
    assert status.light_colour == (0x40, 0x20, 0x00)
    assert (status.record, status.record_space) == (True, 200)


async def test_status_of_the_first_firmware() -> None:
    client = client_for(answers({("GET", "/status"): httpx2.Response(200, json=STATUS_1)}))
    status = await client.get_status()
    assert (status.playing, status.speaker_volume, status.night_vision) == (True, 70, "night")
    # What that firmware does not report is unknown, not a guess.
    for name in ("viewers", "status_light", "ir_fixed", "motion_sensitivity", "night",
                 "light_level", "flip", "bitrate", "privacy", "light_colour",
                 "motion_zones", "record"):
        assert getattr(status, name) is None, name


@pytest.mark.parametrize(
    "broken",
    [{}, {**STATUS_9, "speaker_volume": "loud"}, {**STATUS_9, "light_colour": "red"},
     {**STATUS_9, "motion_zones": "0,0,200,20"}],
)
async def test_status_that_is_not_as_it_should_be(broken: dict) -> None:
    client = client_for(answers({("GET", "/status"): httpx2.Response(200, json=broken)}))
    with pytest.raises(CloudCamResponseError):
        await client.get_status()


async def test_clips_are_sorted_and_strange_names_left_out() -> None:
    listing = {
        "clips": [
            {"name": "1796000000-360-12000", "bytes": 10},
            {"name": "1796000900-30-1000", "bytes": 20},
            {"name": "not-a-clip", "bytes": 30},
            {"name": "1795999000-90-3000", "bytes": 40},
        ],
        "used": 100,
        "space": 200,
        "record": True,
    }
    client = client_for(answers({("GET", "/clips"): httpx2.Response(200, json=listing)}))
    clips = await client.get_clips()
    assert [clip.name for clip in clips] == [
        "1796000900-30-1000",
        "1796000000-360-12000",
        "1795999000-90-3000",
    ]


async def test_a_clip_is_fetched_by_its_name_only() -> None:
    seen: list = []
    client = client_for(
        answers({("GET", "/clips/1796000000-360-12000"): httpx2.Response(200, content=b"\0\0\0\1g")}, seen)
    )
    assert await client.get_clip("1796000000-360-12000") == b"\0\0\0\1g"
    with pytest.raises(CloudCamResponseError):
        await client.get_clip("../rtsp.conf")
    assert [path for _, path, _ in seen] == ["/clips/1796000000-360-12000"]


async def test_what_is_sent_for_a_change() -> None:
    seen: list = []
    ok = httpx2.Response(200, text="ok\n")
    client = client_for(
        answers(
            {
                ("PUT", "/motion-zones"): ok,
                ("PUT", "/light-colour"): ok,
                ("PUT", "/privacy"): ok,
                ("PUT", "/bitrate"): ok,
                ("PUT", "/time"): ok,
                ("PUT", "/record"): ok,
            },
            seen,
        )
    )
    await client.set_motion_zones(((0, 0, 100, 20), (60, 50, 40, 50)))
    await client.set_motion_zones(())
    await client.set_light_colour((255, 128, 0))
    await client.set_privacy(True)
    await client.set_bitrate(1500)
    await client.set_time(1796000000)
    await client.set_record(False)
    assert seen == [
        ("PUT", "/motion-zones", b"0,0,100,20;60,50,40,50"),
        ("PUT", "/motion-zones", b""),
        ("PUT", "/light-colour", b"ff8000"),
        ("PUT", "/privacy", b"on"),
        ("PUT", "/bitrate", b"1500"),
        ("PUT", "/time", b"1796000000"),
        ("PUT", "/record", b"off"),
    ]


async def test_errors_are_told_apart() -> None:
    client = client_for(
        answers(
            {
                ("GET", "/status"): httpx2.Response(401, text="{}"),
                ("GET", "/motion"): httpx2.Response(503, text="{}"),
            }
        )
    )
    with pytest.raises(CloudCamAuthError):
        await client.get_status()
    with pytest.raises(CloudCamResponseError) as caught:
        await client.get_motion()
    assert caught.value.status == 503


async def test_a_read_is_asked_again_when_the_camera_hangs_up() -> None:
    calls = {"GET": 0, "PUT": 0}

    def handler(request: httpx2.Request) -> httpx2.Response:
        calls[request.method] += 1
        if calls[request.method] == 1:
            raise httpx2.RemoteProtocolError("Server disconnected", request=request)
        return httpx2.Response(200, text=json.dumps(STATUS_9))

    client = client_for(handler)
    assert (await client.get_status()).viewers == 2
    assert calls["GET"] == 2
    # A change is never sent twice.
    with pytest.raises(CloudCamConnectionError):
        await client.set_privacy(True)
    assert calls["PUT"] == 1


async def test_a_camera_that_keeps_hanging_up_is_an_error() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.RemoteProtocolError("Server disconnected", request=request)

    with pytest.raises(CloudCamConnectionError):
        await client_for(handler).get_status()


# What firmware at version 10 adds to /status, and its /health and /motion.
STATUS_10 = STATUS_9 | {
    "ssh": True,
    "ssh_button": False,
    "button_pressed": True,
    "watchdog": True,
    "sound_baby_cry": False,
    "sound_dog_bark": True,
    "sound_glass_break": False,
    "sound_smoke_alarm": True,
    "sound_anomaly": False,
}
HEALTH_10 = {
    "uptime": 67,
    "time": 1795997408,
    "temperature": 56.0,
    "memory_free": 208540,
    "tmp_used": 1,
    "clock_settable": True,
    "slot": "b",
    "stream_starts": 3,
    "network": "unused",
    "picture": "up",
    "wifi_restarts": 0,
    "service_restarts": 1,
    "logs_trimmed": 2,
    "restarts_in_a_row": 0,
    "watchdog_last": "nothing",
}
MOTION_10 = {
    "motion": False,
    "count": 0,
    "level": 0,
    "sensitivity": 66,
    "sounds": {
        "dog_bark": {"heard": False, "count": 0},
        "smoke_alarm": {"heard": True, "count": 7},
    },
}


async def test_version_10_maintenance_watchdog_and_sounds() -> None:
    seen: list = []
    client = client_for(
        answers(
            {
                ("GET", "/status"): httpx2.Response(200, json=STATUS_10),
                ("GET", "/health"): httpx2.Response(200, json=HEALTH_10),
                ("GET", "/motion"): httpx2.Response(200, json=MOTION_10),
                ("PUT", "/ssh"): httpx2.Response(200, text="off"),
                ("PUT", "/watchdog"): httpx2.Response(200, text="on"),
                ("PUT", "/sound-smoke-alarm"): httpx2.Response(200, text="on"),
                ("PUT", "/sound-baby-cry"): httpx2.Response(200, text="off"),
            },
            seen,
        )
    )
    status = await client.get_status()
    assert (status.ssh, status.ssh_button, status.button_pressed) == (True, False, True)
    assert status.watchdog is True
    assert status.sounds == frozenset({"dog_bark", "smoke_alarm"})
    health = await client.get_health()
    assert (health.slot, health.stream_starts, health.network, health.picture) == (
        "b",
        3,
        "unused",
        "up",
    )
    assert (health.service_restarts, health.logs_trimmed, health.restarts_in_a_row) == (
        1,
        2,
        0,
    )
    assert health.watchdog_last == "nothing"
    motion = await client.get_motion()
    assert motion.sounds is not None and set(motion.sounds) == {"dog_bark", "smoke_alarm"}
    assert motion.sounds["smoke_alarm"].heard is True
    assert motion.sounds["smoke_alarm"].count == 7
    assert motion.sounds["dog_bark"].heard is False
    seen.clear()
    await client.set_ssh(False)
    await client.set_watchdog(True)
    await client.set_sound("smoke_alarm", True)
    await client.set_sound("baby_cry", False)
    assert seen == [
        ("PUT", "/ssh", b"off"),
        ("PUT", "/watchdog", b"on"),
        ("PUT", "/sound-smoke-alarm", b"on"),
        ("PUT", "/sound-baby-cry", b"off"),
    ]
    with pytest.raises(CloudCamResponseError):
        await client.set_sound("door_bell", True)
    assert len(seen) == 4


async def test_older_firmware_and_a_silent_watchdog_leave_the_new_values_unknown() -> None:
    client = client_for(
        answers(
            {
                ("GET", "/status"): httpx2.Response(200, json=STATUS_9),
                ("GET", "/health"): httpx2.Response(
                    200,
                    json=HEALTH_10
                    | {"slot": None, "network": None, "restarts_in_a_row": None},
                ),
                ("GET", "/motion"): httpx2.Response(
                    200, json=MOTION_10 | {"sounds": None}
                ),
            }
        )
    )
    status = await client.get_status()
    assert (status.ssh, status.watchdog, status.sounds) == (None, None, None)
    health = await client.get_health()
    assert (health.slot, health.network, health.restarts_in_a_row) == (None, None, None)
    assert (await client.get_motion()).sounds is None


async def test_version_11_the_second_stream() -> None:
    seen: list = []
    info = {
        "id": "a0b1c2d3e4f5",
        "name": "cloudcam-d3e4f5",
        "model": "PB04JL",
        "firmware": "bench27",
        "rtsp_port": 8554,
        "rtsp_second_path": "/sub",
        "api": 11,
    }
    status = STATUS_10 | {
        "second_stream": True,
        "second_size": "1280x720",
        "second_frame_rate": 10,
        "second_bitrate": 800,
    }
    client = client_for(
        answers(
            {
                ("GET", "/info"): httpx2.Response(200, json=info),
                ("GET", "/status"): httpx2.Response(200, json=status),
                ("PUT", "/second-stream"): httpx2.Response(200, text="on"),
                ("PUT", "/second-size"): httpx2.Response(200, text="640x360"),
                ("PUT", "/second-frame-rate"): httpx2.Response(200, text="5"),
                ("PUT", "/second-bitrate"): httpx2.Response(200, text="300"),
            },
            seen,
        )
    )
    assert (await client.get_info()).rtsp_second_path == "/sub"
    read = await client.get_status()
    assert (read.second_stream, read.second_size) == (True, "1280x720")
    assert (read.second_frame_rate, read.second_bitrate) == (10, 800)
    seen.clear()
    await client.set_second_stream(True)
    await client.set_second_size("640x360")
    await client.set_second_frame_rate(5)
    await client.set_second_bitrate(300)
    assert seen == [
        ("PUT", "/second-stream", b"on"),
        ("PUT", "/second-size", b"640x360"),
        ("PUT", "/second-frame-rate", b"5"),
        ("PUT", "/second-bitrate", b"300"),
    ]
    with pytest.raises(CloudCamResponseError):
        await client.set_second_size("1920x1080")
    assert len(seen) == 4


def test_the_second_streams_address() -> None:
    assert rtsp_url("192.0.2.10", 8554, "user", "p@ss/word", "/sub") == (
        "rtsp://user:p%40ss%2Fword@192.0.2.10:8554/sub"
    )
    assert rtsp_url("192.0.2.10", 8554, "user", "made-up").endswith(":8554/")


async def test_version_12_sound_advance() -> None:
    seen: list = []
    client = client_for(
        answers(
            {
                ("GET", "/status"): httpx2.Response(
                    200, json=STATUS_10 | {"sound_advance": 90}
                ),
                ("PUT", "/sound-advance"): httpx2.Response(200, text="120"),
            },
            seen,
        )
    )
    assert (await client.get_status()).sound_advance == 90
    seen.clear()
    await client.set_sound_advance(120)
    assert seen == [("PUT", "/sound-advance", b"120")]


def test_restart_wanted_only_when_discovery_lacks_our_service() -> None:
    from types import SimpleNamespace

    from homeassistant.components.zeroconf.const import DATA_DISCOVERY

    from custom_components.cloud_cam.const import ZEROCONF_TYPE
    from custom_components.cloud_cam.restart import discovery_ready

    def hass_with(types):
        return SimpleNamespace(data={DATA_DISCOVERY: SimpleNamespace(zeroconf_types=types)})

    # Installed since the start: Home Assistant is not looking for cameras.
    assert discovery_ready(hass_with({"_other._tcp.local.": []})) is False
    assert discovery_ready(hass_with({ZEROCONF_TYPE: []})) is True
    # Nothing to go by: nobody is asked to restart.
    assert discovery_ready(SimpleNamespace(data={})) is None
    assert discovery_ready(SimpleNamespace(data={DATA_DISCOVERY: object()})) is None


async def test_version_13_the_release_number() -> None:
    info = {
        "id": "a0b1c2d3e4f5",
        "name": "cloudcam-d3e4f5",
        "model": "PB04JL",
        "firmware": "bench100",
        "version": "1.0",
        "rtsp_port": 8554,
        "rtsp_second_path": "/sub",
        "api": 13,
    }
    client = client_for(answers({("GET", "/info"): httpx2.Response(200, json=info)}))
    got = await client.get_info()
    assert (got.firmware, got.version, got.release) == ("bench100", "1.0", "1.0")
    # before 1.0 there is no number, or an empty one: the image's name stands in
    for older in ({"version": ""}, {}):
        answer = {k: v for k, v in info.items() if k != "version"} | older | {"firmware": "bench28"}
        client = client_for(answers({("GET", "/info"): httpx2.Response(200, json=answer)}))
        got = await client.get_info()
        assert (got.version, got.release) == (None, "bench28")


async def test_health_says_how_much_storage_is_free_from_firmware_1_8_on() -> None:
    newer = HEALTH_10 | {"storage_free": 448996, "storage_size": 499656}
    client = client_for(answers({("GET", "/health"): httpx2.Response(200, json=newer)}))
    health = await client.get_health()
    assert (health.storage_free, health.storage_size) == (448996, 499656)
    # older firmware does not say, and a camera that cannot ask says null
    for older in (HEALTH_10, HEALTH_10 | {"storage_free": None, "storage_size": None}):
        client = client_for(answers({("GET", "/health"): httpx2.Response(200, json=older)}))
        health = await client.get_health()
        assert (health.storage_free, health.storage_size) == (None, None)
