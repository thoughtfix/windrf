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
| `waterfall` | `band`: `24`, `433` or `915`, and `after` | `rows`, oldest first. Refused if the board lacks the radio |

`after` is the `n` of the last row you have: only newer ones come. `n` starts over when the service does, so begin
at 0 on each new connection.

**A waterfall runs only while someone asks.** Ask a few times a second. 3 seconds after the last request the board goes
back to detecting. Its detection is paused meanwhile, so say so on the screen. With two askers, the last band wins.

## state

| Field | Holds |
|---|---|
| `api` | this API's version, 1 |
| `started`, `connected`, `problem` | when the service started, whether it has the board, and why not |
| `board` | `board` (its kind), `firmware`, `protocol`, whether it has a `cc1101` and an `nrf24`, and `abilities`: what it says it can do, such as `433` or `ir`. Empty for older FUD, and without a board |
| `status` | `uptime`, `free` and `lowest_free` memory, `lost` lines, `radios` (`all` or `cycle`), `battery` in %, `waterfall` it is running |
| `readings` | the latest of each kind, with its time `t`: `busy24` (`busy` of `channels`), `sub433` (`peak`, `floor` in dBm, `strong` samples), `wifi` (`deauths`, `disassocs`, last `channel`) |
| `waterfall` | the band someone is watching, or null |

## Rows

A detection: `n`, time `t`, `key`, `src` (`B` Bluetooth, `W` Wi-Fi, `R` its RF board), `cat` (`TRK`, `CAM`, `DRN`, `SUB`,
`HAK`, `ATK`), `conf` (`H`, `M`, `L`), `rssi`, `active` (worth an alarm), `by_name` (a network matched by name), `label` and
`name`. Repeats of one device share a row, which moves to the end. These are FUD's verdicts, unchanged.

A waterfall row: `n`, `band`, `first_khz`, `last_khz`, and `levels` from 0 to 8, evenly spaced.
