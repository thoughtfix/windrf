# The windrf-backpack service API

It follows the [rules every service follows](../core/API.md), on `$XDG_RUNTIME_DIR/windrf-backpack.sock`.

    from windrf.backpack.api import Backpack
    b = Backpack()
    b.heard()["rows"]

| cmd | Takes | Answers |
|---|---|---|
| `info` | | `api`, `commands` |
| `state` | | the board and its readings, below |
| `heard` | `after` | `n`, `connected`, `board` (its kind), and `rows`: detections of the last minute or so, oldest first |
| `networks` | `after` | every network and Bluetooth device it hears, below. **The board transmits for this.** Refused if it lacks `companion` |
| `waterfall` | `band`: `24`, `433` or `915`, and `after` | `rows`, oldest first. Refused if the board lacks the radio |

`after` is the `n` of the last row you have: only newer ones come. `n` starts over when the service does, so begin
at 0 on each new connection.

**A waterfall runs only while someone asks.** Ask a few times a second. 3 seconds after the last request the board goes
back to detecting. Its detection is paused meanwhile, so say so on the screen. With two askers, the last band wins.

**`networks` makes the board transmit.** It goes into FUD's companion mode, which scans 2.4 GHz, and 5 GHz if it has a Scout Cap,
with probe requests, and listens to Bluetooth LE at the same time. So ask the user first, and say it on the screen. The window does
not pass this command on. Ask about once a second. 10 seconds after the last request the board is a FUD again. Its detections and
waterfalls work meanwhile.

It answers `n`, `scanning` (whether the board is at it), `problem` (why not, or empty), `gps` as in the state, and `rows`, oldest first.

## state

| Field | Holds |
|---|---|
| `api` | this API's version, 1 |
| `started`, `connected`, `problem` | when the service started, whether it has the board, and why not |
| `board` | `board` (its kind), `firmware`, `protocol`, whether it has a `cc1101` and an `nrf24`, and `abilities`: what it says it can do, such as `433` or `ir`. Empty for older FUD, and without a board |
| `mac` | the board's address. Empty without one |
| `status` | `uptime`, `free` and `lowest_free` memory, `lost` lines, `radios` (`all` or `cycle`), `battery` in %, `waterfall` it is running |
| `readings` | the latest of each kind, with its time `t`: `busy24` (`busy` of `channels`), `sub433` (`peak`, `floor` in dBm, `strong` samples), `wifi` (`deauths`, `disassocs`, last `channel`) |
| `waterfall` | the band someone is watching, or null |
| `scanning` | whether it scans for the computer, and so transmits |
| `gps` | null without a GPS on the board. Else when it told (`t`), satellites used (`sats`), and `fix`: `lat`, `lon`, `alt` and `accuracy` in m, `time` (seconds since 1970, or null), or null without a position |

## Rows

A detection: `n`, time `t`, `key`, `src` (`B` Bluetooth, `W` Wi-Fi, `R` its RF board), `cat` (`TRK`, `CAM`, `DRN`, `SUB`,
`HAK`, `ATK`), `conf` (`H`, `M`, `L`), `rssi`, `active` (worth an alarm), `by_name` (a network matched by name), `label` and
`name`. Repeats of one device share a row, which moves to the end. These are FUD's verdicts, unchanged.

A network or device: `n`, `t` when it was heard, `kind` (`WIFI`, `BLE`), `mac`, `name`, `auth` (the security codes of the sensor) and
`ch`, null and 0 for Bluetooth, `rssi`, and `place`: the `fix` nearest to when it was heard, or null. It comes again when it gets
stronger or weaker, and every 30 seconds.

A waterfall row: `n`, `band`, `first_khz`, `last_khz`, and `levels` from 0 to 8, evenly spaced.
