# Pi Pet Dashboard

A full-screen dashboard for a Raspberry Pi with a 3.5 inch 480x320 touch screen. One half is a virtual pet you feed, play with and evolve. The other half shows live numbers from around the house.

![The dashboard with sample numbers](screenshot.png)

*Sample numbers.*

## What it shows
- **Pet:** starts as an egg and grows through three more stages. Tap Feed, Play, Clean and Sleep to look after it.
- **Clock, weather and Pi temperature.** Weather comes from [Open-Meteo](https://open-meteo.com), which is free and needs no account.
- **Solar:** live power, today's energy, battery and money saved, from [Solar Monitor](https://github.com/warrenjonathan200-beep/solar-monitor).
- **Paper trader:** two pretend-money stock accounts. Tap the bar for charts and trades. This comes from the separate paper-trader program.
- **Pi-hole:** ads blocked, percent blocked and lookups.

Solar, the paper trader and Pi-hole are each optional. If one can't be reached, the rest of the screen keeps working.

## What you need
- A Raspberry Pi (made and used on a Pi 5) with Raspberry Pi OS
- A 480x320 SPI touch screen that already works, with an ADS7846-type touch chip
- Python's Pillow and the DejaVu fonts: `sudo apt install python3-pil fonts-dejavu-core`

## Set it up
1. Open `dashboard.py` and fill in the top part: your Solar Monitor address, your town, latitude and longitude, and your electricity price.
2. Copy the program into place:

       sudo mkdir -p /opt/pi-dashboard /etc/pi-dashboard
       sudo cp *.py /opt/pi-dashboard/
       sudo cp pi-dashboard.service /etc/systemd/system/

3. In Pi-hole, make an app password and save it in `/etc/pi-dashboard/pihole-app-password`. Then lock the file: `sudo chmod 600 /etc/pi-dashboard/pihole-app-password`. The service needs this file to exist, so if you don't use Pi-hole, make an empty one.
4. Start it: `sudo systemctl daemon-reload && sudo systemctl enable --now pi-dashboard`
5. The first time, tap the crosses it shows to line up the touch screen.

To save a picture of the page without the screen, run it with `--preview picture.png`.

## Files
| File | What it does |
|---|---|
| `dashboard.py` | the page, the numbers and the screen |
| `pet.py`, `evolve.py` | the pet, touch, and the evolving scene |
| `traderview.py` | the paper trader's full-screen pages |
| `tests/` | small test programs; run them from inside that folder after installing |

## Good to know
- It was written for one house and one screen, so expect to adjust it for yours.
- Your pet is saved in `/var/lib/pi-dashboard`.

## License
[MIT](LICENSE): free to use, change and share. It comes with no warranty.
