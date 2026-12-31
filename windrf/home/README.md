# home: every part in one window

A small web server on the uConsole and a browser window that shows it. Icons on the left, the page in the middle,
a terminal at the bottom when you want one.

    bin/windrf-home                     # open the window
    bin/windrf-home --icon              # put WindRF in the menu and on the desktop
    bin/windrf-home --lan               # also let other computers on your network in
    bin/windrf-home --no-window         # only the server, until Ctrl+C

Opened again while it is open, `windrf-home` opens one more window onto the same one. It leaves a key the running
server takes once, in a file only you can write (`$XDG_RUNTIME_DIR/windrf-home/again`).

Nothing turns on by itself. Each part has its switch on the first page, and keeps running after the window closes.
Mesh asks first, because it transmits. A part that needs a radio another one holds offers to switch them over.
The theme is Amber unless you choose another in Settings.

| Page | Shows |
|---|---|
| Home | every part, its switch, and the radio it needs. Fits the uConsole's screen without scrolling |
| Detect | what `windrf-fud` hears |
| Waterfalls | 2.4 GHz, 433 and 915 MHz from the backpack. Start pauses its detection, Stop or leaving the page ends that |
| Map | you, your trips, WiGLE export, map downloads, where detections were heard, and Meshtastic nodes that share a place |
| Planes | tar1090, with the offline map, and whether the receiver hears anything. Aircraft list shows the rest of tar1090 |
| Listen | the SDR, by OpenWebRX+: tune, hear and see the radio. Sound plays where the browser is |
| Mesh | Meshtastic's own page, with the offline map. It connects to the uConsole's node by itself |
| Settings | themes. Test for RF devices, which asks every board on USB what it runs and can do, makes an ESP32-C5 the sensor, and says which FUD board goes first if there are several. Which alarms ring, and snoozing them. Listen's sample rate. Remote access |
| Help | what each part needs, what Detect's labels mean, and the keys. `?` opens it |

| | |
|---|---|
| ![Home: every part and its switch](../../docs/screenshots/home.png) | ![Settings: Test for RF devices, with made-up addresses](../../docs/screenshots/settings-boards.png) |

Keys: `?` Help, arrows move, Enter chooses, Esc goes back, Space switches the part under the cursor, Alt+1 to 9 opens a page, counting the icons shown,
Ctrl+` the terminal, Alt+Enter maximizes over the desktop's panel and title bar and back (or the button at the bottom right).

On a touch screen, such as the PocketTerm35's, buttons, rows and the status bar grow to finger size and pages scroll. The window
picks this by itself (CSS `any-pointer: coarse`), so a machine without a touch screen keeps the compact layout.

## From another computer

Settings, Remote access. It shows an address and a code of four words, such as `acid-acorn-acre-aged`. Spaces
instead of dashes, and capitals, are fine. Turning it off signs everyone out and makes a new code.

### The certificate

The connection is encrypted with a certificate the uConsole made for itself the first time remote access was turned
on (`~/.config/windrf/home-cert.pem`). No one vouches for it, so the browser warns. On the uConsole's own screen there is
no warning: it does not use the network.

WindRF uses three ports, all with this same certificate:

| Port | Page |
|---|---|
| 8471 | WindRF |
| 8481 | Mesh, Meshtastic's own page |
| 8491 | Listen, OpenWebRX+ |

Listen and Mesh run apart from WindRF so that their pages cannot use WindRF's controls. Inside the WindRF page they
show in a frame, and a frame cannot show the browser's warning. It stays blank instead. So accept the certificate
on each port once, in a tab of its own:

1. Open `https://NAME.local:8471` (Settings on the uConsole shows the exact addresses). Before accepting, open the
   certificate's details from the warning page and check that its SHA-256 fingerprint is the one Settings shows. If
   it differs, do not go on: something else is answering
2. Sign in with the code. In Settings, under Remote access, open the links for Listen and Mesh, and accept each the
   same way. The links work while each part is on, or turn the part on first
3. Back in WindRF, Listen and Mesh now show. If one is still blank, its bar has **Blank? Accept its certificate**,
   which does step 2 for that page

How long the browser remembers it:

| Browser | Asks for | Remembers |
|---|---|---|
| Firefox and those built on it | each port | until you remove it, in Settings, Privacy and Security, Certificates, View Certificates, Servers |
| Chrome, Edge and those built on Chromium | each address, all ports | for a while, then asks again |
| Safari | each address | until you remove it, in Keychain Access |

The certificate lasts ten years. Deleting `home-cert.pem` and `home-key.pem` makes a new one the next time, and every
browser asks again.

Someone with the code can do all that the window can, turning on Mesh included, except use the terminal, see
the code, or open and close remote access.

## How it is guarded

Any web page open in a browser can try to reach a server on the same machine. So:

- On this machine it listens on 127.0.0.1:8470 only. Our window gets a key that works once
- It answers only to its own names, and does things only for requests from its own page
- It passes on a fixed list of questions (`ASK` in `server.py`) to the services, and nothing else
- 10 wrong codes lead to a minute's wait

Meshtastic and OpenWebRX+ each get an address of their own: 8480 and 8490 here, 8481 and 8491 for the network. They need the
same sign-in, cannot use our own server, and cannot load anything from other sites.

## For other parts

Add a part to `all_parts()` in `parts.py`: its command needs `start` and `stop`. `uses` names radios that only one
part can have at a time. `lacks` says what is missing on this machine, in words: such a part is listed as not here, and cannot be
turned on. A page is a function in `web/app.js`, listed in `PAGES`.
