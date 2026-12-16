"""Windows 10/11 backend. Written against the Windows APIs; needs a bench test on a real laptop
(capture card + radio) before competition use."""
import json
import os
import subprocess

# DirectShow opens USB capture cards fast and honours MJPG + 1280x720; Media Foundation is the fallback.
# If `gs.py check` reports queued frames on a laptop, set the camera's "backend": "msmf" in config.json.
CAMERA_API = "CAP_DSHOW"
CAMERA_API_FALLBACK = "CAP_MSMF"
_NO_WINDOW = 0x08000000           # CREATE_NO_WINDOW
_DETACHED = 0x00000008            # DETACHED_PROCESS
_NEW_GROUP = 0x00000200           # CREATE_NEW_PROCESS_GROUP


def data_root():
    return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local"), "TeamMARS")


def _ps(script):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True, creationflags=_NO_WINDOW)
    return r.returncode == 0, r.stdout.strip(), r.stderr.strip()


def list_cameras():
    # Camera / Image class devices that are present. OpenCV numbers them in the same order on most
    # laptops, but this is best effort: the picker's thumbnails show which is which.
    ok, out, _ = _ps("Get-PnpDevice -PresentOnly | Where-Object { $_.Class -in 'Camera','Image' } "
                     "| Select-Object -ExpandProperty FriendlyName | ConvertTo-Json")
    names = []
    if ok and out:
        try:
            v = json.loads(out)
            names = [v] if isinstance(v, str) else list(v)
        except ValueError:
            names = []
    return [{"index": i, "name": n, "path": "camera %d" % i} for i, n in enumerate(names)]


def preferred_serial_name(device):
    return device                 # COM numbers stay with the USB device on Windows


def port_users(device):
    return []                     # Windows has no cheap way to see who holds a COM port


def detach_kwargs():
    return {"creationflags": _DETACHED | _NEW_GROUP | _NO_WINDOW}


def pid_alive(pid):
    r = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid, "/NH"], capture_output=True, text=True,
                       creationflags=_NO_WINDOW)
    return str(pid) in r.stdout


def kill_tree(pid):
    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, creationflags=_NO_WINDOW)


def open_firewall(tcp, udp, label):
    done = []
    for proto, ports in (("TCP", tcp), ("UDP", udp)):
        if not ports:
            continue
        rule = "TeamMARS %s %s" % (label, proto)
        subprocess.run(["netsh", "advfirewall", "firewall", "delete", "rule", "name=" + rule],
                       capture_output=True, creationflags=_NO_WINDOW)
        r = subprocess.run(["netsh", "advfirewall", "firewall", "add", "rule", "name=" + rule, "dir=in",
                            "action=allow", "protocol=" + proto, "localport=" + ",".join(map(str, ports)),
                            "profile=private,domain,public"], capture_output=True, text=True, creationflags=_NO_WINDOW)
        if r.returncode != 0:
            return "firewall not changed (run the installer as administrator): " + (r.stdout + r.stderr).strip()
        done.append("%s %s" % (proto, ",".join(map(str, ports))))
    return "opened " + "; ".join(done) if done else "nothing to open"


def autostart(name, cmd, enable):
    task = "TeamMARS " + name
    if not enable:
        subprocess.run(["schtasks", "/Delete", "/TN", task, "/F"], capture_output=True, creationflags=_NO_WINDOW)
        return "start at login removed"
    line = subprocess.list2cmdline(cmd)
    r = subprocess.run(["schtasks", "/Create", "/TN", task, "/TR", line, "/SC", "ONLOGON", "/RL", "LIMITED", "/F"],
                       capture_output=True, text=True, creationflags=_NO_WINDOW)
    return ("starts at login (Task Scheduler: %s)" % task) if r.returncode == 0 else \
        "start at login failed: " + (r.stdout + r.stderr).strip()


def add_shortcut(name, cmd, icon, comment):
    start_menu = os.path.join(os.environ["APPDATA"], "Microsoft", "Windows", "Start Menu", "Programs", "TeamMARS")
    os.makedirs(start_menu, exist_ok=True)
    lnk = os.path.join(start_menu, name + ".lnk")
    target, args = cmd[0], subprocess.list2cmdline(cmd[1:])
    q = lambda s: "'" + str(s).replace("'", "''") + "'"   # PowerShell single-quoted string
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut(%s); $s.TargetPath=%s; $s.Arguments=%s; "
              "$s.Description=%s; %s $s.Save()" % (q(lnk), q(target), q(args), q(comment),
                                                  ("$s.IconLocation=%s;" % q(icon)) if icon else ""))
    ok, _, err = _ps(script)
    return ("Start menu: " + lnk) if ok else "shortcut failed: " + err
