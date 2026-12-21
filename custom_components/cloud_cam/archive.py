"""A camera's clips, kept in Home Assistant.

The camera keeps its clips of motion on its own storage, a small flash chip
that wears with every write and goes with the camera if the camera is lost.
From firmware with api 14 on, the camera's setting "Record to" says where its
clips go, and this module is the "collector" that setting speaks of:

- camera: nothing is done here.
- both: each finished clip is copied into Home Assistant's media folder. The
  copies on the camera stay; the camera's own ring clears them in its time.
- collector (shown as "Home Assistant"): the camera keeps a clip in its
  memory only, and here it is fetched and then deleted from the camera, so
  that the camera's storage is not written at all. While Home Assistant
  cannot be reached the camera records to its storage after all (unless its
  fallback is switched off); those clips are fetched and deleted in the same
  way once Home Assistant is back.

A clip is deleted from the camera only once its file is complete on this
side. The archive is a ring of its own: a size and an age, both options of
the camera's entry. A clip is an MP4 file under its camera's name for it,
with a small picture beside it, in a folder of the media directory, where
the Media browser shows it and where nothing of the configuration's backup
to git reaches.

Which clips have been taken is remembered for as long as the camera still
has them, so that a copy the ring here has dropped is not fetched again.
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, time
from typing import TYPE_CHECKING, Final

from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .api import (
    CLIP_IN_MEMORY,
    CLIP_NAME_RE,
    COLLECTOR_SECONDS_MAX,
    RECORD_TO_BOTH,
    RECORD_TO_COLLECTOR,
    CloudCamClip,
    CloudCamError,
    CloudCamResponseError,
    first_picture_end,
)
from .const import (
    ARCHIVE_DIR,
    ARCHIVE_FOLDER_ID_DIGITS,
    ARCHIVE_FOLDER_PREFIX,
    CLIP_THUMBNAIL_WIDTH,
    COLLECTOR_READS,
    COLLECTOR_SECONDS_AT_LEAST,
    CONF_ARCHIVE_DAYS,
    CONF_ARCHIVE_SIZE,
    DEFAULT_ARCHIVE_DAYS,
    DEFAULT_ARCHIVE_SIZE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
)
from .picture import async_jpeg, async_jpeg_of_file
from .remux import UNFINISHED_SUFFIX, async_remux

if TYPE_CHECKING:
    from .coordinator import CloudCamConfigEntry, CloudCamCoordinator

CLIP_SUFFIX: Final = ".mp4"
PICTURE_SUFFIX: Final = ".jpg"
SECONDS_PER_DAY: Final = 24 * 60 * 60
BYTES_PER_GIGABYTE: Final = 1024 * 1024 * 1024
# A clip that could not be fetched or made into a file is tried this often,
# once at each read of the camera, and then left alone.
TAKE_ATTEMPTS: Final = 3
# Fetching clips shares the camera with everything else: after this part of
# the time between two reads of the camera the rest waits for the next read.
TAKE_SHARE_OF_INTERVAL: Final = 0.5
# What is remembered between starts of Home Assistant.
STORE_VERSION: Final = 1


@dataclass(frozen=True, slots=True)
class ArchivedClip:
    """A clip in the archive: its name, its start, and the bytes of its files."""

    name: str
    start: int
    size: int


def archive_folder(camera_id: str) -> str:
    """Return the name of a camera's folder: the name the camera gives itself."""
    return f"{ARCHIVE_FOLDER_PREFIX}{camera_id[-ARCHIVE_FOLDER_ID_DIGITS:]}"


def archive_directory(hass: HomeAssistant, camera_id: str) -> Path:
    """Return the folder of a camera's clips inside Home Assistant's media directory."""
    media = hass.config.media_dirs.get("local") or next(
        iter(hass.config.media_dirs.values()), hass.config.path("media")
    )
    return Path(media) / ARCHIVE_DIR / archive_folder(camera_id)


