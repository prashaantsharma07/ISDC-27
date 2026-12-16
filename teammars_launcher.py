"""The TeamMARS launcher: a small web menu at http://localhost:8000, the same on Linux, Windows and macOS.

It replaces the old Ubuntu-only menu. Pick what this laptop runs (Pilot / Mission / Front / Down,
Vision, Telemetry), start and stop it, see whether it answers, read its log, and see the laptop check.
Everything it lists comes from teammars.toml, so a new app shows up here without touching this file.

Only this laptop can use it (it listens on 127.0.0.1): nobody on the LAN can start or stop your apps.
"""
import json
import os
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import teammars
import teammars_platform as tp

ROOT = os.path.dirname(os.path.abspath(__file__))
BRAND = os.path.join(ROOT, "brand")


class Launcher:
    def __init__(self, manifest):
        self.m = manifest
        self.busy = {}          # app -> "starting" | "stopping"
        self.msg = {}           # app -> last message (error or "started")
        self.check = []
        self.check_t = 0.0
        self.lock = threading.Lock()

    # ---- actions run on a worker thread so the page stays responsive
    def start(self, name):
        def work():
            try:
                teammars.start_app(self.m, name, wait=45.0, browser=True, say=lambda s: self._say(name, s))
            except teammars.AppError as e:
                self._say(name, "ERROR: " + str(e))
            finally:
                self.busy.pop(name, None)
        self._spawn(name, "starting", work)

    def stop(self, name):
        def work():
            try:
                self._say(name, "stopped" if tp.stop(name) else "was not running")
            finally:
                self.busy.pop(name, None)
        self._spawn(name, "stopping", work, force=True)   # Stop always wins, even while starting

    def _spawn(self, name, what, fn, force=False):
        with self.lock:
            if name in self.busy and not force:
                return
            self.busy[name] = what
        threading.Thread(target=fn, daemon=True).start()

    def _say(self, name, text):
        self.msg[name] = text

    # ---- state for the page
    def state(self):
        apps = []
        for name, app in self.m["apps"].items():
            running = tp.is_running(name)
            try:
                teammars.app_command(self.m, name)
                ready, why = True, ""
            except SystemExit as e:
                ready, why = False, str(e)
            health = app.get("health")
            apps.append({"name": name, "title": app.get("title", name), "running": running,
                         "answers": bool(running and health and teammars.answers(health, 0.4)),
                         "open": app.get("open"), "ready": ready, "why": why, "needs": app.get("needs", []),
                         "ports": app.get("tcp", []), "busy": self.busy.get(name), "msg": self.msg.get(name, ""),
                         "role": app.get("project") == "ground_station"})
        if time.time() - self.check_t > 20:
            self.refresh_check()
        return {"os": tp.OS, "apps": apps, "check": self.check, "ips": tp.local_ips()}

    def refresh_check(self):
        self.check_t = time.time()
        try:
            self.check = [{"label": l, "text": t, "ok": ok} for l, t, ok in teammars.check_report(self.m)]
        except Exception as e:
            self.check = [{"label": "check", "text": str(e), "ok": False}]

    def log_tail(self, name, n=60):
        path = os.path.join(tp.data_dir("logs"), os.path.basename(name) + ".log")
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return "".join(f.readlines()[-n:])
        except OSError:
            return "(no log yet)"


def handler(launcher):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
            elif isinstance(body, str):
                body = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/":
                return self._send(200, PAGE, "text/html; charset=utf-8")
            if path == "/api/state":
                return self._send(200, launcher.state())
            if path == "/api/ping":
                return self._send(200, {"ok": True})
            if path.startswith("/api/log/"):
                return self._send(200, launcher.log_tail(path[len("/api/log/"):]), "text/plain; charset=utf-8")
            if path == "/logo.png":
                try:
                    with open(os.path.join(BRAND, "MARS_logo_128.png"), "rb") as f:
                        return self._send(200, f.read(), "image/png")
                except OSError:
                    return self._send(404, "")
            self._send(404, {"error": "not found"})

        def do_POST(self):
            # same-origin only: a web page elsewhere must not be able to start apps on this laptop
            origin = self.headers.get("Origin", "")
            if origin and not origin.startswith(("http://localhost:", "http://127.0.0.1:")):
                return self._send(403, {"error": "forbidden"})
            path = self.path.split("?")[0]
            parts = path.strip("/").split("/")
            if len(parts) == 3 and parts[0] == "api" and parts[1] in ("start", "stop"):
                name = parts[2]
                if name not in launcher.m["apps"]:
                    return self._send(404, {"error": "unknown app"})
                (launcher.start if parts[1] == "start" else launcher.stop)(name)
                return self._send(200, {"ok": True})
            if path == "/api/check":
                launcher.refresh_check()
                return self._send(200, {"ok": True})
            self._send(404, {"error": "not found"})
    return H


def _ping(port):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=1) as r:
            return r.status == 200
    except Exception:
        return False


