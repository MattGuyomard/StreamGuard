"""Session-local replacement text.

Identities are keyed by an HMAC of the normalised name under a random per-session key,
so the manager never stores names in clear text, and aliases cannot be recomputed from a
name without that key (which is never written to disk). Generated aliases are random
choices, not a function of the name.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import unicodedata
from enum import Enum

_ADJECTIVES = (
    "Amber", "Brisk", "Cobalt", "Dusky", "Ember", "Frost", "Gale", "Hollow", "Iron", "Jade",
    "Kindle", "Lunar", "Misty", "Nova", "Onyx", "Pale", "Quiet", "Rust", "Silent", "Tidal",
)
_NOUNS = (
    "Falcon", "Badger", "Comet", "Drifter", "Echo", "Fern", "Golem", "Heron", "Ibex", "Jackal",
    "Kestrel", "Lynx", "Moth", "Newt", "Otter", "Pike", "Quartz", "Raven", "Sparrow", "Tern",
)


class ReplacementMode(str, Enum):
    PLACEHOLDER = "placeholder"  # "<Joueur>"
    NUMBERED = "numbered"  # "Joueur 01"
    ANONYMOUS = "anonymous"  # "Anonyme"
    CUSTOM = "custom"  # user text
    GENERATED = "generated"  # locally generated alias, e.g. "Cobalt Heron"
    MASK = "mask"  # opaque block, no text


def normalize_name(name: str) -> str:
    return unicodedata.normalize("NFKC", name).strip().casefold()


class AliasManager:
    def __init__(self, placeholder: str = "<Joueur>", numbered_prefix: str = "Joueur",
                 anonymous: str = "Anonyme"):
        self.placeholder = placeholder
        self.numbered_prefix = numbered_prefix
        self.anonymous = anonymous
        self.reset()

    def reset(self) -> None:
        self._key = secrets.token_bytes(32)
        self._numbers: dict[str, int] = {}
        self._generated: dict[str, str] = {}
        self._used_generated: set[str] = set()
        self._next = 1

    def _identity(self, name: str) -> str:
        return hmac.new(self._key, normalize_name(name).encode("utf-8"), hashlib.sha256).hexdigest()

    def _number(self, name: str | None) -> int:
        if name is None or not name.strip():
            n = self._next
            self._next += 1
            return n
        ident = self._identity(name)
        if ident not in self._numbers:
            self._numbers[ident] = self._next
            self._next += 1
        return self._numbers[ident]

    def _generate(self, name: str | None) -> str:
        ident = self._identity(name) if name and name.strip() else secrets.token_hex(8)
        if ident in self._generated:
            return self._generated[ident]
        for _ in range(64):
            alias = f"{secrets.choice(_ADJECTIVES)}{secrets.choice(_NOUNS)}"
            if alias not in self._used_generated:
                break
        else:
            alias = f"{alias}{secrets.randbelow(100):02d}"
        self._used_generated.add(alias)
        self._generated[ident] = alias
        return alias

    def alias_for(self, original: str | None, mode: ReplacementMode, custom: str | None = None) -> str | None:
        if mode is ReplacementMode.PLACEHOLDER:
            return self.placeholder
        if mode is ReplacementMode.ANONYMOUS:
            return self.anonymous
        if mode is ReplacementMode.CUSTOM:
            return custom if custom else self.placeholder
        if mode is ReplacementMode.NUMBERED:
            return f"{self.numbered_prefix} {self._number(original):02d}"
        if mode is ReplacementMode.GENERATED:
            return self._generate(original)
        if mode is ReplacementMode.MASK:
            return None
        raise ValueError(f"unsupported mode {mode}")
