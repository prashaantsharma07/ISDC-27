#!/bin/bash
# One-time install of the Ground Station (small venv + the offline maps of the two fields). Safe to run again.
set -euo pipefail
cd "$(dirname "$0")"
# a venv left by the removed Ground Station is reused when it still runs, else rebuilt
.venv/bin/python -c pass 2>/dev/null || { rm -rf .venv; python3 -m venv .venv; }
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
# laptops that already have maps from Vision keep them (moved, not downloaded again)
[ -d tiles ] || [ ! -d ../vision/tiles ] || mv ../vision/tiles tiles
# a failed download (offline) must not fail the install: the map fills up the next time this runs online
for field in thapar dsu; do
  .venv/bin/python -I tools/prefetch_tiles.py --preset $field | tail -1 || echo "map '$field' not downloaded: run setup.sh again when online"
done
.venv/bin/python -I -c "import pymavlink; print('Ground Station ready')"
