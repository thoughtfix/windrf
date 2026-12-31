# fud: Find Unwelcome Devices

Looks for the same things as [FUD](https://github.com/thoughtfix/FUD-Firmware): cameras, trackers,
drones, hacker gadgets and Wi-Fi attacks. It listens with a
[StickS3 or Cardputer that runs FUD-Firmware](../backpack/README.md), with an [ESP32-C5](../../companion/README.md), or
with both. One is enough, and more makes it better:

| | FUD-Firmware board (StickS3) | ESP32-C5 | Both |
|---|---|---|---|
| Cameras, drones, hacker gadgets, trackers, deauth alarms | yes | yes | yes |
| Tells AirTags from iPhones | no | yes | yes |
| Says when a tracker follows you | with the GPS | yes | yes |
| Networks, Bluetooth devices, channels, attacks in detail, wardriving | no | yes | yes |
| 5 GHz | no | yes | yes |
| 433 MHz and 2.4 GHz jamming | with an RF pack | no | with an RF pack |

With only a StickS3, start [windrf-backpack](../backpack/README.md) first.

    bin/windrf-fud start                # listen in the background
    bin/windrf-fud watch                # live screen, on its own or on the background service
    bin/windrf-fud status
    bin/windrf-fud log                  # past detections. --follow for new ones
    bin/windrf-fud attacks              # deauth attacks, in detail
    bin/windrf-fud stop
    bin/windrf-fud test                 # check detection over the air

It runs until you stop it or the Pi restarts. It never starts by itself. `--record` and changes made in the Menu last until the next boot.

While the service runs:

    bin/windrf-fud radio "scan active"  # or any other radio setting. --help lists them
    bin/windrf-fud record on            # save the raw stream, off to stop
    bin/windrf-fud ignored              # --remove "ssid MyHomeWiFi" to hear it again
    bin/windrf-fud api                  # what other programs can ask

More for `watch`, when the service is not running:

    bin/windrf-fud watch --plain        # one line per detection
    bin/windrf-fud watch --private      # hide names, for screenshots
    bin/windrf-fud watch --band all     # 2.4 and 5 GHz. The default is 2.4 only for now
    bin/windrf-fud watch --active       # also send Wi-Fi probe requests. Works with start too

The live screen is laid out like FUD-Boy: Zuse and the counts on Home, then lists, details, and
Find, which follows one Bluetooth device by signal strength. It is made for the uConsole: small and
keyboard only. An alarm fills Home until you deal with it.

| Key | Does |
|---|---|
| Arrows | move. In lists, Left and Right jump a page |
| Enter | open, choose |
| Esc | back. On an alarm, acknowledge |
| h or Home, m | Home, Menu |
| a, i | acknowledge, ignore this device from now on |
| q | quit |

The Menu holds the rest: attack watch, history, networks, Bluetooth, channels, the radio settings,
recording and the ignore list. History, recording and the ignore list need the service.

**Which alarms ring.** Attacks (deauth, jamming), hacker gadgets and followed devices each ring unless turned off,
and all of them can be snoozed for a while or until turned back on: Settings, Alarms, in `windrf-home`, or the
service's `alarms` command. It is kept in `~/.config/windrf/alarms.json`, and this screen follows it. A detection
that does not ring is still red in the lists.

**Attack watch.** Deauth frames throw devices off Wi-Fi. A few are normal, when something leaves a
network. WindRF alarms at 10 in 7 seconds or 15 in a minute for one network, not counting a radio's automatic
repeats, at 40 in 7 seconds in all, or at a single one from `DE:AD:BE:EF:DE:AD`,
the address Pwnagotchis announce themselves from. Each burst becomes one entry: when, how many,
which channel and network, who it was aimed at, and whether a Pwnagotchi was near. Sender addresses are
easy to fake. WindRF only listens for these, it never sends them.

**Guarding.** One radio cannot hear every channel at once. The ESP32-C5 scans for networks, hears Bluetooth, and
listens for attacks on one channel after another, about a third of the time. When the Pi is on Wi-Fi, every other look
is at your own network's channel. If that
channel is on a band it is not using, it guards the same network's other channel if it has one.
`--no-guard`, or Guard in the Menu, gives every channel the same time.

**Active scans** send Wi-Fi probe requests, which finds networks sooner. Others can notice that someone is asking. Off by
default. Bluetooth only listens: a device that gives its name only when asked is known by it once somebody else asks.

**The self-test** makes the Pi's Bluetooth imitate 10 devices, one at a time, and checks that the
ESP32-C5 catches each. The signals hold no real tracker identity or drone position. They are sent
from the Pi's own Bluetooth address, and other detectors nearby may react. Three more
are known only by name, which listening alone seldom hears: `test skimmer` tries one. It needs `python3-dbus` and `python3-gi`.

WindRF powers the USB port if it is off, and turns it back off after.

The service keeps detections for 30 days (`start --keep-days N`) in
`~/.local/share/windrf/fud.db`. Only matches are kept, not every device heard, and nothing
leaves the Pi. `bin/windrf-fud wipe` deletes it all. `watch` on its own saves nothing.

`--record FILE.wrf`, with `watch` or `start`, saves the raw stream, including other people's device addresses.
The service starts a new file at 1 GB or after 24 hours, and keeps the last 5 besides the current one.
`--replay FILE.wrf` runs it through the rules again.

To silence your own gear, list it in `~/.config/windrf/ignore.txt`:

    name Flipper Bob
    ssid MyHomeWiFi
    mac aa:bb:cc:dd:ee:ff

A match is a clue, not proof.

## With both

When [windrf-backpack](../backpack/README.md) runs, its detections join the sensor's: one list, one history, one
ignore list. It adds activity on 433 MHz and 2.4 GHz jamming, which the sensor cannot hear. Details show which of the two
heard a device, and how strongly. Backpack in the Menu has its readings and waterfalls.

Its verdicts are FUD's and pass unchanged, with two exceptions. FUD takes every iPhone for an AirTag, so an
AirTag only counts once the sensor has recognized it too. Without a sensor they share one row, as `AirTag?`. And a few stray deauths are left to the attack watch. Its deauth alarm still
uses FUD's simpler count, so it can go off where the sensor's does not. Raw recordings hold only what the sensor hears.

## Places

With [windrf-gps](../gps/README.md) on, a tracker counts as following you once it is still there 300 m from where it was
first heard, after 10 minutes. That works with a StickS3 alone too. Without a position, the networks around tell places apart.

Places in the Menu, or `places` in the [API](API.md), also keeps where each detection was heard, for the map and the history.
Off unless you turn it on. Never kept inside the wardrive's private places, `~/.config/windrf/private-places`.

## Trackers that change address

Trackers change address about every 15 minutes. When one goes silent and another of the same make starts at
nearly the same strength within 2 minutes, with no other candidate, they count as one. It keeps its history and
can still be caught following you. If the old address returns, they are split again.
iPhones, Macs and AirPods near their owner send the same kind of message as an AirTag. They are not listed.

## For other parts

Everything the service can do is in [API.md](API.md), and `Fud` in `api.py` is the client for it. The
terminal screen has no other way in, so a graphical one can do all it does.
`Client.alive("windrf-fud")` from `windrf/core/service.py` also means the ESP32-C5 is taken, if there is one.

| File | Holds |
|---|---|
| `classify.py`, `data/` | the rules and signatures |
| `detections.py`, `engine.py` | what is around, and what deserves an alarm |
| `attacks.py` | the record of deauth attacks |
| `hops.py` | follows a tracker when its address changes |
| `pack.py` | brings in what the backpack hears |
| `api.py`, `API.md` | what screens can ask the service |
| `service.py`, `history.py` | the background service and its database |
| `tui.py`, `cli.py` | the screen and the commands |
| `selftest.py` | the over-the-air test |

## Development

    ./run-tests fud
    windrf/fud/import_signatures.py path/to/FUD-Firmware/src/signatures.h
