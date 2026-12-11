"""Video descriptions from the public YouTube watch page (no API key).

Tries a plain HTTP fetch first; if YouTube answers with a consent or bot
check instead of the page data, reads it through the headless browser.
"""
import json
import logging
import re

from .common import get

log = logging.getLogger(__name__)
PLAYER = re.compile(r"ytInitialPlayerResponse\s*=\s*(\{.+?\})\s*;\s*(?:var\s|</script>|\(function)", re.S)
DESC_JS = """() => {
  const r = window.ytInitialPlayerResponse;
  if (r && r.videoDetails) return r.videoDetails.shortDescription || '';
  const el = document.querySelector('#description-inline-expander, #description');
  return el ? el.innerText : null;
}"""


SHORT = re.compile(r'"shortDescription":"((?:[^"\\]|\\.)*)"')


def _from_html(html):
    m = SHORT.search(html or "")
    if m:
        try:
            return json.loads(f'"{m.group(1)}"')
        except json.JSONDecodeError:
            pass
    m = PLAYER.search(html or "")
    if not m:
        return None
    try:
        return json.loads(m.group(1)).get("videoDetails", {}).get("shortDescription")
    except json.JSONDecodeError:
        return None


def description(video_id, page=None):
    url = f"https://www.youtube.com/watch?v={video_id}&hl=en"
    try:
        text = _from_html(get(url, {"Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"}))
        if text is not None:
            return text
    except Exception as e:
        log.info("  youtube http failed: %s", e)
    if page is None:
        return None
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=45000)
        for _ in range(16):
            page.wait_for_timeout(500)
            text = _from_html(page.content()) or page.evaluate(DESC_JS)
            if text:
                return text
        log.info("  youtube page had no description (title: %s)", page.title())
    except Exception as e:
        log.info("  youtube browser failed: %s", e)
    return None
