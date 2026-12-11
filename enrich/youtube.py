"""Video descriptions from the public YouTube watch page (no API key)."""
import json
import re

from .common import get

PLAYER = re.compile(r"ytInitialPlayerResponse\s*=\s*(\{.+?\})\s*;\s*(?:var|</script>)", re.S)


def description(video_id):
    html = get(
        f"https://www.youtube.com/watch?v={video_id}&hl=en",
        {"Accept-Language": "en-US,en;q=0.9", "Cookie": "CONSENT=YES+1; SOCS=CAI"},
    )
    m = PLAYER.search(html)
    if not m:
        return None
    try:
        return json.loads(m.group(1)).get("videoDetails", {}).get("shortDescription")
    except json.JSONDecodeError:
        return None
