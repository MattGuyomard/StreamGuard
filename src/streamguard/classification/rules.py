"""Rule-based semantic suggestions for OCR text.

This is a first, explainable layer: it *suggests* categories from the text content and
user rules. It does not understand arbitrary game interfaces. Scores below
``AUTO_PROTECT_SCORE`` are suggestions that need user confirmation in the MVP.
Future signals (position, neighbours, profiles, temporal consistency) plug in here.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable

from streamguard.anonymize.aliases import normalize_name, same_player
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
# Game quantities ("46.8No", "9.35T", "11.38M", "+30.57B/s") and grouped numbers ("307,167").
_QUANTITY = re.compile(r"^[+\-x×$]?\d+(?:[.,]\d*)?\s?[A-Za-z]{0,4}(?:/s)?%?$")
_DURATION = re.compile(r"^(?:\d+\s?[dhms]\s?){1,4}$", re.IGNORECASE)
_GROUPED_NUMBER = re.compile(r"^\d{1,3}(?:[ ,.\u202f]\d{3})+$")
_HANDLE = re.compile(r"^@[\w.\-]{2,}(?:\.\.\.|…)?$", re.UNICODE)  # @username (Roblox, Twitch, X...)
_TRUNCATED = re.compile(r"(?:\.{2,}|…)$")
_TAG_CHARS = re.compile(r"^[\w.\-\[\]#|~^]{3,24}$", re.UNICODE)

_COMMON_WORDS = {
    w.casefold()
    for w in (
        "killed", "kill", "kills", "health", "hp", "ammo", "inventory", "map", "score", "team",
        "level", "lvl", "round", "win", "loss", "victory", "defeat", "online", "offline", "you",
        "and", "the", "with", "by", "a", "to", "of", "press", "menu", "settings", "options",
        "play", "quit", "back", "ready", "players", "player", "joueur", "joueurs", "tué", "par",
        "eliminated", "headshot", "revived", "knocked", "squad", "party", "chat", "all", "global",
        # frequent UI / sentence words (never learned as names)
        "use", "for", "or", "on", "in", "at", "is", "it", "my", "me", "your", "yours", "not",
        "new", "get", "buy", "shop", "join", "invite", "claim", "claimed", "free", "rewards",
        "reward", "like", "game", "group", "auto", "walk", "speed", "energy", "people", "server",
        "friends", "help", "report", "music", "gallery", "edit", "leave", "close", "open", "mute",
        "rank", "top", "best", "most", "time", "played", "total", "points", "coins", "gems",
        "et", "le", "la", "les", "de", "des", "du", "un", "une", "pour", "avec", "sur", "dans",
    )
}


def close_text(a: str, b: str, threshold: float = 0.8) -> bool:
    if abs(len(a) - len(b)) > max(2, len(b) // 4):
        return False
    m = difflib.SequenceMatcher(None, a, b)
    return m.real_quick_ratio() >= threshold and m.quick_ratio() >= threshold and m.ratio() >= threshold


class RuleBasedClassifier:
    def __init__(self, known_names: Iterable[str] = (), ignore_words: Iterable[str] = (),
                 learn_confirmations: int = 2):
        self._known = {normalize_name(n) for n in known_names if n and n.strip()}
        self._ignore = {normalize_name(w) for w in ignore_words}
        self._pending: dict[str, int] = {}
        self.learn_confirmations = learn_confirmations

    @staticmethod
    def learnable(name: str) -> bool:
        """A structural detection is protected where it is; it is *learned* (recognised by its
        text elsewhere) only if it looks like a name and not like UI text or an OCR fragment."""
        t = name.strip()
        norm = normalize_name(t)
        if len(norm) < 4 or norm in _COMMON_WORDS:
            return False
        if t.isupper() and len(t) <= 5:  # "YOU", "TOP"
            return False
        if not any(ch.isalpha() for ch in t):
            return False
        return True

    @staticmethod
    def _tag_shaped(name: str) -> bool:
        return (any(ch.isdigit() for ch in name) or any(ch in "_-.[]#|~^" for ch in name)
                or any(a.islower() and b.isupper() for a, b in zip(name, name[1:])))

    def learn(self, name: str) -> bool:
        """Remember (in memory only) a name found by another signal, e.g. a scoreboard column,
        so later frames recognise it by its text even where the layout is not readable.
        Temporal consensus: a plain word must be seen structurally ``learn_confirmations``
        times before it is learned (one layout false positive must not spread to every
        occurrence of an ordinary word); gamer-tag shapes are learned at once. Fragments of an
        already known name (truncated at the image edge) are not learned separately."""
        if len(self._known) >= 4096 or len(self._pending) >= 8192:
            raise RuntimeError("identity budget exhausted")
        if not self.learnable(name):
            return False
        norm = normalize_name(name)
        if norm in self._known or norm in self._ignore:
            return False
        if any(k.startswith(norm) or k.endswith(norm) for k in self._known if len(k) > len(norm)):
            return False
        if not self._tag_shaped(name.strip()):
            n = self._pending.get(norm, 0) + 1
            self._pending[norm] = n
            if n < self.learn_confirmations:
                return False
        self._known.add(norm)
        return True

    @property
    def known_count(self) -> int:
        return len(self._known)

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
        stripped = text.strip()
        if _HANDLE.match(stripped):
            return Classification(Category.PLAYER_NAME, 0.95, ["@handle"])
        if self._known:
            head = _TRUNCATED.sub("", norm)
            if head != norm and len(head) >= 4 and any(k.startswith(head) for k in self._known):
                return Classification(Category.PLAYER_NAME, 0.93, ["truncated known name"])
            if len(norm) >= 5 and any(len(k) >= 5 and close_text(norm, k) for k in self._known):
                return Classification(Category.PLAYER_NAME, 0.93, ["close to a known name (OCR variant)"])
            if len(norm) >= 5 and norm not in _COMMON_WORDS and any(
                    len(k) >= 5 and same_player(norm, k) for k in self._known):
                # partial reading (cut, blurred) or OCR confusion of a known name
                return Classification(Category.PLAYER_NAME, 0.92, ["OCR fragment/variant of a known name"])
        if _GROUPED_NUMBER.match(stripped) or _QUANTITY.match(stripped) or _DURATION.match(stripped):
            return Classification(Category.NON_SENSITIVE, 0.7, ["number or game quantity"])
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
