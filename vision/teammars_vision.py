#!/usr/bin/env python3
"""
Vision (YOLO) — TeamMARS camera server. Pick the cameras on this laptop, then watch each one full screen
in a browser, here or on any laptop on the same network.

    python teammars_vision.py                       # opens the camera picker in the browser
    python teammars_vision.py --source 2            # start /dev/video2 straight away
    python teammars_vision.py --source rtsp://192.168.144.25:8554/main.264 --mode off

Pages (port 8090, reachable from the whole network):
    /                     camera picker: cameras found on this laptop, running feeds, network links
    /cam/<id>             full-screen viewer (id = video0, video2, net1, test ...)
    /cam/<id>/stream.mjpg the feed as MJPEG       /cam/<id>/snapshot.jpg  one full-resolution frame
    /stream.mjpg          the first running feed  (= Telemetry camera panel 2's default URL)

Video and AI run on separate threads: the stream follows the camera (max 30 fps) and draws the
latest boxes the detector has finished, so a slow detector never slows the video down.
AI modes: yolo (objects) | motion (moving things, OpenCV) | edges (OpenCV) | off (camera only)
"""

from __future__ import annotations

import argparse
import base64
import glob
import json
import math
import os
import re
import socket
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(HERE, "web")
# OS-specific parts (camera list and names, capture backend, IPs, settings paths) come from the
# platform layer at the repo root, so Vision runs the same on Linux, Windows and macOS
sys.path.insert(0, os.path.dirname(HERE))
try:
    import teammars_platform as tp
except ImportError:  # Vision copied out of the repo: Linux behaviour as before
    tp = None
PURPLE = (247, 46, 157)  # BGR of #9D2EF7
SNOW = (250, 250, 255)  # BGR of #FFFAFA
MODES = ("yolo", "motion", "edges", "off")
SIZES = {"full": 0, "1080": 1080, "720": 720, "480": 480, "360": 360}  # output height
MAX_FPS = 30.0


# ------------------------------------------------------------------ sources
def parse_source(s: str):
    """'2' or '/dev/video2' -> 2 (USB device), anything else stays a string (URL, file, 'test')."""
    s = s.strip()
    m = re.fullmatch(r"(?:usb:)?(?:/dev/video)?(\d+)", s)
    return int(m.group(1)) if m else s


def device_name(n: int) -> str:
    if tp:
        for c in tp.list_cameras():
            if c["index"] == n:
                return c["name"]
        return f"Camera {n}"
    try:
        with open(f"/sys/class/video4linux/video{n}/name") as f:
            return f.read().strip()
    except OSError:
        return f"Camera {n}"


