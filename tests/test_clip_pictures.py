"""The small picture of a clip: finding the first picture, fetching only that much."""

from __future__ import annotations

import os
from pathlib import Path

import httpx2
import pytest

from custom_components.cloud_cam import api, clips
from custom_components.cloud_cam.api import (
    CloudCamAuthError,
    CloudCamClient,
    CloudCamResponseError,
    first_picture_end,
)

CLIP = "1796000000-360-12000"


def client_for(handler) -> CloudCamClient:
    """Return a client whose requests are answered by the handler."""
    return CloudCamClient(
        httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        "192.0.2.10",
        8555,
        "user",
        "made-up",
    )


# Kinds of H.264 units, as the first byte behind a start code.
SPS, PPS, KEY_SLICE, SLICE, SEI = 0x67, 0x68, 0x65, 0x41, 0x06
LONG, SHORT = bytes([0, 0, 0, 1]), bytes([0, 0, 1])


def unit(kind: int, length: int = 40, start: bytes = LONG) -> bytes:
    """Return one unit behind a start code, filled with what is no start code."""
    return start + bytes([kind]) + bytes([0x55]) * length


def test_the_first_picture_ends_where_the_second_begins() -> None:
    first = unit(SPS) + unit(PPS) + unit(KEY_SLICE, 500)
    assert first_picture_end(first + unit(SLICE) + unit(SLICE)) == len(first)
    # start codes of three bytes
    first = unit(SPS, start=SHORT) + unit(PPS, start=SHORT) + unit(KEY_SLICE, 500, SHORT)
    assert first_picture_end(first + unit(SLICE, start=SHORT)) == len(first)
    # a key frame in several slices, and other units before it
    first = unit(SEI) + unit(SPS) + unit(PPS) + unit(KEY_SLICE) + unit(KEY_SLICE) + unit(KEY_SLICE)
    assert first_picture_end(first + unit(SEI) + unit(SLICE)) == len(first)
    # the next key frame's parameter sets end it as well
    first = unit(SPS) + unit(PPS) + unit(KEY_SLICE)
    assert first_picture_end(first + unit(SPS) + unit(PPS) + unit(KEY_SLICE)) == len(first)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        unit(SPS) + unit(PPS),
        unit(SPS) + unit(PPS) + unit(KEY_SLICE, 500),
        # a start code whose unit has not arrived yet says nothing
        unit(SPS) + unit(PPS) + unit(KEY_SLICE, 500) + LONG,
        unit(SPS) + unit(PPS) + unit(KEY_SLICE, 500) + bytes([0, 0]),
        # no key frame: nothing to wait for the end of
        unit(SLICE) + unit(SLICE),
    ],
)
def test_no_end_while_the_first_picture_is_not_all_there(data: bytes) -> None:
    assert first_picture_end(data) is None


def test_the_end_is_found_however_the_data_is_cut() -> None:
    """Whatever arrives so far never gives a wrong end, and all of it gives the right one."""
    first = unit(SPS) + unit(PPS) + unit(KEY_SLICE, 300)
    data = first + unit(SLICE, 100)
    for cut in range(len(data) + 1):
        assert first_picture_end(data[:cut]) in (None, len(first))
    assert first_picture_end(data[: len(first) + len(LONG) + 1]) == len(first)


def clip_in_parts(parts: list[bytes], taken: list[int]):
    """Return a handler that answers the clip in these parts, noting each one taken."""

    async def body():
        for number, part in enumerate(parts):
            taken.append(number)
            yield part

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert (request.method, request.url.path) == ("GET", f"/clips/{CLIP}")
        return httpx2.Response(200, content=body())

    return handler


async def test_only_the_start_of_a_clip_is_read() -> None:
    first = unit(SPS) + unit(PPS) + unit(KEY_SLICE, 3000)
    parts = [first[:1000], first[1000:] + unit(SLICE, 2000)] + [unit(SLICE, 2000)] * 50
    taken: list[int] = []
    client = client_for(clip_in_parts(parts, taken))
    assert await client.get_clip_first_picture(CLIP) == first
    # the rest of the clip was never asked of the camera
    assert taken == [0, 1]


async def test_a_clip_of_one_picture_is_all_first_picture() -> None:
    whole = unit(SPS) + unit(PPS) + unit(KEY_SLICE, 3000)
    client = client_for(clip_in_parts([whole[:500], whole[500:]], []))
    assert await client.get_clip_first_picture(CLIP) == whole


async def test_a_clip_without_a_first_picture_is_given_up(monkeypatch) -> None:
    monkeypatch.setattr(api, "CLIP_START_MAX_BYTES", 5000)
    taken: list[int] = []
    client = client_for(clip_in_parts([unit(SLICE, 2000)] * 50, taken))
    with pytest.raises(CloudCamResponseError):
        await client.get_clip_first_picture(CLIP)
    assert len(taken) < 5


async def test_a_clips_start_is_asked_by_a_clips_name_only() -> None:
    seen: list = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        return httpx2.Response(404, text="{}")

    client = client_for(handler)
    with pytest.raises(CloudCamResponseError):
        await client.get_clip_first_picture("../rtsp.conf")
    assert seen == []
    with pytest.raises(CloudCamResponseError) as refused:
        await client.get_clip_first_picture(CLIP)
    assert refused.value.status == 404
    assert seen == [f"/clips/{CLIP}"]


async def test_a_refused_login_is_said_as_such() -> None:
    client = client_for(lambda request: httpx2.Response(401, text="{}"))
    with pytest.raises(CloudCamAuthError):
        await client.get_clip_first_picture(CLIP)


def test_addresses_of_a_clip_and_its_picture() -> None:
    assert clips.clip_url("entry", CLIP) == f"/api/cloud_cam/clip/entry/{CLIP}.mp4"
    assert (
        clips.clip_thumbnail_url("entry", CLIP)
        == f"/api/cloud_cam/clip_thumbnail/entry/{CLIP}.jpg"
    )


def test_pictures_and_clips_are_pruned_apart(tmp_path: Path) -> None:
    """Each kind keeps its own number of files, the newest ones."""
    for number in range(6):
        for suffix in (clips.CLIP_SUFFIX, clips.THUMBNAIL_SUFFIX):
            path = tmp_path / f"entry-{number}{suffix}"
            path.write_bytes(b"x")
            os.utime(path, (1000 + number, 1000 + number))
    keep = tmp_path / f"entry-0{clips.THUMBNAIL_SUFFIX}"
    clips._prune(keep, 3)
    left = sorted(path.name for path in tmp_path.iterdir())
    # of the pictures: the kept one and the two newest others; every clip
    assert left == sorted(
        [f"entry-{n}{clips.CLIP_SUFFIX}" for n in range(6)]
        + [f"entry-{n}{clips.THUMBNAIL_SUFFIX}" for n in (0, 4, 5)]
    )
