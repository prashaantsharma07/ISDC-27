#!/bin/bash
# Laptop install / update of the TeamMARS apps. Safe to run again; it keeps your settings.
#   bash install_apps.sh [path-to-ISDC-27-clone]
# Telemetry v3.0 (fixed start-up), Ground Station (live map), Vision (YOLO) camera server + dock icons.
set -euo pipefail
REPO="${1:-$HOME/ISDC-27}"
BRANCH="${BRANCH:-main}"
APPS="$HOME/TeamMARS"
LA="$HOME/.local/share/applications"
unset PYTHONPATH   # keep ROS Python packages out of the installs

echo "== 1. code ($REPO, branch $BRANCH)"
[ -d "$REPO/.git" ] || git clone https://github.com/prashaantsharma07/ISDC-27.git "$REPO"
git -C "$REPO" fetch origin "$BRANCH"
git -C "$REPO" checkout "$BRANCH"
git -C "$REPO" pull --ff-only origin "$BRANCH"
# an older downloaded copy of this script: carry on with the one that came with the code
if ! cmp -s "$0" "$REPO/install_apps.sh"; then exec bash "$REPO/install_apps.sh" "$REPO"; fi

echo "== 2. Telemetry"
mkdir -p "$APPS"; cd "$APPS"
if [ ! -x Telemetry_3.0/AppRun ]; then
  U=https://github.com/prashaantsharma07/ISDC-27/releases/download/v3.0
  [ -f Telemetry_3.0_x86_64.AppImage ] || curl -fL -O "$U/Telemetry_3.0_x86_64.AppImage"
  curl -fsL -O "$U/Telemetry_3.0_x86_64.AppImage.sha256"
  sha256sum -c Telemetry_3.0_x86_64.AppImage.sha256
  chmod +x Telemetry_3.0_x86_64.AppImage
  rm -rf squashfs-root Telemetry_3.0
  ./Telemetry_3.0_x86_64.AppImage --appimage-extract >/dev/null
  mv squashfs-root Telemetry_3.0
fi
# v3.0 release bug: its start script runs the first executable in usr/bin, which can be qt.conf or the old v2.2 binary
rm -f Telemetry_3.0/usr/bin/TeamMARS-Telemetry
chmod -x Telemetry_3.0/usr/bin/qt.conf
cp "$REPO/brand/telemetry_icon.png" "$APPS/"

echo "== 3. Vision (runs from the repo, so git pull updates it)"
V="$REPO/vision"
if [ -d "$HOME/TeamMARS-vision" ] && [ ! -L "$HOME/TeamMARS-vision" ]; then
  # old copied install: keep its 1.6 GB Python environment and model instead of downloading again
  [ -d "$V/.venv" ] || { [ -d "$HOME/TeamMARS-vision/.venv" ] && mv "$HOME/TeamMARS-vision/.venv" "$V/.venv"; } || true
  mv -n "$HOME"/TeamMARS-vision/*.pt "$V/" 2>/dev/null || true
  rm -rf "$HOME/TeamMARS-vision"
fi
ln -sfn "$V" "$HOME/TeamMARS-vision"
pkill -f teammars_vision.py 2>/dev/null || true   # restart on the new version
bash "$V/setup.sh"

echo "== 3b. Ground Station (live map; runs from the repo; keeps maps from Vision, an old .venv and flight data)"
G="$REPO/ground_station"
pkill -f "gs.py (pilot|mission|front|down)" 2>/dev/null || true   # the old Ground Station holds the same port
pkill -f ground_station.py 2>/dev/null || true
bash "$G/setup.sh"

echo "== 4. launchers + dock"
mkdir -p "$LA" "$HOME/.cache"
cat > "$LA/telemetry.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=Telemetry
Comment=TeamMARS ground control and telemetry v3.0
Exec=$APPS/Telemetry_3.0/AppRun
Path=$HOME
Icon=$APPS/telemetry_icon.png
Terminal=false
Categories=Science;Engineering;
StartupWMClass=Telemetry
EOD
sed "s#@HOME@#$HOME#g" "$V/vision.desktop" > "$LA/vision.desktop"
sed "s#@REPO@#$REPO#g" "$G/ground-station.desktop" > "$LA/ground-station.desktop"
# the four start-at-login entries of the old Ground Station (pilot/mission/front/down) are gone for good
rm -f "$HOME"/.config/autostart/isdc-{pilot,mission,front,down}.desktop
rm -f "$LA/teammars-fpv-detector.desktop"   # old app launcher (its own files are left alone)
update-desktop-database "$LA" 2>/dev/null || true
python3 -I - <<'EOP'
import ast, subprocess
key = ["org.gnome.shell", "favorite-apps"]
cur = ast.literal_eval(subprocess.check_output(["gsettings", "get", *key], text=True).replace("@as ", ""))
ours = ["telemetry.desktop", "ground-station.desktop", "vision.desktop"]
old = {"teammars-telemetry.desktop", "teammars-vision.desktop", "teammars-detect.desktop", "teammars-pid-tuner.desktop", "teammars-fpv-detector.desktop"}
new = [a for a in cur if a not in old and a not in ours] + ours
subprocess.check_call(["gsettings", "set", *key, str(new)])
print("dock:", new)
EOP

# other laptops reach the Ground Station on 8080 and Vision on 8090; only matters if the Ubuntu firewall is switched on
if command -v ufw >/dev/null && sudo -n true 2>/dev/null && sudo ufw status | grep -q active; then sudo ufw allow 8080/tcp; sudo ufw allow 8090/tcp; fi
echo "Done: Telemetry, Ground Station and Vision (YOLO) are on the dock."
