#!/bin/sh
# Sets up what WindRF stands on, on Raspberry Pi OS or Debian 13 (trixie), 64-bit, with a desktop.
#
#   ./install.sh                                    asks, part by part, what to add and remove
#   ./install.sh [--dry-run] add SETUP|PART...      set up, or again: a second run changes nothing
#   ./install.sh [--dry-run] remove SETUP|PART...   undo what add did, and only that
#   ./install.sh status                             what is added
#
# SETUP, one of:
#   basic      any Raspberry Pi: gpsd GPS on USB, FUD-Firmware and ESP32-C5 boards on USB,
#              and the tools to flash both. Add "sdr planes" for a USB RTL-SDR
#   uconsole   a ClockworkPi uConsole with the HackerGadgets AIO v2 board: basic, and the board's GPS, LoRa and SDR
#   extras     hardware that is not supported yet: says what, adds nothing
# PART, any of: base gps firmware aio mesh planes sdr aiov2-ctl
# --dry-run prints the commands and changes nothing.
#
# Nothing it adds starts at boot. Each part keeps a record in ~/.local/state/windrf/install/ of what it changed:
# the packages it installed (not those already there) and what apt pulled in with them, the files it made, the lines
# it changed and what they were, and the groups it joined. remove puts back exactly those, and keeps a package another
# added part still needs. A part whose add stopped half way can be added again, or removed.
set -eu
cd "$(dirname "$0")"
HERE=$(pwd)
STATE=${XDG_STATE_HOME:-$HOME/.local/state}/windrf/install
DRY=
[ "${1:-}" = --dry-run ] && { DRY=1; shift; }
usage() { sed -n 2,20p "$0" | cut -c3-; exit 2; }
[ $# -gt 0 ] || [ -t 0 ] || usage
TAB=$(printf '\t')

run() { echo "+ $*"; [ -n "$DRY" ] || "$@"; }
shell() { printf "+ %s\n" "$1"; [ -n "$DRY" ] || sh -c "$1"; }
# note KIND TEXT: adds a line to this part's record, once
note() { [ -n "$DRY" ] && return 0; mkdir -p "$STATE"; touch "$STATE/$PART.$1"; grep -qxF "$2" "$STATE/$PART.$1" || echo "$2" >> "$STATE/$PART.$1"; }
lines() { cat "$STATE/$1.$2" 2>/dev/null || true; }
added() { [ -f "$STATE/$1.added" ]; }
# begun PART: it left a record, even if its add stopped half way. remove undoes that too
begun() { ls "$STATE/$1".* >/dev/null 2>&1; }
installed() { dpkg-query -W -f='${Status}' "$1" 2>/dev/null | grep -q 'install ok installed'; }

# apt_get PACKAGE...: installs them, and records as this part's the ones that were not there before
# What apt pulls in with them is recorded too, as deps: remove takes back those no longer needed
apt_get() {
  for p in "$@"; do note needs "$p"; installed "$p" || note pkgs "$p"; done
  before=$(dpkg-query -W -f='${Package}\n' | sort)
  run sudo apt-get install -y --no-install-recommends "$@"
  [ -n "$DRY" ] && return 0
  dpkg-query -W -f='${Package}\n' | sort > "$STATE/.after"
  printf '%s\n' "$before" | comm -13 - "$STATE/.after" | while read -r d; do
    printf ' %s ' "$*" | grep -q " $d " || note deps "$d"
  done
  rm -f "$STATE/.after"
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
put() { owns "$(dirname "$2")"; owns "$2"; run sudo install -Dm 644 "$1" "$2"; }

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
  # esptool 5, for windrf-flash: FUD-Firmware on a StickS3 or Cardputer ADV, and esp32-c5-companion on the ESP32-C5.
  installed pipx || { note userfiles "$HOME/.local/state/pipx"; note userfiles "$HOME/.local/share/pipx"; }
  apt_get pipx
  pipx list --short 2>/dev/null | grep -q '^esptool ' || note pipx esptool
  run pipx install --force 'esptool>=5'
  echo "esptool is in ~/.local/bin. If that is not on your PATH yet: pipx ensurepath, then open a new terminal."
}

aio() {
  # The AIO v2 board: its GPS on the CM5's first UART, its SX1262 on SPI1. WindRF switches the board's power rails itself.
  # The board is meant to be set up and tested with HackerGadgets' own instructions first; this only says so if not.
  has_aiov2_ctl || echo "No aiov2_ctl here. Set up and test the AIO v2 board with HackerGadgets' instructions first: https://github.com/hackergadgets/aiov2_ctl"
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
  # The package's own script builds readsb and puts readsb and tar1090 where no package owns them. When this part
  # brings tar1090 in, all of that is its own, and so are the web server settings it writes when it brings lighttpd in.
  # The script also stops unless it finds an aircraft file, which readsb only writes with an SDR plugged in:
  # an empty one stands in while it installs.
  mine() { installed "$1" && ! lines planes pkgs | grep -qx "$1" && return 1; return 0; }
  lighttpd_was=; mine lighttpd || lighttpd_was=yes
  if mine tar1090; then
    for f in /usr/bin/readsb /usr/bin/viewadsb /lib/systemd/system/readsb.service /lib/systemd/system/tar1090.service \
             /etc/default/readsb /etc/default/tar1090 /usr/local/share/adsb-wiki /usr/local/share/tar1090 \
             /etc/systemd/system/default.target.wants/readsb.service; do
      note files "$f"
    done
  fi
  if [ -z "$lighttpd_was" ]; then
    for f in 07-mod_alias 07-mod_setenv 47-stat-cache 88-tar1090 95-tar1090-otherport; do
      note files /etc/lighttpd/conf-available/$f.conf; note files /etc/lighttpd/conf-enabled/$f.conf
    done
  fi
  # systemd empties /run/readsb when readsb stops, and the build restarts it: kept until the install is done
  stub=; [ -e /run/readsb/aircraft.json ] || stub=yes
  if [ -n "$stub" ]; then
    shell "sudo mkdir -p /etc/systemd/system/readsb.service.d && printf '[Service]\\nRuntimeDirectoryPreserve=yes\\n' | sudo tee /etc/systemd/system/readsb.service.d/windrf-install.conf >/dev/null"
    run sudo systemctl daemon-reload
    shell "sudo mkdir -p /run/readsb && echo '{\"now\":0,\"aircraft\":[]}' | sudo tee /run/readsb/aircraft.json >/dev/null"
  fi
  apt_get tar1090 rtl-sdr lighttpd
  if [ -n "$stub" ]; then
    run sudo rm -f /etc/systemd/system/readsb.service.d/windrf-install.conf /run/readsb/aircraft.json
    run sudo rmdir --ignore-fail-on-non-empty /etc/systemd/system/readsb.service.d
    run sudo systemctl daemon-reload
  fi
  quiet readsb tar1090
  # lighttpd serves the tar1090 page. When this part brought it in, it runs only while readsb does, not from boot
  if [ -z "$lighttpd_was" ]; then
    put windrf/planes/readsb.service.d.conf /etc/systemd/system/readsb.service.d/windrf.conf
    put windrf/planes/lighttpd.service.d.conf /etc/systemd/system/lighttpd.service.d/windrf.conf
    run sudo systemctl daemon-reload
    quiet lighttpd
  fi
}

sdr() {
  owns /etc/openwebrx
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
  # pipx's own installs go first, while pipx is still there
  for x in $(lines "$PART" pipx); do run pipx uninstall "$x"; done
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
  # What came in with them: those apt would now autoremove, if it counted what other packages only suggest or
  # recommend, and no other added part needs or pulled in. Anything else on the system is left alone
  if [ -n "$(lines "$PART" deps)" ]; then
    spare=$(apt-get -s autoremove -o APT::AutoRemove::SuggestsImportant=false -o APT::AutoRemove::RecommendsImportant=false \
            2>/dev/null | awk '/^Remv /{print $2}' | sed 's/:.*//')
    extra=
    for d in $(lines "$PART" deps); do
      echo "$spare" | grep -qxF "$d" || continue
      keep=
      for other in "$STATE"/*.added; do
        [ -e "$other" ] || continue
        o=$(basename "$other" .added); [ "$o" = "$PART" ] && continue
        { lines "$o" needs; lines "$o" deps; lines "$o" pkgs; } | grep -qxF "$d" && { keep=yes; break; }
      done
      [ -n "$keep" ] || extra="$extra $d"
    done
    [ -z "$extra" ] || run sudo apt-get purge -y $extra
  fi
  for f in $(lines "$PART" files); do [ -e "$f" ] && run sudo rm -rf "$f"; done
  for f in $(lines "$PART" userfiles); do [ -e "$f" ] && run rm -rf "$f"; done
  for g in $(lines "$PART" groups); do run sudo gpasswd -d "$USER" "$g"; done
  [ -z "$(lines "$PART" files)" ] || run sudo systemctl daemon-reload
  case "$(lines "$PART" files)" in *sources.list.d*) run sudo apt-get update ;; esac
  [ -n "$DRY" ] || rm -f "$STATE/$PART".*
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
# With no arguments, in a terminal: what is there, then each part with the answer it suggests. It ends by running
# this script with add and remove, so it does nothing the arguments cannot.
# The same sign WindRF goes by (windrf/core/power.py). Not command -v: this script has a function by that name.
has_aiov2_ctl() { [ -x /usr/local/bin/aiov2_ctl ] || [ -x /usr/bin/aiov2_ctl ]; }
yes_no() {    # question, default y or n
  while :; do
    printf '%s [%s] ' "$1" "$([ "$2" = y ] && echo Y/n || echo y/N)"
    read -r a || exit 1
    case ${a:-$2} in [Yy]*) return 0 ;; [Nn]*) return 1 ;; esac
  done
}
menu() {
  model=$(tr -d '\0' < /proc/device-tree/model 2>/dev/null || true)
  esp=$(ls /dev/serial/by-id 2>/dev/null | grep -c Espressif || true)
  sdr=$(lsusb 2>/dev/null | grep -c -i -E '0bda:283[28]' || true)
  echo "WindRF installer. Enter takes the answer in capitals. Nothing starts at boot, and remove undoes each part."
  echo
  echo "This is ${model:-a machine WindRF cannot name}. On USB: $esp ESP32 board(s), $sdr RTL-SDR(s)."
  setup=basic
  if has_aiov2_ctl; then
    setup=uconsole; echo "HackerGadgets' aiov2_ctl is here, so this has an AIO v2 board: the full suite fits."
  else
    case $model in *"Compute Module 5"*)
      echo "A CM5, but no aiov2_ctl. For the full suite, set the AIO v2 board up and test it first with"
      echo "HackerGadgets' instructions (https://github.com/hackergadgets/aiov2_ctl), then run this again." ;;
    esac
  fi
  echo
  printf 'Setup: 1 basic, any Raspberry Pi; 2 uconsole, with the AIO v2 board; 3 none, part by part [%s] ' "$([ $setup = uconsole ] && echo 2 || echo 1)"
  read -r a || exit 1
  case ${a:-x} in 1) setup=basic ;; 2) setup=uconsole ;; 3) setup= ;; x) ;; *) echo "1, 2 or 3"; exit 2 ;; esac
  suggest=" $(expand ${setup:-base}) "
  [ "$sdr" -gt 0 ] && suggest="$suggest planes sdr "
  add= rm=
  echo
  for p in base gps firmware aio mesh planes sdr aiov2-ctl; do
    case $p in
      base) what="Python libraries, Chromium, the menu entry. Every part needs it" ;;
      gps) what="gpsd, read only, for a GPS on USB or the AIO v2's" ;;
      firmware) what="esptool, to flash FUD-Firmware and ESP32-C5 boards" ;;
      aio) what="the AIO v2 board's UART, SPI and GPS. Only on a uConsole with one. Restart after" ;;
      mesh) what="Meshtastic on the AIO v2's LoRa. It transmits while it is on" ;;
      planes) what="aircraft on a map, with an RTL-SDR. Builds readsb: a few minutes" ;;
      sdr) what="Listen: OpenWebRX+, with an RTL-SDR" ;;
      aiov2-ctl) what="HackerGadgets' power switches by hand. WindRF does not need it" ;;
    esac
    if added "$p"; then
      yes_no "$p, added: $what. Keep it?" y || rm="$rm $p"
    else
      d=n; case $suggest in *" $p "*) d=y ;; esac
      begun "$p" && echo "  ($p stopped half way last time)"
      yes_no "$p: $what. Add it?" $d && add="$add $p" || { begun "$p" && rm="$rm $p"; }
    fi
  done
  echo
  [ -n "$add$rm" ] || { echo "Nothing to change."; exit 0; }
  [ -z "$add" ] || echo "Add:$add"
  [ -z "$rm" ] || echo "Remove:$rm"
  printf 'Go ahead? y yes, d show the commands first, n no [n] '
  read -r a || exit 1
  case ${a:-n} in
    [Dd]*) [ -z "$add" ] || sh "$HERE/install.sh" --dry-run add $add; [ -z "$rm" ] || sh "$HERE/install.sh" --dry-run remove $rm
           yes_no "Go ahead?" n || exit 0 ;;
    [Yy]*) ;;
    *) exit 0 ;;
  esac
  [ -z "$rm" ] || sh "$HERE/install.sh" remove $rm
  [ -z "$add" ] || sh "$HERE/install.sh" add $add
  exit 0
}
[ $# -gt 0 ] || menu
verb=$1; shift
case $verb in
  status)
    for p in $ORDER; do
      added "$p" && echo "$p: added. $(lines "$p" pkgs | wc -l) packages, $(lines "$p" files | wc -l) files of its own"
      ! added "$p" && begun "$p" && echo "$p: stopped half way. Add it again, or remove it to undo what it did"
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
    begun "$PART" || { [ "$PART" = extras ] || echo "== $PART was not added here"; continue; }
    added "$PART" || echo "== $PART stopped half way when it was added: undoing what it did"
    echo "== remove $PART"
    undo
  done
fi
echo "Done. Next steps are in INSTALL.md."
