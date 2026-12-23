# mesh: Meshtastic on the SX1262

Turns on the LoRa radio and the installed `meshtasticd`. Its own page is the Mesh page in `windrf-home`.

    bin/windrf-mesh start               # THIS TRANSMITS: it announces your node
    bin/windrf-mesh status
    bin/windrf-mesh stop

- `meshtasticd` is a system service, so starting it needs `sudo` without a password
- Radio: SPI 1.0, IRQ 26, busy 24, reset 25, antenna switch on DIO2, 1.8 V crystal supply on DIO3

## Sharing the GPS

`meshtasticd` can only read a serial port, and the real one belongs to `gpsd`. So it gets a virtual one that `gpsd` feeds. It comes
and goes with `meshtasticd`, however that is started:

    sudo install -m 644 windrf/mesh/windrf-mesh-gps.service /etc/systemd/system/
    sudo install -Dm 644 windrf/mesh/meshtasticd.service.d.conf /etc/systemd/system/meshtasticd.service.d/windrf-gps.conf
    sudo systemctl daemon-reload

Then set every `SerialPath` under `GPS:` in `/etc/meshtasticd/config.yaml` to `/run/windrf-mesh-gps/tty`. It needs `socat` and `gpspipe`.
`./install.sh add mesh` does all of this with [aio-v2-lora.yaml](aio-v2-lora.yaml) in `/etc/meshtasticd/config.d/`, which also has
the AIO v2 board's radio settings.

- Meshtastic has a setting of its own for this: Position, GPS Mode. If it says NOT_PRESENT, it never looks
- **With it on, your node tells others where you are**, as exactly as each channel's position setting allows
- The GPS needs power: turn on `windrf-gps`
- Meshtastic looks for known chips first, so a position takes about a minute longer

Tested on the air with a Heltec V4: encrypted direct messages both ways.

Meshtastic allows one program at a time on its TCP port, 4403. A second one and the first keep disconnecting each other.

To test without transmitting: leave the LORA rail off, and run `meshtasticd` with its own folder and a config file that has
`Lora: Module: sim`. Its `-s` option simulates too, but ignores the config file and serves no page.

**On the map.** While Mesh is on, nodes that share their position show on WindRF's map. WindRF reads Meshtastic's node list
through its API (port 4403) at most once a minute, and only while no other program uses it: Meshtastic serves one at a time.
