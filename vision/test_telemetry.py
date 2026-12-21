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
        mav.global_position_int_send(0, 303564000, 763625000, 0, 12345, 0, 0, -50, 9000)  # 12.345 m above home, climbing 0.5 m/s
        mav.sys_status_send(0, 0, 0, 0, 15800, 1230, 77, 0, 0, 0, 0, 0, 0)  # 15.8 V, 12.3 A
        if rangefinder.is_set():
            mav.distance_sensor_send(0, 20, 1200, 250, 0, 0, 25, 0)  # 2.50 m, pointing down
        time.sleep(0.05)


def main():
    master, slave = os.openpty()
    path = os.ttyname(slave)

    mav = Mav()
    assert not mav.connect(path, 57600), "silent port must fail verification"
    assert "no heartbeat" in mav.error and mav.state()["on"], mav.error  # ...but the link stays on, retrying

    # drone powered on only after Connect was pressed: picked up without pressing Connect again
    stop, rangefinder = threading.Event(), threading.Event()
    threading.Thread(target=fake_autopilot, args=(master, stop, rangefinder), daemon=True).start()
    for _ in range(80):
        if mav.state()["connected"]:
            break
        time.sleep(0.1)
    assert mav.state()["connected"], mav.state()
    assert mav.connect(path, 57600), mav.error
    time.sleep(0.6)
    s = mav.state()
    assert s["connected"] and s["sysid"] == 1 and s["vehicle"] == "Quadrotor", s
    v = s["values"]
    assert abs(v["alt"] - 12.345) < 1e-6 and v["alt_src"] == "above home", v
    assert v["volt"] == 15.8 and v["curr"] == 12.3 and v["armed"], v
    assert abs(v["lat"] - 30.3564) < 1e-6 and abs(v["lon"] - 76.3625) < 1e-6, v

    rangefinder.set()  # low over the ground: the rangefinder wins
    time.sleep(0.4)
    v = mav.state()["values"]
    assert v["alt"] == 2.5 and v["alt_src"] == "rangefinder", v

    # 3D flight: records the path, marks points with notes, saves after every change, reloads after a restart
    import tempfile
    from teammars_vision import Flight
    folder = tempfile.mkdtemp()
    fl = Flight(mav, folder)
    fl.start()
    time.sleep(1.5)
    m = fl.mark("red box")
    st = fl.state()
    assert st["active"] and st["n"] >= 1 and st["origin"] == [30.3564, 76.3625] and m and m["note"] == "red box", st
    assert abs(m["z"] - 2.5) < 1e-6 and abs(m["lat"] - 30.3564) < 1e-6, m  # the drone sits on home, 2.5 m up
    assert fl.mark("on the path", at=0)["id"] == 2 and fl.edit(1, "red box, north side") and fl.edit(2, delete=True)
    fl.stop()
    again = Flight(mav, folder).state()
    assert not again["active"] and [x["note"] for x in again["markers"]] == ["red box, north side"], again

    stop.set()  # drone goes silent (out of range): lost after 3 s, last values kept, port reopened
    time.sleep(3.3)
    s = mav.state()
    assert not s["connected"] and s["on"] and s["values"]["volt"] == 15.8, s
    time.sleep(3.5)
    assert mav.state()["reconnects"] >= 1 and "reconnecting" in mav.state()["error"], mav.state()

    stop.clear()  # back in range: connected again without touching anything
    threading.Thread(target=fake_autopilot, args=(master, stop, rangefinder), daemon=True).start()
    for _ in range(60):
        if mav.state()["connected"]:
            break
        time.sleep(0.1)
    assert mav.state()["connected"], mav.state()
    mav.close()
    assert not mav.state()["on"]
    print("telemetry self-test OK")


if __name__ == "__main__":
    main()
