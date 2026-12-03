"""Media source for the Cloud Cam integration: the clips a camera has recorded.

A camera with recording switched on keeps clips of motion on its own storage
(plain H.264, exactly its stream's data). Here they appear in the media
browser, one folder per camera, newest first, each with a small picture of
how it begins. A clip is fetched from the camera and put into an MP4 file
only when somebody opens it.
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
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .api import CLIP_NAME_RE, CloudCamClip, CloudCamError
from .clips import CLIP_MIME_TYPE, clip_thumbnail_url, clip_url
from .const import API_WITH_CLIPS, DOMAIN
from .coordinator import CloudCamConfigEntry

MILLISECONDS = 1000


async def async_get_media_source(hass: HomeAssistant) -> CloudCamMediaSource:
    """Set up the media source."""
    return CloudCamMediaSource(hass)


def _title(clip: CloudCamClip) -> str:
    """Return when a clip began, in local time, and how long it is."""
    began = dt_util.as_local(dt_util.utc_from_timestamp(clip.start))
    return f"{began:%Y-%m-%d %H:%M:%S} ({round(clip.milliseconds / MILLISECONDS)} s)"


class CloudCamMediaSource(MediaSource):
    """The clips of motion that the cameras keep."""

    name = "Cloud Cam"

    def __init__(self, hass: HomeAssistant) -> None:
        """Set up the media source."""
        super().__init__(DOMAIN)
        self.hass = hass

    def _cameras(self) -> list[CloudCamConfigEntry]:
        """Return the cameras that are set up and whose firmware records."""
        return [
            entry
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            if entry.state is ConfigEntryState.LOADED
            and entry.runtime_data.info.api >= API_WITH_CLIPS
        ]

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Return where a clip can be played from."""
        entry_id, _, name = (item.identifier or "").partition("/")
        if not CLIP_NAME_RE.fullmatch(name) or entry_id not in (
            entry.entry_id for entry in self._cameras()
        ):
            raise Unresolvable("No such clip")
        return PlayMedia(clip_url(entry_id, name), CLIP_MIME_TYPE)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """Return the cameras, or one camera's clips."""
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
                    for entry in self._cameras()
                ],
            )
        entry = next(
            (entry for entry in self._cameras() if entry.entry_id == item.identifier),
            None,
        )
        if entry is None:
            raise Unresolvable("No such camera")
        try:
            clips = await entry.runtime_data.client.get_clips()
        except CloudCamError as err:
            raise Unresolvable(f"The camera did not give its clips: {err}") from err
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
