"""macOS backend. Written against the macOS tools; needs a bench test on a real Mac before competition
use. The first camera use asks for camera permission (System Settings > Privacy & Security > Camera)."""
import json
import os
import plistlib
import shlex
import shutil
import signal
import subprocess

CAMERA_API = "CAP_AVFOUNDATION"
CAMERA_API_FALLBACK = None


def data_root():
    return os.path.expanduser("~/Library/Application Support/TeamMARS")


def list_cameras():
    # AVFoundation numbers cameras in the order system_profiler lists them on most Macs (best effort;
    # the picker's thumbnails show which is which)
    try:
        r = subprocess.run(["system_profiler", "SPCameraDataType", "-json"], capture_output=True, text=True, timeout=10)
        cams = json.loads(r.stdout).get("SPCameraDataType", [])
    except (OSError, ValueError, subprocess.TimeoutExpired):
        cams = []
    return [{"index": i, "name": c.get("_name", "Camera %d" % i), "path": c.get("spcamera_unique-id", "")}
            for i, c in enumerate(cams)]


def preferred_serial_name(device):
    # /dev/cu.* is the one to open on macOS (tty.* waits for a modem carrier signal)
    if device.startswith("/dev/tty."):
        cu = "/dev/cu." + device[len("/dev/tty."):]
        if os.path.exists(cu):
            return cu
    return device


def port_users(device):
    try:
        r = subprocess.run(["lsof", "-Fc", device], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return []
    return sorted({line[1:] for line in r.stdout.splitlines() if line.startswith("c")})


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


def open_firewall(tcp, udp, label):
    # The macOS application firewall is per program, not per port, and is off by default. When it is
    # on, macOS shows "Allow incoming connections?" the first time Python listens: answer Allow.
    try:
        r = subprocess.run(["/usr/libexec/ApplicationFirewall/socketfilterfw", "--getglobalstate"],
                           capture_output=True, text=True, timeout=5)
        if "disabled" in r.stdout.lower():
            return "macOS firewall is off: nothing to open"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "macOS firewall is on: click Allow when macOS asks about incoming connections for Python"


def autostart(name, cmd, enable):
    label = "org.teammars." + name.lower().replace(" ", "-")
    path = os.path.expanduser("~/Library/LaunchAgents/%s.plist" % label)
    if not enable:
        subprocess.run(["launchctl", "unload", path], capture_output=True)
        if os.path.exists(path):
            os.remove(path)
        return "start at login removed"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        plistlib.dump({"Label": label, "ProgramArguments": list(map(str, cmd)), "RunAtLoad": True}, f)
    return "starts at login: " + path


def add_shortcut(name, cmd, icon, comment):
    # a minimal .app bundle in ~/Applications that runs the command (shows in Launchpad and Spotlight)
    app = os.path.expanduser("~/Applications/%s.app" % name)
    macos = os.path.join(app, "Contents", "MacOS")
    os.makedirs(macos, exist_ok=True)
    exe = os.path.join(macos, "run")
    with open(exe, "w") as f:
        f.write("#!/bin/sh\nexec %s\n" % shlex.join(map(str, cmd)))
    os.chmod(exe, 0o755)
    info = {"CFBundleName": name, "CFBundleExecutable": "run", "CFBundleIdentifier": "org.teammars." +
            name.lower().replace(" ", "-"), "CFBundlePackageType": "APPL", "CFBundleGetInfoString": comment,
            # apps started from this icon inherit its privacy permissions: without these keys macOS
            # refuses the camera without even asking
            "NSCameraUsageDescription": "TeamMARS shows the drone's FPV cameras (USB capture cards).",
            "NSLocalNetworkUsageDescription": "TeamMARS laptops talk to each other on the wired LAN."}
    if icon and os.path.exists(icon):
        res = os.path.join(app, "Contents", "Resources")
        os.makedirs(res, exist_ok=True)
        dst = os.path.join(res, "icon.icns")
        if icon.endswith(".icns"):
            shutil.copyfile(icon, dst)
        else:   # PNG -> icns with the built-in sips tool
            subprocess.run(["sips", "-s", "format", "icns", icon, "--out", dst], capture_output=True)
        if os.path.exists(dst):
            info["CFBundleIconFile"] = "icon.icns"
    with open(os.path.join(app, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump(info, f)
    return "app: " + app


