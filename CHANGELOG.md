# Changelog

What changed in each version of the integration. Each release on GitHub carries its part of this file, and that is what HACS shows before an update.

The camera's firmware has its own releases and its own list: see the [firmware repository](https://github.com/NuckOfChorris/amazon-cloud-cam-firmware/blob/main/CHANGELOG.md). Entities appear only when the camera's firmware has what they need, so a newer integration always works with older firmware.

## 0.18.0

21 December 2026

- **Clips can be kept in Home Assistant** (firmware 1.11 and later). A new select, **Record to**, says where clips of motion are kept: **Camera storage** (as before), **Home Assistant** or **Both**. Home Assistant fetches each finished clip in the background and keeps it as an MP4 file with a small picture in `cloud_cam/cloudcam-<last six of the camera's id>/` under its media folder.
- Set to **Home Assistant**, the camera records into its memory and writes nothing to its storage; each clip is deleted from the camera once Home Assistant has all of it. Clips already on the camera's storage are fetched and deleted too. Set to **Both**, the camera keeps its copies and clears them in its own time.
- **Fall back to camera storage** (switch, on to begin with): while Home Assistant is away the camera records to its own storage, and the clips are handed over when it is back.
- **Recording memory** (number): how much of the camera's memory clips may take while they wait, 16 to 64 MB.
- **Archive size** and **Archive age limit** (numbers): how much Home Assistant keeps per camera, 1 GB and 365 days to begin with. The oldest clips go when the size is reached, and any clip goes when it is older than the limit.
- **Archive used** and **Archived clips** (sensors).
- The **Media** browser shows one list per camera with the clips kept in Home Assistant and those still on the camera together. Kept clips play from their file, also while the camera is away.

## 0.17.0

3 December 2026

- **Storage free**, a new diagnostic sensor (firmware 1.8 and later): how much room is left on the camera's own storage, where its settings and clips are.

## 0.16.0

3 December 2026

- **Motion zones are drawn on the picture.** **Configure > Motion zones** now has a link to a page that shows the camera's picture: drag on it to draw a zone, drag a zone to move it, drag its corners and edges to change its size, then Save. Mouse or finger. The page shows what the detector sees at the moment, for trying a zone at once. Typing the numbers still works.
- **Recording space used** and **Clips**, two new sensors (firmware that records clips): how much of the recording space the clips take, and how many there are.

## 0.15.0

3 December 2026

- **Clips have pictures.** In the Media browser each clip shows a small picture of how it begins, in place of the plain icon. Home Assistant fetches only the start of a clip for it (a few hundred kilobytes, not the whole clip), the first time the clip is shown, and keeps the picture. It works with every firmware that records clips; nothing changes on the camera.

## 0.14.0

2 December 2026

- **Firmware notes.** The **Firmware** entity shows a release's notes before you install it, when the update file carries them (files made by the firmware project's `update_sign.py` from firmware 1.7 on do).
- **Older firmware is not offered.** A kept update file that is older than what a camera runs no longer shows as an update for that camera.
- **Storage written**, a new diagnostic sensor (firmware 1.7 and later): how much has been written to the camera's storage, added up by Home Assistant's statistics.
- **Storage life used**, a diagnostic sensor for cameras whose storage chip gives its own estimate of its wear. The first camera's chip is of an older kind that does not, and there the sensor is not made.
- **Problem** has a new reason, `storage_not_answering`. Firmware 1.6 reads a little of the camera's storage once a minute, says in its health report whether the storage answers, and restarts the camera when it has not answered for five minutes. With older firmware the reason never shows.
- Releases have notes: this file.

## 0.13.0

30 November 2026

- The **Firmware** update entity and the device page show the firmware's release number (1.0, 1.1 and so on). Firmware from before release 1.0 still shows its image's name, such as `bench28`.
- An uploaded firmware file is named by its release number in the messages.

## 0.12.2

30 November 2026

- The integration says which kind of device it is for (cameras), for Home Assistant's lists.
- The checks on GitHub pass (they lacked a package the tests need).

## 0.12.1

30 November 2026

- **Microphone volume** is now called **Microphone sensitivity**. An entity that already exists keeps its entity ID until you rename it.

## 0.12.0

30 November 2026

- After a first install through HACS, Home Assistant has to be restarted before it can discover cameras. The integration now says so: adding a camera by hand offers the restart, and a repair asks for it.

## 0.11.2

30 November 2026

- An icon.

## 0.11.1

30 November 2026

- Links follow the repositories' new names. No change in behaviour.

## 0.11.0

30 November 2026

- **Sound advance**: how much earlier the stream's sound is marked against the picture, for sound and picture that drift apart in a player.

## 0.10.0

30 November 2026

- **Small stream**: a second, small camera entity for dashboards and slow links, with its own size, frame rate and bit rate. Off until switched on.

## 0.9.0

30 November 2026

- Sound detection with the camera's own detector: baby cry, dog bark, glass break, smoke alarm, unusual sound. Each is a switch and a binary sensor; all are off at first.
- **Self-recovery** and **Problem**: the camera restarts what stays away (Wi-Fi, its control service, itself), and says when it is not well and why.
- **Maintenance access (SSH)** as a switch.

## 0.8.0

30 November 2026

- **Record motion** and **Recording space**: the camera keeps clips of motion itself, and they show under Media.

## 0.7.0

30 November 2026

- Motion zones: parts of the picture to ignore, set under Configure.
- Still pictures without holding the stream open.

## 0.6.0

30 November 2026

- **Privacy** (picture and microphone off; also the camera's "turn off").
- The front light as a light, and a siren.
- Picture settings: flip, mirror, bit rate, frame rate, key frame distance.
- Sensors: illuminance, motion level, temperature, last restart, Wi-Fi; **Night vision active**.
- Talking through the camera (two-way audio), and the camera's clock set by Home Assistant.

## 0.5.1

30 November 2026

- Fixes after a review.

## 0.5.0

30 November 2026

- **Motion** from the camera's own detector, with **Motion sensitivity**.
- Wi-Fi networks stored on the camera and removed from it under Configure. The password is turned into a key in Home Assistant and sent sealed; it never reaches the camera.

## 0.4.0

29 November 2026

- Firmware updates from Home Assistant: upload a signed file under Configure, then Install on the camera's **Firmware** entity.

## 0.3.0

29 November 2026

- **Fixed infrared brightness** and **Infrared brightness** for night vision.

## 0.2.0

29 November 2026

- Claiming: a camera that has no login gets one from Home Assistant after a press of its button. Nobody types a password.
- **Stream in use**, **Status light** and **Identify**.

## 0.1.0

29 November 2026

- First version: discovery, the camera with sound, the speaker as a media player (sound files and text to speech), speaker and microphone volume, night vision.
