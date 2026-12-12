#!/bin/bash
# Start Vision (YOLO): opens the camera picker in the browser. Clicking it again just reopens the page.
#   ./run_vision.sh                          # pick cameras in the browser
#   ./run_vision.sh --source 2               # start /dev/video2 straight away
#   ./run_vision.sh --source rtsp://... --mode off
# Pages: http://localhost:8090/  (other laptops: http://<this laptop's IP>:8090/)
cd "$(dirname "$0")"
unset PYTHONPATH   # keep ROS (or other) Python packages out of Vision
# started from the dock: no terminal, so keep a log
[ -t 1 ] || exec >> "$HOME/.cache/teammars-vision.log" 2>&1
exec .venv/bin/python -I teammars_vision.py "$@"
