"""Find song lyrics inside a YouTube description."""
import re

from .credits_text import LINE

HEADER = re.compile(r"^\W*(lyrics|song lyrics|गीत|शब्द|lyrics\s*\(.*\))\W*$", re.I)
NOISE = re.compile(r"https?://|www\.|@\w|#\w|subscribe|follow|instagram|facebook|spotify|©|℗|all rights", re.I)


def _blocks(lines):
    block, gap = [], 0
    for line in lines:
        s = line.strip()
        if not s:
            gap += 1
            if gap > 2 and block:
                yield block
                block = []
            elif block:
                block.append("")
            continue
        gap = 0
        if NOISE.search(s) or LINE.match(s) and len(s) < 60 and ":" in s:
            if block:
                yield block
                block = []
            continue
        block.append(s)
    if block:
        yield block


def lyrics_from_description(description):
    lines = (description or "").splitlines()
    for i, line in enumerate(lines):
        if HEADER.match(line.strip()):
            text = "\n".join(next(_blocks(lines[i + 1:]), [])).strip()
            if text.count("\n") >= 5:
                return text
    best = max(_blocks(lines), key=lambda b: sum(1 for l in b if l), default=[])
    real = [l for l in best if l]
    if len(real) >= 10 and sum(len(l) for l in real) / len(real) <= 70:
        return "\n".join(best).strip()
    return None
