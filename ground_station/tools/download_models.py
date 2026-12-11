#!/usr/bin/env python3
"""Run ONCE at home while online, on each laptop that names objects (down cam)
or uses the GPU depth obstacle warning (front cam). After this, everything
works offline.

  python tools/download_models.py            # object namer (YOLO-World) for the classes in config.json
  python tools/download_models.py --depth    # also Depth Anything V2 small (fetched automatically on a GPU laptop)

What it does:
  * downloads models/yolov8s-worldv2.pt
  * downloads the CLIP text model (kept in your user cache, so you can still
    change the class list offline later)
  * bakes the class list from config.json into models/objects_isdc.pt
"""
import argparse
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from gs import config as C  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=os.path.join(ROOT, "config.json"))
    ap.add_argument("--depth", action="store_true")
    a = ap.parse_args()
    cfg = C.load(a.config)
    os.makedirs(os.path.join(ROOT, "models"), exist_ok=True)
    oc = cfg["objects"]
    base = C.path(cfg, oc.get("base_model", "models/yolov8s-worldv2.pt"))
    baked = C.path(cfg, oc["model"])
    from ultralytics import YOLOWorld
    if not os.path.exists(base):
        cwd = os.getcwd()
        os.chdir(os.path.dirname(base))
        YOLOWorld(os.path.basename(base))          # ultralytics downloads it here
        os.chdir(cwd)
    m = YOLOWorld(base)
    m.set_classes(list(oc["classes"]))               # downloads + caches CLIP
    m.save(baked)
    print("object model ready:", baked, list(YOLOWorld(baked).names.values()))
    from gs.gpu import torch_device, describe
    print("compute:", describe())
    if a.depth or (torch_device() not in (None, "cpu")):
        from huggingface_hub import snapshot_download
        dst = C.path(cfg, cfg["obstacle"]["depth_model"])
        snapshot_download("depth-anything/Depth-Anything-V2-Small-hf", local_dir=dst)
        print("depth model ready:", dst)
    print("done. You can now go offline.")


if __name__ == "__main__":
    main()
