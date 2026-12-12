"""Rehearsal without the drone.

FakeDrone  - sends ArduCopter-like MAVLink (incl. prearm messages, a short
             flight circuit, battery drain, TELEM3 gas/BME280 values) to the hub.
             Run:  python gs.py sim-drone      then set telemetry.device to
             "udpin:0.0.0.0:14560" on the pilot laptop (config_local.json does).
FakeFeed   - synthetic PAL-like camera: ground texture, a few objects, RF
             noise, snow bursts and torn frames, slow drift. Set a camera's
             "device" to "sim".
"""
import math
import os
import time

import numpy as np

os.environ.setdefault("MAVLINK20", "1")


class FakeDrone:
    def __init__(self, target="127.0.0.1:14560", lat=12.9716, lon=77.5946):
        from pymavlink import mavutil
        self.mavutil = mavutil
        h, p = target.rsplit(":", 1)
        self.ap = mavutil.mavlink_connection("udpout:%s:%s" % (h, p), source_system=1, source_component=1)
        self.sens = mavutil.mavlink_connection("udpout:%s:%s" % (h, p), source_system=1, source_component=191)
        self.lat0, self.lon0 = lat, lon

    def run(self, arm_after=8.0, flight=90.0):
        mav, m = self.ap.mav, self.mavutil.mavlink
        t0 = time.time()
        k = 0
        while True:
            t = time.time() - t0
            phase = t % (arm_after + flight + 15)
            armed = arm_after <= phase < arm_after + flight
            ft = phase - arm_after if armed else 0.0
            # flight: climb to 4 m, fly a 20 m square-ish loop, come back, land
            alt = 0.0
            if armed:
                alt = min(4.0, ft * 0.8) if ft < flight - 10 else max(0.0, 4.0 - (ft - (flight - 10)) * 0.5)
            ang = max(0.0, ft - 6) * 0.08 if armed else 0.0
            r = 15.0 * min(1.0, max(0.0, ft - 6) / 10.0) if armed and ft < flight - 12 else 0.0
            north, east = r * math.sin(ang), r * (1 - math.cos(ang))
            lat = self.lat0 + north / 111320.0
            lon = self.lon0 + east / (111320.0 * math.cos(math.radians(self.lat0)))
            yaw = (90 + math.degrees(ang)) % 360 if armed else 90.0
            gs = 15.0 * 0.08 if r > 1 else 0.0
            batt = max(5, 100 - int(t / 6) % 100)
            custom = 5 if armed else 0   # LOITER / STABILIZE
            base = m.MAV_MODE_FLAG_CUSTOM_MODE_ENABLED | (m.MAV_MODE_FLAG_SAFETY_ARMED if armed else 0)
            if k % 10 == 0:
                mav.heartbeat_send(m.MAV_TYPE_QUADROTOR, m.MAV_AUTOPILOT_ARDUPILOTMEGA, base, custom, 4)
                mav.sys_status_send(0, 0, 0, 500, int((15.2 + batt / 100 * 1.6) * 1000), 1200, batt, 0, 0, 0, 0, 0, 0)
                mav.gps_raw_int_send(int(t * 1e6), 3, int(lat * 1e7), int(lon * 1e7), int((920 + alt) * 1000),
                                     80, 120, int(gs * 100), 0, 14)
                mav.radio_status_send(170, 165, 40, 38, 100, 0, 0)
                if t % 20 < 1 and not armed:
                    mav.home_position_send(int(self.lat0 * 1e7), int(self.lon0 * 1e7), 920000, 0, 0, 0, [1, 0, 0, 0], 0, 0, 0)
                if not armed and phase < arm_after - 3:
                    mav.statustext_send(m.MAV_SEVERITY_CRITICAL, b"PreArm: GPS 1: Bad fix")
                # TELEM3 sensor unit (separate component, like the ESP32 would be)
                sm = self.sens.mav
                sm.heartbeat_send(m.MAV_TYPE_ONBOARD_CONTROLLER, m.MAV_AUTOPILOT_INVALID, 0, 0, 4)
                # same names as the team's XIAO firmware (esp32/), 2 readings per second
                co, no2, nh3 = 1450 + 120 * math.sin(t / 7), 610 + 30 * math.sin(t / 11), 980 + 60 * math.sin(t / 5)
                for name, v in (("GAS_CO", co), ("GAS_NO2", no2), ("GAS_NH3", nh3),
                                ("CO_MV", co * 0.8), ("NO2_MV", no2 * 0.8), ("NH3_MV", nh3 * 0.8),
                                ("BARO_P", 912.4 - alt * 0.12), ("BARO_T", 29.5 + math.sin(t / 30)),
                                ("BARO_H", 48 + 3 * math.sin(t / 20))):
                    sm.named_value_float_send(int(t * 1000), name.encode(), float(v))
            mav.global_position_int_send(int(t * 1000), int(lat * 1e7), int(lon * 1e7), int((920 + alt) * 1000),
                                         int(alt * 1000), int(gs * 100 * math.cos(ang)), int(gs * 100 * math.sin(ang)),
                                         0, int(yaw * 100))
            mav.attitude_send(int(t * 1000), math.radians(3 * math.sin(t)), math.radians(-4 if gs else 0),
                              math.radians(yaw if yaw <= 180 else yaw - 360), 0.0, 0.0, 0.08 if armed else 0.0)
            mav.vfr_hud_send(gs, gs, int(yaw), 45 if armed else 0, 920 + alt, 0.0)
            if armed and alt < 6:
                mav.distance_sensor_send(int(t * 1000), 5, 800, int(alt * 100 + 4), 0, 0, 25, 0)
            k += 1
            time.sleep(0.1)


