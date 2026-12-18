"""Artist photos, saved once so the site never has to scrape them.

The chrts API has no artist photo yet (avatarUrl is empty for every artist),
so chrts-ui used to read each artist's YouTube channel page whenever a page
was built. This keeps data/artist_photos.json instead: YouTube channel id ->
photo URL. Each run only looks up channels that have no photo saved yet (new
artists), plus a re-check of saved photos older than REFRESH_DAYS in case an
artist changed theirs. The site still scrapes a channel itself only when it
isn't in this file.

Sources, in order:
  1. the photo the chrts API already gives in its Rising Artists list
  2. the og:image of the public YouTube channel page
"""
import argparse
import datetime as dt
import logging
import re
import time

from .common import API_BASE, get, get_json, load, save

log = logging.getLogger("photos")
FILE = "artist_photos.json"
REFRESH_DAYS = 30
# A channel that keeps failing is tried on this many runs, then left alone.
MAX_TRIES = 3
OG_IMAGE = re.compile(r'<meta property="og:image" content="([^"]+)"')
IMAGE_SRC = re.compile(r'<link rel="image_src" href="([^"]+)"')
CHANNEL_ID = re.compile(r"^UC[A-Za-z0-9_-]{22}$")


def photo_from_channel_page(html):
    """The channel avatar from a channel page, or None."""
    m = OG_IMAGE.search(html) or IMAGE_SRC.search(html)
    url = m.group(1).replace("&amp;", "&") if m else None
    if not url or not url.startswith("https://"):
        return None
    # A channel without its own avatar shows YouTube's default; skip that
    if "/img/" in url or "default" in url.rsplit("/", 1)[-1]:
        return None
    return url


def registered_artists():
    """{channel id: slug} for every artist with a YouTube channel."""
    channels, page = {}, 1
    while True:
        data = get_json(f"{API_BASE}/artists?limit=100&page={page}")
        for a in data.get("results", []):
            cid = a.get("youtubeChannelId") or ""
            if CHANNEL_ID.match(cid):
                channels[cid] = a.get("slug")
        if page >= (data.get("totalPages") or 1):
            return channels
        page += 1


def api_photos():
    """{channel id: photo} the API already has (Rising Artists list)."""
    try:
        data = get_json(f"{API_BASE}/charts/experiments")
    except Exception as e:
        log.warning("could not read the Rising Artists list: %s", e)
        return {}
    return {
        a["youtubeChannelId"]: a["avatarUrl"]
        for a in data.get("rising", [])
        if a.get("youtubeChannelId") and (a.get("avatarUrl") or "").startswith("https://")
    }


def update(refresh=False, today=None):
    today = today or dt.date.today()
    photos = load(FILE, {})
    channels = registered_artists()
    from_api = api_photos()
    stale = (today - dt.timedelta(days=REFRESH_DAYS)).isoformat()
    looked = found = 0

    for cid, slug in sorted(channels.items()):
        entry = photos.get(cid) or {}
        if entry.get("url") and not refresh and entry.get("checked", "") > stale:
            continue
        if not entry.get("url") and entry.get("tries", 0) >= MAX_TRIES and not refresh:
            continue
        looked += 1
        url = from_api.get(cid)
        if not url:
            try:
                html = get(
                    f"https://www.youtube.com/channel/{cid}",
                    {"Accept-Language": "en", "Cookie": "CONSENT=YES+1"},
                )
                url = photo_from_channel_page(html)
            except Exception as e:
                log.warning("  %s: %s", slug, e)
            time.sleep(1)
        if url:
            found += 1
            photos[cid] = {"slug": slug, "url": url, "checked": today.isoformat()}
        elif entry.get("url"):
            # Keep the old photo if the re-check failed
            photos[cid] = {**entry, "slug": slug}
        else:
            photos[cid] = {"slug": slug, "checked": today.isoformat(), "tries": entry.get("tries", 0) + 1}
        log.info("photo %s -> %s", slug, "found" if url else "none")

    save(FILE, photos)
    have = sum(1 for cid in channels if photos.get(cid, {}).get("url"))
    log.info("looked up %d channels, found %d; %d of %d artists have a photo", looked, found, have, len(channels))
    return have, len(channels)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="re-check every channel")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    update(refresh=args.refresh)


if __name__ == "__main__":
    main()
