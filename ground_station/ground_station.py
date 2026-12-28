#!/usr/bin/env python3
"""
Ground Station — TeamMARS. One satellite map with the drone's path drawn live from GPS, and points on it that the crew
marks and names, during the flight or after it. A mark keeps the height and the sensor PCB readings of its moment.

    python ground_station.py                 # opens the map in the browser; other laptops open http://<this laptop>:8080
    python ground_station.py --no-browser --port 8081 --data /some/folder

Telemetry comes from the Telemetry app on the same laptop, which owns the radio and forwards MAVLink to
localhost:14445 (Application Settings > MAVLink), or straight from a USB radio. The link only listens and
reconnects by itself, forever. Flights are saved in flights/, one JSON file each:
    {"started", "ended" (0 = still recording), "next_id", "marks": [...],
     "points": [[time, lat, lon, height, height source, battery V, {sensor: value}], ...]}
"""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = Path(HERE, "web").resolve()
sys.path.insert(0, ROOT)
import teammars_platform as tp  # noqa: E402

os.environ["MAVLINK20"] = "1"
from pymavlink import mavutil  # noqa: E402

BAUDS = (57600, 115200, 921600, 9600, 19200, 38400, 230400, 460800)
LOCK = threading.RLock()  # guards everything the threads share: the drone's values and the flights


class Refused(Exception):
    """A request we turn down: HTTP code + a sentence for the user."""

    def __init__(self, code: int, text: str):
        super().__init__(text)
        self.code = code


def age(t: float) -> float:
    return abs(time.time() - t)  # abs: if the laptop's clock is set back, old readings must look old, not fresh


