# Running TeamMARS on Ubuntu, Windows 11 and macOS

The crew laptops can be any mix of **Ubuntu**,
**Windows 11** and **macOS** on one wired LAN. This page covers how that works, how to set up each
laptop, what to do every day, and what to change when a feature is added.

---

## 1. How it works

```
                      teammars.toml            what each app is: command, ports, hardware it needs
                            │
   teammars (CLI) ──────────┼──────── web launcher (http://localhost:8000, the TeamMARS icon)
                            │
                    teammars_platform/         HOW this OS does things
             ┌──────────────┼──────────────┐
          _linux.py     _windows.py     _macos.py
       V4L2, ttyUSB,   DirectShow/MSMF, AVFoundation,
       ufw, .desktop   COMx, netsh,     cu.usbserial,
                       Start menu       LaunchAgent, .app
                            │
      apps (unchanged code paths): Ground Station · Vision · Telemetry
```

| Piece | Where | What it is |
|---|---|---|
| Manifest | `teammars.toml` | Each app: `run` command, `tcp`/`udp` ports, `needs` (camera, serial, display), `health` page |
| Platform layer | `teammars_platform/` | One interface (cameras, radio, folders, IPs, processes, firewall, autostart, shortcuts) with a Linux, Windows and macOS backend |
| Command | `teammars` / `teammars.cmd` / `teammars.py` | Same commands on every OS (Python 3.11+, standard library only) |
| Launcher | `teammars_launcher.py` | Web page at http://localhost:8000: start/stop apps, logs, laptop check |
| Installers | `install.sh` (macOS; on Ubuntu it runs `install_apps.sh`), `install.ps1` (Windows) | One command per laptop |
| Telemetry builds | `.github/workflows/telemetry-desktop.yml` | Our QGroundControl fork as a Windows installer and a macOS DMG |
| Checks | `tests/`, `.github/workflows/ci.yml` | Run on Ubuntu, Windows and macOS for every push and pull request |

---

## 2. Before you start (every laptop)

- Online, at home, once.
- A wired Ethernet port (USB-Ethernet adapter is fine) on the crew switch.
- Admin rights once (firewall).
- Hardware for that laptop plugged in: 433 MHz radio, capture cards.

---|---|
| Pilot | 192.168.50.1 |
| Mission | 192.168.50.2 |
| Front camera | 192.168.50.3 |
| Down camera | 192.168.50.4 |

Mask 255.255.255.0, no gateway needed.

---

## 3. Setup per OS

### Ubuntu 24.04

Nothing changes for Ubuntu: the existing installer and dock icons stay the way in.

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install_apps.sh -o ~/install_apps.sh
bash ~/install_apps.sh ~/ISDC-27
```

Then use the **Telemetry**, **Ground Station** and **Vision (YOLO)** dock icons. `./teammars …` also works in `~/ISDC-27`.

### Windows 11

PowerShell, **not** as admin (it asks once for the firewall):

```powershell
irm https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.ps1 | iex
```

It installs git and uv if missing, clones to `%USERPROFILE%\ISDC-27`, sets up the Ground Station and Vision,
installs Telemetry from the newest `telemetry-v*` release, and adds a **TeamMARS** Start-menu
icon (opens the launcher).

Windows specifics:
- Radio = a **COM port** (Device Manager → Ports). CH340 radios need the WCH driver; FTDI/CP210x usually
  install themselves.
- Camera access: Settings → Privacy & security → Camera → allow desktop apps.
- Telemetry is unsigned: SmartScreen → **More info → Run anyway**.

### macOS (Apple Silicon or Intel)

Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.sh | bash
```

It installs uv if missing (git comes with the Xcode command-line tools: `xcode-select --install`),
clones to `~/ISDC-27`, sets up the apps, installs Telemetry into `~/Applications`, and adds a
**TeamMARS** app.

macOS specifics:
- Radio = `/dev/cu.usbserial-…` (or `cu.SLAB_USBtoUART`); some CH340 adapters need the maker's driver.
- First start asks for **Camera** and **Local Network** access: allow both
  (System Settings → Privacy & Security).
- Telemetry is unsigned: right-click the app → **Open** → **Open** (first time only).
- The firewall can't be opened from a script: allow incoming connections when macOS asks.

---

## 4. Starting the apps

| App | Plug in | Start | Check it shows |
|---|---|---|---|
| **Ground Station** | nothing of its own: it listens to the MAVLink Telemetry forwards on this laptop (or opens the radio itself) | launcher → Ground Station, or `teammars run ground_station` | the live map at :8080 |
| **Vision (YOLO)** | cameras / capture cards (cameras only: no radio, no map) | launcher → Vision, or `teammars run vision` | camera picker at :8090 |
| **Telemetry** | 433 MHz radio | launcher → Telemetry, or `teammars run telemetry` | Telemetry (QGC) window |

A radio can only be opened by one program at a time: Telemetry owns it and forwards MAVLink to the Ground Station on the same laptop.
One host laptop runs all three apps; the other laptops only open the browser pages (`:8080` map, `:8090` cameras).

