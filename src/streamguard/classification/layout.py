"""Layout signal: names in scoreboards / leaderboards.

Game scoreboards share a structure that text rules alone cannot see: a column of words,
one per row, each followed on its row by a number or a game quantity ("bile  7.64Sp",
"Moonfern  475  46.8No"). A word is reported as a probable name when

* it contains a letter and is not itself a number, quantity or duration;
* the nearest word to its right on the same row is a value, and no ordinary word sits just
  before it (so words inside sentences such as "Play for 30 minutes" are not taken);
* at least ``min_rows`` such words are stacked in a column (left edges aligned within two
  text heights, consecutive rows at most ``row_gap`` heights apart, which tolerates the
  mild perspective of in-world boards).

This is a heuristic: a stats panel ("Kills 12", "Deaths 3" ...) is also a column of words
with values and will be flagged. Confidentiality first: such false positives are accepted.
Names made of several words lose their first words (limit). Once a column is found, it
is extended to aligned rows whose value was not read.
"""

from __future__ import annotations

import re

from streamguard.core.types import TextRegion

_VALUE = re.compile(
    r"^[+\-x×$#]?\d+(?:[.,\s ]\d+)*(?:[.,]\d*)?\s?[A-Za-z]{0,4}(?:/s)?%?$"
    r"|^(?:\d+\s?[dhms]\s?){1,4}$",
    re.IGNORECASE,
)


_DIGITLIKE = set("0123456789lIiTOoSZBdhms.,")  # OCR confusions inside short numbers/durations


def is_value(text: str) -> bool:
    t = text.strip()
    return bool(t) and any(ch.isdigit() for ch in t) and bool(_VALUE.match(t))


def scoreboard_names(words: list[TextRegion], min_rows: int = 3, row_gap: float = 2.6) -> set[str]:
    """Ids of the words that look like the name column of a scoreboard."""
    items = []
    for w in words:
        if w.text and w.rect.h > 0:
            r = w.rect
            items.append((w, r.x, r.y + r.h / 2, r.h, r.x + r.w))
    def same_row(cy, h, ocy, oh):
        return abs(ocy - cy) < 0.6 * max(h, oh)

    cands = []
    for w, x, cy, h, right in items:
        t = w.text.strip()
        if is_value(t) or not any(ch.isalpha() for ch in t) or t.startswith("#"):
            continue
        row = [(ox, oright, o) for o, ox, ocy, oh, oright in items if o is not w and same_row(cy, h, ocy, oh)]
        # The nearest word on the right must be a value (a name is followed by its score); a
        # short misread token may sit before it ("Tld 0h" for "11d 0h")...
        right_of = sorted(((ox, o) for ox, _, o in row if ox > right - 0.2 * h and ox - right < 14 * h),
                          key=lambda e: e[0])
        if not right_of:
            continue
        first = right_of[0][1].text.strip()
        misread = len(first) <= 3 and all(ch in _DIGITLIKE for ch in first)
        if not (is_value(first) or (misread and len(right_of) > 1 and is_value(right_of[1][1].text))):
            continue
        # ...and no ordinary word may sit just before it (rejects sentences "Play for 30 minutes").
        left_of = [o for ox, oright, o in row if oright <= x + 0.2 * h and x - oright < 1.5 * h]
        if any(any(ch.isalpha() for ch in o.text) and not is_value(o.text) and not o.text.startswith("#")
               for o in left_of):
            continue
        cands.append((w, x, cy, h))
    # Link candidates of adjacent rows of the same column; keep columns of >= min_rows words.
    n = len(cands)
    parent = list(range(n))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(n):
        _, xi, yi, hi = cands[i]
        for j in range(i + 1, n):
            _, xj, yj, hj = cands[j]
            h = max(hi, hj)
            dy = abs(yi - yj)
            if 0.6 * h < dy <= row_gap * h and abs(xi - xj) <= 2.0 * h:
                parent[find(i)] = find(j)
    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(find(i), []).append(i)
    out: set[str] = set()
    columns = []
    for members in groups.values():
        if len(members) >= min_rows:
            out.update(cands[i][0].id for i in members)
            columns.append([cands[i][1:] for i in members])
    # Rows whose next word is an ordinary word (a header "People  Height  Energy") never grow.
    blocked = set()
    for w, x, cy, h, right in items:
        nxt = [o for o, ox, ocy, oh, _ in items
               if o is not w and same_row(cy, h, ocy, oh) and ox > right - 0.2 * h and ox - right < 14 * h]
        if nxt:
            o = min(nxt, key=lambda o: o.rect.x)
            if len(o.text.strip()) > 3 and not is_value(o.text) and any(ch.isalpha() for ch in o.text):
                blocked.add(w.id)
    # Grow each column to aligned rows whose value was not read: a word with a letter, left edge
    # aligned with a member of an adjacent row, not a value, not an all-caps header.
    for col in columns:
        grown = True
        while grown:
            grown = False
            for w, x, cy, h, _ in items:
                if w.id in out:
                    continue
                t = w.text.strip()
                if (is_value(t) or sum(ch.isalpha() for ch in t) < 3 or t.startswith("#")
                        or (t.isupper() and len(t) > 2) or w.id in blocked):
                    continue
                for mx, my, mh in col:
                    hh = max(h, mh)
                    if 0.6 * hh < abs(cy - my) <= row_gap * hh and abs(x - mx) <= 1.5 * hh and 0.6 < h / mh < 1.6:
                        out.add(w.id)
                        col.append((x, cy, h))
                        grown = True
                        break
    return out
