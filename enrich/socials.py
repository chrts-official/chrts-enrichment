"""Instagram (plus TikTok, Facebook, Spotify) links for every registered chrts artist.

Sources, most trusted first:
  1. the links section of the artist's YouTube channel ("About" panel)
  2. the YouTube channel description
  3. the "About" section of the artist's Spotify page (externalLinks)
  4. the latest ~15 video descriptions on the channel (RSS feed); only handles
     that look like the artist's name, or that appear in most of the videos

Everything found is stored in data/artist_socials.json (one row per artist
slug) and data/artist_socials.csv for review. Nothing is written to the chrts
API: an admin copies reviewed links into the artist's Instagram field.
A row whose `status` is "approved", "rejected" or "manual" is never changed by
a later run, so review decisions stick.

  python -m enrich.socials            # artists not in the file yet
  python -m enrich.socials --all      # re-check every artist that isn't reviewed
"""
import argparse
import csv
import datetime as dt
import io
import json
import logging
import re
import unicodedata
import urllib.parse
from collections import Counter

from .common import API_BASE, DATA, get, get_json, load, norm, save

log = logging.getLogger(__name__)

FILE = "artist_socials.json"
REVIEWED = {"approved", "rejected", "manual"}
IG = re.compile(r"instagram\.com/([A-Za-z0-9_.]{1,30})", re.I)
NOT_HANDLES = {"p", "reel", "reels", "explore", "stories", "accounts", "tv", "direct", "share", "about", "developer", "legal"}
STOP = {"the", "band", "official", "aka", "music", "nepal"}
INITIAL_DATA = re.compile(r"var ytInitialData = (\{.+?\});</script>", re.S)
SPOTIFY_ID = re.compile(r"open\.spotify\.com/(?:intl-[a-z]+/)?artist/([A-Za-z0-9]{22})")


def handles(text):
    """Instagram handles in a piece of text, lower-cased, in order of appearance."""
    s = text or ""
    try:
        s = urllib.parse.unquote(s)
    except Exception:
        pass
    out = []
    for m in IG.finditer(s):
        h = m.group(1).rstrip(".").lower()
        if h and h not in NOT_HANDLES and h not in out:
            out.append(h)
    return out


def _find(obj, key, depth=0):
    if depth > 40 or not isinstance(obj, (dict, list)):
        return None
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        values = obj.values()
    else:
        values = obj
    for v in values:
        r = _find(v, key, depth + 1)
        if r is not None:
            return r
    return None


def parse_channel_about(html):
    """(channel handle, [(link title, link text)], description) from a /about page."""
    m = INITIAL_DATA.search(html or "")
    if not m:
        return None, [], ""
    data = json.loads(m.group(1))
    about = _find(data, "aboutChannelViewModel") or {}
    links = []
    for item in about.get("links") or []:
        v = item.get("channelExternalLinkViewModel") or {}
        links.append(((v.get("title") or {}).get("content", ""), (v.get("link") or {}).get("content", "")))
    handle = (about.get("canonicalChannelUrl") or "").split("youtube.com/")[-1] or None
    return handle, links, about.get("description") or ""


def parse_feed_descriptions(xml):
    return [unescape(d) for d in re.findall(r"<media:description>(.*?)</media:description>", xml or "", re.S)]


def unescape(s):
    for a, b in (("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"), ("&amp;", "&")):
        s = s.replace(a, b)
    return s


def name_like(handle, name, channel_handle=None):
    """Does an Instagram handle look like it belongs to this artist?"""
    h = norm(handle)
    tokens = [t for t in re.split(r"[^a-z0-9]+", unicodedata.normalize("NFKD", name.lower())) if len(t) >= 3 and t not in STOP]
    ch = norm((channel_handle or "").lstrip("@"))
    return bool(
        any(t in h for t in tokens)
        or (norm(name) and norm(name) in h)
        or (ch and len(ch) >= 4 and (ch in h or h in ch))
    )


