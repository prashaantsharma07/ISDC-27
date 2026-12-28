"""teammars_platform: the one place that knows which operating system we are on.

Feature code (Vision, future apps) calls these functions instead of touching
/dev, /sys, COM ports, dock files, firewalls or process tools directly. Each function has a
Linux, Windows and macOS implementation, so a feature written once runs on all three.

    import teammars_platform as tp
    tp.OS                    # "linux" | "windows" | "macos"
    tp.list_cameras()        # [{"index": 2, "name": "USB Video", "path": "/dev/video2"}, ...]
    tp.open_camera(2)        # cv2.VideoCapture with low-latency settings for this OS
    tp.find_radio()          # "/dev/ttyUSB0" | "COM5" | "/dev/cu.usbserial-0001" | None
    tp.data_dir("logs")      # per-OS folder for logs, flight data, pid files
    tp.start("vision", [...])  /  tp.stop("vision")  /  tp.is_running("vision")
    tp.open_firewall([8090], "Vision") ; tp.autostart(...) ; tp.add_shortcut(...)

Only the standard library is needed to import this module. OpenCV, pyserial and psutil are
imported inside the functions that use them.
"""
import os
import socket
import socketserver
import subprocess
import sys
import time
from http.server import ThreadingHTTPServer

if sys.platform.startswith("linux"):
    OS = "linux"
    from . import _linux as _os
elif sys.platform == "win32":
    OS = "windows"
    from . import _windows as _os
elif sys.platform == "darwin":
    OS = "macos"
    from . import _macos as _os
else:
    raise RuntimeError("unsupported operating system: " + sys.platform)

__all__ = ["OS", "WebServer", "data_dir", "app_config_file", "venv_python", "list_cameras", "camera_api", "open_camera", "list_serial",
           "find_radio", "port_users", "local_ips", "port_free", "open_url", "start", "stop", "is_running",
           "open_firewall", "autostart", "add_shortcut"]


# ------------------------------------------------------------------ folders
def data_dir(*sub):
    """Per-user folder for logs, pid files and flight data (created if missing).
    linux ~/.local/share/teammars, windows %LOCALAPPDATA%\\TeamMARS, macos ~/Library/Application Support/TeamMARS"""
    d = os.path.join(_os.data_root(), *sub)
    os.makedirs(d, exist_ok=True)
    return d


def app_config_file(org, filename):
    """Where a Qt app (e.g. Telemetry/QGroundControl) keeps its .ini settings on this OS."""
    if OS == "windows":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~\\AppData\\Roaming"), org, filename)
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), org, filename)


def venv_python(venv):
    """Path of the Python inside a virtual environment folder (bin/python or Scripts\\python.exe)."""
    if OS == "windows":
        return os.path.join(venv, "Scripts", "python.exe")
    return os.path.join(venv, "bin", "python")


# ------------------------------------------------------------------ cameras
def list_cameras():
    """Camera devices on this laptop: [{"index": n, "name": str, "path": str}], ordered by index.
    index is what OpenCV opens with open_camera(index). Names are best effort."""
    return _os.list_cameras()


def camera_api():
    """The OpenCV capture backend with the least delay on this OS (cv2.CAP_* constant)."""
    import cv2
    return getattr(cv2, _os.CAMERA_API)


def open_camera(index, width=1280, height=720, fps=30, mjpg=True):
    """Open a USB camera / capture card with low-latency settings: 1-frame buffer, MJPG when asked."""
    import cv2
    cap = cv2.VideoCapture(int(index), camera_api())
    if not cap.isOpened() and _os.CAMERA_API_FALLBACK:
        cap = cv2.VideoCapture(int(index), getattr(cv2, _os.CAMERA_API_FALLBACK))
    if mjpg:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
    cap.set(cv2.CAP_PROP_FPS, fps)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


# ------------------------------------------------------------------ serial (telemetry radio)
# USB-serial chips used by SiK/433 MHz radios, and flight-controller USB IDs
RADIO_VIDS = (0x0403, 0x10C4, 0x1A86, 0x067B)          # FTDI, CP210x, CH340, Prolific
AUTOPILOT_VIDS = (0x26AC, 0x1209, 0x2DAE, 0x3162)      # 3DR/PX4, ArduPilot, Hex/CubePilot, Holybro


def list_serial():
    """[{"device", "vid", "pid", "description"}] for every serial port (needs pyserial)."""
    from serial.tools import list_ports
    return [{"device": p.device, "vid": p.vid, "pid": p.pid, "description": p.description or ""}
            for p in list_ports.comports()]


def find_radio():
    """Serial port of the telemetry radio; falls back to the flight controller's own USB. None if neither."""
    try:
        ports = [p for p in list_serial() if p["vid"] is not None]
    except ImportError:
        return None
    for group in ([p for p in ports if p["vid"] in RADIO_VIDS],
                  [p for p in ports if p["vid"] not in AUTOPILOT_VIDS],
                  [p for p in ports if p["vid"] in AUTOPILOT_VIDS]):
        if group:
            return _os.preferred_serial_name(group[0]["device"])
    return None


