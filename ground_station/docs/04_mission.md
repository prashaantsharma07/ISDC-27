# 4. Mission screen

`python gs.py mission`, then `http://localhost:8080/mission`. Designed so a screenshot of
it can go straight into the post-mission PPT.

* **Elevation** in ft and cm (same source as the pilot screen), position (WGS84), mode, distance home, battery.
* **Atmospheric sensor box**: every value the TELEM3 sensor unit sends (temperature,
  humidity, pressure, CO, NO2, NH3 as raw counts and mV; names/units set in `config.json`
  `sensors`). Tiles fade if a value is older than 5 s.
* **Log reading: Zone 1 / Zone 2 / Zone 3 / Site 4** saves the current sensor values with
  time, GPS and height to `flight_data/mission/readings.csv`, and asks the DOWN laptop to save a
  full-quality still tagged with the zone. The table shows all readings (rulebook: at least two
  measurements per zone at the judges' height of 10/15/20 ft).
* **Screenshot** saves the whole screen to `flight_data/mission/screenshots/`.
* **Map**: takeoff point and the pilot's markers, and a dot for the drone now. No flight line.
* **Down camera** in the bottom-right corner, with object names (hammer, pliers, screwdriver,
  cone, tripod, flag, box...) from the DOWN laptop. No red spotter boxes here.
* **Front cam** button adds the front feed in the other corner if you want both.

Every object the down camera names with >30 % confidence is also saved (one still per object
name every 5 s) with its GPS position in `flight_data/detections/down/detections.csv` on the
DOWN laptop: copy that folder after the flight for the survey slides (rulebook: each object
needs an image and coordinates).