def archived_clip_path(directory: Path, name: str) -> Path:
    """Return where a clip's MP4 file lies in a camera's folder."""
    return directory / f"{name}{CLIP_SUFFIX}"


def archived_picture_path(directory: Path, name: str) -> Path:
    """Return where a clip's small picture lies in a camera's folder."""
    return directory / f"{name}{PICTURE_SUFFIX}"


def collects(record_to: str | None) -> bool:
    """Return whether the camera's clips are to be kept here."""
    return record_to in (RECORD_TO_COLLECTOR, RECORD_TO_BOTH)


def removes_from_camera(clip: CloudCamClip, record_to: str | None) -> bool:
    """Return whether a clip is deleted from the camera once it is kept here.

    Clips in the camera's memory always: they are there for nothing else. Of
    those on its storage only when clips are meant to be kept here alone.
    """
    return record_to == RECORD_TO_COLLECTOR or clip.where == CLIP_IN_MEMORY


def clips_to_take(
    clips: tuple[CloudCamClip, ...] | list[CloudCamClip],
    record_to: str | None,
    taken: set[str],
    failed: dict[str, int],
    now: int,
    days: int,
) -> list[CloudCamClip]:
    """Return the clips to fetch from the camera, oldest first.

    Not those that were taken before, those that failed too often, or those
    older than the archive keeps anything.
    """
    oldest = now - days * SECONDS_PER_DAY
    return sorted(
        (
            clip
            for clip in clips
            if (collects(record_to) or clip.where == CLIP_IN_MEMORY)
            and clip.name not in taken
            and failed.get(clip.name, 0) < TAKE_ATTEMPTS
            and clip.start >= oldest
        ),
        key=lambda clip: clip.start,
    )


def clips_to_drop(
    clips: list[ArchivedClip], limit: int, now: int, days: int
) -> list[ArchivedClip]:
    """Return the archived clips to delete: those too old, then the oldest over the limit.

    The newest clip stays even when it alone is over the limit.
    """
    oldest = now - days * SECONDS_PER_DAY
    by_age = sorted(clips, key=lambda clip: clip.start)
    drop = [clip for clip in by_age if clip.start < oldest]
    kept = [clip for clip in by_age if clip.start >= oldest]
    total = sum(clip.size for clip in kept)
    while len(kept) > 1 and total > limit:
        total -= kept[0].size
        drop.append(kept.pop(0))
    return drop


def read_archive(directory: Path) -> list[ArchivedClip]:
    """Return the clips in a camera's folder, newest first. Blocking."""
    clips = []
    try:
        files = list(directory.iterdir())
    except OSError:
        return []
    for path in files:
        match = CLIP_NAME_RE.fullmatch(path.stem)
        if path.suffix != CLIP_SUFFIX or match is None:
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        with suppress(OSError):
            size += archived_picture_path(directory, path.stem).stat().st_size
        clips.append(ArchivedClip(path.stem, int(match.group(1)), size))
    return sorted(clips, key=lambda clip: clip.start, reverse=True)


def tidy_archive(
    directory: Path, limit: int, now: int, days: int
) -> list[ArchivedClip]:
    """Delete what the archive no longer keeps; return what is left. Blocking.

    Also clears away files that were never finished.
    """
    clips = read_archive(directory)
    dropped = clips_to_drop(clips, limit, now, days)
    for clip in dropped:
        for path in (
            archived_clip_path(directory, clip.name),
            archived_picture_path(directory, clip.name),
        ):
            with suppress(OSError):
                path.unlink()
    with suppress(OSError):
        for path in directory.glob(f"*{UNFINISHED_SUFFIX}"):
            with suppress(OSError):
                path.unlink()
    gone = {clip.name for clip in dropped}
    return [clip for clip in clips if clip.name not in gone]


def _keep_picture(picture: Path, jpeg: bytes) -> None:
    """Write a clip's picture beside its file."""
    with suppress(OSError):
        beside = picture.with_suffix(UNFINISHED_SUFFIX)
        beside.write_bytes(jpeg)
        beside.replace(picture)


