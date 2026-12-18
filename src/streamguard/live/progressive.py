"""One producer of full-frame masks and one independent consumer of located lines."""
from __future__ import annotations

from collections import OrderedDict, Counter
from dataclasses import replace
import time
import re
import hashlib

import cv2
import numpy as np

from streamguard.anonymize.aliases import ReplacementMode
from streamguard.classification.layout import scoreboard_names
from streamguard.classification.rules import Category
from streamguard.core.errors import OcrUnavailableError
from streamguard.core.types import TextRegion
from streamguard.live.layout_guard import GroupEvidence, PublicEvidence, legal_notice, missing_cells, presence_badge
from streamguard.live.coverage import Analysis, RegionState as R
from streamguard.live.ui_memory import Consensus, UiMemory, instruction_like
from streamguard.ocr.presence import PresenceDetector, stroke_proposals
from streamguard.render.text_renderer import RenderError
from streamguard.video.tracker import TemplateTracker, Track, to_gray


class RegionSchedule:
    """Persistent per-region read bookkeeping across analyses (v0.8.4).

    Detector boxes jitter, so regions are associated by overlap. Only timing is kept:
    no text, no classification is ever reused from here (UiMemory does that, with its
    own pixel checks). Bounded; regions unseen for ``ttl_ms`` are dropped."""

    def __init__(self, capacity=512, ttl_ms=2000):
        self.capacity, self.ttl_ms = capacity, ttl_ms
        self.rects = np.zeros((0, 4), np.int32)
        self.meta = np.zeros((0, 4), np.float64)  # first_seen, last_seen, last_read (nan), reads

    def match(self, boxes, pts):
        """Index of the persistent slot of every box (created when new)."""
        keep = self.meta[:, 1] >= pts - self.ttl_ms if len(self.meta) else np.zeros(0, bool)
        self.rects, self.meta = self.rects[keep], self.meta[keep]
        out = []
        b = np.array([(r.x, r.y, r.x2, r.y2) for r in boxes], np.int32).reshape(-1, 4)
        taken = set()
        for k in range(len(b)):
            j = -1
            if len(self.rects):
                ix = np.clip(np.minimum(self.rects[:, 2], b[k, 2]) - np.maximum(self.rects[:, 0], b[k, 0]), 0, None)
                iy = np.clip(np.minimum(self.rects[:, 3], b[k, 3]) - np.maximum(self.rects[:, 1], b[k, 1]), 0, None)
                inter = ix * iy
                areas = (self.rects[:, 2]-self.rects[:, 0]) * (self.rects[:, 3]-self.rects[:, 1])
                iou = inter / np.maximum(1, areas + (b[k, 2]-b[k, 0])*(b[k, 3]-b[k, 1]) - inter)
                j = int(np.argmax(iou))
                if iou[j] < .6 or j in taken:
                    j = -1
            if j < 0:
                self.rects = np.vstack([self.rects, b[k:k+1]])
                self.meta = np.vstack([self.meta, [[pts, pts, np.nan, 0]]])
                j = len(self.rects) - 1
            else:
                self.rects[j] = b[k]
                self.meta[j, 1] = pts
            taken.add(j)
            out.append(j)
        if len(self.rects) > self.capacity:
            drop = np.argsort(self.meta[:, 1])[:len(self.rects) - self.capacity]
            mask = np.ones(len(self.rects), bool)
            mask[drop] = False
            remap = np.cumsum(mask) - 1
            out = [int(remap[j]) if mask[j] else -1 for j in out]
            self.rects, self.meta = self.rects[mask], self.meta[mask]
        return out

    def age(self, j, pts):
        """Milliseconds since the last read; never-read regions rank first."""
        if j < 0:
            return 1e9
        last = self.meta[j, 2]
        return 1e6 + pts - self.meta[j, 0] if np.isnan(last) else pts - last

    def read(self, j, pts):
        if j >= 0:
            self.meta[j, 2] = pts
            self.meta[j, 3] += 1


