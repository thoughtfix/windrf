# planes: aircraft overhead

Turns on the SDR and the installed [readsb](https://github.com/wiedehopf/readsb), which decodes aircraft. The map is
[tar1090](https://github.com/wiedehopf/tar1090), as a page in `windrf-home` with our offline maps.

    bin/windrf-planes start
    bin/windrf-planes status            # aircraft heard now
    bin/windrf-planes stop              # and the SDR's power, if this turned it on

- Only one program can use the SDR at a time, so this and [sdr](../sdr/README.md) take turns
- `readsb` is a system service, so starting it needs `sudo` without a password

## For other parts

`windrf/planes/cli.py`: `running()`, and `aircraft()` from `/run/readsb/aircraft.json`.
