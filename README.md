# Cloud Cam for Home Assistant

A local Home Assistant integration for an Amazon Cloud Cam (model PB04JL) that
runs custom local firmware.

Amazon shut down the Cloud Cam's cloud service in 2022, and the stock camera
has no local access. This integration talks only to the custom firmware's own
services on your network: an RTSP stream and a small HTTP control service.
**Without that firmware it does nothing.**

Nothing leaves your network. The integration reads the camera's settings and
shows them; it changes a setting only when you change an entity or call an
action.

## What it provides

One device per camera, with these entities:

| Entity | Type | What it does |
| --- | --- | --- |
| (the device name) | Camera | Live picture and sound, still pictures |
| Speaker | Media player | Plays media and text-to-speech through the camera's speaker |
| Speaker volume | Number | 0 to 100 |
| Microphone volume | Number | 0 to 12 |
| Night vision | Select | Automatic, Day or Night |
| Stream in use | Binary sensor | On while something is taking the camera's stream; the attribute `viewers` says how many |
| Status light | Switch | Whether the front light shows that the stream is in use |
| Identify | Button | Flashes the front light for ten seconds |
| Fixed infrared brightness | Switch | Off: the camera sets the brightness of its infrared LEDs itself at night. On: they are held at the level below |
| Infrared brightness | Number | 0 to 100 %, used while the switch above is on; 0 keeps the LEDs off (useful behind glass) |

Entity IDs follow the name you give the device.

Stream in use, Status light and Identify need camera firmware that reports
them (control service version 2), the two infrared entities version 4; with
older firmware they are simply not created.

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
2. Add `https://github.com/NuckOfChorris/ha-cloud-cam-integration` with the
   type **Integration**.
3. Find **Cloud Cam** in HACS and download it.
4. Restart Home Assistant.

## Setup

The camera announces itself on the network, so Home Assistant finds it on its
own: under **Settings > Devices & services** a discovered **Cloud Cam**
appears. Choose **Add** and enter the camera's user name and password once.

If it is not discovered, choose **Add integration**, pick **Cloud Cam** and
enter the camera's address (for example `192.0.2.10`), the port of its control
service (8555 unless you changed it), and the login.

If the camera's address changes later, the integration follows it through
discovery. The address and the login can also be changed by hand with
**Reconfigure** on the integration entry. **Configure** sets how often the
camera's values are read (30 seconds unless changed).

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

## Not affiliated with Amazon

This project is not affiliated with, endorsed by or supported by Amazon.
"Amazon" and "Cloud Cam" are trademarks of their owner.
