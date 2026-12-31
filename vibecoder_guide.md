# Vibecoder guide

We know a lot of development is coded with language models now, so we are providing this page to get your model ready
for work while wasting as few tokens as possible.

**People:** tell your model "Read vibecoder_guide.md first", then say what you want. For example:

- "I want to add a feature that allows use of a USB GPS module."
- "I want to make a version of the UI optimized for a 640x480 touchscreen."
- "Detect should recognize this new tracker. Here is what it advertises."

**Models:** read this page whole. It is short on purpose. Then use the table "What to read for your task" to read
only what the task needs. When you finish, update the documents named in "Keep the documents true", and this guide or
the files in `dev/` if anything they say became wrong or missing.

## What WindRF is

Radio tools for a Raspberry Pi, built first for the ClockworkPi uConsole ("wind" like a clock, not a breeze). It finds
unwelcome devices (cameras, trackers, drones, hacker gadgets, Wi-Fi attacks), shows where you are on offline maps,
tracks aircraft, listens to the radio, and talks over Meshtastic. Each tool is a part: `windrf/<part>/`, run as
`bin/windrf-<part>`, with its own README and tests. `windrf-home` puts them in one window, on the Pi's small screen or
in a browser on another computer.

Python 3 with the standard library, `pyserial`, `rich` and `pillow`. The window is plain HTML, CSS and JavaScript,
with no framework and no build step. Background services answer on Unix sockets, one JSON object per line.

## Design goals

1. **A small screen that is easy to read and move around in.** Keyboard first. The uConsole (853x480, no touch) comes
   first. The Waveshare PocketTerm35 (640x480, touch) is second: touch must work without making the uConsole worse
2. **Turning hardware and services on and off is easy.** Every part is a switch on the Home page, or one command
3. **It knows about conflicts and prevents them.** Parts that need the same radio cannot run at once, and WindRF offers
   to switch
4. **Developer friendly.** One directory, README, command and test suite per part, talking through small documented APIs
5. **Low friction.** Hardware and its abilities are found by themselves wherever that is safe

## Rules

If a task needs one of these broken, stop and ask the person, and say which rule.

1. **Transmitting is allowed, and always visible.** Active, red team and white hat features are welcome. A feature
   that transmits is off until the user turns it on, asks first, and says so on screen
   ([recipes/transmit.md](dev/recipes/transmit.md)). FUD-Firmware is a separate project that only listens, by its own
   rules, except in companion mode: change it only through its own repository
2. **Nothing starts by itself.** No part starts at boot or because another part started. `install.sh` disables what it
   installs
3. **Any Raspberry Pi.** Never assume the AIO v2 board, a C5 or an SDR. Power pins are touched only when the AIO v2
   board is there. What is missing is said in words by the part's `lacks` function in `windrf/home/parts.py`
4. **Boards are not guessed.** ESP32 boards look alike on USB. A board is opened only when its own answer, or the
   user's choice, says what it is. Nothing is flashed to a board without checking its MAC address first
5. **One owner per radio.** Each radio belongs to one service, and others ask that service
6. **Private things stay out of the repository.** The user's places, devices, networks and detections live in
   `~/.config/windrf/` and `~/.local/share/windrf/`. Never put a real address, MAC, network name or position in code,
   tests, docs or commit messages. Make them up
7. **The window guards itself.** It listens on 127.0.0.1 unless the user opens remote access, and passes on only the
   questions in `ASK` in `windrf/home/server.py`. Read "How it is guarded" in
   [windrf/home/README.md](windrf/home/README.md) before changing the server
8. **Documents are contracts.** A protocol or API document changes in the same commit as its code
9. **Scripts can be undone.** A script that changes the system is idempotent (a second run changes nothing), fully
   reversible, and re-run to add or remove features. `install.sh` records what each part changed and `remove` undoes
   only that. Follow its pattern for any new step

## What to read for your task

Read the files in the row, and the README of each part you change. Read another part's README, never its code, unless
you change that part too.

| Task | Read |
|---|---|
| Support hardware that `gpsd`, `readsb`, OpenWebRX+ or `meshtasticd` reads (a USB GPS, another SDR or LoRa radio) | [recipes/other-program.md](dev/recipes/other-program.md), [hardware.md](dev/hardware.md) |
| Talk to a new board on USB (SquachWatch-CYD, a Heltec V4, a Meshtastic radio) | [recipes/usb-board.md](dev/recipes/usb-board.md), [hardware.md](dev/hardware.md) |
| Add a feature that transmits | [recipes/transmit.md](dev/recipes/transmit.md) |
| Add a part | [recipes/new-part.md](dev/recipes/new-part.md), [parts.md](dev/parts.md) |
| Add or change a page in the window | [recipes/window-page.md](dev/recipes/window-page.md) |
| Another screen size, or touch | [recipes/screen-size.md](dev/recipes/screen-size.md) |
| A detection rule or signature | [recipes/detection-rule.md](dev/recipes/detection-rule.md) |
| Wingman, the firmware for the ESP32-C5 sensor | [recipes/wingman.md](dev/recipes/wingman.md) |
| Something FUD-Firmware sends or can do | [recipes/fud-link.md](dev/recipes/fud-link.md) |
| Install steps, system software, what the user sets up | [hardware.md](dev/hardware.md), [INSTALL.md](INSTALL.md), `install.sh` |
| Which part owns what, how the parts talk | [parts.md](dev/parts.md), [architecture.md](architecture.md) |
| A bug | the README of the part it shows in, then its code and tests |
| Before writing code or docs, and before a pull request | [contributing.md](dev/contributing.md) |

**Do not read**, unless the task is about them: `windrf/home/web/lib/` (minified Leaflet and xterm.js), `LICENSE`,
`windrf/home/words.txt`, `windrf/fud/data/`. The largest files you may need, `windrf/home/web/app.js`,
`windrf/fud/tui.py`, `windrf/home/server.py` and `wingman/main/main.c`, are best searched for the function
you need, not read whole.

## Keep the documents true

Update what describes a change in the same commit.

| You changed | Update |
|---|---|
| A part's commands or behaviour | its README |
| A service's answers | its `API.md` |
| A serial protocol | `wingman/protocol.md`, or FUD-Firmware's `docs/pc-link.md` |
| What hardware adds | [FEATURES.md](FEATURES.md) |
| How pieces talk, or who owns a radio | [architecture.md](architecture.md), [dev/parts.md](dev/parts.md) |
| Hardware support, install steps, system software | [dev/hardware.md](dev/hardware.md), [INSTALL.md](INSTALL.md), `install.sh` |
| Something to test outdoors | [field-test.md](field-test.md) |
| Code, data or ideas from another project | [credits.md](credits.md) |
| A file, rule or recipe this guide or `dev/` names | this guide, or that file in `dev/` |
| A planned item done | tick it in [todo.md](todo.md) |

## Before you hand it back

- `./run-tests` passes. It needs no hardware, and also checks that every part has a README and tests and that links
  between documents work
- Nothing private is in the diff (rule 6)
- A pull request goes to `main` of thoughtfix/windrf, with the description in [contributing.md](dev/contributing.md).
  WindRF is GPL-3.0. We ask that the description says when a language model did significant work, and which. The
  owner reviews and merges
