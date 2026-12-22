"""Every song and artist chrts knows about, from the public chrts API.

- Chart history: every overall Top 100 and genre Top 10, walking back week
  by week (`hot-entries?week=`), the same way the site builds chart history.
- Artist catalogues: every song of every artist seen on any chart, plus
  every registered artist from `/artists` (charted or not), via
  `/artists/<slug>/songs`.

The API allows about 100 requests a minute, so calls are paced and a 429
waits for Retry-After.
"""
import datetime as dt
import json
import logging
import time
import urllib.error

from .common import API_BASE, get_json, load, save

log = logging.getLogger(__name__)
PACE_S = 1.5
MAX_WEEKS = 104


def api(path):
    for attempt in range(4):
        time.sleep(PACE_S)
        try:
            return get_json(f"{API_BASE}{path}")
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                wait = int(e.headers.get("Retry-After") or 30)
                log.info("  API rate limit, waiting %ss", wait)
                time.sleep(min(wait, 90))
                continue
            if e.code == 404:
                return None
            raise
    return None


def _song(song, chart=False):
    return {
        "title": song.get("title") or "",
        "artists": [a.get("name", "") for a in song.get("artists") or []],
        "slugs": [a.get("slug", "") for a in song.get("artists") or []],
        "spotifyUrl": song.get("spotifyUrl"),
        "charted": chart,
    }


def chart_history(genre=None, limit=100):
    week, seen = None, set()
    for _ in range(MAX_WEEKS):
        query = f"limit={limit}" + (f"&genre={genre}" if genre else "") + (f"&week={week}" if week else "")
        page = api(f"/charts/hot-entries?{query}")
        chart = (page or {}).get("chart") or {}
        if not page or not chart.get("id") or chart["id"] in seen:
            if page and not week:
                yield page.get("results", [])
            return
        seen.add(chart["id"])
        yield page.get("results", [])
        start = chart.get("periodDate") or chart.get("weekStart")
        if not start:
            return
        week = (dt.datetime.fromisoformat(start.replace("Z", "+00:00")) - dt.timedelta(days=1)).date().isoformat()


def registered_artists():
    """Every artist registered in chrts, charted or not. An API without the
    public list (production before the server is promoted) gives none."""
    page_no = 1
    while True:
        page = api(f"/artists?limit=100&page={page_no}")
        if not page:
            return
        yield from page.get("results", [])
        if page_no >= (page.get("totalPages") or 1):
            return
        page_no += 1


def build(include_catalogues=True, only_new_artists=False):
    """Update data/catalog.json (songs by video id) and data/artists.json.

    only_new_artists: walk catalogues only of artists never walked before.
    """
    today = dt.date.today().isoformat()
    songs = load("catalog.json", {})
    artists = load("artists.json", {})
    current = set()

    genres = (api("/genres?limit=20") or {}).get("results", [])
    for genre in [None] + [g["slug"] for g in genres]:
        for i, entries in enumerate(chart_history(genre, 10 if genre else 100)):
            for entry in entries:
                song = entry.get("song") or {}
                vid = song.get("youtubeVideoId")
                if not vid:
                    continue
                if i == 0:
                    current.add(vid)
                old = songs.get(vid, {})
                songs[vid] = {**old, **_song(song, True), "firstSeen": old.get("firstSeen", today)}
                for a in song.get("artists") or []:
                    if a.get("slug") and a["slug"] not in artists:
                        artists[a["slug"]] = {"name": a.get("name", ""), "firstSeen": today}

    for artist in registered_artists():
        if artist.get("slug") and artist["slug"] not in artists:
            artists[artist["slug"]] = {"name": artist.get("name", ""), "firstSeen": today}

    if include_catalogues:
        for slug, artist in list(artists.items()):
            if only_new_artists and artist.get("walked"):
                continue
            page_no = 1
            while True:
                page = api(f"/artists/{slug}/songs?limit=100&page={page_no}")
                if not page:
                    break
                for song in page.get("results", []):
                    vid = song.get("youtubeVideoId")
                    if not vid:
                        continue
                    old = songs.get(vid)
                    if old:
                        if artist["name"] not in old["artists"]:
                            old["artists"].append(artist["name"])
                            old["slugs"].append(slug)
                        continue
                    songs[vid] = {
                        "title": song.get("title") or "",
                        "artists": [artist["name"]],
                        "slugs": [slug],
                        "spotifyUrl": song.get("spotifyUrl"),
                        "charted": False,
                        "firstSeen": today,
                    }
                if page_no >= (page.get("totalPages") or 1):
                    break
                page_no += 1
            artist["walked"] = today

    for vid, song in songs.items():
        song["current"] = vid in current
    save("catalog.json", songs)
    save("artists.json", artists)
    log.info("catalog: %d songs (%d on current charts), %d artists", len(songs), len(current), len(artists))
    return songs, artists
