#!/usr/bin/env bash
# One-command setup of a ground-station laptop (Ubuntu). Run it ONCE, ONLINE, at home:
#
#   ./setup.sh pilot|mission|front|down
#   ./setup.sh rehearsal     # all four roles on this one computer (config_local.json), no start at login
#
# It does everything in docs/02_install.md for that role, then runs the self-check:
#   1. Python virtual environment (.venv) + the packages that role needs
#   2. FRONT/DOWN: PyTorch - the CUDA build if an NVIDIA GPU is found, else the CPU build
#   3. FRONT/DOWN: AI models (object names; depth obstacle model when there is a GPU)
#   4. PILOT/MISSION: offline map tiles for Thapar and DSU
#   5. start at login, keep awake, firewall (autostart/linux/install_autostart.sh)
#   6. python gs.py check  - the full self-check, printed at the end
# Safe to run again: finished steps are quick. From then on the self-check also runs
# automatically every time the ground station starts.
set -euo pipefail
ROLE="${1:-}"
case "$ROLE" in pilot|mission|front|down|rehearsal) ;; *) echo "usage: $0 pilot|mission|front|down|rehearsal"; exit 1 ;; esac
cd "$(dirname "$0")"
GS="$(pwd)"
step() { echo; echo "==== $* ===="; }

step "1. Python environment"
command -v python3 >/dev/null || { echo "install Python first:  sudo apt install python3-venv python3-pip ffmpeg"; exit 1; }
[ -x .venv/bin/python ] || python3 -m venv .venv || { echo "run:  sudo apt install python3-venv  then try again"; exit 1; }
PY="$GS/.venv/bin/python"
"$PY" -m pip install -q --upgrade pip
"$PY" -m pip install -q numpy opencv-python psutil pymavlink pyserial pandas mss

if [ "$ROLE" = front ] || [ "$ROLE" = down ] || [ "$ROLE" = rehearsal ]; then
  step "2. PyTorch"
  GPU=""
  if command -v nvidia-smi >/dev/null && nvidia-smi -L >/dev/null 2>&1; then
    GPU="$(nvidia-smi --query-gpu=name,compute_cap --format=csv,noheader 2>/dev/null | head -1 || nvidia-smi -L | head -1)"
    echo "NVIDIA GPU found: $GPU"
  else
    echo "no NVIDIA GPU (or no NVIDIA driver: 'sudo ubuntu-drivers install' then reboot, then run this again)"
  fi
  if "$PY" -c "import torch, sys; sys.exit(0 if (torch.cuda.is_available() or not '$GPU') else 1)" 2>/dev/null; then
    echo "PyTorch already installed: $("$PY" -c 'import torch; print(torch.__version__, "cuda" if torch.cuda.is_available() else "cpu")')"
  elif [ -n "$GPU" ]; then
    "$PY" -m pip uninstall -y -q torch torchvision 2>/dev/null || true   # replace a CPU-only build
    # CUDA 12.6 wheels still include GTX 9xx/10xx (Maxwell/Pascal) as well as GTX 16xx / RTX
    "$PY" -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cu126 \
      || "$PY" -m pip install -q torch torchvision
  else
    "$PY" -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu \
      || "$PY" -m pip install -q torch torchvision
  fi
  "$PY" -m pip install -q -r requirements.txt

  step "3. AI models"
  if [ "$ROLE" = down ] || [ "$ROLE" = rehearsal ] || "$PY" -c "import sys; sys.path.insert(0,'.'); from gs.gpu import torch_device; sys.exit(0 if torch_device() not in (None,'cpu') else 1)"; then
    "$PY" tools/download_models.py
  else
    echo "FRONT without a GPU: no model needed (flow-based obstacle warning)"
  fi
fi

if [ "$ROLE" = pilot ] || [ "$ROLE" = mission ] || [ "$ROLE" = rehearsal ]; then
  step "4. Offline map tiles"
  "$PY" tools/prefetch_tiles.py --preset thapar | grep -vE '^  [0-9]+/' || echo "tiles: Thapar download had errors, run setup again later"
  "$PY" tools/prefetch_tiles.py --preset dsu | grep -vE '^  [0-9]+/' || echo "tiles: DSU download had errors, run setup again later"
fi

if [ "$ROLE" = rehearsal ]; then
  step "6. Self-check (rehearsal)"
  "$PY" gs.py check --config config_local.json || true
  echo
  echo "Setup finished for rehearsal. Start with:  ./run_rehearsal.sh   (stop: ./run_rehearsal.sh stop)"
  exit 0
fi

step "5. Start at login, keep awake, firewall"
bash autostart/linux/install_autostart.sh "$ROLE" || echo "autostart step had a problem (see above); the rest is done"

step "6. Self-check"
"$PY" gs.py check || true
echo
echo "Setup finished for $ROLE. Start now with:  $PY gs.py $ROLE   (or log out and in)"