def other_links(links):
    """TikTok / Facebook / Spotify from the YouTube channel links."""
    out = {}
    for _title, url in links:
        u = url or ""
        if "tiktok.com/@" in u and "tiktok" not in out:
            out["tiktok"] = "https://www." + u[u.index("tiktok.com/@"):].split("?")[0]
        elif "facebook.com/" in u and "facebook" not in out and "profile.php" not in u and "/share" not in u:
            out["facebook"] = "https://www." + u[u.index("facebook.com/"):].split("?")[0]
        m = SPOTIFY_ID.search(u)
        if m and "spotify_id" not in out:
            out["spotify_id"] = m.group(1)
    return out


def decide(name, yt_links, yt_about, video_counts, spotify, channel_handle=None, spotify_from_youtube=False):
    """Pick the best handle. Returns (handle, source, confidence, alternatives)."""
    spotify = [h for h in spotify if h]
    first_yt = (yt_links or yt_about or [None])[0]
    yt_source = "youtube_links" if yt_links else "youtube_about" if yt_about else None
    alts = []
    if first_yt:
        handle, source = first_yt, yt_source
        if spotify and norm(spotify[0]) == norm(first_yt):
            conf, source = "high", yt_source + "+spotify"
        elif spotify:
            conf = "check"  # the two sources disagree: lead with the one the videos mention more
            if video_counts.get(spotify[0], 0) > video_counts.get(first_yt, 0):
                handle, source = spotify[0], "spotify"
                alts.append(f"{first_yt} (youtube)")
            else:
                alts.append(f"{spotify[0]} (spotify)")
        else:
            conf = "high"
    elif spotify:
        handle, source = spotify[0], "spotify"
        conf = "high" if spotify_from_youtube else "medium"
        if video_counts.get(handle):
            conf, source = "high", "spotify+videos"
        elif not spotify_from_youtube and any(
                c >= 3 and name_like(h, name, channel_handle) for h, c in video_counts.items()):
            conf = "check"  # Spotify profile found by name may be someone else
    else:
        ranked = sorted(video_counts.items(), key=lambda kv: -kv[1])
        similar = [(h, c) for h, c in ranked if name_like(h, name, channel_handle)]
        if similar:
            handle, count = similar[0]
            source, conf = "videos_name", "medium" if count >= 3 else "low"
        elif ranked and ranked[0][1] >= 3 and (len(ranked) < 2 or ranked[0][1] > ranked[1][1]):
            handle, count = ranked[0]
            source, conf = "videos_top", "low"
        else:
            handle = source = conf = None
    for h, c in sorted(video_counts.items(), key=lambda kv: -kv[1]):
        if h != handle and (name_like(h, name, channel_handle) or c >= 3) and len(alts) < 4:
            alts.append(f"{h} ({c} videos)")
    return handle, source, conf, alts


# ---------------------------------------------------------------- fetching

