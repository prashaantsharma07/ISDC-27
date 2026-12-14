#!/bin/bash
# TeamMARS install / update on macOS (and Linux). Safe to run again; it keeps your settings.
#
#   curl -fsSL https://raw.githubusercontent.com/prashaantsharma07/ISDC-27/main/install.sh | bash
#   or, from a clone:  bash install.sh
#
# Linux: runs the existing Ubuntu installer (install_apps.sh) unchanged, then adds the teammars command.
# macOS: git (Command Line Tools) + uv (Python manager) -> clone/update -> Python 3.12 for teammars ->
#        `teammars install all` -> Telemetry .app from the newest telemetry-v* release, if there is one ->
#        "TeamMARS" in ~/Applications -> `teammars check`.
# Options: TEAMMARS_REPO (git URL), TEAMMARS_BRANCH (default main), TEAMMARS_DIR (default ~/ISDC-27).
set -euo pipefail
REPO_URL="${TEAMMARS_REPO:-https://github.com/prashaantsharma07/ISDC-27.git}"
BRANCH="${TEAMMARS_BRANCH:-main}"
DIR="${TEAMMARS_DIR:-$HOME/ISDC-27}"
unset PYTHONPATH
step() { printf '\n\033[35m== %s\033[0m\n' "$1"; }

step "1. tools (git, uv)"
if [ "$(uname)" = "Darwin" ] && ! xcode-select -p >/dev/null 2>&1; then
  xcode-select --install || true
  echo "macOS is installing the Command Line Tools (git). When that window says Done, run this again."; exit 1
fi
command -v git >/dev/null || { echo "install git first (Ubuntu: sudo apt install git)"; exit 1; }
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
git --version; uv --version

step "2. code ($DIR, branch $BRANCH)"
[ -d "$DIR/.git" ] || git clone "$REPO_URL" "$DIR"
git -C "$DIR" fetch origin "$BRANCH"
git -C "$DIR" checkout "$BRANCH"
git -C "$DIR" pull --ff-only origin "$BRANCH"

if [ "$(uname)" = "Linux" ]; then
  step "3. Ubuntu: the team installer (unchanged)"
  BRANCH="$BRANCH" bash "$DIR/install_apps.sh" "$DIR"
fi

step "Python for the teammars command"
[ -x "$DIR/.teammars/bin/python" ] || uv venv --python 3.12 "$DIR/.teammars"
uv pip install --python "$DIR/.teammars/bin/python" -q psutil pyserial
TM="$DIR/teammars"

if [ "$(uname)" = "Darwin" ]; then
  step "3. apps (Vision + Ground Station; large download the first time)"
  "$TM" install all

  step "4. Telemetry (QGroundControl build for macOS)"
  OWNER=$(printf '%s' "$REPO_URL" | sed -E 's#\.git$##; s#.*github\.com[/:]##')
  URL=$("$DIR/.teammars/bin/python" -I - "$OWNER" <<'EOP' || true
import json, sys, urllib.request
req = urllib.request.Request("https://api.github.com/repos/%s/releases" % sys.argv[1], headers={"User-Agent": "teammars-installer"})
for r in json.load(urllib.request.urlopen(req, timeout=20)):
    if r["tag_name"].startswith("telemetry-v"):
        for a in r["assets"]:
            if a["name"].endswith(".dmg"):
                print(a["browser_download_url"]); sys.exit()
EOP
)
  if [ -n "$URL" ]; then
    T=$(mktemp -d); curl -fL -o "$T/t.dmg" "$URL"
    hdiutil attach -nobrowse -quiet -mountpoint "$T/mnt" "$T/t.dmg"
    APP=$(ls -d "$T"/mnt/*.app | head -1)
    mkdir -p "$HOME/Applications"; rm -rf "$HOME/Applications/Telemetry.app"
    cp -R "$APP" "$HOME/Applications/Telemetry.app"
    hdiutil detach -quiet "$T/mnt"; rm -rf "$T"
    xattr -dr com.apple.quarantine "$HOME/Applications/Telemetry.app" || true   # unsigned build
    echo "Telemetry installed in ~/Applications/Telemetry.app"
  else
    echo "No telemetry-v* release yet: Telemetry skipped (stock QGroundControl works meanwhile)."
  fi
fi

step "check"
"$TM" check
echo
if [ "$(uname)" = "Darwin" ]; then
  echo "Done. Open TeamMARS from ~/Applications (Launchpad / Spotlight), or run:  $TM launcher"
  echo "First camera use: macOS asks for Camera access; allow it (System Settings > Privacy & Security > Camera)."
else
  echo "Done. Your dock icons work as before; the cross-platform menu is:  $TM launcher"
fi
