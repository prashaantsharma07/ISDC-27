#!/usr/bin/env python3
"""Download map tiles for the flying field ONCE while online, so the Ground
Station has its satellite map with no internet at the venue.

  python tools/prefetch_tiles.py --preset thapar            # practice field, Thapar Institute, Patiala
  python tools/prefetch_tiles.py --preset dsu               # ISDC venue, DSU Devarakaggalahalli campus
  python tools/prefetch_tiles.py --place "some place name" --radius 800
  python tools/prefetch_tiles.py --lat 30.3564 --lon 76.3625 --radius 600 --source osm

Default zooms 14-19 (about 1k tiles for 600 m, ~10-20 MB). Copy the
resulting ground_station/tiles/ folder to other laptops (same place). Satellite imagery: Esri World Imagery (respect their
terms: personal/educational use, attribution). Street map: OpenStreetMap
(keep downloads small; their tile policy forbids bulk scraping).
"""
import argparse
import math
import os
import time
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCES = {
    "esri": ("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", "jpg"),
    "osm": ("https://tile.openstreetmap.org/{z}/{x}/{y}.png", "png"),
}


PRESETS = {
    # Thapar Institute campus, Patiala (Wikipedia: 30.3564 N, 76.3625 E)
    "thapar": {"lat": 30.3564, "lon": 76.3625, "radius": 900},
    # ISDC 2027 venue: Dayananda Sagar University, Devarakaggalahalli, Bengaluru South 562112
    # (OpenStreetMap: DSU, DSU SOE Entrance Rd, Kiranagere, Harohalli taluk, 562112)
    "dsu": {"lat": 12.659540, "lon": 77.450765, "radius": 1200},
}


def geocode(place):
    """Find a place by name with OpenStreetMap Nominatim (one request)."""
    import json
    from urllib.parse import quote
    url = "https://nominatim.openstreetmap.org/search?format=json&limit=1&q=" + quote(place)
    req = urllib.request.Request(url, headers={"User-Agent": "teammars-ground-station-tilecache/1.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        res = json.load(r)
    if not res:
        raise SystemExit("place not found: %s (use --lat/--lon)" % place)
    print("found:", res[0].get("display_name"))
    return float(res[0]["lat"]), float(res[0]["lon"])


def deg2tile(lat, lon, z):
    n = 2 ** z
    x = int((lon + 180.0) / 360.0 * n)
    y = int((1.0 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2.0 * n)
    return x, y


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", choices=PRESETS)
    ap.add_argument("--place", help="look the point up by name")
    ap.add_argument("--lat", type=float)
    ap.add_argument("--lon", type=float)
    ap.add_argument("--radius", type=float, help="metres around the point (default 600)")
    ap.add_argument("--zmin", type=int, default=14)
    ap.add_argument("--zmax", type=int, default=19)
    ap.add_argument("--source", choices=SOURCES, default="esri")
    ap.add_argument("--out", default=os.path.join(ROOT, "tiles"))
    a = ap.parse_args()
    if a.preset:
        p = PRESETS[a.preset]
        a.place = a.place or p.get("place")
        a.lat = a.lat if a.lat is not None else p.get("lat")
        a.lon = a.lon if a.lon is not None else p.get("lon")
        a.radius = a.radius or p["radius"]
    if a.lat is None and a.place:
        a.lat, a.lon = geocode(a.place)
    if a.lat is None or a.lon is None:
        raise SystemExit("give --preset, --place or --lat/--lon")
    a.radius = a.radius or 600
    print("centre %.6f, %.6f  radius %.0f m  (https://www.openstreetmap.org/?mlat=%.6f&mlon=%.6f#map=17/%.6f/%.6f)"
          % (a.lat, a.lon, a.radius, a.lat, a.lon, a.lat, a.lon))
    url, ext = SOURCES[a.source]
    dlat = a.radius / 111320.0
    dlon = a.radius / (111320.0 * math.cos(math.radians(a.lat)))
    jobs = []
    for z in range(a.zmin, a.zmax + 1):
        x0, y0 = deg2tile(a.lat + dlat, a.lon - dlon, z)
        x1, y1 = deg2tile(a.lat - dlat, a.lon + dlon, z)
        jobs += [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
    print("%d tiles (z%d-%d) -> %s" % (len(jobs), a.zmin, a.zmax, a.out))
    done = skip = fail = row = 0  # row = failures in a row
    for z, x, y in jobs:
        f = os.path.join(a.out, str(z), str(x), "%d.%s" % (y, ext))
        if os.path.exists(f):
            skip += 1
            continue
        os.makedirs(os.path.dirname(f), exist_ok=True)
        req = urllib.request.Request(url.format(z=z, x=x, y=y), headers={"User-Agent": "teammars-ground-station-tilecache/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                data = r.read()
            with open(f, "wb") as fh:
                fh.write(data)
            done += 1
            row = 0
        except Exception as e:
            fail += 1
            row += 1
            print("fail", z, x, y, e)
            if row == 20:  # exit code stays 0: an offline install goes on without maps
                print("no internet: run again online")
                break
        if (done + fail) % 100 == 0:
            print("  %d/%d" % (done + skip + fail, len(jobs)))
        time.sleep(0.05)
    print("downloaded %d, already had %d, failed %d" % (done, skip, fail))


if __name__ == "__main__":
    main()
