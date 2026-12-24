#!/bin/bash
# Start the Ground Station (live map): opens http://localhost:8080/ in the browser. Clicking it again just reopens the page.
#   ./run_ground_station.sh                 # other laptops: http://<this laptop's IP>:8080/
#   ./run_ground_station.sh --no-browser
cd "$(dirname "$0")"
unset PYTHONPATH   # keep ROS (or other) Python packages out
# started from the dock: no terminal, so keep a log
[ -t 1 ] || exec >> "$HOME/.cache/teammars-ground-station.log" 2>&1
exec .venv/bin/python ground_station.py "$@"
