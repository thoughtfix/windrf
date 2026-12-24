# WindRF

Wind, like a clock.

A set of radio tools for the ClockworkPi uConsole. Each part stands alone, with its own command,
code and tests. `windrf-home` brings them together in one window.

Version 0.52b. Early, and tested on one uConsole.

![Listen: weather radio on OpenWebRX+, used from a browser on another computer](docs/screenshots/listen.png)

| Part | Command | Does |
|---|---|---|
| [home](windrf/home/README.md) | `windrf-home` | one window for all of it, here or from another computer |
| [fud](windrf/fud/README.md) | `windrf-fud` | spots cameras, trackers, drones, hacker gadgets and Wi-Fi attacks |
| [backpack](windrf/backpack/README.md) | `windrf-backpack` | reads a StickS3 or Cardputer with FUD-Firmware. With an RF pack: 433 MHz, jamming, waterfalls |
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
| [wingman](wingman/README.md) | firmware that makes the ESP32-C5 a Wi-Fi and Bluetooth LE sensor |
| [windrf/core](windrf/core/README.md) | settings, power rails, the link to the sensor running Wingman, and how parts talk |

[FEATURES.md](FEATURES.md) says what each piece of hardware adds. [architecture.md](architecture.md) shows how they fit together and talk.
[todo.md](todo.md) is what comes next. [field-test.md](field-test.md) is what to test out of the house.

## Screens

On the uConsole, 853x480. Network names, addresses and your own position are replaced in these.

| | |
|---|---|
| ![Detect: what is around](docs/screenshots/detect-around.png) | ![Detect: deauth attacks](docs/screenshots/detect-attacks.png) |
| ![Waterfall: 433 MHz from the backpack](docs/screenshots/waterfall-433.png) | ![Waterfall: 2.4 GHz from the backpack](docs/screenshots/waterfall-24.png) |
| ![Map: offline, with Meshtastic nodes](docs/screenshots/map.png) | ![Planes: tar1090 on the offline map](docs/screenshots/planes.png) |

More, including the other themes, in [docs/screenshots](docs/screenshots).

## Hardware

Nothing here is required. Any Raspberry Pi will do, and each part needs only its own radio. An M5StickS3 with
FUD-Firmware on USB is enough for `windrf-fud`, and so is an ESP32-C5 running Wingman, WindRF's own firmware. `windrf-home` shows what your machine can do, and says what the rest would need. Built and tested on:

- ClockworkPi uConsole with a Raspberry Pi CM5
- HackerGadgets AIO v2 board: SDR, LoRa, GPS
- Seeed XIAO ESP32-C5 running Wingman, on the internal USB port. The Waveshare ESP32-C5-Zero works too
- M5StickS3 and Cardputer ADV running FUD-Firmware, with a CC1101 and nRF24

## Start

[INSTALL.md](INSTALL.md) has the hardware, `install.sh` for what WindRF stands on, and what to save before reinstalling.
In short: `./install.sh add basic`, or `add uconsole` on a uConsole with the AIO v2 board, then `bin/windrf-flash` for
[the StickS3](windrf/backpack/README.md), [the ESP32-C5](wingman/README.md), or both. `./install.sh remove`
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
