# Install

## Two ways to install

- **The full suite, on a uConsole with the AIO v2 board.** Start from a uConsole that already works: its screen and
  keyboard, and the AIO v2 board set up and tested with [HackerGadgets' instructions and `aiov2_ctl`](https://github.com/hackergadgets/aiov2_ctl),
  so that its GPS, LoRa and SDR each come on and off. WindRF does not set that up; it builds on it. Then `./install.sh`
  offers the full suite by itself.
- **Basic, on any Raspberry Pi.** Very little: the window, maps, and boards on USB (FUD-Firmware and Wingman), plus a
  GPS on USB if you have one. Add Planes and Listen for a USB RTL-SDR.

## Hardware

| | Needed for |
|---|---|
| **Required:** a Raspberry Pi with Debian 13 (trixie), arm64. Built on a ClockworkPi uConsole with a CM5 | everything |
| **Required:** an M5StickS3 (or Cardputer ADV) with FUD-Firmware v0.70b or later, on USB. Or a board running Wingman (an ESP32-C5) alone | Detect, and the rest of the backpack |
| Optional: Pingequa RF pack (CC1101 and nRF24) on the StickS3 | 433 and 915 MHz, 2.4 GHz floods, waterfalls |
| Optional: Seeed XIAO ESP32-C5 (or Waveshare ESP32-C5-Zero) running Wingman, on USB | the full Wi-Fi and Bluetooth LE sensor, wardriving |
| Optional: HackerGadgets AIO v2 board: GPS, SX1262 LoRa, RTL-SDR, and their power rails | GPS, Mesh, Planes, Listen |
| Optional: any RTL-SDR or gpsd GPS instead of the AIO v2 board | Planes and Listen, GPS |
| Not yet: a Meshtastic radio on USB, such as a Heltec V4 | Mesh without the AIO v2 board. Planned |

The parts that start system services (Mesh, Planes, Listen) need `sudo` without a password.

## Before reinstalling

Copy these somewhere safe first. None of them are in this repository, and some say where you live
(see "Your private files" in the README):

- `~/.config/windrf/`: your ignore list, private places, wardrive skip list, board addresses
- `~/.local/share/windrf/`: detections and trips (`fud.db`, `wardrive.db`, `wigle/`)
- Maps: `~/.local/share/windrf/maps/` and `~/.portduino/default/maps/`. They can be downloaded again, but it takes hours
- Meshtastic node: `/var/lib/meshtasticd/.portduino/default/prefs/` holds its keys and settings, and `/etc/meshtasticd/`
  its config. Without them it comes back as a new node, and others will not know it
- OpenWebRX+: `/var/lib/openwebrx/settings.json` and `bookmarks.json`, your bands and bookmarks
- A full flash backup of each ESP32 board: `windrf/backpack/flash-fud.sh MAC --backup FILE` for the StickS3 or Cardputer

## Install

1. Install Raspberry Pi OS (trixie), 64-bit, with the desktop. On a uConsole, get it working first as above: an image
   that runs its screen and keyboard, and the AIO v2 board tested with `aiov2_ctl`
2. Get WindRF. The repository is private, so sign in to GitHub first. The release:

       sudo apt install gh && gh auth login
       gh release download v0.52b -R thoughtfix/windrf -p 'windrf-0.52b.tar.gz'
       tar xf windrf-0.52b.tar.gz && mv windrf-0.52b ~/windrf && cd ~/windrf

   Or the newest code: `gh repo clone thoughtfix/windrf ~/windrf`

3. Add what you have. The easy way is `./install.sh` on its own: it says what it sees (the machine, ESP32 boards
   and RTL-SDRs on USB), suggests a setup, then asks part by part, with each part already added offered to keep or
   remove. It can show the commands before it runs them. Run it again later to add or take away parts.

   Or name them yourself. `--dry-run` shows the commands first:

       ./install.sh add basic          # any Raspberry Pi
       ./install.sh add uconsole       # a uConsole with the AIO v2 board
       ./install.sh add sdr planes     # also, for a USB RTL-SDR on any Pi

   | Setup | Parts | For |
   |---|---|---|
   | `basic` | `base gps firmware` | any Pi: a gpsd GPS on USB, FUD-Firmware and Wingman boards on USB, and flashing both |
   | `uconsole` | `basic`, and `aio mesh planes sdr` | the uConsole with the AIO v2 board: its GPS, LoRa and SDR |
   | `extras` | nothing yet | says what is coming: a Heltec V4 over USB, CYD companions |

   | Part | Adds |
   |---|---|
   | `base` | Python libraries, Chromium, `iw`, your groups, WindRF in the menu and on the desktop |
   | `gps` | `gpsd`, read only, finding a GPS on USB by itself |
   | `firmware` | `esptool` 5 with `pipx`, for `bin/windrf-flash` |
   | `aio` | the AIO v2 board: its UART and SPI in `/boot/firmware/config.txt`, its GPS for `gpsd`, and the mark that tells WindRF it is there |
   | `mesh` | `meshtasticd` from Meshtastic's repository, the AIO v2 radio settings, GPS sharing |
   | `planes` | `tar1090` and `readsb` from the ClockworkPi apt repository, and the lighttpd web server that shows tar1090, which runs only while readsb does. Installing it builds readsb, which takes a few minutes. It works with no SDR plugged in |
   | `sdr` | OpenWebRX+ from its repository, on 127.0.0.1 only |
   | `aiov2-ctl` | HackerGadgets' `aiov2_ctl`, only for switching the board's power by hand. WindRF does not need it |

   Run it again whenever you like: a second `add` changes nothing. `./install.sh remove PART` undoes what `add` did and
   only that: the packages it installed and what they pulled in, the files it made, the lines it changed, the groups
   it joined. A package another added part still needs stays. If an `add` stops half way, `status` says so: run the
   `add` again to finish it, or `remove` to undo what it did. `./install.sh status` says what is added. Nothing it adds starts at boot.
   Log out and in once after `base`, and restart once after `aio`.

4. The boards. `bin/windrf-flash` lists the ESP32 boards on USB and what each runs, and writes only the board you name:

       bin/windrf-flash wingman MAC      # Wingman: a board that only feeds WindRF over USB. XIAO ESP32-C5 by default
       bin/windrf-flash fud MAC          # FUD-Firmware: a device of its own, with a screen, such as a StickS3
       bin/windrf-flash fud MAC --new    # the same, for a board that does not run FUD yet. Erases it

   Neither firmware is tied to a chip. The board's chip picks the build: today Wingman is built for the ESP32-C5 and
   FUD-Firmware's releases for the ESP32-S3, and it says so if a board has no build yet. Before writing it shows the
   board, asks three times (is it the board, may what is on it go, and the end of its MAC typed back), and offers to
   save the whole flash first.

   Then in the window, Settings, Test for RF devices: make the FUD board the backpack. A board flashed with
   `windrf-flash wingman` is the sensor already; one flashed another way, or before a reinstall without your copied
   `~/.config/windrf/`, needs "Use as sensor" there too.
   To build the C5's firmware yourself, see [wingman](wingman/README.md)

5. Put your copies back: `~/.config/windrf/`, `~/.local/share/windrf/`, the maps, and for Meshtastic and OpenWebRX+,
   their files with `sudo` while the service is stopped. Or start over: `bin/windrf-wardrive home` makes the private
   files again, `bin/windrf-maps get` downloads maps, `bin/windrf-sdr import FILE` takes SDR++ bookmarks

6. Check and start:

       ./run-tests
       bin/windrf-radio-test

   Then WindRF from the menu or the desktop, or `bin/windrf-home`.

## Fixes

- The GPS shows no satellites after gpsd ran without `-b`: stop gpsd and run `python3 windrf/gps/back-to-nmea.py`
- A uConsole CM5 hard-freezes (fan to full, speaker pop) when a fast-moving waterfall is watched over VNC.
  Close VNC while using Listen or SDR++, or listen from another computer through WindRF's remote access
- To undo `install.sh`: `./install.sh remove PART`. Files changed by versions before 0.50b were kept as `NAME.bak-before-windrf`
