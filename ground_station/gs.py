#!/usr/bin/env python3
"""ISDC 2027 ground station.

  python gs.py pilot      # laptop with the 433 MHz telemetry radio
  python gs.py mission    # mission / PPT laptop
  python gs.py front      # laptop with the FRONT camera capture card
  python gs.py down       # laptop with the DOWN camera capture card
  python gs.py check      # checks this laptop: Python packages, camera, radio, network, models, GPU
  python gs.py sim-drone  # fake drone for rehearsal (see README)

Before a role starts, the self-check runs automatically for that role (GPU,
packages, camera / radio, models, map tiles); the result is printed, saved to
flight_data/logs/check_<role>.txt and shown on the screens. Problems never stop the
start-up. --skip-check skips it.

Every role runs under a supervisor that restarts it within ~2 s if it crashes
or hangs. Use --config FILE for another config (e.g. config_local.json).
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gs import config as C  # noqa: E402

ROLES = ("pilot", "mission", "front", "down")


def child(role, cfg):
    from gs import roles
    if role == "pilot":
        roles.run_pilot(cfg)
    elif role == "mission":
        roles.run_mission(cfg)
    else:
        roles.run_cam(cfg, role)


def startup_check(role, cfg):
    """Run the quick self-check for this role; print it, save it, never block the start."""
    import contextlib
    import io
    from gs.check import run
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            bad = run(cfg, role_hint=role, startup=True)
    except Exception as e:
        buf.write("self-check crashed: %s: %s\n" % (type(e).__name__, e))
        bad = 1
    text = buf.getvalue()
    print("---- automatic self-check (%s) ----" % role)
    print(text.rstrip())
    print("-----------------------------------")
    try:
        path = os.path.join(C.data_dir(cfg, "logs"), "check_%s.txt" % role)
        with open(path, "w", encoding="utf-8") as f:
            f.write("problems=%d\ntime=%s\n%s" % (bad, time.strftime("%Y-%m-%d %H:%M:%S"), text))
    except OSError:
        pass
    return bad


def supervise(role, cfg_path, cfg):
    """Keep the role alive: restart on exit, and kill+restart if it stops beating."""
    from gs import roles
    bf = roles.beat_file(cfg, role)
    restarts = 0
    log_dir = C.data_dir(cfg, "logs")
    while True:
        log = open(os.path.join(log_dir, "%s_%s.log" % (role, time.strftime("%Y%m%d"))), "a", buffering=1)
        log.write("\n=== start %s (restart #%d) ===\n" % (time.strftime("%H:%M:%S"), restarts))
        env = dict(os.environ, PYTHONUNBUFFERED="1")
        cmd = [sys.executable, os.path.abspath(__file__), role, "--child", "--config", cfg_path]
        p = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, env=env)
        started = time.time()
        while p.poll() is None:
            time.sleep(1)
            try:
                age = time.time() - os.path.getmtime(bf)
            except OSError:
                age = 0 if time.time() - started < 60 else 999
            if time.time() - started > 60 and age > 10:   # grace for loading AI models
                log.write("supervisor: %s stopped responding (%.0fs), restarting\n" % (role, age))
                p.kill()
                break
        rc = p.wait()
        restarts += 1
        print("[%s] %s exited (code %s), restart #%d" % (time.strftime("%H:%M:%S"), role, rc, restarts))
        log.close()
        time.sleep(1.0 if time.time() - started > 10 else 3.0)   # slow down a crash loop


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("role", choices=ROLES + ("check", "sim-drone"))
    ap.add_argument("--config", default=os.path.join(C.ROOT, "config.json"))
    ap.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-supervisor", action="store_true", help="run directly (debugging)")
    ap.add_argument("--skip-check", action="store_true", help="do not run the automatic self-check at start")
    ap.add_argument("--target", default="127.0.0.1:14560", help="sim-drone: where the hub listens")
    a = ap.parse_args()
    cfg = C.load(a.config)
    if a.role == "check":
        from gs.check import run
        sys.exit(run(cfg))
    if a.role == "sim-drone":
        from gs.sim import FakeDrone
        print("fake drone ->", a.target)
        FakeDrone(a.target).run()
        return
    if a.child:
        child(a.role, cfg)
        return
    if not a.skip_check:
        startup_check(a.role, cfg)
    if a.no_supervisor:
        child(a.role, cfg)
    else:
        print("ISDC ground station: %s (supervised; Ctrl+C to stop)" % a.role)
        try:
            supervise(a.role, a.config, cfg)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
