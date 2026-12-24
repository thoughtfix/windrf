# The windrf-fud service API

For any screen or program that wants what `windrf-fud` knows. The terminal screen uses nothing else.

## Connecting

The service listens on a Unix socket, `$XDG_RUNTIME_DIR/windrf-fud.sock`, open to your user only. Send
one JSON object per line with `cmd` and its arguments. One JSON object comes back per line, in order.
A refusal is `{"error": "why"}`.

From Python, use the client. It raises `DeviceError` when the service refuses or is gone:

    from windrf.fud.api import Fud
    fud = Fud()
    fud.state()["dets"]
    fud.radio("scan active")

Nothing is pushed. Ask for `state` as often as the screen redraws, twice a second is plenty, and for
`history` and `attacks` only while they are shown. The calls block for up to 5 seconds, so a
graphical screen should make them outside its drawing thread. One connection serves one thread.

## Commands

| cmd | Takes | Answers |
|---|---|---|
| `info` | | `api`, `commands`, `radio` (the settings allowed), `cats` |
| `state` | | everything around now, below |
| `ack` | `key` | `ok`. Quiets that detection's alarm. False if it is gone |
| `alarms` | `kinds`, `snooze` | `ok`, `kinds`, `until`. `kinds` are those that ring: `attack` (deauth, jamming), `hackdev`, `followed`. `snooze` is minutes, 0 ends it, -1 until turned back on. Lasts |
| `ignore` | `key` | `ok`. Ignores the device from now on. Refused for deauth and jamming alarms: each kind shares one key |
| `ignored` | | `entries`, such as `"ssid MyHomeWiFi"` |
| `unignore` | `entry` | `ok`. False if it was not listed |
| `history` | `n`, `cat`, `since`, `after` | `rows`, oldest first |
| `attacks` | `n`, `alarms` | `rows`, newest first. `alarms: true` leaves out the small ones |
| `wipe` | | `ok`. Deletes history and attacks, not recordings. Ask the user first |
| `radio` | `set` | `ok`. Takes a few seconds. `scan active` transmits: say so |
| `record` | `on` | `ok`, `file`. Recordings hold other people's addresses |
| `places` | `on` | `ok`. Keep where each detection is heard, from `windrf-gps`. Off unless the user asks for it. Lasts |

`n` is 50 unless given, 500 at most. `since` is a time. `after` is a row's `id`: only newer rows, for
following along. Times are Unix seconds. Signal is dBm. Addresses are 12 hex digits.

## state

| Field | Holds |
|---|---|
| `api` | this API's version, 3. It goes up when an old screen would misread a new service |
| `started`, `connected` | when the service started, and whether it hears anything, by sensor or backpack |
| `sensor_on` | whether the sensor is there. Without it `networks`, `ble`, `channels`, `attacks` and `sensor` have nothing new |
| `dets` | detections, below |
| `counts` | different devices per category since the start |
| `attacks` | `deauth` and `disassoc` frames since the start, and the `recent` entries, oldest first |
| `networks` | `[address, channel, signal, security, name as hex]`, strongest first |
| `ble` | `[address, last heard, signal, name]` for the last minute |
| `channels` | `[channel, frames per second]` |
| `sensor` | `firmware`, `board`, `uptime`, `lost` (records), `band`, `antenna`, `scan`, `guard` (channel, 0 for none) and more. Empty until it reports |
| `backpack` | null without the `windrf-backpack` service, else `connected` and `board` (its kind). Its waterfalls and readings are in the [backpack API](../backpack/API.md) |
| `guard` | the setting: `auto` or `off` |
| `recording` | `file` and `bytes` of the one being written, or null |
| `places_on` | whether places are kept |
| `alarms` | `kinds` that ring, and `until`: when a snooze ends, -1 for until turned back on, 0 for not snoozed. A detection whose alarm is off or snoozed is still listed red; it only does not ring |
| `errors` | the latest problems, as text to show |
| `scans` | network lists received |
| `hello`, `status` | the sensor's raw records. Use `sensor` instead |

Each of `dets` has `first`, `last`, `hits`, `best` (signal), `following`, `acked`, `quiet`,
`hops`, `was`, `spots` and `hit`. `spots` is `[time, latitude, longitude]` where it was heard, one per 100 m, at most 30 with the
first kept. Empty unless `places_on`, and never inside the wardrive's private places. A tracker that changed address keeps its entry: `hops` counts the changes, `was` is the
address before this one, and `key` is the new one. It is judged by signal and timing, so it can be wrong.

| Field | Holds |
|---|---|
| `key` | what `ack` and `ignore` take. A Bluetooth or Wi-Fi address, or a word for attacks |
| `cat` | `attack`, `hackdev`, `camera`, `drone`, `subghz` or `tracker` |
| `label`, `name` | what it is, and what it calls itself. Names come from strangers: show them as plain text |
| `rssi`, `src` | the last signal, and `B` for Bluetooth, `W` for Wi-Fi or `R` for the backpack's RF board |
| `via` | `backpack` if the sensor did not hear it itself, else empty |
| `conf` | `H`, `M` or `L`: how sure the match is |
| `active` | worth an alarm |

With only a backpack, `AirTag?` is an AirTag or an iPhone: it cannot tell. Those are not kept in the history, and nothing is
ever `following`.

`pack` is when the backpack last heard it, 0 for never, and `pack_rssi` how strongly. Where both hear a device, the
sensor's label and signal count.

It is alarming when it is `active` or `following`, and neither `quiet` nor `acked`. With a GPS position, a tracker is `following`
after 10 minutes once you are 300 m from where it was first heard. Without one, a change in the networks around counts.

## history

Each row is one visit: `id`, `key`, `cat`, `label`, `name`, `conf`, `src`, `active`, `following`, `first`,
`last`, `hits`, `best`, `hops`, `spots`.

## attacks

One entry per burst of deauth and disassociation frames. A minute of silence ends it.

| Field | Holds |
|---|---|
| `id`, `first`, `last` | its row, and when |
| `alarm` | judged an attack. The rest are kept to compare with: a few frames are normal |
| `deauth`, `disassoc` | frames counted |
| `channels`, `networks`, `senders`, `targets`, `reasons` | `{what: how many}`. A network is its name, or its address if the name is unknown |
| `mine` | aimed at the network the Pi is on |
| `best` | strongest signal, null if unknown |
| `pwnagotchi` | the name of a Pwnagotchi heard within 10 minutes, or empty. A suspect, not proof |

Only the first 8 frames of each channel visit arrive whole, so the named counts can add up to less than
`deauth` and `disassoc`. At most 16 different addresses are kept. Senders are easy to fake. `ffffffffffff` is everyone.

For one network, it alarms at 10 deauths in 7 seconds or 15 in a minute, with automatic repeats counted once.
It also alarms at 40 of any kind in 7 seconds, or a single one from `DE:AD:BE:EF:DE:AD`, the address
Pwnagotchis announce themselves from.
