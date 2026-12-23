# Sensor protocol, version 2

The ESP32-C5 sends one ASCII line per record over USB serial. The host matches signatures, the
sensor does not.

    $TYPE,field,field,...*XX

`XX` is the XOR of every character between `$` and `*`, in hex. Drop any line that fails it.
Addresses and data are plain hex.

## Sensor to host

`B`, `A`, `N` and `M` share one layout: `address,channel,rssi,a,b,data`

| Type | Meaning | a | b | data |
|---|---|---|---|---|
| `B` | BLE advertisement | address type | event type | advertisement |
| `A` | Wi-Fi network | `wifi_auth_mode_t` | 0 listed, 1 new, 2 changed | SSID, empty if hidden |
| `N` | end of the list of networks | networks sent | 0 | |
| `M` | management frame | 802.11 subtype | 0 | frame, up to 512 bytes |

A network is told at once when it is first heard, or when its name, channel or security changes. At
most 20 a second, and the same one once a second. The whole list comes every 30 seconds. Networks
not heard for 90 seconds are forgotten.

`M` carries deauth (12) and disassoc (10), the first 8 of each channel visit. It also carries
Pwnagotchi and drone Remote ID beacons (8) and Remote ID action frames (13), one a second at most.

| Type | Fields |
|---|---|
| `C` | channel, ms listened, frames, deauths, disassocs |
| `S` | uptime s, free heap, lowest free heap, records dropped, BLE on, paused, band, antenna (`int` or `ext`), scan (`passive` or `active`), guarded channel or 0 |
| `H` | `windrf-c5` (later builds may say `wingman`; WindRF takes both), firmware version, protocol version, ESP-IDF version, why it last started, board (`xiao` or `waveshare`) |
| `L` | the records after this are this many seconds old, records lost so far |
| `E` | what failed, error code |
| `K` | the command just accepted |

While nobody reads, records wait in memory and repeats are thinned out. When memory is full the
oldest go first. `L,0` means the records are live again. `S`, `H`, `E` and `K` never wait.

## Host to sensor

One command per line: `hello`, `pause`, `resume`, `band 2`, `band 5`, `band all`,
`list` (send the networks now), `clear` (forget networks and waiting records),
`guard N` (spend two thirds of the time on channel N, if its band is on), `guard off`,
`antenna int` (onboard, the default at power on), `antenna ext` (IPEX connector). The XIAO always uses its connector.
`scan passive` (the default at power on) only listens. `scan active` sends BLE scan requests and
Wi-Fi probe requests, from random addresses made at each start. Anything else is ignored.
