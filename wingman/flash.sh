#!/bin/bash
# Build and flash Wingman onto the ESP32-C5 sensor. Most people use bin/windrf-flash wingman MAC instead.
#   wingman/flash.sh                 build, check the board, flash
#   wingman/flash.sh --adopt MAC     remember this board as the WindRF sensor, then the same
# Flashes only the remembered MAC, and only if it is an ESP32-C5 with 4 MB or more.
# Without ESP-IDF it flashes prebuilt/ instead of building, with esptool 5 (./install.sh add firmware).
set -euo pipefail
here=$(dirname "$(readlink -f "$0")")
conf="$HOME/.config/windrf/c5-mac"
idf="${IDF_PATH:-$HOME/esp/esp-idf}"

if [ "${1:-}" = --adopt ]; then
  [[ "${2:-}" =~ ^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$ ]] || { echo "usage: wingman/flash.sh --adopt AA:BB:CC:DD:EE:FF"; exit 1; }
  mkdir -p "$(dirname "$conf")"; echo "${2^^}" > "$conf"
fi

was_off=
board=$(cat "${XDG_CONFIG_HOME:-$HOME/.config}/windrf/board" 2>/dev/null || { command -v aiov2_ctl >/dev/null && echo aio-v2; } || true)
if [ "$board" = aio-v2 ] && ! pinctrl get 23 | grep -q '| hi'; then   # AIO v2 board, USB rail
  pinctrl set 23 op dh; was_off=1
fi
trap '[ -z "$was_off" ] || pinctrl set 23 op dl' EXIT
boards() { ls /dev/serial/by-id 2>/dev/null | sed -n 's/^usb-Espressif_USB_JTAG_serial_debug_unit_\(.*\)-if00$/\1/p'; }
wait_for() { for _ in $(seq 48); do boards | grep -qi "$1" && return 0; sleep 0.25; done; return 1; }

if [ ! -f "$conf" ]; then
  wait_for . || true
  echo "No sensor board chosen yet. Connected Espressif boards:"; boards | sed 's/^/  /'
  echo "Choose one with: wingman/flash.sh --adopt MAC"; exit 1
fi
mac=$(cat "$conf")
wait_for "$mac" || { echo "Board $mac is not connected."; exit 1; }
port="/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_$(boards | grep -i "$mac")-if00"

if [ -f "$idf/export.sh" ]; then
  . "$idf/export.sh" >/dev/null 2>&1
  cd "$here"
  [ -f build/build.ninja ] || idf.py reconfigure >/dev/null
  ninja -C build -j3 | tail -1
  et=(python -m esptool); out=build
else
  et=("$(command -v esptool || echo "$HOME/.local/bin/esptool")")
  [ -x "${et[0]}" ] || { echo "Neither ESP-IDF nor esptool is here. Run ./install.sh add firmware"; exit 1; }
  cd "$here/prebuilt" && sha256sum --quiet -c SHA256SUMS || { echo "prebuilt/ does not match its checksums. Nothing was flashed."; exit 1; }
  cd "$here"; out=prebuilt
  echo "No ESP-IDF here, so flashing the prebuilt firmware"
fi

for try in 1 2 3 4; do      # the first contact sometimes breaks off
  info=$("${et[@]}" --chip auto -p "$port" --after no_reset flash_id 2>&1) && break
  echo "Try $try: $(tail -1 <<<"$info")"
  [ $try -lt 4 ] || { echo "Cannot talk to the board. Nothing was flashed."; exit 1; }
  sleep 1; wait_for "$mac" || true
done
grep -q 'ESP32-C5' <<<"$info" || { echo "Not an ESP32-C5. Not flashing."; exit 1; }
size=$(sed -n 's/.*flash size: *\([0-9]*\)MB.*/\1/p' <<<"$info")
[ "${size:-0}" -ge 4 ] || { echo "Flash is ${size:-unknown} MB, need 4. Not flashing."; exit 1; }
echo "Board checked: ESP32-C5, ${size} MB"
cd "$out"
"${et[@]}" --chip esp32c5 -p "$port" -b 460800 --before default_reset --after hard_reset \
  write_flash @flash_args | grep -E 'Hash of data|rror'
echo "Flashed."
