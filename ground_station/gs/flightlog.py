"""Post-flight: load flight data from any log into one table, and draw the HUD.

Sources: Mission Planner / QGC .tlog, ArduPilot .bin (DataFlash), PX4 .ulg,
and the telemetry CSV written by live.py. Every source becomes a pandas
DataFrame with these columns (missing ones are NaN):

  t        Unix time in seconds (laptop clock for tlog/csv, GPS UTC for bin/ulg)
  alt_m    height above home / takeoff in metres  (the ISDC "elevation")
  rng_m    rangefinder distance in metres (if a lidar is fitted)
  roll, pitch, yaw   degrees
  gs       ground speed m/s
  volt     battery voltage
  lat, lon degrees
  sats     GPS satellites
  mode     flight mode text
  armed    1 / 0
"""
import math
import os

import numpy as np
import pandas as pd

COLS = ["t", "alt_m", "rng_m", "roll", "pitch", "yaw", "gs", "volt",
        "lat", "lon", "sats", "mode", "armed"]
GPS_EPOCH = 315964800          # 1980-01-06 in Unix seconds
GPS_LEAP = 18                  # GPS - UTC leap seconds (valid since 2017)
FT = 3.28084
ISDC_CEILING_FT = 25.0


def _frame(rows):
    df = pd.DataFrame(rows)
    for c in COLS:
        if c not in df:
            df[c] = np.nan
    df = df[COLS].sort_values("t").reset_index(drop=True)
    # forward-fill so every row carries the latest value of every field
    df[COLS[1:]] = df[COLS[1:]].ffill()
    return df


# ---------------------------------------------------------------- MAVLink
def mav_update(state, m):
    """Fold one MAVLink message into a dict of latest values. Returns True
    if something the HUD shows changed. Shared by live.py and tlog loading."""
    from pymavlink import mavutil
    typ = m.get_type()
    if typ == "GLOBAL_POSITION_INT":
        state["alt_m"] = m.relative_alt / 1000.0
        state["lat"] = m.lat / 1e7
        state["lon"] = m.lon / 1e7
        state["gs"] = math.hypot(m.vx, m.vy) / 100.0
    elif typ == "ATTITUDE":
        state["roll"] = math.degrees(m.roll)
        state["pitch"] = math.degrees(m.pitch)
        state["yaw"] = math.degrees(m.yaw) % 360
    elif typ == "VFR_HUD":
        state["gs"] = m.groundspeed
    elif typ == "SYS_STATUS":
        if m.voltage_battery not in (0, 65535):
            state["volt"] = m.voltage_battery / 1000.0
    elif typ == "BATTERY_STATUS" and "volt" not in state:
        v = [x for x in m.voltages if x not in (0, 65535)]
        if v:
            state["volt"] = sum(v) / 1000.0
    elif typ == "GPS_RAW_INT":
        state["sats"] = m.satellites_visible
    elif typ in ("DISTANCE_SENSOR", "RANGEFINDER"):
        d = m.current_distance / 100.0 if typ == "DISTANCE_SENSOR" else m.distance
        state["rng_m"] = d
    elif typ == "HEARTBEAT":
        if (m.type == mavutil.mavlink.MAV_TYPE_GCS or m.autopilot == mavutil.mavlink.MAV_AUTOPILOT_INVALID
                or m.get_srcComponent() != 1):
            return False      # GCS, sensor unit, companion: not the flight controller
        state["armed"] = int(bool(m.base_mode & mavutil.mavlink.MAV_MODE_FLAG_SAFETY_ARMED))
        try:
            state["mode"] = mavutil.mode_string_v10(m)
        except Exception:
            pass
    else:
        return False
    return True


def load_tlog(path):
    from pymavlink import mavutil
    mlog = mavutil.mavlink_connection(path, dialect="ardupilotmega")
    state, rows = {}, []
    while True:
        m = mlog.recv_match(blocking=False)
        if m is None:
            break
        if mav_update(state, m):
            rows.append(dict(state, t=m._timestamp))
    return _frame(rows)


