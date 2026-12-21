"""The camera's clips kept in Home Assistant: what the camera says, what is taken, what is dropped."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from custom_components.cloud_cam import archive
from custom_components.cloud_cam.api import (
    CLIP_IN_MEMORY,
    CLIP_ON_STORAGE,
    RECORD_TO_BOTH,
    RECORD_TO_CAMERA,
    RECORD_TO_COLLECTOR,
    CloudCamClient,
    CloudCamResponseError,
    clip_from_name,
)
from custom_components.cloud_cam.archive import (
    ArchivedClip,
    archive_directory,
    archive_folder,
    clips_to_drop,
    clips_to_take,
    collects,
    read_archive,
    removes_from_camera,
    tidy_archive,
)

DAY = archive.SECONDS_PER_DAY
NOW = 1_796_000_000
# What firmware at version 14 of the control service adds to /status.
STATUS_14 = {
    "playing": False,
    "speaker_volume": 60,
    "mic_volume": 10,
    "night_vision": "auto",
    "record": True,
    "record_space": 200,
    "record_to": "collector",
    "record_fallback": True,
    "record_memory": 32,
}
LISTING_14 = {
    "clips": [
        {"name": "1796000000-360-12000", "bytes": 1_500_000, "where": "storage"},
        {"name": "1796000100-30-1000", "bytes": 100_000, "where": "memory"},
        {"name": "not a clip", "bytes": 1, "where": "memory"},
    ],
    "used": 1_500_000,
    "space": 200,
    "record": True,
    "memory_used": 100_000,
    "memory_space": 32,
    "record_to": "collector",
    "record_fallback": True,
    "collector": True,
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


def clip(start: int, where: str | None = CLIP_ON_STORAGE, size: int = 1000):
    """Return a clip of the camera's that began at the given second."""
    return clip_from_name(f"{start}-30-1000", size, where)


async def test_status_says_where_clips_go() -> None:
    client = client_for(lambda request: httpx2.Response(200, json=STATUS_14))
    status = await client.get_status()
    assert (status.record_to, status.record_fallback, status.record_memory) == (
        "collector",
        True,
        32,
    )


async def test_status_of_older_firmware_says_nothing_of_it() -> None:
    older = {
        key: value
        for key, value in STATUS_14.items()
        if key not in ("record_to", "record_fallback", "record_memory")
    }
    client = client_for(lambda request: httpx2.Response(200, json=older))
    status = await client.get_status()
    assert (status.record_to, status.record_fallback, status.record_memory) == (
        None,
        None,
        None,
    )


async def test_the_listing_says_where_each_clip_lies() -> None:
    client = client_for(lambda request: httpx2.Response(200, json=LISTING_14))
    recording = await client.get_recording()
    assert (recording.clips, recording.used, recording.memory_used) == (
        2,
        1_500_000,
        100_000,
    )
    # newest first, and what is no clip left out
    assert [(item.name, item.where, item.size) for item in recording.items] == [
        ("1796000100-30-1000", CLIP_IN_MEMORY, 100_000),
        ("1796000000-360-12000", CLIP_ON_STORAGE, 1_500_000),
    ]
    assert [item.where for item in await client.get_clips()] == [
        CLIP_IN_MEMORY,
        CLIP_ON_STORAGE,
    ]


async def test_the_listing_of_older_firmware() -> None:
    listing = {
        "clips": [{"name": "1796000000-360-12000", "bytes": 1_500_000}],
        "used": 1_500_000,
        "space": 200,
        "record": True,
    }
    client = client_for(lambda request: httpx2.Response(200, json=listing))
    recording = await client.get_recording()
    assert recording.memory_used is None
    assert [item.where for item in recording.items] == [None]


@pytest.mark.parametrize("listing", [{"clips": [7], "used": 0}, {"clips": 7, "used": 0}])
async def test_a_listing_that_is_not_one_is_refused(listing: dict) -> None:
    client = client_for(lambda request: httpx2.Response(200, json=listing))
    with pytest.raises(CloudCamResponseError):
        await client.get_recording()
    with pytest.raises(CloudCamResponseError):
        await client.get_clips()


async def test_what_is_sent_for_the_archive() -> None:
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.method, request.url.path, request.content))
        return httpx2.Response(200, text="ok\n")

    client = client_for(handler)
    await client.set_record_to(RECORD_TO_COLLECTOR)
    await client.set_record_to(RECORD_TO_BOTH)
    await client.set_record_fallback(False)
    await client.set_record_memory(48)
    await client.set_collector(90)
    await client.set_collector(0)
    await client.delete_clip("1796000000-360-12000")
    assert seen == [
        ("PUT", "/record-to", b"collector"),
        ("PUT", "/record-to", b"both"),
        ("PUT", "/record-fallback", b"off"),
        ("PUT", "/record-memory", b"48"),
        ("PUT", "/collector", b"90"),
        ("PUT", "/collector", b"0"),
        ("DELETE", "/clips/1796000000-360-12000", b""),
    ]


