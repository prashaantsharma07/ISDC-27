"""Analog (PAL) feed capture, freeze watchdog and live RF-noise cleanup.

Latency budget: the capture thread always keeps only the NEWEST frame (old
frames are dropped, never queued), and the cleanup below is a handful of
OpenCV calls (~3-6 ms per frame on a laptop CPU), i.e. well under one PAL
frame (40 ms).
"""
import sys
import threading
import time

import cv2
import numpy as np


def _backend(name):
    if name == "auto":
        if sys.platform.startswith("win"):
            return cv2.CAP_DSHOW
        if sys.platform.startswith("linux"):
            return cv2.CAP_V4L2
        return cv2.CAP_ANY
    return {"dshow": cv2.CAP_DSHOW, "msmf": cv2.CAP_MSMF, "v4l2": cv2.CAP_V4L2,
            "any": cv2.CAP_ANY, "ffmpeg": cv2.CAP_FFMPEG}.get(name, cv2.CAP_ANY)


class Capture:
    """Grabs frames on its own thread. restart() re-opens the device (used by the
    freeze watchdog). Device may be an index, a /dev/videoN path, a video file
    (loops, for rehearsal) or 'sim' (synthetic PAL-like test feed)."""

    def __init__(self, cam_cfg):
        self.cfg = cam_cfg
        self.lock = threading.Lock()
        self.frame, self.frame_t, self.seq = None, 0.0, 0
        self.cap = None
        self.opened_t = 0.0
        self.restarts = 0
        self.status = "STARTING"
        self._want_restart = False
        self._stop = False
        self.fps = 0.0
        self.is_file = False
        self.sim = None
        threading.Thread(target=self._run, daemon=True).start()

    def _open(self):
        dev = self.cfg.get("device", 0)
        if dev == "sim":
            from .sim import FakeFeed
            self.sim = FakeFeed(self.cfg.get("sim_kind", "down"))
            return True
        if isinstance(dev, str) and dev.isdigit():
            dev = int(dev)
        self.is_file = isinstance(dev, str) and not dev.startswith("/dev/")
        if self.is_file:
            cap = cv2.VideoCapture(dev)
        else:
            cap = cv2.VideoCapture(dev, _backend(self.cfg.get("backend", "auto")))
        if not cap.isOpened():
            cap.release()
            return False
        if not self.is_file:
            fcc = self.cfg.get("fourcc")
            if fcc:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fcc))
            w, h = self.cfg.get("capture_size", [1280, 720])
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        self.cap = cap
        return True

    def _close(self):
        if self.cap is not None:
            try:
                self.cap.release()
            except Exception:
                pass
        self.cap, self.sim = None, None

    def restart(self, why=""):
        print("capture: restart requested", why)
        self._want_restart = True

    def _run(self):
        backoff = 0.3
        n, t0 = 0, time.time()
        file_dt = None
        while not self._stop:
            if self._want_restart:
                self._want_restart = False
                self._close()
                self.status = "RESTARTING"
                self.restarts += 1
                time.sleep(0.3)
            if self.cap is None and self.sim is None:
                self.status = "RESTARTING" if self.restarts else "STARTING"
                if not self._open():
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 2.0)
                    continue
                backoff = 0.3
                self.opened_t = time.time()
                if self.is_file:
                    fps = self.cap.get(cv2.CAP_PROP_FPS) or 25
                    file_dt = 1.0 / fps
            if self.sim is not None:
                ok, img = True, self.sim.read()
                time.sleep(0.04)
            else:
                ok, img = self.cap.read()
                if self.is_file:
                    if not ok:
                        self.cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                        continue
                    time.sleep(file_dt)
            if not ok or img is None:
                time.sleep(0.01)
                continue
            now = time.time()
            self.status = "OPEN"
            with self.lock:
                self.frame, self.frame_t = img, now
                self.seq += 1
            n += 1
            if now - t0 >= 1.0:
                self.fps, n, t0 = n / (now - t0), 0, now

    def latest(self):
        with self.lock:
            return self.frame, self.frame_t, self.seq

    def stop(self):
        self._stop = True
        self._close()


