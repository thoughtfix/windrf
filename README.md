# WindRF

**Wind, like a clock.** Power up your ClockworkPi uConsole, or another cyberdeck.

A set of radio tools for the uConsole and other Raspberry Pis. Each part stands alone, with its own command, code and
tests. `windrf-home` brings them together in one window.

The joy of WindRF is that it grows with your hardware. Each board you add opens more of it, and boards running
compatible firmware plug in over USB and say what they can do.

Version 0.52b. Early, and tested on one uConsole.

> **Not yet tested from scratch.** The installer has been run on a fresh Raspberry Pi 5, but the full suite has not
> yet been installed on a freshly formatted uConsole. Every script is still written to be safe to re-run and to
> undo: running `./install.sh` again changes nothing that is already done, and `./install.sh remove PART` takes back
> only what that part added. Use `--dry-run` to see the commands first, and keep a backup (see [INSTALL.md](INSTALL.md)).

![Home: every part, its switch, and what it needs](docs/screenshots/home.png)

## What it works with

Any Raspberry Pi with Raspberry Pi OS (trixie, 64-bit) gets:

- **The window,** on its own screen, keyboard first, with a touch layout on a touch screen, five themes and a terminal
- **Remote access:** the same window from a browser on your network, signed in with a four-word code
- **Offline maps,** downloaded once from USGS, for the map, Planes and Meshtastic. See [getting maps](windrf/maps/README.md#getting-maps)
- **Test for RF devices,** which asks every board on USB what it runs and can do, and sets it up
- **Alarms** for attacks, hacker gadgets and devices that follow you, with snooze
- **`windrf-flash`,** which writes FUD-Firmware or esp32-c5-companion to a board, and **`windrf-radio-test`,** which checks every radio

Then each piece of hardware adds more:

- **HackerGadgets AIO v2 board**, on the uConsole:
  - **SDR:** Listen, a radio from 24 MHz to 1.7 GHz, and Planes, aircraft tracking with tar1090
  - **LoRa:** Meshtastic chat, with nodes on the map. MeshCore later
  - **GPS:** wardriving, where each detection was heard (never inside the private places you set, such as home), and
    your position for the map and Meshtastic. Maps are
    downloaded once, see [getting maps](windrf/maps/README.md#getting-maps)
- **An ESP32-C5 running esp32-c5-companion:** Detect on 2.4 and 5 GHz: cameras, trackers, drones, hacker gadgets and Wi-Fi
  attacks. Tells AirTags from iPhones. Networks, Bluetooth devices and channels in detail. Wardriving and WiGLE export,
  with a GPS
- **An M5StickS3 or Cardputer ADV running FUD-Firmware 0.70b or later**, on its own: Detect with FUD's verdicts on 2.4 GHz: cameras,
  trackers, drones, hacker gadgets and deauth alarms. It also works alone in a pocket
- **...with a Pingequa RF pack** (CC1101 and nRF24): 433 and 915 MHz detection, a check for 2.4 GHz jamming, and live
  2.4 GHz, 433 MHz and 915 MHz waterfalls
- **A USB RTL-SDR**, on any Pi: Planes and Listen. Works, and needs more testing
- **A Meshtastic node on USB**, such as a Heltec V4 with a GPS: planned
- **Waveshare PocketTerm35:** the installer and a touch layout for its 640x480 screen are tested. More to come

Two firmwares:

- **[esp32-c5-companion](https://github.com/pingequalab/esp32-c5-companion)**, Pingequa's, makes an ESP32-C5 a sensor on USB. It hears the
  most of Wi-Fi and Bluetooth for WindRF, and works with Quartermaster and other programs unchanged. [companion](companion/README.md)
  has the build WindRF needs. It replaces Wingman, WindRF's own firmware up to 0.52b
- **[FUD-Firmware](https://github.com/thoughtfix/FUD-Firmware)** makes a device of its own, with a screen, that also
  talks to WindRF from 0.70b on. Built today for the ESP32-S3 (StickS3, Cardputer ADV)

| Feature | AIO v2 | ESP32-C5 board | FUD board | FUD board with RF pack | USB RTL-SDR | USB GPS |
|---|---|---|---|---|---|---|
| Detect: cameras, trackers, drones, hacker gadgets | | yes | yes | yes | | |
| 5 GHz, AirTags from iPhones, networks and Bluetooth in detail | | yes | | | | |
| 433 and 915 MHz, 2.4 GHz jamming, waterfalls | | | | yes | | |
| Planes and Listen | yes | | | | yes | |
| Meshtastic | yes | | | | | |
| Your position, and where detections were heard | yes | | | | | yes |
| Wardriving | with an ESP32-C5 or FUD board | with a GPS | with a GPS. This transmits | with a GPS. This transmits | | |

Boards and their results combine: with an ESP32-C5 and a FUD board, both feed one list. [FEATURES.md](FEATURES.md)
has the details.

## The parts

| Part | Command | Does |
|---|---|---|
| [home](windrf/home/README.md) | `windrf-home` | one window for all of it, here or from another computer |
| [fud](windrf/fud/README.md) | `windrf-fud` | spots cameras, trackers, drones, hacker gadgets and Wi-Fi attacks, also on a terminal screen |
| [backpack](windrf/backpack/README.md) | `windrf-backpack` | reads a StickS3 or Cardputer with FUD-Firmware 0.70b or later. With an RF pack: 433 MHz, jamming, waterfalls |
| [radio_test](windrf/radio_test/README.md) | `windrf-radio-test` | checks that every radio works |
| [gps](windrf/gps/README.md) | `windrf-gps` | where you are |
| [wardrive](windrf/wardrive/README.md) | `windrf-wardrive` | logs networks with their place, exports for WiGLE |
| [planes](windrf/planes/README.md) | `windrf-planes` | aircraft overhead, with tar1090 |
| [sdr](windrf/sdr/README.md) | `windrf-sdr` | listens to anything from 24 MHz to 1.7 GHz, with OpenWebRX+ |
| [mesh](windrf/mesh/README.md) | `windrf-mesh` | Meshtastic. It transmits |
| [maps](windrf/maps/README.md) | `windrf-maps` | maps without internet, for all of these |

What they stand on:

| Directory | Holds |
|---|---|
| [companion](companion/README.md) | the ESP32-C5's firmware, ready to flash, and the change WindRF makes to it |
| [windrf/core](windrf/core/README.md) | settings, power rails, the link to the sensor, and how parts talk |

[FEATURES.md](FEATURES.md) says what each piece of hardware adds. [architecture.md](architecture.md) shows how they fit together and talk.
[todo.md](todo.md) is what comes next. [field-test.md](field-test.md) is what to test out of the house.

## Screens

Home, above, opens each of these. They are in the order of its tiles. On the uConsole, 853x480, except Listen.
Network names, addresses and your own position are replaced in them.

### Detect

| | |
|---|---|
| ![Detect: what is around](docs/screenshots/detect-around.png) | ![Detect: deauth attacks](docs/screenshots/detect-attacks.png) |

### Backpack: waterfalls

| | |
|---|---|
| ![Waterfall: 433 MHz from the backpack](docs/screenshots/waterfall-433.png) | ![Waterfall: 2.4 GHz from the backpack](docs/screenshots/waterfall-24.png) |

### Map: GPS, Wardrive and Mesh

![Map: offline, with Meshtastic nodes](docs/screenshots/map.png)

### Planes

![Planes: tar1090 on the offline map](docs/screenshots/planes.png)

### Listen

![Listen: weather radio on OpenWebRX+, used from a browser on another computer](docs/screenshots/listen.png)

## Built and tested on

- ClockworkPi uConsole with a Raspberry Pi CM5 and the HackerGadgets AIO v2 board
- Seeed XIAO ESP32-C5, on the uConsole's internal USB port, with Wingman. With esp32-c5-companion: not yet
- M5StickS3 and Cardputer ADV running FUD-Firmware 0.70b, with a Pingequa RF pack
- Waveshare PocketTerm35 (a Pi 5): the installer and the window

How to install, and what each part installs: [INSTALL.md](INSTALL.md).

## Start

[INSTALL.md](INSTALL.md) has the hardware, `install.sh` for what WindRF stands on, and what to save before reinstalling.
In short: `./install.sh add basic`, or `add uconsole` on a uConsole with the AIO v2 board, then `bin/windrf-flash` for
[the StickS3](windrf/backpack/README.md), [the ESP32-C5](companion/README.md), or both. `./install.sh remove`
undoes any part.

    bin/windrf-radio-test
    bin/windrf-backpack start       # with a StickS3
    bin/windrf-fud start
    bin/windrf-fud watch
    bin/windrf-home

## Your private files

Some files say where you live or what you own. WindRF makes them in your home directory, never in this one, and they
are readable only by you. Keep them out of any repository, backup or screenshot you share. `.gitignore` lists their
names, in case a copy ends up here.

| File | Holds | Made by |
|---|---|---|
| `~/.config/windrf/ignore.txt` | your own devices, which Detect ignores: `mac ADDRESS`, `ssid NAME`, `name TEXT` | Ignore in Detect, or by hand |
| `~/.config/windrf/private-places` | where nothing is logged or kept: `LATITUDE LONGITUDE METERS` | `windrf-wardrive home`, or by hand |
| `~/.config/windrf/wardrive-skip` | networks never logged while wardriving: `mac ADDRESS`, `ssid NAME` | `windrf-wardrive home`, or by hand |
| `~/.local/share/windrf/fud.db` | detections, and where they were heard if Places is on | Detect |
| `~/.local/share/windrf/wardrive.db`, `wigle/` | your trips | Wardrive |

## Development

Working with a language model? Have it read [vibecoder_guide.md](vibecoder_guide.md) first. It is a map of the
repository for people too: where each kind of change goes, the rules that do not change, and how to send a pull request.

    ./run-tests               # every part
    ./run-tests fud core      # only these

Each part can be worked on alone:

1. A part lives in `windrf/<part>/`, with its README and tests. Its command is `bin/windrf-<part>`
2. Its README says what it does, what it needs, and what others may use from it. Reading that, and
   no other part's code, should be enough to work on something next to it
3. Parts may use each other's code. To reach a running service, use `windrf/core/service.py`

## The icon

<img src="windrf/home/web/icon.svg" width="96" alt="WindRF icon"> <img src="docs/winding-key.jpg" height="96" alt="a clock winding key">

A clock winding key, the kind that winds a mantel clock, with gears for its holes and radio waves on either side.
"Wind" as in winding a clock. The photo is by Anonimski on [Wikimedia Commons](https://commons.wikimedia.org/wiki/File:Mainspring_wind-up_keys.jpg), CC0.

## Credits and license

Detection rules and signatures come from FUD-Firmware. Part of its signature table derives from
[SquachWatch-CYD](https://github.com/skizzophrenic/SquachWatch-CYD) by Talking Sasquach. WindRF
uses the same license, [GPL-3.0](LICENSE). What came from where, code and ideas, is in [credits.md](credits.md).

Copyright thoughtfix.