def port_users(device):
    """Names of other programs holding this serial port open (empty list if unknown on this OS)."""
    return _os.port_users(device)


# ------------------------------------------------------------------ network
class WebServer(ThreadingHTTPServer):
    """Web server of our apps. Skips Python's reverse lookup of the host name, which takes about 35 s on macOS."""
    daemon_threads = True

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def local_ips():
    """IPv4 addresses of this laptop, without loopback and virtual (docker/VM) interfaces."""
    ips = []
    try:
        import psutil
        for name, addrs in psutil.net_if_addrs().items():
            if name.lower().startswith(("lo", "docker", "br-", "veth", "virbr", "vethernet (wsl", "vmnet", "utun")):
                continue
            ips += [a.address for a in addrs if a.family == socket.AF_INET and not a.address.startswith("127.")]
    except ImportError:
        try:
            ips = [ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")]
        except OSError:
            pass
        if not ips:
            # no psutil and the host name maps to 127.0.1.1 (Ubuntu): ask which address a LAN packet
            # would leave from (a UDP connect sends nothing)
            for probe in ("192.168.255.255", "10.255.255.255", "172.31.255.255"):
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                try:
                    s.connect((probe, 9))
                    ip = s.getsockname()[0]
                    if not ip.startswith(("127.", "0.")):
                        ips.append(ip)
                except OSError:
                    pass
                finally:
                    s.close()
    return list(dict.fromkeys(ips))


def port_free(port, udp=False):
    """True if nothing on this laptop is listening on the port yet."""
    if not udp:
        # macOS (BSD) lets a 0.0.0.0 bind succeed while another program holds 127.0.0.1:port,
        # so first see whether something answers there
        c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c.settimeout(0.3)
        try:
            if c.connect_ex(("127.0.0.1", port)) == 0:
                return False
        except OSError:
            pass
        finally:
            c.close()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM if udp else socket.SOCK_STREAM)
    try:
        if not udp and OS != "windows":
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)   # ignore TIME_WAIT leftovers
        s.bind(("0.0.0.0", port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def open_url(url):
    """Open a page in the default browser without blocking."""
    import webbrowser
    try:
        webbrowser.open(url)
    except Exception:
        pass


# ------------------------------------------------------------------ processes
def _pid_file(name):
    return os.path.join(data_dir("run"), name + ".pid")


def start(name, cmd, cwd=None, env=None, log=None):
    """Start cmd (a list) detached from this terminal, remember its pid under `name`. Returns the pid.
    stdout/stderr go to `log` (default: data_dir("logs")/<name>.log)."""
    if is_running(name):
        raise RuntimeError(name + " is already running")
    log = log or os.path.join(data_dir("logs"), name + ".log")
    out = open(log, "a", buffering=1)
    out.write("\n=== %s start: %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), " ".join(map(str, cmd))))
    p = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT,
                         stdin=subprocess.DEVNULL, **_os.detach_kwargs())
    out.close()   # the child keeps its own copy
    with open(_pid_file(name), "w") as f:
        f.write(str(p.pid))
    return p.pid


def _pid(name):
    try:
        with open(_pid_file(name)) as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def is_running(name):
    pid = _pid(name)
    if pid is None:
        return False
    try:
        import psutil
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except ImportError:
        return _os.pid_alive(pid)
    except Exception:
        return False


def stop(name, timeout=5.0):
    """Stop what start(name, ...) started, children included. True if something was stopped."""
    pid = _pid(name)
    if pid is None or not is_running(name):
        _forget(name)
        return False
    try:
        import psutil
        root = psutil.Process(pid)
        procs = root.children(recursive=True) + [root]
        for p in procs:
            try:
                p.terminate()
            except psutil.NoSuchProcess:
                pass
        _, alive = psutil.wait_procs(procs, timeout=timeout)
        for p in alive:
            try:
                p.kill()
            except psutil.NoSuchProcess:
                pass
    except ImportError:
        _os.kill_tree(pid)
    _forget(name)
    return True


def _forget(name):
    try:
        os.remove(_pid_file(name))
    except OSError:
        pass


# ------------------------------------------------------------------ desktop integration
def open_firewall(ports, label, udp_ports=()):
    """Let other laptops on the LAN reach these ports. May ask for an admin password. Returns a message."""
    return _os.open_firewall(list(ports), list(udp_ports), label)


def autostart(name, cmd, enable=True):
    """Start cmd (a list) when this user logs in (or remove it with enable=False). Returns a message."""
    return _os.autostart(name, cmd, enable)


def add_shortcut(name, cmd, icon=None, comment=""):
    """App icon in the dock / Start menu / Applications that runs cmd (a list). Returns a message."""
    return _os.add_shortcut(name, cmd, icon, comment)
