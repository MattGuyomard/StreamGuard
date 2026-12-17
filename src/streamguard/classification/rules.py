"""Rule-based semantic suggestions for OCR text.

This is a first, explainable layer: it *suggests* categories from the text content and
user rules. It does not understand arbitrary game interfaces. Scores below
``AUTO_PROTECT_SCORE`` are suggestions that need user confirmation in the MVP.
Future signals (position, neighbours, profiles, temporal consistency) plug in here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable

from streamguard.anonymize.aliases import normalize_name
from streamguard.core.types import TextRegion

AUTO_PROTECT_SCORE = 0.9


class Category(str, Enum):
    PLAYER_NAME = "player_name"
    COORDINATES = "coordinates"
    SERVER_INFO = "server_info"
    SESSION_CODE = "session_code"
    MESSAGE = "message"
    NON_SENSITIVE = "non_sensitive"
    UNKNOWN = "unknown"


@dataclass(slots=True)
class Classification:
    category: Category
    score: float
    reasons: list[str] = field(default_factory=list)

    @property
    def auto_protect(self) -> bool:
        return self.category not in (Category.NON_SENSITIVE, Category.UNKNOWN) and self.score >= AUTO_PROTECT_SCORE


_COORD = re.compile(
    r"(?ix)"
    r"(\b[xyz]\s*[:=]\s*-?\d+(?:[.,]\d+)?)"  # X: 12
    r"|(^\s*-?\d+(?:\.\d+)?\s*[,/;]\s*-?\d+(?:\.\d+)?(?:\s*[,/;]\s*-?\d+(?:\.\d+)?)?\s*$)"  # 12, 34 (, 56)
)
_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d{2,5})?\b")
_SERVER_WORDS = re.compile(r"(?i)\b(server|serveur|srv|shard|realm|royaume|lobby|region|région)\b")
_REGION_CODE = re.compile(r"\b(EU|NA|NAE|NAW|OCE|ASIA|SA|ME|US|BR|KR|JP)[- ]?(West|East|North|South|Central|W|E|\d+)?\b")
_CODE_LABEL = re.compile(r"(?i)\b(code|invite|lobby id|match id|party|room|salon)\b")
_CODE_TOKEN = re.compile(r"\b(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,12}\b")
_TAG_CHARS = re.compile(r"^[\w.\-\[\]#|~^]{3,24}$", re.UNICODE)

_COMMON_WORDS = {
    w.casefold()
    for w in (
        "killed", "kill", "kills", "health", "hp", "ammo", "inventory", "map", "score", "team",
        "level", "lvl", "round", "win", "loss", "victory", "defeat", "online", "offline", "you",
        "and", "the", "with", "by", "a", "to", "of", "press", "menu", "settings", "options",
        "play", "quit", "back", "ready", "players", "player", "joueur", "joueurs", "tué", "par",
        "eliminated", "headshot", "revived", "knocked", "squad", "party", "chat", "all", "global",
    )
}


class RuleBasedClassifier:
    def __init__(self, known_names: Iterable[str] = (), ignore_words: Iterable[str] = ()):
        self._known = {normalize_name(n) for n in known_names if n and n.strip()}
        self._ignore = {normalize_name(w) for w in ignore_words}

    def classify(self, region: TextRegion) -> Classification:
        text = region.text
        if text is None or not text.strip():
            return Classification(Category.UNKNOWN, 0.0, ["no text (manual zone)"])
        norm = normalize_name(text)
        if norm in self._ignore:
            return Classification(Category.NON_SENSITIVE, 0.95, ["user ignore rule"])
        if norm in self._known:
            return Classification(Category.PLAYER_NAME, 0.97, ["matches a user-declared name"])
        if self._known and any(k in norm for k in self._known if len(k) >= 4):
            return Classification(Category.PLAYER_NAME, 0.92, ["contains a user-declared name"])
        if _IP.search(text):
            return Classification(Category.SERVER_INFO, 0.9, ["IP address pattern"])
        if _COORD.search(text):
            return Classification(Category.COORDINATES, 0.85, ["coordinate pattern"])
        if _SERVER_WORDS.search(text) or (_REGION_CODE.search(text) and re.search(r"\d|#", text)):
            return Classification(Category.SERVER_INFO, 0.7, ["server/region keyword"])
        if _CODE_LABEL.search(text) and _CODE_TOKEN.search(text):
            return Classification(Category.SESSION_CODE, 0.8, ["code label + code token"])
        words = text.split()
        if len(words) >= 4:
            return Classification(Category.MESSAGE, 0.4, ["multi-word text"])
        if norm in _COMMON_WORDS or text.strip().isdigit():
            return Classification(Category.NON_SENSITIVE, 0.6, ["common UI word or number"])
        if len(words) == 1 and _TAG_CHARS.match(text.strip()):
            has_digit = any(ch.isdigit() for ch in text)
            has_sep = any(ch in "_-.[]#|~^" for ch in text)
            camel = any(a.islower() and b.isupper() for a, b in zip(text, text[1:]))
            if has_digit or has_sep or camel:
                return Classification(Category.PLAYER_NAME, 0.55, ["gamer-tag shape (suggestion)"])
        return Classification(Category.UNKNOWN, 0.2, ["no rule matched"])
