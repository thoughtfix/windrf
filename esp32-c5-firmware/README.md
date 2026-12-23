# ESP32-C5 firmware

Turns an ESP32-C5 into a general radio sensor. It listens to Wi-Fi and Bluetooth LE and reports what
it hears over USB. It decides nothing, so any part of WindRF can use it. `windrf-fud` was the first.

One firmware for two boards, on the uConsole's internal USB port:

| Board | Antenna | Keeps while nobody reads |
|---|---|---|
| Seeed XIAO ESP32-C5 | U.FL connector, needs an antenna | 2 MB of records |
| Waveshare ESP32-C5-Zero | onboard or IPEX connector | 48 KB of records |

To flash it, `bin/windrf-flash c5 MAC` (esptool 5, from `./install.sh add firmware`). Without ESP-IDF it writes
`prebuilt/`, which is this source built with ESP-IDF 5.5, checked against `prebuilt/SHA256SUMS` first.

To build it yourself, ESP-IDF 5.5 in `~/esp/esp-idf`:

    esp32-c5-firmware/flash.sh                  # lists connected boards
    esp32-c5-firmware/flash.sh --adopt MAC      # choose the board, build, flash

It flashes only the board you chose, and only an ESP32-C5 with 4 MB or more.
After changing `main/`, build and copy `build/` into `prebuilt/` (the three `.bin` files, `flash_args`, and new
`SHA256SUMS`) in the same commit.

- [protocol.md](protocol.md): what it sends, and the commands it takes
- `main/main.c`: all of the code
- From Python, use `Sensor` in `windrf/core/sensor.py` and `parse` in `windrf/core/protocol.py`.
  One program can use the board at a time

## Testing

On the board itself. There are no tests that run without it.

    bin/windrf-radio-test c5      # answers, takes commands, hears Wi-Fi and Bluetooth
    bin/windrf-fud test           # catches 13 test signals sent by the Pi
