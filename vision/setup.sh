#!/bin/bash
# One-time install of Vision (YOLO) (YOLO + OpenCV) into its own venv (~1.6 GB, CPU only).
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt
# fetch the YOLO weights now, so Vision works offline at the venue
.venv/bin/python -I -c "from ultralytics import YOLO; YOLO('yolo11n.pt')" >/dev/null
.venv/bin/python -I -c "import cv2, ultralytics; print('Vision (YOLO) ready: OpenCV', cv2.__version__, '/ Ultralytics', ultralytics.__version__)"
