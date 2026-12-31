# backpack: a FUD board on USB

An M5StickS3 or Cardputer ADV that runs [FUD-Firmware](https://github.com/thoughtfix/FUD-Firmware) with its PC link.
It works alone in a pocket. On USB it is all `windrf-fud` needs to find things. With an RF pack (CC1101 and nRF24) on it, it adds
sub-GHz, a check for 2.4 GHz jamming, and waterfalls. WindRF only listens to it, except during a wardrive.

**Wardriving makes it transmit.** With no ESP32-C5, [wardrive](../wardrive/README.md) puts the board in FUD's companion mode (0.80b or
later), and asks first. It then sends Wi-Fi probe requests on 2.4 GHz, and on 5 GHz if it has a Scout Cap, until the trip ends. Its
screen shows a red TX, and `status` says so. Detections and waterfalls go on meanwhile. A GPS on the board, such as the Scout Cap's, says where.

    bin/windrf-backpack use             # every board on USB: what it runs and can do, in its own words
    bin/windrf-backpack start           # read it in the background

From then on `windrf-fud` shows its detections, next to the ESP32-C5's if there is one, and has its waterfalls in the Menu.
On its own:

    bin/windrf-backpack status
    bin/windrf-backpack watch           # detections as they come
    bin/windrf-backpack waterfall 433   # or 24, 915
    bin/windrf-backpack stop

**Any FUD board will do.** Plug one in, and the service asks it what it is: "M5StickS3 with RF pack", or "Cardputer ADV with
Scout Cap". Swap it for another, and that one is used. A board that runs something else is asked up to three times each time it is plugged in,
then left alone. The sensor is never asked.

**With several FUD boards at once** it uses one. `bin/windrf-backpack use ADDRESS`, or Test for RF devices in Settings, says which goes
first whenever it is plugged in.

**A waterfall pauses the board's detection**, not the sensor's. It ends by itself 3 seconds after the last screen that
showed it closes or crashes. If someone holding the board opens one of its own toys, theirs goes first.

**Unplugging is fine.** The board goes back to working alone, and the service waits for it. On the AIO v2 board it
has the same USB power as the ESP32-C5. This part only switches that on, and off again after, when no ESP32-C5 is set up.

To flash the board, run `stop` first: the service holds its port. `bin/windrf-flash fud MAC` downloads FUD-Firmware's
latest release and writes its app to that board only (`--new` writes the whole image, for a board new to FUD). Underneath,
`flash-fud.sh MAC FILE` refuses any board that does not answer as the build's chip (`CHIP`, ESP32-S3 for today's releases) with that MAC. `flash-fud.sh MAC --backup FILE` saves its
whole flash first.

## For other parts

[API.md](API.md) is the contract, and `Backpack` in `api.py` the client.

| File | Holds |
|---|---|
| `link.py` | the serial link and which board to use |
| `service.py` | the background service |
| `api.py`, `API.md` | what others can ask it |
| `cli.py` | the commands |

    ./run-tests backpack
