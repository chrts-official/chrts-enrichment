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

## Schedule

- **Daily, 02:15 Nepal time** (after the Spotify tracker): songs new on any chart
  or never checked, and catalogues of newly seen artists. 75-minute budget.
- **Weekly, Friday 02:15 Nepal time** (right after the new chart): every known
  song again (chart history + every charted artist's catalogue), retrying songs
  and artists that found nothing before. 320-minute budget; whatever is left
  carries over to the next daily runs.

## Files in `data/`

- `catalog.json`: every song chrts knows (video id → title, artists, current/charted).
- `artists.json`: every artist seen on a chart.
- `credits.json`, `lyrics.json`, `spotify_tracks.json`: results per video id.
- `checked.json`: when each song was last looked up (misses wait for the weekly run).
- `spotify_artists.csv`: chrts artists the Spotify tracker didn't follow yet, with
  their Spotify ids. The tracker adds them to its daily run (songs, plays, cities).
- `city_coordinates.json`: positions for Spotify top cities.