async def async_archived_picture(
    hass: HomeAssistant, directory: Path, name: str
) -> Path | None:
    """Return the picture of a kept clip, made from the clip if it has none yet.

    None if the clip is not kept, or no picture can be made of it.
    """
    picture = archived_picture_path(directory, name)
    if await hass.async_add_executor_job(picture.is_file):
        return picture
    clip = archived_clip_path(directory, name)
    if not await hass.async_add_executor_job(clip.is_file):
        return None
    jpeg = await async_jpeg_of_file(hass, clip, CLIP_THUMBNAIL_WIDTH, None)
    if jpeg is None:
        return None
    await hass.async_add_executor_job(_keep_picture, picture, jpeg)
    return picture if await hass.async_add_executor_job(picture.is_file) else None


def _store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, list[str]]]:
    """Return where the names of the clips taken from one camera are remembered."""
    return Store(hass, STORE_VERSION, f"{DOMAIN}.archive.{entry_id}")


async def async_forget(hass: HomeAssistant, entry_id: str) -> None:
    """Forget which clips were taken from a camera that is removed.

    The clips themselves stay where they are: they are the owner's files.
    """
    await _store(hass, entry_id).async_remove()


class CloudCamArchive:
    """The clips of one camera, kept in Home Assistant."""

    # Bytes and clips in the archive; None until it has been looked at.
    used: int | None = None
    count: int | None = None

    def __init__(
        self,
        hass: HomeAssistant,
        entry: CloudCamConfigEntry,
        coordinator: CloudCamCoordinator,
    ) -> None:
        """Set up the archive of one camera."""
        self.hass = hass
        self._entry = entry
        self._coordinator = coordinator
        self.directory = archive_directory(hass, coordinator.info.id)
        self._store = _store(hass, entry.entry_id)
        self._taken: set[str] = set()
        self._failed: dict[str, int] = {}
        self._task: asyncio.Task[None] | None = None

    @property
    def limit(self) -> int:
        """Return the bytes the archive may take."""
        return round(
            self._entry.options.get(CONF_ARCHIVE_SIZE, DEFAULT_ARCHIVE_SIZE)
            * BYTES_PER_GIGABYTE
        )

    @property
    def days(self) -> int:
        """Return the days a clip is kept."""
        return int(self._entry.options.get(CONF_ARCHIVE_DAYS, DEFAULT_ARCHIVE_DAYS))

    @property
    def _interval(self) -> int:
        """Return the seconds between two reads of the camera."""
        return int(self._entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))

    def collector_seconds(self) -> int:
        """Return for how long the camera is told that a collector is there.

        A few reads' worth, so that one missed read does not send the
        camera's clips to its storage.
        """
        return min(
            COLLECTOR_SECONDS_MAX,
            max(COLLECTOR_SECONDS_AT_LEAST, COLLECTOR_READS * self._interval),
        )

    async def async_load(self) -> None:
        """Read what was remembered, and what is in the folder."""
        data = await self._store.async_load()
        if data:
            self._taken = set(data.get("taken", []))
        await self._async_tidy()

    def _remembered(self) -> dict[str, list[str]]:
        return {"taken": sorted(self._taken)}

    @callback
    def async_start(self) -> None:
        """Look after the clips, unless that is still going on from the last read."""
        if self._task is not None and not self._task.done():
            return
        self._task = self._entry.async_create_background_task(
            self.hass, self._async_run(), f"{DOMAIN} archive {self._entry.title}"
        )

    async def async_leave(self) -> None:
        """Tell the camera that its collector goes away, if it has been told of one."""
        status = self._coordinator.data
        if status is None or not collects(status.record_to):
            return
        with suppress(CloudCamError):
            await self._coordinator.client.set_collector(0)

    async def async_tidy(self) -> None:
        """Apply the size and the age again, after one of them was changed."""
        await self._async_tidy()
        self._coordinator.async_update_listeners()

    async def _async_tidy(self) -> None:
        clips = await self.hass.async_add_executor_job(
            tidy_archive, self.directory, self.limit, int(time()), self.days
        )
        self.used = sum(clip.size for clip in clips)
        self.count = len(clips)

    async def _async_run(self) -> None:
        """Say that a collector is there, fetch what is to be fetched, tidy up."""
        coordinator = self._coordinator
        status, recording = coordinator.data, coordinator.recording
        if (
            status is None
            or recording is None
            or status.record_to is None
            # An update is being installed: the camera has other things to do.
            or coordinator.installing
        ):
            return
        record_to = status.record_to
        before = (self.used, self.count)
        client = coordinator.client
        if collects(record_to):
            try:
                await client.set_collector(self.collector_seconds())
            except CloudCamError as err:
                LOGGER.debug("The camera was not told of its collector: %s", err)
                return
        clips = recording.items
        on_camera = {clip.name for clip in clips}
        changed = not self._taken <= on_camera
        # What the camera no longer has can never be offered again.
        self._taken &= on_camera
        self._failed = {
            name: count for name, count in self._failed.items() if name in on_camera
        }
        deadline = monotonic() + self._interval * TAKE_SHARE_OF_INTERVAL
        for clip in clips_to_take(
            clips, record_to, self._taken, self._failed, int(time()), self.days
        ):
            if monotonic() > deadline:
                break
            if not await self._async_take(clip):
                self._failed[clip.name] = self._failed.get(clip.name, 0) + 1
                continue
            self._taken.add(clip.name)
            changed = True
        if record_to == RECORD_TO_COLLECTOR or any(
            clip.where == CLIP_IN_MEMORY for clip in clips
        ):
            await self._async_remove_kept(clips, record_to)
        if changed:
            # At once: with clips arriving at every read a delayed save
            # would be put off again and again.
            await self._store.async_save(self._remembered())
        await self._async_tidy()
        if (self.used, self.count) != before:
            # The archive's two sensors have something new to show.
            coordinator.async_update_listeners()

    async def _async_take(self, clip: CloudCamClip) -> bool:
        """Fetch one clip and put it into the folder; False if that fails."""
        target = archived_clip_path(self.directory, clip.name)
        if await self.hass.async_add_executor_job(target.is_file):
            return True
        try:
            h264 = await self._coordinator.client.get_clip(clip.name)
        except CloudCamError as err:
            LOGGER.debug("The clip %s could not be fetched: %s", clip.name, err)
            return False
        if len(h264) != clip.size:
            LOGGER.debug(
                "The clip %s came with %d bytes of %d", clip.name, len(h264), clip.size
            )
            return False
        if not await async_remux(self.hass, h264, clip.frame_rate, target):
            LOGGER.warning(
                "The clip %s of %s could not be made into a file",
                clip.name,
                self._entry.title,
            )
            return False
        end = first_picture_end(h264)
        jpeg = await async_jpeg(
            self.hass, h264 if end is None else h264[:end], CLIP_THUMBNAIL_WIDTH, None
        )
        if jpeg is not None:
            # Without one now, the picture is made when it is first asked for.
            await self.hass.async_add_executor_job(
                _keep_picture, archived_picture_path(self.directory, clip.name), jpeg
            )
        return True

    async def _async_remove_kept(
        self, clips: tuple[CloudCamClip, ...], record_to: str
    ) -> None:
        """Delete from the camera the clips whose files are complete here."""

        def _kept() -> list[CloudCamClip]:
            return [
                clip
                for clip in clips
                if removes_from_camera(clip, record_to)
                and archived_clip_path(self.directory, clip.name).is_file()
            ]

        for clip in await self.hass.async_add_executor_job(_kept):
            try:
                await self._coordinator.client.delete_clip(clip.name)
            except CloudCamResponseError:
                # Gone already: the camera's own ring was quicker.
                continue
            except CloudCamError as err:
                LOGGER.debug("The clip %s was not deleted: %s", clip.name, err)
                return
