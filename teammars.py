#!/usr/bin/env python3
"""teammars: the same commands on Linux, Windows and macOS.

  teammars list                 apps in teammars.toml and whether they run
  teammars run <app>            start it (vision, pilot, mission, front, down, telemetry)
  teammars stop [<app>|all]     stop it (default: everything started by teammars)
  teammars status               what runs, and whether it answers
  teammars install [<project>|all] [--role ROLE]
                                Python environment + packages (+ that project's own installer)
  teammars check                this laptop: OS, cameras, radio, IPs, ports, environments
  teammars firewall             open the manifest ports for the other laptops (admin)
  teammars paths                where logs and pid files go on this OS
  teammars launcher             web menu at http://localhost:8000 (what the dock / Start menu icon opens)

Needs only Python 3.11+ (standard library). What each app is lives in teammars.toml; how this OS does
things lives in teammars_platform/.
"""
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import teammars_platform as tp  # noqa: E402


def load_manifest(path=None):
    with open(path or os.path.join(ROOT, "teammars.toml"), "rb") as f:
        m = tomllib.load(f)
    m.setdefault("projects", {})
    m.setdefault("apps", {})
    for name, app in m["apps"].items():
        if app.get("project") and app["project"] not in m["projects"]:
            raise SystemExit("teammars.toml: app %s uses unknown project %s" % (name, app["project"]))
    return m


def per_os(value):
    """A manifest value can be the same everywhere, or a table {linux=..., windows=..., macos=...}."""
    if isinstance(value, dict):
        return value.get(tp.OS)
    return value


# ------------------------------------------------------------------ resolving commands
def project_dir(m, proj):
    return os.path.join(ROOT, m["projects"][proj]["dir"])


def project_python(m, proj):
    p = m["projects"][proj]
    return tp.venv_python(os.path.join(project_dir(m, proj), p.get("venv", ".venv")))


def app_command(m, name):
    """(argv, cwd) for an app on this OS, or raise SystemExit with the reason it can't run here."""
    app = m["apps"][name]
    run = per_os(app.get("run"))
    if not run:
        raise SystemExit(per_os(app.get("missing")) or "%s has no command for %s yet" % (name, tp.OS))
    proj = app.get("project")
    cwd = project_dir(m, proj) if proj else ROOT
    argv = []
    for a in run:
        if a == "python":
            if not proj:
                raise SystemExit("teammars.toml: %s says 'python' but has no project" % name)
            py = project_python(m, proj)
            if not os.path.exists(py):
                raise SystemExit("%s is not installed on this laptop: run  teammars install %s" % (name, proj))
            argv.append(py)
        else:
            argv.append(os.path.expanduser(a.replace("{data}", tp.data_dir())))
    if any(c in argv[0] for c in "*?"):
        # installed programs whose file name we don't fix in advance, e.g. "{data}/Telemetry/*.exe"
        hits = [h for h in sorted(glob.glob(argv[0])) if "uninst" not in os.path.basename(h).lower()]
        if not hits:
            raise SystemExit(per_os(app.get("missing")) or "%s: nothing matches %s (is it installed?)" % (name, argv[0]))
        argv[0] = hits[0]
    if not argv[0].endswith(("python", "python.exe")) and not shutil.which(argv[0]) and not os.path.exists(argv[0]):
        raise SystemExit("%s: %s not found (is it installed?)" % (name, argv[0]))
    return argv, cwd


def clean_env():
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)          # keep ROS or other Python packages out of the apps
    env["GS_NO_BROWSER"] = "1"           # teammars opens the page itself once it answers
    env["PYTHONUNBUFFERED"] = "1"
    return env


