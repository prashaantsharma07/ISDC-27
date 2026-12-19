#!/usr/bin/env python3
"""Self-test of Vision's MAVLink link against a fake autopilot on a pseudo serial port (Linux).
    .venv/bin/python -I test_telemetry.py
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["MAVLINK20"] = "1"
from pymavlink import mavutil  # noqa: E402

from teammars_vision import Mav  # noqa: E402


def fake_autopilot(fd, stop, rangefinder):
    mav = mavutil.mavlink.MAVLink(open(fd, "wb", buffering=0, closefd=False), srcSystem=1, srcComponent=1)
    m = mavutil.mavlink
    while not stop.is_set():
        mav.heartbeat_send(m.MAV_TYPE_QUADROTOR, m.MAV_AUTOPILOT_ARDUPILOTMEGA, m.MAV_MODE_FLAG_SAFETY_ARMED | 1, 5, 4)
        mav.global_position_int_send(0, 0, 0, 0, 12345, 0, 0, -50, 9000)  # 12.345 m above home, climbing 0.5 m/s
        mav.sys_status_send(0, 0, 0, 0, 15800, 1230, 77, 0, 0, 0, 0, 0, 0)  # 15.8 V, 12.3 A
        if rangefinder.is_set():
            mav.distance_sensor_send(0, 20, 1200, 250, 0, 0, 25, 0)  # 2.50 m, pointing down
        time.sleep(0.05)


def main():
    master, slave = os.openpty()
    path = os.ttyname(slave)

    mav = Mav()
    assert not mav.connect(path, 57600), "silent port must fail verification"
    assert "no heartbeat" in mav.error, mav.error

    stop, rangefinder = threading.Event(), threading.Event()
    threading.Thread(target=fake_autopilot, args=(master, stop, rangefinder), daemon=True).start()
    assert mav.connect(path, 57600), mav.error
    time.sleep(0.6)
    s = mav.state()
    assert s["connected"] and s["sysid"] == 1 and s["vehicle"] == "Quadrotor", s
    v = s["values"]
    assert abs(v["alt"] - 12.345) < 1e-6 and v["alt_src"] == "above home", v
    assert v["volt"] == 15.8 and v["curr"] == 12.3 and v["armed"], v

    rangefinder.set()  # low over the ground: the rangefinder wins
    time.sleep(0.4)
    v = mav.state()["values"]
    assert v["alt"] == 2.5 and v["alt_src"] == "rangefinder", v

    stop.set()  # drone goes silent: link shows as lost after 3 s
    time.sleep(3.3)
    assert not mav.state()["connected"]
    mav.close()
    print("telemetry self-test OK")


if __name__ == "__main__":
    main()
