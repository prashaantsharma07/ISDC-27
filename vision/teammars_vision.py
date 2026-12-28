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
BRAND = os.path.join(os.path.dirname(HERE), "brand")  # shared with the Ground Station
BRAND_FILES = {"/theme.js": "theme.js", "/intro.js": "intro.js", "/logo.png": "vision_icon.png"}
# OS-specific parts (camera list and names, capture backend, IPs, settings paths) come from the
# platform layer at the repo root, so Vision runs the same on Linux, Windows and macOS
sys.path.insert(0, os.path.dirname(HERE))
try:
    import teammars_platform as tp
except ImportError:  # Vision copied out of the repo: Linux behaviour as before
    tp = None
sys.path.insert(0, HERE)  # python -I leaves this folder out
try:
    import feed_beta  # "Clear view" beta: not in the repo yet, only on laptops that test it
except ImportError:
    feed_beta = None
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
        self.beta = {"straighten": 0, "clean": 0} if feed_beta else None
        self.fix = feed_beta.Fix() if feed_beta else None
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
                "cam_gen": self.cam_gen, "beta": self.beta, "frame_age": round(time.time() - self.frame_t, 1) if self.frame_t else None}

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

    def _beta(self, step, frame, fix):
        """One step of the Clear view beta. An error switches the beta off: the picture always goes on."""
        if not (self.beta and self.beta[step]):
            return frame
        try:
            return getattr(fix, step)(frame, self.beta[step])
        except Exception as e:
            self.beta, self.error = None, f"Clear view switched off: {type(e).__name__}: {e}"
            return frame

    def render(self, frame, height, fix):
        """Frame as viewers see it: resized, AI overlay. Boxes older than 1 s are dropped."""
        h, w = frame.shape[:2]
        if height and height < h:
            # sizes in multiples of 16: some GPU JPEG decoders in browsers mis-decode odd sizes
            nh, nw = height // 16 * 16, int(w * height / h) // 16 * 16
            frame = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
        else:
            frame = frame.copy()
        frame = self._beta("clean", frame, fix)
        if self.mode == "edges":
            frame = edges(frame)
        elif self.mode in ("yolo", "motion") and time.time() - self.det_time < 1.0:
            draw(frame, self.dets)
        return self._beta("straighten", frame, fix)  # after the boxes, so they stay on their objects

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
            ok, jpg = cv2.imencode(".jpg", self.render(frame, SIZES[self.size], self.fix), [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                with self.new_jpeg:
                    self.jpeg = jpg.tobytes()
                    self.new_jpeg.notify_all()

    def snapshot(self) -> bytes | None:
        frame = self.frame
        if frame is None:
            return None
        ok, jpg = cv2.imencode(".jpg", self.render(frame, 0, feed_beta and feed_beta.Fix()), [cv2.IMWRITE_JPEG_QUALITY, 95])
        return jpg.tobytes() if ok else None


# ------------------------------------------------------------------ server
class Vision:
    def __init__(self, port: int, default_mode: str):
        self.port, self.default_mode = port, default_mode
        self.feeds: dict[str, Feed] = {}
        self.lock = threading.Lock()
        self.net_count = 0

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
                "port": self.port, "telemetry_url": telemetry_camera1_url()}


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

        def _file(self, name, folder=WEB, ctype="text/html; charset=utf-8"):
            with open(os.path.join(folder, name), "rb") as fh:
                self._send(200, fh.read(), ctype)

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
            if path in BRAND_FILES and os.path.isdir(BRAND):
                return self._file(BRAND_FILES[path], BRAND, "image/png" if path.endswith(".png") else "text/javascript; charset=utf-8")
            if path == "/api/state":
                return self._json(dict(app.state(), local=self._local()))
            if path == "/api/devices":
                if not self._local():
                    return self._json([])
                skip = {f.src for f in app.feeds.values() if isinstance(f.src, int)}
                return self._json(probe_devices(skip))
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
                for k in feed.beta or ():
                    if type(body.get(k)) is int:
                        feed.beta[k] = min(100, max(0, body[k]))
                if body.get("restart"):
                    feed.restart()
                return self._json(feed.state())
            if not self._local():  # starting, stopping and quitting only on the host laptop
                return self._json({"error": "only on the laptop that runs Vision"}, 403)
            if parts == ["api", "start"] and str(body.get("source", "")).strip():
                return self._json(app.start(str(body["source"]), body.get("mode")).state())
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
        server = (tp.WebServer if tp else ThreadingHTTPServer)((a.host, a.port), make_handler(app))
    except OSError:
        # already running (second click on the dock icon): just show it
        print(f"Vision is already running on port {a.port}; opening it.")
        if not a.no_browser:
            webbrowser.open(f"http://localhost:{a.port}/")
        return
    server.daemon_threads = True
    first = None
    for s in a.source:
        feed = app.start(s)
        first = first or feed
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
