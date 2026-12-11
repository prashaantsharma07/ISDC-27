"""python gs.py check  -  one-minute self-test of THIS laptop before the flight."""
import importlib
import os
import socket
import sys

from . import config as C

OK, BAD, WARN = "  [ OK ]", "  [FAIL]", "  [WARN]"


def my_ips():
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except OSError:
        pass
    try:
        import psutil
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family == socket.AF_INET:
                    ips.add(a.address)
    except Exception:
        pass
    return ips


def buffer_test(cc, dev):
    """How many old frames does the capture driver hand back after a pause?
    Each one is a frame of extra delay. Reads that return instantly were queued."""
    import time
    import cv2
    from .video import _backend
    cap = cv2.VideoCapture(int(dev) if str(dev).isdigit() else dev, _backend(cc.get("backend", "auto")))
    if cc.get("fourcc"):
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*cc["fourcc"]))
    w, h = cc.get("capture_size", [1280, 720])
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    for _ in range(30):
        cap.read()
    res = []
    for _ in range(3):
        time.sleep(0.5)
        n = 0
        for _ in range(10):
            t = time.time()
            cap.read()
            if time.time() - t < 0.008:
                n += 1
            else:
                break
        res.append(n)
    t = time.time()
    for _ in range(25):
        cap.read()
    fps = 25 / (time.time() - t)
    cap.release()
    q = max(res)
    note = "good" if q <= 1 else "driver keeps %d old frames (~%d ms extra); try backend 'msmf' on Windows or another capture size" % (q, q * 1000 / max(fps, 1))
    return "capture %.0f fps, queued frames after a pause: %d -> %s" % (fps, q, note)


def run(cfg, role_hint=None, startup=False):
    """Self-test. role_hint: the role this laptop is about to run (else guessed from its IP).
    startup=True: the quick version run automatically before a role starts (no peer test,
    since the role itself will report peers on screen)."""
    bad = 0
    print("Python", sys.version.split()[0], sys.platform)
    # module, what needs it, which roles need it (a role-specific start-up check skips the others)
    for mod, need, roles in (("cv2", "all", None), ("numpy", "all", None), ("psutil", "all", None),
                             ("pymavlink", "pilot", ("pilot",)), ("serial", "pilot", ("pilot",)),
                             ("pandas", "post-flight tool", ("mission",)), ("mss", "mission screenshot", ("mission",)),
                             ("ultralytics", "down cam object names", ("down",)),
                             ("torch", "object names / GPU", ("down", "front"))):
        if role_hint and roles and role_hint not in roles:
            continue
        try:
            importlib.import_module(mod)
            print(OK, mod)
        except Exception as e:
            print(WARN if need not in ("all",) else BAD, mod, "missing (needed for %s): %s" % (need, e))
            bad += need == "all"
    ips = my_ips()
    role = None
    for r, n in cfg["nodes"].items():
        if n["ip"] in ips:
            role = r
    print(OK if role else WARN, "this laptop's IPs:", ", ".join(sorted(ips)) or "?",
          "-> role '%s'" % role if role else "-> none of the configured IPs (set a static Ethernet IP)")
    if role_hint:
        if role and role != role_hint and cfg["nodes"][role_hint]["ip"] not in ips:
            print(WARN, "starting as '%s' but this laptop's IP belongs to '%s' - check config.json / Ethernet IP" % (role_hint, role))
        role = role_hint
    from .gpu import torch_device, describe
    dev = torch_device()
    gpu = dev not in (None, "cpu")
    if role_hint in ("pilot", "mission"):
        print(OK, "compute:", describe(), "(GPU not needed on this laptop)")
    else:
        print(OK if gpu else WARN, "compute:", describe())
    if role_hint in (None, "front", "down"):
        print("         live cleanup   ->", dev if gpu and cfg["denoise"].get("gpu", "auto") != "off" else "cpu (OpenCV)")
        from .gpu import precision
        print("         object names   ->", ("%s %s" % (dev, precision())) if dev == "cuda" else (dev or "off (no PyTorch)"),
              "" if gpu else "(~5 fps on CPU)")
        print("         depth obstacle ->", dev if gpu and cfg["obstacle"].get("depth", "auto") != "off" else "off (flow-only warning on CPU)")
        print("         red boxes, flow -> cpu (OpenCV, background threads)")
    if role == "pilot" or role is None:
        from .telemetry import find_radio
        dev = cfg["telemetry"]["device"]
        found = find_radio() if dev == "auto" else dev
        print(OK if found else WARN, "telemetry radio:", found or "not found (plug in the 433 MHz USB radio)")
    for r in ("front", "down"):
        if role in (r, None):
            import cv2
            from .video import _backend
            cc = cfg["cameras"][r]
            dev = cc["device"]
            if dev == "sim":
                print(OK, r, "camera: simulated")
                continue
            cap = cv2.VideoCapture(int(dev) if str(dev).isdigit() else dev, _backend(cc.get("backend", "auto")))
            okc, img = cap.read() if cap.isOpened() else (False, None)
            cap.release()
            print(OK if okc else BAD, "%s camera (device %s):" % (r, dev),
                  "%dx%d" % (img.shape[1], img.shape[0]) if okc else "cannot read - check capture card / device number")
            bad += not okc
            if okc:
                print("        ", buffer_test(cc, dev))
    if role in ("down", None):
        oc = cfg["objects"]
        have = os.path.exists(C.path(cfg, oc["model"])) or os.path.exists(C.path(cfg, oc["base_model"]))
        print(OK if have else WARN, "object model:", "present" if have else "missing - run tools/download_models.py online")
    if role in ("front", None) and gpu and cfg["obstacle"].get("depth", "auto") != "off":
        dm = C.path(cfg, cfg["obstacle"]["depth_model"])
        print(OK if os.path.isdir(dm) else WARN, "depth obstacle model:",
              "present" if os.path.isdir(dm) else "missing - run tools/download_models.py online (GPU found)")
    if role in ("pilot", "mission", None):
        td = C.path(cfg, cfg["map"]["tile_dir"])
        n = sum(len(f) for _, _, f in os.walk(td)) if os.path.isdir(td) else 0
        print(OK if n > 100 else WARN, "offline map tiles:", n, "" if n > 100 else "- run tools/prefetch_tiles.py online")
    if startup:
        print("\nResult:", "READY" if bad == 0 else "%d problem(s) above" % bad)
        return bad
    print("\nPeers (start the other laptops, then run check again to see them answer):")
    if role:
        import time
        from .net import Node
        cfg2 = dict(cfg)
        try:
            node = Node(cfg2, role)
            time.sleep(2.5)
            for r, l in node.links().items():
                if r != role:
                    print(OK if l["up"] else WARN, r, cfg["nodes"][r]["ip"], ("rtt %s ms" % l["rtt_ms"]) if l["up"] else "no answer")
        except OSError as e:
            print(WARN, "port busy (ground station already running here?):", e)
    print("\nResult:", "READY" if bad == 0 else "%d problem(s) above" % bad)
    return 1 if bad else 0
