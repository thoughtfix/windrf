# The software, part by part

Part of the [vibecoder guide](../vibecoder_guide.md). Read it when a change crosses parts, or you need to know which part owns something.

Python 3, standard library plus `pyserial`, `rich` and `pillow`. The window is plain HTML, CSS and JavaScript with no
build step and no packages to install. Each part is `windrf/<part>/`, run as `bin/windrf-<part>`.

| Part | Command | Main files | Owns |
|---|---|---|---|
| [core](../windrf/core/README.md) | none | `service.py` (sockets), `unit.py` (systemd user units), `power.py`, `sensor.py`, `protocol.py`, `boards.py`, `daemon.py`, `recorder.py`, `geo.py` | shared code. No radio of its own |
| [fud](../windrf/fud/README.md) | `windrf-fud` | `engine.py` (no I/O), `classify.py` (rules), `detections.py`, `attacks.py`, `hops.py`, `guard.py`, `history.py`, `service.py`, `tui.py`, `api.py` | the ESP32-C5 |
| [backpack](../windrf/backpack/README.md) | `windrf-backpack` | `link.py`, `service.py`, `api.py`, `flash-fud.sh` | the FUD board |
| [gps](../windrf/gps/README.md) | `windrf-gps` | `service.py`, `back-to-nmea.py` | the GPS, through `gpsd` |
| [wardrive](../windrf/wardrive/README.md) | `windrf-wardrive` | `service.py`, `trips.py`, `home.py` | nothing: joins fud and gps |
| [planes](../windrf/planes/README.md) | `windrf-planes` | `cli.py` | the SDR, while on |
| [sdr](../windrf/sdr/README.md) | `windrf-sdr` | `cli.py`, `bookmarks.py` | the SDR, while on |
| [mesh](../windrf/mesh/README.md) | `windrf-mesh` | `cli.py`, `nodes.py` | the LoRa radio |
| [maps](../windrf/maps/README.md) | `windrf-maps` | `get.py` (downloads), `tiles.py` (on disk) | map tiles |
| [radio_test](../windrf/radio_test/README.md) | `windrf-radio-test` | `checks.py` | each radio, briefly, when no service has it |
| [home](../windrf/home/README.md) | `windrf-home` | `server.py`, `parts.py`, `auth.py`, `term.py`, `web/app.js`, `web/style.css`, `web/index.html` | nothing: asks the others |

**How they talk.** A background service answers on `$XDG_RUNTIME_DIR/windrf-<part>.sock`, one JSON object per line.
Clients use `Client` in `windrf/core/service.py`. Services run as systemd user units written by `windrf/core/unit.py`.
The window's server is one more client: it owns no radio. [architecture.md](../architecture.md) draws it.

**The window.** `windrf/home/cli.py` starts the server and Chromium with `--app`. `server.py` serves `web/` and passes
questions to the services. `parts.py` lists the parts that have a switch. `app.js` holds every page, listed in `PAGES`.
`style.css` holds the themes as CSS variables.
