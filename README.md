# Amazon Cloud Cam integration for Home Assistant

A local Home Assistant integration for an Amazon Cloud Cam (model PB04JL) that
runs custom local firmware.

Amazon shut down the Cloud Cam's cloud service in 2022, and the stock camera
has no local access. This integration talks only to the custom firmware's own
services on your network: an RTSP stream and a small HTTP control service.
**Without that firmware it does nothing.**

The firmware, and how a camera is converted to it, is in
[amazon-cloud-cam-firmware](https://github.com/NuckOfChorris/amazon-cloud-cam-firmware).

Nothing leaves your network. The integration reads the camera's settings and
shows them; it changes a setting only when you change an entity or call an
action.

## What it provides

One device per camera, with these entities:

| Entity | Type | What it does |
| --- | --- | --- |
| (the device name) | Camera | Live picture and sound, still pictures, talking through the camera (see below). Turning the camera off is the same as switching Privacy on. With firmware at version 8, still pictures come from the camera's latest key frame and no longer keep the stream open |
| Speaker | Media player | Plays media and text-to-speech through the camera's speaker |
| Speaker volume | Number | 0 to 100 |
| Microphone sensitivity | Number | How much the microphone is amplified, 0 to 12. Higher picks up quieter sounds and more background noise |
| Night vision | Select | Automatic, Day or Night |
| Stream in use | Binary sensor | On while something is taking the camera's stream; the attribute `viewers` says how many |
| Status light | Switch | Whether the front light shows that the stream is in use |
| Identify | Button | Flashes the front light for ten seconds |
| Fixed infrared brightness | Switch | Off: the camera sets the brightness of its infrared LEDs itself at night. On: they are held at the level below |
| Infrared brightness | Number | 0 to 100 %, used while the switch above is on; 0 keeps the LEDs off (useful behind glass) |
| Firmware | Update | The firmware the camera runs, by its release number (1.0 and later; older firmware shows its image's name, such as `bench28`); installs an update file you have uploaded (see below) |
| Motion | Binary sensor | On while something moves in the picture; the camera decides, and holds it for ten seconds after the last movement |
| Motion sensitivity | Number | 0 to 100: 0 switches the detector off, 33 is low, 66 medium, 100 high |
| Motion level | Sensor | How much moves, 0 to about 250, as the camera's detector measures it |
| Privacy | Switch | On: no picture and no microphone (see below) |
| Record motion | Switch | On: the camera keeps a clip of every movement on its own storage (see Recording below) |
| Recording space | Number | How much of the camera's own storage its clips of motion may fill, 20 to 400 MB (200 to begin with). When that is full the oldest clips are deleted to make room for new ones |
| Recording space used | Sensor | How much of **Recording space** the clips on the camera take now, in the same megabytes |
| Clips | Sensor | How many clips the camera keeps |
| Record to | Select | Firmware 1.11 and later. Where clips of motion are kept: **Camera storage**, **Home Assistant** or **Both** (see Keeping clips in Home Assistant below) |
| Fall back to camera storage | Switch | Firmware 1.11 and later. With **Record to** on Home Assistant: on (as it is to begin with), the camera records to its own storage while Home Assistant is away and hands the clips over afterwards; off, clips wait in the camera's memory whether or not anyone fetches them |
| Recording memory | Number | Firmware 1.11 and later. How much of the camera's memory clips may take while they wait for Home Assistant, 16 to 64 MB (32 to begin with) |
| Archive size | Number | How much room the clips kept in Home Assistant may take for this camera, in GB (1 to begin with). When that is full the oldest are deleted |
| Archive age limit | Number | After how many days a clip kept in Home Assistant is deleted (365 to begin with), if the size limit has not removed it before |
| Archive used | Sensor | How much room this camera's clips take in Home Assistant, in MB |
| Archived clips | Sensor | How many of this camera's clips Home Assistant keeps |
| Night vision active | Binary sensor | On while the picture is in night vision, whoever chose it |
| Illuminance | Sensor | The camera's light sensor, in lux |
| Front light | Light | The front light as a small lamp, in any colour and brightness |
| Siren | Siren | A siren, an alarm or a chime from the camera's speaker |
| Flip picture, Mirror picture | Switch | Upside down, left to right. Both together turn the picture half round, for a camera hung from a ceiling |
| Bitrate | Number | How much data a second the video may take, in kbit/s, 200 to 8000. The camera's encoder aims for it when the picture is busy and stays well below it when little moves. Higher: a sharper picture when things move, larger clips, more for the Wi-Fi to carry. Lower: the opposite, with blocks showing in movement first |
| Frame rate | Number | Frames a second, 1 to 30 |
| Key frame distance | Number | How often the video carries a complete picture (a key frame); the frames between only describe what changed. In frames, 5 to 300; 30 to begin with, which at 30 frames a second is one a second. Smaller: a viewer gets a picture sooner after opening the stream and a glitch clears sooner, at the cost of quality for the same bitrate. Larger: better quality or less data, but a slower start |
| Temperature, Last restart | Sensor | Diagnostics: the camera's board temperature, and when it last started |
| Signal strength, Wi-Fi network | Sensor | Diagnostics: the camera's Wi-Fi |
| Free memory, RAM disk used | Sensor | Diagnostics, disabled until you enable them |
| Sound advance | Number | Milliseconds by which the camera marks the stream's sound earlier, 0 to 500; 90 to begin with. Raise it if sound comes after the picture, lower it if it comes before |
| Second stream | Switch | On: the camera also serves a small copy of its picture (see The second stream below) |
| Small stream | Camera | That small picture, with sound; unavailable while **Second stream** is off |
| Second stream size, frame rate, bitrate | Select, Number | 640 x 360 or 1280 x 720; 1 to 15 frames a second; 100 to 2000 kbit/s |
| Listen for baby cry, dog bark, glass break, smoke alarm, unusual sound | Switch | Which kinds of sound the camera listens for (see Sounds below). All off to begin with |
| Baby cry, Dog bark, Glass break, Smoke alarm, Unusual sound | Binary sensor | On while the camera hears that kind of sound, and for ten seconds after; *Unknown* while it does not listen for it |
| Problem | Binary sensor | Diagnostics: on when the camera is not well (see Looking after itself below) |
| Self-recovery | Switch | On (as it should stay): the camera gets itself out of trouble. It restarts Wi-Fi when it has had no network for 5 minutes, its control service when that stops answering, and itself when the network, the service or the picture stays away longer. Off: it only reports. For fault-finding |
| Maintenance access (SSH) | Switch | Whether the camera's SSH server runs (see below) |
| Stream starts | Sensor | Diagnostics: how often the camera's stream has started since the camera did |
| Storage written | Sensor | Diagnostics, firmware 1.7 and later: how much has been written to the camera's storage. The camera counts from its start; Home Assistant's statistics add the starts up, so a week or a month shows how hard the firmware is on the chip |
| Storage free | Sensor | Diagnostics, firmware 1.8 and later: how much room is left on the camera's own storage for its settings and clips. The camera has about 500 MB of it; **Recording space** says how much of that the clips may take |
| Storage life used | Sensor | Diagnostics: the storage chip's own estimate of its wear, in per cent. Only on cameras whose chip gives one (newer kinds of eMMC); on the others the sensor is not made |
| Firmware slot, Last self-recovery action | Sensor | Diagnostics, disabled until you enable them |

Entity IDs follow the name you give the device.

Entities appear only when the camera's firmware has them. By version of its
control service: Stream in use, Status light and Identify from 2, Firmware
from 3, the two infrared entities from 4, the two Wi-Fi sensors from 5,
Motion, Motion sensitivity and Motion level from 6, and everything from
Privacy down in the table from 7; motion zones and stream-free still
pictures need 8, recording 9, the last five rows of the table 10, and the
three rows about the second stream 11, **Sound advance** 12, and the seven
rows from **Record to** to **Archived clips** 14. With older firmware they are simply not created; after a firmware update the integration sets the camera up again and
they appear.

### The front light

| Light | Meaning |
| --- | --- |
| Off | Running, nobody is taking the stream |
| Steady blue | The stream is in use |
| Red and green, flashing | A fault: no picture from the camera's video chip, or no network address |
| White, flashing | Identify |
| Blue, flashing | Starting |
| Blue and green, slow pulse | No login yet: waiting to be claimed |
| White, flashing, while the button is held | Keep holding to ten seconds for a reset |
| White, flashing, three seconds | The button was pressed three times: maintenance access is on for an hour |
| Steady red | Privacy: picture and microphone are off |
| Any steady colour | The **Front light** entity is on. It takes the place of "stream in use"; faults, privacy and identify still show |

"In use" means a client is connected to the stream. Home Assistant is such a
client whenever the picture is open somewhere, and for a short while after it
is closed. **Stream in use** is read with the camera's other values, so it can
lag by the polling interval.

## Requirements

- Home Assistant 2026.11 or newer
- A Cloud Cam PB04JL running the custom local firmware, on the same subnet as
  Home Assistant
- The user name and password set in that firmware

## Installation

Through [HACS](https://hacs.xyz), as a custom repository:

1. In HACS, open the menu and choose **Custom repositories**.
2. Add `https://github.com/NuckOfChorris/amazon-cloud-cam-integration` with the
   type **Integration**.
3. Find **Cloud Cam** in HACS and download it.
4. Restart Home Assistant. HACS does not ask for this after a first install,
   and until it is done no camera is found by itself. If you forget, the
   integration offers the restart when you add a camera by hand, and puts
   a repair under **Settings > System > Repairs**.

## Setup

The camera announces itself on the network, so Home Assistant finds it on its
own: under **Settings > Devices & services** a discovered **Cloud Cam**
appears. Choose **Add** and enter the camera's user name and password once.

If it is not discovered, choose **Add integration**, pick **Cloud Cam** and
enter the camera's address (for example `192.0.2.10`), the port of its control
service (8555 unless you changed it), and the login.

If the camera's address changes later, the integration follows it through
discovery. The address and the login can also be changed by hand with
**Reconfigure** on the integration entry. **Configure** opens a menu:

- **Settings**: how often the camera's values are read (30 seconds unless
  changed), how often it is asked about motion (2 seconds), how long the
  siren sounds when no duration is given (30 seconds), and whether Home
  Assistant keeps the camera's clock right.
- **Motion zones**: areas of the picture in which the camera ignores motion,
  drawn on its picture or typed (see Motion below).
- **Upload a firmware file**, **Add a Wi-Fi network**, **Remove a Wi-Fi
  network**: see the sections below. Each is offered only if the camera's
  firmware supports it.

## Motion

The camera runs its own motion detector on analysis data that its video chip
produces for every frame, so it costs the camera almost nothing and Home
Assistant does not have to decode any video. The **Motion** sensor turns on
within a second or so of movement (Home Assistant asks every 2 seconds) and
off ten seconds after the last movement. Tune it with **Motion sensitivity**.
The detector ignores the moment the camera switches between day and night
vision. While the detector is not running (for example during a restart of
the stream) the sensor shows *Unknown*.

To keep a road, a tree in the wind or a television from setting it off,
give the camera up to four **motion zones** to ignore. **Configure > Motion
zones** has a link, **Draw the zones on the camera's picture**: it opens a
page that shows the picture as it is now. Drag on the picture to draw a
zone, drag a zone to move it, drag its corners and edges to change its size,
then **Save**. It works with a mouse and with a finger. The page also shows
what the detector sees at the moment, so a zone can be tried at once: save
it, move where it is, and the level should stay low.

The page is for administrators and is at `/cloud-cam-zones` in your Home
Assistant (with one camera it opens that camera, with several it asks
which). The zones can still be typed in the dialog: each is a rectangle in
per cent of the picture, written as `left, top, width, height`, so `0, 0,
100, 25` is the top quarter. The **Motion level** sensor shows how much the
detector sees, which helps when choosing zones and a sensitivity.

Motion is not object recognition: it cannot tell a person from a cat or a
moving shadow. Use it as a trigger, or pair the camera with an NVR such as
Frigate for person, pet or vehicle detection.

## Recording

With **Record motion** on, the camera itself keeps a clip of every movement:
from the key frame just before the movement until ten seconds after it, two
minutes a clip at most, in full resolution and without sound. The clips are
on the camera's own storage, so they are made whether or not Home Assistant,
the network or the Wi-Fi is there at that moment.

They appear in Home Assistant's **Media** browser under **Cloud Cam**, one
folder per camera, newest first, each with a small picture of how it begins.
For that picture Home Assistant fetches only the start of the clip, the first
time the clip is shown, and keeps the picture. The clip itself is fetched
from the camera and put into an MP4 file when you open it; nothing is encoded
again.

The clips take as much of the camera's storage as **Recording space** says
(200 MB to begin with, which is roughly half an hour of busy daylight
picture); when that is used up the oldest clips are deleted. Use **Motion
zones** and **Motion sensitivity** to decide what counts as movement.

### Keeping clips in Home Assistant

With firmware 1.11 and later, **Record to** says where the clips are kept.
**Record motion** stays the switch for recording as a whole.

| Record to | What the camera does | What Home Assistant does |
|---|---|---|
| Camera storage | Records to its own storage, as described above | Nothing: clips are played from the camera |
| Home Assistant | Records into its memory and writes nothing to its storage | Fetches each finished clip, keeps it, and deletes it from the camera |
| Both | Records to its own storage, as described above | Copies each finished clip and leaves the camera's copy alone |

The clips Home Assistant keeps are MP4 files with a small picture each, in
`cloud_cam/cloudcam-<last six of the camera's id>/` under Home Assistant's
media folder (`/media` on Home Assistant OS). They are ordinary files: they
can be copied, and they stay when the camera is away, is replaced or is
removed from Home Assistant. The **Media** browser shows them together with
whatever is still on the camera, one list per camera, newest first.

**Archive size** and **Archive age limit** say how much is kept, per camera:
when the clips take more room than the size, the oldest are deleted, and a
clip older than the age limit is deleted whatever room there is. The newest
clip is never deleted for room alone. Both can be changed at any time.

Clips are fetched in the background each time Home Assistant reads the
camera (every 30 seconds unless you changed it), oldest first, so a clip is
in Home Assistant within a minute or so of its end. A clip counts as kept
once its whole file is here; only then is anything deleted from the camera.

What to know about **Home Assistant** as the place:

- The camera holds clips in memory until they are fetched: at most
  **Recording memory**, and one clip at most half of that, so a long event
  becomes several clips that follow each other without a gap. Clips still in
  memory are lost if the camera restarts or loses power.
- Home Assistant tells the camera that it is there each time it reads it.
  When that stops (Home Assistant restarting, the network down), the camera
  records to its own storage instead, and Home Assistant fetches those clips
  when it is back. **Fall back to camera storage** switches this off; clips
  then stay in memory, and the oldest go when it is full.
- Clips that are on the camera's storage when you choose **Home Assistant**
  are fetched as well and then deleted from the camera. Choose **Both** if
  the camera should keep its copies.
- Home Assistant's own backups include the media folder only if you tell
  them to.

With older firmware the three camera-side entities are not created and
clips stay on the camera, as before.

## Privacy

**Privacy** on (or the camera entity turned off) ends the camera's stream and
keeps it ended: nothing on the camera reads the picture or the microphone,
the stream's port is closed, and the front light is steady red. Motion, night
vision and the light level show *Unknown* meanwhile. The speaker, the siren
and all settings go on working. Switching it off brings the picture back in
about ten seconds.

The setting is stored on the camera, so it survives a restart of the camera
and of Home Assistant. A firmware update is refused while it is on: the
camera only keeps new firmware once it has seen it work, picture included.

## The second stream

The camera's own stream is 1920 x 1080 at 30 frames a second, which is more
than a detector such as Frigate wants to decode all day, and more than a
dashboard with several cameras needs. With **Second stream** on, the camera
encodes the same view a second time, small, and serves it beside the first:

- in Home Assistant as the **Small stream** camera entity;
- for anything else at `rtsp://<user>:<password>@<camera>:8554/sub`, with the
  camera's login. The full stream stays at `rtsp://...:8554/`.

**Second stream size** (640 x 360 or 1280 x 720), **frame rate** (1 to 15,
5 to begin with) and **bitrate** (100 to 2000 kbit/s, 300 to begin with) can
be changed while it runs. It carries the same sound and has a key frame every
two seconds. Up to 10 frames a second were seen to leave the full stream at
its 30; at 30 both drop to about 24.

Switching **Second stream** on or off restarts the camera's stream, about
ten seconds without picture. Motion detection, clips and still pictures go on
using the full stream.

For Frigate, the two addresses go in as the `record` and the `detect` input
of one camera:

```yaml
cameras:
  hall:
    ffmpeg:
      inputs:
        - path: rtsp://USER:PASSWORD@CAMERA:8554/
          roles: [record]
        - path: rtsp://USER:PASSWORD@CAMERA:8554/sub
          roles: [detect]
    detect:
      width: 640
      height: 360
      fps: 5
```

## Sounds

The camera can listen for five kinds of sound with a detector that is part
of its original software: **baby cry**, **dog bark**, **glass break**,
**smoke alarm**, and **unusual sound** (anything out of the ordinary for the
room). Switch on the ones you want with the **Listen for ...** switches; the
binary sensor of the same name is then on while the camera hears that sound
and for ten seconds after it, and its attribute `count` says how often it has
begun since the camera's stream started.

- All five are off to begin with, and the detector then does not run at all.
- **Every change of one of the switches restarts the camera's stream**, which
  costs about ten seconds of picture. The detector cannot be told a new
  choice while it runs.
- Listening costs the camera some of its processor: about a sixth more for
  two kinds, about double for all five.
- The sounds are read with the motion state, every two seconds unless you
  changed **Motion polling interval**.
- The detector does not hear what the camera's own speaker plays.

```yaml
automation:
  - alias: "Smoke alarm heard in the hall"
    triggers:
      - trigger: state
        entity_id: binary_sensor.hall_camera_smoke_alarm
        to: "on"
    actions:
      - action: notify.notify
        data:
          message: "The hall camera hears a smoke alarm."
```

## Looking after itself

From version 10 of its control service a camera restarts what stays away,
with no help from Home Assistant:

| What stays away | First | Then |
| --- | --- | --- |
| A network address | after 5 minutes: Wi-Fi is started again | after 15 minutes: the camera restarts |
| An answer from its control service | after 10 minutes: the service is started again | after 20 minutes: the camera restarts |
| The picture (with Privacy off) | | after 15 minutes: the camera restarts |

Each restart in a row doubles the wait before the next (15, 30, 60, 120
minutes, then every 4 hours), so a router that is switched off does not make
the camera restart all day. Ten quiet minutes set that back. **Self-recovery**
off stops all of it, for looking at a camera in trouble.

**Problem** is on when the camera reports no picture or no network address,
when its storage has stopped answering (firmware 1.6 and later look once a
minute, and restart the camera after five minutes of silence),
when it has restarted itself and not yet had ten quiet minutes, when its
board is as hot as **Problem: temperature from**, or when its RAM disk is as
full as **Problem: RAM disk used from** (both under **Configure >
Settings**; 75 degrees and 80 per cent unless you change them). Its attribute
`reasons` lists which, and `last_action` is the last thing the camera did
about it, in its own words.

## Maintenance access

The camera has an SSH server for its administrator. It takes one key and no
password, and that key gives complete control of the camera, past everything
else that protects it. **Maintenance access (SSH)** switches the server off:
it then does not run, and open sessions are ended.

With it off there is still a way in for somebody who is at the camera: **three
brief presses of its button within three seconds** switch the server on for
one hour (the light flashes white for three seconds, and the switch's
attribute `on_by_button` is true meanwhile).

A reset by the button puts the setting back to what the firmware starts with.

## Talking through the camera

The camera's stream has a channel back to its speaker, and Home Assistant
2026.11 can use it: switch on **Two-way audio** under **Settings > System >
Labs**, open the camera's picture (the dialog, not just a card), and use
**Start talking**.

What it needs:

- The picture must be playing over WebRTC, which Home Assistant's built-in
  go2rtc provides. If it falls back to HLS, the button is disabled.
- The browser only hands over the microphone on a secure connection. The
  iPhone app (2026.10.3 or later) works over plain `http://` on your network;
  the Android app and desktop browsers need Home Assistant opened over
  `https://`.

Sound in that direction is telephone quality (8 kHz), one talker at a time.
For announcements, the **Speaker** and text-to-speech need none of this.

## Siren

The **Siren** entity plays one of three sounds through the camera's speaker:
`siren` (a rising wail), `alarm` (two tones in turn) or `chime` (two notes,
once). Home Assistant makes the sound and sends it; nothing is stored on the
camera.

```yaml
action: siren.turn_on
target:
  entity_id: siren.front_door_siren
data:
  tone: alarm
  duration: 20
  volume_level: 0.8
```

Without `duration` the siren sounds for the time set in the options;
`siren.turn_off` stops it. The longest sound is four minutes.

## The camera's clock

The camera has no clock that keeps time while it is off, and it asks nobody
on the internet. Unless you switch it off in the options, Home Assistant sets
the camera's clock whenever it is more than five seconds out.

## Firmware updates

Firmware for these cameras is built and signed by you, with the firmware
project's tools (`update_sign.py` makes a `.ccupdate` file). To install one:

1. **Configure > Upload a firmware file** and choose the `.ccupdate` file.
   Home Assistant keeps it (in `cloud_cam/firmware.ccupdate` in its
   configuration folder); nothing is sent to a camera yet. One uploaded file
   serves all your cameras.
2. Every camera that runs an older firmware now shows an update under its
   **Firmware** entity, with the release's notes if the file carries them
   (files made by `update_sign.py` from firmware 1.7 on do). Press
   **Install** there.

A file that is older than what a camera runs is not offered to it. The
cameras refuse such a file themselves unless their button was pressed in the
last five minutes; going back is done with the firmware project's
`update_send.py`, at the camera.

The camera checks the file's signature itself and refuses anything not signed
with your update key: the camera's login alone cannot install firmware. It
writes the new firmware to its spare slot, restarts into it on trial, and
confirms it once it works (picture, a network address, and a login accepted,
which Home Assistant's own polling provides). That takes about a minute and a
half. If the new firmware does not work, the camera returns to the old one by
itself (after three attempts of five minutes each) and the install ends with
an error that says so. A refused file ends with the camera's reason.

Uploading a file with an older firmware works the same way: the update entity
offers whatever was uploaded last if it differs from what the camera runs.
From version 10 of its control service the camera **refuses firmware older
than the one it runs**, so that an old file with a known fault cannot be put
back by somebody who has the login. To go back all the same, press the
camera's button once and install within five minutes; the install's error
says so when it is refused.

## Wi-Fi

The camera remembers up to four Wi-Fi networks and joins whichever is in
range, preferring the one stored last. **Configure > Add a Wi-Fi network**
stores another one beside those it has; nothing is removed, so a typing
mistake cannot cut the camera off. That is also how to move the camera to a
new network without a cable: add the new network while the camera is still
reachable over the old one, switch routers, and remove the old network
afterwards if you like. A phone's hotspot stored as a second network is a
useful way back in should the main network ever disappear.

The password is turned into the network's WPA2 key inside Home Assistant and
sent to the camera encrypted (NaCl box, to a key the camera makes at every
start); the password itself is neither sent nor stored. WPA2 networks only.

**Remove a Wi-Fi network** makes the camera forget one. Do not remove the
network it is connected through unless another stored network is in range.

## A camera without a login: claiming

A camera that has no login yet (new, or reset) pulses its light blue and green
and is discovered with a **Claim** step in place of the login boxes:

1. Press the button on the camera briefly. It now accepts a claim for five
   minutes.
2. Press **Submit** in Home Assistant.

Home Assistant makes up a long random login, hands it to the camera and keeps
it; there is no password to type. The login is encrypted on its way (NaCl
`crypto_box`), so somebody merely listening on your network cannot read it.
It is not protected against somebody who can alter traffic on your network
during those five minutes, and the camera's stream and control service
themselves are plain, unencrypted traffic on your network.

**Reset:** hold the camera's button for ten seconds (the light flashes white
from two seconds on). The camera forgets its login and its settings and is
unclaimed again; Home Assistant then asks to claim it again. Its firmware and
its stored Wi-Fi network are not touched.

## Text-to-speech

Point the `tts.speak` action at the camera's speaker. As an automation action:

```yaml
action: tts.speak
target:
  entity_id: tts.piper
data:
  media_player_entity_id: media_player.front_door_speaker
  message: "Someone is at the front door."
```

Replace `tts.piper` with your own text-to-speech entity and
`media_player.front_door_speaker` with your camera's speaker entity.

## Playing sounds

The speaker also plays media from the media browser or the
`media_player.play_media` action. Home Assistant converts the sound before
sending it, and a few limits apply:

- The camera plays one sound at a time. A new sound replaces one that is still
  playing.
- A sound is cut off after 4 minutes.
- To play one sound at its own volume without changing the speaker volume, add
  `extra: {volume: 40}` (0 to 100) to the `media_player.play_media` action.

## Tests

`tests/` holds tests that need Home Assistant installed but no camera and no
running instance: the client's reading of the camera's answers (new firmware
and old), what it sends for a change, the built-in sounds, the update file's
header. Run them with `python -m pytest`. The workflow in `.github/` runs
them on every push, together with Home Assistant's own checks (hassfest) and
the HACS check.

## Support

This is free and stays free. If it was useful to you, you can
[buy me a coffee](https://buymeacoffee.com/webbthings).

## Not affiliated with Amazon

This project is not affiliated with, endorsed by or supported by Amazon.
"Amazon" and "Cloud Cam" are trademarks of their owner.
