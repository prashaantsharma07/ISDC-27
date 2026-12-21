"""Self-test: a camera that freezes (open, but read() hangs) is reopened by the 3 s watchdog, and by Reconnect.
    .venv/bin/python -I test_camera.py
"""
import os
import sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import teammars_vision as tv
real, frozen = tv.test_frame, threading.Event()
def maybe_frozen(t):
    if frozen.is_set() and threading.current_thread().name == first[0]:
        time.sleep(3600)  # this reader hangs inside the "driver"
    return real(t)
tv.test_frame = maybe_frozen
first = [None]
f = tv.Feed("test", "test", "off", "Test pattern")
time.sleep(1)
first[0] = [t.name for t in threading.enumerate() if "_read" in t.name][0]
seq = f.seq; frozen.set(); time.sleep(1.5)
assert f.seq - seq < 3, "frozen reader should stop the picture"
time.sleep(3.5)
assert f.restarts == 1 and f.connected, (f.restarts, f.connected)
seq = f.seq; time.sleep(1); assert f.seq - seq > 20, "picture back after the watchdog restart"
f.restart(); time.sleep(1); assert f.restarts == 2 and f.connected and f.cam_gen == 2
print("camera freeze self-test OK:", f.state()["why"])
