# The core API

What every part may import from `windrf.core`, and the rules for talking to a service.

## Talking to a service

A part that runs in the background listens on `$XDG_RUNTIME_DIR/windrf-<part>.sock`, or
`/run/user/UID/` if that is not set. Only its user can open it.

- One JSON object per line. One answer per line, in order
- A request has `cmd`, plus that command's arguments
- A refusal is `{"error": "why"}`, worded for the user
- Every service answers `{"cmd": "state"}` with everything a screen needs
- Nothing is pushed: ask again

`windrf/core/service.py`:

| Name | Does |
|---|---|
| `Client(name)` | connects, such as to `"windrf-fud"` |
| `Client.ask(cmd, **arguments)` | sends one request and returns the answer. Waits up to 5 seconds. One thread at a time |
| `Client.close()` | hangs up |
| `Client.alive(name)` | whether the service runs. It owns its radio while it does |
| `socket_path(name)` | where its socket is |
| `serve(path, answer)` | for a service: answers on that socket, with `answer(request)` called from several threads. `end()` on what it returns takes it down |

A service's own client can build on this, as `Fud` in `windrf/fud/api.py` does.

| Service | Its API |
|---|---|
| `windrf-fud` | [fud API](../fud/API.md) |
| `windrf-backpack` | [backpack API](../backpack/API.md) |
| `windrf-gps` | [gps](../gps/README.md) |
| `windrf-wardrive` | [wardrive](../wardrive/README.md) |

`windrf/core/unit.py` runs a service in the background, as a systemd user unit with the service's name:

| Name | Does |
|---|---|
| `start_unit(name, about, command, once, missing)` | writes the unit, starts it, and waits until its state says `connected`. Options in `once` are gone after a reboot. `missing` is the complaint if nothing connects |
| `stop_unit(name)` | stops it |
| `write_unit(name, about, command, once, lasting, passing)` | only writes the files |
| `quoted(args)`, `systemctl(...)` | what those use |

`windrf/core/daemon.py` turns on a program that came with its own system service, such as `readsb`, and its radio's power:

| Name | Does |
|---|---|
| `Daemon(part, unit, rail, clash)` | `start(before, after)`, `stop()`, `running()`. If a step fails, everything is off again. A rail that was on before stays on. `clash` names services that want the same radio |
| `need_sdr()` | waits for the SDR to appear on USB, or raises `DeviceError`. `sdr_there()` only looks |
| `wait(ready, seconds)` | whether it became ready in time |

## Errors and settings

`windrf/core/__init__.py`:

| Name | Holds |
|---|---|
| `DeviceError` | a problem the user can act on. Commands print its text and exit with 1 |
| `CONFIG` | `~/.config/windrf`, as a path |
| `IW` | the `iw` program, also where `/usr/sbin` is not on the search path |

## The ESP32-C5

One program can use the board at a time, so check `Client.alive("windrf-fud")` first.

    from windrf.core.protocol import parse
    from windrf.core.sensor import Sensor

    with Sensor() as s:
        s.send("band all")
        while True:
            event = parse(s.readline())
            if event and event.kind == "A":
                print(event.ch, event.rssi, event.data)

`windrf/core/sensor.py`:

| Name | Does |
|---|---|
| `Sensor(port, keep_power)` | all optional. Opens the board chosen with `bin/windrf-flash companion` or Test for RF devices, and powers the USB rail if it is off. `keep_power` leaves the rail on afterwards. The board scans while it is open |
| `Sensor.send(command)` | any command in [records.md](records.md). Band, scan and guard are set again if the board restarts |
| `Sensor.readline()` | one record, or `""` after a tenth of a second with nothing |
| `find_port()` | the chosen board's serial port, or None |
| `ports()` | every Espressif board with built-in USB, `{MAC: port}` |

`windrf/core/protocol.py`:

| Name | Does |
|---|---|
| `parse(line)` | an `Event`, or None for a damaged line |
| `Event` | `kind`, `mac`, `ch`, `rssi`, `a`, `b`, `data` and `fields`, as in records.md |
| `named(names, fields)` | the fields of an `S` or `H` record by name, using `STATUS` or `HELLO` |
| `checksum(text)` | what protects each line |
| `PROTO_VERSION` | the version of the records, in the `H` record |