# ------------------------------------------------------------------ commands
def answers(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return r.status < 500
    except Exception:
        return False


def cmd_list(m, a):
    for name, app in m["apps"].items():
        state = "running" if tp.is_running(name) else ("ready" if _runnable(m, name) else "not installed")
        print("  %-10s %-32s %s" % (name, app.get("title", ""), state))


def _runnable(m, name):
    try:
        app_command(m, name)
        return True
    except SystemExit:
        return False


class AppError(Exception):
    """A reason an app can't start, worded for the person at the laptop."""


def start_app(m, name, wait=30.0, browser=True, say=print):
    """Start an app from the manifest; returns its URL (or None). Raises AppError with the reason."""
    if name not in m["apps"]:
        raise AppError("unknown app %r. Apps: %s" % (name, ", ".join(m["apps"])))
    app = m["apps"][name]
    if tp.is_running(name):
        say(name + " is already running")
        if app.get("open") and browser:
            tp.open_url(app["open"])
        return app.get("open")
    # the same port can't be used twice: say which of our apps holds it
    for port in app.get("tcp", []):
        if not tp.port_free(port):
            holders = [n for n, o in m["apps"].items() if port in o.get("tcp", []) and tp.is_running(n)]
            raise AppError("port %d is in use%s. Stop it first:  teammars stop %s"
                           % (port, " by " + ", ".join(holders) if holders else " by another program",
                              holders[0] if holders else "<that program>"))
    try:
        argv, cwd = app_command(m, name)
    except SystemExit as e:
        raise AppError(str(e))
    pid = tp.start(name, argv, cwd=cwd, env=clean_env())
    say("started %s (pid %d), log: %s" % (name, pid, os.path.join(tp.data_dir("logs"), name + ".log")))
    url = app.get("health")
    if url and wait:
        for _ in range(int(wait * 2)):
            if answers(url):
                say("%s is up: %s" % (name, app.get("open") or url))
                if app.get("open") and browser:
                    tp.open_url(app["open"])
                return app.get("open")
            if not tp.is_running(name):
                raise AppError("%s stopped while starting: see %s" % (name, os.path.join(tp.data_dir("logs"), name + ".log")))
            time.sleep(0.5)
        say("%s is still starting (AI models can take a minute). Check with: teammars status" % name)
    return app.get("open")


def cmd_run(m, a):
    try:
        start_app(m, a.app, a.wait, not a.no_browser)
    except AppError as e:
        raise SystemExit(str(e))


def cmd_stop(m, a):
    names = list(m["apps"]) if a.app in (None, "all") else [a.app]
    stopped = [n for n in names if tp.stop(n)]
    print("stopped:", ", ".join(stopped) if stopped else "nothing was running")


def cmd_status(m, a):
    any_running = False
    for name, app in m["apps"].items():
        if not tp.is_running(name):
            continue
        any_running = True
        url = app.get("health")
        print("  %-10s running%s" % (name, "" if not url else (", answers" if answers(url) else ", NOT answering at " + url)))
    if not any_running:
        print("  nothing started by teammars is running")


def run_step(argv, cwd, env=None):
    print("  $", " ".join(argv))
    r = subprocess.run(argv, cwd=cwd, env=env)
    if r.returncode != 0:
        raise SystemExit("step failed (exit %d): %s" % (r.returncode, " ".join(argv)))


def install_project(m, proj, role):
    p = m["projects"][proj]
    d = project_dir(m, proj)
    print("== %s (%s)" % (proj, tp.OS))
    setup = per_os(p.get("setup"))
    env = clean_env()
    needs_role = setup and any("{role}" in s for s in setup)
    if setup and (role or not needs_role):
        # the project's own installer for this OS (on Ubuntu: exactly the existing setup.sh;
        # on Windows: setup.bat <role>, which also picks the CUDA build of PyTorch for an NVIDIA GPU)
        run_step([s.replace("{role}", role or "all") for s in setup], d, env)
        return
    if needs_role:
        print("  (no --role given: generic install for every role; add --role front|down|pilot|mission "
              "to use the project's own installer for one role)")
    # generic install: virtual environment + requirements (+ a step after, e.g. fetch the YOLO weights)
    venv = os.path.join(d, p.get("venv", ".venv"))
    py = tp.venv_python(venv)
    uv = shutil.which("uv")
    if not os.path.exists(py):
        run_step([uv, "venv", "--python", "3.12", venv] if uv else [sys.executable, "-m", "venv", venv], d, env)
    pip = [uv, "pip", "install", "--python", py] if uv else [py, "-m", "pip", "install", "-q"]
    if p.get("requirements"):
        extra = ["--extra-index-url", p["extra_index"]] if p.get("extra_index") and tp.OS != "macos" else []
        if uv and extra:
            extra.append("--index-strategy=unsafe-best-match")
        run_step(pip + extra + ["-r", p["requirements"]], d, env)
    if p.get("after_install"):
        run_step([py if s == "python" else s for s in p["after_install"]], d, env)


def cmd_install(m, a):
    projects = list(m["projects"]) if a.what in (None, "all") else [a.what]
    for proj in projects:
        if proj not in m["projects"]:
            raise SystemExit("unknown project %r. Projects: %s" % (proj, ", ".join(m["projects"])))
        install_project(m, proj, a.role)
    tcp = sorted({p for app in m["apps"].values() if app.get("project") in projects for p in app.get("tcp", [])})
    udp = sorted({p for app in m["apps"].values() if app.get("project") in projects for p in app.get("udp", [])})
    if (tcp or udp) and not a.no_firewall:
        print("firewall:", tp.open_firewall(tcp, "TeamMARS", udp))
    if not a.no_shortcut:
        print("shortcut:", add_launcher_shortcut())
    print("done. Open the TeamMARS launcher (Start menu / Applications / app grid) or run:  teammars launcher")


def png_to_ico(pngs, out):
    """Windows shortcuts need .ico: an .ico may simply hold PNG images, so wrap the brand PNGs."""
    import struct
    imgs = []
    for p in pngs:
        with open(p, "rb") as f:
            data = f.read()
        w, h = struct.unpack(">II", data[16:24])           # PNG IHDR
        imgs.append((w, h, data))
    head = struct.pack("<HHH", 0, 1, len(imgs))
    offset = 6 + 16 * len(imgs)
    dirs, body = b"", b""
    for w, h, data in imgs:
        dirs += struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, 1, 32, len(data), offset + len(body))
        body += data
    with open(out, "wb") as f:
        f.write(head + dirs + body)
    return out


