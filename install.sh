#!/bin/sh
# Sets up what WindRF stands on, on Raspberry Pi OS or Debian 13 (trixie), 64-bit, with a desktop.
#
#   ./install.sh [--dry-run] add SETUP|PART...      set up, or again: a second run changes nothing
#   ./install.sh [--dry-run] remove SETUP|PART...   undo what add did, and only that
#   ./install.sh status                             what is added
#
# SETUP, one of:
#   basic      any Raspberry Pi: gpsd GPS on USB, FUD-Firmware boards and the ESP32-C5 sensor on USB,
#              and the tools to flash both. Add "sdr planes" for a USB RTL-SDR
#   uconsole   a ClockworkPi uConsole with the HackerGadgets AIO v2 board: basic, and the board's GPS, LoRa and SDR
#   extras     hardware that is not supported yet: says what, adds nothing
# PART, any of: base gps firmware aio mesh planes sdr aiov2-ctl
# --dry-run prints the commands and changes nothing.
#
# Nothing it adds starts at boot. Each part keeps a record in ~/.local/state/windrf/install/ of what it changed:
# the packages it installed (not those already there), the files it made, the lines it changed and what they were,
# and the groups it joined. remove puts back exactly those, and keeps a package another added part still needs.
set -eu
cd "$(dirname "$0")"
HERE=$(pwd)
STATE=${XDG_STATE_HOME:-$HOME/.local/state}/windrf/install
DRY=
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
usage() { sed -n 2,18p "$0" | cut -c3-; exit 2; }
[ $# -gt 0 ] || usage
TAB=$(printf '\t')

run() { echo "+ $*"; [ -n "$DRY" ] || "$@"; }
shell() { echo "+ $1"; [ -n "$DRY" ] || sh -c "$1"; }
# note KIND TEXT: adds a line to this part's record, once
note() { [ -n "$DRY" ] && return 0; mkdir -p "$STATE"; touch "$STATE/$PART.$1"; grep -qxF "$2" "$STATE/$PART.$1" || echo "$2" >> "$STATE/$PART.$1"; }
lines() { cat "$STATE/$1.$2" 2>/dev/null || true; }
added() { [ -f "$STATE/$1.added" ]; }
installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'; }

# apt_get PACKAGE...: installs them, and records as this part's the ones that were not there before
apt_get() {
  for p in "$@"; do note needs "$p"; installed "$p" || note pkgs "$p"; done
  run sudo apt-get install -y --no-install-recommends "$@"
}
# owns FILE: this part is about to make FILE; remove deletes it. A file that was already there is not its own
owns() { [ -e "$1" ] || note files "$1"; }
# set_line FILE KEY LINE: the line starting with KEY becomes LINE. remove puts back the line as it was, or takes it out
set_line() {
  if [ -z "$DRY" ] && ! cat "$STATE"/*.lines 2>/dev/null | cut -f1,2 | grep -qxF "$1$TAB$2"; then
    was=$(grep "^$2" "$1" 2>/dev/null | head -1 || true)
    note lines "$1$TAB$2$TAB${was:--}"
  fi
  if grep -q "^$2" "$1" 2>/dev/null; then shell "sudo sed -i 's|^$2.*|$3|' $1"
  else shell "echo '$3' | sudo tee -a $1 >/dev/null"; fi
}
# add_line FILE LINE: adds LINE if it is missing. remove takes out only a line this part added
add_line() { grep -qxF "$2" "$1" 2>/dev/null || { note appended "$1$TAB$2"; shell "echo '$2' | sudo tee -a $1 >/dev/null"; }; }
join_groups() {
  for g in "$@"; do
    getent group "$g" >/dev/null || continue
    id -nG "$USER" | tr ' ' '\n' | grep -qx "$g" || { note groups "$g"; run sudo usermod -aG "$g" "$USER"; }
  done
}
quiet() { for s in "$@"; do run sudo systemctl disable --now "$s" 2>/dev/null || true; done; }
repo_key() { owns "$2"; shell "curl -fsSL $1 | gpg --dearmor | sudo tee $2 >/dev/null"; }
repo_list() { owns "$1"; shell "echo '$2' | sudo tee $1 >/dev/null"; }
put() { owns "$2"; run sudo install -Dm 644 "$1" "$2"; }

# ---------------------------------------------------------------- the parts

base() {
  run sudo apt-get update
  apt_get python3 python3-serial python3-rich python3-pil python3-spidev python3-dbus python3-gi chromium iw git curl \
    raspi-utils-core xdg-user-dirs
  join_groups dialout gpio spi i2c plugdev
  desk=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
  for f in "${XDG_DATA_HOME:-$HOME/.local/share}/applications/windrf-home.desktop" "$desk/windrf-home.desktop"; do
    [ -e "$f" ] || note userfiles "$f"
  done
  run "$HERE/bin/windrf-home" --icon
  echo "Log out and back in once, for the groups."
}

gps() {
  # Any GPS gpsd knows. On USB it finds it by itself (USBAUTO); aio points it at the AIO v2 board's.
  apt_get gpsd gpsd-clients
  # Read only: otherwise gpsd switches the receiver to a binary mode that leaves out the satellites.
  set_line /etc/default/gpsd GPSD_OPTIONS= 'GPSD_OPTIONS="-b"'
  set_line /etc/default/gpsd USBAUTO= 'USBAUTO="true"'
  run sudo systemctl restart gpsd.socket
}

firmware() {
  # esptool 5, for windrf-flash: FUD-Firmware on a StickS3 or Cardputer ADV, and the sensor firmware on the ESP32-C5.
  apt_get pipx
  pipx list --short 2>/dev/null | grep -q '^esptool ' || note pipx esptool
  run pipx install --force 'esptool>=5'
  echo "esptool is in ~/.local/bin. If that is not on your PATH yet: pipx ensurepath, then open a new terminal."
}

aio() {
  # The AIO v2 board: its GPS on the CM5's first UART, its SX1262 on SPI1. WindRF switches the board's power rails itself.
  add_line /boot/firmware/config.txt dtparam=uart0
  add_line /boot/firmware/config.txt dtoverlay=spi1-1cs
  apt_get gpsd gpsd-clients
  set_line /etc/default/gpsd DEVICES= 'DEVICES="/dev/ttyAMA0"'
  # How WindRF knows this is the AIO v2 board without aiov2_ctl: windrf/core/power.py
  f=${XDG_CONFIG_HOME:-$HOME/.config}/windrf/board
  [ -e "$f" ] || note userfiles "$f"
  run mkdir -p "$(dirname "$f")"
  shell "echo aio-v2 > '$f'"
  echo "Restart once, for the UART and SPI."
}

mesh() {
  # meshtasticd for the AIO v2 board's SX1262. Other LoRa radios need their own file in /etc/meshtasticd/config.d/.
  repo_key https://download.opensuse.org/repositories/network:/Meshtastic:/beta/Debian_13/Release.key /etc/apt/trusted.gpg.d/network_Meshtastic_beta.gpg
  repo_list /etc/apt/sources.list.d/network:Meshtastic:beta.list 'deb http://download.opensuse.org/repositories/network:/Meshtastic:/beta/Debian_13/ /'
  run sudo apt-get update
  apt_get meshtasticd socat gpsd-clients
  quiet meshtasticd
  put windrf/mesh/aio-v2-lora.yaml /etc/meshtasticd/config.d/windrf-aio-v2.yaml
  put windrf/mesh/windrf-mesh-gps.service /etc/systemd/system/windrf-mesh-gps.service
  put windrf/mesh/meshtasticd.service.d.conf /etc/systemd/system/meshtasticd.service.d/windrf-gps.conf
  run sudo systemctl daemon-reload
}

planes() {
  # tar1090 from the ClockworkPi apt repository. Installing it also builds readsb.
  repo_key https://raw.githubusercontent.com/ak-rex/ClockworkPi-apt/main/debian/KEY.gpg /etc/apt/trusted.gpg.d/ak-rex.gpg
  repo_list /etc/apt/sources.list.d/ak-rex.list 'deb [arch=arm64] https://raw.githubusercontent.com/ak-rex/ClockworkPi-apt/main/debian stable main'
  run sudo apt-get update
  apt_get tar1090 rtl-sdr
  quiet readsb
}

sdr() {
  owns /usr/share/keyrings/openwebrx-plus.gpg
  shell "curl -fsSL https://luarvique.github.io/ppa/openwebrx-plus.gpg | sudo gpg --dearmor --yes -o /usr/share/keyrings/openwebrx-plus.gpg"
  repo_list /etc/apt/sources.list.d/openwebrx-plus.list 'deb [arch=arm64 signed-by=/usr/share/keyrings/openwebrx-plus.gpg] https://luarvique.github.io/ppa/trixie ./'
  put windrf/sdr/apt-preferences /etc/apt/preferences.d/openwebrx-plus
  put windrf/sdr/openwebrx.service.d.conf /etc/systemd/system/openwebrx.service.d/windrf.conf
  put windrf/sdr/openwebrx.conf /etc/openwebrx/openwebrx.conf.d/windrf.conf
  # Masked while it installs, so it does not start
  installed openwebrx || run sudo systemctl mask openwebrx
  run sudo apt-get update
  apt_get openwebrx nmux lame rtl-sdr
  run sudo systemctl unmask openwebrx
  quiet openwebrx
}

aiov2_ctl() {
  # HackerGadgets' tool for the AIO v2 board's power rails, for switching them by hand. WindRF does not need it.
  apt_get git python3
  for f in /usr/local/bin/aiov2_ctl /usr/local/share/aiov2_ctl /etc/bash_completion.d/aiov2_ctl \
    /usr/share/applications/aiov2_ctl.desktop /etc/systemd/system/aiov2-rails-boot.service; do owns "$f"; done
  [ -d "$HOME/aiov2_ctl" ] || { note userfiles "$HOME/aiov2_ctl"; run git clone https://github.com/hackergadgets/aiov2_ctl.git "$HOME/aiov2_ctl"; }
  run sh -c "cd '$HOME/aiov2_ctl' && sudo python3 ./aiov2_ctl.py --install"
  echo "Its install adds aiov2-rails-boot.service, which sets each rail at startup as aiov2_ctl was told. Leave them all off."
}

extras() {
  cat <<'E'
Not supported yet, so nothing is added for these. todo.md tracks them:
  - Heltec V4 with Meshtastic and GPS, over USB
  - CYD companions, such as SquachWatch-CYD as a USB data source
E
}

# ---------------------------------------------------------------- undoing a part

undo() {
  [ "$PART" = aiov2-ctl ] && quiet aiov2-rails-boot.service
  # Lines first, while the files are still there
  lines "$PART" lines | while IFS="$TAB" read -r file key was; do
    [ -e "$file" ] || continue
    if [ "$was" = - ]; then shell "sudo sed -i '\\|^$key|d' $file"
    else shell "sudo sed -i 's|^$key.*|$was|' $file"; fi
  done
  lines "$PART" appended | while IFS="$TAB" read -r file line; do
    [ -e "$file" ] && shell "sudo sed -i '\\|^$line\$|d' $file"
  done
  # Packages: those this part installed and no other added part needs. Another part that needs one takes it over
  gone=
  for p in $(lines "$PART" pkgs); do
    heir=
    for other in "$STATE"/*.added; do
      [ -e "$other" ] || continue
      o=$(basename "$other" .added); [ "$o" = "$PART" ] && continue
      lines "$o" needs | grep -qxF "$p" && { heir=$o; break; }
    done
    if [ -n "$heir" ]; then echo "keeping $p: $heir needs it"; [ -n "$DRY" ] || echo "$p" >> "$STATE/$heir.pkgs"
    else gone="$gone $p"; fi
  done
  [ -z "$gone" ] || run sudo apt-get purge -y $gone
  for f in $(lines "$PART" files); do [ -e "$f" ] && run sudo rm -rf "$f"; done
  for f in $(lines "$PART" userfiles); do [ -e "$f" ] && run rm -rf "$f"; done
  for g in $(lines "$PART" groups); do run sudo gpasswd -d "$USER" "$g"; done
  for x in $(lines "$PART" pipx); do run pipx uninstall "$x"; done
  [ -z "$(lines "$PART" files)" ] || run sudo systemctl daemon-reload
  case "$(lines "$PART" files)" in *sources.list.d*) run sudo apt-get update ;; esac
  [ -n "$DRY" ] || rm -f "$STATE/$PART".*
  [ -z "$gone" ] || echo "What these pulled in can go too, if nothing else uses it: sudo apt autoremove"
}

# ---------------------------------------------------------------- the command

ORDER="base gps firmware aio mesh planes sdr aiov2-ctl extras"
expand() {
  for a in "$@"; do
    case $a in
      basic) echo base gps firmware ;;
      uconsole) echo base gps firmware aio mesh planes sdr ;;
      base|gps|firmware|aio|mesh|planes|sdr|aiov2-ctl|extras) echo "$a" ;;
      *) echo "no such part: $a" >&2; exit 2 ;;
    esac
  done
}
verb=$1; shift
case $verb in
  status)
    for p in $ORDER; do
      added "$p" && echo "$p: added. $(lines "$p" pkgs | wc -l) packages, $(lines "$p" files | wc -l) files of its own"
    done
    ls "$STATE"/*.added >/dev/null 2>&1 || echo "nothing added yet"
    exit 0 ;;
  add|remove) [ $# -gt 0 ] || usage ;;
  *) usage ;;
esac
want=$(expand "$@") || exit 2
if [ "$verb" = add ]; then
  for PART in $ORDER; do
    echo " $want " | tr '\n' ' ' | grep -q " $PART " || continue
    echo "== add $PART"
    case $PART in aiov2-ctl) aiov2_ctl ;; *) $PART ;; esac
    [ "$PART" = extras ] || note added "$(date +%F)"
  done
else
  for PART in $(echo "$ORDER" | tr ' ' '\n' | tac); do
    echo " $want " | tr '\n' ' ' | grep -q " $PART " || continue
    added "$PART" || { [ "$PART" = extras ] || echo "== $PART was not added here"; continue; }
    echo "== remove $PART"
    undo
  done
fi
echo "Done. Next steps are in INSTALL.md."
