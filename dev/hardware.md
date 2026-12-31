# Hardware and the software it needs

Part of the [vibecoder guide](../vibecoder_guide.md). Read it when a task touches hardware, installing, or setup.

## Requirements

| | |
|---|---|
| Required | A Raspberry Pi with Debian 13 (trixie) or Raspberry Pi OS (trixie), 64-bit |
| For detection | An M5StickS3 or Cardputer ADV with FUD-Firmware v0.70b or later, or a Seeed XIAO ESP32-C5 with esp32-c5-companion, or both |
| Optional | A Pingequa RF pack (CC1101 and nRF24) on the FUD board. Any RTL-SDR. Any GPS that `gpsd` reads. An SX1262 LoRa radio for `meshtasticd` |
| Built and tested on | A uConsole with a CM5 and the HackerGadgets AIO v2 board (GPS, SX1262 LoRa, RTL-SDR, power rails), a XIAO ESP32-C5 on its internal USB, and an M5StickS3 and Cardputer ADV with RF packs |

[FEATURES.md](../FEATURES.md) says what each piece adds. [INSTALL.md](../INSTALL.md) has the full list and the install.

## Where each piece of hardware is handled

| Hardware | Talks through | Code | Contract |
|---|---|---|---|
| Any ESP32 board on USB: what it is and can do | USB serial, each board's own hello | `windrf/core/boards.py` | [core API](../windrf/core/API.md), "What is on USB" |
| The sensor, an ESP32-C5 | USB serial, text lines | `windrf/core/sensor.py`, `windrf/core/companion.py`, `windrf/core/protocol.py` | [companion](../companion/README.md), [records.md](../windrf/core/records.md) |
| M5StickS3, Cardputer ADV with FUD-Firmware, and its RF pack | USB serial, FUD's PC link | `windrf/backpack/link.py`, `service.py`, `windrf/fud/pack.py` | [backpack API](../windrf/backpack/API.md), and `docs/pc-link.md` in FUD-Firmware |
| AIO v2 power rails (GPS, LORA, SDR, USB) | GPIO pins | `windrf/core/power.py` | [core API](../windrf/core/API.md) |
| GPS | `gpsd` | `windrf/gps/service.py` | [gps README](../windrf/gps/README.md) |
| RTL-SDR, for aircraft | `readsb`, `tar1090` | `windrf/planes/cli.py`, `windrf/core/daemon.py` | [planes README](../windrf/planes/README.md) |
| RTL-SDR, for listening | OpenWebRX+ | `windrf/sdr/cli.py`, `bookmarks.py` | [sdr README](../windrf/sdr/README.md) |
| LoRa (SX1262) | `meshtasticd` | `windrf/mesh/cli.py`, `nodes.py`, `aio-v2-lora.yaml` | [mesh README](../windrf/mesh/README.md) |
| The Pi's own Bluetooth | BlueZ over D-Bus | `windrf/fud/selftest.py` (self-test only) | [fud README](../windrf/fud/README.md) |
| Every radio, checked once | all of the above | `windrf/radio_test/checks.py` | [radio_test README](../windrf/radio_test/README.md) |
| What is on USB, in the window | `/api/boards` | `find_boards`, `use_board` in `windrf/home/server.py`, `boardsFound` in `windrf/home/web/app.js` | [home README](../windrf/home/README.md) |

Programs from other projects (`gpsd`, `readsb`, OpenWebRX+, `meshtasticd`) own their hardware. WindRF starts and stops
them and reads what they say. It does not talk to that hardware itself.

## Software from other sources

