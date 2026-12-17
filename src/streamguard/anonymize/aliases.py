"""Session-local replacement text.

Identities are keyed by an HMAC of the normalised name under a random per-session key,
so aliases cannot be recomputed from a name without that key (which is never written to
disk). Generated aliases are random choices, not a function of the name.

Entity resolution (video): the OCR reads one name several ways ("Wolfy23652" /
"Wolty23652", "nlcwrld" / "nicwrld", a fragment cut at the image edge). With
``resolve_variants`` the manager keeps, in memory only, an OCR-confusion "skeleton" of each
identity and maps a new reading to an existing identity when the skeletons match or are
very close with the same digits, so one player keeps one alias. Different digits never
merge ("Player1" / "Player2").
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


_CONFUSABLE = str.maketrans({"l": "i", "1": "i", "|": "i", "!": "i", "j": "i", "t": "f",
                             "0": "o", "5": "s", "$": "s", "c": "e", "u": "v", "y": "v"})
_DIGIT_LIKE = str.maketrans({"o": "0", "i": "1", "s": "5"})


def skeleton(name: str) -> str:
    """OCR-confusion-insensitive form: letters that OCR swaps map to one symbol."""
    n = normalize_name(name).replace("rn", "m").replace("vv", "w")
    n = "".join(ch for ch in n if ch.isalnum() or ch in "_")
    return n.translate(_CONFUSABLE)


def _digits(name: str) -> str:
    return "".join(ch for ch in normalize_name(name) if ch.isdigit())


def same_player(a: str, b: str) -> bool:
    """True when two readings are probably the same name (OCR variants or an edge fragment)."""
    from difflib import SequenceMatcher

    sa, sb = skeleton(a), skeleton(b)
    if not sa or not sb:
        return False
    da, db = _digits(a), _digits(b)
    if sa == sb:
        return True
    short, long_ = sorted((sa, sb), key=len)
    ds, dl = (da, db) if len(sa) <= len(sb) else (db, da)
    if len(short) >= 4 and len(short) >= 0.5 * len(long_):
        # fragment (cut at an edge, partial OCR): its digits must be a prefix/suffix too
        if long_.startswith(short) and dl.startswith(ds):
            extra = long_[len(short):]
            return not extra.isdigit() or bool(ds)  # "Player" vs "Player2": different players
        if long_.endswith(short) and dl.endswith(ds):
            return True
    if da and db and da != db:
        # digits differ: only OCR letter/digit swaps can explain it ("S4rc4stic" / "54rc4stic")
        return False
    if len(short) >= 5 and abs(len(sa) - len(sb)) <= 2:
        return SequenceMatcher(None, sa, sb).ratio() >= 0.8
    return False


class AliasManager:
    def __init__(self, placeholder: str = "<Joueur>", numbered_prefix: str = "Joueur",
                 anonymous: str = "Anonyme", resolve_variants: bool = True):
        self.resolve_variants = resolve_variants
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
        self._canon: list[str] = []  # memory only: one representative reading per identity
        self._resolved: dict[str, str] = {}

    def canonical(self, name: str) -> str:
        """Representative reading of the identity ``name`` belongs to."""
        norm = normalize_name(name)
        if not self.resolve_variants:
            return norm
        if norm in self._resolved:
            return self._resolved[norm]
        if len(self._resolved) >= 8192:
            raise RuntimeError("alias budget exhausted")
        for c in self._canon:
            if same_player(norm, c):
                self._resolved[norm] = c
                return c
        self._canon.append(norm)
        self._resolved[norm] = norm
        return norm

    def link(self, name: str, same_as: str) -> None:
        """Declare two readings to be one player (e.g. the display name and the @id of one
        player card), so both get the same alias number. Memory only."""
        if not self.resolve_variants:
            return
        target = self.canonical(same_as)
        src = self.canonical(name)
        if src == target:
            return
        for k, v in list(self._resolved.items()):
            if v == src:
                self._resolved[k] = target
        if src in self._canon:
            self._canon.remove(src)

    def _identity(self, name: str) -> str:
        return hmac.new(self._key, self.canonical(name).encode("utf-8"), hashlib.sha256).hexdigest()

    def _number(self, name: str | None) -> int:
        if name is None or not name.strip():
            n = self._next
            self._next += 1
            return n
        ident = self._identity(name)
        if ident not in self._numbers:
            if len(self._numbers) >= 8192:
                raise RuntimeError("alias budget exhausted")
            self._numbers[ident] = self._next
            self._next += 1
        return self._numbers[ident]

    def _generate(self, name: str | None) -> str:
        ident = self._identity(name) if name and name.strip() else secrets.token_hex(8)
        if len(self._generated) >= 8192:
            raise RuntimeError("alias budget exhausted")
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
        alias = self._alias_for(original, mode, custom)
        if alias and original and original.strip().startswith("@"):
            # keep the field's form: an @id stays an @id ("@Joueur12", "@Joueur")
            return "@" + alias.strip("<>").replace(" ", "")
        return alias

    def _alias_for(self, original: str | None, mode: ReplacementMode, custom: str | None = None) -> str | None:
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