`windrf/core/companion.py` is what `Sensor` uses to talk to the board: `Companion` takes settings and the board's lines, and gives
back commands to send and records. `record(...)` makes one record's line. It has no port, so tests need no board.

## Quartermaster nodes

`windrf/core/node.py` speaks Quartermaster's node protocol: FUD-Firmware in companion mode, and
[esp32-c5-companion](https://github.com/pingequalab/esp32-c5-companion). Only the lines: the backpack service and `companion.py` do the talking. **A
node that was started transmits** probe requests, so its user is asked first, unless `#RAW` told it to only listen.

| Name | Does |
|---|---|
| `parse(line)` | `(kind, fields by name)`, or None. Kinds: `H` hello, `W` network, `B` Bluetooth device, `S` status, `A` answer to a command, `L` log, and after `#RAW`: `Rb` whole advert, `Rm` piece of a frame, `Rc` counts of one channel visit |
| `command(name, ...)` | a command as bytes: `HELLO`, `START`, `STOP` and others |
| `plan(version, country)` | the command for every channel that country allows |
| `text(hex)` | a name from the air, with what could drive a terminal left out |
| `PROTOCOL`, `SILENCE_S` | the version spoken here, and how long a node goes on without a host |

## What is on USB

`windrf/core/boards.py` asks each board what it runs and can do: FUD-Firmware answers `link on`, the sensor `#HELLO`. Nothing asked transmits. Boards a running service reads are not opened: the service answers.

| Name | Does |
|---|---|
| `look(services)` | every board on USB, and RTL-SDRs: `mac`, `port`, `role` (`sensor`, `backpack` or None), `runs`, `firmware`, `board`, `abilities`, `problem`, `by` (the service reading it). Powers the AIO v2 USB rail while looking, if it was off |
| `ask(port)` | the hello of one board, or None. `DeviceError` if another program holds the port |
| `hello(line)` | what a hello line says, or None |
| `title(board)` | what a board is, in its own words: "Cardputer ADV with Scout Cap". `NAMES` has the names as people say them |
| `describe(board)` | one line of text for a board found |
| `use_as_sensor(mac, found)` | makes it the sensor, if `look` found it runs esp32-c5-companion |
| `_looked`, `_state`, `_hello_of`, `_usb_ids` | what `look` uses |

Abilities: `wifi`, `wifi5`, `ble`, `cc1101`, `433`, `915`, `nrf24`, `sd`, `ir`, `gps`, `keyboard`, `screen`,
`companion` (it can scan for the computer), `sdr`. Skip any you do
not know.

## Raw logs

`windrf/core/recorder.py`:

| Name | Does |
|---|---|
| `Recorder(path)` | appends to a file only its user can read. At 1 GB or 24 hours, whichever comes first, the file is renamed `NAME.YYYYMMDD-HHMMSS.EXT` and a new one begins. The newest 5 of those are kept, and no other file is touched |
| `Recorder.write(time, line)` | one row |
| `Recorder.old()` | the finished files, oldest first |

## Places

`windrf/core/geo.py`: `meters(lat, lon, lat, lon)`, the distance between two places.

## Power rails

`windrf/core/power.py`, for the HackerGadgets AIO v2 board. Rails: `GPS`, `LORA`, `SDR`, `USB`.

| Name | Does |
|---|---|
| `Rails("SDR", ...)` | for `with`. Turns on those that are off, and the same ones off at the end |
| `known()` | whether this is an AIO v2 board. Its tool `aiov2_ctl` being installed is the sign. `~/.config/windrf/board`, holding `aio-v2` or `none`, overrules that. If not, no pin is ever touched |
| `is_on(rail)` | True, False, or None if this is not an AIO v2 board |
| `switch(rail, on)` | sets one rail, or raises `DeviceError` without that board. Unlike `aiov2_ctl`, it starts no services |
