# Field test

What can only be tested out of the house, in one trip. A walk covers most of it; the last part needs a car. Tick as
you go, and note the time of anything odd, so it can be matched with the logs afterwards.

## Before leaving (5 minutes)

- [ ] Charge the uConsole. Battery: ____ %
- [ ] StickS3 plugged in. LoRa and GPS antennas on
- [ ] Turn on GPS, Detect, Backpack and Mesh. Wait for a position: `bin/windrf-gps status`
- [ ] `bin/windrf-wardrive home` done once, so your home is a private place (see the README's private files)
- [ ] `bin/windrf-wardrive start`. It should say "in a private place, nothing is logged"
- [ ] A second Meshtastic node with a position, to compare with the map
- [ ] Your own gadgets in `~/.config/windrf/ignore.txt`, to check they stay quiet
- [ ] Optional: a tracker you are allowed to carry, for following. Ask its owner first

## Leaving home

- [ ] Wardrive starts logging once you leave the private area. Where: ____
- [ ] Coming back in, it stops again
- [ ] Map: the track starts outside the private area, not at your door
- [ ] Your own networks never show in the trip, even near home
- [ ] Networks that are only provider or vendor names do show, once outside

## Walking (30 minutes or more)

GPS
- [ ] Position steady. Accuracy in the open: ____ m
- [ ] Satellites used, under trees and between buildings: ____

Detect
- [ ] Your ignored gadgets raise no alarm
- [ ] A carried tracker shows FOLLOWING YOU after 10 minutes and 300 m. Time: ____
- [ ] A tracker that changes its address stays one entry: "followed through N address changes"
- [ ] Map, Detections shown: rings where things were heard, a red trail for a follower
- [ ] One or two real cameras: the map puts them in the right place
- [ ] Range: how far a known device is still heard: ____ m
- [ ] Nothing gets a place inside the private area, coming home

Mesh
- [ ] The second node shows on the map within 2 minutes of its position broadcast. Compare with its own place
- [ ] Move it. The map follows within a minute or two
- [ ] A message from it arrives while walking, and a reply from the uConsole arrives there
- [ ] Other nodes appear on the map as you go

The window
- [ ] Readable in daylight on the uConsole screen. Which theme: ____
- [ ] Alarms are noticeable while walking. What would make them better: ____

## Driving (if possible)

- [ ] Wardrive at speed: networks keep coming. Count after 10 minutes: ____
- [ ] The track follows the road
- [ ] The same road with a Scout Cap Cardputer as the backpack and no ESP32-C5: count, and whether 5 GHz networks sit in the right place: ____
- [ ] Trackers in other cars, at lights, do not count as following (it takes time and distance)
- [ ] A tracker in your own car does count as following

## After

- [ ] `bin/windrf-wardrive stop`, then Export. The WiGLE file opens and holds no home networks
- [ ] Battery used: ____ % in ____ minutes
- [ ] `bin/windrf-fud log --hours 3` looks right
- [ ] Mesh off, unless it should keep transmitting
