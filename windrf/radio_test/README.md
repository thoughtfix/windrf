# radio_test: is every radio working?

    bin/windrf-radio-test                  # all of them, about 15 seconds
    bin/windrf-radio-test sdr gps          # only these
    bin/windrf-radio-test --save           # remember today's signal levels as good

Checks the ESP32-C5, SDR, LoRa, GPS, and the Pi's own Wi-Fi, Bluetooth and Ethernet. It transmits
nothing. After `--save`, a signal that drops 12 dB or more is a warning. Radios in use by another
service are skipped. Power rails that were off are turned off again after.

Needs `rtl_power`, `iw`, `hciconfig`, `pinctrl` and Python's `spidev`.

## Development

    ./run-tests radio_test
