"""FRONT / DOWN camera laptop.

Shows the cleaned feed full-screen with red "look here" boxes and the
telemetry the pilot needs on that camera, streams a copy to the mission
laptop, records everything with per-frame telemetry, and restarts the
capture by itself if the feed freezes.

Keys in the video window:  F full screen on/off   B red boxes on/off
                           S save still           R recording on/off
"""
import csv
import json
import math
import os
import queue
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2
import numpy as np

from .draw import outline

from . import config as C
from .net import Node
from .video import Capture, Cleaner, FreezeWatch
from . import vision

FT = 3.28084
RED, GREEN, YELLOW, WHITE, CYAN = (0, 0, 255), (0, 220, 0), (0, 200, 255), (255, 255, 255), (255, 255, 0)


def put(img, text, org, scale, col, thick=2, bg=False):
    font = cv2.FONT_HERSHEY_SIMPLEX
    if bg:
        (w, h), b = cv2.getTextSize(text, font, scale, thick)
        x, y = org
        cv2.rectangle(img, (x - 4, y - h - 6), (x + w + 4, y + b + 2), (0, 0, 0), -1)
    outline(img, text, org, font, scale, col, thick)



class Recorder:
    """Writes video + one CSV row of telemetry per frame on its own thread, so disk
    speed never slows the live picture. Files: flight_data/video/<role>_<time>.*"""

    def __init__(self, cfg, role, size, fps=25):
        d = C.data_dir(cfg, "video")
        stem = os.path.join(d, "%s_%s" % (role, time.strftime("%Y%m%d_%H%M%S")))
        self.path = stem + ".avi"
        self.stem, self.fps = stem, fps
        self.q = queue.Queue(maxsize=50)
        self.n = 0
        self.size = size
        threading.Thread(target=self._run, daemon=True).start()

    def add(self, img, t, st, feed, held):
        try:
            self.q.put_nowait((img, t, st or {}, feed, held))
        except queue.Full:
            pass       # disk too slow: drop a recorded frame, never the live one

    def _run(self):
        # opening the files here keeps the one-off ~100 ms hitch out of the video loop
        self.vw = cv2.VideoWriter(self.path, cv2.VideoWriter_fourcc(*"MJPG"), self.fps, self.size)
        self.cf = open(self.stem + "_frames.csv", "w", newline="", encoding="utf-8")
        self.cw = csv.writer(self.cf)
        self.cw.writerow(["frame", "t", "alt_m", "alt_src", "lat", "lon", "yaw", "yaw_rel", "roll", "pitch",
                          "gs", "mode", "armed", "batt_pct", "feed", "held"])
        while True:
            item = self.q.get()
            if item is None:
                break
            img, t, s, feed, held = item
            if (img.shape[1], img.shape[0]) != self.size:
                img = cv2.resize(img, self.size)
            self.vw.write(img)
            self.cw.writerow([self.n, "%.3f" % t] + [s.get(k) for k in
                             ("alt_m", "alt_src", "lat", "lon", "yaw", "yaw_rel", "roll", "pitch", "gs",
                              "mode", "armed", "batt_pct")] + [feed, int(held)])
            self.n += 1
            if self.n % 25 == 0:
                self.cf.flush()
        self.vw.release()
        self.cf.close()

    def close(self):
        self.q.put(None)


def _read_check(cfg, role):
    """Result of the automatic start-up self-check (gs.py writes it before starting the role)."""
    try:
        with open(os.path.join(C.data_dir(cfg, "logs"), "check_%s.txt" % role), encoding="utf-8") as f:
            lines = f.read().splitlines()
        bad = int(lines[0].split("=", 1)[1])
        probs = [l.strip() for l in lines if "[FAIL]" in l or "[WARN]" in l]
        return bad, "; ".join(probs)[:400]
    except Exception:
        return 0, ""


