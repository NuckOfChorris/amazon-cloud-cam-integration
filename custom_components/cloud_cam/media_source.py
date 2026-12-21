"""Media source for the Cloud Cam integration: the clips a camera has recorded.

A camera with recording switched on keeps clips of motion (plain H.264,
exactly its stream's data), and Home Assistant can keep them for it
(archive.py). Here both appear in the media browser as one list, one folder
per camera, newest first, each with a small picture of how it begins. A clip
that Home Assistant keeps is played from its file, whether the camera is
there or not; one that only the camera has is fetched from it and put into
an MP4 file when somebody opens it.
"""

from __future__ import annotations

from homeassistant.components.media_player import MediaClass, MediaType
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import CLIP_NAME_RE, CloudCamClip, CloudCamError, clip_from_name
from .archive import archive_directory, read_archive
from .clips import CLIP_MIME_TYPE, clip_thumbnail_url, clip_url
from .const import API_WITH_CLIPS, DOMAIN

MILLISECONDS = 1000


async def async_get_media_source(hass: HomeAssistant) -> CloudCamMediaSource:
    """Set up the media source."""
    return CloudCamMediaSource(hass)


def _title(clip: CloudCamClip) -> str:
    """Return when a clip began, in local time, and how long it is."""
    began = dt_util.as_local(dt_util.utc_from_timestamp(clip.start))
    return f"{began:%Y-%m-%d %H:%M:%S} ({round(clip.milliseconds / MILLISECONDS)} s)"


def _records(entry: ConfigEntry) -> bool:
    """Return whether a camera is set up and its firmware records."""
    return (
        entry.state is ConfigEntryState.LOADED
        and entry.runtime_data.info.api >= API_WITH_CLIPS
    )


class CloudCamMediaSource(MediaSource):
    """The clips of motion that the cameras keep, and those kept for them."""

    name = "Cloud Cam"

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the media source."""
        super().__init__(DOMAIN)
        self.hass = hass

    async def _async_archived(self, entry: ConfigEntry) -> list[str]:
        """Return the names of the clips Home Assistant keeps for a camera."""
        if not entry.unique_id:
            return []
        clips = await self.hass.async_add_executor_job(
            read_archive, archive_directory(self.hass, entry.unique_id)
        )
        return [clip.name for clip in clips]

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Return where a clip can be played from."""
        entry_id, _, name = (item.identifier or "").partition("/")
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if (
            entry is None
            or entry.domain != DOMAIN
            or not CLIP_NAME_RE.fullmatch(name)
            or not (_records(entry) or name in await self._async_archived(entry))
        ):
            raise Unresolvable("No such clip")
        return PlayMedia(clip_url(entry_id, name), CLIP_MIME_TYPE)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """Return the cameras, or one camera's clips."""
        entries = self.hass.config_entries.async_entries(DOMAIN)
        if not item.identifier:
            return BrowseMediaSource(
                domain=DOMAIN,
                identifier=None,
                media_class=MediaClass.DIRECTORY,
                media_content_type=MediaType.VIDEO,
                title=self.name,
                can_play=False,
                can_expand=True,
                children_media_class=MediaClass.DIRECTORY,
                children=[
                    BrowseMediaSource(
                        domain=DOMAIN,
                        identifier=entry.entry_id,
                        media_class=MediaClass.DIRECTORY,
                        media_content_type=MediaType.VIDEO,
                        title=entry.title,
                        can_play=False,
                        can_expand=True,
                    )
                    for entry in entries
                    if _records(entry) or await self._async_archived(entry)
                ],
            )
        entry = next(
            (entry for entry in entries if entry.entry_id == item.identifier), None
        )
        if entry is None:
            raise Unresolvable("No such camera")
        names = set(await self._async_archived(entry))
        if _records(entry):
            try:
                names.update(
                    clip.name for clip in await entry.runtime_data.client.get_clips()
                )
            except CloudCamError as err:
                # What Home Assistant keeps is shown without the camera.
                if not names:
                    raise Unresolvable(
                        f"The camera did not give its clips: {err}"
                    ) from err
        elif not names:
            raise Unresolvable("No such camera")
        clips = sorted(
            (clip_from_name(name, 0) for name in names),
            key=lambda clip: clip.start,
            reverse=True,
        )
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=entry.entry_id,
            media_class=MediaClass.DIRECTORY,
            media_content_type=MediaType.VIDEO,
            title=entry.title,
            can_play=False,
            can_expand=True,
            children_media_class=MediaClass.VIDEO,
            children=[
                BrowseMediaSource(
                    domain=DOMAIN,
                    identifier=f"{entry.entry_id}/{clip.name}",
                    media_class=MediaClass.VIDEO,
                    media_content_type=CLIP_MIME_TYPE,
                    title=_title(clip),
                    can_play=True,
                    can_expand=False,
                    thumbnail=clip_thumbnail_url(entry.entry_id, clip.name),
                )
                for clip in clips
            ],
        )
