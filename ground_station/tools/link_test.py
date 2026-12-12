#!/usr/bin/env python3
"""Is MAVLink arriving? Listens on the radio (or a given port) and says what it hears.

    .venv/bin/python tools/link_test.py                  # the port the ground station would pick
    .venv/bin/python tools/link_test.py /dev/ttyUSB0 57600

Stop the Pilot role (and close Telemetry/QGC) first: only one program can read a serial port.
"""
import os
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from gs.telemetry import find_radio, mavutil, port_users  # noqa: E402

SECONDS = 8


def main():
    from serial.tools import list_ports
    print("Serial ports:")
    for p in list_ports.comports():
        if p.vid is not None:
            print("  %-14s %04x:%04x  %s" % (p.device, p.vid, p.pid or 0, p.description))
    dev = sys.argv[1] if len(sys.argv) > 1 else find_radio()
    baud = int(sys.argv[2]) if len(sys.argv) > 2 else 57600
    if not dev:
        print("\nNO RADIO FOUND: plug in the 433 MHz USB radio (or the Pixhawk USB cable).")
        return 1
    users = port_users(dev)
    if users:
        print("\n%s is ALSO OPEN IN: %s  -> close it, or the data is split between programs." % (dev, ", ".join(users)))
    if not os.access(dev, os.R_OK | os.W_OK):
        print("\nNo permission for %s: sudo usermod -aG dialout $USER, then log out and in." % dev)
        return 1
    print("\nListening on %s at %d baud for %d s..." % (dev, baud, SECONDS))
    conn = mavutil.mavlink_connection(dev, baud=baud, source_system=255, source_component=190)
    types, hbs, bad, last = Counter(), Counter(), 0, {}
    end = time.time() + SECONDS
    while time.time() < end:
        m = conn.recv_match(blocking=True, timeout=0.5)
        if m is None:
            continue
        t = m.get_type()
        if t == "BAD_DATA":
            bad += 1
            continue
        types[t] += 1
        last[t] = m
        if t == "HEARTBEAT":
            hbs[(m.get_srcSystem(), m.get_srcComponent(), mavutil.mode_string_v10(m))] += 1
    conn.close()

    good = sum(types.values())
    print("\nmessages: %d good, %d garbled" % (good, bad))
    for (sysid, comp, mode), n in sorted(hbs.items()):
        print("  heartbeat  system %d  component %d  mode %s  x%d" % (sysid, comp, mode, n))
    for k in ("GLOBAL_POSITION_INT", "VFR_HUD", "SYS_STATUS", "GPS_RAW_INT", "RADIO_STATUS", "NAMED_VALUE_FLOAT"):
        if k in last:
            print("  %-20s %s" % (k, {f: getattr(last[k], f) for f in last[k].get_fieldnames()[:6]}))
    print("  all types:", ", ".join("%s x%d" % kv for kv in types.most_common()))

    print("\nVERDICT:", end=" ")
    if good == 0 and bad == 0:
        print("nothing at all. Drone powered? Radios paired (solid green)? Right port?")
    elif bad > good:
        print("mostly garbled: wrong baud (try 115200 or 57600) or another program reading the port.")
    elif not hbs:
        print("data but no heartbeat.")
    elif not any(s == 1 for s, c, _ in hbs):
        print("heartbeat from system %s, but config.json expects autopilot_sysid 1." % sorted(hbs)[0][0])
    else:
        print("link OK. If the pilot screen still shows nothing, send ~/.cache/teammars-gs/pilot.log")
    return 0


if __name__ == "__main__":
    sys.exit(main())
