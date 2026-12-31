# To do

What is left, most urgent first within each part. [architecture.md](architecture.md) says what exists.
Mark finished items `- [x] *DONE*` and leave them here for a while, and move what is learned into the part's own README.

## Now: finish the ESP32-C5 sensor

- [ ] Battery cost: uConsole unplugged, with the sensor on and off
- [ ] Decide on 5 GHz. On covers the Pi's own link if it is there, but leaves less time per channel
- [ ] Weak signals: every over-the-air test so far was from close by
- [ ] Try firmware 0.5 on the Waveshare board, or drop support for it

Done: a 16 hour run without a restart or a lost record, Wi-Fi and Bluetooth reception, buffering, the guarded channel, and detection proven over the air,
including evil twin, Pwnagotchi, Wi-Fi drone ID and single deauth frames. A full deauth attack has only
been tested with made-up frames.

## Offline maps, shared by everything

Done: one set for our map, tar1090 and Meshtastic, and downloads of the area on the screen from USGS. See [maps](windrf/maps/README.md).

- [ ] Maps outside the United States. Protomaps extracts are the first thing to look at: any area from one file, sharp at
      every zoom, free to copy with OpenStreetMap's credit line. They are vectors, so each map needs a drawing library, and
      the Meshtastic app would need images made from them
- [ ] Delete and update a set
- [ ] Terrain heights, for what the antenna can see and for LoRa range

## GPS and location

- [x] *DONE* One source of position for every part, through `gpsd`. Done, `meshtasticd` included
- [x] *DONE* Give detections a position, so a tracker that follows you shows on the map. Off unless asked for:
      this is a record of where you have been
- [ ] A button in Settings that sets the Pi's clock from GPS, for when there is no network. Never automatic
- [ ] An M5Stack Grove GPS on the StickS3 or Cardputer, as the position for gpsd and so for Meshtastic and every part.
      Needs FUD-Firmware to send its position over the PC link (a new line; `G` is taken by 433 MHz), and WindRF to
      hand it to gpsd as an NMEA device

## Wardriving

Done, but only tested with made-up trips: logging, the map, WiGLE files, private places, deleting. See [wardrive](windrf/wardrive/README.md).

- [ ] A real drive, and a test upload to WiGLE

## Planes

Done: start, stop, and tar1090 in the window with the offline map. See [planes](windrf/planes/README.md).

- [ ] Aircraft type, registration and photo, stored for offline use. Check the photos' licenses
- [ ] Alerts: emergency codes, low or circling aircraft, ones you choose

## Sharing the radios

- [x] *DONE* Listen at 1 MS/s unless the user chooses more, with a warning: less load on the uConsole's one USB controller
- [x] *DONE* Hard freezes found: a moving waterfall watched over VNC (wayvnc) hard-freezes the uConsole CM5, in OpenWebRX+
      and SDR++ Brown alike, on the AIO SDR and a USB one. Without VNC, fast tuning holds; so do 6,000 retunes at
      38 a second with no window. Not power, heat, USB, audio or the keyboard. Reporting it to wayvnc or Raspberry Pi
      is still to do, and whether the two build freezes also had VNC connected

- [ ] Live screens (motion, waterfalls, toys) may pause detection while open. It must come back by itself, after a crash too
- [ ] `windrf-power`: rails on and off, replacing the `aiov2_ctl` automation. Note
      that `aiov2_ctl LORA on` starts `meshtasticd`, which transmits

## LoRa and Meshtastic

Done: start, stop, messages on the air, and Meshtastic's page in the window. See [mesh](windrf/mesh/README.md).

- [ ] Nodes on our own map: done, from meshtasticd's node list once a minute. Next: their trails, and which can be heard directly
- [ ] MeshCore, as a choice next to Meshtastic on the same radio
- [ ] LoRa watch: what is on the air around 915 MHz, listening only

## Emergency radio and listening

Done: listening in the window, with OpenWebRX+. See [sdr](windrf/sdr/README.md).

- [ ] Short wave below 24 MHz, if this SDR can do it
- [ ] Aircraft text messages, pagers and weather balloons: OpenWebRX+ can decode them with more packages
- [ ] Weather radio and its alerts, with the SDR: watch NOAA weather radio for alert tones and show them
- [ ] Name sub-GHz devices with `rtl_433` on the SDR (tire sensors, weather stations, key fobs, doorbells). It shares
      the SDR with Planes and Listen. Also which remote or sensor the backpack heard, not only that something sent
- [ ] Airband, then police and fire where they are not encrypted
- [ ] Look again at existing programs before writing any
- [ ] Tidy up the SDR bookmarks
- [ ] On hold: our own SDR client

## Expansion box: M5StickS3 or Cardputer ADV with CC1101 and nRF24

Runs FUD-Firmware. Alone it is a pocket detector. Plugged into the uConsole it is a [backpack](windrf/backpack/README.md).
Done: the link, `windrf-fud` with nothing else, its detections next to the sensor's, 433 MHz activity, the 2.4 GHz jamming alarm, three waterfalls.