# ---------------------------------------------------------------- ArduPilot
def load_bin(path):
    """ArduPilot DataFlash .bin. Time = GPS UTC if the log has a GPS fix,
    otherwise seconds since boot (then pass --offset or a telemetry CSV)."""
    from pymavlink import mavutil
    mlog = mavutil.mavlink_connection(path)
    want = ["CTUN", "POS", "ATT", "BAT", "GPS", "MODE", "RFND", "ARM", "EV"]
    rows, boot2utc = [], []
    while True:
        m = mlog.recv_match(type=want, blocking=False)
        if m is None:
            break
        typ, d = m.get_type(), m.to_dict()
        t = d.get("TimeUS", 0) / 1e6
        r = {"t": t}
        if typ == "CTUN":
            r["alt_m"] = d.get("Alt")
        elif typ == "POS" and "RelHomeAlt" in d:
            r["alt_m"] = d["RelHomeAlt"]
        elif typ == "ATT":
            r.update(roll=d.get("Roll"), pitch=d.get("Pitch"), yaw=d.get("Yaw"))
        elif typ == "BAT":
            if d.get("Instance", 0) == 0:
                r["volt"] = d.get("Volt")
        elif typ == "GPS":
            if d.get("I", 0) != 0:
                continue
            r.update(lat=d.get("Lat"), lon=d.get("Lng"), sats=d.get("NSats"), gs=d.get("Spd"))
            if d.get("Status", 0) >= 3 and d.get("GWk", 0) > 0:
                utc = GPS_EPOCH + d["GWk"] * 604800 + d["GMS"] / 1000.0 - GPS_LEAP
                boot2utc.append(utc - t)
        elif typ == "MODE":
            r["mode"] = mlog.flightmode if hasattr(mlog, "flightmode") else str(d.get("Mode"))
        elif typ == "RFND":
            r["rng_m"] = d.get("Dist")
        elif typ == "ARM":
            r["armed"] = int(d.get("ArmState", 0))
        elif typ == "EV":
            if d.get("Id") == 10:
                r["armed"] = 1
            elif d.get("Id") == 11:
                r["armed"] = 0
            else:
                continue
        rows.append(r)
    df = _frame(rows)
    df.attrs["clock"] = "boot"
    if boot2utc:
        df["t"] += float(np.median(boot2utc))
        df.attrs["clock"] = "utc"
    return df


# ---------------------------------------------------------------- PX4
def load_ulg(path):
    from pyulog import ULog
    ul = ULog(path)
    data = {d.name + str(d.multi_id): d.data for d in ul.data_list}
    rows = []

    def add(name, fn):
        d = data.get(name)
        if d is None:
            return
        for i in range(len(d["timestamp"])):
            r = fn(d, i)
            if r is not None:
                r["t"] = d["timestamp"][i] / 1e6
                rows.append(r)

    add("vehicle_local_position0", lambda d, i: {"alt_m": -float(d["z"][i]),
        "gs": float(math.hypot(d["vx"][i], d["vy"][i]))})

    def att(d, i):
        w, x, y, z = (float(d["q[%d]" % k][i]) for k in range(4))
        return {"roll": math.degrees(math.atan2(2 * (w * x + y * z), 1 - 2 * (x * x + y * y))),
                "pitch": math.degrees(math.asin(max(-1, min(1, 2 * (w * y - z * x))))),
                "yaw": math.degrees(math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))) % 360}
    add("vehicle_attitude0", att)
    add("battery_status0", lambda d, i: {"volt": float(d["voltage_v"][i])})
    add("distance_sensor0", lambda d, i: {"rng_m": float(d["current_distance"][i])})
    gps = "vehicle_gps_position0" if "vehicle_gps_position0" in data else "sensor_gps0"
    add(gps, lambda d, i: {"lat": d["lat"][i] / 1e7 if abs(d["lat"][i]) > 1000 else float(d["lat"][i]),
                           "lon": d["lon"][i] / 1e7 if abs(d["lon"][i]) > 1000 else float(d["lon"][i]),
                           "sats": int(d["satellites_used"][i])})
    names = {0: "MANUAL", 1: "ALTCTL", 2: "POSCTL", 3: "MISSION", 4: "LOITER", 5: "RTL",
             14: "OFFBOARD", 15: "STAB", 17: "TAKEOFF", 18: "LAND"}
    add("vehicle_status0", lambda d, i: {"mode": names.get(int(d["nav_state"][i]), str(int(d["nav_state"][i]))),
                                         "armed": int(d["arming_state"][i] == 2)})
    df = _frame(rows)
    df.attrs["clock"] = "boot"
    g = data.get(gps)
    if g is not None and "time_utc_usec" in g:
        ok = g["time_utc_usec"] > 1e15
        if ok.any():
            df["t"] += float(np.median(g["time_utc_usec"][ok] / 1e6 - g["timestamp"][ok] / 1e6))
            df.attrs["clock"] = "utc"
    return df


def load_csv(path):
    df = pd.read_csv(path)
    return _frame(df.to_dict("records"))