async def test_what_is_never_sent() -> None:
    seen = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        return httpx2.Response(200, text="ok\n")

    client = client_for(handler)
    with pytest.raises(CloudCamResponseError):
        await client.set_record_to("nowhere")
    for seconds in (5, 3601, -1):
        with pytest.raises(CloudCamResponseError):
            await client.set_collector(seconds)
    for name in ("../rtsp.conf", "1796000000", "a-b-c", ""):
        with pytest.raises(CloudCamResponseError):
            await client.delete_clip(name)
    assert seen == []


async def test_a_clip_that_is_gone_cannot_be_deleted() -> None:
    client = client_for(lambda request: httpx2.Response(404, text="{}"))
    with pytest.raises(CloudCamResponseError):
        await client.delete_clip("1796000000-360-12000")


def test_the_folder_is_named_as_the_camera_names_itself() -> None:
    assert archive_folder("a0b1c2d3e4f5") == "cloudcam-d3e4f5"
    hass = SimpleNamespace(
        config=SimpleNamespace(
            media_dirs={"local": "/media"}, path=lambda *parts: "/config/media"
        )
    )
    assert archive_directory(hass, "a0b1c2d3e4f5") == Path(
        "/media/cloud_cam/cloudcam-d3e4f5"
    )
    # another media directory when there is no "local" one, the
    # configuration's own when there is none at all
    hass.config.media_dirs = {"recordings": "/mnt/big"}
    assert archive_directory(hass, "a0b1c2d3e4f5").parts[:3] == Path("/mnt/big").parts
    hass.config.media_dirs = {}
    assert archive_directory(hass, "a0b1c2d3e4f5") == Path(
        "/config/media/cloud_cam/cloudcam-d3e4f5"
    )


def test_who_collects() -> None:
    assert collects(RECORD_TO_COLLECTOR) and collects(RECORD_TO_BOTH)
    assert not collects(RECORD_TO_CAMERA) and not collects(None)


def test_which_clips_are_taken() -> None:
    old, mid, new = clip(NOW - 300), clip(NOW - 200), clip(NOW - 100, CLIP_IN_MEMORY)
    clips = (new, old, mid)
    # with clips kept on the camera alone, only what waits in its memory
    assert clips_to_take(clips, RECORD_TO_CAMERA, set(), {}, NOW, 365) == [new]
    assert clips_to_take(clips, None, set(), {}, NOW, 365) == [new]
    # otherwise all of them, the oldest first
    for mode in (RECORD_TO_COLLECTOR, RECORD_TO_BOTH):
        assert clips_to_take(clips, mode, set(), {}, NOW, 365) == [old, mid, new]
    # not what was taken before, even if its file here is gone since
    assert clips_to_take(clips, RECORD_TO_BOTH, {mid.name}, {}, NOW, 365) == [old, new]
    # not what failed as often as it is tried
    failed = {old.name: archive.TAKE_ATTEMPTS, mid.name: archive.TAKE_ATTEMPTS - 1}
    assert clips_to_take(clips, RECORD_TO_BOTH, set(), failed, NOW, 365) == [mid, new]


def test_a_clip_older_than_the_archive_keeps_is_not_taken() -> None:
    ancient = clip(NOW - 3 * DAY)
    edge = clip(NOW - 2 * DAY)
    fresh = clip(NOW - DAY)
    assert clips_to_take((ancient, edge, fresh), RECORD_TO_BOTH, set(), {}, NOW, 2) == [
        edge,
        fresh,
    ]


def test_what_is_deleted_from_the_camera() -> None:
    stored, waiting = clip(NOW), clip(NOW, CLIP_IN_MEMORY)
    older_firmware = clip(NOW, None)
    # kept here alone: everything goes once it is here
    assert removes_from_camera(stored, RECORD_TO_COLLECTOR)
    assert removes_from_camera(waiting, RECORD_TO_COLLECTOR)
    # kept in both places: the camera's own stay, what waits in its memory goes
    assert not removes_from_camera(stored, RECORD_TO_BOTH)
    assert removes_from_camera(waiting, RECORD_TO_BOTH)
    assert not removes_from_camera(stored, RECORD_TO_CAMERA)
    assert removes_from_camera(waiting, RECORD_TO_CAMERA)
    assert not removes_from_camera(older_firmware, RECORD_TO_BOTH)


def kept(start: int, size: int) -> ArchivedClip:
    return ArchivedClip(f"{start}-30-1000", start, size)


def test_the_ring_drops_the_oldest() -> None:
    clips = [kept(NOW - 10, 400), kept(NOW - 30, 400), kept(NOW - 20, 400)]
    assert clips_to_drop(clips, 1200, NOW, 365) == []
    assert clips_to_drop(clips, 1199, NOW, 365) == [kept(NOW - 30, 400)]
    assert clips_to_drop(clips, 400, NOW, 365) == [
        kept(NOW - 30, 400),
        kept(NOW - 20, 400),
    ]
    # the newest stays even when it alone is too much
    assert clips_to_drop(clips, 1, NOW, 365) == [
        kept(NOW - 30, 400),
        kept(NOW - 20, 400),
    ]
    assert clips_to_drop([], 1, NOW, 365) == []


