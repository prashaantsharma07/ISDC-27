# Running TeamMARS on Ubuntu, Windows 11 and macOS

The four crew laptops (Pilot, Mission, Front camera, Down camera) can be any mix of **Ubuntu**,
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
      apps (unchanged code paths): Vision · Ground Station (pilot/mission/front/down) · Telemetry
```

| Piece | Where | What it is |
|---|---|---|
| Manifest | `teammars.toml` | Each app: `run` command, `tcp`/`udp` ports, `needs` (camera, serial, display), `health` page |
| Platform layer | `teammars_platform/` | One interface (cameras, radio, folders, IPs, processes, firewall, autostart, shortcuts) with a Linux, Windows and macOS backend |
| Command | `teammars` / `teammars.cmd` / `teammars.py` | Same commands on every OS (Python 3.11+, standard library only) |
| Launcher | `teammars_launcher.py` | Web page at http://localhost:8000: pick the role, start/stop apps, logs, laptop check |
| Installers | `install.sh` (macOS; on Ubuntu it runs `install_apps.sh`), `install.ps1` (Windows) | One command per laptop |
| Telemetry builds | `.github/workflows/telemetry-desktop.yml` | Our QGroundControl fork as a Windows installer and a macOS DMG |
| Checks | `tests/`, `.github/workflows/ci.yml` | Run on Ubuntu, Windows and macOS for every push and pull request |
| Docker (optional) | `docker/` | Mission role in a container; Pilot only on Linux |

**Why not Docker for everything?** On Windows and macOS Docker runs inside a Linux VM: the USB radio and
the capture cards don't reach the container, there are no GUI windows, and LAN discovery between laptops
is unreliable. So the apps run **natively**; Docker is only an option for the Mission screen.

---

## 2. Before you start (every laptop)

- Online, at home, once.
- A wired Ethernet port (USB-Ethernet adapter is fine) on the crew switch.
- Admin rights once (firewall).
- Hardware for that role plugged in: 433 MHz radio on **Pilot**, capture card on **Front** / **Down**.

Static IPs (set in the OS network settings; must match `ground_station/config.json`):

| Role | IP |
|---|---|
| Pilot | 192.168.50.1 |
| Mission | 192.168.50.2 |
| Front camera | 192.168.50.3 |
| Down camera | 192.168.50.4 |

Mask 255.255.255.0, no gateway needed.

---

## 3. Setup per OS

> **Until the `xplat` branch is merged into prashaantsharma07/ISDC-27**, add the two `TEAMMARS_*`
> settings shown below so the installer takes the code from `rishabkjha/ISDC-27`, branch `xplat`.
> After the merge, leave them out.

### Ubuntu 24.04

Nothing changes for Ubuntu: the existing installer and dock icons stay the way in.

```bash
curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install_apps.sh -o ~/install_apps.sh
bash ~/install_apps.sh ~/ISDC-27
```

Then pick the role from the **Ground Station** dock icon. `./teammars …` also works in `~/ISDC-27`.

### Windows 11

PowerShell, **not** as admin (it asks once for the firewall):

```powershell
# before the merge only:
$env:TEAMMARS_REPO="https://github.com/rishabkjha/ISDC-27.git"; $env:TEAMMARS_BRANCH="xplat"
# on an NVIDIA Front / Down laptop (CUDA PyTorch):
$env:TEAMMARS_ROLE="front"      # or down
irm https://raw.githubusercontent.com/rishabkjha/ISDC-27/xplat/install.ps1 | iex
#   after the merge: irm https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.ps1 | iex
```

It installs git and uv if missing, clones to `%USERPROFILE%\ISDC-27`, sets up Vision and the Ground
Station, installs Telemetry from the newest `telemetry-v*` release, and adds a **TeamMARS** Start-menu
icon (opens the launcher).

Windows specifics:
- Radio = a **COM port** (Device Manager → Ports). CH340 radios need the WCH driver; FTDI/CP210x usually
  install themselves.
- Camera access: Settings → Privacy & security → Camera → allow desktop apps.
- Telemetry is unsigned: SmartScreen → **More info → Run anyway**.

### macOS (Apple Silicon or Intel)

Terminal:

```bash
# before the merge only:
export TEAMMARS_REPO=https://github.com/rishabkjha/ISDC-27.git TEAMMARS_BRANCH=xplat
curl -fsSL https://raw.githubusercontent.com/rishabkjha/ISDC-27/xplat/install.sh | bash
#   after the merge: curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.sh | bash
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

### Optional: Docker (Mission screen only)

```bash
docker compose -f docker/docker-compose.yml up mission        # any OS, Mission screen on :8080
```

Docker Desktop on Windows/macOS needs Settings → Resources → Network → **Enable host networking**
(4.34+). The Pilot container (`--profile linux`) works on Linux only, because it needs the USB radio.

---

## 4. Setup per role

| Role | Plug in | Start | Check it shows |
|---|---|---|---|
| **Pilot** | 433 MHz radio | launcher → Pilot, or `teammars run pilot` | `radio: COMx / ttyUSB0 / cu.usbserial…`, pilot screen at :8080/pilot |
| **Mission** | nothing | launcher → Mission, or `teammars run mission` | map + sensors at :8080/mission; the other laptops' pills green |
| **Front camera** | capture card (front receiver) | launcher → Front, or `teammars run front` | camera listed in `teammars check`; full-screen video |
| **Down camera** | capture card (down receiver) | launcher → Down, or `teammars run down` | as Front; object names need the AI model (installed by the installer) |
| any | — | `teammars run vision` | Vision camera picker at :8090 |
| any with a screen | — | `teammars run telemetry` | Telemetry (QGC) window |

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
| `teammars install all [--role front]` | Reinstall the Python environments |
| `teammars paths` | Where logs and pid files go on this OS |

Update a laptop: run its installer command again (Ubuntu: `bash ~/ISDC-27/install_apps.sh ~/ISDC-27`).
It pulls `main` and keeps settings, maps and flight data.

---

## 6. When there is a feature update

Most updates need **nothing** extra. Find your case:

| The change | What else to do |
|---|---|
| A feature inside an app (screens, detection, buttons, fixes) | Nothing. Same code on every OS. |
| A new **Python package** for an app | Add it to that project's `requirements.txt` (and `setup.sh` if Ubuntu installs it there). |
| A new **app or role** (e.g. a payload laptop) | One `[apps.<name>]` entry in `teammars.toml`: `title`, `project`, `run`, `tcp`/`udp`, `needs`, `health`, `open`. Launcher, `teammars run`, firewall and checks pick it up. If the command differs per OS: `run.linux`, `run.windows`, `run.macos`. |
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
| Camera missing | Windows/macOS camera privacy setting; another app holds the camera (Vision and Front/Down use the same port 8090: run one at a time). |
| `IPs: none` / laptops don't see each other | Static IP on the wired port; same switch; `teammars firewall`; macOS: allow Local Network. |
| Port in use | `teammars status`, then `teammars stop all`. |
| Telemetry won't open | Unsigned app: Windows "Run anyway"; macOS right-click → Open, or `xattr -dr com.apple.quarantine ~/Applications/Telemetry.app`. |
| CI red on one OS | Open the run on GitHub, read the failed step's log, fix, push. |

Logs: `teammars paths` shows the folder (Windows `%LOCALAPPDATA%\TeamMARS\logs`, macOS
`~/Library/Application Support/TeamMARS/logs`, Linux `~/.local/share/teammars/logs`).
