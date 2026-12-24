#!/bin/bash
# Install the desktop launchers from this repo into ~/.local/share/applications (fills in your home path).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
DEST="$HOME/.local/share/applications"
mkdir -p "$DEST"
rm -f "$DEST"/teammars-{telemetry,vision,pid-tuner,detect}.desktop  # old names (pre-v3.0)
for f in "$HERE"/telemetry/launchers/*.desktop "$HERE"/vision/*.desktop "$HERE"/ground_station/*.desktop; do
  [ -e "$f" ] || continue
  sed "s#@HOME@#$HOME#g; s#@REPO@#$HERE#g" "$f" > "$DEST/$(basename "$f")"
  echo "installed $(basename "$f")"
done
update-desktop-database "$DEST" 2>/dev/null || true
