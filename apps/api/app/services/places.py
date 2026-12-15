"""Place-name matching. The same locality is written in many ways ("Vazirabad", "Wazirabad", "Vazirabad chowk")."""
from __future__ import annotations

import re
from difflib import SequenceMatcher

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import History

SPELLING_RATIO = 0.85


# Marathi and Hindi names have no single English spelling: वजीराबाद is Vazirabad, Wazirabad, Wajirabad or Vajeerabad.
SAME_SOUND = (("w", "v"), ("z", "j"), ("ee", "i"), ("oo", "u"), ("aa", "a"))


def _by_sound(name: str) -> str:
    name = name.casefold()
    for written, sound in SAME_SOUND:
        name = name.replace(written, sound)
    return re.sub(r"([^\W\d_])\1", r"\1", name)  # doubled letters


def _words(name: str) -> set[str]:
    # "Loha Town" is what the data calls the town people simply call "Loha".
    return set(re.findall(r"[^\W_]+", _by_sound(name))) - {"tovn"}


def same_locality(a: str | None, b: str | None, *, same_taluka: bool) -> bool:
    """One name contains the other, or, inside one taluka, they are near-identical spellings. Across talukas
    spelling is not trusted: Mukhed and Mudkhed are different towns."""
    if not a or not b:
        return False
    x, y = _words(a), _words(b)
    if x and y and (x <= y or y <= x):
        return True
    return same_taluka and SequenceMatcher(None, _by_sound(a), _by_sound(b)).ratio() >= SPELLING_RATIO


def known_localities(db: Session) -> dict[str, str]:
    """Locality -> taluka, from the loaded history data. Localities found in several talukas are left out."""
    found: dict[str, set[str]] = {}
    for locality, taluka in db.execute(select(History.broad_location_locality, History.broad_location_taluka).distinct()):
        found.setdefault(locality, set()).add(taluka)
    return {locality: next(iter(talukas)) for locality, talukas in found.items() if len(talukas) == 1}


def taluka_of(locality: str | None, known: dict[str, str]) -> str | None:
    """The taluka of a known locality, or None if it is unknown or ambiguous."""
    if not locality:
        return None
    words = _words(locality)
    matches = {taluka for name, taluka in known.items() if _words(name) and _words(name) <= words}
    return matches.pop() if len(matches) == 1 else None