class FakeFeed:
    """1280x720 frames like an AV->HDMI converter: 4:3 PAL picture pillarboxed into 16:9."""

    def __init__(self, kind="down", seed=1):
        rng = np.random.default_rng(seed)
        self.rng = rng
        self.kind = kind
        W, H = 1400, 1100
        base = rng.normal(0, 1, (H // 8, W // 8)).astype(np.float32)
        import cv2
        self.cv2 = cv2
        base = cv2.resize(cv2.GaussianBlur(base, (0, 0), 2), (W, H))
        g = np.clip(120 + base * 18 + rng.normal(0, 6, (H, W)), 0, 255).astype(np.uint8)
        world = cv2.merge([np.clip(g * 0.55, 0, 255).astype(np.uint8), np.clip(g * 0.75, 0, 255).astype(np.uint8),
                           np.clip(g * 1.05, 0, 255).astype(np.uint8)])   # reddish soil
        # objects: hammer-ish, blue box, orange cone, white flag
        cv2.rectangle(world, (400, 400), (520, 420), (40, 40, 40), -1)
        cv2.rectangle(world, (500, 385), (530, 435), (90, 90, 90), -1)
        cv2.rectangle(world, (800, 600), (870, 660), (200, 80, 20), -1)
        cv2.fillPoly(world, [np.array([[600, 300], [630, 300], [615, 250]])], (0, 120, 255))
        cv2.rectangle(world, (900, 300), (960, 330), (240, 240, 240), -1)
        self.world = world
        self.t0 = time.time()
        self.frozen = None

    def read(self):
        cv2 = self.cv2
        t = time.time() - self.t0
        x = int(300 + 200 * math.sin(t / 9))
        y = int(250 + 150 * math.sin(t / 13))
        view = self.world[y:y + 576, x:x + 768].copy()
        if self.kind == "front":
            # something big approaching in the middle every 20 s
            p = (t % 20) / 6.0
            if p < 1:
                r = int(30 + 250 * p * p)
                cv2.circle(view, (384, 260), r, (60, 90, 60), -1)
        noise = self.rng.normal(0, 9, view.shape).astype(np.int16)
        img = np.clip(view.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        sp = self.rng.random(view.shape[:2]) < 0.004
        img[sp] = 255
        if self.rng.random() < 0.02:                         # snow burst
            img = self.rng.integers(0, 255, img.shape, dtype=np.uint8)
        elif self.rng.random() < 0.02:                       # torn sync band
            y0 = int(self.rng.integers(0, 500))
            img[y0:y0 + 60] = np.roll(img[y0:y0 + 60], 200, axis=1)
        out = np.zeros((720, 1280, 3), np.uint8)
        pic = cv2.resize(img, (960, 720))
        out[:, 160:1120] = pic
        # simulated capture-card freeze for 4 s every 60 s (tests auto-restart)
        if os.environ.get("SIM_FREEZE") and 30 < t % 60 < 34:
            if self.frozen is None:
                self.frozen = out
            return self.frozen
        self.frozen = None
        return out
