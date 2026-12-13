"""YouTube view counts for every song chrts knows, for the "Recommended"
(most popular songs) tab on artist pages.

YouTube hides its watch pages from GitHub's servers, so the counts come from
the public Return YouTube Dislike API (`/votes?videoId=`), which mirrors
YouTube's public view count and needs no key. It allows about 100 requests a
minute, so calls are paced and a 429 waits.

Songs: data/catalog.json (every charted artist's catalogue) plus the
catalogue of every registered artist from the public `/artists` list, so
artists who never charted get a Recommended tab too.

Writes data/youtube_views.json: video id -> {"views": int, "date": "YYYY-MM-DD"}.
Songs read longest ago go first, so a run that hits its time budget carries
on with the rest next time.
"""
import argparse
import datetime as dt
import json
import logging
import time
import urllib.error

from . import catalog
from .common import get_json, load, save

log = logging.getLogger("views")
RYD = "https://returnyoutubedislikeapi.com/votes?videoId="
PACE_S = 0.7


def registered_artist_songs():
    """video id -> artist slugs, for every registered artist's catalogue."""
    songs = {}
    page_no = 1
    slugs = []
    while True:
        page = catalog.api(f"/artists?limit=100&page={page_no}")
        if not page:
            break
        slugs += [a["slug"] for a in page.get("results", []) if a.get("slug")]
        if page_no >= (page.get("totalPages") or 1):
            break
        page_no += 1
    for slug in slugs:
        page_no = 1
        while True:
            page = catalog.api(f"/artists/{slug}/songs?limit=100&page={page_no}")
            if not page:
                break
            for song in page.get("results", []):
                if song.get("youtubeVideoId"):
                    songs.setdefault(song["youtubeVideoId"], []).append(slug)
            if page_no >= (page.get("totalPages") or 1):
                break
            page_no += 1
    log.info("registered artists: %d, their songs: %d", len(slugs), len(songs))
    return songs


def view_count(vid):
    for attempt in range(4):
        try:
            hit = get_json(RYD + vid)
            views = hit.get("viewCount")
            return int(views) if isinstance(views, (int, float)) and not hit.get("deleted") else None
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 3:
                wait = int(e.headers.get("Retry-After") or 30)
                log.info("  rate limit, waiting %ss", wait)
                time.sleep(min(wait, 90))
                continue
            if e.code in (400, 404):
                return None
            raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            log.info("  %s failed: %s", vid, e)
            time.sleep(5)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=90, help="minutes to spend")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--max-age", type=int, default=6, help="re-read counts older than this many days")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    deadline = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=args.budget)
    today = dt.date.today()

    vids = set(load("catalog.json", {}))
    try:
        vids |= set(registered_artist_songs())
    except Exception as e:  # the catalogue alone still covers every charted artist
        log.warning("registered artist walk failed: %s", e)

    views = load("youtube_views.json", {})
    stale = (today - dt.timedelta(days=args.max_age)).isoformat()
    todo = sorted((v for v in vids if views.get(v, {}).get("date", "") <= stale),
                  key=lambda v: views.get(v, {}).get("date", ""))[: args.limit]
    log.info("%d songs, %d to read", len(vids), len(todo))

    done = misses = 0
    for i, vid in enumerate(todo, 1):
        if dt.datetime.now(dt.timezone.utc) > deadline:
            log.info("time budget used, stopping at %d/%d", i - 1, len(todo))
            break
        time.sleep(PACE_S)
        count = view_count(vid)
        if count is None:
            misses += 1
            # Keep an older count rather than lose the song
            if vid in views:
                views[vid]["date"] = today.isoformat()
        else:
            views[vid] = {"views": count, "date": today.isoformat()}
            done += 1
        if misses >= 50 and done == 0:
            log.warning("no counts in the first 50 songs; the API may be blocking us, stopping")
            break
        if i % 200 == 0:
            save("youtube_views.json", views)
            log.info("[%d/%d] %d read", i, len(todo), done)
    save("youtube_views.json", views)
    log.info("read %d counts, %d misses, %d songs with views", done, misses, len(views))


if __name__ == "__main__":
    main()
