"""Telemetry hub (runs on the PILOT laptop, which has the 433 MHz USB radio).

* reads MAVLink from the radio (auto-reconnects if the USB cable is pulled)
* forwards every packet both ways to QGroundControl / Mission Planner over UDP,
  so QGC keeps working exactly as before
* builds the pilot numbers: altitude, yaw from takeoff, distance home, speed,
  battery, prearm warnings, flight mode, GPS, TELEM3 sensor values, trail
* keeps the user's map markers (saved to disk, survive restarts)
* sends a compact state to the other three laptops 10x a second
* logs a .tlog (open in Mission Planner/QGC later) and a CSV per flight
"""
import csv
import json
import math
import os
import socket
import struct
import threading
import time

from . import config as C

os.environ.setdefault("MAVLINK20", "1")
from pymavlink import mavutil  # noqa: E402

FT = 3.28084
# resting LiPo volts per cell -> % (rough curve; under load it reads low, which errs on the safe side)
LIPO = ((3.30, 0), (3.50, 5), (3.60, 15), (3.70, 30), (3.75, 40), (3.80, 50), (3.90, 65), (4.00, 80), (4.10, 90), (4.20, 100))


def lipo_pct(volt, cells):
    v = volt / cells
    if v <= LIPO[0][0]:
        return 0
    for (v0, p0), (v1, p1) in zip(LIPO, LIPO[1:]):
        if v <= v1:
            return round(p0 + (p1 - p0) * (v - v0) / (v1 - v0))
    return 100