def add_launcher_shortcut():
    """One 'TeamMARS' icon that opens the web launcher, with the right icon format for each OS."""
    py = sys.executable
    if tp.OS == "windows":
        pyw = os.path.join(os.path.dirname(py), "pythonw.exe")   # no console window behind the launcher
        py = pyw if os.path.exists(pyw) else py
    icon = os.path.join(ROOT, "brand", "MARS_logo_256.png")
    if tp.OS == "windows":
        icon = png_to_ico([os.path.join(ROOT, "brand", "MARS_logo_%d.png" % n) for n in (32, 48, 64, 256)],
                          os.path.join(tp.data_dir(), "TeamMARS.ico"))
    return tp.add_shortcut("TeamMARS", [py, os.path.join(ROOT, "teammars.py"), "launcher"], icon,
                           "TeamMARS ground station launcher")


def check_report(m):
    """This laptop's readiness as [(label, text, ok)]; ok is True, False or None (just information)."""
    import platform
    rows = [("OS", "%s (%s %s), Python %s" % (tp.OS, platform.system(), platform.release(), platform.python_version()), None)]
    try:
        cams = tp.list_cameras()
        rows.append(("cameras", "; ".join("%d: %s" % (c["index"], c["name"]) for c in cams) or "none found", bool(cams)))
    except Exception as e:
        rows.append(("cameras", "could not list (%s)" % e, False))
    try:
        radio = tp.find_radio()
        users = tp.port_users(radio) if radio else []
        rows.append(("radio", (radio or "none (plug in the 433 MHz USB radio)") +
                     (" - also open in: " + ", ".join(users) if users else ""), bool(radio) and not users))
    except Exception as e:
        rows.append(("radio", "could not check (%s)" % e, False))
    ips = tp.local_ips()
    rows.append(("IPs", ", ".join(ips) or "none", bool(ips)))
    ports = sorted({p for app in m["apps"].values() for p in app.get("tcp", [])})
    rows.append(("ports", ", ".join("%d %s" % (p, "free" if tp.port_free(p) else "in use") for p in ports), None))
    for proj in m["projects"]:
        ok = os.path.exists(project_python(m, proj))
        rows.append((proj, "installed" if ok else "not installed: teammars install " + proj, ok))
    rows.append(("uv", shutil.which("uv") or "not installed (optional; faster installs)", None))
    rows.append(("data", tp.data_dir(), None))
    return rows


def cmd_check(m, a):
    for label, text, ok in check_report(m):
        mark = {True: "[ OK ]", False: "[WARN]", None: "      "}[ok]
        print("%s %-15s %s" % (mark, label, text))


def cmd_launcher(m, a):
    import teammars_launcher
    teammars_launcher.main(m, port=a.port, browser=not a.no_browser, background=not a.foreground)


def cmd_firewall(m, a):
    """Open every port in the manifest (Windows: run as admin; Linux: sudo ufw; macOS: says what to allow)."""
    tcp = sorted({p for app in m["apps"].values() for p in app.get("tcp", [])})
    udp = sorted({p for app in m["apps"].values() for p in app.get("udp", [])})
    print("firewall:", tp.open_firewall(tcp, "TeamMARS", udp))


def cmd_paths(m, a):
    print("data  ", tp.data_dir())
    print("logs  ", tp.data_dir("logs"))
    print("pids  ", tp.data_dir("run"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="teammars", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--manifest", help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("app")
    r.add_argument("--no-browser", action="store_true")
    r.add_argument("--wait", type=float, default=30.0, help="seconds to wait for it to answer")
    s = sub.add_parser("stop")
    s.add_argument("app", nargs="?")
    sub.add_parser("status")
    i = sub.add_parser("install")
    i.add_argument("what", nargs="?", help="project name or 'all'")
    i.add_argument("--no-shortcut", action="store_true", help="do not add the TeamMARS launcher icon")
    i.add_argument("--role", help="ground station role for installers that take one")
    i.add_argument("--no-firewall", action="store_true")
    sub.add_parser("check")
    sub.add_parser("firewall", help="let the other laptops reach this one's ports (admin)")
    sub.add_parser("paths")
    la = sub.add_parser("launcher", help="the web menu (http://localhost:8000): pick what this laptop runs")
    la.add_argument("--port", type=int, default=8000)
    la.add_argument("--no-browser", action="store_true")
    la.add_argument("--foreground", action="store_true", help="stay in this terminal (default: run in the background)")
    a = ap.parse_args(argv)
    m = load_manifest(a.manifest)
    {"list": cmd_list, "run": cmd_run, "stop": cmd_stop, "status": cmd_status, "install": cmd_install,
     "check": cmd_check, "firewall": cmd_firewall, "paths": cmd_paths, "launcher": cmd_launcher}[a.cmd](m, a)


if __name__ == "__main__":
    main()
