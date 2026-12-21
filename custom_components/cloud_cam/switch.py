"""Switch platform for the Cloud Cam integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import SOUND_KINDS
from .const import (
    API_WITH_ARCHIVE,
    API_WITH_CLIPS,
    API_WITH_INFRARED,
    API_WITH_PICTURE,
    API_WITH_SECOND_STREAM,
    API_WITH_SOUNDS,
    API_WITH_STATUS_LIGHT,
)
from .coordinator import CloudCamConfigEntry, CloudCamCoordinator
from .entity import CloudCamEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: CloudCamConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the switches that the camera's firmware has."""
    coordinator = entry.runtime_data
    if coordinator.info.api >= API_WITH_STATUS_LIGHT:
        async_add_entities([CloudCamStatusLight(coordinator)])
    if coordinator.info.api >= API_WITH_INFRARED:
        async_add_entities([CloudCamInfraredFixed(coordinator)])
    if coordinator.info.api >= API_WITH_PICTURE:
        async_add_entities(
            [
                CloudCamPrivacy(coordinator),
                CloudCamFlip(coordinator),
                CloudCamMirror(coordinator),
            ]
        )
    if coordinator.info.api >= API_WITH_CLIPS:
        async_add_entities([CloudCamRecord(coordinator)])
    if coordinator.info.api >= API_WITH_ARCHIVE:
        async_add_entities([CloudCamRecordFallback(coordinator)])
    if coordinator.info.api >= API_WITH_SECOND_STREAM:
        async_add_entities([CloudCamSecondStream(coordinator)])
    if coordinator.info.api >= API_WITH_SOUNDS:
        async_add_entities(
            [
                CloudCamMaintenance(coordinator),
                CloudCamWatchdog(coordinator),
                *(CloudCamListenFor(coordinator, kind) for kind in SOUND_KINDS),
            ]
        )


class CloudCamSecondStream(CloudCamEntity, SwitchEntity):
    """Whether the camera serves a second, small stream beside its own.

    For a detector or a dashboard that does not want the full picture: the
    same view at 640 x 360 or 1280 x 720 and a few frames a second, as the
    "Small stream" camera entity and at its own address. Switching it on
    or off makes the camera's stream start again, about ten seconds.
    """

    _attr_translation_key = "second_stream"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "second_stream")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.second_stream

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Serve the second stream."""
        await self.coordinator.async_write(
            self.coordinator.client.set_second_stream(True)
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop serving the second stream."""
        await self.coordinator.async_write(
            self.coordinator.client.set_second_stream(False)
        )


class CloudCamMaintenance(CloudCamEntity, SwitchEntity):
    """Maintenance access: whether the camera's SSH server runs.

    It takes one key only, and that key gives complete control of the
    camera. Off, the server does not run and open sessions are ended; three
    presses of the camera's button within three seconds give one hour.
    """

    _attr_translation_key = "ssh"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "ssh")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.ssh

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return whether the button has switched it on for an hour."""
        return {"on_by_button": self.coordinator.data.ssh_button}

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the SSH server run."""
        await self.coordinator.async_write(self.coordinator.client.set_ssh(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """End the SSH server and its sessions."""
        await self.coordinator.async_write(self.coordinator.client.set_ssh(False))


class CloudCamWatchdog(CloudCamEntity, SwitchEntity):
    """Whether the camera restarts what stays away.

    On: no network address, no answer from its control service or no picture
    for a long time makes the camera start Wi-Fi, the service or itself
    again, with growing patience. Off is for looking at a camera in trouble
    without it restarting under one's hands.
    """

    _attr_translation_key = "watchdog"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "watchdog")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.watchdog

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the camera look after itself."""
        await self.coordinator.async_write(self.coordinator.client.set_watchdog(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Keep the camera from restarting anything by itself."""
        await self.coordinator.async_write(
            self.coordinator.client.set_watchdog(False)
        )


class CloudCamListenFor(CloudCamEntity, SwitchEntity):
    """Whether the camera listens for one kind of sound.

    The detector is the camera's own. Every change makes the stream start
    again, which takes about ten seconds.
    """

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator, kind: str) -> None:
        """Set up the switch."""
        super().__init__(coordinator, f"sound_{kind}")
        self._attr_translation_key = f"sound_{kind}"
        self._kind = kind

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        sounds = self.coordinator.data.sounds
        return None if sounds is None else self._kind in sounds

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Listen for this kind of sound."""
        await self.coordinator.async_write(
            self.coordinator.client.set_sound(self._kind, True)
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop listening for this kind of sound."""
        await self.coordinator.async_write(
            self.coordinator.client.set_sound(self._kind, False)
        )


