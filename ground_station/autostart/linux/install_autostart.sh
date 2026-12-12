#!/usr/bin/env bash
# Usage: ./install_autostart.sh pilot|mission|front|down
# Starts the ground station when you log in to the desktop (needed for the video
# window and browser), stops the laptop sleeping, and opens the firewall if ufw is on.
set -euo pipefail
ROLE="${1:?usage: $0 pilot|mission|front|down}"
GS="$(cd "$(dirname "$0")/../.." && pwd)"
PY="${PYTHON:-$GS/.venv/bin/python}"
[ -x "$PY" ] || PY="$(command -v python3)"
mkdir -p ~/.config/autostart
cat > ~/.config/autostart/isdc-$ROLE.desktop <<EOD
[Desktop Entry]
Type=Application
Name=ISDC ground station ($ROLE)
Exec=bash -c 'cd "$GS" && exec "$PY" gs.py $ROLE >> "$GS/flight_data/autostart_$ROLE.log" 2>&1'
X-GNOME-Autostart-enabled=true
X-GNOME-Autostart-Delay=5
EOD
mkdir -p "$GS/flight_data"
echo "autostart: ~/.config/autostart/isdc-$ROLE.desktop"
# keep awake
gsettings set org.gnome.settings-daemon.plugins.power sleep-inactive-ac-type 'nothing' 2>/dev/null || true
gsettings set org.gnome.desktop.session idle-delay 0 2>/dev/null || true
# serial radio access on the pilot laptop
if [ "$ROLE" = pilot ] && ! id -nG | grep -qw dialout; then
  echo "adding $USER to 'dialout' for the telemetry radio (log out/in after)"; sudo usermod -aG dialout "$USER" || true
fi
if command -v ufw >/dev/null && sudo ufw status | grep -q active; then
  sudo ufw allow 47800/udp; sudo ufw allow 8080/tcp; sudo ufw allow 8090/tcp
fi
echo "Done. Tip: pick 'Ubuntu on Xorg' at the login screen so the mission screenshot button works."
