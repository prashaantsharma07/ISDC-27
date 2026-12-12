"""Small UDP messaging between the four laptops over the wired Ethernet.

Every node listens on its own UDP port (config nodes.<role>.port) and sends
JSON packets straight to the other nodes' IPs (unicast, so it works the same
on Windows and Linux and never leaks onto Wi-Fi).

Packet kinds:
  hb     heartbeat from every node, 2 per second, with its health summary
  ping / pong   round-trip time check
  state  telemetry snapshot from the pilot laptop's hub, 10 per second
  cmd    small commands (e.g. mission asks down cam for a snapshot)
"""
import json
import socket
import threading
import time

ROLES = ["pilot", "mission", "front", "down"]


class Node:
    def __init__(self, cfg, role, on_msg=None):
        self.cfg, self.role = cfg, role
        self.nodes = cfg["nodes"]
        me = self.nodes[role]
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", me["port"]))
        self.sock.settimeout(0.5)
        self.on_msg = on_msg
        self.health = {}            # what this node reports about itself
        self.peers = {r: {"seen": 0.0, "rtt_ms": None, "health": {}} for r in ROLES if r != role}
        self.last_state = None
        self.last_state_t = 0.0
        self._stop = False
        threading.Thread(target=self._rx, daemon=True).start()
        threading.Thread(target=self._tx_hb, daemon=True).start()

    # -- sending
    def send(self, role, obj):
        n = self.nodes.get(role)
        if not n:
            return
        try:
            self.sock.sendto(json.dumps(obj, separators=(",", ":")).encode(), (n["ip"], n["port"]))
        except OSError:
            pass   # cable unplugged: the heartbeat timeout reports it

    def broadcast(self, obj):
        for r in self.peers:
            self.send(r, obj)

    def _tx_hb(self):
        while not self._stop:
            now = time.time()
            self.broadcast({"k": "hb", "from": self.role, "t": now, "health": self.health})
            self.broadcast({"k": "ping", "from": self.role, "t": now})
            time.sleep(0.5)

    # -- receiving
    def _rx(self):
        while not self._stop:
            try:
                data, addr = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            except OSError:
                time.sleep(0.2)
                continue
            try:
                m = json.loads(data)
            except ValueError:
                continue
            src = m.get("from")
            if src in self.peers:
                self.peers[src]["seen"] = time.time()
            k = m.get("k")
            if k == "hb" and src in self.peers:
                self.peers[src]["health"] = m.get("health", {})
            elif k == "ping" and src in self.peers:
                self.send(src, {"k": "pong", "from": self.role, "t": m["t"]})
            elif k == "pong" and src in self.peers:
                self.peers[src]["rtt_ms"] = round((time.time() - m["t"]) * 1000, 1)
            elif k == "state":
                self.last_state, self.last_state_t = m["state"], time.time()
            if self.on_msg:
                try:
                    self.on_msg(m)
                except Exception as e:      # never let a handler kill the receiver
                    print("net handler error:", e)

    def links(self):
        """Peer link table for the screens: up if heard in the last 2 s."""
        now = time.time()
        out = {self.role: {"up": True, "self": True, "health": self.health}}
        for r, p in self.peers.items():
            age = now - p["seen"] if p["seen"] else None
            out[r] = {"up": age is not None and age < 2.0, "age": None if age is None else round(age, 1),
                      "rtt_ms": p["rtt_ms"], "health": p["health"]}
        return out

    def state(self, max_age=2.0):
        """Latest telemetry from the hub, or None if it went quiet."""
        if self.last_state is None or time.time() - self.last_state_t > max_age:
            return None
        return self.last_state

    def close(self):
        self._stop = True
