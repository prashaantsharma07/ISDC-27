#!/bin/bash
# Run on the laptop:  bash reinstall_apps.sh [path-to-your-ISDC-27-clone]
# 1. pulls the merged main  2. deletes every TeamMARS app version + launchers + settings
# 3. downloads Telemetry v3.0 + Vision fresh  4. pins both to the dock. No test run.
set -euo pipefail
REPO="${1:-$HOME/ISDC-27}"
APPS="$HOME/TeamMARS"
LA="$HOME/.local/share/applications"

echo "== 1. update repo ($REPO)"
if [ -d "$REPO/.git" ]; then
  git -C "$REPO" checkout main && git -C "$REPO" pull --ff-only origin main
else
  git clone https://github.com/prashaantsharma07/ISDC-27.git "$REPO"
fi

echo "== 2. delete old and current apps"
pkill -f 'Telemetry.*AppImage|build/Release/Telemetry|teammars_vision.py' 2>/dev/null || true
sleep 1
find "$HOME" -maxdepth 3 \( -iname '*Telemetry_*x86_64.AppImage*' -o -iname 'TeamMARS-object-detection*' \) -print -exec rm -rf {} +
rm -rfv "$APPS" "$HOME/TeamMARS-vision" "$HOME/.config/TeamMARS"
rm -fv "$LA"/teammars-{telemetry,vision,pid-tuner,detect}.desktop "$LA"/telemetry.desktop "$LA"/vision.desktop

echo "== 3. download fresh"
mkdir -p "$APPS"
cd "$APPS"
U=https://github.com/prashaantsharma07/ISDC-27/releases/latest/download
curl -fL -O "$U/Telemetry_3.0_x86_64.AppImage" -O "$U/Telemetry_3.0_x86_64.AppImage.sha256"
sha256sum -c Telemetry_3.0_x86_64.AppImage.sha256   # stops here if the download is corrupt
chmod +x Telemetry_3.0_x86_64.AppImage
cp "$REPO/brand/telemetry_icon.png" "$APPS/"
cp -r "$REPO/vision" "$HOME/TeamMARS-vision"
bash "$HOME/TeamMARS-vision/setup.sh"   # installs its Python packages (~1.6 GB), needed for it to start

echo "== 4. launchers + dock"
mkdir -p "$LA"
cat > "$LA/telemetry.desktop" <<EOD
[Desktop Entry]
Type=Application
Name=Telemetry
Comment=TeamMARS ground control and telemetry v3.0
Exec=$APPS/Telemetry_3.0_x86_64.AppImage
Path=$HOME
Icon=$APPS/telemetry_icon.png
Terminal=false
Categories=Science;Engineering;
StartupWMClass=Telemetry
EOD
sed "s#@HOME@#$HOME#g" "$HOME/TeamMARS-vision/vision.desktop" > "$LA/vision.desktop"
update-desktop-database "$LA" 2>/dev/null || true
python3 - <<'EOP'
import ast, subprocess
key = ["org.gnome.shell", "favorite-apps"]
cur = ast.literal_eval(subprocess.check_output(["gsettings", "get", *key], text=True).replace("@as ", ""))
old = {"teammars-telemetry.desktop", "teammars-vision.desktop", "teammars-detect.desktop", "teammars-pid-tuner.desktop"}
new = [a for a in cur if a not in old | {"telemetry.desktop", "vision.desktop"}] + ["telemetry.desktop", "vision.desktop"]
subprocess.check_call(["gsettings", "set", *key, str(new)])
print("dock:", new)
EOP
echo "Done. Telemetry and Vision (YOLO) are on the dock."