class FreezeWatch:
    """Decides if the feed is frozen, using frame change AND telemetry.

    A live analog picture is never pixel-identical frame to frame (RF noise),
    even when hovering or sitting on the ground. A frozen capture card repeats
    the same frame, so the change between frames drops to ~0. Telemetry is the
    tie-breaker: if the drone is visibly moving (ground speed, rotation rate or
    climb) the picture must change a lot; a near-still picture during motion
    for 1 s also counts as frozen. Hovering/landed with a noisy-but-similar
    picture is NOT frozen.
    """

    def __init__(self, fcfg):
        self.c = fcfg
        self.prev = None
        self.still_since = None
        self.last_seq, self.last_new_t = -1, time.time()
        self.diff = 0.0

    @staticmethod
    def moving(st):
        if not st:
            return False
        r = st.get("rates") or [0, 0, 0]
        return ((st.get("gs") or 0) > 0.6 or max(abs(x) for x in r) > 20
                or abs(st.get("climb") or 0) > 0.4)

    def check(self, img, seq, now, st):
        """Returns (state, reason). state in LIVE / FROZEN / NO SIGNAL."""
        if seq != self.last_seq:
            self.last_seq, self.last_new_t = seq, now
            # every 4th pixel, NOT averaged: keeps the analog noise, which is what
            # proves the picture is live (a frozen card repeats identical pixels)
            small = cv2.cvtColor(np.ascontiguousarray(img[::4, ::4]), cv2.COLOR_BGR2GRAY)
            if self.prev is not None and self.prev.shape == small.shape:
                self.diff = float(cv2.absdiff(small, self.prev).mean())
            self.prev = small
            if small.std() < 4.0:
                return "NO SIGNAL", "flat picture (receiver/converter blue or black screen)"
        if now - self.last_new_t > self.c["no_frame_s"]:
            return "FROZEN", "no new frames for %.1f s" % (now - self.last_new_t)
        mv = self.moving(st)
        limit = self.c["moving_diff"] if mv else self.c["static_diff"]
        if self.diff < limit:
            if self.still_since is None:
                self.still_since = now
            hold = self.c["moving_static_s"] if mv else self.c["static_s"]
            if now - self.still_since > hold:
                return "FROZEN", "picture not changing (diff %.2f)%s" % (self.diff, " while drone moving" if mv else "")
        else:
            self.still_since = None
        return "LIVE", ""

    def reset(self):
        self.prev, self.still_since = None, None
        self.last_new_t = time.time()


class Cleaner:
    """Live RF-noise cleanup for PAL analog video, one frame of latency at most.

    1. unstretch / crop the converter's 16:9 HDMI output back to 4:3
    2. light field blend (removes interlace combing and line jitter)
    3. 3x3 median (kills RF 'sparkle' dots)
    4. motion-adaptive temporal filter (averages noise where the image is
       still, passes moving parts straight through so nothing smears)
    5. dropout repair: a frame wrecked by RF (snow burst / torn sync) is
       replaced by the last clean frame for up to 0.15 s
    """

    def __init__(self, cam_cfg, dcfg):
        self.size = tuple(cam_cfg.get("work_size", [768, 576]))
        self.crop43 = cam_cfg.get("crop_4_3", True)
        self.strength = float(dcfg.get("temporal", 0.45))
        self.median = int(dcfg.get("median", 3))
        self.deint = dcfg.get("deinterlace", True)
        # low_latency: skip the line blend and the temporal filter (no frame averaging at all)
        self.low_latency = bool(dcfg.get("low_latency", False))
        if self.low_latency:
            self.deint, self.strength = False, 0.0
        self.acc = None
        self.prev_gray = None
        self.noise_hist = []
        self.last_good, self.last_good_t = None, 0.0
        self.held = False
        self.noise = 0.0
        self._bars = None
        self.gpu = None
        want = dcfg.get("gpu", "auto")
        if want != "off":
            from .gpu import torch_device
            dev = torch_device()
            if dev and (dev != "cpu" or want == "force"):
                try:
                    self.gpu = _TorchClean(dev, self.strength, self.median, self.deint)
                except Exception as e:
                    print("denoise: GPU path not used:", e)
        self.device = self.gpu.dev if self.gpu else "cpu"

    def _geometry(self, img):
        h, w = img.shape[:2]
        if self.crop43 and w / h > 1.5:
            if self._bars is None:
                # converter output 16:9: pillarboxed (black bars) or stretched?
                side = int(w * 0.11)
                bars = img[:, :side].mean() < 18 and img[:, -side:].mean() < 18
                self._bars = bars
            if self._bars:
                cw = int(h * 4 / 3)
                x0 = (w - cw) // 2
                img = img[:, x0:x0 + cw]
        return cv2.resize(img, self.size, interpolation=cv2.INTER_AREA)

    def process(self, img, now):
        img = self._geometry(img)
        if self.gpu is not None:
            return self._process_gpu(img, now)
        if self.deint:
            img = cv2.GaussianBlur(img, (1, 3), 0, sigmaY=0.6)
        if self.median >= 3:
            img = cv2.medianBlur(img, self.median)
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        small = cv2.resize(gray, (192, 144), interpolation=cv2.INTER_AREA)
        # noise score: high-frequency energy; RF snow makes it jump
        self.noise = float(np.abs(cv2.Laplacian(small, cv2.CV_16S)).mean())
        hist = self.noise_hist
        base = float(np.median(hist)) if len(hist) >= 10 else None
        bad = False
        if base is not None and self.noise > base * 2.2 + 4:
            bad = True
        if self.prev_gray is not None:
            rows = np.abs(small.astype(np.int16) - self.prev_gray.astype(np.int16)).mean(axis=1)
            # torn sync: a band of rows jumps while the rest is calm
            if rows.max() > 60 and np.median(rows) < 15:
                bad = True
        self.prev_gray = small
        if bad and self.last_good is not None and now - self.last_good_t < 0.15:
            self.held = True
            return self.last_good.copy(), True
        if not bad:
            hist.append(self.noise)
            if len(hist) > 75:
                del hist[0]
        self.held = False
        if self.strength <= 0:
            self.last_good, self.last_good_t = img, now
            return img, False
        # motion-adaptive temporal recursive filter
        f = img.astype(np.float32)
        if self.acc is None or self.acc.shape != f.shape:
            self.acc = f
        else:
            d = cv2.absdiff(f, self.acc)
            d = cv2.GaussianBlur(cv2.cvtColor(d, cv2.COLOR_BGR2GRAY), (5, 5), 0)
            # alpha: 1 - strength where still, ->1 where moving (d > 30)
            a = np.clip((d - 6.0) / 24.0, 0.0, 1.0)
            a = (1.0 - self.strength) + self.strength * a
            a3 = cv2.merge([a, a, a])
            self.acc = cv2.add(self.acc, cv2.multiply(a3, cv2.subtract(f, self.acc)))
        out = np.clip(self.acc, 0, 255).astype(np.uint8)
        self.last_good, self.last_good_t = out, now
        return out, False

    def _dropout(self, img, now):
        """Same RF-wreck test as the CPU path, on a small grey copy (cheap on any CPU)."""
        small = cv2.resize(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY), (192, 144), interpolation=cv2.INTER_AREA)
        self.noise = float(np.abs(cv2.Laplacian(small, cv2.CV_16S)).mean())
        hist = self.noise_hist
        base = float(np.median(hist)) if len(hist) >= 10 else None
        bad = base is not None and self.noise > base * 2.2 + 4
        if self.prev_gray is not None:
            rows = np.abs(small.astype(np.int16) - self.prev_gray.astype(np.int16)).mean(axis=1)
            if rows.max() > 60 and np.median(rows) < 15:
                bad = True
        self.prev_gray = small
        if not bad:
            hist.append(self.noise)
            if len(hist) > 75:
                del hist[0]
        return bad

    def _process_gpu(self, img, now):
        bad = self._dropout(img, now)
        if bad and self.last_good is not None and now - self.last_good_t < 0.15:
            self.held = True
            return self.last_good.copy(), True
        self.held = False
        out = self.gpu.run(img)
        self.last_good, self.last_good_t = out, now
        return out, False

    def reset(self):
        if self.gpu is not None:
            self.gpu.acc = None
        self.acc, self.prev_gray, self.last_good = None, None, None
        self.noise_hist = []
        self._bars = None


