"""Find Spotify ids for chrts artists the Spotify tracker doesn't follow yet.

Writes data/spotify_artists.csv (spotify_id,name,slug). The tracker reads that
file and adds the artists to its daily run, so their songs, plays and top
cities get tracked like everyone else's.

data/spotify_artist_links.csv (slug,spotify_id) holds links added by hand for
artists the search can't find; they win over the search. Each linked
artist's Spotify name is saved too, so song searches can use it.
"""
import csv
import datetime as dt
import io
import logging
import re

from .common import DATA, TRACKER_RAW, get, load, norm, save

log = logging.getLogger(__name__)


def tracked():
    """(ids, normalised names) the tracker already follows."""
    ids, names = set(), set()
    try:
        for line in get(f"{TRACKER_RAW}/config/artists.txt").splitlines():
            parts = line.split("#", 1)[0].split()
            if parts:
                ids.add(parts[0].split("/artist/")[-1].split("?")[0])
        for row in csv.DictReader(io.StringIO(get(f"{TRACKER_RAW}/data/artists.csv"))):
            ids.add(row["artist_id"])
            names.add(norm(row["artist_name"]))
    except Exception as e:
        log.warning("could not read tracker artists: %s", e)
    return ids, names


def hand_links():
    """slug -> Spotify artist id, from data/spotify_artist_links.csv."""
    path = DATA / "spotify_artist_links.csv"
    if not path.exists():
        return {}
    links = {}
    for row in csv.DictReader(io.StringIO(path.read_text())):
        m = re.search(r"([A-Za-z0-9]{22})", row.get("spotify_id") or "")
        if row.get("slug") and m:
            links[row["slug"].strip()] = m.group(1)
    return links


def update(sp, chrts_artists, api, retry_all=False, deadline=None):
    """Look up every chrts artist the tracker lacks.

    Returns (new ids found, still missing, slugs linked by hand this run).
    """
    today = dt.date.today().isoformat()
    state = load("spotify_artists.json", {})
    ids, names = tracked()
    found = 0
    newly_linked = set()
    for slug, aid in hand_links().items():
        old = state.get(slug) or {}
        if old.get("id") == aid and old.get("spotify_name"):
            continue
        try:
            spotify_name = sp.artist_name(aid)
        except Exception as e:
            log.warning("  spotify artist page failed for %s: %s", aid, e)
            spotify_name = None
        name = (chrts_artists.get(slug) or {}).get("name") or old.get("name") or slug
        state[slug] = {"name": name, "id": aid, "spotify_name": spotify_name, "checked": today, "tries": old.get("tries", 0), "by_hand": True}
        if old.get("id") != aid:
            newly_linked.add(slug)
            if aid not in ids:
                found += 1
        log.info("artist %s -> %s (%s, linked by hand)", name, aid, spotify_name)
    for slug, artist in chrts_artists.items():
        if deadline and dt.datetime.now(dt.timezone.utc) > deadline:
            break
        name = artist.get("name", "")
        if norm(name) in names:
            continue
        old = state.get(slug)
        if old and old.get("id"):
            continue
        if old and not retry_all and (old.get("tries", 1) >= 2 or old.get("checked") == today):
            continue  # a miss gets one more try on a later run
        aid = None
        detail = api(f"/artists/{slug}") or {}
        m = re.search(r"artist/([A-Za-z0-9]{22})", detail.get("spotifyArtistUrl") or "")
        if m:
            aid = m.group(1)
        else:
            try:
                aid = sp.search_artist(name)
            except Exception as e:
                log.warning("  spotify artist search failed for %s: %s", name, e)
        state[slug] = {"name": name, "id": aid, "checked": today, "tries": (old or {}).get("tries", 1 if old else 0) + 1}
        if aid and aid not in ids:
            found += 1
        log.info("artist %s -> %s", name, aid or "not found")
    save("spotify_artists.json", state)
    rows = sorted((v["id"], v["name"], k) for k, v in state.items() if v.get("id"))
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["spotify_id", "name", "slug"])
    w.writerows(rows)
    (DATA / "spotify_artists.csv").write_text(buf.getvalue())
    missing = sorted(v["name"] for k, v in state.items() if not v.get("id"))
    return found, missing, newly_linked
