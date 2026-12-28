"""Platform layer + teammars command smoke tests. Run on every OS:  python -m unittest discover -s tests
No hardware, no network, no app installs needed: a tiny web server stands in for an app."""
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
import unittest.mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import teammars  # noqa: E402
import teammars_platform as tp  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Platform(unittest.TestCase):
    def test_os_and_dirs(self):
        self.assertIn(tp.OS, ("linux", "windows", "macos"))
        d = tp.data_dir("test")
        self.assertTrue(os.path.isdir(d))

    def test_venv_python_path(self):
        p = tp.venv_python("x")
        self.assertTrue(p.endswith("python.exe" if tp.OS == "windows" else os.path.join("bin", "python")))

    def test_listing_never_crashes(self):
        self.assertIsInstance(tp.list_cameras(), list)
        self.assertIsInstance(tp.local_ips(), list)
        tp.find_radio()   # None without a radio; must not raise

    def test_port_free(self):
        s = socket.socket()
        s.bind(("0.0.0.0", 0))
        s.listen()
        port = s.getsockname()[1]
        self.assertFalse(tp.port_free(port))
        s.close()


class Command(unittest.TestCase):
    """teammars run / status / stop on a fake app (python -m http.server)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.port = free_port()
        os.makedirs(os.path.join(self.dir, "fake", ".venv"))
        # the 'venv' of the fake project is this Python (a symlink/copy is not needed: point venv at it)
        self.manifest = os.path.join(self.dir, "teammars.toml")
        venv = os.path.dirname(os.path.dirname(sys.executable)) if tp.OS != "windows" else os.path.dirname(sys.executable)
        with open(self.manifest, "w") as f:
            f.write(textwrap.dedent("""
                [projects.fake]
                dir = %r
                venv = %r
                [apps.web]
                title = "Fake web app"
                project = "fake"
                run = ["python", "-m", "http.server", "%d", "--bind", "127.0.0.1"]
                tcp = [%d]
                health = "http://127.0.0.1:%d/"
                [apps.twin]
                project = "fake"
                run = ["python", "-m", "http.server", "%d"]
                tcp = [%d]
            """ % (self.dir.replace("\\", "/"), venv.replace("\\", "/"), self.port, self.port, self.port,
                   self.port, self.port)))
        # project dir is relative to the repo root in real use; absolute here
        self.m = teammars.load_manifest(self.manifest)
        if tp.OS == "windows":   # Scripts\python.exe layout
            self.m["projects"]["fake"]["venv"] = os.path.dirname(os.path.dirname(sys.executable))
        if not os.path.exists(teammars.project_python(self.m, "fake")):
            self.skipTest("this Python is not inside a venv layout")

    def tearDown(self):
        tp.stop("web")
        tp.stop("twin")
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_run_status_stop(self):
        teammars.main(["--manifest", self.manifest, "run", "web", "--no-browser", "--wait", "15"])
        self.assertTrue(tp.is_running("web"))
        self.assertTrue(teammars.answers("http://127.0.0.1:%d/" % self.port))
        # a second app on the same port is refused with a clear message
        with self.assertRaises(SystemExit) as e:
            teammars.main(["--manifest", self.manifest, "run", "twin", "--no-browser"])
        self.assertIn("web", str(e.exception))
        teammars.main(["--manifest", self.manifest, "stop", "web"])
        time.sleep(0.5)
        self.assertFalse(tp.is_running("web"))
        self.assertTrue(tp.port_free(self.port))


    def test_launcher_start_stop(self):
        """The web launcher starts and stops an app over its local API, and refuses foreign pages."""
        import threading, urllib.request, urllib.error, json
        import teammars_launcher as tl
        lp = free_port()
        with unittest.mock.patch("socket.getfqdn", side_effect=AssertionError("slow name lookup")):
            srv = tp.WebServer(("127.0.0.1", lp), tl.handler(tl.Launcher(self.m)))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % lp

        def post(path, origin=base):
            req = urllib.request.Request(base + path, data=b"", method="POST", headers={"Origin": origin})
            try:
                return urllib.request.urlopen(req, timeout=5).status
            except urllib.error.HTTPError as e:
                return e.code

        def state():
            with urllib.request.urlopen(base + "/api/state", timeout=5) as r:
                return {a["name"]: a for a in json.load(r)["apps"]}

        try:
            self.assertEqual(post("/api/start/web", origin="http://evil.example"), 403)
            self.assertEqual(post("/api/start/web"), 200)
            for _ in range(60):
                if state()["web"]["answers"]:
                    break
                time.sleep(0.25)
            self.assertTrue(state()["web"]["answers"])
            self.assertEqual(post("/api/stop/web"), 200)
            for _ in range(40):
                if not state()["web"]["running"]:
                    break
                time.sleep(0.25)
            self.assertFalse(state()["web"]["running"])
        finally:
            srv.shutdown()


class Manifest(unittest.TestCase):
    def test_repo_manifest_is_valid(self):
        m = teammars.load_manifest()
        for name, app in m["apps"].items():
            self.assertTrue(teammars.per_os(app.get("run")) or teammars.per_os(app.get("missing")),
                            "%s has neither a command nor a 'missing' message for %s" % (name, tp.OS))

    def test_after_install_steps_exist(self):
        """after_install is a list of commands, and the scripts it names are in the repo."""
        m = teammars.load_manifest()
        for proj, p in m["projects"].items():
            for step in p.get("after_install", []):
                self.assertIsInstance(step, list, proj)
                for s in step:
                    if s.endswith(".py"):
                        self.assertTrue(os.path.exists(os.path.join(teammars.project_dir(m, proj), s)), s)

    def test_no_linux_only_paths_in_app_code(self):
        """Feature code must use teammars_platform, not /dev, /sys or zenity (catches regressions on other OSes)."""
        bad = []
        allowed = {"teammars_platform", "tests", ".git", ".venv", "telemetry", "build"}
        for top, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in allowed]
            for fn in files:
                if not fn.endswith(".py"):
                    continue
                path = os.path.join(top, fn)
                with open(path, encoding="utf-8", errors="ignore") as f:
                    for i, line in enumerate(f, 1):
                        if any(s in line for s in ('"/sys/', "'/sys/", "zenity", "gsettings")):
                            bad.append("%s:%d" % (os.path.relpath(path, ROOT), i))
        # known places that still need moving onto the platform layer (shrinks to empty over the next PRs)
        known = {"vision/teammars_vision.py"}
        new = [b for b in bad if b.split(":")[0].replace("\\", "/") not in known]
        self.assertEqual(new, [], "Linux-only code outside teammars_platform: " + ", ".join(new))


if __name__ == "__main__":
    unittest.main()
