# Sensor records, version 2

What `Sensor` in `sensor.py` gives, one ASCII line per record, and what a recording (`.wrf`) holds. The board speaks another
language, the [node protocol](../../companion/README.md): `companion.py` turns it into these. They are what Wingman, the
sensor's firmware up to WindRF 0.52b, sent by itself, so recordings from then still replay. The sensor does not match
signatures, WindRF does.

    $TYPE,field,field,...*XX

`XX` is the XOR of every character between `$` and `*`, in hex. Drop any line that fails it.
Addresses and data are plain hex.

## Records

`B`, `A`, `N` and `M` share one layout: `address,channel,rssi,a,b,data`

| Type | Meaning | a | b | data |
|---|---|---|---|---|
| `B` | BLE advertisement | address type | event type | advertisement |
| `A` | Wi-Fi network | `wifi_auth_mode_t` | 0 listed, 1 new, 2 changed | SSID, empty if hidden |
| `N` | end of the list of networks | networks sent | 0 | |
| `M` | management frame | 802.11 subtype | 0 | frame, up to 256 bytes |

A network is told at once when it is first heard, or when its name, channel or security changes. The whole list comes every 30 seconds. Networks
not heard for 90 seconds are forgotten.

`M` carries deauth (12) and disassoc (10), the first 8 of each channel visit. It also carries
Pwnagotchi and drone Remote ID beacons (8) and Remote ID action frames (13), one a second at most.

| Type | Fields |
|---|---|
| `C` | channel, ms listened, management frames, deauths, disassocs |
| `S` | uptime s, free heap, lowest free heap, lines dropped, 1, 0, band, empty, scan (`passive` or `active`), guarded channel or 0 |
| `H` | `companion`, firmware version, 2, empty, empty, board |
| `L` | only in old recordings: the records after this are this many seconds old, records lost so far |
| `E` | what is wrong, 0 |
| `K` | the setting or question just taken |

## Settings and questions

`Sensor.send` takes: `band 2`, `band 5`, `band all`, `guard N` (every other listening visit on channel N), `guard off`,
`scan passive` (the default) only listens, `scan active` sends Wi-Fi probe requests, `list` (give the networks now) and
`clear` (forget the networks).
