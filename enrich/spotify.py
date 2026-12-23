"""Spotify track lookup and the logged-out "View credits" dialog, via Playwright.

Same approach as chrts-official/spotify-tracker: drive the public web player
like a visitor and read the rendered text. No tokens or private APIs.
"""
import logging
import re
import time

from .common import norm, q
from .credits_text import parse_spotify_dialog

log = logging.getLogger(__name__)

DIALOG_JS = """() => {
  const h = [...document.querySelectorAll('h1,h2')].find(x => x.innerText.trim() === 'Credits');
  let n = h;
  for (let i = 0; i < 8 && n; i++) {
    n = n.parentElement;
    if (n && /Sources|Report error/.test(n.innerText)) return n.innerText;
  }
  return null;
}"""

SEARCH_JS = """() => [...document.querySelectorAll('[data-testid="tracklist-row"]')].slice(0, 8).map(row => {
  const a = row.querySelector('a[href*="/track/"]');
  const links = [...row.querySelectorAll('a[href*="/artist/"]')];
  const artists = links.map(x => x.innerText.trim());
  const ids = links.map(x => x.getAttribute('href').split('/artist/')[1].split(/[?/]/)[0]);
  return a ? [a.getAttribute('href').split('/track/')[1].split('?')[0], a.innerText.trim(), artists, ids] : null;
}).filter(Boolean)"""


ARTIST_SEARCH_JS = """() => {
  const seen = new Set(), out = [];
  for (const a of document.querySelectorAll('main a[href*="/artist/"]')) {
    const id = a.getAttribute('href').split('/artist/')[1].split(/[?/]/)[0];
    const name = (a.getAttribute('title') || a.innerText || '').trim().split('\\n')[0];
    if (id && name && !seen.has(id)) { seen.add(id); out.push([id, name]); }
    if (out.length >= 8) break;
  }
  return out;
}"""


class Spotify:
    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self.pw = sync_playwright().start()
        self.browser = self.pw.chromium.launch(headless=True)
        self.ctx = self.browser.new_context(locale="en-US", viewport={"width": 1400, "height": 1000})
        self.page = self.ctx.new_page()
        return self

    def __exit__(self, *exc):
        for f in (self.ctx.close, self.browser.close, self.pw.stop):
            try:
                f()
            except Exception:
                pass

    def _dismiss_cookies(self):
        for label in ("Reject all", "Accept Cookies", "Close"):
            try:
                btn = self.page.get_by_role("button", name=label)
                if btn.count():
                    btn.first.click(timeout=1500)
                    return
            except Exception:
                pass

    def search_track(self, title, artists, artist_ids=(), query_artist=None):
        """Best track id for title + one of the artists, or None.

        artist_ids: Spotify ids of the song's artists, where known; a row by
        one of them matches even when Spotify spells the name differently
        ("Sacar" for chrts' "SACAR aka Lil Buddha"). query_artist: the name
        to search with, Spotify's own spelling when known.
        """
        first = query_artist or (artists[0] if artists else "")
        query = f"{title} {first}".strip()
        wanted_ids = set(artist_ids)
        self.page.goto(f"https://open.spotify.com/search/{q(query)}/tracks", wait_until="domcontentloaded", timeout=45000)
        self._dismiss_cookies()
        wanted_title, wanted_artists = norm(title), {norm(a) for a in artists}
        for _ in range(20):
            self.page.wait_for_timeout(500)
            rows = self.page.evaluate(SEARCH_JS)
            if not rows:
                continue
            for tid, name, row_artists, row_ids in rows:
                t = norm(name)
                if not t or not wanted_title:
                    continue
                title_ok = t == wanted_title or t.startswith(wanted_title) or wanted_title.startswith(t)
                artist_ok = bool(wanted_artists & {norm(a) for a in row_artists}) or bool(wanted_ids & set(row_ids))
                if title_ok and artist_ok:
                    return tid
            return None
        return None

    def search_artist(self, name):
        """Spotify artist id whose name matches exactly (after normalising), or None."""
        self.page.goto(f"https://open.spotify.com/search/{q(name)}/artists", wait_until="domcontentloaded", timeout=45000)
        self._dismiss_cookies()
        wanted = norm(name)
        for _ in range(20):
            self.page.wait_for_timeout(500)
            rows = self.page.evaluate(ARTIST_SEARCH_JS)
            if rows:
                for aid, found in rows:
                    if wanted and norm(found) == wanted:
                        return aid
                return None
        return None

    def artist_name(self, artist_id):
        """The name on a Spotify artist page, or None."""
        self.page.goto(f"https://open.spotify.com/artist/{artist_id}", wait_until="domcontentloaded", timeout=45000)
        self._dismiss_cookies()
        for _ in range(20):
            self.page.wait_for_timeout(500)
            h1 = self.page.locator("main h1").first
            if h1.count():
                text = h1.inner_text().strip()
                if text:
                    return text
        return None

    def credits(self, track_id):
        self.page.goto(f"https://open.spotify.com/track/{track_id}", wait_until="domcontentloaded", timeout=45000)
        self._dismiss_cookies()
        for _ in range(20):
            self.page.wait_for_timeout(500)
            more = self.page.locator('button[aria-label^="More options for"]').first
            if more.count():
                break
        else:
            return None
        try:
            more.click(timeout=5000)
            self.page.get_by_text("View credits", exact=True).first.click(timeout=5000)
        except Exception as e:
            log.info("no credits menu for %s: %s", track_id, e)
            return None
        for _ in range(16):
            self.page.wait_for_timeout(500)
            text = self.page.evaluate(DIALOG_JS)
            if text:
                self.page.keyboard.press("Escape")
                return parse_spotify_dialog(text)
        self.page.keyboard.press("Escape")
        return None


def track_id_from_url(url):
    m = re.search(r"track/([A-Za-z0-9]{22})", url or "")
    return m.group(1) if m else None
