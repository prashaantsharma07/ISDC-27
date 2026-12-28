#!/usr/bin/env python3
"""Self-test: the real server, started on free ports with a temporary data folder, against a fake drone over UDP.
    python -I test_ground_station.py
"""
import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

os.environ["MAVLINK20"] = "1"
from pymavlink import mavutil  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
M = mavutil.mavlink


def free_port(kind):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


WEB_PORT, MAV_PORT = free_port(socket.SOCK_STREAM), free_port(socket.SOCK_DGRAM)


class Drone(threading.Thread):
    """Autopilot (system 1), sensor PCB (system 42) and another ground station (system 255) on one link."""

    def __init__(self):
        super().__init__(daemon=True)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.silent = self.armed = self.rangefinder = False
        self.position = self.pcb = True
        self.lat, self.alt, self.gas = 303564000, 12345, 412.0

    def write(self, data):
        self.sock.sendto(bytes(data), ("127.0.0.1", MAV_PORT))

    def run(self):
        fc, pcb, gcs = (M.MAVLink(self, srcSystem=n, srcComponent=c) for n, c in ((1, 1), (42, 191), (255, 190)))
        while True:
            time.sleep(0.05)
            if self.silent:
                continue
            armed = M.MAV_MODE_FLAG_SAFETY_ARMED if self.armed else 0
            fc.heartbeat_send(M.MAV_TYPE_QUADROTOR, M.MAV_AUTOPILOT_ARDUPILOTMEGA, armed | 1, 5, 4)
            pcb.heartbeat_send(M.MAV_TYPE_ONBOARD_CONTROLLER, M.MAV_AUTOPILOT_INVALID, 0, 0, 4)
            fc.sys_status_send(0, 0, 0, 0, 15800, 1230, 77, 0, 0, 0, 0, 0, 0)  # 15.8 V, 12.3 A
            if self.position:
                fc.global_position_int_send(0, self.lat, 763625000, 0, self.alt, 0, 0, -50, 9000)
            if self.rangefinder:
                fc.distance_sensor_send(0, 20, 1200, 250, 0, 0, 25, 0)  # 2.50 m, pointing down
            if self.pcb:
                pcb.named_value_float_send(0, b"GAS_CO", self.gas)
                pcb.named_value_float_send(0, b"BARO_T", float("nan"))  # a broken sensor
            gcs.named_value_float_send(0, b"GAS_CO", 9999.0)


def call(path, body=None, origin=None, code=200):
    c = http.client.HTTPConnection("127.0.0.1", WEB_PORT, timeout=10)
    c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body),
              {"Origin": origin} if origin else {})
    r = c.getresponse()
    data = r.read()
    c.close()
    assert r.status == code, (path, body, r.status, data[:300])
    return json.loads(data) if r.headers["Content-Type"] == "application/json" else data


def wait(what, check, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        try:
            got = check()
        except OSError:  # server still starting
            got = None
        if got:
            return got
        time.sleep(0.05)
    raise AssertionError("waited in vain: " + what)


def start(folder):
    p = subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "ground_station.py"), "--no-browser",
                          "--host", "127.0.0.1", "--port", str(WEB_PORT), "--data", folder])
    wait("server up", lambda: call("/api/state"), 20)
    return p


def step(text):
    print("ok:", text, flush=True)


