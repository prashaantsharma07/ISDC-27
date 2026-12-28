"""Detection logging: save a snapshot of a wanted object and pin it on the Ground Station map."""
from __future__ import annotations

import json
import os
import threading
import time
import urllib.request

import cv2

GS_URL = os.environ.get("TEAMMARS_GS_URL", "http://127.0.0.1:8080").rstrip("/") + "/api/mark"
FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "detections")
WANTED = ("car", "backpack")  # YOLO class names to log
FRAMES = 3  # detector results in a row before an object counts
COOLDOWN = 15.0  # seconds before the same object is logged again on the same feed

_streak: dict = {}
_last: dict = {}


def check(feed_id: str, frame, dets, draw, pin: bool = False):
    """Call once per detector result. Saving happens on its own thread, so detection never waits."""
    seen = {d[4].rsplit(" ", 1)[0] for d in dets}  # labels look like "person 0.87"
    for name in WANTED:
        key = (feed_id, name)
        _streak[key] = _streak.get(key, 0) + 1 if name in seen else 0
        now = time.monotonic()
        if _streak[key] >= FRAMES and now - _last.get(key, -COOLDOWN) >= COOLDOWN:
            _last[key] = now
            threading.Thread(target=save, args=(feed_id, name, draw(frame.copy(), dets), pin), daemon=True).start()


def save(feed_id: str, name: str, frame, pin: bool = False):
    try:
        os.makedirs(FOLDER, exist_ok=True)
        path = os.path.join(FOLDER, f"{time.strftime('%Y%m%d-%H%M%S')}-{feed_id}-{name}.jpg")
        if not cv2.imwrite(path, frame):
            print(f"Detection log: could not write {path}", flush=True)
        if not pin:
            return
        body = json.dumps({"name": f"{name} {time.strftime('%H:%M:%S')}", "auto": True}).encode()
        req = urllib.request.Request(GS_URL, body, {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=3).close()
    except OSError as e:  # Ground Station closed, not recording or no GPS: the snapshot is kept
        print(f"Detection log: no map pin ({e})", flush=True)
