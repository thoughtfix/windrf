# sdr: listen to the radio

Turns on the SDR and [OpenWebRX+](https://luarvique.github.io/ppa/). Its page is Listen in `windrf-home`. The sound plays
where the browser is, on the uConsole or at your desk.

    bin/windrf-sdr start
    bin/windrf-sdr status
    bin/windrf-sdr stop                 # and the SDR's power, if this turned it on

- It only listens. What you may listen to, and tell others about, depends on where you are
- It covers about 24 MHz to 1.7 GHz, 2.4 MHz at a time. Everyone watching shares that piece
- Only one program can use the SDR at a time, so this and [planes](../planes/README.md) take turns
- It starts with bands for the US, from `settings.json` here. Settings you made yourself are never replaced
- To change settings in its page, make a user first: `sudo -u openwebrx openwebrx admin adduser NAME`

## Install

It is not in Debian. This takes it from its author's repository, trusted for these packages only, and never at boot:

    curl -s https://luarvique.github.io/ppa/openwebrx-plus.gpg | sudo gpg --dearmor -o /usr/share/keyrings/openwebrx-plus.gpg
    echo "deb [arch=arm64 signed-by=/usr/share/keyrings/openwebrx-plus.gpg] https://luarvique.github.io/ppa/trixie ./" | sudo tee /etc/apt/sources.list.d/openwebrx-plus.list
    sudo install -m 644 windrf/sdr/apt-preferences /etc/apt/preferences.d/openwebrx-plus
    sudo install -Dm 644 windrf/sdr/openwebrx.service.d.conf /etc/systemd/system/openwebrx.service.d/windrf.conf
    sudo install -Dm 644 windrf/sdr/openwebrx.conf /etc/openwebrx/openwebrx.conf.d/windrf.conf
    sudo systemctl mask openwebrx
    sudo apt update && sudo apt install --no-install-recommends openwebrx nmux lame
    sudo systemctl unmask openwebrx && sudo systemctl disable openwebrx

Without those files it would listen to the whole network without a password, fetch lists from the internet, and could
start a Wi-Fi hotspot.

To remove it: `sudo apt purge openwebrx`, and delete the five files named above.

**Bookmarks from SDR++.** `bin/windrf-sdr import ~/.config/sdrpp/frequency_manager_config.json` adds its bookmarks to
OpenWebRX+, and a band for any group of them that no band shows. Those below 24 MHz are left out: this SDR cannot tune them.
Run it again after adding more: nothing is added twice.

## Sample rate

Listen asks the SDR for 1 MS/s unless you choose more: Settings, Listen, in the window, or

    bin/windrf-sdr rate           # what it is, and the choices
    bin/windrf-sdr rate 2.4       # 1, 1.2, 1.6, 2.048 or 2.4 MS/s

More shows more of a band at once, and works USB harder. On the uConsole every USB device shares one controller
(`dwc2`), so the window asks before more than 1. [rate.py](rate.py) writes the rate into every OpenWebRX+ profile when Listen starts. A profile whose
start frequency would fall out of the narrower view is centred on it, and its own centre, kept in
`~/.config/windrf/sdr-centers.json`, comes back when the view is wide enough. Planes keeps its own rate.

Do not watch a moving waterfall over VNC on a uConsole CM5. Fast tuning in OpenWebRX+ or SDR++ Brown while a VNC client
was connected hard-froze it every time, and never with VNC closed. Use WindRF's remote access (`windrf-home --lan`)
to listen from another computer instead.

The waterfall is kept to 5 lines a second (OpenWebRX+'s `fft_fps`, 9 by default), or fewer if you set fewer.
