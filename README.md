# chrts-enrichment

Nightly job that fills in what the chrts API doesn't store, for every song on the current Top 100 and genre Top 10s:

| File | What | Sources, in order |
|---|---|---|
| `data/credits.json` | Songwriters, composers, lyricists, producers, engineers per YouTube video id, same shape as chrts-ui's `apps/web/data/song-credits.json` | Spotify's public "View credits" dialog, then the YouTube description |
| `data/lyrics.json` | Lyrics per video id | YouTube description, then LRCLIB |
| `data/spotify_tracks.json` | Video id → Spotify track id (found by searching title + artist) | Spotify search |
| `data/city_coordinates.json` | `City\|CC` → lat/lon for every city in the Spotify tracker's top-cities data | OpenStreetMap Nominatim, looked up once |
| `data/report.json` | Coverage of the last run | |

Runs at 01:30 Nepal time (GitHub Actions, `nightly.yml`), after the spotify-tracker run. Songs keep what earlier nights found; run the workflow manually with **refresh** to re-read everything.

Everything is read the way a logged-out visitor sees it (Playwright for Spotify, the public watch page for YouTube). No API keys.

Local run:

```bash
pip install -r requirements.txt && python -m playwright install chromium
python -m enrich.run --limit 5 --skip-cities
python -m unittest discover -s tests -t .
```

`CHRTS_API_BASE_URL` picks the chart source (default: staging API).
