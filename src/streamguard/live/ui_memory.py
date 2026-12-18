"""Persistent classification of confirmed public interface text (v0.8.3).

Only regions that the existing strict rules confirmed as public interface
(``CONFIRMED_UI``: commands, toolbars, labelled statistics, legal notices, each needing
two consistent reads) are remembered. A memory hit lets the next analyses keep the
region public without spending a recognition slot, as long as:

- the same geometry is detected again (same size, at most 2 px away);
- the glyphs are unchanged (``ink_stable``): >= 98 % of the read ink within 30 grey
  levels and almost no new ink (v0.8.4; a changed digit or an added word invalidates it),
  while the background behind the text may move;
- the last OCR confirmation is recent (``ttl_ms``); a visual match never refreshes it;
- no scene cut happened (the caller clears the memory).

A later read that disagrees (other text, other category) removes the entry. Static
text is never assumed public: nothing enters the memory without a confirming read.
Text is kept only as a short digest, in RAM.
"""
from __future__ import annotations

import hashlib
import threading
import re
from collections import OrderedDict

import cv2
import numpy as np

from streamguard.core.geometry import Rect


def ink_stable(template: np.ndarray, current: np.ndarray) -> bool:
    """Same glyphs at the same place; the background behind HUD text may move.

    v0.8.4 (D078), stricter than 0.8.3 after targeted tests showed that a mean difference
    let one changed digit or an appended short word pass:
    - ink is defined from the template only (>= 70 % of its maximum, >= 65 grey levels);
    - >= 98 % of the template's ink pixels stay within 30 grey levels (less for faint
      text: half the ink/background contrast, at least 6);
    - new ink (same threshold) outside the template's ink grown by one pixel is at most
      2 % of the template's ink.
    Faint text (< 8 ink pixels at that threshold) is never considered stable."""
    if template.shape != current.shape:
        return False
    level = max(65, int(.70 * int(template.max())))
    a = cv2.compare(template, level, cv2.CMP_GE)
    na = cv2.countNonZero(a)
    if na < 8:
        return False
    # Low-contrast text: the allowed change shrinks with the ink/background contrast.
    bg = float(np.median(template[a == 0])) if na < template.size else 0.
    contrast = cv2.mean(template, mask=a)[0] - bg
    limit = max(6, min(30, int(contrast / 2)))
    far = cv2.bitwise_and(cv2.compare(cv2.absdiff(template, current), limit, cv2.CMP_GT), a)
    if cv2.countNonZero(far) > .02 * na:
        return False
    b = cv2.compare(current, level, cv2.CMP_GE)
    extra = cv2.countNonZero(cv2.bitwise_and(b, cv2.bitwise_not(cv2.dilate(a, np.ones((3, 3), np.uint8)))))
    return extra <= .02 * na


def _near(k: Rect, r: Rect, px: int = 3) -> bool:
    return abs(k.x - r.x) <= px and abs(k.y - r.y) <= px and abs(k.x2 - r.x2) <= px and abs(k.y2 - r.y2) <= px


def _digest(text: str) -> bytes:
    return hashlib.blake2b(" ".join(text.casefold().split()).encode(), digest_size=12).digest()