def load_any(path):
    ext = os.path.splitext(path)[1].lower()
    fn = {".tlog": load_tlog, ".bin": load_bin, ".log": load_bin,
          ".ulg": load_ulg, ".csv": load_csv}.get(ext)
    if fn is None:
        raise SystemExit("unknown flight log type: " + path)
    df = fn(path)
    df.attrs.setdefault("clock", "laptop" if ext in (".tlog", ".csv") else "boot")
    return df


def sample(df, t):
    """Latest telemetry row at or before time t (None if before the log)."""
    i = df["t"].searchsorted(t, side="right") - 1
    if i < 0:
        return None
    r = df.iloc[i].to_dict()
    r["age"] = t - r["t"]
    return r


# ---------------------------------------------------------------- HUD
def draw_hud(img, r, extra=None):
    """Draw elevation (big, ft + m), mode, battery, GPS, attitude onto img."""
    import cv2
    h, w = img.shape[:2]
    s = w / 720.0
    font = cv2.FONT_HERSHEY_SIMPLEX

    def txt(t, x, y, scale, col, thick=2):
        cv2.putText(img, t, (int(x), int(y)), font, scale * s, (0, 0, 0), int(thick * s) + 3, cv2.LINE_AA)
        cv2.putText(img, t, (int(x), int(y)), font, scale * s, col, int(thick * s), cv2.LINE_AA)

    if r is None:
        txt("NO TELEMETRY", 20 * s, 50 * s, 1.0, (0, 0, 255))
    else:
        stale = r.get("age", 0) > 2.0
        alt = r.get("alt_m")
        if alt is not None and not (isinstance(alt, float) and math.isnan(alt)):
            ft = alt * FT
            col = (0, 255, 0)
            if ft >= ISDC_CEILING_FT - 3:
                col = (0, 200, 255)
            if ft >= ISDC_CEILING_FT:
                col = (0, 0, 255)
            if stale:
                col = (160, 160, 160)
            txt("ALT %5.1f ft  %4d cm" % (ft, round(alt * 100)), 20 * s, 55 * s, 1.3, col, 3)
            # vertical bar against the 25 ft ceiling
            x0, y0, y1 = int(w - 40 * s), int(70 * s), int(h - 70 * s)
            cv2.rectangle(img, (x0, y0), (x0 + int(16 * s), y1), (255, 255, 255), max(1, int(s)))
            frac = max(0.0, min(1.0, ft / ISDC_CEILING_FT))
            cv2.rectangle(img, (x0, int(y1 - frac * (y1 - y0))), (x0 + int(16 * s), y1), col, -1)
            txt("25ft", x0 - 52 * s, y0 + 10 * s, 0.5, (0, 0, 255), 1)
        rng = r.get("rng_m")
        if rng is not None and not math.isnan(rng):
            txt("RNG %4.2f m" % rng, 20 * s, 90 * s, 0.7, (255, 255, 0))
        line = []
        if isinstance(r.get("mode"), str):
            line.append(r["mode"])
        if r.get("armed") == 1:
            line.append("ARMED")
        v = r.get("volt")
        if v is not None and not math.isnan(v):
            line.append("%.1fV" % v)
        txt("  ".join(line), 20 * s, h - 20 * s, 0.7, (255, 255, 255))
        lat, lon = r.get("lat"), r.get("lon")
        if lat is not None and not math.isnan(lat):
            sats = r.get("sats")
            txt("%.6f %.6f  %s sat" % (lat, lon, "" if sats is None or math.isnan(sats) else int(sats)),
                20 * s, h - 50 * s, 0.55, (255, 255, 255), 1)
        roll, pitch = r.get("roll"), r.get("pitch")
        if roll is not None and not math.isnan(roll):
            # artificial horizon line in the centre
            cx, cy, L = w / 2, h / 2 + pitch * 3 * s, 90 * s
            a = math.radians(-roll)
            p1 = (int(cx - L * math.cos(a)), int(cy - L * math.sin(a)))
            p2 = (int(cx + L * math.cos(a)), int(cy + L * math.sin(a)))
            cv2.line(img, p1, p2, (0, 255, 255), max(1, int(2 * s)), cv2.LINE_AA)
            txt("R%+4.0f P%+4.0f Y%03.0f" % (roll, pitch, r.get("yaw") or 0), w - 260 * s, h - 20 * s, 0.6, (0, 255, 255), 1)
        if stale:
            txt("TELEM STALE %.0fs" % r["age"], 20 * s, 125 * s, 0.7, (0, 0, 255))
    if extra:
        txt(extra, w - 260 * s, 30 * s, 0.6, (255, 255, 255), 1)
    return img