def write_json(path: str, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        f.write(json.dumps(obj, separators=(",", ":")))
    os.replace(path + ".tmp", path)  # never a half-written file


_urls: list = [0.0, []]


def lan_urls(port: int) -> list[str]:
    if age(_urls[0]) > 5:  # the page asks 5x a second; listing the network cards is slow on Windows
        _urls[:] = time.time(), [f"http://{ip}:{port}" for ip in tp.local_ips()]
    return _urls[1]


def serial_ports() -> list[dict]:
    """USB serial ports: telemetry radio (FTDI / CP210x / CH340) or the Pixhawk's own USB cable."""
    try:
        return [{"device": p["device"], "name": p["description"] or p["device"]}
                for p in tp.list_serial() if p["vid"] is not None]
    except ImportError:
        return []


# ------------------------------------------------------------------ drone telemetry (MAVLink)
class Mav:
    """Read-only MAVLink link: we never send heartbeats, so we can't hide a dead GCS from the autopilot's failsafe.

    It never gives up: whenever no heartbeat has arrived for LOST_S seconds (radio out of range, USB radio
    reset, cable out, Telemetry closed) it closes and reopens the port, every LOST_S seconds, until the drone
    answers again or the user disconnects. The last values stay on screen for the whole outage.
    """

    DEFAULT = "udpin:127.0.0.1:14445"
    RNG_MAX = 7.0  # use the down rangefinder below this height, else height above home
    LOST_S = 3.0  # no heartbeat for this long = lost: reconnect
    SENSOR_S = 5.0  # an older sensor reading is never shown or saved

    def __init__(self, settings: str):
        self.settings = settings
        self.gen = 0  # goes up when the link settings change: the reader thread then drops the old port
        port, baud, on = self.DEFAULT, 57600, True
        try:
            with open(settings, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d["port"], str) and d["port"] and d["baud"] in BAUDS:
                port, baud, on = d["port"], d["baud"], bool(d["on"])
        except (OSError, ValueError, KeyError, TypeError):
            pass  # first start, or an unreadable file: the default link
        self._set(port, baud, on)
        threading.Thread(target=self._run, daemon=True).start()

    def _set(self, port, baud, on):
        self.port, self.baud, self.active = port, baud, on
        self.sysid, self.vehicle, self.open_error = 0, "", ""
        self.last_hb, self.reconnects, self.since = 0.0, 0, time.time()
        self.v: dict = {}
        self.sensors: dict = {}  # name -> (value, time)
        self.gen += 1

    def connect(self, port: str, baud: int):
        with LOCK:
            self._set(port, baud, True)
        self._remember()

    def disconnect(self):
        with LOCK:
            self.active = False
            self.gen += 1
        self._remember()

    def _remember(self):
        try:
            write_json(self.settings, {"port": self.port, "baud": self.baud, "on": self.active})
        except OSError as e:
            print("Ground Station: could not save the link settings:", e, flush=True)

    def _open(self, port, baud):
        if port == "auto":  # looked up every time: a replugged radio can come back under another name
            port = tp.find_radio()
            if not port:
                raise OSError("No USB radio found. Plug it in; it is picked up by itself.")
        serial = ":" not in port
        if serial:
            users = tp.port_users(port)  # before opening: two programs on one radio steal each other's data
            if users:
                raise OSError(f"{port} is in use by {', '.join(users)}. Close it, or use the shared link "
                              f"from Telemetry ({self.DEFAULT}).")
        try:
            conn = mavutil.mavlink_connection(port, baud=baud, source_system=255, source_component=191)
        except Exception as e:
            raise OSError(f"Cannot open {port}: {e}.") from e
        return conn, port, serial

    def _request(self, conn):
        """Ask the autopilot to stream: everything at 4 Hz, position, attitude, height and battery faster."""
        try:
            conn.mav.request_data_stream_send(self.sysid or 1, 1, mavutil.mavlink.MAV_DATA_STREAM_ALL, 4, 1)
            # GLOBAL_POSITION_INT, ATTITUDE, rangefinders, SYS_STATUS
            for msg_id, hz in ((33, 10), (30, 10), (132, 10), (173, 10), (1, 2)):
                conn.mav.command_long_send(self.sysid or 1, 1, mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                           msg_id, int(1e6 / hz), 0, 0, 0, 0, 0)
        except Exception:
            pass

    def _run(self):
        """The only thread that touches the port."""
        conn, device, serial, gen, opened, last_req = None, "", False, 0, 0.0, 0.0
        while True:
            with LOCK:
                changed, gen = gen != self.gen, self.gen
                active, port, baud = self.active, self.port, self.baud
                lost = age(self.last_hb) > self.LOST_S
                if active and not changed and lost and age(opened) > self.LOST_S and self.last_hb:
                    self.reconnects += 1
            if conn and (changed or not active or (lost and age(opened) > self.LOST_S)):
                try:
                    conn.close()
                except Exception:
                    pass
                conn = None
            if not active or (conn is None and not changed and age(opened) <= self.LOST_S):
                time.sleep(0.2)
                continue
            error = ""
            try:
                if conn is None:
                    opened = time.time()
                    conn, device, serial = self._open(port, baud)
                    last_req = 0.0
                # Only on our own radio: on the shared link Telemetry has already asked, and it owns the bandwidth
                if serial and age(last_req) > (10 if not lost else self.LOST_S):  # again: the autopilot forgets after a reboot
                    last_req = time.time()
                    self._request(conn)
                if os.path.isabs(device) and not os.path.exists(device):
                    raise OSError(f"{device} was unplugged.")
                m = conn.recv_match(blocking=True, timeout=0.5)
            except Exception as e:  # unplugged, radio reset, port busy: open it again in LOST_S seconds
                error, m = str(e) or type(e).__name__, None
                if conn:
                    try:
                        conn.close()
                    except Exception:
                        pass
                conn = None
            with LOCK:
                if gen != self.gen:
                    continue
                self.open_error = error
                if m is not None and m.get_type() != "BAD_DATA":
                    self._update(m, time.time())

    def _update(self, m, now):
        v, typ, src = self.v, m.get_type(), m.get_srcSystem()
        if typ in ("NAMED_VALUE_FLOAT", "NAMED_VALUE_INT"):
            # the sensor PCB is a system of its own (42), so this comes before the autopilot filter;
            # 255 = a ground station's own values (e.g. Mission Planner), not the drone
            if src != 255 and math.isfinite(m.value):
                name = m.name if isinstance(m.name, str) else m.name.decode(errors="ignore")
                self.sensors[name.rstrip("\x00")] = (round(float(m.value), 3), now)
            return
        if typ == "HEARTBEAT":
            if m.type == mavutil.mavlink.MAV_TYPE_GCS or m.autopilot == mavutil.mavlink.MAV_AUTOPILOT_INVALID:
                return  # ground stations, gimbals, companion computers
            if not self.sysid:
                self.sysid = src  # first autopilot we hear is the one we follow
                self.vehicle = mavutil.mavlink.enums["MAV_TYPE"][m.type].name.replace("MAV_TYPE_", "").title()
        if not self.sysid or src != self.sysid:
            return
        if typ == "HEARTBEAT":
            self.last_hb = now
            v["armed"] = bool(m.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
            try:
                v["mode"] = mavutil.mode_string_v10(m)
            except Exception:
                v["mode"] = str(m.custom_mode)
        elif typ == "GLOBAL_POSITION_INT":
            v["rel_alt"] = m.relative_alt / 1000.0
            v["climb"] = -m.vz / 100.0
            if m.hdg != 65535:
                v["hdg"] = m.hdg / 100.0
            if m.lat or m.lon:  # 0,0 = the EKF has no position yet
                v["lat"], v["lon"], v["pos_t"] = m.lat / 1e7, m.lon / 1e7, now
        elif typ == "ATTITUDE":
            v["yaw"] = math.degrees(m.yaw) % 360
        elif typ == "VFR_HUD":
            v["gs"], v["climb"], v["hdg"] = m.groundspeed, m.climb, m.heading
        elif typ == "SYS_STATUS":
            if m.voltage_battery not in (0, 65535):
                v["volt"] = m.voltage_battery / 1000.0
            if m.current_battery != -1:
                v["curr"] = m.current_battery / 100.0
        elif typ == "GPS_RAW_INT":
            v["fix"], v["sats"] = m.fix_type, m.satellites_visible
        elif typ == "DISTANCE_SENSOR" and m.orientation == 25:  # pointing down
            d = m.current_distance / 100.0
            v["rng"], v["rng_t"] = (d if m.min_distance / 100.0 <= d <= m.max_distance / 100.0 else None), now
            v["dist_t"] = now
        elif typ == "RANGEFINDER" and age(v.get("dist_t", 0)) > 1.0:  # has no "out of range": DISTANCE_SENSOR wins
            v["rng"], v["rng_t"] = m.distance, now
        # height above ground: down rangefinder while it is fresh and in range, else height above home (baro/EKF)
        if v.get("rng") is not None and now - v.get("rng_t", 0) < 1.0 and v["rng"] < self.RNG_MAX:
            v["alt"], v["alt_src"] = v["rng"], "rangefinder"
        elif "rel_alt" in v:
            v["alt"], v["alt_src"] = v["rel_alt"], "above home"

    def fresh_sensors(self) -> dict:
        return {k: val for k, (val, t) in self.sensors.items() if age(t) < self.SENSOR_S}

    def moment(self) -> dict:
        """Everything a point of the path, or a mark made now, keeps."""
        v = self.v
        return {"lat": v["lat"], "lon": v["lon"], "alt": round(v["alt"], 2), "alt_src": v["alt_src"],
                "volt": v.get("volt"), "sensors": self.fresh_sensors()}

    def _error(self, connected) -> str:
        if not self.active or connected:
            return ""
        shared = self.port.startswith("udpin:")
        if self.last_hb:
            text = f"Telemetry lost for {age(self.last_hb):.0f} s, reconnecting (attempt {self.reconnects})."
            return f"{text} {self.open_error or ('Is Telemetry open and connected to the drone?' if shared else '')}".strip()
        if self.open_error:
            return self.open_error + " Trying again every 3 s."
        if age(self.since) < self.LOST_S:
            return ""
        if shared:
            return (f"No telemetry yet, still listening. On this laptop open Telemetry, go to Application Settings > MAVLink "
                    f"and enable forwarding to localhost:{self.port.rsplit(':', 1)[-1]}.")
        return (f"No heartbeat at {self.baud} baud yet, still trying. Is the drone powered? "
                f"The radio uses 57600, the Pixhawk's own USB 115200.")

    def link(self) -> dict:
        with LOCK:
            connected = self.active and age(self.last_hb) < self.LOST_S
            return {"on": self.active, "connected": connected, "port": self.port, "baud": self.baud,
                    "error": self._error(connected), "reconnects": self.reconnects,
                    "hb_age": round(age(self.last_hb), 1) if self.last_hb else None,
                    "vehicle": self.vehicle, "sysid": self.sysid}

    def state(self) -> dict:
        with LOCK:
            v, drone = self.v, None
            if "lat" in v:
                drone = {"lat": v["lat"], "lon": v["lon"], "alt": round(v["alt"], 2), "yaw": v.get("yaw", v.get("hdg")),
                         "age": round(age(v["pos_t"]), 1)}
            keys = ("alt", "alt_src", "volt", "curr", "gs", "climb", "mode", "armed", "fix", "sats")
            return {"link": self.link(), "values": {k: v[k] for k in keys if k in v}, "drone": drone,
                    "sensors": self.fresh_sensors()}


# ------------------------------------------------------------------ satellite map tiles
# Offline maps downloaded by tools/prefetch_tiles.py. A missing tile is fetched once when online and saved there too.
TILE_DIR = os.path.join(HERE, "tiles")
TILE_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
_tile_fail = 0.0  # time of the last failed download, 0 = the internet works
_tile_probe = threading.Lock()


def map_tile(z: int, x: int, y: int) -> tuple[bytes, str] | None:
    global _tile_fail
    if not (0 <= z <= 20 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return None
    for ext, ctype in (("jpg", "image/jpeg"), ("png", "image/png")):
        f = os.path.join(TILE_DIR, str(z), str(x), f"{y}.{ext}")
        if os.path.exists(f):
            with open(f, "rb") as fh:
                return fh.read(), ctype
    # Offline a download can hang for seconds, and a browser has only 6 connections to us: a map full of missing
    # tiles would freeze the live data. So after a failure one tile at a time tries again, every 10 s.
    if age(_tile_fail) < 10:
        return None
    probing = _tile_fail > 0
    if probing and not _tile_probe.acquire(blocking=False):
        return None
    try:
        req = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y),
                                     headers={"User-Agent": "teammars-ground-station-tilecache/1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = resp.read()
        _tile_fail = 0.0
    except urllib.error.HTTPError:  # online, but there is no such tile
        return None
    except Exception:
        _tile_fail = time.time()
        return None
    finally:
        if probing:
            _tile_probe.release()
    f = os.path.join(TILE_DIR, str(z), str(x), f"{y}.jpg")
    tmp = f"{f}.{threading.get_ident()}.tmp"  # two laptops can ask for the same tile at once
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, f)
    except OSError as e:
        print("Ground Station: could not keep a map tile:", e, flush=True)
    return data, "image/jpeg"


# ------------------------------------------------------------------ flights: the path and its marks
class Flights:
    """Records the path and keeps every flight's marks, in the running flight and in the saved ones alike.

    Each point of the path holds the height, battery and sensor readings of its moment, so a point marked after
    the flight gets the data from then. The running flight is saved every 5 s and after every change; if the
    server dies in the air, the next start goes on with the same file.
    """

    MIN_STEP_M, MAX_GAP_S = 0.3, 1.0  # new path point after this much movement, or at least once a second
    RESUME_S = 600
    NAME = re.compile(r"flight_[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}\.json")

    def __init__(self, mav: Mav, folder: str):
        self.mav, self.folder = mav, folder
        self.rec: dict | None = None  # the flight being recorded; its file is self.current
        self.current = ""  # flight being recorded, else the newest one
        self.cache: dict = {}  # last few files read: name -> (mtime, flight)
        self.info: dict = {}  # name -> (mtime, line for the list)
        os.makedirs(folder, exist_ok=True)
        self._recover()
        threading.Thread(target=self._run, daemon=True).start()

    # -- files
    def _stamp(self, name):
        return os.stat(os.path.join(self.folder, name)).st_mtime_ns

    def _read(self, name) -> dict:
        stamp = self._stamp(name)
        if name in self.cache and self.cache[name][0] == stamp:
            return self.cache[name][1]
        with open(os.path.join(self.folder, name), encoding="utf-8") as f:
            d = json.load(f)
        try:  # a damaged file must fail here, not later in a request
            _ = d["started"] + d["ended"] + d["next_id"], [p[6].keys() for p in d["points"]], [m["id"] for m in d["marks"]]
        except (KeyError, TypeError, IndexError, AttributeError) as e:
            raise ValueError(f"not a flight file: {e!r}") from e
        while len(self.cache) >= 4:
            self.cache.pop(next(iter(self.cache)))
        self.cache[name] = (stamp, d)
        return d

    def _save(self, name, d):
        write_json(os.path.join(self.folder, name), d)
        self.cache[name] = (self._stamp(name), d)

    def _recover(self):
        """Go on with the flight a crash interrupted; close older ones that were never stopped."""
        flights = self.list()
        self.current = flights[0]["file"] if flights else ""
        for i, line in enumerate(flights):
            name = line["file"]
            if line["ended"]:
                continue
            d = self._read(name)
            if i == 0 and age(self._stamp(name) / 1e9) < self.RESUME_S:
                self.rec = d
                print("Ground Station: going on with", name, flush=True)
                continue
            try:
                self._save(name, dict(d, ended=d["points"][-1][0] if d["points"] else d["started"]))
            except OSError as e:
                print("Ground Station: could not close", name, e, flush=True)

    def _open(self, name) -> tuple[str, dict]:
        name = name or self.current
        if not isinstance(name, str) or not self.NAME.fullmatch(name):
            raise Refused(400, "That is not a flight file name.")
        if self.rec and name == self.current:
            return name, self.rec
        try:
            d = self._read(name)
        except FileNotFoundError:
            raise Refused(404, "This flight does not exist (any more).") from None
        except ValueError:
            raise Refused(422, "This flight's file is damaged.") from None
        return name, dict(d, marks=[dict(m) for m in d["marks"]])  # a copy: nothing changes if saving fails

    def list(self) -> list[dict]:
        with LOCK:
            out = []
            for name in filter(self.NAME.fullmatch, os.listdir(self.folder)):
                try:
                    live = self.rec if name == self.current else None
                    stamp = self._stamp(name)
                    if live or self.info.get(name, (0,))[0] != stamp:
                        d = live or self._read(name)
                        self.info[name] = (0 if live else stamp, {
                            "file": name, "started": d["started"], "ended": d["ended"],
                            "points": len(d["points"]), "marks": len(d["marks"])})
                    out.append(self.info[name][1])
                except (OSError, ValueError):
                    continue  # damaged or just deleted: the others still count
            return sorted(out, key=lambda f: f["started"], reverse=True)

    def flight(self, name, since: int) -> dict:
        with LOCK:
            if not name and not self.current:
                return {"file": "", "started": 0, "ended": 0, "recording": False, "n": 0, "points": [], "marks": []}
            name, d = self._open(name)
            return {"file": name, "started": d["started"], "ended": d["ended"], "recording": d is self.rec,
                    "n": len(d["points"]), "points": [p[:4] for p in d["points"][since:]],
                    "marks": [dict(m) for m in d["marks"]]}

    # -- recording
    def record(self, on: bool):
        with LOCK:
            if on and not self.rec:
                t = time.time()
                while True:
                    name = time.strftime("flight_%Y-%m-%d_%H-%M-%S.json", time.localtime(t))
                    if not os.path.exists(os.path.join(self.folder, name)):
                        break
                    t += 1  # stopped and started within a second: never write over a flight
                self.rec = {"started": round(time.time(), 1), "ended": 0, "next_id": 1, "marks": [], "points": []}
                self.current = name
                self._save(name, self.rec)
            elif not on and self.rec:
                self._save(self.current, dict(self.rec, ended=round(time.time(), 1)))
                self.rec = None

    def save_now(self):
        with LOCK:
            if self.rec:
                self._save(self.current, self.rec)

    def _run(self):
        was_armed, last_pos, last_save = None, 0.0, 0.0
        while True:
            time.sleep(0.2)
            try:
                with LOCK:
                    armed, was = self.mav.v.get("armed"), was_armed
                    was_armed = armed
                    if armed and not was and not self.rec:  # a forgotten button must not lose the flight
                        self.record(True)
                    if not self.rec:
                        continue
                    pos_t = self.mav.v.get("pos_t", 0.0)
                    if pos_t != last_pos and age(pos_t) < 2:  # only positions that really arrived, never a frozen one
                        last_pos = pos_t
                        m, points = self.mav.moment(), self.rec["points"]
                        p = [round(pos_t, 1), m["lat"], m["lon"], m["alt"], m["alt_src"], m["volt"], m["sensors"]]
                        if not points or abs(p[0] - points[-1][0]) >= self.MAX_GAP_S or self._metres(points[-1], p) > self.MIN_STEP_M:
                            points.append(p)
                    if age(last_save) > 5:
                        last_save = time.time()
                        self.save_now()
            except Exception as e:  # e.g. disk full: keep recording in memory, try again
                print("Ground Station: recording:", e, flush=True)

    @staticmethod
    def _metres(a, b):
        return math.hypot((a[1] - b[1]) * 110540.0, (a[2] - b[2]) * 111320.0 * math.cos(math.radians(a[1])), a[3] - b[3])

    # -- marks
    @staticmethod
    def _name(name, mid):
        return " ".join(str(name or "").split())[:80] or f"Point {mid}"

    def mark(self, body: dict) -> dict:
        with LOCK:
            if "at" in body or "file" in body:
                file, d = self._open(body.get("file"))
                at = body.get("at")
                if type(at) is not int or not 0 <= at < len(d["points"]):
                    raise Refused(400, "That point is not on this flight's path.")
                t, lat, lon, alt, alt_src, volt, sensors = d["points"][at]
                m = {"lat": lat, "lon": lon, "alt": alt, "alt_src": alt_src, "volt": volt, "sensors": dict(sensors)}
            else:
                if not self.rec:
                    raise Refused(409, "No flight is being recorded. Click a point on the path to mark it.")
                if age(self.mav.v.get("pos_t", 0.0)) > 3:
                    raise Refused(409, "No fresh GPS position from the drone. Click a point on the path to mark it.")
                file, d, t, m = self.current, self.rec, round(time.time(), 1), self.mav.moment()
                if body.get("auto") is True:  # placed by detection logging, not by the crew
                    m["auto"] = True
            m = {"id": d["next_id"], "t": t, "name": self._name(body.get("name"), d["next_id"]), **m}
            d["next_id"] += 1
            d["marks"].append(m)
            self._save(file, d)
            return m

    def edit(self, body: dict, delete: bool) -> dict:
        with LOCK:
            file, d = self._open(body.get("file"))
            m = next((m for m in d["marks"] if m["id"] == body.get("id")), None)
            if m is None:
                raise Refused(404, "This mark does not exist (any more).")
            if delete:
                d["marks"].remove(m)
            else:
                m["name"] = self._name(body.get("name"), m["id"])
            self._save(file, d)
            return {"ok": True} if delete else m


# ------------------------------------------------------------------ web server
CTYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
          ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".ico": "image/x-icon"}


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = tp.OS != "windows"  # there it would let two servers share the port
    mav: Mav
    flights: Flights

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):  # a laptop that went out of range is normal
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    server: Server
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 60  # drop connections of laptops that left the network

    def log_message(self, *a):
        pass

    def _local(self):
        ip = self.client_address[0]  # this laptop may also open its own network address
        return ip.startswith("127.") or ip == self.connection.getsockname()[0]

    def _host_only(self):
        if not self._local():
            raise Refused(403, "Only on the laptop that runs the Ground Station.")

    def _send(self, code, body: bytes, ctype="application/json", cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj).encode())

    def _answer(self, handle):
        try:
            handle()
        except Refused as e:
            self._json({"error": str(e)}, e.code)
        except (ConnectionError, TimeoutError):
            raise
        except OSError as e:
            self._json({"error": f"Could not save or read on this laptop's disk: {e}"}, 500)

    def do_GET(self):
        self._answer(self._get)

    def do_POST(self):
        self._answer(self._post)

    def _get(self):
        url = urlsplit(self.path)
        path, q = unquote(url.path), {k: v[0] for k, v in parse_qs(url.query).items()}
        srv = self.server
        if path == "/api/state":
            with LOCK:
                state = {"local": self._local(), **srv.mav.state(),
                         "recording": srv.flights.rec is not None, "current": srv.flights.current}
            return self._json(dict(state, urls=lan_urls(srv.server_address[1])))
        if path == "/api/flights":
            return self._json(srv.flights.list())
        if path == "/api/flight":
            since = q.get("since", "0")
            if not re.fullmatch("[0-9]{1,9}", since):
                raise Refused(400, "since must be a number.")
            return self._json(srv.flights.flight(q.get("file"), int(since)))
        if path == "/api/serial":
            return self._json(serial_ports() if self._local() else [])
        tile = re.fullmatch(r"/tiles/([0-9]{1,2})/([0-9]{1,7})/([0-9]{1,7})(?:\.jpg|\.png)?", path)
        if tile:
            t = map_tile(*map(int, tile.groups()))
            if not t:
                raise Refused(404, "This map tile is not on the laptop (run tools/prefetch_tiles.py while online).")
            return self._send(200, *t, cache="max-age=86400")
        if path == "/logo.png":
            file = Path(ROOT, "brand", "MARS_logo_128.png")
        else:
            try:
                file = Path(WEB, path.strip("/") or "index.html").resolve()
            except ValueError:  # zero byte in the path
                file = WEB
            if not file.is_relative_to(WEB):
                file = WEB
        if not file.is_file():
            raise Refused(404, "No such page.")
        self._send(200, file.read_bytes(), CTYPES.get(file.suffix, "application/octet-stream"), "no-cache")

    def _post(self):
        length = self.headers.get("Content-Length") or "0"
        if not length.isdecimal() or int(length) > 65536:
            self.close_connection = True  # the unread body would be taken for the next request
            raise Refused(413, "That request is too big.")
        raw = self.rfile.read(int(length))
        origin = self.headers.get("Origin")  # another website open in this browser must not control the drone's log
        if origin and urlsplit(origin).netloc.lower() != self.headers.get("Host", "").lower():
            raise Refused(403, "This request came from another website.")
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise Refused(400, "Bad request: not a JSON object.")
        mav, flights = self.server.mav, self.server.flights
        path = urlsplit(self.path).path
        if path == "/api/mark":
            return self._json(flights.mark(body))
        if path in ("/api/mark/edit", "/api/mark/delete"):
            return self._json(flights.edit(body, path.endswith("delete")))
        if path == "/api/record":
            self._host_only()
            if not isinstance(body.get("on"), bool):
                raise Refused(400, "on must be true or false.")
            flights.record(body["on"])
            return self._json({"recording": flights.rec is not None, "current": flights.current})
        if path == "/api/link":
            self._host_only()
            if body.get("disconnect"):
                mav.disconnect()
            else:
                port, baud = body.get("port"), body.get("baud", 57600)
                if not isinstance(port, str) or not port.strip():
                    raise Refused(400, "Choose a port.")
                if type(baud) is not int or baud not in BAUDS:
                    raise Refused(400, "Choose one of the usual baud rates (radio 57600, Pixhawk USB 115200).")
                mav.connect(port.strip(), baud)
            return self._json(mav.link())
        raise Refused(404, "Unknown request.")