class UiMemory:
    def __init__(self, ttl_ms: float = 4000, capacity: int = 128):
        self.ttl_ms, self.capacity = ttl_ms, capacity
        self._items: OrderedDict[Rect, tuple[float, bytes, np.ndarray]] = OrderedDict()
        self._lock = threading.RLock()  # read by the analysis thread, written by recognition

    def clear(self) -> None:
        with self._lock:
            self._items.clear()

    def __len__(self) -> int:
        return len(self._items)

    @staticmethod
    def _gray(image: np.ndarray, r: Rect) -> np.ndarray:
        crop = image[r.to_slices()]
        return cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop

    def store(self, image: np.ndarray, pts_ms: float, r: Rect, text: str) -> None:
        with self._lock:
            self._store(image, pts_ms, r, text)

    def _store(self, image, pts_ms, r, text):
        self._items[r] = (pts_ms, _digest(text), self._gray(image, r).copy())
        self._items.move_to_end(r)
        while len(self._items) > self.capacity:
            self._items.popitem(last=False)

    def _find(self, r: Rect):
        if r in self._items:
            return r
        for k in self._items:
            if _near(k, r):
                return k
        return None

    def valid(self, image: np.ndarray, pts_ms: float, r: Rect) -> bool:
        with self._lock:
            return self._valid(image, pts_ms, r)

    def _valid(self, image, pts_ms, r):
        k = self._find(r)
        if k is None:
            return False
        stamp, _, template = self._items[k]
        if not 0 <= pts_ms - stamp <= self.ttl_ms:
            del self._items[k]
            return False
        if not ink_stable(template, self._gray(image, k)):
            del self._items[k]  # the element changed: never restore the old classification
            return False
        return True

    def agrees(self, r: Rect, text: str) -> bool:
        with self._lock:
            k = self._find(r)
            return k is not None and self._items[k][1] == _digest(text)

    def forget(self, r: Rect) -> None:
        with self._lock:
            k = self._find(r)
            if k is not None:
                del self._items[k]


_TAGGY = re.compile(r"[\d_#@\[\]|~^]|[a-z][A-Z]")
# Event and chat verbs: such lines usually carry a player name (kill feed, joins, chat).
_EVENT = re.compile(r"(?i)\b(joined|left|killed|eliminated|knocked|revived|defeated|destroyed|says|said|"
                    r"whispers|wins|won|died|rejoint|quitt[ée]|tu[ée]|[ée]limin[ée]|a gagn[ée])\b")


def instruction_like(text: str) -> bool:
    """A multi-word sentence without any name-shaped token (objectives, hints, notices).

    Refused: fewer than 4 words, fewer than 2 alphabetic words of 3+ letters, any
    gamer-tag shaped token (digits, separators, camelCase, @), a chat prefix
    (``word:`` first token) or an event/chat verb (kill feeds, joins). A plain-word
    display name inside a static sentence remains a documented risk (D069), mitigated
    by the temporal consensus."""
    words = text.split()
    if len(words) < 4 or sum(w.isalpha() and len(w) >= 3 for w in words) < 2:
        return False
    if words[0].endswith(":") or any(_TAGGY.search(w) for w in words) or _EVENT.search(text):
        return False
    return True


class Consensus:
    """Temporal consensus: the same instruction-like text, read with high confidence at
    the same place over several analyses spanning at least ``span_ms``, with unchanged
    pixels. Only then can it become public interface (and enter ``UiMemory``)."""

    def __init__(self, reads: int = 3, span_ms: float = 1500, window_ms: float = 4000, capacity: int = 128):
        self.reads, self.span_ms, self.window_ms, self.capacity = reads, span_ms, window_ms, capacity
        self._items: OrderedDict[Rect, list] = OrderedDict()

    def clear(self) -> None:
        self._items.clear()

    def observe(self, image: np.ndarray, pts_ms: float, r: Rect, text: str) -> bool:
        key = next((k for k in self._items if _near(k, r)), r)
        item = self._items.get(key)
        digest = _digest(text)
        if (item is None or item[1] != digest or pts_ms - item[0] > self.window_ms
                or not ink_stable(item[3], UiMemory._gray(image, key))):
            self._items.pop(key, None)
            self._items[r] = [pts_ms, digest, 1, UiMemory._gray(image, r).copy(), pts_ms]
            while len(self._items) > self.capacity:
                self._items.popitem(last=False)
            return False
        if pts_ms > item[4]:
            item[2] += 1
            item[4] = pts_ms
        self._items.move_to_end(key)
        return item[2] >= self.reads and item[4] - item[0] >= self.span_ms

    def forget(self, r: Rect) -> None:
        for k in [k for k in self._items if abs(k.x - r.x) <= 2 and abs(k.y - r.y) <= 2]:
            del self._items[k]
