"""Map positions for every city in the Spotify tracker's top-cities data.

Each new (city, country) is looked up once on OpenStreetMap Nominatim
(max 1 request a second, per its usage policy) and kept in
data/city_coordinates.json.
"""
import csv
import io
import time

from .common import TRACKER_RAW, get, get_json, load, q, save

NOMINATIM = "https://nominatim.openstreetmap.org/search"


def update(limit=200):
    rows = csv.DictReader(io.StringIO(get(f"{TRACKER_RAW}/data/artist_cities.csv")))
    coords = load("city_coordinates.json", {})
    wanted = sorted({(r["city"], r["country"]) for r in rows if r.get("city") and r.get("country")})
    added = 0
    for city, country in wanted:
        key = f"{city}|{country}"
        if key in coords or added >= limit:
            continue
        try:
            hits = get_json(
                f"{NOMINATIM}?q={q(city)}&countrycodes={country.lower()}&format=json&limit=1",
                {"User-Agent": "chrts-enrichment/1.0 (github.com/chrts-official)"},
            )
        except Exception:
            hits = []
        coords[key] = {"lat": round(float(hits[0]["lat"]), 3), "lon": round(float(hits[0]["lon"]), 3)} if hits else None
        added += 1
        time.sleep(1.1)
    save("city_coordinates.json", coords)
    return len(wanted), added