- [ ] Let it guard a 2.4 GHz channel, with its Wi-Fi or its nRF24, so the ESP32-C5 can sweep or cover 5 GHz. Needs a new command in FUD-Firmware
- [ ] With a C5 or S3 sensor connected, take only 433 MHz and jamming from the backpack. Use its Wi-Fi and Bluetooth
  when there is no other sensor
- [ ] esp32-c5-companion on the uConsole's XIAO ESP32-C5: a run of a day, and how many disconnect frames it hears next to
  what Wingman heard. Done: `windrf-radio-test c5`, `windrf-fud test` (10 of 10), and short runs
- [ ] The change in `companion/raw-observations.patch` offered to esp32-c5-companion. Once a release has it, flash releases and drop
  `companion/prebuilt/`
- [ ] Network and Bluetooth device lists over the PC link, so Networks, Bluetooth and wardriving work with only a FUD board. A change in FUD-Firmware
- [ ] A 915 MHz reading over the PC link, as 433 MHz has. Today 915 MHz is only a waterfall
- [ ] Tune the CC1101 over the PC link (about 300 to 928 MHz, not only 433 and 915)
- [ ] Sub-GHz tools like a Flipper Zero's, without RFID or NFC: frequency analyzer, capture, decode, saved signals.
      Listening parts can use the CC1101 through FUD and the SDR. Replaying transmits, which FUD-Firmware never does,
      so that needs other firmware on the board, off until the user turns it on and asks first
- [ ] Jamming and floods have only been tested with made-up messages, not over the air
- [ ] 915 MHz waterfall on the Cardputer: a test signal did not show clearly

## Detector

- [ ] Hopping trackers: try it on a walk and a drive. It is only tested sitting still
- [ ] Ignoring a tracker should hold after it changes address
- [ ] Motion sensing from Wi-Fi channel readings (CSI), as a live screen. Detection may pause while it is open.
  Measure first how many usable readings listening alone gives. Model to start from: ESP32Marauder's, see [credits](credits.md)
- [ ] Turn old raw logs into something small and useful

- [ ] Keep Menu changes, such as 5 GHz, after a restart
- [ ] Bring rules and signatures up to date when FUD changes
- [ ] Alerts you notice with the screen off: sound, desktop notification

## The window

Done: [windrf-home](windrf/home/README.md), here and from another computer.

- [ ] Switches to leave out parts and features a user does not want. Off means not shown, not only not running
- [x] *DONE* Mute, snooze, and filters for the alarms: Snooze on the alarm bar; Settings, Alarms, for kinds, longer snoozes and off
- [ ] Detections on the map: done for the last day. Next: pick a time span, and open one from the Detect page
- [ ] Meshtastic's page ignores our themes, and is tight on this screen
- [x] *DONE* A touch layout, chosen by itself on a touch screen: tested on the PocketTerm35, the uConsole unchanged

## Before it goes public

- [ ] For a newcomer: fitting the XIAO ESP32-C5 on the AIO's internal USB port (cable, place, a 5 GHz antenna), setting
      Meshtastic's region, name and channel, and updating from one release to the next
- [ ] The full suite installed for real on a freshly formatted uConsole whose AIO v2 works with `aiov2_ctl`
- [ ] Install steps for a fresh uConsole, tried on one. See Installing
- [x] *DONE* Screenshots, real ones with names, addresses and position replaced
- [ ] Check every license, map data and photos included
- [ ] Decide when to push

## More hardware

- [ ] Heltec V4 with Meshtastic and GPS, over USB: Mesh without the AIO v2 board, and its GPS for gpsd
- [ ] Investigate SquachWatch-CYD as a USB data source for WindRF
- [ ] Download the wardriving data an M5StickS3 or Cardputer ADV keeps from FUD-Firmware's own wardriving, into WindRF's
      trips and WiGLE export. Needs a FUD link command for it
- [ ] CYD companions: what a small screen on USB could show or add

## Installing

- [x] *DONE* `install.sh` with setups (basic, uconsole, extras), `add`, `remove` and `status`, recording what each part changed
- [x] *DONE* `bin/windrf-flash`: FUD-Firmware from its releases, the C5 sensor from `prebuilt/`
- [ ] Try `install.sh` on a fresh Raspberry Pi OS, both setups, then `remove` everything and check nothing is left.
      Done on a fresh Pi 5 for basic, planes and sdr: nothing left. Still to do: uconsole on a fresh uConsole, and mesh
- [ ] The installer looks at the hardware first and proposes only the parts it can use, for the user to confirm
- [ ] Detect, and the sensor, pick the board by themselves when only one FUD board or ESP32-C5 is on USB

## The Pi's own radios, as a choice

- [ ] Bluetooth detection with the Pi's own Bluetooth, for a Pi with no boards. Off unless the user turns it on.
      Scanning can share the radio with headphones and keyboards, but the Pi's chip shares one antenna between
      Wi-Fi and Bluetooth, so audio may stutter while it scans. Say so where it is turned on
- [ ] Wi-Fi detection with the Pi's own Wi-Fi. The Pi's chip has no monitor mode without patched firmware (nexmon),
      and monitor mode drops the Pi off its network. Only as a conscious choice, with that said on screen