def main(manifest, port=8000, browser=True, background=True):
    url = "http://localhost:%d/" % port
    if _ping(port):                                   # already running: just show it
        print("launcher:", url)
        if browser:
            tp.open_url(url)
        return
    if background:                                    # run detached, so closing the terminal keeps it
        tp.start("launcher", [sys.executable, os.path.join(ROOT, "teammars.py"), "launcher", "--foreground",
                              "--no-browser", "--port", str(port)], cwd=ROOT)
        for _ in range(40):
            if _ping(port):
                break
            time.sleep(0.25)
        print("launcher:", url)
        if browser:
            tp.open_url(url)
        return
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler(Launcher(manifest)))
    srv.daemon_threads = True
    print("launcher:", url, flush=True)
    if browser:
        threading.Timer(0.5, lambda: tp.open_url(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>TeamMARS</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="/logo.png">
<style>
:root{--bg:#0b0710;--panel:#16101f;--line:#2b2238;--acc:#9d2ef7;--snow:#fffafa;--dim:#a99bbd;--ok:#2fbf71;--warn:#e8a33d;--bad:#e5484d}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--snow);font:15px/1.4 system-ui,-apple-system,"Segoe UI",Ubuntu,sans-serif}
header{display:flex;align-items:center;gap:12px;padding:14px 22px;border-bottom:1px solid var(--line)}
header img{width:40px;height:40px}header h1{font-size:20px;margin:0}header .os{margin-left:auto;color:var(--dim);font-size:13px}
main{max-width:1100px;margin:0 auto;padding:18px 22px}
h2{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--dim);margin:22px 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px;display:flex;flex-direction:column;gap:8px}
.card.on{border-color:var(--acc);box-shadow:0 0 0 1px var(--acc) inset}
.card h3{margin:0;font-size:16px}.tags{color:var(--dim);font-size:12px}
.state{font-size:13px}.dot{display:inline-block;width:9px;height:9px;border-radius:50%;margin-right:6px;background:#555}
.dot.ok{background:var(--ok)}.dot.warn{background:var(--warn)}.dot.bad{background:var(--bad)}
.row{display:flex;gap:8px;flex-wrap:wrap}
button,a.btn{background:var(--acc);color:#fff;border:0;border-radius:8px;padding:7px 14px;font:inherit;cursor:pointer;text-decoration:none}
button.ghost{background:transparent;border:1px solid var(--line);color:var(--snow)}button:disabled{opacity:.45;cursor:default}
.msg{font-size:12px;color:var(--dim);word-break:break-word}.msg.err{color:#ff9b9e}
table{width:100%;border-collapse:collapse;font-size:13px}td{padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
td:first-child{width:130px;color:var(--dim)}pre{background:#000;border:1px solid var(--line);border-radius:8px;padding:10px;max-height:300px;overflow:auto;font-size:12px;white-space:pre-wrap}
</style></head><body>
<header><img src="/logo.png" alt=""><h1>TeamMARS</h1><span class="os" id="os"></span></header>
<main>
<h2>What should this laptop run?</h2><div class="grid" id="roles"></div>
<h2>Apps</h2><div class="grid" id="tools"></div>
<h2>This laptop <button class="ghost" style="margin-left:8px;padding:3px 10px" onclick="post('/api/check')">Check again</button></h2>
<table id="check"></table>
<h2 id="logh" style="display:none">Log</h2><pre id="log" style="display:none"></pre>
</main>
<script>
let S=null, logApp=null;
const $=id=>document.getElementById(id);
const esc=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
async function post(u){await fetch(u,{method:"POST"});refresh();}
function card(a){
  let dot="",txt="stopped";
  if(a.busy){dot="warn";txt=a.busy+"…";}
  else if(a.running){dot=a.answers||!a.open?"ok":"warn";txt=a.answers||!a.open?"running":"running, not answering yet";}
  else if(!a.ready){dot="bad";txt="not installed here";}
  const err=a.msg.startsWith("ERROR");
  return `<div class="card ${a.running?"on":""}"><h3>${esc(a.title)}</h3>
   <div class="tags">${esc([...(a.needs||[]).map(n=>n.replace("?"," (optional)")),...(a.ports||[]).map(p=>"port "+p)].join(" · "))}</div>
   <div class="state"><span class="dot ${dot}"></span>${esc(txt)}</div>
   <div class="row">
    ${a.running?`<button onclick="post('/api/stop/${a.name}')" ${a.busy?"disabled":""}>Stop</button>`
               :`<button onclick="post('/api/start/${a.name}')" ${a.busy||!a.ready?"disabled":""}>Start</button>`}
    ${a.running&&a.open?`<a class="btn" style="background:transparent;border:1px solid var(--line)" href="${a.open}" target="_blank">Open</a>`:""}
    <button class="ghost" onclick="showLog('${a.name}')">Log</button></div>
   <div class="msg ${err?"err":""}">${esc(a.msg||(!a.ready?a.why:""))}</div></div>`;
}
async function showLog(n){logApp=n;$("logh").style.display=$("log").style.display="";$("logh").textContent="Log: "+n;loadLog();}
async function loadLog(){if(!logApp)return;const t=await (await fetch("/api/log/"+logApp)).text();const el=$("log");const end=el.scrollTop+el.clientHeight>=el.scrollHeight-5;el.textContent=t;if(end)el.scrollTop=el.scrollHeight;}
async function refresh(){
  try{S=await (await fetch("/api/state")).json();}catch(e){$("os").textContent="launcher stopped";return;}
  $("os").textContent=S.os+(S.ips.length?" · "+S.ips.join(", "):"");
  $("roles").innerHTML=S.apps.filter(a=>a.role).map(card).join("");
  $("tools").innerHTML=S.apps.filter(a=>!a.role).map(card).join("");
  $("check").innerHTML=S.check.map(r=>`<tr><td><span class="dot ${r.ok===true?"ok":r.ok===false?"warn":""}"></span>${esc(r.label)}</td><td>${esc(r.text)}</td></tr>`).join("");
  loadLog();
}
refresh();setInterval(refresh,2000);
</script></body></html>
"""
