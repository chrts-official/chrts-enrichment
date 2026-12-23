# chrts-enrichment

Nightly job that fills in what the chrts API doesn't store, for every song on the current Top 100 and genre Top 10s:

| File | What | Sources, in order |
|---|---|---|
| `data/credits.json` | Songwriters, composers, lyricists, producers, engineers per YouTube video id, same shape as chrts-ui's `apps/web/data/song-credits.json` | Spotify's public "View credits" dialog, then the YouTube description |
| `data/lyrics.json` | Lyrics per video id | YouTube description, then LRCLIB |
| `data/spotify_tracks.json` | Video id → Spotify track id (found by searching title + artist) | Spotify search |
| `data/city_coordinates.json` | `City\|CC` → lat/lon for every city in the Spotify tracker's top-cities data | OpenStreetMap Nominatim, looked up once |
| `data/artist_photos.json` | YouTube channel id → artist photo URL, so chrts-ui doesn't scrape channel pages | The API's Rising Artists list, then the channel page's og:image. Daily (`artist-photos.yml`), new artists only; saved photos re-checked every 30 days |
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

Once a week, **Friday 02:15 Nepal time**, right after the new chart is released.
Every song and artist already looked up is stored in `data/` (`checked.json`,
`artists.json`, `spotify_artists.json`), so each weekly run only looks up songs
and artists that are new since the last run: new chart entries and the
catalogues of newly charted artists. New artists get their Spotify id for the
tracker; new top cities get positions. Anything that doesn't fit in the
320-minute budget carries over to the next run.

A song or artist that was looked up and found nothing gets one more try on the
next weekly run, then it is left alone. To retry every miss again, run the
workflow by hand from the Actions tab with "weekly" ticked.

## Files in `data/`

- `catalog.json`: every song chrts knows (video id → title, artists, current/charted).
- `artists.json`: every artist seen on a chart.
- `credits.json`, `lyrics.json`, `spotify_tracks.json`: results per video id.
- `checked.json`: when each song was last looked up (misses wait for the weekly run).
- `spotify_artists.csv`: chrts artists the Spotify tracker didn't follow yet, with
  their Spotify ids. The tracker adds them to its daily run (songs, plays, cities).
- `spotify_artist_links.csv` (edit by hand): `slug,spotify_id` for artists the
  search can't find, e.g. when Spotify spells the name differently. The next
  run links them, saves Spotify's name for them, and looks up their songs again,
  matching Spotify rows by artist id.
- `city_coordinates.json`: positions for Spotify top cities.
