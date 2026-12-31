# Architecture

What exists in WindRF so far, and how the pieces talk. [README.md](README.md) says how to run it.

## The pieces

    uConsole
    +----------------------------------------------------------------------+
    |  windrf-fud watch      windrf-fud log, attacks...     windrf-home    |
    |         \                      |                          /          |
    |          +---------- Unix socket, JSON lines ------------+           |
    |                                |                                     |
    |                     windrf-fud service  ----  history (SQLite)       |
    |                                |                                     |
    |                                |   \____ socket ____  windrf-backpack |
    |                       windrf/core: Sensor             service        |
    +--------------------------------|-------------------------|-----------+
              USB serial, text lines |                         |
                     ESP32-C5 running wingman     StickS3 or Cardputer ADV
                                     |                      running FUD-Firmware
                         Wi-Fi and Bluetooth LE                |
                                                            sub-GHz, 2.4 GHz, Wi-Fi, Bluetooth LE

| Piece | Where | State | Does |
|---|---|---|---|
| Wingman, the firmware that only feeds WindRF | [wingman](wingman/README.md) | works | hears Wi-Fi and Bluetooth LE, reports it all, judges nothing |
| Shared code | [windrf/core](windrf/core/README.md) | works | the link to the sensor, power rails, how parts talk |
| Detector | [windrf/fud](windrf/fud/README.md) | works | decides what is unwelcome, keeps history, shows it |
| Backpack | [windrf/backpack](windrf/backpack/README.md) | works | reads a board with FUD-Firmware, passes on what it detects, shows waterfalls |
| Radio test | [windrf/radio_test](windrf/radio_test/README.md) | works | checks every radio once, then exits |
| Home | [windrf/home](windrf/home/README.md) | works | the window: a local web server, and a browser showing it |
| GPS | [windrf/gps](windrf/gps/README.md) | no fix seen yet | position from `gpsd` |
| Wardrive | [windrf/wardrive](windrf/wardrive/README.md) | not yet driven | joins what the detector, or else the backpack, hears with the position |
| Planes | [windrf/planes](windrf/planes/README.md) | works | starts `readsb`. tar1090 shows it |
| SDR | [windrf/sdr](windrf/sdr/README.md) | works | starts OpenWebRX+, which has its own page |
| Mesh | [windrf/mesh](windrf/mesh/README.md) | works | starts `meshtasticd`, which has its own page |
| Maps | [windrf/maps](windrf/maps/README.md) | works | downloads and finds map images |

## The interfaces

| Between | Carried by | Documented in |
|---|---|---|
| ESP32-C5 and Pi | USB serial, one checksummed text line per record | [protocol.md](wingman/protocol.md) |
| Backpack board and Pi | USB serial, one checksummed text line per message | `docs/pc-link.md` in FUD-Firmware, and `docs/companion.md` for wardriving |
| A service and its screens, or another part | Unix socket, one JSON object per line | [core API](windrf/core/API.md) for the rules, [fud API](windrf/fud/API.md) for the detector, [backpack API](windrf/backpack/API.md) |
| The window and everything else | HTTP on this machine, or encrypted on the network if you allow it | [home](windrf/home/README.md) |
| Parts and the shared code | Python imports | [core API](windrf/core/API.md) |

Each document is the contract. Change it together with the code.

## From the air to the screen

This is the ESP32-C5's way. A backpack board judges for itself and sends only its verdicts, which join in at step 3. Either
is enough for the detector.

1. **The firmware hears it.** It reads Wi-Fi frames and Bluetooth advertisements, and sends networks,
   advertisements and the few frames that matter (deauth, disassociation, Pwnagotchi, drone ID). While
   nobody reads, it keeps records in memory and marks them as late
2. **`core/sensor.py` reads the line.** It finds the board by its MAC address, powers the USB rail if
   it is off, and sends the settings again if the board restarts. `core/protocol.py` drops damaged lines
