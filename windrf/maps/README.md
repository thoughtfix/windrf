# maps: maps without internet

One set of map images, for our map, tar1090 and Meshtastic.

    bin/windrf-maps list
    bin/windrf-maps size 38.1,-123,37,-121.5            # north, west, south, east
    bin/windrf-maps get 38.1,-123,37,-121.5 --zoom 14

The Map page in `windrf-home` downloads the area on the screen. A download that stops goes on where it was when you
ask for the same area again.

Maps come from [USGS Topo](https://apps.nationalmap.gov/help/HowTo.htm): United States only, no account. Its help page
says its map services have no use restrictions. Other sources are harder: the public OpenStreetMap servers are not for
bulk downloads, and Thunderforest wants its Small Business plan for them.

| Zoom | Shows |
|---|---|
| 12 | roads |
| 14 | streets |
| 16 | every path, and the deepest there is |

One download is at most 100,000 tiles.

## Where they are

PNG images in folders `zoom/x/y.png`, in `~/.portduino/default/maps/usgs-topo`. That is where the Meshtastic app looks
for maps, so it can show them too. Any other set there works here as well, and so does one in `~/.local/share/windrf/maps`.

## For other parts

`windrf/maps/tiles.py`: `tile("any/10/163/395.png")` is an image or None, and `describe()` lists the sets with the
credit line each must show. `windrf/maps/get.py`: `Download(area, zoom).start()`, then `state()`.
