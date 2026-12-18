"""Conservative table completion and contextual public UI evidence."""
import re
from collections import Counter, OrderedDict

import cv2
import numpy as np

from streamguard.core.geometry import Rect


def presence_badge(frame, r):
    """Status dot beside a compact line. A hint for masking/aliasing only."""
    if not (12 <= r.h <= 48 and 2.3*r.h <= r.w <= 10*r.h):
        return False
    roi = frame.image[r.y:r.y2, r.x:r.x+r.h]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (30, 145, 145), (88, 255, 255))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        if (.28*r.h <= h <= .7*r.h and .7*h <= w <= 1.3*h
                and abs(y+h/2-r.h/2) < .2*r.h and cv2.contourArea(c) > .5*w*h
                and x+w < r.h and np.max(roi[:, x+w:]) > 120):
            return True
    return False


def missing_cells(boxes, size):
    """Cover missing short names in a regular column with populated adjacent cells."""
    out = set()
    for b in boxes:
        if not 7 <= b.h <= 48 or b.w < b.h:
            continue
        column = [r for r in boxes if abs(r.x-b.x) <= b.h*.45 and .65*b.h <= r.h <= 1.5*b.h]
        if len(column) < 3 or b != min(column, key=lambda r: r.y):
            continue
        column.sort(key=lambda r: r.y)
        gaps = [v.y-u.y for u, v in zip(column, column[1:]) if 1.4*b.h <= v.y-u.y <= 4*b.h]
        if len(gaps) < 2:
            continue
        step = sorted(gaps)[len(gaps)//2]
        if sum(abs(g-step) <= 3 for g in gaps) < 2:
            continue
        width = max(r.w for r in column)
        for r in column:
            for y in (r.y-step, r.y+step):
                if any(abs(q.y-y) < b.h*.65 for q in column):
                    continue
                peers = [q for q in boxes if abs(q.y-y) < b.h*.6 and
                         b.x+width <= q.x <= b.x+16*b.h and .55*b.h <= q.h <= 1.6*b.h]
                if not peers:
                    continue
                if not any(sum(abs(q.x-p.x) <= b.h and abs(q.y-c.y) < b.h*.6
                               for q in boxes for c in column[:4]) >= 2 for p in peers):
                    continue
                cell = Rect(b.x, y, width, b.h).clip(*size)
                if not cell.is_empty:
                    out.add(cell)
    return tuple(sorted(out, key=lambda r: (r.y, r.x)))


_ACTIONS = frozenset("shop teleport inventory settings options titles crystals rewards quests play exit close back".split())
_NOTICE = re.compile(r"(?:accès anticipé[. ]+ne reflète pas la qualité finale du jeu|early access[. ]+not representative of final quality)\.?")
_COMMAND = re.compile(r"(?:mute all|join or invite|return to menu|resume game|leave game|quit game|audio settings|paramètres audio|revenir au menu)")
_STAT = re.compile(r"(?:height|distance|speed|altitude|time|hauteur|vitesse)\s*:\s*\d{1,5}(?:[.,]\d+)?\s*(?:m|km|km/h|s|ms)")


def legal_notice(frame, box, raw):
    return (box.y < frame.size[1]*.1 and box.w >= 8*box.h and
            bool(_NOTICE.fullmatch(" ".join(raw.casefold().split()))))


def toolbar(text):
    return text.replace("auto.walk", "auto walk").replace("auto walk", "autowalk").split()


class PublicEvidence:
    def __init__(self):
        self.memory = OrderedDict()

    def check(self, frame, reads):
        # Every release needs a fresh read and a separate earlier observation.
        valid = {}
        for i, (box, raw, score) in reads.items():
            text = " ".join(raw.casefold().split())
            if not score >= .96:
                continue
            if legal_notice(frame, box, text) or _COMMAND.fullmatch(text) or _STAT.fullmatch(text):
                valid[i] = (box, text)
            elif box.y > frame.size[1]*.80 and box.h >= 20:
                # A toolbar needs multiple distinct commands on separate neighbours.
                allowed = _ACTIONS | {"autowalk"}
                words = toolbar(text)
                if not words or not set(words) <= allowed or (len(words) == 1 and score < .99):
                    continue
                peers = set()
                for r, s, conf in reads.values():
                    parts = toolbar(s.casefold().strip())
                    if (r != box and conf >= .96 and abs(r.y-box.y) <= box.h*.35 and
                            .75*box.h <= r.h <= 1.3*box.h and
                            min(abs(r.x-box.x2), abs(box.x-r.x2)) <= box.h*5 and
                            parts and set(parts) <= allowed):
                        peers.update(parts)
                if peers and len(peers | set(words)) >= 3:
                    valid[i] = (box, text)
        confirmed = set()
        for i, (box, text) in valid.items():
            prior = self.memory.get(text)
            if prior:
                stamp, old = prior
                if (0 < frame.pts_ms-stamp <= 500 and
                        old.intersection(box).area >= .80*max(old.area, box.area)):
                    confirmed.add(i)
            if not prior or frame.pts_ms > prior[0]:
                self.memory[text] = frame.pts_ms, box
                self.memory.move_to_end(text)
            if len(self.memory) > 64:
                self.memory.popitem(last=False)
        return confirmed


_WORDY = re.compile(r"[^\W\d_](?:[^\W\d_]|['’ .&-]){1,23}")
_NAME_MARKS = re.compile(r"[\d_#@\[\]|~^]|[a-z][A-Z]")


class GroupEvidence:
    """Graphic groups instead of isolated words (v0.8.4, D077, experimental).

    A horizontal row of >= 3 separately detected labels (a toolbar, tab bar or button
    row) is public when every member, independently of any word list:
    - was read >= ``reads`` times with the same text at the same place and unchanged
      glyphs, over >= ``span_ms`` (evidence may come from different recognition jobs);
    - is word-shaped (letters only, <= 3 words, no digit, separator or camelCase);
    - shares the row's top line (+-35 % of h), height (0.6-1.6x) and ink colour, with
      gaps of at most 8 heights between neighbours;
    and the row holds >= 3 distinct texts. Vertical lists (scoreboards, player lists)
    are never groups. A row of plain-word player names that never changes would pass:
    the documented residual risk. Only digests and grey templates are kept (no text).
    """

    def __init__(self, reads=2, span_ms=1500, ttl_ms=6000, capacity=256):
        self.reads, self.span_ms, self.ttl_ms, self.capacity = reads, span_ms, ttl_ms, capacity
        self.members = OrderedDict()  # rect -> [first, last, n, digest, template, colour]
        self.counts = Counter()

    def clear(self):
        self.members.clear()

    @staticmethod
    def _digest(text):
        import hashlib
        return hashlib.blake2b(" ".join(text.casefold().split()).encode(), digest_size=12).digest()

    @staticmethod
    def eligible(text):
        t = " ".join(text.split())
        return (len(t.split()) <= 3 and bool(_WORDY.fullmatch(t)) and not _NAME_MARKS.search(t))

    def _find(self, r):
        best, score = None, .7
        for k in self.members:
            inter = k.intersection(r).area
            iou = inter / float(k.area + r.area - inter) if inter else 0.
            if iou >= score:
                best, score = k, iou
        return best

    def observe(self, frame, reads):
        """reads: {index: (box, text, score)} of eligible fresh reads. Returns indices of
        members of a confirmed row (only fresh reads can be confirmed)."""
        from streamguard.live.ui_memory import ink_stable
        pts = frame.pts_ms
        gray = cv2.cvtColor(frame.image, cv2.COLOR_BGR2GRAY)
        for k in [k for k, v in self.members.items() if pts - v[1] > self.ttl_ms]:
            del self.members[k]
        fresh = {}
        for i, (box, text, score) in reads.items():
            if score < .96:
                self.counts["low_score"] += 1
                continue
            if not self.eligible(text):
                self.counts["not_wordy"] += 1
                continue
            d = self._digest(text)
            crop = gray[box.to_slices()]
            ink = crop >= max(65, int(crop.max()) * .7) if crop.size else None
            if ink is None or ink.sum() < 8:
                self.counts["no_ink"] += 1
                continue
            colour = np.median(frame.image[box.to_slices()][ink], axis=0)
            k = self._find(box)
            m = self.members.get(k) if k is not None else None
            self.counts["observed"] += 1
            if m is not None and m[3] == d and m[1] == pts:
                pass  # same job, already counted
            elif (m is not None and m[3] == d and ink_stable(m[4], gray[k.to_slices()])
                  and 0 < pts - m[1] <= self.ttl_ms):
                m[1], m[2], m[5] = pts, m[2] + 1, colour
                self.members.move_to_end(k)
            else:
                if m is None:
                    self.counts["new"] += 1
                elif m[3] != d:
                    self.counts["reset_text"] += 1
                elif not 0 < pts - m[1] <= self.ttl_ms:
                    self.counts["reset_age"] += 1
                else:
                    self.counts["reset_ink"] += 1
                if k is not None:
                    del self.members[k]
                self.members[box] = [pts, pts, 1, d, crop.copy(), colour]
                k = box
            fresh[i] = k
        while len(self.members) > self.capacity:
            self.members.popitem(last=False)
        # Members currently supported: enough reads over time and glyphs unchanged now.
        ready = {}
        for k, m in self.members.items():
            if m[2] >= self.reads and m[1] - m[0] >= self.span_ms and ink_stable(m[4], gray[k.to_slices()]):
                ready[k] = m
        confirmed = set()
        self.counts["ready"] += len(ready)
        for i, k in fresh.items():
            if k not in ready:
                self.counts["fresh_not_ready"] += 1
                continue
            # Descenders change a label's box height and bottom: compare the top line
            # and the height loosely, plus the ink colour.
            row = [q for q in ready if .6*k.h <= q.h <= 1.6*k.h and abs(q.y - k.y) <= .35*max(k.h, q.h)
                   and np.all(np.abs(ready[q][5] - ready[k][5]) <= 48)]
            row.sort(key=lambda q: q.x)
            # Keep the contiguous run (gaps <= 8 heights) that contains k.
            run, cur = [], []
            unit = float(np.median([q.h for q in row])) if row else k.h
            for q in row:
                if cur and q.x - cur[-1].x2 > 8*unit:
                    run.append(cur)
                    cur = []
                cur.append(q)
            run.append(cur)
            group = next((g for g in run if k in g), [])
            if len(group) >= 3 and len({ready[q][3] for q in group}) >= 3:
                confirmed.add(i)
            else:
                self.counts[f"row_{len(row)}_group_{len(group)}"] += 1
        return confirmed
