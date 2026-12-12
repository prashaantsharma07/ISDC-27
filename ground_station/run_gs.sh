#!/bin/bash
# Ground Station menu (the dock icon): choose what this laptop runs, or stop it.
#   ./run_gs.sh          menu          ./run_gs.sh stop     stop whatever runs
# One role at a time: in config.json pilot+mission share port 8080 and front+down share 8090.
cd "$(dirname "$0")"
unset PYTHONPATH   # keep ROS (or other) Python packages out
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
LOG="$HOME/.cache/teammars-gs"; mkdir -p "$LOG"
command -v zenity >/dev/null || { echo "install the menu first:  sudo apt install zenity"; exit 1; }
menu() { zenity --list --title="Ground Station" --width=640 --height=320 --hide-column=1 --print-column=1 \
           --column=key --column=Choice --column=Details "$@" 2>/dev/null; }
current() { pgrep -af "gs.py (pilot|mission|front|down)( |$)" | grep -v -- "--child" | grep -oE "gs.py [a-z]+" | head -1 | cut -c7-; }
stop() { pkill -f "gs.py $1( |$)"; sleep 1; pkill -9 -f "gs.py $1( |$)" 2>/dev/null; }
screen() { for _ in $(seq 30); do curl -s -o /dev/null "http://localhost:8080/$1" && break; sleep 1; done
           xdg-open "http://localhost:8080/$1" >/dev/null 2>&1; }

ROLE=$(current)
if [ "${1:-}" = stop ]; then [ -n "$ROLE" ] && stop "$ROLE"; exit 0; fi

if [ -n "$ROLE" ]; then
  case "$ROLE" in pilot|mission) extra=(open "Open the $ROLE screen" "in the browser") ;; *) extra=() ;; esac
  pick=$(menu --text="This laptop is running: $ROLE" "${extra[@]}" stop "Stop $ROLE" "camera roles also stop when you close their window")
  case "$pick" in open) screen "$ROLE" ;; stop) stop "$ROLE" ;; esac
  exit 0
fi

pick=$(menu --text="What should this laptop run?" \
  pilot   "Pilot"        "pilot screen + telemetry hub (433 MHz radio plugged in)" \
  mission "Mission"      "map, sensor readings, down camera in a corner" \
  front   "Front camera" "capture card of the front receiver" \
  down    "Down camera"  "capture card of the down receiver")
[ -n "$pick" ] || exit 0
if [ "$pick" = front ] || [ "$pick" = down ]; then
  if pgrep -f teammars_vision.py >/dev/null; then
    zenity --question --title="Ground Station" --text="Vision (YOLO) is running and uses the same port (8090).\nQuit Vision and start the $pick camera?" 2>/dev/null || exit 0
    pkill -f teammars_vision.py; sleep 1
  fi
fi
GS_NO_BROWSER=1 setsid nohup "$PY" gs.py "$pick" > "$LOG/$pick.log" 2>&1 < /dev/null &
case "$pick" in pilot|mission) screen "$pick" ;; esac