class ProgressiveAnalyzer:
    def __init__(self, protector, detector=None, batch=None):
        self.protector = protector
        self.pipe = protector.pipe
        self.detector = detector or PresenceDetector(self.pipe.ocr)
        self.batch = batch or {"cuda": 12, "cpu": 3}.get(self.pipe.ocr.device, 1)
        if self.batch not in (1, 3, 6, 12):
            raise ValueError("unsupported batch")
        self.counts = Counter()
        self.cap = 24 if self.batch == 12 else 18  # lines per recognition job
        self._previous = {}
        self._verified = OrderedDict()
        self._tracks = OrderedDict()
        self._tracker = TemplateTracker(min_score=.94, search_ratio=1.5)
        self._scene = None
        self._ui = OrderedDict()
        self._public = PublicEvidence()
        self._groups = GroupEvidence()
        self.ui_memory = UiMemory()
        self.consensus = Consensus()
        self._last_boxes = ()
        # v0.8.4 scheduling instrumentation (bounded). trace: optional list for offline
        # diagnosis tools; never enabled by the application, never stores text.
        self.regions = OrderedDict()   # rounded box -> [first_pts, reads, last_job, streak, best_streak]
        self.trace = None
        self._job = 0
        self.schedule = RegionSchedule()

    def __call__(self, frame):
        # Detection owns text_det. Recognition owns text_cls and text_rec.
        boxes = tuple(dict.fromkeys(self.detector.detect(frame.image, frame.size[0])))
        self.counts["detected"] += len(boxes)
        if boxes and len(boxes) <= 512:
            # Stroke candidates may add protection but cannot establish global coverage.
            cells = missing_cells(boxes, frame.size)
            self.counts["missing_cells"] += len(cells)
            boxes += cells
            extra = stroke_proposals(frame.image)
            if len(extra) > 512:
                return Analysis(frame, (), complete=False)
            padded = [b.pad(max(4, b.h // 2)) for b in boxes]
            additions = tuple(r for r in extra if not any(
                b.x <= r.x and b.y <= r.y and b.x+b.w >= r.x+r.w and b.y+b.h >= r.y+r.h
                for b in padded))
            self.counts["supplemental"] += len(additions)
            boxes += additions
        self.counts['new_or_moved'] += len(set(boxes).difference(self._last_boxes))
        self._last_boxes = boxes
        # v0.8.3: remembered public interface is released at detection time, without
        # waiting for (or depending on) a recognition slot. See UiMemory for the checks.
        states = tuple(R.CONFIRMED_UI if self.ui_memory.valid(frame.image, frame.pts_ms, b) else R.DETECTED
                       for b in boxes)
        self.counts["ui_memory_detect"] += sum(s is R.CONFIRMED_UI for s in states)
        # No usable global evidence. In particular, do not release an empty OCR result.
        return Analysis(frame, boxes, states=states, complete=bool(boxes))

    def _carry(self, entry):
        """Revalidate against original verified crops. Never refresh age from a prediction."""
        frame = entry.frame
        thumb = cv2.resize(frame.image, (48, 27), interpolation=cv2.INTER_AREA)
        if self._scene is not None and max(cv2.mean(cv2.absdiff(thumb, self._scene))) > 45:
            self._ui.clear()
            self._public.memory.clear()
            self._groups.clear()
            self.ui_memory.clear()
            self.consensus.clear()
            self._tracks.clear()
            self._previous.clear()
        self._scene = thumb
        if not self._tracks:
            return {}
        gray = to_gray(frame.image)
        carried = {}
        for r, (stamp, template, tile) in list(self._tracks.items()):
            if not 0 < frame.pts_ms-stamp < 600:
                del self._tracks[r]
                continue
            nearby = [(i, box) for i, box in enumerate(entry.rects)
                      if abs(box.x-r.x) <= 2*r.h and abs(box.y-r.y) <= 2*r.h
                      and abs(box.w-r.w) <= 2 and abs(box.h-r.h) <= 2]
            if not nearby:
                continue
            match = self._tracker.step(Track(r, template), gray)
            if match.lost:
                continue
            for i, box in nearby:
                if i in carried or abs(match.rect.x-box.x) > 2 or abs(match.rect.y-box.y) > 2:
                    continue
                if cv2.mean(cv2.absdiff(template, gray[match.rect.to_slices()]))[0] > 9:
                    continue
                # Only immutable synthetic pixels can be propagated. No background restoration.
                if box.w < r.w or box.h < r.h:
                    continue
                if box.w != r.w or box.h != r.h:
                    padded = np.full((box.h, box.w, 3), 34, np.uint8)
                    padded[:r.h, :r.w] = tile
                    padded.setflags(write=False)
                    carried[i] = padded
                else:
                    carried[i] = tile
                break
        self.counts["tracked"] += len(carried)
        return carried

    @staticmethod
    def _priority(boxes, previous):
        """Re-evaluate new and uncertain labels, with a bias for name-like table columns."""
        def rank(i):
            r = boxes[i]
            neighbours = sum(abs(s.x-r.x) < r.h and abs(s.y-r.y) < 6*r.h
                             and 0.6*r.h < s.h < 1.6*r.h for s in boxes)
            prior = previous.get(r)
            new = prior is None or prior == R.UNCERTAIN
            row = any(0 < s.x-r.x2 < 9*r.h and abs(s.y-r.y) < r.h*.55 and s.w < r.w for s in boxes)
            return (int(prior == R.READY)*5 + int(new)*2 + min(neighbours, 4) + 4*int(row and neighbours >= 3),
                    -abs(r.w/r.h-4), min(32, r.h))
        return sorted((i for i, r in enumerate(boxes) if r.w >= 1.7*r.h and 8 <= r.h <= 128
                       and r.w <= 768), key=rank, reverse=True)

    def _plate(self, frame, r, text):
        """Fully opaque backing. Cache verified synthetic pixels only, never raw crops."""
        alias = self.pipe.aliases.alias_for(text, ReplacementMode.NUMBERED)
        if not alias:
            return None
        short = "P" + alias.split()[-1].strip("@") if alias.startswith("Joueur ") else alias
        if r.w < 6*r.h:
            alias = short
        if text.casefold() in alias.casefold():
            return None
        crop = frame.image[r.to_slices()]
        local = replace(r, x=0, y=0)
        region = TextRegion.manual(local)
        # Estimate colours and typography locally. Avoid re-running the full font search.
        analysis = self.pipe.analyzer.analyze(crop, region)
        style = analysis.style
        key = (alias, r.w, r.h, tuple(v//32 for v in style.background_rgb + style.fill_rgb),
               style.bold, round(style.ink_height_px/3))
        if key in self._verified:
            self._verified.move_to_end(key)
            self.counts["tile_hits"] += 1
            return self._verified[key]
        plate = np.empty_like(crop)
        plate[:] = style.background_rgb[::-1]
        tile, info = self.pipe.renderer.render(plate, alias, analysis, local)
        if not info.fitted or np.ptp(tile) < 32:
            return None
        self.counts["verification"] += 1
        read, score = self.pipe.ocr.recognize_lines([tile])[0]
        if score < .85 or read.replace(" ", "").casefold() != alias.replace(" ", "").casefold():
            return None
        tile.setflags(write=False)
        self._verified[key] = tile
        if len(self._verified) > 64:
            self._verified.popitem(last=False)
        return tile

    def _compact(self, r, text):
        """High-contrast fallback for small, noisy crops. Verify before publication."""
        alias = self.pipe.aliases.alias_for(text, ReplacementMode.NUMBERED)
        if not alias:
            return None
        label = "P" + "".join(c for c in alias if c.isdigit())
        if len(label) < 3 or text.casefold() in label.casefold() or r.h < 10:
            return None
        key = (label, r.w, r.h)
        if key in self._verified:
            self.counts["tile_hits"] += 1
            self._verified.move_to_end(key)
            return self._verified[key]
        tile = np.full((r.h, r.w, 3), 34, np.uint8)
        width, height = cv2.getTextSize(label, 0, 1, 1)[0]
        scale = min((r.w-3)/width, (r.h-3)/height)
        if scale < .30:
            return None
        cv2.putText(tile, label, (1, r.h-2), 0, scale, (247, 247, 247), 1, cv2.LINE_AA)
        self.counts["verification"] += 1
        read, score = self.pipe.ocr.recognize_lines([tile])[0]
        if score < .85 or read != label:
            return None
        tile.setflags(write=False)
        self._verified[key] = tile
        if len(self._verified) > 64:
            self._verified.popitem(last=False)
        self.counts["compact"] += 1
        return tile

    def _confirmed_ui(self, frame, r, text, score):
        # A standalone word, number or username is never enough to release pixels.
        if score < .99 or not re.fullmatch(r"(?:score|health|ammo|fps|lap|tour|vie|munitions)[: ]+[0-9]{1,4}",
                                           text.strip(), re.IGNORECASE):
            return False
        digest = hashlib.blake2b(frame.image[r.to_slices()].tobytes(), digest_size=16).digest()
        previous = self._ui.get(r)
        self._ui[r] = frame.pts_ms, text, digest
        self._ui.move_to_end(r)
        if len(self._ui) > 128:
            self._ui.popitem(last=False)
        return bool(previous and 0 < frame.pts_ms-previous[0] <= 500 and previous[1:] == (text, digest))

    def refine(self, entry, publish):
        """Yield partial upgrades. Failure, lag or unvisited boxes leave the originals hidden."""
        boxes = entry.rects
        if not entry.complete or len(boxes) > 512:
            return
        states = list(entry.states)
        tiles, seen = [], {}
        self._job += 1
        self.counts["jobs"] += 1
        self.counts["job_boxes"] += len(boxes)
        for r in boxes:
            k = (r.x//8, r.y//8, r.w//8, r.h//8)
            if k not in self.regions:
                self.regions[k] = [entry.frame.pts_ms, 0, 0, 0, 0]
                if len(self.regions) > 2048:
                    self.regions.popitem(last=False)
        carried = self._carry(entry)
        for i, tile in carried.items():
            states[i] = R.READY
            tiles.append((boxes[i], tile))
        remembered = set()
        for i, r in enumerate(boxes):
            if i not in carried and self.ui_memory.valid(entry.frame.image, entry.frame.pts_ms, r):
                states[i] = R.CONFIRMED_UI
                remembered.add(i)
        self.counts["ui_memory"] += len(remembered)
        # Remembered public text is re-read last, only to refresh or contradict it.
        eligible_all = self._priority(boxes, self._previous)
        self.counts["job_shape_ignored"] += len(boxes) - len(eligible_all)
        slots = self.schedule.match(boxes, entry.frame.pts_ms)
        pts = entry.frame.pts_ms
        names = [i for i in eligible_all if i not in carried and i not in remembered]
        # v0.8.4: two budgets. Half of the slots follow the name/table ranking (aliases),
        # half the oldest unread regions (ageing), so ordinary interface text is not
        # starved by the detector producing far more boxes than OCR can read.
        aged = sorted(names, key=lambda i: self.schedule.age(slots[i], pts), reverse=True)
        mixed = []
        for pair in zip(names, aged):
            mixed.extend(pair)
        mixed.extend(names[len(aged):])
        # Remembered public text: re-read only when close to the memory TTL (refresh).
        stale = [i for i in eligible_all if i in remembered and self.schedule.age(slots[i], pts) > 2500]
        order = list(dict.fromkeys(mixed)) + stale
        # Reserve a few recognition slots for toolbar groups and long notices.
        # Keep new/uncertain candidates first. Never remove unvisited masks.
        h = entry.frame.size[1]
        edge = [i for i in order if boxes[i].h >= 16 and
                ((boxes[i].y < .10*h and boxes[i].w >= 8*boxes[i].h)
                 or (boxes[i].y >= .91*h and boxes[i].h >= 20))]
        public_slots = sorted(edge, key=lambda i: boxes[i].x, reverse=True)[:3]
        badges = [i for i in order if presence_badge(entry.frame, boxes[i])]
        order = list(dict.fromkeys(badges[:1]+order[:2]+public_slots+order))
        self.counts["job_eligible"] += len(order)
        self.counts["job_selected"] += min(len(order), self.cap)
        self.counts["job_over_cap"] += max(0, len(order) - self.cap)
        read_count = 0
        evidence = {}
        categories = {}
        start = time.monotonic()

        def update():
            return publish(replace(entry, states=tuple(states), tiles=tuple(tiles)))

        try:
            if (carried or remembered) and not update():
                return
            for offset in range(0, min(len(order), self.cap), self.batch):
                if offset and time.monotonic() - start > .115:
                    self.counts["job_budget_break"] += 1
                    self.counts["job_budget_unread"] += min(len(order), self.cap) - offset
                    break
                indices = order[offset:offset+self.batch]
                for i in indices:
                    # v0.8.4: remembered public text stays released while it is re-read;
                    # its UiMemory validity was checked on this very frame above.
                    if i not in remembered:
                        states[i] = R.READING
                if not update():
                    return
                crops = [entry.frame.image[boxes[i].to_slices()] for i in indices]
                t_ocr = time.monotonic()
                reads = self.pipe.ocr.recognize_lines(crops)
                ocr_ms = (time.monotonic() - t_ocr) * 1000 / max(1, len(indices))
                read_count += len(indices)
                self.counts["lines"] += len(reads)
                for i in indices:
                    self.schedule.read(slots[i], pts)
                    r = boxes[i]
                    st = self.regions.get((r.x//8, r.y//8, r.w//8, r.h//8))
                    if st is not None:
                        st[3] = st[3] + 1 if st[2] == self._job - 1 else 1
                        st[4] = max(st[4], st[3])
                        if not st[1]:
                            self.counts["first_read_age_ms"] += entry.frame.pts_ms - st[0]
                            self.counts["first_read_n"] += 1
                        st[1] += 1
                        st[2] = self._job
                for i, (text, score) in zip(indices, reads, strict=True):
                    r = boxes[i]
                    if not text or score < .9:
                        if i in remembered:
                            # v0.8.4: a weak read proves nothing either way. The memory
                            # stays valid only while its pixel checks hold (no refresh).
                            self.counts["remembered_weak_read"] += 1
                            continue
                        states[i] = R.UNCERTAIN
                        self.ui_memory.forget(r)
                        continue
                    region = TextRegion.manual(r)
                    region.text = text
                    seen[i] = region
                    c = self.protector.classifier.classify(region)
                    categories[i] = c.category
                    if self.trace is not None:
                        self.__dict__.setdefault("_last_cat", {})[i] = (c.category.value, round(score, 2),
                                                                       instruction_like(text))
                    if (c.category in (Category.NON_SENSITIVE, Category.UNKNOWN)
                            or (c.category == Category.MESSAGE and legal_notice(entry.frame, r, text))):
                        evidence[i] = (r, text, score)
                    if (i in remembered and c.category != Category.PLAYER_NAME
                            and self.ui_memory.agrees(r, text)):
                        # v0.8.4: same text re-read at the same place with stable glyphs: a
                        # real confirmation, whatever rule confirmed it first (D075). Before,
                        # a confirmed message re-read here fell through to the consensus
                        # path and the memory was erased.
                        states[i] = R.CONFIRMED_UI
                        self.counts["remembered_reconfirmed"] += 1
                    elif (c.category in (Category.NON_SENSITIVE, Category.UNKNOWN)
                            and self._confirmed_ui(entry.frame, r, text, score)):
                        states[i] = R.CONFIRMED_UI
                    elif (c.category in (Category.MESSAGE, Category.UNKNOWN, Category.NON_SENSITIVE)
                          and score >= .96 and instruction_like(text)
                          and self.consensus.observe(entry.frame.image, entry.frame.pts_ms, r, text)):
                        # v0.8.3 temporal consensus (D069): same sentence, same place,
                        # same pixels, 3 reads over >= 1 s. Scoreboard rows excluded below.
                        states[i] = R.CONFIRMED_UI
                        self.counts["consensus_ui"] += 1
                    elif c.category == Category.NON_SENSITIVE:
                        # Even a plausible quantity may be a numeric name. Do not unmask.
                        states[i] = R.NON_SENSITIVE
                    elif (c.category == Category.PLAYER_NAME or
                          (i in badges and c.category == Category.UNKNOWN and score >= .95
                           and re.fullmatch(r"[\w@.-]{3,24}", text))):
                        states[i] = R.SENSITIVE
                    else:
                        states[i] = R.UNCERTAIN
                for i in indices:
                    kind = {R.CONFIRMED_UI: "ui", R.NON_SENSITIVE: "ui", R.SENSITIVE: "name"}.get(states[i], "other")
                    self.counts[f"ocr_ms_{kind}"] += ocr_ms
                board = scoreboard_names(list(seen.values())) if len(seen) >= 6 else set()
                for i, region in seen.items():
                    if region.id in board and states[i] != R.READY:
                        states[i] = R.SENSITIVE
                        self.consensus.forget(boxes[i])
                eligible = {i: value for i, value in evidence.items()
                            if seen[i].id not in board and states[i] in (R.NON_SENSITIVE, R.UNCERTAIN)}
                for i in self._public.check(entry.frame, eligible):
                    states[i] = R.CONFIRMED_UI
                # v0.8.4 (D077): rows of labels accumulated over several jobs.
                grouped = {i: value for i, value in eligible.items() if states[i] != R.CONFIRMED_UI
                           and categories.get(i) in (Category.UNKNOWN, Category.NON_SENSITIVE)}
                for i in self._groups.observe(entry.frame, grouped):
                    states[i] = R.CONFIRMED_UI
                    self.counts["group_ui"] += 1
                if self.trace is not None and len(self.trace) < 200000:
                    for i in indices:
                        c = seen.get(i)
                        self.trace.append((entry.frame.pts_ms, boxes[i], states[i].value,
                                           getattr(self, "_last_cat", {}).get(i)))
                for i, region in seen.items():
                    if states[i] == R.CONFIRMED_UI:
                        if region.id not in board:
                            self.ui_memory.store(entry.frame.image, entry.frame.pts_ms, boxes[i], region.text)
                    else:
                        self.ui_memory.forget(boxes[i])  # contradicted by a fresh read
                if not update():
                    return
                for i in list(seen):
                    if states[i] != R.SENSITIVE:
                        continue
                    try:
                        tile = self._plate(entry.frame, boxes[i], seen[i].text) if boxes[i].h >= 20 else None
                    except (ValueError, ArithmeticError, RenderError):
                        tile = None
                    if tile is None:
                        tile = self._compact(boxes[i], seen[i].text)
                    if tile is None:
                        states[i] = R.UNCERTAIN
                        continue
                    box = boxes[i]
                    template = to_gray(entry.frame.image[box.to_slices()])
                    if template.std() > 8:
                        self._tracks[box] = (entry.frame.pts_ms, template, tile)
                        self._tracks.move_to_end(box)
                        if len(self._tracks) > 64:
                            self._tracks.popitem(last=False)
                    tiles.append((box, tile))
                    states[i] = R.READY
                    if not update():
                        return
                if not update():
                    return
        except OcrUnavailableError:
            self.counts["ocr_errors"] += 1
            states = [R.UNCERTAIN if s in (R.READING, R.SENSITIVE) else s for s in states]
            update()
        finally:
            self.counts["job_read"] += read_count
            self._previous = dict(zip(boxes, states))
            self.counts.update(s.value for s in states)
