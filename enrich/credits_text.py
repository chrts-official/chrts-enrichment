"""Turn credit text into the site's shape:
{"songwriting": ["Name (lyrics, music)"], "production": [...], "engineering": [...]}"""
import re

GROUPS = ("songwriting", "production", "engineering")

# Spotify "View credits" roles -> (group, note)
SPOTIFY_ROLES = {
    "composer": ("songwriting", "music"),
    "lyricist": ("songwriting", "lyrics"),
    "writer": ("songwriting", ""),
    "songwriter": ("songwriting", ""),
    "producer": ("production", ""),
    "co-producer": ("production", "co-producer"),
    "executive producer": None,
    "arranger": ("production", "arranger"),
    "mixing engineer": ("engineering", "mix"),
    "mastering engineer": ("engineering", "master"),
    "mixing & mastering engineer": ("engineering", "mix, master"),
    "recording engineer": ("engineering", "recording"),
    "engineer": ("engineering", ""),
    "programmer": ("production", ""),
}


class Credits:
    def __init__(self):
        self.groups = {g: {} for g in GROUPS}

    def add(self, group, name, note=""):
        name = name.strip(" .:-–—'\"")
        if not name or len(name) > 40:
            return
        notes = self.groups[group].setdefault(name, set())
        if note:
            notes.update(n.strip() for n in note.split(","))

    def merge(self, other):
        for g in GROUPS:
            if not self.groups[g]:
                self.groups[g] = other.groups[g]

    def export(self):
        out = {}
        for g in GROUPS:
            for name, notes in self.groups[g].items():
                note = ", ".join(sorted(n for n in notes if n))
                out.setdefault(g, []).append(f"{name} ({note})" if note else name)
        return out

    def __bool__(self):
        return any(self.groups.values())


def parse_spotify_dialog(text):
    """Text of Spotify's Credits dialog: sections, then name / role lines."""
    credits = Credits()
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for name, role_line in zip(lines, lines[1:]):
        roles = [r.strip().lower() for r in re.split(r"\s*[•·,]\s*", role_line)]
        if not roles or not all(r in SPOTIFY_ROLES or r in ("main artist", "featured artist", "artist") for r in roles):
            continue
        for role in roles:
            hit = SPOTIFY_ROLES.get(role)
            if hit:
                credits.add(hit[0], name, hit[1])
    return credits


# ---- YouTube descriptions ---------------------------------------------------

LABELS = [
    (r"lyrics?|lyricist|words|geet|शब्द|गीत", "songwriting", "lyrics"),
    (r"written|writer|songwriter", "songwriting", ""),
    (r"music|composer|composition|composed|sangeet|संगीत", "songwriting", "music"),
    (r"co[- ]?produc\w*", "production", "co-producer"),
    (r"produc\w*|beats?|prod\.?", "production", ""),
    (r"arrange\w*", "production", "arranger"),
    (r"mix(?:ing|ed)?\s*(?:&|and|/)\s*master(?:ing|ed)?", "engineering", "mix, master"),
    (r"mix(?:ing|ed)?", "engineering", "mix"),
    (r"master(?:ing|ed)?", "engineering", "master"),
    (r"record(?:ing|ed)?|recorded at", "engineering", "recording"),
]
SKIP = re.compile(
    r"\b(video|dop|director|directed|edit\w*|colou?r\w*|cinemato\w*|camera|cast|model|"
    r"makeup|costume|choreo\w*|thanks|special|label|distribut\w*|follow|subscribe|"
    r"instagram|facebook|tiktok|spotify|apple|stream|copyright|management|booking|"
    r"contact|poster|artwork|design\w*|vocals?|singer|featuring|starring|actor|actress)\b",
    re.I,
)
LINE = re.compile(r"^[\s\-•*~>|►▶✦]*(?P<label>[^:：\n]{2,50}?)\s*(?::|：|\s[-–—]\s|\s+by\s)\s*(?P<names>.+?)\s*$", re.I)


def split_names(text):
    text = re.sub(r"https?://\S+|@[\w.]+|#\w+", "", text)
    text = re.sub(r"\((?:[^)]*(?:insta|ig|@)[^)]*)\)", "", text, flags=re.I)
    parts = re.split(r"\s*(?:,|&|/|\+|\band\b|\s[x×]\s|\|)\s*", text, flags=re.I)
    return [p.strip(" .:-–—'\"") for p in parts
            if 1 < len(p.strip()) <= 40 and not re.search(r"\d{4,}|www|\.com", p, re.I)]


def parse_description(description):
    credits = Credits()
    for raw in (description or "").splitlines():
        line = raw.strip()
        if not line or len(line) > 140:
            continue
        m = LINE.match(line)
        if not m or SKIP.search(m.group("label")):
            continue
        label = m.group("label")
        hits = []
        for pattern, group, note in LABELS:
            if re.search(rf"(?<![a-z])(?:{pattern})(?![a-z])", label, re.I):
                hits.append((group, note))
        if not hits:
            continue
        if re.search(r"produc", label, re.I):  # "Music Producer"
            hits = [h for h in hits if h != ("songwriting", "music")]
        if ("engineering", "mix, master") in hits:
            hits = [h for h in hits if h[0] != "engineering" or h[1] == "mix, master"]
        for name in split_names(m.group("names")):
            for group, note in hits:
                credits.add(group, name, note)
    return credits
