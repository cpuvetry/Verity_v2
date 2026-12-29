"""Готові репліки Веріті, які озвучуються заздалегідь (XTTS-v2 у Colab) і лежать як assets/voice/lines/<id>.wav."""
import hashlib
import re

from . import lines as L

SKIP = {"TOOL_HINT", "HELP_TEXT", "NOTE_TEXTS", "WEEKDAYS", "MONTHS", "TAG_RE", "JEALOUS_RE", "APOLOGY_RE"}


def norm(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def line_id(text):
    return hashlib.sha1(norm(text).lower().encode("utf-8")).hexdigest()[:12]


def _walk(v):
    if isinstance(v, str):
        yield v
    elif isinstance(v, dict):
        for x in v.values():
            yield from _walk(x)
    elif isinstance(v, (list, tuple, set)):
        for x in v:
            if not (isinstance(x, str) and x in ("happy", "neutral", "flat", "creepy", "creepier", "sad", "displeased", "stare")):
                yield from _walk(x)


def collect():
    """Усі фіксовані репліки: {id: текст}. Без шаблонів із {…}, службових і надто коротких."""
    out = {}
    for name in dir(L):
        if name.startswith("_") or name in SKIP or not name.isupper():
            continue
        for s in _walk(getattr(L, name)):
            t = norm(s)
            if re.fullmatch(r"[a-z_]+", t):
                continue                       # назви дій (darken_screen…), не репліки
            if 3 <= len(t) <= 220 and "{" not in t and "[" not in t and re.search(r"[A-Za-zА-Яа-яІіЇїЄєҐґ]{2}", t):
                out[line_id(t)] = t
    return out
