"""Local web server for the PILOT and MISSION screens (opened full-screen in a browser).

Standard library only. Pushes live data to the page with Server-Sent Events,
serves offline map tiles from ./tiles/{z}/{x}/{y}.(jpg|png), and the APIs the
pages use (markers, sensor readings, screenshot).
"""
import csv
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from . import config as C

WEB = os.path.join(C.ROOT, "web")
EMPTY_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478"
    "9c63000100000500010d0a2db40000000049454e44ae426082")


class App:
    """What the HTTP handler needs from the role (pilot or mission)."""

    def __init__(self, cfg, role, net, hub=None):
        self.cfg, self.role, self.net, self.hub = cfg, role, net, hub
        self.tiles = C.path(cfg, cfg["map"]["tile_dir"])
        self.readings_path = os.path.join(C.data_dir(cfg, "mission"), "readings.csv")
        self.lock = threading.Lock()

    def state(self):
        if self.hub is not None:
            s = self.hub.snapshot(with_trail=(self.role == "pilot"))
        else:
            s = self.net.state()
        return {"role": self.role, "now": time.time(), "state": s, "links": self.net.links(),
                "cams": {r: "http://%s:%d" % (self.cfg["nodes"][r]["ip"], self.cfg["nodes"][r]["web_port"])
                         for r in ("front", "down")},
                "sensor_names": {k: v for k, v in self.cfg.get("sensors", {}).items() if not k.startswith("_")},
                "map": self.cfg["map"]}

    # ---- markers: owned by the pilot hub; the mission screen asks the pilot
    def marker(self, body):
        op = body.get("op", "add")
        if self.hub is None:
            self.net.send("pilot", {"k": "cmd", "from": self.role, "cmd": "marker", "body": body})
            return {"ok": True, "forwarded": True}
        if op == "add":
            return {"ok": True, "id": self.hub.add_marker(body["lat"], body["lon"], body.get("label", ""))}
        if op == "del":
            self.hub.del_marker(body["id"])
        elif op == "clear":
            self.hub.clear_markers()
        return {"ok": True}

    # ---- mission: log one sensor reading with position and height
    def log_reading(self, body):
        st = self.net.state() if self.hub is None else self.hub.snapshot()
        if not st:
            return {"ok": False, "error": "no telemetry"}
        row = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "zone": body.get("zone", ""),
               "note": body.get("note", ""),
               "lat": st.get("lat"), "lon": st.get("lon"),
               "alt_ft": None if st.get("alt_m") is None else round(st["alt_m"] * 3.28084, 1),
               "alt_src": st.get("alt_src")}
        for k, v in st.get("sensors", {}).items():
            row[k] = round(v[0], 3)
        with self.lock:
            new = not os.path.exists(self.readings_path)
            old_rows = []
            if not new:
                with open(self.readings_path, newline="", encoding="utf-8") as f:
                    old_rows = list(csv.DictReader(f))
            fields = list(dict.fromkeys(list(old_rows[0].keys() if old_rows else []) + list(row.keys())))
            with open(self.readings_path, "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=fields)
                w.writeheader()
                for r in old_rows + [row]:
                    w.writerow(r)
        # ask the down camera to save a full-quality still for this reading
        self.net.send("down", {"k": "cmd", "from": self.role, "cmd": "snapshot",
                               "tag": "zone%s_%s" % (row["zone"], time.strftime("%H%M%S"))})
        return {"ok": True, "row": row}

    def readings(self):
        try:
            with open(self.readings_path, newline="", encoding="utf-8") as f:
                return list(csv.DictReader(f))
        except OSError:
            return []

    def screenshot(self):
        out = os.path.join(C.data_dir(self.cfg, "mission", "screenshots"),
                           "mission_%s.png" % time.strftime("%Y%m%d_%H%M%S"))
        return take_screenshot(out)


def take_screenshot(out):
    """Whole-screen PNG on Windows and Linux (Xorg). On Ubuntu Wayland falls back to gnome-screenshot."""
    try:
        import mss
        import mss.tools
        with mss.mss() as sct:
            shot = sct.grab(sct.monitors[1])
            mss.tools.to_png(shot.rgb, shot.size, output=out)
        return {"ok": True, "file": out}
    except Exception as e:
        err = str(e)
    if sys.platform.startswith("linux"):
        for cmd in (["gnome-screenshot", "-f", out], ["grim", out], ["spectacle", "-b", "-n", "-o", out]):
            if shutil.which(cmd[0]):
                try:
                    subprocess.run(cmd, timeout=10, check=True)
                    return {"ok": True, "file": out}
                except Exception as e:
                    err = str(e)
    return {"ok": False, "error": err}


def make_handler(app):
    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json", cache=False):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400" if cache else "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)

        def _file(self, path, cache=False):
            try:
                with open(path, "rb") as f:
                    data = f.read()
            except OSError:
                return self._send(404, {"error": "not found"})
            self._send(200, data, mimetypes.guess_type(path)[0] or "application/octet-stream", cache)

        def do_GET(self):
            u = urlparse(self.path)
            p = u.path
            if p == "/":
                self.send_response(302)
                self.send_header("Location", "/" + app.role)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif p in ("/pilot", "/mission"):
                self._file(os.path.join(WEB, p[1:] + ".html"))
            elif p.startswith("/static/"):
                f = os.path.normpath(os.path.join(WEB, p[len("/static/"):]))
                if not f.startswith(os.path.normpath(WEB)):
                    return self._send(403, {"error": "no"})
                self._file(f, cache=True)
            elif p.startswith("/tiles/"):
                parts = p.split("/")[2:]
                if len(parts) == 3 and all(x.split(".")[0].isdigit() for x in parts):
                    z, x, y = (x.split(".")[0] for x in parts)
                    for ext in ("jpg", "png"):
                        f = os.path.join(app.tiles, z, x, "%s.%s" % (y, ext))
                        if os.path.exists(f):
                            return self._file(f, cache=True)
                self._send(200, EMPTY_PNG, "image/png")
            elif p == "/favicon.ico":
                self._send(200, EMPTY_PNG, "image/png", cache=True)
            elif p == "/api/state":
                self._send(200, app.state())
            elif p == "/api/readings":
                self._send(200, app.readings())
            elif p == "/events":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                hz = float(parse_qs(u.query).get("hz", ["5"])[0])
                try:
                    while True:
                        self.wfile.write(b"data: " + json.dumps(app.state()).encode() + b"\n\n")
                        self.wfile.flush()
                        time.sleep(1.0 / hz)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            n = int(self.headers.get("Content-Length", "0") or 0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._send(400, {"error": "bad json"})
            p = urlparse(self.path).path
            try:
                if p == "/api/marker":
                    return self._send(200, app.marker(body))
                if p == "/api/reading":
                    return self._send(200, app.log_reading(body))
                if p == "/api/screenshot":
                    return self._send(200, app.screenshot())
            except Exception as e:
                return self._send(500, {"ok": False, "error": str(e)})
            self._send(404, {"error": "not found"})

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", "0")
            self.end_headers()

    return H


def serve(app, port):
    srv = ThreadingHTTPServer(("0.0.0.0", port), make_handler(app))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print("%s screen: http://localhost:%d/%s" % (app.role, port, app.role))
    return srv