def already_running(port: int) -> bool:
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        c.request("GET", "/api/state")
        return "recording" in json.loads(c.getresponse().read())
    except (OSError, ValueError, http.client.HTTPException):
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = reachable from other laptops")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--data", default=HERE, help="folder for flights/ and link.json")
    a = ap.parse_args()
    url = f"http://localhost:{a.port}/"
    # The port comes first: a second start must not touch the flight that the running one is recording
    try:
        if not tp.port_free(a.port):
            raise OSError("port in use")
        server = Server((a.host, a.port), Handler)
    except OSError as e:
        if not already_running(a.port):
            sys.exit(f"Port {a.port} is not available ({e}). Close the other program, or start with --port 8081.")
        print(f"Ground Station is already running on port {a.port}; opening it.")
        if not a.no_browser:
            tp.open_url(url)
        return
    os.makedirs(a.data, exist_ok=True)
    server.mav = Mav(os.path.join(a.data, "link.json"))
    server.flights = Flights(server.mav, os.path.join(a.data, "flights"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Ground Station: {url}   other laptops: {', '.join(lan_urls(a.port)) or 'no network'}", flush=True)
    if not a.no_browser:
        tp.open_url(url)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        server.flights.save_now()  # still open: the next start goes on with it


if __name__ == "__main__":
    main()
