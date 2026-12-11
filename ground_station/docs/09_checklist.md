# 9. Competition-day checklist

Day before (online, at home)
- [ ] `git pull` on all four laptops, same `config.json` everywhere
- [ ] `tools/prefetch_tiles.py` for the venue field; tiles on PILOT and MISSION
- [ ] `tools/download_models.py` on DOWN (and `--depth` on FRONT if it has a GPU)
- [ ] Sync laptop clocks to the internet
- [ ] Rehearse once with `config_local.json`

At the base station
- [ ] Switch + 4 cables, all laptops on mains, Wi-Fi off
- [ ] Receivers on, capture cards plugged into FRONT and DOWN, radio into PILOT
- [ ] Power on; everything starts by itself (or run `python gs.py <role>`)
- [ ] `python gs.py check` on any laptop that shows a red pill
- [ ] Top bar on every screen: 4 laptops green, TELEM OK, both cams LIVE
- [ ] Pilot screen: no PreArm warnings, GPS 3D, elevation reads ~0 ft on the ground
- [ ] Mission screen: sensor box updating, down cam visible in the corner
- [ ] Drop markers for the zones/cones you were given (right-click on the pilot map)

During the mission
- [ ] Elevation stays green (amber at 22 ft, red at 25 ft = DQ line)
- [ ] At each zone, at the judges' height: press Log reading for that zone twice
- [ ] Press Screenshot on the mission screen whenever it shows something worth a slide

After landing (15 min for the PPT)
- [ ] Mission laptop: `flight_data/mission/readings.csv` + `screenshots/`
- [ ] DOWN laptop: `flight_data/detections/down/` (geotagged object stills + CSV)
- [ ] Optional: `tools/postprocess.py` on the down-cam recording for a clean clip