def haversine(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.degrees(math.atan2(y, x)) % 360


def find_radio():
    """Pick the USB serial port of the telemetry radio (FTDI / CP210x / CH340)."""
    from . import tp
    if tp:
        return tp.find_radio()   # same rules, plus the right device name on each OS
    try:
        from serial.tools import list_ports
    except ImportError:
        return None
    ports = list(list_ports.comports())
    usb = [p for p in ports if p.vid is not None]
    known = [p for p in usb if p.vid in (0x0403, 0x10C4, 0x1A86, 0x067B)]
    # skip the Pixhawk's own USB (3D Robotics/ArduPilot VIDs) so a plugged-in
    # flight controller is not mistaken for the radio
    known = known or [p for p in usb if p.vid not in (0x26AC, 0x1209, 0x2DAE, 0x3162)]
    # no radio: the Pixhawk's own USB cable also carries MAVLink (bench testing)
    known = known or [p for p in usb if p.vid in (0x26AC, 0x1209, 0x2DAE, 0x3162)]
    return known[0].device if known else None


def port_users(dev):
    """Names of other programs that have this serial port open (Linux; e.g. QGC auto-connected to it)."""
    from . import tp
    if tp:
        return tp.port_users(dev)
    try:
        real, me = os.path.realpath(dev), os.getpid()
        pids = [p for p in os.listdir("/proc") if p.isdigit() and int(p) != me]
    except OSError:
        return []
    names = set()
    for pid in pids:
        try:
            if any(os.path.realpath("/proc/%s/fd/%s" % (pid, fd)) == real for fd in os.listdir("/proc/%s/fd" % pid)):
                with open("/proc/%s/comm" % pid) as f:
                    names.add(f.read().strip())
        except OSError:
            continue
    return sorted(names)


class Hub:
    def __init__(self, cfg, net=None):
        self.cfg, self.net = cfg, net
        t = cfg["telemetry"]
        self.sysid = t.get("autopilot_sysid", 1)
        self.rng_max = t.get("use_rangefinder_below_m", 7.0)
        self.lock = threading.Lock()
        self.conn = None
        self.dev = None
        self.s = self._blank()
        self.trail = []
        self.markers_path = os.path.join(C.data_dir(cfg), "markers.json")
        self.markers = self._load_markers()
        self.statustext = []       # recent [t, severity, text]
        self.prearm = {}           # text -> last time seen
        self.sensors = {}          # name -> [value, t]
        self.p0 = None             # BME280 reference pressure (hPa) for BALT, re-zeroed at arming
        self.rx_count = 0
        self.bad_count = 0
        self.reconnects = 0
        self.hb_seen = set()       # (sysid, compid) of every vehicle heartbeat, to explain a sysid mismatch
        self.last_rx = 0.0
        self.last_hb = 0.0
        self.qgc = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.qgc.bind(("0.0.0.0", 0))
        self.qgc.settimeout(0.2)
        self.qgc_targets = []
        for a in t.get("qgc_forward", []):
            h, p = a.rsplit(":", 1)
            self.qgc_targets.append((h, int(p)))
        self.flight = None         # per-flight logs
        self._stop = False

    def _blank(self):
        return {"armed": False, "mode": "-", "alt_m": None, "alt_src": "-", "rel_alt_m": None,
                "rng_m": None, "yaw": None, "yaw_rel": None, "roll": None, "pitch": None,
                "rates": [0, 0, 0], "gs": None, "climb": None, "volt": None, "curr": None,
                "batt_pct": None, "lat": None, "lon": None, "fix": 0, "sats": 0, "hdop": None,
                "home": None, "takeoff_yaw": None, "dist_home": None, "bearing_home": None,
                "radio": None, "flight_time": 0, "arm_t": None, "ekf_ok": None}

    # ------------------------------------------------------------ markers
    def _load_markers(self):
        try:
            with open(self.markers_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def _save_markers(self):
        tmp = self.markers_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.markers, f, indent=1)
        os.replace(tmp, self.markers_path)

    def add_marker(self, lat, lon, label=""):
        with self.lock:
            n = max([m["id"] for m in self.markers] + [0]) + 1
            self.markers.append({"id": n, "lat": float(lat), "lon": float(lon),
                                 "label": str(label)[:40] or "M%d" % n, "t": time.time()})
            self._save_markers()
            return n

    def del_marker(self, mid):
        with self.lock:
            self.markers = [m for m in self.markers if m["id"] != int(mid)]
            self._save_markers()

    def clear_markers(self):
        with self.lock:
            self.markers = []
            self._save_markers()

    # ------------------------------------------------------------ radio link
    def _open(self):
        dev = self.cfg["telemetry"].get("device", "auto")
        if dev == "auto":
            dev = find_radio()
            if not dev:
                self.s["link_err"] = "no radio found: plug in the 433 MHz USB radio (or the Pixhawk USB cable)"
                return False
        try:
            if dev.startswith(("udp", "tcp")):
                conn = mavutil.mavlink_connection(dev, source_system=255, source_component=190)
            else:
                conn = mavutil.mavlink_connection(dev, baud=self.cfg["telemetry"].get("baud", 57600),
                                                  source_system=255, source_component=190)
        except Exception as e:
            self.s["link_err"] = str(e)
            return False
        self.conn, self.dev = conn, dev
        print("telemetry: opened", dev)
        return True

    def _request_streams(self):
        """Ask ArduPilot to stream data (needed when QGC/MP is not the one asking)."""
        c = self.conn
        try:
            c.mav.request_data_stream_send(self.sysid, 1, mavutil.mavlink.MAV_DATA_STREAM_ALL, 5, 1)
            # the pilot-critical ones faster: ATTITUDE, GLOBAL_POSITION_INT, VFR_HUD, rangefinders at 10 Hz
            # (~1.3 kB/s of the ~5.7 kB/s a 57600 baud link carries)
            for msg_id, hz in ((30, 10), (33, 10), (74, 10), (132, 10), (173, 10),
                               (242, 0.5), (147, 1), (251, 2)):  # HOME, BATTERY, NAMED_VALUE_FLOAT
                c.mav.command_long_send(self.sysid, 1, mavutil.mavlink.MAV_CMD_SET_MESSAGE_INTERVAL, 0,
                                        msg_id, int(1e6 / hz), 0, 0, 0, 0, 0)
        except Exception:
            pass

    def run(self):
        threading.Thread(target=self._uplink, daemon=True).start()
        threading.Thread(target=self._publisher, daemon=True).start()
        last_req = last_gcs_hb = last_diag = last_reopen = 0.0
        seen = (0, 0)
        while not self._stop:
            if self.conn is None:
                if not self._open():
                    time.sleep(1.0)
                    continue
            try:
                m = self.conn.recv_msg()
            except Exception as e:
                print("telemetry: link error, reopening:", e)
                try:
                    self.conn.close()
                except Exception:
                    pass
                self.conn = None
                time.sleep(0.5)
                continue
            now = time.time()
            if m is None:
                time.sleep(0.005)
            else:
                self._forward(m, now)
                if m.get_type() != "BAD_DATA":
                    with self.lock:
                        self._update(m, now)
                else:
                    self.bad_count += 1
            if now - last_gcs_hb > 1.0:
                last_gcs_hb = now
                try:
                    self.conn.mav.heartbeat_send(mavutil.mavlink.MAV_TYPE_GCS,
                                                 mavutil.mavlink.MAV_AUTOPILOT_INVALID, 0, 0, 0)
                except Exception:
                    pass
            if now - last_diag > 5.0:
                self.s["link_err"] = self._diagnose(now, self.rx_count - seen[0], self.bad_count - seen[1])
                last_diag, seen = now, (self.rx_count, self.bad_count)
            if now - last_req > 10.0 and self.last_hb and now - self.last_hb < 3:
                last_req = now
                self._request_streams()
            # heartbeats stopped for 3 s (out of range, USB radio hung): reopen the port every 3 s until they
            # come back; the screens keep the last values meanwhile
            if self.last_hb and now - self.last_hb > 3 and now - last_reopen > 3 and not str(self.dev).startswith(("udp", "tcp")):
                last_reopen = now
                self.reconnects += 1
                print("telemetry: no heartbeat for %.0f s, reopening %s (attempt %d)" % (now - self.last_hb, self.dev, self.reconnects))
                try:
                    self.conn.close()
                except Exception:
                    pass
                self.conn = None
                continue
            # serial device vanished (USB unplugged) -> reopen
            if self.last_rx and now - self.last_rx > 5 and not str(self.dev).startswith("udp"):
                if not os.path.exists(str(self.dev)) and not str(self.dev).upper().startswith("COM"):
                    print("telemetry: device gone, reopening")
                    self.conn = None
                    self.last_rx = 0

    def _batt(self, fc_pct):
        """The FC counts down from 100 % at power-on by current; with no current reading it stays at 100 %.
        So take the lower of that and the voltage-based estimate."""
        s, cells = self.s, self.cfg["telemetry"].get("battery_cells")
        pcts = ([fc_pct] if fc_pct != -1 else []) + ([lipo_pct(s["volt"], cells)] if cells and s["volt"] else [])
        if pcts:
            s["batt_pct"] = min(pcts)

    def _diagnose(self, now, good, bad):
        """Why the pilot sees no data, in words for the screen (None while heartbeats arrive)."""
        if self.last_hb and now - self.last_hb < 3:
            return None
        serial = not str(self.dev).startswith(("udp", "tcp"))
        users = port_users(self.dev) if serial else []
        if users:
            return "%s also has %s open: close it, or turn off its serial auto-connect (it gets the data over UDP 14550)" % (
                ", ".join(users), self.dev)
        if self.reconnects and self.last_hb:
            return "no heartbeat for %.0f s: reconnecting every 3 s (attempt %d)" % (now - self.last_hb, self.reconnects)
        if bad > 10 and bad > good:
            return "garbled data on %s: wrong baud (config %s; ArduPilot SERIAL1_BAUD 57 = 57600)?" % (
                self.dev, self.cfg["telemetry"].get("baud", 57600))
        others = sorted(sid for sid, comp in self.hb_seen if sid != self.sysid)
        if others:
            return "heartbeat from system %s but config.json autopilot_sysid is %d" % (others[0], self.sysid)
        if good == 0:
            return "no data on %s: drone powered? radios paired (both LEDs solid green)?" % self.dev
        return "data on %s but no heartbeat from the autopilot" % self.dev

    def _forward(self, m, now):
        buf = m.get_msgbuf()
        if not buf:
            return
        for tgt in self.qgc_targets:
            try:
                self.qgc.sendto(buf, tgt)
            except OSError:
                pass
        if self.flight:
            self.flight.tlog(buf, now)

    def _uplink(self):
        """QGC -> drone: whatever QGC sends back to our UDP socket goes to the radio."""
        while not self._stop:
            try:
                data, addr = self.qgc.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(0.2)
                continue
            if addr not in self.qgc_targets:
                self.qgc_targets.append(addr)
            if self.conn is not None:
                try:
                    self.conn.write(data)
                except Exception:
                    pass

    # ------------------------------------------------------------ parsing
    def _update(self, m, now):
        s, typ = self.s, m.get_type()
        src_sys, src_comp = m.get_srcSystem(), m.get_srcComponent()
        self.rx_count += 1
        self.last_rx = now
        if typ == "HEARTBEAT":
            if m.type != mavutil.mavlink.MAV_TYPE_GCS and m.autopilot != mavutil.mavlink.MAV_AUTOPILOT_INVALID:
                self.hb_seen.add((src_sys, src_comp))
            if src_sys != self.sysid or src_comp != 1 or m.type == mavutil.mavlink.MAV_TYPE_GCS:
                return
            self.last_hb = now
            armed = bool(m.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED)
            try:
                s["mode"] = mavutil.mode_string_v10(m)
            except Exception:
                s["mode"] = str(m.custom_mode)
            if armed and not s["armed"]:
                self._on_arm(now)
            if not armed and s["armed"]:
                self._on_disarm(now)
            s["armed"] = armed
        elif typ == "GLOBAL_POSITION_INT":
            s["rel_alt_m"] = m.relative_alt / 1000.0
            if m.lat or m.lon:
                s["lat"], s["lon"] = m.lat / 1e7, m.lon / 1e7
            if m.hdg != 65535 and s["yaw"] is None:
                s["yaw"] = m.hdg / 100.0
            s["climb"] = -m.vz / 100.0
            self._trail_add(now)
        elif typ == "ATTITUDE":
            s["roll"], s["pitch"] = math.degrees(m.roll), math.degrees(m.pitch)
            s["yaw"] = math.degrees(m.yaw) % 360
            s["rates"] = [round(math.degrees(v), 1) for v in (m.rollspeed, m.pitchspeed, m.yawspeed)]
        elif typ == "VFR_HUD":
            s["gs"], s["climb"] = m.groundspeed, m.climb
        elif typ == "SYS_STATUS":
            if m.voltage_battery not in (0, 65535):
                s["volt"] = m.voltage_battery / 1000.0
            if m.current_battery != -1:
                s["curr"] = m.current_battery / 100.0
            self._batt(m.battery_remaining)
        elif typ == "BATTERY_STATUS" and m.id == 0:
            self._batt(m.battery_remaining)
        elif typ == "GPS_RAW_INT":
            s["fix"], s["sats"] = m.fix_type, m.satellites_visible
            s["hdop"] = None if m.eph == 65535 else m.eph / 100.0
        elif typ == "HOME_POSITION":
            s["home"] = [m.latitude / 1e7, m.longitude / 1e7]
        elif typ == "DISTANCE_SENSOR":
            if m.orientation == 25:     # downward
                d = m.current_distance / 100.0
                s["rng_m"] = d if m.min_distance / 100.0 <= d <= m.max_distance / 100.0 else None
                s["rng_t"] = now
        elif typ == "RANGEFINDER":
            s["rng_m"], s["rng_t"] = m.distance, now
        elif typ == "RADIO_STATUS":
            s["radio"] = {"rssi": m.rssi, "remrssi": m.remrssi, "noise": m.noise,
                          "remnoise": m.remnoise, "rxerrors": m.rxerrors, "txbuf": m.txbuf}
        elif typ == "EKF_STATUS_REPORT":
            s["ekf_ok"] = bool(m.flags & 0x0010) and m.velocity_variance < 1.0
        elif typ == "STATUSTEXT":
            txt = m.text.strip()
            self.statustext = (self.statustext + [[now, m.severity, txt]])[-30:]
            low = txt.lower()
            if low.startswith(("prearm", "arm:")) or "prearm" in low:
                self.prearm[txt] = now
        elif typ in ("NAMED_VALUE_FLOAT", "NAMED_VALUE_INT"):
            if src_sys == 255:          # a ground station's own values (e.g. Mission Planner), not the drone
                return
            name = m.name.rstrip("\x00") if isinstance(m.name, str) else m.name.decode(errors="ignore").rstrip("\x00")
            self.sensors[name] = [float(m.value), now]
            if name == "BARO_P" and m.value > 300:
                # the sensor unit sends pressure; elevation (BALT) is worked out here
                if self.p0 is None:
                    self.p0 = float(m.value)
                self.sensors["BALT"] = [44330.0 * (1.0 - (float(m.value) / self.p0) ** 0.1903), now]
        # elevation: down rangefinder while it is in range, else baro/EKF height
        rng_ok = s.get("rng_m") is not None and now - s.get("rng_t", 0) < 1.0 and s["rng_m"] < self.rng_max
        if rng_ok:
            s["alt_m"], s["alt_src"] = s["rng_m"], "LIDAR"
        elif s["rel_alt_m"] is not None:
            s["alt_m"], s["alt_src"] = s["rel_alt_m"], "BARO"
        home = s["home"]
        if home and s["lat"] is not None:
            s["dist_home"] = haversine(home[0], home[1], s["lat"], s["lon"])
            s["bearing_home"] = bearing(s["lat"], s["lon"], home[0], home[1])
        if s["takeoff_yaw"] is not None and s["yaw"] is not None:
            s["yaw_rel"] = (s["yaw"] - s["takeoff_yaw"] + 540) % 360 - 180
        if s["armed"] and s["arm_t"]:
            s["flight_time"] = now - s["arm_t"]

    def _on_arm(self, now):
        s = self.s
        bp = self.sensors.get("BARO_P")
        if bp and now - bp[1] < 5:
            self.p0 = bp[0]                # BALT = 0 at the take-off spot
        s["arm_t"] = now
        s["takeoff_yaw"] = s["yaw"]
        if s["lat"] is not None and (s["home"] is None or s["fix"] >= 3):
            # ArduPilot sets home at arming; use our position until HOME_POSITION arrives
            s["home"] = [s["lat"], s["lon"]]
            s["takeoff"] = [s["lat"], s["lon"]]
        self.trail = []
        self.prearm.clear()
        self.flight = FlightLog(self.cfg)
        print("telemetry: ARMED, new flight log", self.flight.dir)

    def _on_disarm(self, now):
        if self.flight:
            self.flight.close()
            self.flight = None

    def _trail_add(self, now):
        s = self.s
        if s["lat"] is None or not s["armed"]:
            return
        if self.trail:
            last = self.trail[-1]
            if haversine(last[0], last[1], s["lat"], s["lon"]) < 0.3 and now - last[2] < 2:
                return
        self.trail.append([s["lat"], s["lon"], now])

    # ------------------------------------------------------------ outputs
    def snapshot(self, with_trail=False):
        now = time.time()
        with self.lock:
            s = dict(self.s)
            s["t"] = now
            s["telem_age"] = None if not self.last_rx else round(now - self.last_rx, 2)
            s["hb_age"] = None if not self.last_hb else round(now - self.last_hb, 2)
            s["link"] = self.dev
            s["markers"] = list(self.markers)
            s["prearm"] = [t for t, ts in self.prearm.items() if now - ts < 35 and not s["armed"]]
            s["msgs"] = [[round(t, 1), sev, txt] for t, sev, txt in self.statustext if now - t < 20]
            s["sensors"] = {k: v for k, v in self.sensors.items()}
            if with_trail:
                s["trail"] = [[p[0], p[1]] for p in self.trail]
        s["warnings"] = self.warnings(s)
        return s

    def warnings(self, s):
        w = []
        why = (": " + s["link_err"]) if s.get("link_err") else ""
        if s["telem_age"] is None or s["telem_age"] > 3:
            w.append("TELEMETRY LOST" + why)
        elif s["hb_age"] is None or s["hb_age"] > 3:
            w.append("NO HEARTBEAT" + why)
        if s["fix"] < 3:
            w.append("NO GPS FIX" if s["fix"] < 2 else "GPS 2D ONLY")
        if s["batt_pct"] is not None and s["batt_pct"] < 25:
            w.append("BATTERY LOW %d%%" % s["batt_pct"])
        if s["alt_m"] is not None and s["alt_m"] * FT >= 22:
            w.append("NEAR 25 FT LIMIT" if s["alt_m"] * FT < 25 else "OVER 25 FT")
        if s["ekf_ok"] is False:
            w.append("EKF NOT OK")
        r = s.get("radio")
        if r and min(r["rssi"], r["remrssi"]) < 60:
            w.append("WEAK TELEM SIGNAL")
        return w

    def _publisher(self):
        n = 0
        while not self._stop:
            snap = self.snapshot()
            if self.net:
                self.net.broadcast({"k": "state", "from": "pilot", "state": snap})
                self.net.health = dict(self.net.health, telem="ok" if not ("TELEMETRY LOST" in snap["warnings"]) else "lost",
                                       link=self.dev, armed=snap["armed"])
            if self.flight and n % 4 == 0:
                self.flight.row(snap)
            n += 1
            time.sleep(0.05)            # 20 Hz to the other laptops

    def stop(self):
        self._stop = True


class FlightLog:
    """flight_data/flights/<date-time>/telemetry.tlog + state.csv"""
    FIELDS = ["t", "armed", "mode", "alt_m", "alt_src", "rel_alt_m", "rng_m", "yaw", "yaw_rel",
              "roll", "pitch", "gs", "climb", "volt", "curr", "batt_pct", "lat", "lon", "fix",
              "sats", "dist_home"]

    def __init__(self, cfg):
        self.dir = C.data_dir(cfg, "flights", time.strftime("%Y%m%d_%H%M%S"))
        self.tl = open(os.path.join(self.dir, "telemetry.tlog"), "wb")
        self.cf = open(os.path.join(self.dir, "state.csv"), "w", newline="", encoding="utf-8")
        self.cw = csv.writer(self.cf)
        self.cw.writerow(self.FIELDS + ["sensors"])

    def tlog(self, buf, now):
        try:
            self.tl.write(struct.pack(">Q", int(now * 1e6)) + bytes(buf))
        except (OSError, ValueError):
            pass

    def row(self, s):
        try:
            self.cw.writerow([s.get(k) for k in self.FIELDS] +
                             [json.dumps({k: v[0] for k, v in s.get("sensors", {}).items()})])
            self.cf.flush()
        except (OSError, ValueError):
            pass

    def close(self):
        for f in (self.tl, self.cf):
            try:
                f.close()
            except OSError:
                pass
