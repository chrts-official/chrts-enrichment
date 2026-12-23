"""Credits and lyrics for every song chrts knows, new artists for the Spotify
tracker, and city positions.

Weekly run, right after each chart release: songs and artists not in our
data yet get looked up. A song or artist that was looked up before and found
nothing gets exactly one more try on the following weekly run, then it is left
alone (--weekly retries every miss again).
Songs go in this order: on a current chart, charted before, rest of the
artists' catalogues. A time budget stops the run cleanly; the next run picks
up where it left off.

Order per song (most efficient / most complete first):
  credits: Spotify "View credits" dialog -> YouTube description
  lyrics:  YouTube description -> LRCLIB
Results only grow: a song keeps what an earlier night found.
"""
import argparse
import datetime as dt
import logging
import random
import time

from . import artists as artist_lookup, catalog, cities, youtube
from .common import get_json, load, q, save
from .credits_text import Credits, parse_description
from .lyrics_text import lyrics_from_description
from .spotify import Spotify, track_id_from_url

log = logging.getLogger("enrich")
# YouTube often hides descriptions from GitHub's servers; stop asking after this many misses in a row.
YT_GIVE_UP = 25


def lrclib(title, artists):
    for artist in artists[:2]:
        try:
            hit = get_json(f"https://lrclib.net/api/get?track_name={q(title)}&artist_name={q(artist)}")
            if hit.get("plainLyrics"):
                return hit["plainLyrics"].strip(), f"https://lrclib.net/api/get/{hit['id']}" if hit.get("id") else None
        except Exception:
            pass
    return None, None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--weekly", action="store_true", help="full catalogue, retry songs and artists that found nothing")
    ap.add_argument("--refresh", action="store_true", help="re-read songs that already have data")
    ap.add_argument("--budget", type=float, default=50, help="minutes to spend on songs")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--skip-cities", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    began = dt.datetime.now(dt.timezone.utc)
    deadline = began + dt.timedelta(minutes=args.budget)

    known = load("catalog.json", {})
    # Daily: chart history is cheap, catalogues only for artists not walked yet.
    songs_by_id, chrts_artists = catalog.build(include_catalogues=True, only_new_artists=not args.weekly)
    credits = load("credits.json", {})
    lyrics = load("lyrics.json", {})
    spotify_ids = load("spotify_tracks.json", {})
    checked = load("checked.json", {})
    today = dt.date.today().isoformat()

    def tries(vid):
        c = checked.get(vid)
        if c is None:
            return 0, None
        if isinstance(c, str):  # older format: one try on that date
            return 1, c
        return c.get("tries", 1), c.get("date")

    def wanted(vid):
        if args.refresh:
            return True
        if vid in credits and vid in lyrics:
            return False
        n, last = tries(vid)
        if n == 0 or args.weekly:
            return True
        return n < 2 and last != today  # one more try on a later run

    stats = {"catalog_songs": len(songs_by_id), "done": 0, "spotify_matched": 0,
             "credits_spotify": 0, "credits_youtube": 0, "lyrics_youtube": 0, "lyrics_lrclib": 0,
             "new_songs": len(set(songs_by_id) - set(known))}

    def flush():
        save("credits.json", credits)
        save("lyrics.json", lyrics)
        save("spotify_tracks.json", spotify_ids)
        save("checked.json", checked)

    yt_misses = 0
    with Spotify() as sp:
        found, missing, linked = artist_lookup.update(sp, chrts_artists, catalog.api, retry_all=args.weekly, deadline=deadline)
        stats.update(artists_added_to_tracker=found, artists_not_on_spotify=missing)
        # A song search can match an artist linked to Spotify by id even where
        # the names differ, so songs by an artist just linked by hand get
        # looked up again.
        spotify_artists = load("spotify_artists.json", {})
        artist_ids = {slug: a["id"] for slug, a in spotify_artists.items() if a.get("id")}
        spotify_names = {slug: a["spotify_name"] for slug, a in spotify_artists.items() if a.get("spotify_name")}
        for vid, song in songs_by_id.items():
            if linked & set(song.get("slugs") or []) and vid not in credits:
                checked.pop(vid, None)
                spotify_ids.pop(vid, None)

        order = sorted(songs_by_id, key=lambda v: (not songs_by_id[v].get("current"), not songs_by_id[v].get("charted"), v not in known, v))
        todo = [v for v in order if wanted(v)][: args.limit]
        stats["todo"] = len(todo)

        for i, vid in enumerate(todo, 1):
            if dt.datetime.now(dt.timezone.utc) > deadline:
                log.info("time budget used, stopping at %d/%d", i - 1, len(todo))
                break
            song = songs_by_id[vid]
            title, artists = song["title"], song["artists"]
            need_credits = args.refresh or vid not in credits
            need_lyrics = args.refresh or vid not in lyrics
            log.info("[%d/%d] %s - %s", i, len(todo), title, ", ".join(artists))
            got = Credits()
            sources = []
            if need_credits:
                tid = track_id_from_url(song.get("spotifyUrl")) or spotify_ids.get(vid)
                if not tid:
                    try:
                        slugs = song.get("slugs") or []
                        tid = sp.search_track(
                            title,
                            artists,
                            artist_ids=[artist_ids[x] for x in slugs if x in artist_ids],
                            query_artist=next((spotify_names[x] for x in slugs if x in spotify_names), None),
                        )
                    except Exception as e:
                        log.warning("  spotify search failed: %s", e)
                if tid:
                    spotify_ids[vid] = tid
                    stats["spotify_matched"] += 1
                    try:
                        found = sp.credits(tid)
                    except Exception as e:
                        log.warning("  spotify credits failed: %s", e)
                        found = None
                    if found:
                        got = found
                        sources.append("Spotify")
                        stats["credits_spotify"] += 1
                time.sleep(random.uniform(0.5, 1.2))

            desc = None
            if yt_misses < YT_GIVE_UP:
                try:
                    desc = youtube.description(vid, sp.page)
                    if desc is None:
                        log.info("  no youtube description")
                except Exception as e:
                    log.warning("  youtube failed: %s", e)
                yt_misses = 0 if desc else yt_misses + 1
                if yt_misses == YT_GIVE_UP:
                    log.info("YouTube served no descriptions %d times in a row; skipping it for this run", YT_GIVE_UP)

            if need_credits and desc:
                yt = parse_description(desc)
                before = got.export()
                got.merge(yt)
                if got.export() != before:
                    sources.append("YouTube description")
                    stats["credits_youtube"] += 1
            if need_credits and got:
                credits[vid] = {**got.export(), "sources": sources, "checked": today}

            if need_lyrics:
                text = lyrics_from_description(desc) if desc else None
                source = "YouTube description" if text else None
                url = f"https://www.youtube.com/watch?v={vid}" if text else None
                if not text:
                    text, url = lrclib(title, artists)
                    source = "LRCLIB" if text else None
                if text:
                    lyrics[vid] = {"text": text, "source": source, "url": url, "checked": today}
                    stats["lyrics_youtube" if source.startswith("YouTube") else "lyrics_lrclib"] += 1

            checked[vid] = {"date": today, "tries": tries(vid)[0] + 1}
            stats["done"] += 1
            if i % 10 == 0:
                flush()

    flush()

    if not args.skip_cities:
        total, added = cities.update()
        stats.update(cities_total=total, cities_looked_up=added)

    current = {v for v, s in songs_by_id.items() if s.get("current")}
    stats.update(
        date=today,
        minutes=round((dt.datetime.now(dt.timezone.utc) - began).total_seconds() / 60, 1),
        chart_songs=len(current),
        chart_songs_with_credits=len(current & set(credits)),
        chart_songs_with_lyrics=len(current & set(lyrics)),
        catalog_with_credits=len(set(songs_by_id) & set(credits)),
        catalog_with_lyrics=len(set(songs_by_id) & set(lyrics)),
        catalog_checked=len(set(songs_by_id) & set(checked)),
    )
    save("report.json", stats)
    log.info("%s", stats)


if __name__ == "__main__":
    main()
