#!/bin/sh
# windrf/backpack/flash-fud.sh MAC app.bin             writes FUD-Firmware's app (at 0x10000) to that board only. Its settings stay.
# windrf/backpack/flash-fud.sh MAC --backup whole.bin  reads the whole 8 MB flash first
# windrf/backpack/flash-fud.sh MAC NAME.factory.bin    writes a whole image at 0x0, for a board new to FUD. Erases its settings
#
# MAC is the board's, as in /dev/serial/by-id/. Only an ESP32-S3 is written: a StickS3 or a Cardputer ADV.
# Needs esptool 5 (pip install esptool), or ESPTOOL=path.
set -eu
[ $# -ge 2 ] || { sed -n 2,7p "$0" | cut -c3-; exit 2; }
MAC=$(echo "$1" | tr a-f A-F)
PORT=/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_$MAC-if00
[ -e "$PORT" ] || { echo "no board $MAC is connected"; exit 1; }
SOCK="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/windrf-backpack.sock"
if [ -S "$SOCK" ] && grep -qi "$MAC" "$HOME/.config/windrf/backpack-mac" 2>/dev/null; then
  echo "windrf-backpack is reading this board. Run bin/windrf-backpack stop first"; exit 1
fi
ET="${ESPTOOL:-$(command -v esptool || echo "$HOME/.local/bin/esptool")}"
low=$(echo "$MAC" | tr A-F a-f)
# The chip must answer as an ESP32-S3 with this MAC. The port's own name holds the MAC, so match the MAC line only.
info=$("$ET" --chip esp32s3 --port "$PORT" read-mac 2>&1) || { echo "not an ESP32-S3, or it did not answer: nothing written"; exit 1; }
echo "$info" | grep -qiE "^(BASE )?MAC: *$low\$" || { echo "wrong board, nothing written"; exit 1; }
if [ "$2" = --backup ]; then
  [ $# -ge 3 ] || { echo "where should the backup go?"; exit 2; }
  "$ET" --chip esp32s3 --port "$PORT" read-flash 0 0x800000 "$3"
else
  case "$2" in *.factory.bin) AT=0x0 ;; *) AT=0x10000 ;; esac
  "$ET" --chip esp32s3 --port "$PORT" write-flash "$AT" "$2"
fi
