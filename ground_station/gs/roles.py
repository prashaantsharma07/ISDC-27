"""What runs on each laptop."""
import os
import threading
import time

from . import config as C
from .net import Node


def beat_file(cfg, role):
    return os.path.join(C.data_dir(cfg, "run"), role + ".beat")


def beat(cfg, role):
    with open(beat_file(cfg, role), "w") as f:
        f.write(str(time.time()))


def check_health(cfg, role):
    """Start-up self-check result for the screens' laptop pills."""
    from .camnode import _read_check
    bad, text = _read_check(cfg, role)
    return {"check": bad, "check_text": text}


def run_pilot(cfg):
    from .telemetry import Hub
    from .web import App, serve
    hub_ref = {}

    def on_msg(m):
        # marker edits sent by the mission laptop
        if m.get("k") == "cmd" and m.get("cmd") == "marker" and "hub" in hub_ref:
            App(cfg, "pilot", net, hub_ref["hub"]).marker(m.get("body", {}))
    net = Node(cfg, "pilot", on_msg)
    net.health = check_health(cfg, "pilot")
    hub = Hub(cfg, net)
    hub_ref["hub"] = hub
    threading.Thread(target=hub.run, daemon=True).start()
    serve(App(cfg, "pilot", net, hub), cfg["nodes"]["pilot"]["web_port"])
    open_browser(cfg, "pilot")
    while True:
        beat(cfg, "pilot")
        time.sleep(1)


def run_mission(cfg):
    from .web import App, serve
    net = Node(cfg, "mission")
    serve(App(cfg, "mission", net), cfg["nodes"]["mission"]["web_port"])
    open_browser(cfg, "mission")
    while True:
        net.health = dict(check_health(cfg, "mission") if not net.health else net.health, telem=net.state() is not None)
        beat(cfg, "mission")
        time.sleep(1)


def run_cam(cfg, role):
    from .camnode import CamNode
    node = CamNode(cfg, role)

    def beater():
        while True:
            # the camera loop refreshes health["beat"]; if it stops, the supervisor restarts us
            b = node.net.health.get("beat", time.time())
            if time.time() - b < 5:
                beat(cfg, role)
            time.sleep(1)
    threading.Thread(target=beater, daemon=True).start()
    node.run()


_opened = set()


def open_browser(cfg, role):
    """Open the screen once per boot (a marker file stops a new tab on every auto-restart)."""
    if os.environ.get("GS_NO_BROWSER"):
        return
    flag = os.path.join(C.data_dir(cfg, "run"), role + ".browser")
    try:
        if os.path.exists(flag) and time.time() - os.path.getmtime(flag) < boot_age():
            return
    except OSError:
        pass
    open(flag, "w").close()
    import webbrowser
    url = "http://localhost:%d/%s" % (cfg["nodes"][role]["web_port"], role)
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()


def boot_age():
    try:
        import psutil
        return time.time() - psutil.boot_time()
    except Exception:
        return 12 * 3600
