# 2. Installing on each laptop

Works on Windows 10/11 and Ubuntu 22.04/24.04. Do this at home, **online**; nothing
downloads at the venue.

## 1. Python and ffmpeg

* Windows: install Python 3.11 or 3.12 from python.org (tick "Add to PATH"), and
  `winget install ffmpeg` (only needed for the post-flight tool).
* Ubuntu: `sudo apt install python3-venv python3-pip ffmpeg`

## 2. Get the code and the packages

```
git clone https://github.com/rishabkjha/isdc-ground-station.git
cd isdc-ground-station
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

The `dsu` preset looks the campus up by name and prints an OpenStreetMap link to the centre
point. Open it and check that it is the right campus (DSU has several). If not, pass
`--lat/--lon` of the flying field instead. ~1-2 km radius at zoom 14-19 is a few thousand tiles. Copy the `tiles/` folder to both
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
