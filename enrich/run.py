"""Nightly: credits and lyrics for every chart song, plus city positions.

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

from . import cities, youtube
from .charts import chart_songs
from .common import get_json, load, q, save
from .credits_text import Credits, parse_description
from .lyrics_text import lyrics_from_description
from .spotify import Spotify, track_id_from_url

log = logging.getLogger("enrich")


def lrclib(title, artists):
    for artist in artists[:2]:
        try:
            hit = get_json(f"https://lrclib.net/api/get?track_name={q(title)}&artist_name={q(artist)}")
            if hit.get("plainLyrics"):
                return hit["plainLyrics"].strip()
        except Exception:
            pass
    return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int)
    ap.add_argument("--refresh", action="store_true", help="re-read songs that already have data")
    ap.add_argument("--skip-cities", action="store_true")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    songs = chart_songs()[: args.limit]
    credits = load("credits.json", {})
    lyrics = load("lyrics.json", {})
    spotify_ids = load("spotify_tracks.json", {})
    today = dt.date.today().isoformat()
    stats = {"songs": len(songs), "spotify_matched": 0, "credits_spotify": 0, "credits_youtube": 0,
             "lyrics_youtube": 0, "lyrics_lrclib": 0}

    with Spotify() as sp:
        for i, song in enumerate(songs, 1):
            vid, title, artists = song["videoId"], song["title"], song["artists"]
            need_credits = args.refresh or vid not in credits
            need_lyrics = args.refresh or vid not in lyrics
            log.info("[%d/%d] %s - %s", i, len(songs), title, ", ".join(artists))
            if not (need_credits or need_lyrics):
                continue

            got = Credits()
            sources = []
            if need_credits:
                tid = track_id_from_url(song.get("spotifyUrl")) or spotify_ids.get(vid)
                if not tid:
                    try:
                        tid = sp.search_track(title, artists)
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
            try:
                desc = youtube.description(vid, sp.page)
                if desc is None:
                    log.info("  no youtube description")
            except Exception as e:
                log.warning("  youtube failed: %s", e)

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
                if not text:
                    text = lrclib(title, artists)
                    source = "LRCLIB" if text else None
                if text:
                    lyrics[vid] = {"text": text, "source": source, "checked": today}
                    stats["lyrics_youtube" if source.startswith("YouTube") else "lyrics_lrclib"] += 1

            if i % 10 == 0:
                save("credits.json", credits)
                save("lyrics.json", lyrics)
                save("spotify_tracks.json", spotify_ids)

    save("credits.json", credits)
    save("lyrics.json", lyrics)
    save("spotify_tracks.json", spotify_ids)

    if not args.skip_cities:
        total, added = cities.update()
        stats.update(cities_total=total, cities_looked_up=added)

    chart_ids = {s["videoId"] for s in songs}
    stats.update(
        date=today,
        chart_songs_with_credits=len(chart_ids & set(credits)),
        chart_songs_with_lyrics=len(chart_ids & set(lyrics)),
    )
    save("report.json", stats)
    log.info("%s", stats)


if __name__ == "__main__":
    main()