def youtube_channel(cid):
    html = get(f"https://www.youtube.com/channel/{cid}/about?hl=en",
               {"Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    handle, links, desc = parse_channel_about(html)
    counts = Counter()
    n = 0
    try:
        descs = parse_feed_descriptions(get(f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"))
        n = len(descs)
        for d in descs:
            counts.update(set(handles(d)))
    except Exception as e:
        log.info("  feed failed: %s", e)
    return {"handle": handle, "links": links, "about": handles(desc), "counts": dict(counts), "videos": n}


class SpotifyLinks:
    """Reads profile.externalLinks from the web player's own artist query (logged out)."""

    def __init__(self, page):
        self.page = page
        self.seen = {}
        page.on("response", self._on_response)

    def _on_response(self, resp):
        if "pathfinder" not in resp.url:
            return
        try:
            body = resp.json()
        except Exception:
            return
        artist = (body.get("data") or {}).get("artistUnion") or {}
        if artist.get("id"):
            items = ((artist.get("profile") or {}).get("externalLinks") or {}).get("items") or []
            self.seen[artist["id"]] = items

    def links(self, artist_id):
        self.page.goto(f"https://open.spotify.com/artist/{artist_id}", wait_until="domcontentloaded", timeout=45000)
        for _ in range(20):
            if artist_id in self.seen:
                return self.seen[artist_id]
            self.page.wait_for_timeout(500)
        return None


def registered_artists():
    out, page = [], 1
    while True:
        d = get_json(f"{API_BASE}/artists?limit=100&page={page}")
        out += d.get("results") or []
        if page >= (d.get("totalPages") or 1):
            return out
        page += 1


def spotify_ids_known():
    """slug -> Spotify artist id from earlier lookups (spotify_artists.json)."""
    return {k: v["id"] for k, v in load("spotify_artists.json", {}).items() if v.get("id")}


def build_row(artist, yt, sp_items, sp_id, sp_from_yt, today):
    name = artist["name"].strip()
    yt = yt or {}
    yt_links = [h for _t, u in yt.get("links", []) for h in handles(u)]
    sp_ig = [h for it in (sp_items or []) if (it.get("name") or "").upper() == "INSTAGRAM" for h in handles(it.get("url"))]
    handle, source, conf, alts = decide(name, yt_links, yt.get("about", []), yt.get("counts", {}), sp_ig,
                                        yt.get("handle"), sp_from_yt)
    extra = other_links(yt.get("links", []))
    for it in sp_items or []:
        kind, url = (it.get("name") or "").lower(), it.get("url") or ""
        if kind in ("tiktok", "facebook") and kind not in extra:
            extra[kind] = url
    return {
        "name": name,
        "instagram": f"https://www.instagram.com/{handle}/" if handle else None,
        "handle": handle,
        "source": source,
        "confidence": conf,
        "alternatives": alts,
        "youtube_channel": f"https://www.youtube.com/{yt['handle']}" if yt.get("handle") else
                           (f"https://www.youtube.com/channel/{artist['youtubeChannelId']}" if artist.get("youtubeChannelId") else None),
        "spotify": f"https://open.spotify.com/artist/{sp_id}" if sp_id else None,
        "tiktok": extra.get("tiktok"),
        "facebook": extra.get("facebook"),
        "status": "to_review" if handle else "not_found",
        "checked": today,
    }


CSV_FIELDS = ["slug", "name", "instagram", "confidence", "source", "alternatives", "status",
              "youtube_channel", "spotify", "tiktok", "facebook", "checked"]


def write_csv(rows):
    order = {"check": 0, "low": 1, "medium": 2, "high": 3, None: 4}
    buf = io.StringIO()
    w = csv.DictWriter(buf, CSV_FIELDS, extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    for slug, r in sorted(rows.items(), key=lambda kv: (order.get(kv[1].get("confidence"), 5), kv[0])):
        w.writerow({**r, "slug": slug, "alternatives": "; ".join(r.get("alternatives") or [])})
    (DATA / "artist_socials.csv").write_text(buf.getvalue())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="re-check every artist that isn't reviewed yet")
    ap.add_argument("--limit", type=int)
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    rows = load(FILE, {})
    today = dt.date.today().isoformat()
    known_sp = spotify_ids_known()
    todo = [a for a in registered_artists()
            if (rows.get(a["slug"], {}).get("status") not in REVIEWED) and (args.all or a["slug"] not in rows)]
    todo = todo[: args.limit]
    log.info("%d artists to check", len(todo))
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_context(locale="en-US").new_page()
        sp = SpotifyLinks(page)
        for i, a in enumerate(todo, 1):
            slug = a["slug"]
            yt = None
            if a.get("youtubeChannelId"):
                try:
                    yt = youtube_channel(a["youtubeChannelId"])
                except Exception as e:
                    log.info("  youtube failed for %s: %s", slug, e)
            sp_id = other_links((yt or {}).get("links", [])).get("spotify_id")
            sp_from_yt = bool(sp_id)
            sp_id = sp_id or known_sp.get(slug)
            items = None
            if sp_id:
                try:
                    items = sp.links(sp_id)
                except Exception as e:
                    log.info("  spotify failed for %s: %s", slug, e)
            rows[slug] = build_row(a, yt, items, sp_id, sp_from_yt, today)
            log.info("[%d/%d] %s -> %s (%s)", i, len(todo), a["name"].strip(), rows[slug]["handle"], rows[slug]["confidence"])
            if i % 20 == 0:
                save(FILE, rows)
        browser.close()
    save(FILE, rows)
    write_csv(rows)


if __name__ == "__main__":
    main()
