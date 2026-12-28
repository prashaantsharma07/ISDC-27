"""Self-test of detection logging: python -I test_detlog.py"""
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detlog  # noqa: E402

marks = []


class Stub(BaseHTTPRequestHandler):
    def do_POST(self):
        marks.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.send_response(200)
        self.end_headers()

    def log_message(self, *a):
        pass


server = HTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=server.serve_forever, daemon=True).start()
detlog.GS_URL = f"http://127.0.0.1:{server.server_port}/api/mark"
detlog.FOLDER = tempfile.mkdtemp()

frame = np.zeros((48, 64, 3), np.uint8)
bag = [(0.1, 0.1, 0.5, 0.5, "backpack 0.90")]
keep = lambda f, d: f


def run(dets, n, pin=True):
    for _ in range(n):
        detlog.check("video0", frame, dets, keep, pin)


run(bag, detlog.FRAMES - 1)
run([], 1)  # a gap starts the count again
run(bag, detlog.FRAMES - 1)
assert not detlog._last
run(bag, 10)  # logged once, then the cooldown holds
for _ in range(50):
    if marks:
        break
    time.sleep(0.1)
time.sleep(0.2)
assert len(marks) == 1 and marks[0]["name"].startswith("backpack "), marks
assert len(os.listdir(detlog.FOLDER)) == 1 and marks[0]["auto"] is True
detlog.save("video2", "car", frame)  # pins off: snapshot only
assert len(marks) == 1 and len(os.listdir(detlog.FOLDER)) == 2
server.shutdown()
server.server_close()
detlog.save("video0", "car", frame, True)  # Ground Station gone: no exception, snapshot kept
assert len(os.listdir(detlog.FOLDER)) >= 2
print("detection log: OK")
