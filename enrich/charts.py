"""Every song on the current Top 100 and each genre Top 10 (chrts API)."""
from .common import API_BASE, get_json


def chart_songs():
    pages = [f"{API_BASE}/charts/hot-entries?limit=100"]
    try:
        genres = get_json(f"{API_BASE}/genres?limit=10").get("results", [])
    except Exception:
        genres = []
    pages += [f"{API_BASE}/charts/hot-entries?limit=10&genre={g['slug']}" for g in genres]
    songs = {}
    for page in pages:
        for entry in get_json(page).get("results", []):
            song = entry.get("song") or {}
            vid = song.get("youtubeVideoId")
            if vid and vid not in songs:
                songs[vid] = {
                    "videoId": vid,
                    "title": song.get("title") or "",
                    "artists": [a.get("name", "") for a in song.get("artists") or []],
                    "spotifyUrl": song.get("spotifyUrl"),
                }
    return list(songs.values())
