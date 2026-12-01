# NYC Subway LED Sign

A DIY wall-mounted LED sign for a Raspberry Pi that shows **live NYC subway arrivals** from the MTA's real-time feeds, plus weather, a clock, prayer times, live sports scores, a surf report and a set of pixel-art animations. It's one Python file that runs on two 64×32 HUB75 LED panels.

![Train arrivals](docs/img/trains.png)

| Weather | Clock | Live scores |
|---|---|---|
| ![Weather](docs/img/weather.png) | ![Clock](docs/img/clock.png) | ![Scores](docs/img/scores.png) |

## Features

- **Subway countdowns** for any NYC station and direction, from the free MTA GTFS-realtime feeds (no API key). Route bullets use the official line colors.
- **Weather** from Open-Meteo: current temperature, high/low and when rain is coming.
- **Prayer times** from AlAdhan, with an optional chime and a "10 minutes left" alert.
- **Live scores** from ESPN for teams you pick (NFL, NBA, college football and basketball, and major soccer leagues), with spoken play calls and a Sunday recap.
- **Surf report**: a 7-day forecast for any beach, with a rating scale like Surfline's, built from Open-Meteo marine data.
- **Holidays, word / history / quote of the day**, and 80 pixel-art cat animations.
- **Spoken announcements** through a USB speaker, using Piper offline text-to-speech.
- **Runs as an appliance:** systemd auto-start, night dimming, and a Wi-Fi watchdog that reconnects on its own.
- **A preview kit** that renders every screen to PNG/GIF on a normal computer, so you can work on it without a Pi.

See [docs/FEATURES.md](docs/FEATURES.md) for the full screen rotation and schedule.

## Hardware (about $120)

- Raspberry Pi 3 or 4 with Wi-Fi
- [Adafruit RGB Matrix Bonnet](https://www.adafruit.com/product/3211)
- 2× 64×32 HUB75 RGB LED panels (P5 panels, 320×160 mm). Waveshare panels need `PANEL_TYPE = "FM6127"`.
- 5V 10A power supply with a barrel jack. The bonnet powers the Pi too.
- microSD card
- Optional: a USB speaker for sounds and voice

**Wiring:** put the bonnet on the Pi's header. Run the ribbon from the bonnet to panel 1's input, then from panel 1's output to panel 2's input, with the panels side by side. Connect the panel power leads to the bonnet's + and − terminals.

## Install

1. Flash **Raspberry Pi OS Lite (64-bit, Bookworm)** with Raspberry Pi Imager. Set a hostname, user, Wi-Fi and SSH in the Imager settings.
2. SSH in and install the LED driver:
   ```bash
   sudo apt install -y python3-venv git
   python3 -m venv ~/env --system-site-packages && source ~/env/bin/activate
   pip install adafruit-python-shell
   wget https://github.com/adafruit/Raspberry-Pi-Installer-Scripts/raw/main/rgb-matrix.py
   sudo -E env PATH=$PATH python3 rgb-matrix.py   # choose: Bonnet, Convenience
   ```
3. Get the code:
   ```bash
   git clone https://github.com/arifjamaluddin/nyc-subway-led-sign.git ~/sign
   cd ~/sign && pip install -r requirements.txt
   cp dev/fonts/*.bdf .
   ```
4. Edit the settings block at the top of `sign.py`:
   - `STOPS`: your stations, as `(feed suffix, stop ID, label)`. Stop IDs end in `N` (uptown) or `S` (downtown). You can find them in the [MTA's static GTFS stops.txt](https://new.mta.info/developers).
   - `WEATHER_LAT, WEATHER_LON`: your location, which prayer times use too.
   - `MY_TEAMS`, `SPOTS` / `SURF_REPORT`, and the schedules. Turn off anything you don't want.
5. Run the light test, then run it for real:
   ```bash
   sudo ~/env/bin/python3 sign.py --test
   sudo ~/env/bin/python3 sign.py
   ```

### Start on boot

```ini
# /etc/systemd/system/sign.service
[Unit]
Description=NYC subway LED sign
After=network-online.target
Wants=network-online.target
[Service]
WorkingDirectory=/home/<you>/sign
ExecStart=/home/<you>/env/bin/python3 /home/<you>/sign/sign.py
Restart=always
User=root
[Install]
WantedBy=multi-user.target
```
Then run `sudo systemctl enable --now sign`.

### Sound (optional)

Install [Piper](https://github.com/rhasspy/piper) and put a voice model in `voices/`, then set `PIPER` and `VOICE_MODEL`. To make a USB speaker the default output, use `/etc/asound.conf`. The Pi's analog jack can't be used, because the LED bonnet takes it over. Set `SOUND = False` to turn sound off completely.

## Demo flags

| Flag | Shows |
|---|---|
| `--test` | Every screen with sample data, no internet needed |
| `--clock`, `--daily`, `--surf`, `--holidays`, `--alert` | One feature on a loop |
| `--cats`, `--milo`, `--food` | The cat animations |
| `--recap` | Sunday sports recap |
| `--sounds` | Plays every sound once, then exits |

## Developing without a Pi

`dev/` has a fake `rgbmatrix` module and a renderer that draws the LED dots to PNG and GIF. See [dev/README.md](dev/README.md).

## Data sources

All free, no keys needed: MTA GTFS-realtime, Open-Meteo (forecast, marine, air quality), AlAdhan, ESPN's public scoreboards, Merriam-Webster's word of the day, Wikipedia's On This Day, and ZenQuotes. The code has built-in fallbacks for when a source is down.

## Troubleshooting

- **Text split or swapped between the panels:** check the ribbon order, or set `FLIP = True`.
- **Flicker:** raise `GPIO_SLOWDOWN`.
- **Wrong colors:** change `PANEL_TYPE`.
- **"Connecting..." or "No trains":** check the Wi-Fi. Set `WATCHDOG_WIFI` to your connection's name (`nmcli connection show`) so the watchdog can reconnect.
- **A small red dot in the corner:** the train data is more than 3 minutes old.

## Roadmap

- `surf-board-future/`: a second 128×64 surf-forecast board, plus an ESP32-driven printed map that lights up each surf spot by its rating.

## License

MIT
