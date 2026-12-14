"""Linux backend (Ubuntu is the reference: this is how the apps already behave there)."""
import glob
import os
import shlex
import signal
import subprocess

CAMERA_API = "CAP_V4L2"
CAMERA_API_FALLBACK = "CAP_ANY"


def data_root():
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "teammars")


def list_cameras():
    out = []
    for path in glob.glob("/dev/video*"):
        n = path[len("/dev/video"):]
        if not n.isdigit():
            continue
        name = "Camera " + n
        try:
            with open("/sys/class/video4linux/video%s/name" % n) as f:
                name = f.read().strip() or name
        except OSError:
            pass
        out.append({"index": int(n), "name": name, "path": path})
    return sorted(out, key=lambda c: c["index"])


def preferred_serial_name(device):
    # /dev/serial/by-id/... survives unplugging into another USB socket; ttyUSB numbers do not
    for link in glob.glob("/dev/serial/by-id/*"):
        if os.path.realpath(link) == os.path.realpath(device):
            return link
    return device


def port_users(device):
    real, me = os.path.realpath(device), os.getpid()
    names = set()
    for pid in (p for p in os.listdir("/proc") if p.isdigit() and int(p) != me):
        try:
            fds = os.listdir("/proc/%s/fd" % pid)
            if any(os.path.realpath("/proc/%s/fd/%s" % (pid, fd)) == real for fd in fds):
                with open("/proc/%s/comm" % pid) as f:
                    names.add(f.read().strip())
        except OSError:
            continue
    return sorted(names)


def detach_kwargs():
    return {"start_new_session": True}


def pid_alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def kill_tree(pid):
    try:
        os.killpg(pid, signal.SIGTERM)
    except OSError:
        pass


def _sudo(args):
    r = subprocess.run(["sudo", *args], capture_output=True, text=True)
    return r.returncode == 0, (r.stdout + r.stderr).strip()


def open_firewall(tcp, udp, label):
    if not _which("ufw"):
        return "no ufw: nothing to open"
    ok, out = _sudo(["ufw", "status"])
    if not ok or "inactive" in out:
        return "Ubuntu firewall is off: nothing to open"
    for p in tcp:
        _sudo(["ufw", "allow", "%d/tcp" % p, "comment", label])
    for p in udp:
        _sudo(["ufw", "allow", "%d/udp" % p, "comment", label])
    return "opened %s" % ", ".join(["%d/tcp" % p for p in tcp] + ["%d/udp" % p for p in udp])


def _desktop(path, name, cmd, icon, comment, extra=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write("[Desktop Entry]\nType=Application\nName=%s\nComment=%s\nExec=%s\nTerminal=false\n%s%s"
                % (name, comment, shlex.join(cmd), "Icon=%s\n" % icon if icon else "", extra))


def autostart(name, cmd, enable):
    path = os.path.expanduser("~/.config/autostart/teammars-%s.desktop" % name)
    if not enable:
        if os.path.exists(path):
            os.remove(path)
        return "start at login removed"
    _desktop(path, "TeamMARS " + name, cmd, None, "start at login", "X-GNOME-Autostart-enabled=true\n")
    return "starts at login: " + path


def add_shortcut(name, cmd, icon, comment):
    fname = name.lower().replace(" ", "-") + ".desktop"
    path = os.path.expanduser("~/.local/share/applications/" + fname)
    _desktop(path, name, cmd, icon, comment, "Categories=Science;Engineering;\n")
    subprocess.run(["update-desktop-database", os.path.dirname(path)], capture_output=True)
    return "launcher: " + path


def _which(prog):
    from shutil import which
    return which(prog)
