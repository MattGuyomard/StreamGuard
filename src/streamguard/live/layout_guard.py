"""Conservative table completion and contextual public UI evidence."""
import re
from collections import OrderedDict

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
