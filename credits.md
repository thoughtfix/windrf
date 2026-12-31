# Credits

What WindRF took from other projects. Add a row in the same commit that takes something.

## Code and data

| From | License | What | Where |
|---|---|---|---|
| FUD-Firmware, thoughtfix | GPL-3.0 | detection rules and signature tables | `windrf/fud/classify.py`, `windrf/fud/data/` |
| FUD-Firmware, thoughtfix | GPL-3.0 | the PC link reader, from `examples/pc-link/fudlink.py` | `windrf/backpack/link.py` |
| Quartermaster and esp32-c5-companion | documents only | the node protocol, written anew from their descriptions | `windrf/core/node.py` |
| [esp32-c5-companion](https://github.com/pingequalab/esp32-c5-companion) 0.4.1, PINGEQUA Lab | MIT | the ESP32-C5's firmware, with one addition of ours | `companion/` |
| [SquachWatch-CYD](https://github.com/skizzophrenic/SquachWatch-CYD), Talking Sasquach | GPL-3.0 | part of FUD's signature table | `windrf/fud/data/` |
| FUD-Firmware, thoughtfix | GPL-3.0 | FUD-Boy's theme colors | `windrf/home/web/style.css` |
| [ESP-IDF](https://github.com/espressif/esp-idf), Espressif | Apache-2.0 | its libraries and bootloader, built into the C5 firmware | `companion/prebuilt/` |
| [arduino-esp32](https://github.com/espressif/arduino-esp32) 3.3.12, Espressif | LGPL-2.1 | the same | `companion/prebuilt/` |
| [xterm.js](https://github.com/xtermjs/xterm.js) 5.5.0 and its fit addon 0.10.0 | MIT | the terminal, unchanged | `windrf/home/web/lib/` |
| [Leaflet](https://leafletjs.com) 1.9.4 | BSD-2-Clause | the map, unchanged | `windrf/home/web/lib/` |
| [EFF's short word list](https://www.eff.org/dice) 1 | CC BY 3.0 US | the words of the remote access code, without "yo-yo" | `windrf/home/words.txt` |
| [Mainspring wind-up keys](https://commons.wikimedia.org/wiki/File:Mainspring_wind-up_keys.jpg), Anonimski, Wikimedia Commons | CC0 | photo of a winding key, cropped | `docs/winding-key.jpg` |

## Methods and facts, in our own code

| From | License | What | Where |
|---|---|---|---|
| [SquachWatch-CYD](https://github.com/skizzophrenic/SquachWatch-CYD), Talking Sasquach | GPL-3.0 | one version of following a tag to its new address by signal strength and timing, read before writing ours. The idea is older and has been discussed in many places. Taking a link back when the old address returns came from this version | `windrf/fud/hops.py` |
| [AirGuard](https://github.com/seemoo-lab/AirGuard), seemoo-lab | Apache-2.0 | which bits of Apple's Find My message tell an AirTag from an iPhone | `windrf/fud/classify.py` |
| Quartermaster, Valleytech | GPL-3.0 | keeping each device's strongest and weakest sighting, checks on the position, and the WiGLE file layout | `windrf/wardrive/` |

## Programs and maps we use as they are

| From | What |
|---|---|
| [readsb](https://github.com/wiedehopf/readsb) and [tar1090](https://github.com/wiedehopf/tar1090) | aircraft, and their map |
| [OpenWebRX+](https://luarvique.github.io/ppa/), Marat Fayzullin, from OpenWebRX by Jakob Ketterl and others | the web radio |
| [Meshtastic](https://meshtastic.org) | the mesh, and its page |
| [USGS The National Map](https://apps.nationalmap.gov) | map images, downloaded by the user |

## Looked at, not used yet

| From | License | What |
|---|---|---|
| [ESP32Marauder](https://github.com/justcallmekoko/ESP32Marauder), justcallmekoko | MIT | `CsiMotionModel`, motion from Wi-Fi channel readings. SquachWatch-CYD's motion screen is built on it |
| [SquachWatch-CYD](https://github.com/skizzophrenic/SquachWatch-CYD) | GPL-3.0 | keeping channel readings to one kind of frame |