On every laptop, run once after setup:

```bash
teammars check        # Windows: teammars.cmd check   (in the ISDC-27 folder)
teammars firewall     # lets the other laptops reach this one (asks for admin)
```

---

## 5. Everyday commands (identical on all three OSes)

| Command | What it does |
|---|---|
| `teammars launcher` | Web menu at http://localhost:8000 (what the icon opens) |
| `teammars list` | Apps in `teammars.toml` and whether they run |
| `teammars run <app>` / `teammars stop <app>` / `teammars stop all` | Start / stop |
| `teammars status` | What runs and whether it answers |
| `teammars check` | OS, cameras, radio, IPs, ports, installed apps |
| `teammars install all` | Reinstall the Python environment |
| `teammars paths` | Where logs and pid files go on this OS |

Update a laptop: run its installer command again (Ubuntu: `bash ~/ISDC-27/install_apps.sh ~/ISDC-27`).
It pulls `main` and keeps settings, maps and recorded flights (on Ubuntu, Vision's old `tiles/` move to `ground_station/tiles/`; `vision/flights/` stays untouched). A laptop set up from the old `xplat` branch
moves to `main` the same way: use the commands in §3, without any `TEAMMARS_REPO` / `TEAMMARS_BRANCH` setting.

---

## 6. When there is a feature update

Most updates need **nothing** extra. Find your case:

| The change | What else to do |
|---|---|
| A feature inside an app (screens, detection, buttons, fixes) | Nothing. Same code on every OS. |
| A new **Python package** for an app | Add it to that project's `requirements.txt` (and `setup.sh` if Ubuntu installs it there). |
| A new **app** | One `[apps.<name>]` entry in `teammars.toml`: `title`, `project`, `run`, `tcp`/`udp`, `needs`, `health`, `open`. Launcher, `teammars run`, firewall and checks pick it up. If the command differs per OS: `run.linux`, `run.windows`, `run.macos`. |
| A new **port** | Add it to that app's `tcp`/`udp` in `teammars.toml`, then `teammars firewall` on each laptop. |
| Something new from the **OS** (a new device type, a system setting) | One function in `teammars_platform/__init__.py` plus one in each of `_linux.py`, `_windows.py`, `_macos.py`; call that function from the app. |
| A change in **Telemetry** (`telemetry/qgc/`) | Nothing: the Windows installer and macOS DMG rebuild automatically. To ship them: tag `telemetry-vX.Y` (see §7). |
| A change to the **Ubuntu installer** (`install_apps.sh`, `setup.sh`) | Check whether `install.ps1` / `install.sh` (macOS) need the same step. |

**Rules that keep it working everywhere** (also in [CONTRIBUTING.md](../CONTRIBUTING.md)):

1. App code asks the OS **only through `teammars_platform`**: `tp.list_cameras`, `tp.open_camera`,
   `tp.find_radio`, `tp.list_serial`, `tp.data_dir`, `tp.local_ips`, … Never `/dev/...`, `/sys/...`,
   `zenity`, `gsettings`, `xdg-open` or `bash` in feature code. A test fails if they appear.
2. Say **what** an app is in `teammars.toml`, not in scripts.
3. Keep the Ubuntu way (`install_apps.sh`, dock icons) working as it is.

**Before a pull request**

```bash
python -m unittest discover -s tests
python teammars.py check
```

GitHub then runs the same on Ubuntu, Windows and macOS ("CI (Linux, Windows, macOS)"). A red ✗ on one OS
means the change broke that OS: open the run, read the failed step, fix, push again.

---

## 7. Releasing Telemetry for Windows and macOS

Every push that changes `telemetry/qgc/` builds both (≈1–2 h; macOS runners can queue). The files are
under the workflow run → **Artifacts**. To publish them where the installers look:

```bash
git tag telemetry-v3.1 && git push origin telemetry-v3.1
```

The workflow attaches `Telemetry-windows-x64-installer.exe` and `Telemetry-macos-universal.dmg` to that
release; `install.ps1` / `install.sh` install the newest `telemetry-v*` release. Both are unsigned.

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `radio: none` | Replug; Windows: driver (CH340 → WCH); macOS: `ls /dev/cu.*`; Ubuntu: `sudo usermod -aG dialout $USER`, log out/in. |
| Camera missing | Windows/macOS camera privacy setting; another app holds the camera. |
| `IPs: none` / laptops don't see each other | Same switch / network; `teammars firewall`; macOS: allow Local Network. |
| Port in use | `teammars status`, then `teammars stop all`. |
| Telemetry won't open | Unsigned app: Windows "Run anyway"; macOS right-click → Open, or `xattr -dr com.apple.quarantine ~/Applications/Telemetry.app`. |
| CI red on one OS | Open the run on GitHub, read the failed step's log, fix, push. |

Logs: `teammars paths` shows the folder (Windows `%LOCALAPPDATA%\TeamMARS\logs`, macOS
`~/Library/Application Support/TeamMARS/logs`, Linux `~/.local/share/teammars/logs`).