class CamNode:
    def __init__(self, cfg, role):
        cv2.setNumThreads(2)        # leave CPU for the video loop
        self.cfg, self.role = cfg, role
        from .gpu import torch_device, describe
        dev = torch_device()
        self.compute = "GPU" if dev not in (None, "cpu") else "CPU"
        self.compute_desc = describe()
        print("compute:", self.compute_desc)
        self.check_bad, self.check_text = _read_check(cfg, role)
        self.cc = cfg["cameras"][role]
        self.net = Node(cfg, role, on_msg=self._on_msg)
        self.cap = Capture(dict(self.cc, sim_kind=role))
        self.clean = Cleaner(self.cc, cfg["denoise"])
        self.freeze = FreezeWatch(cfg["freeze"])
        self.started = time.time()
        self.feed, self.reason = "STARTING", ""
        self.last_restart = 0.0
        self.show_boxes = True
        self.full = True
        self.rec = None
        self.rec_manual = False
        self.disarm_t = None
        self.jpeg = {}                   # name -> latest JPEG bytes for the web stream
        self.jpeg_lock = threading.Condition()
        self.clients = {"mission": 0, "local": 0}
        self.enc_src = {}                # name -> latest raw frame to encode
        self.enc_event = threading.Event()
        self.latest_clean = None
        self.snap_req = []
        self.fps_out, self._n, self._t0 = 0.0, 0, time.time()
        self.det_dir = C.data_dir(cfg, "detections", role)
        self.det_log = os.path.join(self.det_dir, "detections.csv")
        self.det_seen = {}               # label -> last save time
        self.io_q = queue.Queue(maxsize=20)
        self.workers = {}
        root = cfg["_root"]
        if self.cc.get("spotter"):
            self.workers["spotter"] = vision.Worker("spotter", vision.Spotter(cfg["spotter"], self.cc.get("ignore_top_frac", 0)), 12)
        if self.cc.get("obstacle"):
            self.workers["obstacle"] = vision.Worker("obstacle", vision.Obstacle(cfg["obstacle"], root), 12)
        self.obj_error = None
        if self.cc.get("objects"):
            threading.Thread(target=self._load_objects, daemon=True).start()

    def _load_objects(self):
        try:
            try:
                namer = vision.ObjectNamer(self.cfg["objects"], self.cfg["_root"])
            except FileNotFoundError:
                raise
            except Exception as e:
                # GPU init failed: fall back to the CPU for this stage only
                print("objects: GPU start failed (%s), using CPU" % e)
                namer = vision.ObjectNamer(dict(self.cfg["objects"], device="cpu"), self.cfg["_root"])
            hz = 10 if namer.device != "cpu" else 5
            self.workers["objects"] = vision.Worker("objects", namer, hz)
            print("objects: YOLO-World on", namer.device, "FP16" if namer.half else "FP32")
        except Exception as e:
            self.obj_error = str(e)
            print("objects: disabled:", e)

    # ------------------------------------------------------------ network
    def _on_msg(self, m):
        if m.get("k") == "cmd" and m.get("cmd") == "snapshot":
            self.snap_req.append(m.get("tag", "mission"))

    # ------------------------------------------------------------ drawing
    def _hud(self, img, st, local=True):
        h, w = img.shape[:2]
        s = w / 768.0
        if st is None:
            put(img, "NO TELEMETRY", (int(10 * s), int(34 * s)), 0.9 * s, RED, 2, True)
            return
        a = st.get("alt_m")
        if a is not None:
            ft = a * FT
            col = RED if ft >= 25 else YELLOW if ft >= 22 else GREEN
            if self.role == "down":
                # big height in cm for placing the AA sensor
                put(img, "%d cm" % round(a * 100), (int(10 * s), int(56 * s)), 1.8 * s, col, 4, True)
                put(img, "%.1f ft  %s" % (ft, st.get("alt_src", "")), (int(12 * s), int(90 * s)), 0.7 * s, col, 2)
            else:
                put(img, "ALT %.1f ft" % ft, (int(10 * s), int(34 * s)), 0.9 * s, col, 2, True)
        line = "%s  %s  %.1f m/s" % (st.get("mode", "-"), "ARMED" if st.get("armed") else "disarmed", st.get("gs") or 0)
        put(img, line, (int(10 * s), h - int(12 * s)), 0.6 * s, WHITE, 1)

    def _status(self, img):
        h, w = img.shape[:2]
        s = w / 768.0
        txt = "%s %s %.0ffps %s" % (self.role.upper(), self.feed, self.fps_out, self.compute)
        if self.check_bad:
            txt += " CHECK!%d" % self.check_bad
        if self.clean.held:
            txt += " HOLD"
        if self.rec:
            txt += " REC"
            cv2.circle(img, (w - int(14 * s), int(14 * s)), int(6 * s), RED, -1)
        col = GREEN if self.feed == "LIVE" else RED
        (tw, _), _ = cv2.getTextSize(txt, cv2.FONT_HERSHEY_SIMPLEX, 0.5 * s, 1)
        put(img, txt, (w - tw - int(26 * s), int(20 * s)), 0.5 * s, col, 1)
        if self.feed != "LIVE":
            put(img, "FEED %s - auto-recovering" % self.feed, (int(w * 0.2), h // 2), 1.0 * s, RED, 2, True)

    def _obstacle(self, img):
        wk = self.workers.get("obstacle")
        if not wk or not wk.result or time.time() - wk.result_t > 0.3:
            return
        o = wk.result
        if o.get("level", 0) <= 0:
            return
        h, w = img.shape[:2]
        s = w / 768.0
        col = RED if o["level"] >= 2 else YELLOW
        x0, y0 = w - int(380 * s), int(36 * s)
        cv2.rectangle(img, (x0, y0), (w - int(8 * s), y0 + int(54 * s)), col, -1)
        cv2.putText(img, o["text"], (x0 + int(8 * s), y0 + int(36 * s)), cv2.FONT_HERSHEY_SIMPLEX,
                    0.62 * s, (255, 255, 255), 2, cv2.LINE_AA)
        if o["level"] >= 2:
            cv2.rectangle(img, (2, 2), (w - 3, h - 3), RED, max(3, int(6 * s)))

    def _red_boxes(self, img):
        wk = self.workers.get("spotter")
        if not wk or not wk.result or time.time() - wk.result_t > 0.3:
            return []
        for x, y, bw, bh in wk.result:
            p = 6
            cv2.rectangle(img, (x - p, y - p), (x + bw + p, y + bh + p), RED, 3)
        return wk.result

    def _labels(self, img):
        wk = self.workers.get("objects")
        if not wk or not wk.result or time.time() - wk.result_t > 0.5:
            return []
        for x, y, bw, bh, name, conf in wk.result:
            cv2.rectangle(img, (x, y), (x + bw, y + bh), CYAN, 2)
            put(img, "%s %.0f%%" % (name, conf * 100), (x, max(18, y - 6)), 0.65, CYAN, 2, True)
        return wk.result

    # ------------------------------------------------------------ records
    def _save_still(self, img, st, tag):
        st = st or {}
        stem = "%s_%s_%s" % (self.role, tag, time.strftime("%Y%m%d_%H%M%S"))
        cv2.imwrite(os.path.join(self.det_dir, stem + ".jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        meta = {k: st.get(k) for k in ("lat", "lon", "alt_m", "alt_src", "yaw", "mode")}
        meta.update(time=time.strftime("%Y-%m-%d %H:%M:%S"), tag=tag, camera=self.role)
        with open(os.path.join(self.det_dir, stem + ".json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=1)
        return stem

    def _log_detections(self, clean, st, labels):
        """Save one geotagged still per object name at most every 5 s (for the survey slides)."""
        for x, y, bw, bh, name, conf in labels:
            if conf < 0.3:
                continue
            stem = self._save_still(clean, st, name.replace(" ", "_"))
            new = not os.path.exists(self.det_log)
            with open(self.det_log, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["time", "object", "conf", "lat", "lon", "alt_ft", "image"])
                st = st or {}
                w.writerow([time.strftime("%H:%M:%S"), name, round(conf, 2), st.get("lat"), st.get("lon"),
                            None if st.get("alt_m") is None else round(st["alt_m"] * FT, 1), stem + ".jpg"])

    def _recording(self, st, clean, t):
        armed = bool(st and st.get("armed"))
        want = self.cc.get("record", True) and (armed or self.rec_manual)
        if armed:
            self.disarm_t = None
        elif self.rec and not self.rec_manual:
            self.disarm_t = self.disarm_t or t
            want = t - self.disarm_t < 5          # keep 5 s after landing
        if want and self.rec is None:
            self.rec = Recorder(self.cfg, self.role, (clean.shape[1], clean.shape[0]))
            print("recording", self.rec.path)
        elif not want and self.rec is not None:
            self.rec.close()
            self.rec = None
        if self.rec:
            self.rec.add(clean, t, st, self.feed, self.clean.held)

    # ------------------------------------------------------------ main loop
    def run(self):
        threading.Thread(target=self._encoder, daemon=True).start()
        threading.Thread(target=self._io_worker, daemon=True).start()
        serve_stream(self)
        win = "ISDC %s camera" % self.role.upper()
        self._window(win)
        last_seq = -1
        blank = np.zeros((576, 768, 3), np.uint8)
        while True:
            now = time.time()
            st = self.net.state()
            img, ft, seq = self.cap.latest()
            if img is not None:
                state, why = self.freeze.check(img, seq, now, st)
            else:
                state, why = ("STARTING" if now - self.started < 12 else "FROZEN"), "no frames yet"
            if self.cap.status == "RESTARTING" and seq == last_seq:
                state = "RESTARTING"
            if state == "FROZEN" and now - self.last_restart > 3.0:
                self.last_restart = now
                self.cap.restart(why)
                self.clean.reset()
                self.freeze.reset()
                state = "RESTARTING"
            self.feed, self.reason = state, why
            if img is None or seq == last_seq:
                key = cv2.waitKey(3) & 0xFF
                self._keys(key, win)
                if img is None:
                    frame = blank.copy()
                    self._status(frame)
                    self._hud(frame, st)
                    cv2.imshow(win, frame)
                self._health(st)
                continue
            last_seq = seq
            clean, held = self.clean.process(img, now)
            self.latest_clean = clean
            for name, wk in self.workers.items():
                wk.submit(clean, st if name == "obstacle" else None)

            # local screen: red boxes + this camera's HUD
            local = clean.copy()
            if self.show_boxes:
                self._red_boxes(local)
            self._obstacle(local)
            self._hud(local, st)
            self._status(local)
            cv2.imshow(win, local)

            # streams are encoded on another thread, only if someone is watching.
            # mission stream: down cam gets object names only (no red boxes)
            if self.clients["mission"] > 0:
                mis = clean.copy()
                if self.role == "down":
                    self._labels(mis)
                self.enc_src["mission"] = mis
                self.enc_event.set()
            if self.clients["local"] > 0:
                self.enc_src["local"] = local
                self.enc_event.set()
            labels = self.workers["objects"].result if "objects" in self.workers and self.workers["objects"].result else []
            if labels and time.time() - self.workers["objects"].result_t < 0.5:
                fresh = [l for l in labels if l[5] >= 0.3 and now - self.det_seen.get(l[4], 0) >= 5]
                for l in fresh:
                    self.det_seen[l[4]] = now
                if fresh:
                    self._io(self._log_detections, clean, st, fresh)
            while self.snap_req:
                self._io(self._save_still, clean, st, self.snap_req.pop(0))
            self._recording(st, clean, now)

            self._n += 1
            if now - self._t0 >= 1.0:
                self.fps_out, self._n, self._t0 = self._n / (now - self._t0), 0, now
            self._keys(cv2.waitKey(1) & 0xFF, win)
            self._health(st)

    def _io(self, fn, *args):
        """Disk writes (stills, CSV) run on a background thread, never in the video loop."""
        try:
            self.io_q.put_nowait((fn, args))
        except queue.Full:
            pass

    def _io_worker(self):
        while True:
            fn, args = self.io_q.get()
            try:
                fn(*args)
            except Exception as e:
                print("save error:", e)

    def _encoder(self):
        while True:
            self.enc_event.wait(0.5)
            self.enc_event.clear()
            for name in list(self.enc_src):
                img = self.enc_src.pop(name, None)
                if img is None:
                    continue
                ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
                if ok:
                    with self.jpeg_lock:
                        self.jpeg[name] = buf.tobytes()
                        self.jpeg_lock.notify_all()

    def _window(self, win):
        cv2.namedWindow(win, cv2.WINDOW_NORMAL)
        if self.full:
            cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

    def _keys(self, key, win):
        try:
            closed = cv2.getWindowProperty(win, cv2.WND_PROP_VISIBLE) < 1
        except cv2.error:
            closed = True
        if closed:
            print("window closed: stopping", self.role)
            os._exit(10)   # = gs.py STOPPED_BY_USER, the supervisor does not restart it
        if key == ord("f"):
            self.full = not self.full
            cv2.setWindowProperty(win, cv2.WND_PROP_FULLSCREEN,
                                  cv2.WINDOW_FULLSCREEN if self.full else cv2.WINDOW_NORMAL)
        elif key == ord("b"):
            self.show_boxes = not self.show_boxes
        elif key == ord("s") and self.latest_clean is not None:
            self._save_still(self.latest_clean, self.net.state(), "manual")
        elif key == ord("r"):
            self.rec_manual = not self.rec_manual

    def _health(self, st):
        wk = {n: (w.error or "%.0fms" % w.ms) for n, w in self.workers.items()}
        wk["denoise"] = self.clean.device
        if self.obj_error:
            wk["objects"] = "OFF: " + self.obj_error[:60]
        self.net.health = {"feed": self.feed, "compute": self.compute_desc, "check": self.check_bad,
                           "check_text": self.check_text, "why": self.reason, "fps": round(self.fps_out),
                           "restarts": self.cap.restarts, "started": self.started,
                           "noise": round(self.clean.noise, 1), "workers": wk,
                           "rec": self.rec is not None, "telem": st is not None,
                           "beat": time.time()}


def serve_stream(node):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            name = self.path.split("?")[0].strip("/").replace(".mjpg", "").replace(".jpg", "")
            if self.path.startswith("/health"):
                body = json.dumps(node.net.health).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if name not in ("mission", "local"):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            node.clients[name] += 1
            try:
                # send each frame the moment it is ready, in ONE write, with Nagle off
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            last = None
            try:
                while True:
                    with node.jpeg_lock:
                        node.jpeg_lock.wait_for(lambda: node.jpeg.get(name) is not last, timeout=1.0)
                        jpg = node.jpeg.get(name)
                    if jpg is None or jpg is last:
                        continue
                    last = jpg
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n" % len(jpg)
                                     + jpg + b"\r\n")
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                pass
            finally:
                node.clients[name] -= 1

    port = node.cfg["nodes"][node.role]["web_port"]
    srv = ThreadingHTTPServer(("0.0.0.0", port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("%s camera stream: http://localhost:%d/mission.mjpg" % (node.role, port))