def main():
    tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
    data, flights = tmp.name, os.path.join(tmp.name, "flights")
    os.makedirs(flights)

    def put(name, obj, minutes_old=0):
        with open(os.path.join(flights, name), "w") as f:
            f.write(obj if isinstance(obj, str) else json.dumps(obj))
        t = time.time() - 60 * minutes_old
        os.utime(os.path.join(flights, name), (t, t))

    with open(os.path.join(data, "link.json"), "w") as f:
        json.dump({"port": f"udpin:127.0.0.1:{MAV_PORT}", "baud": 57600, "on": True}, f)
    old, broken, odd = (f"flight_2020-01-0{n}_10-00-00.json" for n in (1, 2, 3))
    put(old, {"started": 100, "ended": 0, "next_id": 1, "marks": [], "points": [[107.5, 1.0, 2.0, 3.0, "above home", 15.0, {}]]}, 60)
    put(broken, '{"started": 1, "poi')
    put(odd, [1, 2])

    drone = Drone()
    server = start(data)
    try:
        state = lambda: call("/api/state")  # noqa: E731

        time.sleep(3.2)
        s = state()
        assert s["link"]["on"] and not s["link"]["connected"] and str(MAV_PORT) in s["link"]["error"], s
        assert s["drone"] is None and s["values"] == {} and not s["recording"], s
        assert [(f["file"], f["ended"]) for f in call("/api/flights")] == [(old, 107.5)]
        step("waiting link says what to do; unfinished old flight closed; damaged files do not break the list")

        drone.start()  # powered on after the server: picked up by itself
        s = wait("link", lambda: (x := state())["link"]["connected"] and "GAS_CO" in x["sensors"] and x["drone"] and x)
        v = s["values"]
        assert s["link"]["sysid"] == 1 and s["link"]["vehicle"] == "Quadrotor" and s["link"]["error"] == "", s
        assert v["alt"] == 12.345 and v["alt_src"] == "above home" and v["volt"] == 15.8 and v["curr"] == 12.3, v
        assert v["armed"] is False and v["climb"] == 0.5 and s["drone"]["lat"] == 30.3564 and s["drone"]["lon"] == 76.3625, s
        assert s["sensors"] == {"GAS_CO": 412.0}, s["sensors"]  # not 9999 from system 255, no NaN
        step("values and sensors decoded")

        call("/api/mark", {}, code=409)  # nothing is being recorded
        drone.armed = True
        s = wait("auto start", lambda: (x := state())["recording"] and x)
        file = s["current"]
        wait("path", lambda: call("/api/flight")["n"] >= 2)
        f = call("/api/flight")
        assert f["file"] == file and f["recording"] and f["ended"] == 0 and f["points"][0][1:] == [30.3564, 76.3625, 12.35], f
        assert len(call(f"/api/flight?file={file}&since=1")["points"]) >= 1
        step("recording starts by itself on arming")

        first = call("/api/mark", {"name": "  red   box "})
        assert first["id"] == 1 and first["name"] == "red box" and first["sensors"] == {"GAS_CO": 412.0}, first
        assert first["alt"] == 12.35 and first["alt_src"] == "above home" and first["volt"] == 15.8, first
        drone.gas, drone.lat, drone.rangefinder = 700.0, 303565000, True  # 11 m north, low over the ground
        wait("moved", lambda: (p := call("/api/flight")["points"][-1])[1] == 30.3565 and p[3] == 2.5)
        now, past = call("/api/mark", {}), call("/api/mark", {"file": file, "at": 0})
        assert "auto" not in now
        assert now["lat"] == 30.3565 and now["alt"] == 2.5 and now["alt_src"] == "rangefinder", now
        assert now["sensors"] == {"GAS_CO": 700.0} and now["name"] == "Point 2", now
        assert past["lat"] == 30.3564 and past["alt"] == 12.35 and past["sensors"] == {"GAS_CO": 412.0}, past
        assert past["t"] == f["points"][0][0], past
        step("mark now; mark on the past path keeps the data of that moment")

        drone.rangefinder = False
        wait("stale rangefinder dropped", lambda: state()["values"]["alt"] == 12.345, 3)
        assert call("/api/mark/edit", {"file": file, "id": 3, "name": "x" * 200})["name"] == "x" * 80
        assert call("/api/mark/delete", {"file": file, "id": 2}) == {"ok": True}
        call("/api/mark/delete", {"file": file, "id": 2}, code=404)
        for at in (-1, 10 ** 6, "0", True, None):
            call("/api/mark", {"file": file, "at": at}, code=400)
        step("rename, delete, wrong points refused")

        for bad in ("../link.json", "..%2Flink.json", "flight_2020-01-01_10-00-00.json%00", "/etc/passwd", "link.json"):
            call("/api/flight?file=" + bad, code=400)
        call("/api/mark", {"file": "../link.json", "at": 0}, code=400)
        call("/api/flight?file=flight_1999-01-01_10-00-00.json", code=404)
        for bad in ("/../ground_station.py", "/%2e%2e/ground_station.py", "/leaflet/../../link.json", "/leaflet"):
            call(bad, code=404)
        assert b"Leaflet" in call("/leaflet/leaflet.js") and call("/logo.png")[:4] == b"\x89PNG"
        call("/api/record", {"on": False}, origin="http://evil.example", code=403)
        call("/api/record", {"on": False}, origin="null", code=403)
        assert call("/api/record", {"on": True}, origin=f"http://127.0.0.1:{WEB_PORT}")["current"] == file
        call("/api/link", {"port": "auto", "baud": 1}, code=400)
        call("/api/mark", [], code=400)
        step("bad file names, paths, bodies and foreign websites refused")

        drone.pcb = False  # the PCB dies, the drone flies on: its readings must disappear, not freeze
        wait("stale sensor dropped", lambda: state()["sensors"] == {}, 7)
        assert call("/api/mark", {"name": "no sensors"})["sensors"] == {} and state()["link"]["connected"]
        time.sleep(1.2)
        n = call("/api/flight")["n"]
        assert call("/api/mark", {"file": file, "at": n - 1})["sensors"] == {}
        drone.pcb = True
        step("stale sensor dropped from the page, the path and the marks")

        drone.position = False
        time.sleep(3.3)
        n = call("/api/flight")["n"]
        call("/api/mark", {}, code=409)
        time.sleep(1.2)
        assert call("/api/flight")["n"] == n and state()["link"]["connected"]
        drone.position = True
        step("frozen position is neither marked nor recorded")

        drone.silent = True
        s = wait("reconnecting", lambda: (x := state())["link"]["reconnects"] >= 2 and x, 12)
        assert not s["link"]["connected"] and s["link"]["on"] and "reconnecting" in s["link"]["error"], s
        assert s["values"]["volt"] == 15.8 and s["drone"]["lat"] == 30.3565 and s["drone"]["age"] > 3, s
        assert s["sensors"] == {} and s["recording"], s
        drone.silent = False
        wait("back by itself", lambda: state()["link"]["connected"], 5)
        step("link lost: last values stay, reconnects climb, comes back by itself")

        n = call("/api/flight")["n"]
        time.sleep(5.5)
        server.kill()  # crash in the air
        server.wait()
        server = start(data)
        f = call("/api/flight")
        assert f["file"] == file and f["recording"] and f["n"] >= n and len(f["marks"]) == 4, f
        wait("path goes on", lambda: call("/api/flight")["n"] > f["n"] + 1)
        step("crash in the air: the same flight goes on")

        again = subprocess.run([sys.executable, "-I", os.path.join(HERE, "ground_station.py"), "--no-browser",
                                "--port", str(WEB_PORT), "--data", data], capture_output=True, text=True, timeout=20)
        assert again.returncode == 0 and "already running" in again.stdout, again
        step("second start only opens the running one")

        assert not call("/api/record", {"on": False})["recording"]
        time.sleep(1)
        assert not state()["recording"]  # still armed, but the user pressed Stop
        call("/api/mark", {}, code=409)
        late = call("/api/mark", {"file": file, "at": 0, "name": "after the flight"})
        assert late["sensors"] == {"GAS_CO": 412.0} and late["alt"] == 12.35, late
        assert call("/api/mark/edit", {"file": file, "id": 1, "name": ""})["name"] == "Point 1"
        assert call("/api/mark", {"file": old, "at": 0})["t"] == 107.5
        assert call("/api/link", {"disconnect": True})["on"] is False
        server.kill()
        server.wait()
        server = start(data)
        f, s = call("/api/flight"), state()
        assert f["file"] == file and not f["recording"] and f["ended"] > f["started"], f
        assert [m["name"] for m in f["marks"]] == ["Point 1", "x" * 80, "no sensors", "Point 5", "after the flight"], f["marks"]
        assert call("/api/flights")[1] == {"file": old, "started": 100, "ended": 107.5, "points": 1, "marks": 1}
        assert not s["link"]["on"] and s["link"]["error"] == "" and not s["recording"], s
        step("marks after the flight; everything, and the disconnect, survive a restart")
    finally:
        server.kill()
        server.wait()
        tmp.cleanup()
    print("Ground Station self-test OK")


if __name__ == "__main__":
    main()
