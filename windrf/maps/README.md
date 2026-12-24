# maps: maps without internet

One set of map images, for our map, tar1090 and Meshtastic.

## Getting maps

Do it once, at home, with internet. After that the maps work anywhere, with no connection.

**In the window:** open Map, move and zoom until the area you want fills the screen, then **Get map**. It offers three
levels, each with its size: roads, streets, or every path. The download runs in the background, with a percentage
that stops it when pressed. Ask for the same area again and a stopped download goes on where it was.

With no map yet the page is blank, so finding your area is hard. Turn on GPS and it centres on you, or use the
command below with your area's corners. For a sense of size, Washington, DC, and around it is about 3 MB at roads
(zoom 12) and 31 MB at streets (zoom 14). Each level up is about four times bigger.

**In a terminal:** the corners are north, west, south and east, in degrees. `size` says how big it would be first.

    bin/windrf-maps list
    bin/windrf-maps size 39.1,-77.3,38.7,-76.8            # north, west, south, east
    bin/windrf-maps get 39.1,-77.3,38.7,-76.8 --zoom 14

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
