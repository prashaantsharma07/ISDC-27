# 8. Rehearsal on one computer (fake drone, fake cameras)

`config_local.json` puts all four roles on one computer (different ports), with a simulated
drone and simulated PAL cameras (noise, snow bursts, torn frames, a short "freeze" every minute
if `SIM_FREEZE=1` is set, to test the auto-restart).

One command does all of it (Ubuntu; the **Ground Station** dock icon runs the same):

```
./setup.sh rehearsal       # once, online
./run_rehearsal.sh         # start; again = reopen the screens
./run_rehearsal.sh stop
```

Or by hand, in five terminals in the folder:

```
python gs.py sim-drone --config config_local.json
python gs.py pilot     --config config_local.json     # http://localhost:8080/pilot
python gs.py mission   --config config_local.json     # http://localhost:8081/mission
python gs.py front     --config config_local.json
python gs.py down      --config config_local.json
```

The fake drone sits disarmed with a `PreArm: GPS 1: Bad fix` warning, arms after 8 s, climbs to
4 m, flies a ~15 m loop in LOITER, lands, and repeats. It sends TELEM3 sensor values, too.

To rehearse with the real drone on the bench but no camera, keep `config.json` and set a
camera's `device` to `"sim"`. Video files also work as a camera (`"device": "C:/videos/test.avi"`), and they loop.