def open_capture(src):
    if isinstance(src, int) and tp:
        # V4L2 / Media Foundation / AVFoundation with MJPG 1280x720@30 and a 1-frame buffer
        return tp.open_camera(src, 1280, 720, 30)
    if isinstance(src, int):
        cap = cv2.VideoCapture(src, cv2.CAP_V4L2) if sys.platform.startswith("linux") else cv2.VideoCapture(src)
        # MJPG lets USB cameras and capture cards deliver 720p at 30 fps (raw YUYV often can't)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)
    else:
        if src.startswith("udp://") and "?" not in src:
            # big receive buffer: keyframes arrive in bursts and would otherwise be dropped
            src += "?fifo_size=5000000&overrun_nonfatal=1&buffer_size=8388608"
        cap = cv2.VideoCapture(src, cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def test_frame(t: float):
    img = np.zeros((720, 1280, 3), np.uint8)
    img[:] = (30, 10, 20)
    x = int(640 + 440 * np.sin(t))
    cv2.circle(img, (x, 360), 90, SNOW, -1)
    cv2.putText(img, time.strftime("Vision test pattern  %H:%M:%S"), (60, 80), cv2.FONT_HERSHEY_SIMPLEX, 1.4, SNOW, 2)
    return img


def probe_devices(skip: set) -> list[dict]:
    """Every camera on this laptop that gives a picture, with a thumbnail. Devices in `skip` are in use by us."""
    names, paths = {}, {}
    if tp:
        cams = tp.list_cameras()
        names = {c["index"]: c["name"] for c in cams}
        paths = {c["index"]: c["path"] for c in cams}
        # Windows/macOS: the name list can miss capture cards without a friendly name, so try a few more
        nums = sorted(names) if tp.OS == "linux" else sorted(set(names) | set(range(max(len(names), 4))))
    elif sys.platform.startswith("linux"):
        nums = sorted(int(p[10:]) for p in glob.glob("/dev/video*") if p[10:].isdigit())
    else:
        nums = list(range(5))
    found: dict[int, dict] = {}

    def probe(n):
        cap = open_capture(n)
        try:
            frame = None
            for _ in range(8):  # first frames of some cameras are black or missing
                ok, f = cap.read()
                if ok and f is not None:
                    frame = f
            if frame is None:
                return
            h, w = frame.shape[:2]
            th = cv2.resize(frame, (320, max(1, int(320 * h / w))))
            ok, jpg = cv2.imencode(".jpg", th, [cv2.IMWRITE_JPEG_QUALITY, 70])
            found[n] = {"id": f"video{n}", "source": str(n), "name": names.get(n) or device_name(n),
                        "path": paths.get(n) or f"/dev/video{n}",
                        "res": [w, h], "thumb": "data:image/jpeg;base64," + base64.b64encode(jpg.tobytes()).decode()}
        finally:
            cap.release()

    threads = [threading.Thread(target=probe, args=(n,), daemon=True) for n in nums if n not in skip]
    for t in threads:
        t.start()
    deadline = time.time() + 8
    for t in threads:
        t.join(max(0.0, deadline - time.time()))
    return [found[n] for n in sorted(found)]


def telemetry_camera1_url() -> str:
    """Camera 1's network URL from Telemetry's settings, offered in the picker."""
    try:
        sec = False
        ini = tp.app_config_file("TeamMARS", "Telemetry.ini") if tp else os.path.expanduser("~/.config/TeamMARS/Telemetry.ini")
        with open(ini) as f:
            for line in f:
                line = line.strip()
                if line.startswith("["):
                    sec = line == "[TeamMARSCameras]"
                elif sec and line.startswith("url1="):
                    url = line[5:]
                    return "" if url.startswith(("usb:", "/dev/")) else url
    except OSError:
        pass
    return ""


def lan_urls(port: int) -> list[str]:
    if tp:
        return [f"http://{ip}:{port}" for ip in tp.local_ips()]
    ips = []
    try:
        import psutil  # comes with ultralytics

        for name, addrs in psutil.net_if_addrs().items():
            if name.startswith(("lo", "docker", "br-", "veth", "virbr")):
                continue
            ips += [a.address for a in addrs if a.family == socket.AF_INET and not a.address.startswith("127.")]
    except Exception:
        try:
            ips = [ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")]
        except OSError:
            pass
    return [f"http://{ip}:{port}" for ip in dict.fromkeys(ips)]


# ------------------------------------------------------------------ drone telemetry (MAVLink over USB)
TELEM_FIELDS = {"alt": "Height above ground", "volt": "Battery voltage", "curr": "Current",
                "gs": "Ground speed", "climb": "Climb rate", "hdg": "Heading", "gps": "GPS", "mode": "Flight mode"}
BAUDS = (57600, 115200, 921600, 9600, 19200, 38400, 230400, 460800)


def serial_ports() -> list[dict]:
    """USB serial ports: telemetry radio (FTDI / CP210x / CH340) or the Pixhawk's own USB cable."""
    try:
        from serial.tools import list_ports
    except ImportError:
        return []
    return [{"device": p.device, "name": p.description or p.device} for p in list_ports.comports() if p.vid is not None]


class Mav:
    """Read-only MAVLink link: we never send heartbeats, so we can't hide a dead GCS from the autopilot's failsafe.

    It never gives up: once Connect is pressed it keeps the port, and whenever no heartbeat has arrived for
    LOST_S seconds (radio out of range, USB radio reset, cable out) it closes and reopens the port, every
    LOST_S seconds, until the drone answers again or the user presses Disconnect. The last values stay on
    screen (marked lost) for the whole outage.
    """

    RNG_MAX = 7.0  # use the down rangefinder below this height, else height above home (same as the ground station)
    LOST_S = 3.0  # no heartbeat for this long = lost: reconnect

    def __init__(self):
        self.conn, self.port, self.baud, self.gen = None, "", 57600, 0
        self.active = False
        self.fields = ["alt", "volt"]
        self.sysid, self.vehicle, self.error = 0, "", ""
        self.last_hb = self.last_rx = 0.0
        self.reconnects = 0
        self.v: dict = {}

    @staticmethod
    def _open(port, baud):
        os.environ.setdefault("MAVLINK20", "1")
        from pymavlink import mavutil

        return mavutil.mavlink_connection(port, baud=baud, source_system=255, source_component=191)

    def connect(self, port: str, baud: int) -> bool:
        """Start the link and wait up to 5 s for the autopilot's heartbeat (the verification shown to the user).
        Without one the link still stays on and keeps retrying, so a drone powered on later is picked up."""
        self.close()
        self.port, self.baud, self.error, self.v = port, baud, "", {}
        self.sysid, self.vehicle, self.last_hb, self.last_rx, self.reconnects = 0, "", 0.0, 0.0, 0
        self.active = True
        threading.Thread(target=self._run, args=(self.gen,), daemon=True).start()
        deadline = time.time() + 5
        while time.time() < deadline and not self.last_hb:
            time.sleep(0.05)
        if not self.last_hb:
            self.error = self.error or (f"no heartbeat on {port} at {baud} baud yet, still trying: drone powered? right "
                                        f"baud (radio 57600, Pixhawk USB 115200)? Another program (QGC, Telemetry) holding the port?")
            return False
        return True

    def close(self):
        self.gen += 1  # tells the reader thread of the old link to stop
        self.active = False
        conn, self.conn = self.conn, None
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    def _request(self, conn):
        """Ask the autopilot to stream: everything at 4 Hz, position, attitude, height and battery faster."""
        from pymavlink import mavutil

        try:
            conn.mav.request_data_stream_send(self.sysid or 1, 1, mavutil.mavlink.MAV_DATA_STREAM_ALL, 4, 1)
            # GLOBAL_POSITION_INT, ATTITUDE, rangefinders, SYS_STATUS, HOME_POSITION
            for msg_id, hz in ((33, 10), (30, 10), (132, 10), (173, 10), (1, 2), (242, 0.5)):
                conn.mav.command_long_send(self.sysid or 1, 1, mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                           msg_id, int(1e6 / hz), 0, 0, 0, 0, 0)
        except Exception:
            pass

    def _drop(self, conn):
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _run(self, gen):
        conn, opened, last_req = None, 0.0, 0.0
        while self.gen == gen:
            now = time.time()
            lost = now - self.last_hb > self.LOST_S
            if conn is None or (lost and now - opened > self.LOST_S):
                if conn is not None and self.last_hb:
                    self.reconnects += 1
                    self.error = f"telemetry lost for {now - self.last_hb:.0f} s: reconnecting (attempt {self.reconnects})"
                self._drop(conn)
                conn = self.conn = None
                opened = now
                try:
                    conn = self._open(self.port, self.baud)
                except Exception as e:  # unplugged: try again in a second, for the whole flight
                    self.error = f"cannot open {self.port}: {e}; retrying" + (
                        f" (attempt {self.reconnects})" if self.last_hb else "")
                    time.sleep(1)
                    continue
                if self.gen != gen:  # disconnected meanwhile
                    self._drop(conn)
                    return
                self.conn = conn
                self._request(conn)
                last_req = now
            try:
                if self.port.startswith("/dev/") and not os.path.exists(self.port):
                    raise OSError(f"{self.port} unplugged")
                m = conn.recv_match(blocking=True, timeout=0.5)
            except Exception as e:  # USB unplugged / radio reset: reopen on the next loop
                self.error = f"link error: {e}; reconnecting"
                self._drop(conn)
                conn = self.conn = None
                time.sleep(1)
                continue
            now = time.time()
            if m is not None and m.get_type() != "BAD_DATA":
                self._update(m, now)
            if now - last_req > 10 and now - self.last_hb < self.LOST_S:  # re-ask: the autopilot forgets after a reboot
                last_req = now
                self._request(conn)
        self._drop(conn)

    def _update(self, m, now):
        from pymavlink import mavutil

        v, typ = self.v, m.get_type()
        self.last_rx = now
        if typ == "HEARTBEAT" and not self.sysid and m.type != mavutil.mavlink.MAV_TYPE_GCS \
                and m.autopilot != mavutil.mavlink.MAV_AUTOPILOT_INVALID:
            self.sysid = m.get_srcSystem()  # first autopilot we hear is the one we follow
            self.vehicle = mavutil.mavlink.enums["MAV_TYPE"][m.type].name.replace("MAV_TYPE_", "").title()
        if not self.sysid or m.get_srcSystem() != self.sysid:
            return
        if typ == "HEARTBEAT":
            if m.type == mavutil.mavlink.MAV_TYPE_GCS:
                return
            self.last_hb, self.error = now, ""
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
            v["roll"], v["pitch"] = math.degrees(m.roll), math.degrees(m.pitch)
            v["yaw"] = math.degrees(m.yaw) % 360
        elif typ == "HOME_POSITION":
            if m.latitude or m.longitude:
                v["home"] = [m.latitude / 1e7, m.longitude / 1e7]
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
        elif typ == "RANGEFINDER":
            v["rng"], v["rng_t"] = m.distance, now
        # height above ground: down rangefinder while it is fresh and in range, else height above home (baro/EKF)
        if v.get("rng") is not None and now - v.get("rng_t", 0) < 1.0 and v["rng"] < self.RNG_MAX:
            v["alt"], v["alt_src"] = v["rng"], "rangefinder"
        elif "rel_alt" in v:
            v["alt"], v["alt_src"] = v["rel_alt"], "above home"

    def state(self):
        now = time.time()
        connected = self.active and now - self.last_hb < self.LOST_S
        return {"on": self.active, "connected": connected, "port": self.port, "baud": self.baud,
                "sysid": self.sysid, "vehicle": self.vehicle, "error": self.error, "reconnects": self.reconnects,
                "hb_age": round(now - self.last_hb, 1) if self.last_hb else None,
                "fields": self.fields, "values": {k: v for k, v in self.v.items() if k not in ("rng_t", "pos_t")}}


# ------------------------------------------------------------------ satellite map tiles for the flight view
# Same files as the ground station's offline maps (ground_station/tools/prefetch_tiles.py, Esri World Imagery,
# zoom 14-19). A missing tile is fetched once when online and saved there, so it also works offline next time.
TILE_DIR = os.path.join(os.path.dirname(HERE), "ground_station", "tiles")
TILE_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
_tile_fail: dict = {}  # key -> time of the last failed download (offline: don't retry every frame)


def map_tile(z: int, x: int, y: int) -> tuple[bytes, str] | None:
    if not (0 <= z <= 20 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return None
    for ext, ctype in (("jpg", "image/jpeg"), ("png", "image/png")):
        f = os.path.join(TILE_DIR, str(z), str(x), f"{y}.{ext}")
        if os.path.exists(f):
            with open(f, "rb") as fh:
                return fh.read(), ctype
    key = (z, x, y)
    if time.time() - _tile_fail.get(key, 0) < 120:
        return None
    try:
        import urllib.request

        req = urllib.request.Request(TILE_URL.format(z=z, x=x, y=y), headers={"User-Agent": "teammars-vision-tilecache/1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = resp.read()
        f = os.path.join(TILE_DIR, str(z), str(x), f"{y}.jpg")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f + ".tmp", "wb") as fh:
            fh.write(data)
        os.replace(f + ".tmp", f)
        return data, "image/jpeg"
    except Exception:
        _tile_fail[key] = time.time()
        return None


# ------------------------------------------------------------------ 3D flight path (works without any camera)
class Flight:
    """Records the drone's path while a flight runs, plus points the crew marks with a note.

    Positions are metres east (x), north (y) and up (z) of the origin: the autopilot's home (where RTL goes)
    if it is known at Start, else the first GPS position. z is the same height as the feed overlay
    (rangefinder low down, else height above home). Saved to flights/ after every change, so a crash
    or a closed laptop loses nothing; the last flight is reloaded when Vision starts.
    """

    MIN_STEP_M, MAX_GAP_S = 0.3, 1.0  # new path point after this much movement, or at least once a second

    def __init__(self, mav: Mav, folder: str):
        self.mav, self.folder = mav, folder
        self.lock = threading.Lock()
        self.active, self.t0, self.t_end, self.file = False, 0.0, 0.0, ""
        self.origin, self.points, self.markers, self.next_id = None, [], [], 1
        self._load_last()
        threading.Thread(target=self._run, daemon=True).start()

    # -- geometry
    @staticmethod
    def to_xy(origin, lat, lon):
        x = (lon - origin[1]) * 111320.0 * math.cos(math.radians(origin[0]))
        y = (lat - origin[0]) * 110540.0
        return x, y

    def drone(self):
        """Current (or last known) drone position in this flight's frame, or None without a GPS position."""
        v = self.mav.v
        if "lat" not in v:
            return None
        origin = self.origin or v.get("home") or [v["lat"], v["lon"]]
        x, y = self.to_xy(origin, v["lat"], v["lon"])
        return {"x": round(x, 2), "y": round(y, 2), "z": round(v.get("alt") or 0.0, 2), "yaw": v.get("yaw", v.get("hdg")),
                "lat": v["lat"], "lon": v["lon"], "age": round(time.time() - v.get("pos_t", 0), 1)}

    # -- actions
    def start(self):
        with self.lock:
            v = self.mav.v
            self.origin = v.get("home") or ([v["lat"], v["lon"]] if "lat" in v else None)
            self.active, self.t0, self.t_end = True, time.time(), 0.0
            self.points, self.markers, self.next_id = [], [], 1
            os.makedirs(self.folder, exist_ok=True)
            self.file = os.path.join(self.folder, time.strftime("flight_%Y-%m-%d_%H-%M-%S.json"))
            self._save()

    def stop(self):
        with self.lock:
            self.active, self.t_end = False, time.time()
            self._save()

    def mark(self, note: str, at=None):
        """Mark the drone's position now, or a point of the path (index into points)."""
        with self.lock:
            if at is not None:
                if not (isinstance(at, int) and 0 <= at < len(self.points)):
                    return None
                t, x, y, z = self.points[at]
            else:
                d = self.drone()
                if d is None:
                    return None
                t, x, y, z = time.time(), d["x"], d["y"], d["z"]
            if self.origin is None and "lat" in self.mav.v:
                self.origin = self.mav.v.get("home") or [self.mav.v["lat"], self.mav.v["lon"]]
            m = {"id": self.next_id, "t": round(t, 1), "x": x, "y": y, "z": z, "note": note[:500]}
            if self.origin:
                m["lat"] = round(self.origin[0] + y / 110540.0, 7)
                m["lon"] = round(self.origin[1] + x / (111320.0 * math.cos(math.radians(self.origin[0]))), 7)
            self.next_id += 1
            self.markers.append(m)
            self._save()
            return m

    def edit(self, mid, note=None, delete=False):
        with self.lock:
            for m in self.markers:
                if m["id"] == mid:
                    if delete:
                        self.markers.remove(m)
                    else:
                        m["note"] = str(note or "")[:500]
                    self._save()
                    return True
        return False

    # -- recording
    def _run(self):
        last_save = 0.0
        while True:
            time.sleep(0.2)
            d = self.drone()
            if not self.active or d is None or d["age"] > 2:  # no fresh position: nothing new to draw
                continue
            with self.lock:
                if self.origin is None:  # GPS came after Start
                    v = self.mav.v
                    self.origin = v.get("home") or [v["lat"], v["lon"]]
                    d = self.drone()
                now = time.time()
                p = self.points[-1] if self.points else None
                if p is None or now - p[0] > self.MAX_GAP_S or \
                        math.dist((p[1], p[2], p[3]), (d["x"], d["y"], d["z"])) > self.MIN_STEP_M:
                    self.points.append([round(now, 1), d["x"], d["y"], d["z"]])
                if now - last_save > 5:
                    last_save = now
                    self._save()

    def _save(self):
        if not self.file:
            return
        data = {"started": self.t0, "ended": self.t_end, "origin": self.origin, "points": self.points,
                "markers": self.markers, "next_id": self.next_id}
        tmp = self.file + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self.file)  # never a half-written file
        except OSError as e:
            print("Vision: could not save the flight:", e, flush=True)

    def _load_last(self):
        try:
            files = sorted(glob.glob(os.path.join(self.folder, "flight_*.json")))
            if not files:
                return
            with open(files[-1]) as f:
                d = json.load(f)
            self.file, self.t0, self.t_end = files[-1], d.get("started", 0), d.get("ended", 0) or time.time()
            self.origin, self.points, self.markers = d.get("origin"), d.get("points", []), d.get("markers", [])
            self.next_id = d.get("next_id", len(self.markers) + 1)
        except (OSError, ValueError) as e:
            print("Vision: last flight not loaded:", e, flush=True)

    def state(self, since=0):
        with self.lock:
            home = None
            if self.origin and self.mav.v.get("home"):
                hx, hy = self.to_xy(self.origin, *self.mav.v["home"])
                home = {"x": round(hx, 2), "y": round(hy, 2)}
            elif self.origin:
                home = {"x": 0.0, "y": 0.0}
            v = self.mav.v
            frame = self.origin or v.get("home") or ([v["lat"], v["lon"]] if "lat" in v else None)
            return {"active": self.active, "t0": self.t0, "t_end": self.t_end, "origin": self.origin, "home": home,
                    "frame": frame,  # lat/lon of x=0, y=0 for every position in this answer (the map needs it)
                    "n": len(self.points), "points": self.points[since:] if since <= len(self.points) else self.points,
                    "markers": self.markers, "drone": self.drone(), "file": os.path.basename(self.file),
                    "home_is_autopilot": bool(self.mav.v.get("home"))}


# ------------------------------------------------------------------ AI
class Yolo:
    """One model shared by all feeds (the CPU is shared anyway); loaded on first use."""

    model = None
    lock = threading.Lock()
    weights = "yolo11n.pt"
    conf = 0.35
    imgsz = 480

    @classmethod
    def detect(cls, frame):
        with cls.lock:
            if cls.model is None:
                from ultralytics import YOLO

                local = os.path.join(HERE, cls.weights)
                cls.model = YOLO(local if os.path.exists(local) else cls.weights)  # bare name: downloaded once
            res = cls.model.predict(frame, conf=cls.conf, imgsz=cls.imgsz, verbose=False)[0]
        h, w = frame.shape[:2]
        dets, counts = [], {}
        for box in res.boxes:
            x1, y1, x2, y2 = (float(v) for v in box.xyxy[0])
            name = res.names[int(box.cls[0])]
            counts[name] = counts.get(name, 0) + 1
            dets.append((x1 / w, y1 / h, x2 / w, y2 / h, f"{name} {float(box.conf[0]):.2f}"))
        return dets, ", ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "no objects"


class Motion:
    def __init__(self):
        self.bg = cv2.createBackgroundSubtractorMOG2(history=200, varThreshold=32, detectShadows=False)

    def detect(self, frame):
        small = cv2.resize(frame, (480, max(1, 480 * frame.shape[0] // frame.shape[1])))
        mask = cv2.morphologyEx(self.bg.apply(small), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        h, w = small.shape[:2]
        dets = []
        for c in contours:
            if cv2.contourArea(c) >= w * h * 0.002:
                x, y, bw, bh = cv2.boundingRect(c)
                dets.append((x / w, y / h, (x + bw) / w, (y + bh) / h, ""))
        return dets, f"{len(dets)} moving"


def edges(frame):
    e = cv2.Canny(cv2.GaussianBlur(frame, (5, 5), 0), 60, 140)
    out = frame // 3
    out[e > 0] = SNOW
    return out


def draw(frame, dets):
    h, w = frame.shape[:2]
    t = max(2, h // 360)
    fs = max(0.5, h / 900)
    for x1, y1, x2, y2, label in dets:
        p1, p2 = (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h))
        cv2.rectangle(frame, p1, p2, PURPLE, t)
        if label:
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, fs, 1)
            y = max(p1[1], th + 8)
            cv2.rectangle(frame, (p1[0], y - th - 8), (p1[0] + tw + 8, y), PURPLE, -1)
            cv2.putText(frame, label, (p1[0] + 4, y - 5), cv2.FONT_HERSHEY_SIMPLEX, fs, SNOW, 1, cv2.LINE_AA)
    return frame


# ------------------------------------------------------------------ one camera feed
class Feed:
    def __init__(self, fid: str, source: str, mode: str, name: str):
        self.id, self.source, self.src, self.name = fid, source, parse_source(source), name
        self.mode, self.size = mode, "720"
        self.running = True
        self.frame, self.seq, self.cam_fps, self.connected = None, 0, 0.0, False
        self.new_frame = threading.Condition()
        self.dets, self.det_time, self.info, self.ai_ms, self.error = [], 0.0, "", 0.0, ""
        self.jpeg, self.out_fps, self.clients = None, 0.0, 0
        self.clients_lock = threading.Lock()
        self.new_jpeg = threading.Condition()
        self.cam_gen, self.restarts, self.frame_t, self.restart_t, self.why = 0, 0, 0.0, time.time(), ""
        threading.Thread(target=self._read, args=(0,), daemon=True).start()
        for fn in (self._detect, self._encode, self._watch):
            threading.Thread(target=fn, daemon=True).start()

    FROZEN_S = 3.0  # no new frame for this long: reopen the camera

    def restart(self, why="reconnect pressed"):
        """Reopen the camera on a fresh reader. A reader stuck inside a frozen driver is abandoned; it releases
        the device when its read returns, and the new reader keeps retrying until it can open it."""
        self.restarts += 1
        self.why, self.restart_t, self.connected = why, time.time(), False
        self.cam_gen += 1
        print(f"Vision: {self.id}: reconnecting camera ({why})", flush=True)
        threading.Thread(target=self._read, args=(self.cam_gen,), daemon=True).start()

    def _watch(self):
        while self.running:
            time.sleep(0.5)
            if time.time() - max(self.frame_t, self.restart_t) > self.FROZEN_S:
                self.restart(f"no picture for {self.FROZEN_S:.0f} s")

    def state(self):
        h, w = self.frame.shape[:2] if self.frame is not None else (0, 0)
        return {"id": self.id, "name": self.name, "source": self.source, "mode": self.mode, "size": self.size,
                "connected": self.connected, "res": [w, h], "cam_fps": round(self.cam_fps, 1),
                "out_fps": round(self.out_fps, 1), "ai_ms": round(self.ai_ms), "info": self.info,
                "error": self.error, "clients": self.clients, "restarts": self.restarts, "why": self.why,
                "cam_gen": self.cam_gen, "frame_age": round(time.time() - self.frame_t, 1) if self.frame_t else None}

    def stop(self):
        self.running = False
        with self.new_frame:
            self.new_frame.notify_all()

    def _read(self, gen):
        cap, last = None, time.time()
        while self.running and gen == self.cam_gen:
            if self.src == "test":
                frame = test_frame(time.time())
                time.sleep(max(0.0, 1 / 30 - (time.time() - last)))
            else:
                if cap is None or not cap.isOpened():
                    self.connected = False
                    cap = open_capture(self.src)
                    if not cap.isOpened():
                        time.sleep(2)  # camera not up yet: retry
                        continue
                ok, frame = cap.read()
                if not ok or frame is None:
                    cap.release()
                    cap = None
                    continue
            if gen != self.cam_gen:  # replaced while this read hung
                break
            now = time.time()
            self.cam_fps = 0.9 * self.cam_fps + 0.1 / max(now - last, 1e-3)
            last = self.frame_t = now
            with self.new_frame:
                self.frame, self.connected = frame, True
                self.seq += 1
                self.new_frame.notify_all()
        if cap is not None:
            cap.release()

    def _wait_frame(self, seen):
        with self.new_frame:
            self.new_frame.wait_for(lambda: self.seq != seen or not self.running, timeout=1.0)
            return self.frame, self.seq

    def _detect(self):
        seen, motion = 0, None
        while self.running:
            mode = self.mode
            if mode not in ("yolo", "motion"):
                self.dets, self.info, self.ai_ms, motion = [], "", 0.0, None
                time.sleep(0.1)
                continue
            frame, seen2 = self._wait_frame(seen)
            if frame is None or seen2 == seen:
                continue
            seen = seen2
            t0 = time.time()
            try:
                if mode == "yolo":
                    dets, info = Yolo.detect(frame)
                else:
                    motion = motion or Motion()
                    dets, info = motion.detect(frame)
                self.error = ""
            except Exception as e:  # e.g. ultralytics missing: keep the video, show why
                self.error = f"{mode}: {type(e).__name__}: {e}"
                self.mode = "off"
                continue
            if self.mode == mode:
                self.dets, self.info, self.det_time = dets, info, time.time()
                self.ai_ms = 0.8 * self.ai_ms + 0.2 * (time.time() - t0) * 1000

    def render(self, frame, height):
        """Frame as viewers see it: resized, AI overlay. Boxes older than 1 s are dropped."""
        h, w = frame.shape[:2]
        if height and height < h:
            # sizes in multiples of 16: some GPU JPEG decoders in browsers mis-decode odd sizes
            nh, nw = height // 16 * 16, int(w * height / h) // 16 * 16
            frame = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        else:
            frame = frame.copy()
        if self.mode == "edges":
            frame = edges(frame)
        elif self.mode in ("yolo", "motion") and time.time() - self.det_time < 1.0:
            draw(frame, self.dets)
        return frame

    def _encode(self):
        seen, last = 0, time.time()
        while self.running:
            frame, seen2 = self._wait_frame(seen)
            if frame is None or seen2 == seen or self.clients == 0:
                if self.clients == 0:
                    self.out_fps = 0.0
                    time.sleep(0.05)
                continue
            seen = seen2
            now = time.time()
            if now - last < 0.8 / MAX_FPS:  # camera faster than ~30 fps: skip this frame
                continue
            self.out_fps = 0.9 * self.out_fps + 0.1 / max(now - last, 1e-3)
            last = now
            ok, jpg = cv2.imencode(".jpg", self.render(frame, SIZES[self.size]), [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                with self.new_jpeg:
                    self.jpeg = jpg.tobytes()
                    self.new_jpeg.notify_all()

    def snapshot(self) -> bytes | None:
        frame = self.frame
        if frame is None:
            return None
        ok, jpg = cv2.imencode(".jpg", self.render(frame, 0), [cv2.IMWRITE_JPEG_QUALITY, 95])
        return jpg.tobytes() if ok else None


# ------------------------------------------------------------------ server
class Vision:
    def __init__(self, port: int, default_mode: str):
        self.port, self.default_mode = port, default_mode
        self.feeds: dict[str, Feed] = {}
        self.lock = threading.Lock()
        self.net_count = 0
        self.mav = Mav()
        self.flight = Flight(self.mav, os.path.join(HERE, "flights"))

    def start(self, source: str, mode: str | None = None) -> Feed:
        src = parse_source(source)
        with self.lock:
            for f in self.feeds.values():
                if f.src == src:
                    return f
            if isinstance(src, int):
                fid, name = f"video{src}", device_name(src)
            elif src == "test":
                fid, name = "test", "Test pattern"
            else:
                self.net_count += 1
                fid, name = f"net{self.net_count}", src
            f = self.feeds[fid] = Feed(fid, str(src), mode if mode in MODES else self.default_mode, name)
            print(f"Vision: started {fid} ({name}) -> http://localhost:{self.port}/cam/{fid}", flush=True)
            return f

    def stop(self, fid: str):
        with self.lock:
            f = self.feeds.pop(fid, None)
        if f:
            f.stop()

    def state(self):
        return {"feeds": [f.state() for f in list(self.feeds.values())], "urls": lan_urls(self.port),
                "port": self.port, "telemetry_url": telemetry_camera1_url(), "mavlink": self.mav.state(),
                "telem_fields": TELEM_FIELDS}


def make_handler(app: Vision):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _local(self):
            return self.client_address[0] in ("127.0.0.1", "::1", "::ffff:127.0.0.1")

        def _send(self, code, body: bytes, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj).encode())

        def _file(self, name):
            with open(os.path.join(WEB, name), "rb") as fh:
                self._send(200, fh.read(), "text/html; charset=utf-8")

        def _stream(self, feed: Feed):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            with feed.clients_lock:
                feed.clients += 1
            last = None
            try:
                while feed.running:
                    with feed.new_jpeg:
                        feed.new_jpeg.wait_for(lambda: feed.jpeg is not last or not feed.running, timeout=1.0)
                        jpg = feed.jpeg
                    if jpg is None or jpg is last:
                        continue
                    last = jpg  # a slow viewer skips frames instead of falling behind
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpg)
                                     + jpg + b"\r\n")
            except OSError:
                pass
            finally:
                with feed.clients_lock:
                    feed.clients -= 1

        def do_GET(self):
            path = self.path.split("?")[0].rstrip("/") or "/"
            parts = path.strip("/").split("/")
            if path == "/":
                return self._file("index.html")
            if path == "/api/state":
                return self._json(dict(app.state(), local=self._local()))
            if path == "/api/devices":
                if not self._local():
                    return self._json([])
                skip = {f.src for f in app.feeds.values() if isinstance(f.src, int)}
                return self._json(probe_devices(skip))
            if parts[0] == "tiles" and len(parts) == 4 and all(p.removesuffix(".jpg").removesuffix(".png").isdigit() for p in parts[1:]):
                t = map_tile(*(int(p.removesuffix(".jpg").removesuffix(".png")) for p in parts[1:]))
                if not t:
                    return self.send_error(404, "tile not downloaded (run ground_station/tools/prefetch_tiles.py online)")
                self.send_response(200)
                self.send_header("Content-Type", t[1])
                self.send_header("Content-Length", str(len(t[0])))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                return self.wfile.write(t[0])
            if path == "/flight":
                return self._file("flight.html")
            if path == "/api/flight":
                q = self.path.split("?", 1)[1] if "?" in self.path else ""
                since = int(q[6:]) if q.startswith("since=") and q[6:].isdigit() else 0
                return self._json(dict(app.flight.state(since), mav=app.mav.state(), local=self._local()))
            if path == "/api/telemetry":  # polled 5x a second by the viewers' overlay
                return self._json(app.mav.state())
            if path == "/api/serial":
                return self._json(serial_ports() if self._local() else [])
            if path == "/stream.mjpg":
                feed = next(iter(app.feeds.values()), None)
                return self._stream(feed) if feed else self.send_error(404, "no camera running")
            if parts[0] == "cam" and len(parts) >= 2:
                feed = app.feeds.get(parts[1])
                if len(parts) == 2:
                    return self._file("viewer.html")
                if feed is None:
                    return self.send_error(404, "camera not running")
                if parts[2] == "stream.mjpg":
                    return self._stream(feed)
                if parts[2] == "snapshot.jpg":
                    jpg = feed.snapshot()
                    return self._send(200, jpg, "image/jpeg") if jpg else self.send_error(503, "no picture yet")
            self.send_error(404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._json({"error": "bad JSON"}, 400)
            parts = self.path.split("?")[0].strip("/").split("/")
            if parts[:2] == ["api", "feed"] and len(parts) == 3:  # settings: any viewer may change them
                feed = app.feeds.get(parts[2])
                if feed is None:
                    return self._json({"error": "camera not running"}, 404)
                if body.get("mode") in MODES:
                    feed.mode, feed.error = body["mode"], ""
                if body.get("size") in SIZES:
                    feed.size = body["size"]
                if body.get("restart"):
                    feed.restart()
                return self._json(feed.state())
            if parts == ["api", "flight"]:  # marking points: any laptop; starting / stopping a flight: the host only
                act = body.get("action")
                if act == "mark":
                    at = body.get("at")
                    m = app.flight.mark(str(body.get("note", "")), at if isinstance(at, int) else None)
                    return self._json(m) if m else self._json({"error": "no GPS position to mark yet"}, 409)
                if act in ("note", "delete"):
                    ok = app.flight.edit(body.get("id"), body.get("note"), delete=act == "delete")
                    return self._json({"ok": ok}, 200 if ok else 404)
                if act in ("start", "stop"):
                    if not self._local():
                        return self._json({"error": "start and stop the flight on the laptop that runs Vision"}, 403)
                    app.flight.start() if act == "start" else app.flight.stop()
                    return self._json({"ok": True})
                return self._json({"error": "unknown action"}, 400)
            if not self._local():  # starting, stopping and quitting only on the host laptop
                return self._json({"error": "only on the laptop that runs Vision"}, 403)
            if parts == ["api", "start"] and str(body.get("source", "")).strip():
                return self._json(app.start(str(body["source"]), body.get("mode")).state())
            if parts == ["api", "mavlink"]:
                if "fields" in body:
                    app.mav.fields = [f for f in TELEM_FIELDS if f in (body["fields"] or [])]
                if body.get("disconnect"):
                    app.mav.close()
                elif str(body.get("port", "")).strip():
                    try:
                        baud = int(body.get("baud") or 57600)
                    except (TypeError, ValueError):
                        return self._json({"error": "bad baud"}, 400)
                    if baud not in BAUDS:
                        return self._json({"error": "bad baud"}, 400)
                    app.mav.connect(str(body["port"]).strip(), baud)
                return self._json(app.mav.state())
            if parts[:2] == ["api", "stop"] and len(parts) == 3:
                app.stop(parts[2])
                return self._json({"ok": True})
            if parts == ["api", "quit"]:
                self._json({"ok": True})
                threading.Timer(0.3, lambda: os._exit(0)).start()
                return
            self._json({"error": "unknown request"}, 404)

    return H


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", action="append", default=[], help="start this camera now: USB number, /dev/videoN, URL, file or 'test' (repeatable)")
    ap.add_argument("--mode", choices=MODES, default="yolo", help="AI mode for new feeds")
    ap.add_argument("--model", default=Yolo.weights, help="YOLO weights")
    ap.add_argument("--conf", type=float, default=Yolo.conf)
    ap.add_argument("--imgsz", type=int, default=Yolo.imgsz, help="YOLO input size (smaller = faster)")
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = reachable from other laptops")
    ap.add_argument("--port", type=int, default=8090)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    Yolo.weights, Yolo.conf, Yolo.imgsz = a.model, a.conf, a.imgsz

    app = Vision(a.port, a.mode)
    try:
        server = ThreadingHTTPServer((a.host, a.port), make_handler(app))
    except OSError:
        # already running (second click on the dock icon): just show it
        print(f"Vision is already running on port {a.port}; opening it.")
        if not a.no_browser:
            webbrowser.open(f"http://localhost:{a.port}/")
        return
    server.daemon_threads = True
    first = None
    for s in a.source:
        first = first or app.start(s)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://localhost:{a.port}/" + (f"cam/{first.id}" if first else "")
    print(f"Vision: {url}   network: {', '.join(lan_urls(a.port)) or 'no network'}", flush=True)
    if not a.no_browser:
        webbrowser.open(url)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        pass
    os._exit(0)  # don't wait for camera threads (avoids the "exception not rethrown" abort)


if __name__ == "__main__":
    main()
