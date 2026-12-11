"""What the cameras look for.

Spotter   - red boxes on anything that does not look like the surrounding
            ground (tool, box, flag, cone...). Pure OpenCV, runs on any CPU.
Obstacle  - front camera "something ahead, turn left/right" warning.
            CPU: optical-flow looming (time-to-contact) while moving.
            GPU (optional): Depth Anything V2 relative depth, also works in hover.
Objects   - names objects on the down camera (hammer, pliers, screwdriver...)
            with the open-vocabulary YOLO-World model. Uses an NVIDIA GPU if
            present, otherwise the CPU at a lower rate.
All three run on worker threads on the newest frame, so they never delay the
video itself: the boxes are at most one analysis cycle (~100 ms) old.
"""
import os
import threading
import time

import cv2
import numpy as np


class Worker:
    """Run fn(frame) on the newest frame in a background thread, keep the last result."""

    def __init__(self, name, fn, max_hz=10):
        self.name, self.fn, self.period = name, fn, 1.0 / max_hz
        self.inp, self.inp_seq, self.done_seq = None, 0, 0
        self.result, self.result_t = None, 0.0
        self.ms = 0.0
        self.error = None
        self.lock = threading.Lock()
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, frame, extra=None):
        with self.lock:
            self.inp = (frame, extra)
            self.inp_seq += 1

    def _run(self):
        while True:
            t0 = time.time()
            with self.lock:
                job, seq = self.inp, self.inp_seq
            if job is None or seq == self.done_seq:
                time.sleep(0.005)
                continue
            try:
                r = self.fn(*job)
                self.result, self.result_t, self.error = r, time.time(), None
            except Exception as e:      # keep the video running whatever happens here
                self.error = "%s: %s" % (type(e).__name__, e)
                time.sleep(0.5)
            self.done_seq = seq
            self.ms = (time.time() - t0) * 1000
            rest = self.period - (time.time() - t0)
            if rest > 0:
                time.sleep(rest)


# ---------------------------------------------------------------- spotter
class Spotter:
    """Finds blobs whose colour/brightness differs from the local ground around them.

    The ground's look is estimated per frame with a large median filter (so the
    reference adapts to sand, grass, red soil, shadows). Pixels far from that
    reference, measured in units of the frame's own noise level, become
    candidates. Boxes must persist over several analysis cycles, which removes
    RF noise speckles and single-frame glitches.
    """

    def __init__(self, scfg, ignore_top=0.0):
        self.k = float(scfg.get("sensitivity", 3.2))
        self.amin = float(scfg.get("min_area_frac", 0.0006))
        self.amax = float(scfg.get("max_area_frac", 0.08))
        self.persist = int(scfg.get("persist_frames", 3))
        self.ignore_top = ignore_top
        self.tracks = []        # [x, y, w, h, hits, misses]

    def __call__(self, img, _extra=None):
        H, W = img.shape[:2]
        sw, sh = 256, 192
        small = cv2.resize(img, (sw, sh), interpolation=cv2.INTER_AREA)
        lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
        bg = np.dstack([cv2.medianBlur(np.ascontiguousarray(lab[:, :, c]).astype(np.uint8), 31)
                        for c in range(3)]).astype(np.float32)
        d = lab - bg
        # robust per-channel scale; colour (a,b) counts more than brightness so shadows matter less
        scale = np.median(np.abs(d).reshape(-1, 3), axis=0) * 1.4826 + np.array([4.0, 1.5, 1.5])
        w = np.array([0.5, 1.0, 1.0], np.float32)
        z = np.sqrt((((d / scale) ** 2) * w).sum(axis=2))
        mask = (z > self.k).astype(np.uint8)
        m = int(0.04 * sw)               # analog edge junk / vignette
        mask[:, :m] = 0
        mask[:, -m:] = 0
        mask[:int(sh * max(self.ignore_top, 0.04))] = 0
        mask[-m:] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        n, _, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
        boxes = []
        area_tot = sw * sh
        for i in range(1, n):
            x, y, bw, bh, a = stats[i]
            if a < self.amin * area_tot or bw * bh > self.amax * area_tot:
                continue
            if bw > 0.6 * sw or bh > 0.6 * sh:
                continue
            if a / float(bw * bh) < 0.15:            # thin scratchy lines = noise/tear
                continue
            sx, sy = W / sw, H / sh
            boxes.append([x * sx, y * sy, bw * sx, bh * sy])
        return self._track(boxes)

    def _track(self, boxes):
        used = set()
        for t in self.tracks:
            best, bi = 0.0, -1
            for i, b in enumerate(boxes):
                if i in used:
                    continue
                o = iou(t, b)
                if o > best:
                    best, bi = o, i
            if best > 0.2:
                b = boxes[bi]
                used.add(bi)
                t[:4] = [0.5 * t[j] + 0.5 * b[j] for j in range(4)]
                t[4] += 1
                t[5] = 0
            else:
                t[5] += 1
        for i, b in enumerate(boxes):
            if i not in used:
                self.tracks.append(list(b) + [1, 0])
        self.tracks = [t for t in self.tracks if t[5] <= 3][:40]
        return [tuple(int(v) for v in t[:4]) for t in self.tracks if t[4] >= self.persist and t[5] <= 1]