class _TorchClean:
    """Line blend + 3x3 median + motion-adaptive temporal filter on the GPU (PyTorch).
    Same maths as the CPU path; one upload and one download per frame."""

    def __init__(self, dev, strength, median, deint):
        import torch
        import torch.nn.functional as F
        self.t, self.F, self.dev = torch, F, dev
        self.strength, self.median, self.deint = strength, median, deint
        from .gpu import fp16_ok
        self.dtype = torch.float16 if dev == "cuda" and fp16_ok() else torch.float32
        v = torch.tensor([0.22, 0.56, 0.22], dtype=self.dtype, device=dev)
        self.kv = v.view(1, 1, 3, 1).repeat(3, 1, 1, 1)          # vertical blend, per channel
        g = torch.tensor([1, 4, 6, 4, 1], dtype=self.dtype, device=dev) / 16.0
        self.kg = (g.view(5, 1) * g.view(1, 5)).view(1, 1, 5, 5)  # 5x5 Gaussian
        self.acc = None
        self.run(np.zeros((576, 768, 3), np.uint8))               # warm up kernels
        self.acc = None

    def run(self, img):
        t, F = self.t, self.F
        with t.no_grad():
            x = t.from_numpy(img).to(self.dev, non_blocking=True).permute(2, 0, 1).unsqueeze(0).to(self.dtype)
            if self.deint:
                x = F.conv2d(F.pad(x, (0, 0, 1, 1), mode="replicate"), self.kv, groups=3)
            if self.median >= 3:
                p = F.pad(x, (1, 1, 1, 1), mode="replicate")
                patches = p.unfold(2, 3, 1).unfold(3, 3, 1)          # 1,3,H,W,3,3
                x = patches.reshape(*patches.shape[:4], 9).median(dim=-1).values
            if self.strength > 0:
                if self.acc is None or self.acc.shape != x.shape:
                    self.acc = x.clone()
                else:
                    d = (x - self.acc).abs().mean(dim=1, keepdim=True)
                    d = F.conv2d(F.pad(d, (2, 2, 2, 2), mode="replicate"), self.kg)
                    a = ((d - 6.0) / 24.0).clamp(0.0, 1.0)
                    a = (1.0 - self.strength) + self.strength * a
                    self.acc = self.acc + a * (x - self.acc)
                x = self.acc
            out = x.clamp(0, 255).to(t.uint8).squeeze(0).permute(1, 2, 0).contiguous().cpu().numpy()
        return out
