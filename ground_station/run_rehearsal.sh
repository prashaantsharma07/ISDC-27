#!/bin/bash
# Ground station rehearsal: fake drone + pilot + mission + front + down on this one computer
# (config_local.json, simulated cameras). Used by the "Ground Station" dock icon.
#   ./run_rehearsal.sh          start (if already running: just reopen the screens)
#   ./run_rehearsal.sh stop     stop everything
cd "$(dirname "$0")"
unset PYTHONPATH   # keep ROS (or other) Python packages out
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
CFG=config_local.json
LOG="$HOME/.cache/teammars-gs"; mkdir -p "$LOG"
running() { pgrep -f "gs.py .*--config $CFG" >/dev/null || pgrep -f "gs.py sim-drone --config $CFG" >/dev/null; }

if [ "${1:-}" = stop ]; then
  for _ in 1 2 3; do pkill -f "gs.py .*$CFG" || break; sleep 1; done   # supervisors first restart children: repeat
  echo "ground station stopped"; exit 0
fi

if ! running; then
  export GS_NO_BROWSER=1   # we open the screens below, once
  nohup "$PY" gs.py sim-drone --config "$CFG" > "$LOG/sim-drone.log" 2>&1 &
  for role in pilot mission front down; do
    nohup "$PY" gs.py "$role" --config "$CFG" > "$LOG/$role.log" 2>&1 &
  done
  sleep 6   # the self-check runs before each screen starts
fi
xdg-open "http://localhost:8080/pilot" >/dev/null 2>&1 &
xdg-open "http://localhost:8081/mission" >/dev/null 2>&1 &
echo "pilot: http://localhost:8080/pilot   mission: http://localhost:8081/mission   logs: $LOG"
