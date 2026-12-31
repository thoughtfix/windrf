# core: what every part shares

Needs `pyserial`.

- `CONFIG`, the settings directory, and `DeviceError`, for problems the user can act on
- `power.py`: the AIO v2 power rails. It sets the pins itself, because `aiov2_ctl LORA on` also
  starts `meshtasticd`
- `sensor.py`, `companion.py`, `protocol.py`: the link to the ESP32-C5, whose [firmware](../../companion/README.md) speaks the
  node protocol, and the [records](records.md) WindRF makes of it
- `service.py`: how parts and screens talk to a running service, by its name

[API.md](API.md) describes all of it, and the rules every service follows.

`tests/test_layout.py` checks that every part has a README and tests, and that the documents' links work.

    ./run-tests core