def test_age_drops_whatever_the_ring_allows() -> None:
    clips = [kept(NOW - 3 * DAY - 1, 10), kept(NOW - 3 * DAY, 10), kept(NOW - 5, 10)]
    assert clips_to_drop(clips, 10**9, NOW, 3) == [kept(NOW - 3 * DAY - 1, 10)]
    # age first, then the ring among what is left
    assert clips_to_drop(clips, 10, NOW, 3) == [
        kept(NOW - 3 * DAY - 1, 10),
        kept(NOW - 3 * DAY, 10),
    ]
    # when all are too old, all go: the newest is spared by the ring only
    assert len(clips_to_drop(clips, 10**9, NOW + 10 * DAY, 3)) == 3


def fill(folder: Path, start: int, clip_bytes: int, picture_bytes: int | None) -> str:
    name = f"{start}-30-1000"
    (folder / f"{name}.mp4").write_bytes(b"c" * clip_bytes)
    if picture_bytes is not None:
        (folder / f"{name}.jpg").write_bytes(b"p" * picture_bytes)
    return name


def test_the_folder_is_read(tmp_path: Path) -> None:
    assert read_archive(tmp_path / "not there") == []
    first = fill(tmp_path, NOW - 20, 500, 50)
    second = fill(tmp_path, NOW - 10, 300, None)
    (tmp_path / "notes.txt").write_bytes(b"not a clip")
    (tmp_path / "holiday.mp4").write_bytes(b"not one of ours")
    (tmp_path / f"{NOW}-30-1000.jpg").write_bytes(b"a picture without its clip")
    assert read_archive(tmp_path) == [
        ArchivedClip(second, NOW - 10, 300),
        ArchivedClip(first, NOW - 20, 550),
    ]


def test_tidying_deletes_clip_and_picture_and_nothing_else(tmp_path: Path) -> None:
    oldest = fill(tmp_path, NOW - 30, 500, 50)
    middle = fill(tmp_path, NOW - 20, 500, 50)
    newest = fill(tmp_path, NOW - 10, 500, 50)
    (tmp_path / "holiday.mp4").write_bytes(b"not one of ours")
    (tmp_path / f"{NOW}-30-1000.new").write_bytes(b"never finished")
    left = tidy_archive(tmp_path, 1100, NOW, 365)
    assert [item.name for item in left] == [newest, middle]
    assert sorted(path.name for path in tmp_path.iterdir()) == sorted(
        [f"{middle}.mp4", f"{middle}.jpg", f"{newest}.mp4", f"{newest}.jpg", "holiday.mp4"]
    )
    assert oldest not in {path.stem for path in tmp_path.iterdir()}
    # a day on, with clips kept for less than a day, none of ours is left
    assert tidy_archive(tmp_path, 1100, NOW + DAY, 0) == []
    assert [path.name for path in tmp_path.iterdir()] == ["holiday.mp4"]


class FakeHass:
    """Enough of Home Assistant to run a function "in the executor"."""

    async def async_add_executor_job(self, function, *args):
        return function(*args)


async def test_a_kept_clip_without_a_picture_gets_one_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hass = FakeHass()
    made = []

    async def jpeg_of_file(_hass, video, width, height):
        made.append((video.name, width, height))
        return b"a picture"

    monkeypatch.setattr(archive, "async_jpeg_of_file", jpeg_of_file)
    # not kept: nothing to make a picture of
    assert await archive.async_archived_picture(hass, tmp_path, "1796000000-30-1000") is None
    # kept with its picture: that one, untouched
    with_picture = fill(tmp_path, NOW - 20, 500, 50)
    path = await archive.async_archived_picture(hass, tmp_path, with_picture)
    assert path is not None and path.read_bytes() == b"p" * 50
    assert made == []
    # kept without: made from the file, once
    without = fill(tmp_path, NOW - 10, 300, None)
    path = await archive.async_archived_picture(hass, tmp_path, without)
    assert path == tmp_path / f"{without}.jpg" and path.read_bytes() == b"a picture"
    path = await archive.async_archived_picture(hass, tmp_path, without)
    assert made == [(f"{without}.mp4", archive.CLIP_THUMBNAIL_WIDTH, None)]
    assert not list(tmp_path.glob("*.new"))


async def test_no_picture_when_none_can_be_made(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def jpeg_of_file(_hass, video, width, height):
        return None

    monkeypatch.setattr(archive, "async_jpeg_of_file", jpeg_of_file)
    name = fill(tmp_path, NOW - 10, 300, None)
    assert await archive.async_archived_picture(FakeHass(), tmp_path, name) is None
    assert not (tmp_path / f"{name}.jpg").exists()