| Software | Used for | Installed by | Notes |
|---|---|---|---|
| Python 3, `pyserial`, `rich`, `pillow`, `python3-dbus`, `python3-gi` | everything, the terminal screen, the self-test | `./install.sh add base` (Debian packages) | no pip needed |
| Chromium | the window on the Pi | `./install.sh add base` | any browser works over the network |
| `iw` | Wi-Fi channel of the Pi's own network, for guarding | `./install.sh add base` | |
| `gpsd`, `gpsd-clients` | position | `./install.sh add gps` | must run with `-b` (read only) |
| `meshtasticd`, `socat` | Meshtastic, and a GPS port for it fed by `gpsd` | `./install.sh add mesh`, from Meshtastic's apt repository | transmits |
| `readsb`, `tar1090` | aircraft | `./install.sh add planes`, from the ClockworkPi apt repository | |
| OpenWebRX+ | listening | `./install.sh add sdr`, from its own apt repository | bound to 127.0.0.1 |
| `aiov2_ctl` | AIO v2 power, for people who use it by hand | `./install.sh add aiov2-ctl`, from HackerGadgets | WindRF sets the pins itself, because `aiov2_ctl LORA on` also starts `meshtasticd` |
| `esptool` 5 | flashing both kinds of board | `./install.sh add firmware`, with `pipx` | |
| FUD-Firmware v0.70b or later | the M5StickS3 and Cardputer ADV | `bin/windrf-flash fud MAC`, from the GitHub releases of thoughtfix/FUD-Firmware | its PC link is how WindRF reads it |
| arduino-cli and the esp32 core 3.3.12 | building the ESP32-C5's firmware | by the user, see [companion](../companion/README.md) | not needed to flash it: `prebuilt/` |
| Leaflet 1.9.4, xterm.js 5.5.0 | the map, the terminal panel | in `windrf/home/web/lib/`, unchanged | see [credits.md](../credits.md) |

`install.sh` has one function per part, and `add`, `remove` and `status`. A part changes the system only through its
helpers, which record what changed in `~/.local/state/windrf/install/`: `apt_get` (packages it installed),
`owns` and `put` (files it makes), `set_line` (a line and what it was), `add_line` (a line it added), `join_groups`. So a
second `add` changes nothing, and `remove` undoes only what the part did, keeping a package another added part needs.
A new step uses those helpers too, disables what it installs, and shows its commands with `--dry-run`.

## What the user sets up, with help from WindRF

Some setup cannot be automatic. Where WindRF can help, it should, and the part's `lacks` function should say what is
missing in words.

| What | How WindRF helps |
|---|---|
| Groups (`dialout`, `gpio`, `spi`, `i2c`, `plugdev`) and a log out | `./install.sh add base` |
| `sudo` without a password, for the parts that start system services (mesh, planes, sdr) | said in [INSTALL.md](../INSTALL.md) |
| `gpsd` read only, and which device it reads (`DEVICES` in `/etc/default/gpsd`) | `./install.sh add gps` sets `-b` and finds a GPS on USB; `add aio` sets `/dev/ttyAMA0`, the AIO v2 GPS. `windrf/gps/back-to-nmea.py` repairs a receiver `gpsd` changed |
| Which ESP32-C5 is the sensor | `bin/windrf-flash companion` or Test for RF devices in Settings. Kept in `~/.config/windrf/c5-mac` |
| Which board is the backpack | nothing to do: boards that run FUD-Firmware say so. With several, `bin/windrf-backpack use` says which goes first, kept in `backpack-mac` |
| Flashing FUD-Firmware | `bin/windrf-flash fud MAC`, which downloads the latest release, picks the build by the board's chip, and asks three times. `windrf/backpack/flash-fud.sh MAC --backup FILE` first |
| Flashing the ESP32-C5 | `bin/windrf-flash companion MAC`, prebuilt, asking three times. The `build` function in `bin/windrf-flash` lists which firmware is built for which chip |
| The AIO v2 board's UART, SPI and power pins | `./install.sh add aio`: `/boot/firmware/config.txt`, and `~/.config/windrf/board` saying `aio-v2` |
| The LoRa radio's pins and region | `./install.sh add mesh` puts `windrf/mesh/aio-v2-lora.yaml` in `meshtasticd`'s `config.d`. Other radios need their own file |
| Offline maps | `bin/windrf-maps get`, or the Map page |
| SDR bookmarks | `bin/windrf-sdr import FILE`, from SDR++ |
| Home, own devices and networks to leave out | `bin/windrf-wardrive home`, and Ignore in Detect |
| Remote access | Settings, Remote access, in the window |
