#!/usr/bin/env python3
"""Post-flight video: heavier RF cleanup + flight data burned in, for the PPT.

The camera laptops record flight_data/video/<cam>_<time>.avi plus
<cam>_<time>_frames.csv (telemetry for every frame, same clock), so the sync
is already exact. Optionally merge a richer log:

  python tools/postprocess.py flight_data/video/down_20270201_101500.avi
  python tools/postprocess.py VIDEO.avi --stabilize            # steadier (good for the down cam)
  python tools/postprocess.py VIDEO.avi --log 00000012.BIN      # ArduPilot SD-card log
  python tools/postprocess.py VIDEO.avi --log flight_data/flights/<time>/telemetry.tlog
  python tools/postprocess.py VIDEO.avi --stills 5              # also save a geotagged still every 5 s

ArduPilot .bin times come from GPS (UTC); the laptop clock should be roughly
right. The offset is then fine-tuned automatically by matching the altitude
curve in the log against the one recorded with the video. --offset SECONDS
overrides it. Needs ffmpeg on the PATH.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from gs import flightlog as FL  # noqa: E402


def probe(path):
    cap = cv2.VideoCapture(path)
    w, h = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.release()
    return w, h, fps, n


def xcorr_offset(a_t, a_v, b_t, b_v, search=30.0, guess=0.0):
    """Shift (s) to add to log times b_t so log altitude b matches video altitude a."""
    t0, t1 = max(a_t.min(), b_t.min() + guess - search), min(a_t.max(), b_t.max() + guess + search)
    if t1 - t0 < 20:
        return guess, 0.0
    grid = np.arange(a_t.min(), a_t.max(), 0.1)
    a = np.interp(grid, a_t, a_v)
    best, bs = guess, -1.0
    for sh in np.arange(guess - search, guess + search, 0.1):
        b = np.interp(grid, b_t + sh, b_v, left=np.nan, right=np.nan)
        ok = ~np.isnan(b)
        if ok.sum() < 150:
            continue
        x, y = a[ok] - a[ok].mean(), b[ok] - b[ok].mean()
        d = np.sqrt((x * x).sum() * (y * y).sum())
        if d <= 0:
            continue
        c = float((x * y).sum() / d)
        if c > bs:
            best, bs = sh, c
    return best, bs


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--frames", help="per-frame CSV (default: next to the video)")
    ap.add_argument("--log", help=".bin / .ulg / .tlog / .csv flight log to merge")
    ap.add_argument("--offset", type=float, help="seconds to add to the log's clock")
    ap.add_argument("--stabilize", action="store_true")
    ap.add_argument("--strength", type=float, default=1.0, help="denoise strength (0.5 light .. 2 heavy)")
    ap.add_argument("--stills", type=float, default=0, help="save a geotagged still every N seconds")
    ap.add_argument("--out")
    a = ap.parse_args()
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg not found on PATH (Windows: winget install ffmpeg; Ubuntu: sudo apt install ffmpeg)")
    stem = os.path.splitext(a.video)[0]
    out = a.out or stem + "_clean.mp4"
    frames_csv = a.frames or stem + "_frames.csv"
    fr = pd.read_csv(frames_csv) if os.path.exists(frames_csv) else None
    if fr is None:
        print("no per-frame CSV; HUD needs --log with --offset")
    log = None
    if a.log:
        log = FL.load_any(a.log)
        off = a.offset
        if off is None:
            off = 0.0
            if log.attrs.get("clock") == "boot":
                print("log has no GPS time; matching altitude curves to find the offset")
                if fr is not None:
                    off = float(fr["t"].iloc[0] - log["t"].iloc[0])
            if fr is not None and fr["alt_m"].notna().sum() > 100:
                ok = log["alt_m"].notna()
                off, score = xcorr_offset(fr["t"].values, fr["alt_m"].ffill().fillna(0).values,
                                          log["t"][ok].values, log["alt_m"][ok].values,
                                          search=30.0 if log.attrs.get("clock") != "boot" else 600.0, guess=off)
                print("log offset %.2f s (match %.2f)" % (off, score))
        log["t"] = log["t"] + off
    w, h, fps, n = probe(a.video)
    s = a.strength
    filt = ["hqdn3d=%.1f:%.1f:%.1f:%.1f" % (3 * s, 2.5 * s, 6 * s, 5 * s)]
    tmp_trf = stem + ".trf"
    if a.stabilize:
        print("stabilize pass 1/2 ...")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", a.video, "-vf",
                        "vidstabdetect=shakiness=6:accuracy=12:result=%s" % tmp_trf.replace("\\", "/").replace(":", "\\:"),
                        "-f", "null", "-"], check=True)
        filt.append("vidstabtransform=input=%s:smoothing=15:zoom=2" % tmp_trf.replace("\\", "/").replace(":", "\\:"))
        filt.append("unsharp=5:5:0.6")
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", a.video, "-vf", ",".join(filt),
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                            "-s", "%dx%d" % (w, h), "-r", str(fps), "-i", "-", "-c:v", "libx264",
                            "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", out], stdin=subprocess.PIPE)
    still_dir = stem + "_stills"
    next_still = 0.0
    i = 0
    size = w * h * 3
    while True:
        buf = dec.stdout.read(size)
        if len(buf) < size:
            break
        img = np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
        t = None
        row = None
        if fr is not None and i < len(fr):
            row = fr.iloc[i].to_dict()
            t = row["t"]
            row["age"] = 0.0
        if log is not None and t is not None:
            r2 = FL.sample(log, t)
            if r2:
                row = r2
        FL.draw_hud(img, row, extra=None if t is None else time.strftime("%H:%M:%S", time.localtime(t)))
        enc.stdin.write(img.tobytes())
        if a.stills and t is not None and (i / fps) >= next_still:
            os.makedirs(still_dir, exist_ok=True)
            name = os.path.join(still_dir, "still_%05d" % i)
            cv2.imwrite(name + ".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 95])
            with open(name + ".json", "w") as f:
                json.dump({k: (None if isinstance(v, float) and np.isnan(v) else v)
                           for k, v in (row or {}).items() if k in ("t", "alt_m", "lat", "lon", "yaw", "mode")}, f)
            next_still += a.stills
        i += 1
        if i % 250 == 0:
            print("  %d / %d frames" % (i, n))
    enc.stdin.close()
    enc.wait()
    dec.wait()
    if os.path.exists(tmp_trf):
        os.remove(tmp_trf)
    print("wrote", out)


if __name__ == "__main__":
    main()
