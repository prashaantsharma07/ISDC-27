# 1. Overview and network setup

## What each laptop does

* **PILOT** owns the 433 MHz radio. Its *telemetry hub* reads MAVLink, works out the pilot
  numbers, keeps the map markers, logs every flight, and sends a small status packet to the
  other three laptops 10 times a second. It also forwards the raw MAVLink to QGroundControl
  (or Mission Planner) on the same laptop, so those keep working exactly as before.
* **MISSION** shows everything needed for the mission tasks and the PPT: atmospheric sensor box,
  readings log, altitude, the map with takeoff point and the pilot's markers (no flight line),
  and the down camera in a corner with object names. It has no hardware attached.
* **FRONT** and **DOWN** each take one camera feed from a capture card, clean it, draw the
  overlays, show it full screen, record it, and stream a copy to the mission laptop.

Only one laptop needs telemetry hardware; the others get the data over Ethernet. If
the pilot laptop dies, the camera laptops keep showing video, and their screens say
`NO TELEMETRY` until it is back.

## Wiring

* One small gigabit (or 100 Mbit) Ethernet switch, four patch cables. No router or internet needed.
* Power all four laptops from mains during the mission (they are set never to sleep on mains).

## Static IP addresses (do this once per laptop)

| Laptop | IP | Subnet mask |
|---|---|---|
| PILOT | 192.168.50.1 | 255.255.255.0 |
| MISSION | 192.168.50.2 | 255.255.255.0 |
| FRONT | 192.168.50.3 | 255.255.255.0 |
| DOWN | 192.168.50.4 | 255.255.255.0 |

No gateway, no DNS. If you change them, change `nodes` in `config.json` and copy the same
file to all four laptops.

**Windows:** Settings > Network & internet > Ethernet > IP assignment > Edit > Manual > IPv4 on.

**Ubuntu:** Settings > Network > Wired (gear) > IPv4 > Manual. Or:
`nmcli con mod "Wired connection 1" ipv4.method manual ipv4.addresses 192.168.50.1/24 && nmcli con up "Wired connection 1"`

Switch Wi-Fi **off** on all four at the venue (less RF noise near the receivers, and no
confusion about which network the laptops talk on).

## Ports used

| Port | What |
|---|---|
| UDP 47800 | laptop-to-laptop status, heartbeats, ping (every 0.5 s) |
| TCP 8080 | pilot / mission screens (browser) |
| TCP 8090 | camera streams to the mission screen |
| UDP 14550 | MAVLink to QGC / Mission Planner on the pilot laptop |

`autostart/windows/install_autostart.bat` (run as administrator) and
`autostart/linux/install_autostart.sh` open these in the firewall.

## Link check

Every laptop sends a heartbeat and a ping to the other three twice a second. Each screen's
top bar shows one pill per laptop (green with round-trip time, or red `DOWN`), plus `TELEM`,
radio `RSSI`, and the state of both camera feeds (`LIVE`, `FROZEN`, `RESTARTING`, `NO SIGNAL`).
A laptop counts as down after 2 s of silence.