class CloudCamRecordFallback(CloudCamEntity, SwitchEntity):
    """Whether clips go to the camera's storage while Home Assistant is away.

    It matters only with "Record to" at Home Assistant. On: a clip that
    begins while Home Assistant has not been heard from is written to the
    camera's storage, and Home Assistant takes it from there when it is
    back. Off: such a clip stays in the camera's memory, where the oldest
    make room for the newest and a restart of the camera loses them.
    """

    _attr_translation_key = "record_fallback"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "record_fallback")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.record_fallback

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let clips go to the camera's storage while Home Assistant is away."""
        await self.coordinator.async_write(
            self.coordinator.client.set_record_fallback(True)
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Keep clips in the camera's memory whatever happens."""
        await self.coordinator.async_write(
            self.coordinator.client.set_record_fallback(False)
        )


class CloudCamRecord(CloudCamEntity, SwitchEntity):
    """Whether the camera records clips of motion.

    On: while something moves, the picture is also written to a clip, from
    just before the movement until ten seconds after it. Where the clip goes
    is the camera's setting "Record to" (its own storage without one). The
    clips are in the media browser; the oldest make room for the newest.
    """

    _attr_translation_key = "record"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "record")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.record

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Record motion."""
        await self.coordinator.async_write(self.coordinator.client.set_record(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Stop recording motion; the clips stay."""
        await self.coordinator.async_write(self.coordinator.client.set_record(False))


class CloudCamPrivacy(CloudCamEntity, SwitchEntity):
    """Picture and microphone switched off.

    On: the camera ends its stream and starts no other, so nothing on it
    reads the picture or the microphone; its front light is steady red. The
    speaker and every setting go on working.
    """

    _attr_translation_key = "privacy"

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "privacy")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.privacy

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch picture and microphone off."""
        await self.coordinator.async_write(self.coordinator.client.set_privacy(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch picture and microphone on again."""
        await self.coordinator.async_write(self.coordinator.client.set_privacy(False))


class CloudCamFlip(CloudCamEntity, SwitchEntity):
    """The picture upside down. With "Mirror picture": turned half round, for a camera hung from a ceiling."""

    _attr_translation_key = "flip"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "flip")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.flip

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the picture upside down."""
        await self.coordinator.async_write(self.coordinator.client.set_flip(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the picture the right way up."""
        await self.coordinator.async_write(self.coordinator.client.set_flip(False))


class CloudCamMirror(CloudCamEntity, SwitchEntity):
    """The picture left to right."""

    _attr_translation_key = "mirror"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "mirror")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.mirror

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Mirror the picture."""
        await self.coordinator.async_write(self.coordinator.client.set_mirror(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Show the picture as it is."""
        await self.coordinator.async_write(self.coordinator.client.set_mirror(False))


class CloudCamStatusLight(CloudCamEntity, SwitchEntity):
    """Whether the front light shows that the stream is in use.

    Off keeps the light dark while somebody is watching; the camera still
    flashes it when something is wrong.
    """

    _attr_translation_key = "status_light"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "status_light")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.status_light

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Let the light show that the stream is in use."""
        await self.coordinator.async_write(
            self.coordinator.client.set_status_light(True)
        )

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Keep the light dark while the stream is in use."""
        await self.coordinator.async_write(
            self.coordinator.client.set_status_light(False)
        )


class CloudCamInfraredFixed(CloudCamEntity, SwitchEntity):
    """Whether the infrared LEDs are held at the level of the slider.

    Off leaves their brightness to the camera, which steps it by itself at
    night. On holds them at "Infrared brightness" whenever it is night.
    """

    _attr_translation_key = "ir_fixed"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: CloudCamCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "ir_fixed")

    @property
    def is_on(self) -> bool | None:
        """Return the camera's own setting."""
        return self.coordinator.data.ir_fixed

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Hold the infrared LEDs at the set level."""
        await self.coordinator.async_write(self.coordinator.client.set_ir_fixed(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Leave the infrared LEDs to the camera."""
        await self.coordinator.async_write(self.coordinator.client.set_ir_fixed(False))
