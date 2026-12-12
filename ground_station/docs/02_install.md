# 2. Installing on each laptop

Works on Windows 10/11 and Ubuntu 22.04/24.04. Do this at home, **online**; nothing
downloads at the venue.

## Quick way: one command per laptop

Install Python (and on Windows tick "Add to PATH"), get the code, then run the setup script
with the laptop's role. It does sections 2-4 and 6 below by itself (packages, PyTorch with
CUDA if there is an NVIDIA GPU, models, map tiles, start at login, firewall) and finishes
with the full self-check:

```
git clone -b ground-station https://github.com/rishabkjha/ISDC-27.git
cd ISDC-27/ground_station
./setup.sh front          # Ubuntu   (pilot / mission / front / down)
setup.bat front           # Windows  (right-click > Run as administrator for the firewall)
```

It is safe to run again. Then edit `config.json` (section 5) and copy it to all four laptops.

**Checks are automatic from then on:** every time a laptop starts its role (by hand or at
login), the self-check for that role runs first: packages, GPU (and FP16/FP32), camera +
capture buffering, telemetry radio, models, map tiles, and whether the Ethernet IP matches the
role. The result is printed, saved to `flight_data/logs/check_<role>.txt`, and shown on the
screens: a laptop pill or camera status reads `CHECK!n` if something failed (hover for
details). Problems never stop the start-up. `python gs.py check` still runs the full check
by hand, including whether the other three laptops answer.

The sections below are the same steps by hand.

## 1. Python and ffmpeg

* Windows: install Python 3.11 or 3.12 from python.org (tick "Add to PATH"), and
  `winget install ffmpeg` (only needed for the post-flight tool).
* Ubuntu: `sudo apt install python3-venv python3-pip ffmpeg`

## 2. Get the code and the packages

```
git clone -b ground-station https://github.com/rishabkjha/ISDC-27.git
cd ISDC-27/ground_station
python -m venv .venv
# Windows:  .venv\Scripts\activate        Ubuntu:  source .venv/bin/activate
```

PILOT and MISSION laptops:

```
pip install numpy opencv-python psutil pymavlink pyserial pandas mss
```

FRONT and DOWN laptops: first PyTorch (pick the CUDA build on pytorch.org for an NVIDIA GPU;
on a laptop without one, plain `pip install torch torchvision` is fine), then:

```
pip install -r requirements.txt
```

## 3. Models (DOWN laptop, optional on FRONT) — once, online

```
python tools/download_models.py           # object names (YOLO-World) for the classes in config.json
python tools/download_models.py --depth   # FRONT only, if it has an NVIDIA GPU: depth-based obstacle warning
```

This bakes the class list (hammer, screwdriver, pliers, cone, tripod, flag, box...) into
`models/objects_isdc.pt`. If you edit `objects.classes` later, the model is rebuilt
automatically at the next start (works offline once this tool has run).

## 4. Offline map (PILOT and MISSION) — once, online

```
python tools/prefetch_tiles.py --preset thapar    # practice field, Thapar Institute, Patiala
python tools/prefetch_tiles.py --preset dsu       # ISDC venue, DSU Devarakaggalahalli campus, Bengaluru
```

The `dsu` preset is centred on the DSU Harohalli main campus (12.659540 N, 77.450765 E,
postcode 562112, as in the rulebook). If the flying field turns out to be elsewhere, pass
`--lat/--lon` of the field instead. ~1-2 km radius at zoom 14-19 is a few thousand tiles. Copy the `tiles/` folder to both
laptops if you downloaded it on another computer.

## 5. Config

Edit `config.json` once and copy it to all four laptops:

* `nodes`: the four IPs (see section 1)
* `telemetry.device`: `auto` finds the USB radio; or `COM5` / `/dev/ttyUSB0`; `baud` must
  match the radio (SiK default 57600)
* `cameras.front.device` / `cameras.down.device`: capture card number (0 if it is the only
  camera; laptops with a built-in webcam usually need 1). `python gs.py check` tells you
  if it can read frames.

## 6. Self-check and autostart

```
python gs.py check
```

Then make it start at login:

* Windows: right-click `autostart\windows\install_autostart.bat` > Run as administrator, with the role:
  `install_autostart.bat pilot`
* Ubuntu: `./autostart/linux/install_autostart.sh pilot`. Choose **Ubuntu on Xorg** at the
  login screen on the MISSION laptop (the screenshot button cannot capture a Wayland desktop).

After a reboot each laptop comes up by itself: PILOT and MISSION open their screen in the
browser (press F11 for full screen), FRONT and DOWN open the full-screen video window.
