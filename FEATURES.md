# What WindRF can do

WindRF runs on any Raspberry Pi. Each radio you add opens more of it. Nothing is required past the Pi, and
`windrf-home` shows on its Home page what your machine can do and what the rest would need.

## Features, by what you add

| You add | What it adds |
|---|---|
| **1. Any Raspberry Pi** | The window (`windrf-home`), on the Pi's own screen or from a browser on your network, signed in with a four-word code. Offline maps, downloaded once from USGS. Test for RF devices, which says what is on USB and what each board can do. The radio check (`windrf-radio-test`). Themes, keyboard control, a terminal |
| **2. An SDR** (RTL-SDR) | Planes: aircraft overhead on the offline map, with tar1090. Listen: tune anything from 24 MHz to 1.7 GHz with OpenWebRX+, here or at your desk, with your SDR++ bookmarks imported. One SDR does one of these at a time, and WindRF offers to switch |
| **3. A GPS** (through gpsd) | Where you are, on the map. Where each detection was heard, if you turn Places on. Tells a tracker that follows you from one that stays put. Your position for Meshtastic. Wardriving, with an ESP32-C5 or a FUD-Firmware board |
| **4. LoRa** (SX1262, as on the AIO v2 board) | Meshtastic, through meshtasticd: chat, and nodes that report a place on our map. Meshtastic's own map uses the offline maps. This part transmits, so it asks first |
| **5. An ESP32-C5** with Wingman, WindRF's own firmware | Detect: cameras, trackers, drones, hacker gadgets and Wi-Fi attacks, on 2.4 and 5 GHz. Tells AirTags from iPhones. Networks, Bluetooth devices, channels and deauth attacks in detail. Wardriving and WiGLE export, with a GPS |
| **6. An M5StickS3 or Cardputer ADV** with FUD-Firmware | Detect, with FUD's own verdicts: cameras, trackers, drones, hacker gadgets and deauth alarms on 2.4 GHz. It also works alone in a pocket. It says what it is and what it can do, so WindRF sets itself up. Wardriving, with a GPS on the board or the Pi: this transmits, so it asks first. A Cardputer ADV with a Pingequa Scout Cap adds 5 GHz and its own GPS to that |
| **7. An RF pack on that board** (CC1101 and nRF24) | 433 and 915 MHz detection, a check for 2.4 GHz jamming, and live 2.4 GHz, 433 MHz and 915 MHz waterfalls |

The two firmwares are not the same, and neither is tied to a chip. FUD-Firmware makes a device of its own, with a
screen, that also talks to WindRF. Wingman only feeds WindRF, and hears more of Wi-Fi and Bluetooth for it. Today's
builds: FUD on an ESP32-S3 (StickS3, Cardputer ADV), Wingman on an ESP32-C5. With both, their results merge into one list:

| | FUD-Firmware board | Wingman board | Both |
|---|---|---|---|
| Cameras, drones, hacker gadgets, trackers, deauth alarms | yes | yes | yes |
| Tells AirTags from iPhones | no | yes | yes |
| Networks, Bluetooth devices, channels, attacks in detail | no | yes | yes |
| Wardriving, with a GPS | yes, transmits | yes | yes |
| 5 GHz | wardriving, with a Scout Cap | yes | yes |
| Sub-GHz, 2.4 GHz jamming, waterfalls | with an RF pack | no | with an RF pack |
| Works alone, away from the Pi | yes | no | yes |

## Typical setups

| Setup | Has |
|---|---|
| **uConsole with the AIO v2 board** and an ESP32-C5 running Wingman on its internal USB | SDR, GPS and LoRa on board, so every row above but 6 and 7. Built and tested on this |
| ...plus an M5StickS3 or Cardputer ADV with an RF pack | Everything |
| **Raspberry Pi with an M5StickS3**, no RF pack | Rows 1 and 6: the window, maps and detection |
| **Raspberry Pi with an M5StickS3 and an RF pack** | Rows 1, 6 and 7: also sub-GHz, jamming and waterfalls |
| **Waveshare PocketTerm35** (a Pi 5 with a 640x480 touch screen) with an M5StickS3 and an RF pack | The same rows. The window fits its screen and takes touch. The install and the window are tested on it; it never has an AIO v2 board |

## Future support

Not working yet. Each would be its own piece of work.

| Setup | Would add |
|---|---|
| A Heltec V4 on USB, running Meshtastic, with its GPS | Meshtastic and a position on any Pi, without an AIO v2 board |
| An M5StickS3 or Cardputer ADV with a Grove GPS | The board's own GPS as WindRF's position, so a Pi with only that board can place detections. FUD already says when it has a GPS |
| SquachWatch-CYD on a CYD, over USB | Detection from a CYD. Needs a link added to SquachWatch-CYD, like FUD's |
| Maps outside the United States | Offline maps anywhere |

## What it is built for

1. **A small screen that is easy to read and move around in.** Keyboard first. The uConsole and its AIO v2 board come
   first. The Waveshare PocketTerm35 is next: 640x480 and a touch screen, so buttons and rows grow there, and pages
   scroll. It pairs with an M5StickS3, an RF pack and, later, a Grove GPS.
2. **Turning hardware and services on and off is easy.** Every part is a switch on the Home page, or one command.
   Nothing starts by itself.
3. **It knows about conflicts and prevents them.** Parts that need the same radio cannot run at once. WindRF says
   which one has it and offers to switch. A part that transmits asks first.
4. **Developer friendly.** Each part is one directory, with its own README, command and tests, and can be worked on
   alone. Parts talk through small documented APIs. FUD-Firmware's PC link is documented for any program to use.
5. **Low friction.** Hardware and its abilities are found by themselves wherever that is safe. FUD boards say what
   they are and what they can do, and WindRF never opens a board it already knows is something else.