3. **`fud/engine.py` judges it**, with the rules in `classify.py`. `detections.py` decides what deserves
   an alarm. `attacks.py` groups deauth frames into attacks. The engine does no input or output, so a
   recording replays exactly
4. **`fud/service.py` keeps it.** It owns the sensor, writes the history, and answers the socket
5. **A screen shows it.** `tui.py` asks for the state twice a second through `Fud` in `api.py`

Commands go back the same way. "Scan: ask for names" in the Menu becomes a `radio` request on the
socket, then `scan active` on the serial line.

`windrf-fud watch` with no service running does steps 2 to 5 in one process, and saves no history.

## Who owns what

- **One program at a time has the ESP32-C5.** Normally that is the `windrf-fud` service. The radio test
  and `windrf-fud test` first ask whether it is running. The test uses its answer, or the user stops it
- **Power rails** exist only on the AIO v2 board. On any other Pi, no pin is ever touched. They are off after a boot. What turns a rail on turns it off again at the end
- **Wi-Fi channels.** One radio hears one channel at a time. `fud/guard.py` gives two thirds of the
  time to the Pi's own network and spreads the rest
- **Screens own nothing.** They can come, go or crash without a detection being lost
- **The backpack board** belongs to `windrf-backpack`. `windrf-fud` asks that service for news once a second, and
  works the same without it. Only `windrf-fud` switches the USB rail, which powers both boards. `windrf-wardrive` may ask it for
  networks, which makes the board transmit until 10 seconds after the last request. Only a trip the user started that way does
- **Live screens may borrow a radio.** Waterfalls, and later motion sensing and toys, are watched, not left
  running, so they may pause detection while open. The screen says so, and detection comes back when it
  closes or crashes. A waterfall pauses only the backpack: the sensor goes on

## Choices worth knowing

- The sensor reports and the Pi judges. New rules need no flashing, and old recordings can test them
- Nothing starts with the Pi. The user turns a part on, from the shell or in `windrf-home`
- Services are separate. `windrf-home` is one more client, and they go on without it. Each has its own socket, named after it
- Detection listens. Active scans are off until asked for, and `windrf-fud test` transmits from the
  Pi's Bluetooth. A part that transmits is marked, and asks before it starts. None sends deauths or jams today,
  though WindRF has no rule against it
- Nothing leaves the Pi. The socket, history and recordings are readable by their user only

## Where things are kept

| Path | Holds |
|---|---|
| `$XDG_RUNTIME_DIR/windrf-fud.sock` | the service's socket |
| `~/.config/systemd/user/windrf-fud.service` | how the service starts, written by `windrf-fud start` |
| `~/.config/windrf/c5-mac` | which ESP32-C5 to use |
| `~/.config/windrf/backpack-mac` | which board is the backpack |
| `~/.config/windrf/ignore.txt` | devices to ignore |
| `~/.config/windrf/private-places` | where wardriving logs nothing, and Detect keeps no places |
| `~/.config/windrf/wardrive-skip` | networks wardriving never logs |
| `~/.config/windrf/fud-places` | `on` when Detect keeps where each detection was heard |
| `~/.config/windrf/home-cert.pem`, `home-key.pem` | the window's certificate for other computers |
| `~/.local/share/windrf/wardrive.db`, `wigle/` | trips, and the files made from them |
| `~/.portduino/default/maps` | map images, shared with the Meshtastic app |
| `~/.local/share/windrf/fud.db` | detections and attacks, 30 days |
| `~/.local/share/windrf/record.wrf`, `record.*.wrf` | raw recordings made from the Menu: the current one and the last 5 |

## Adding to it

- **A part**: a directory in `windrf/` with a README and tests, and a command `bin/windrf-<part>`. If it
  runs in the background it answers on its own socket, with an `API.md` like the detector's
- **A screen**: use `Fud` and the [fud API](windrf/fud/API.md). Nothing else is needed
- **A sensor feature**: add it to the firmware and [protocol.md](wingman/protocol.md), then
  `core/protocol.py`. Raise the protocol version if older code would misread it
