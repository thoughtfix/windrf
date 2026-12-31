#!/bin/sh
# windrf/backpack/flash-fud.sh MAC app.bin             writes FUD-Firmware's app (at 0x10000) to that board only. Its settings stay.
# windrf/backpack/flash-fud.sh MAC --backup whole.bin  reads the whole 8 MB flash first
# windrf/backpack/flash-fud.sh MAC NAME.factory.bin    writes a whole image at 0x0, for a board new to FUD. Erases its settings
#
# MAC is the board's, as in /dev/serial/by-id/. CHIP=esp32s3 (the default: FUD-Firmware's releases are ESP32-S3 builds
# today) is the chip the file was built for; the board must answer as that chip with that MAC, or nothing is written.
# Needs esptool 5 (pip install esptool), or ESPTOOL=path.
set -eu
[ $# -ge 2 ] || { sed -n 2,7p "$0" | cut -c3-; exit 2; }
MAC=$(echo "$1" | tr a-f A-F)
PORT=/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_$MAC-if00
[ -e "$PORT" ] || { echo "no board $MAC is connected"; exit 1; }
SOCK="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/windrf-backpack.sock"
if [ -S "$SOCK" ] && ! grep -qi "$MAC" "${XDG_CONFIG_HOME:-$HOME/.config}/windrf/c5-mac" 2>/dev/null; then
  echo "windrf-backpack may be reading this board. Run bin/windrf-backpack stop first"; exit 1
fi
ET="${ESPTOOL:-$(command -v esptool || echo "$HOME/.local/bin/esptool")}"
low=$(echo "$MAC" | tr A-F a-f)
# The board must answer as the build's chip with this MAC. The port's own name holds the MAC, so match the MAC line only.
CHIP=${CHIP:-esp32s3}
info=$("$ET" --chip "$CHIP" --port "$PORT" read-mac 2>&1) || { echo "not an $CHIP, which this build is for, or it did not answer: nothing written"; exit 1; }
echo "$info" | grep -qiE "^(BASE )?MAC: *$low\$" || { echo "wrong board, nothing written"; exit 1; }
if [ "$2" = --backup ]; then
  [ $# -ge 3 ] || { echo "where should the backup go?"; exit 2; }
  "$ET" --chip "$CHIP" --port "$PORT" read-flash 0 ALL "$3"
else
  case "$2" in *.factory.bin) AT=0x0 ;; *) AT=0x10000 ;; esac
  "$ET" --chip "$CHIP" --port "$PORT" write-flash "$AT" "$2"
fi