def iou(a, b):
    ax2, ay2, bx2, by2 = a[0] + a[2], a[1] + a[3], b[0] + b[2], b[1] + b[3]
    iw = max(0, min(ax2, bx2) - max(a[0], b[0]))
    ih = max(0, min(ay2, by2) - max(a[1], b[1]))
    inter = iw * ih
    u = a[2] * a[3] + b[2] * b[3] - inter
    return inter / u if u > 0 else 0.0


# ---------------------------------------------------------------- obstacle
class Obstacle:
    """Front-camera collision warning. Returns dict(level, text, ttc, side) or None."""

    def __init__(self, ocfg, cfg_root):
        self.ttc_warn = float(ocfg.get("ttc_warn_s", 2.0))
        self.min_speed = float(ocfg.get("min_speed_ms", 0.3))
        self.tilt = float(ocfg.get("camera_tilt_deg", 20))      # Jinjean front cam: 20 deg down
        self.vfov = float(ocfg.get("camera_vfov_deg", 60))
        self.band = float(ocfg.get("band_deg", 12))
        self.prev, self.prev_t = None, 0.0
        self.ttc_hist = {"L": [], "C": [], "R": []}
        self.depth = None
        self.last_warn, self.last_warn_t = None, 0.0
        path = ocfg.get("depth_model", "")
        p = path if os.path.isabs(path) else os.path.join(cfg_root, path)
        use = ocfg.get("depth", "auto")            # auto = on whenever there is a GPU
        from .gpu import torch_device
        dev = torch_device()
        self.depth_note = "off"
        if use != "off" and (use == "force" or (dev and dev != "cpu")):
            if os.path.isdir(p):
                try:
                    self.depth = DepthGPU(p)
                    self.depth_note = "depth on " + self.depth.device
                except Exception as e:
                    self.depth_note = "depth failed: %s" % e
            else:
                self.depth_note = "GPU found but depth model missing: run tools/download_models.py"
        print("obstacle:", self.depth_note)

    def __call__(self, img, st):
        gs = (st or {}).get("gs") or 0.0
        now = time.time()
        g = cv2.cvtColor(cv2.resize(img, (192, 144), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        out = {"level": 0, "text": "", "ttc": {}, "src": "flow"}
        if self.prev is not None and now - self.prev_t < 0.5:
            dt = now - self.prev_t
            flow = cv2.calcOpticalFlowFarneback(self.prev, g, None, 0.5, 3, 15, 3, 5, 1.2, 0)
            h, w = g.shape
            ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
            # Only look along the flight path: rows near the horizon. The camera is
            # tilted down, and the drone pitches forward when it flies, so the
            # horizon sits above the image centre. Ground below that band also
            # "expands" when flying forward and would cause false alarms.
            pitch = (st or {}).get("pitch") or 0.0          # nose down is negative
            px_per_deg = h / self.vfov
            hz = h / 2.0 - (self.tilt - pitch) * px_per_deg   # horizon row
            cx, cy = w / 2.0, hz
            rx, ry = xs - cx, ys - cy
            y0 = int(max(0, hz - self.band * px_per_deg))
            y1 = int(min(h, hz + self.band * px_per_deg))
            out["band"] = [y0 / h, y1 / h]
            if y1 - y0 < h * 0.12:
                self.prev, self.prev_t = g, now
                out["text"] = ""
                return out
            for name, (x0, x1) in {"L": (0, w // 3), "C": (w // 3, 2 * w // 3), "R": (2 * w // 3, w)}.items():
                fx = flow[y0:y1, x0:x1, 0]
                fy = flow[y0:y1, x0:x1, 1]
                # remove the region's common shift (yaw/pitch rotation), keep expansion
                fx = fx - np.median(fx)
                fy = fy - np.median(fy)
                px, py = rx[y0:y1, x0:x1], ry[y0:y1, x0:x1]
                r2 = px * px + py * py + 25.0
                # 70th percentile: reacts once an object covers ~1/3 of the region
                exp_rate = float(np.percentile((px * fx + py * fy) / r2, 70)) / dt   # 1/s
                ttc = 1.0 / exp_rate if exp_rate > 1e-3 else 99.0
                hist = self.ttc_hist[name]
                hist.append(ttc)
                del hist[:-4]
                out["ttc"][name] = float(np.median(hist))
            if gs >= self.min_speed:
                t = out["ttc"]
                if t["C"] < self.ttc_warn or min(t["L"], t["R"]) < self.ttc_warn * 0.7:
                    side = "LEFT" if t["L"] > t["R"] else "RIGHT"
                    if min(t["L"], t["R"]) < self.ttc_warn and t["C"] < self.ttc_warn:
                        out.update(level=2, text="OBSTACLE AHEAD - STOP / BACK OFF")
                    elif t["C"] < self.ttc_warn:
                        out.update(level=2, text="OBSTACLE AHEAD - TURN %s" % side)
                    else:
                        near = "LEFT" if t["L"] < t["R"] else "RIGHT"
                        out.update(level=1, text="OBSTACLE %s - KEEP %s" % (near, "RIGHT" if near == "LEFT" else "LEFT"))
        self.prev, self.prev_t = g, now
        if self.depth is not None and out["level"] == 0:
            d = self.depth.warn(img)
            if d:
                out.update(d)
        # hold a warning on screen for 1.5 s so it does not flicker
        if out["level"] > 0:
            self.last_warn, self.last_warn_t = dict(out), now
        elif self.last_warn and now - self.last_warn_t < 1.5:
            out.update(level=self.last_warn["level"], text=self.last_warn["text"])
        return out


class DepthGPU:
    """Depth Anything V2 (small) relative depth. Flags a region that is much
    closer than the rest of the view and fills a good part of it."""

    def __init__(self, path):
        import torch
        from transformers import AutoImageProcessor, AutoModelForDepthEstimation
        from .gpu import torch_device
        self.torch = torch
        self.device = torch_device() or "cpu"
        self.proc = AutoImageProcessor.from_pretrained(path, local_files_only=True)
        self.model = AutoModelForDepthEstimation.from_pretrained(path, local_files_only=True).to(self.device).eval()
        from .gpu import fp16_ok
        self.dtype = torch.float16 if self.device == "cuda" and fp16_ok() else torch.float32
        self.model = self.model.to(self.dtype)
        self.hist = []

    def warn(self, img):
        rgb = cv2.cvtColor(cv2.resize(img, (384, 288)), cv2.COLOR_BGR2RGB)
        with self.torch.no_grad():
            x = self.proc(images=rgb, return_tensors="pt").to(self.device)
            x["pixel_values"] = x["pixel_values"].to(self.dtype)
            d = self.model(**x).predicted_depth[0].float().cpu().numpy()   # larger = closer
        d = (d - np.percentile(d, 5)) / (np.percentile(d, 95) - np.percentile(d, 5) + 1e-6)
        h, w = d.shape
        band = d[int(h * 0.15):int(h * 0.75)]
        thirds = np.array_split(band, 3, axis=1)
        near = [float((t > 0.85).mean()) for t in thirds]     # fraction of very-close pixels
        self.hist.append(near)
        del self.hist[:-3]
        L, Cn, R = np.median(np.array(self.hist), axis=0)
        if Cn > 0.35:
            return {"level": 2, "text": "OBSTACLE AHEAD - TURN %s" % ("LEFT" if L < R else "RIGHT"), "src": "depth"}
        if max(L, R) > 0.5:
            return {"level": 1, "text": "OBSTACLE %s" % ("LEFT" if L > R else "RIGHT"), "src": "depth"}
        return None


# ---------------------------------------------------------------- object names
class ObjectNamer:
    """YOLO-World open-vocabulary detector: you list the names, it finds them."""

    def __init__(self, ocfg, cfg_root):
        from ultralytics import YOLOWorld
        import torch

        def rp(x):
            return x if os.path.isabs(x) else os.path.join(cfg_root, x)
        classes = list(ocfg["classes"])
        baked, base = rp(ocfg["model"]), rp(ocfg.get("base_model", "models/yolov8s-worldv2.pt"))
        from .gpu import torch_device
        dev = ocfg.get("device", "auto")
        if dev == "auto":
            dev = torch_device() or "cpu"
            dev = "cuda:0" if dev == "cuda" else dev
        self.device = dev
        from .gpu import fp16_ok
        self.half = dev.startswith("cuda") and fp16_ok()   # FP16 only where it is fast (GTX 16xx / RTX)
        if dev == "cpu":
            torch.set_num_threads(2)    # keep cores free for the live video
        model = None
        if os.path.exists(baked):
            model = YOLOWorld(baked)
            if list(model.names.values()) != classes:
                model = None           # class list was edited: rebuild below
        if model is None:
            if not os.path.exists(base):
                raise FileNotFoundError("object model missing: run tools/download_models.py once while online")
            # needs the CLIP text model; cached by tools/download_models.py so this also works offline
            model = YOLOWorld(base)
            model.set_classes(classes)
            model.save(baked)
            model = YOLOWorld(baked)
        self.model = model
        self.conf = float(ocfg.get("conf", 0.15))
        self.imgsz = int(ocfg.get("imgsz", 640) if dev != "cpu" else min(int(ocfg.get("imgsz", 640)), 480))
        self.names = self.model.names

    def __call__(self, img, _extra=None):
        r = self.model.predict(img, conf=self.conf, imgsz=self.imgsz, device=self.device,
                               half=self.half, verbose=False)[0]
        out = []
        for b, c, k in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.cpu().numpy(), r.boxes.cls.cpu().numpy()):
            x1, y1, x2, y2 = b
            out.append((int(x1), int(y1), int(x2 - x1), int(y2 - y1), self.names[int(k)], float(c)))
        return out
