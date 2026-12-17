"""Analysis-thread work. No output pixels are sampled from an original text tile."""
from __future__ import annotations

import numpy as np

from streamguard.anonymize.aliases import ReplacementMode, normalize_name
from streamguard.core.errors import OcrUnavailableError
from streamguard.core.geometry import Rect
from streamguard.core.types import TextRegion
from streamguard.render.text_renderer import RenderError
from streamguard.live.coverage import Analysis
from streamguard.video.frames import Frame
from streamguard.video.protector import VideoProtector


class LiveAnalyzer:
    def __init__(self, protector: VideoProtector, lines: tuple[Rect, ...] = ()):
        self.protector = protector
        self.pipe = protector.pipe
        if len(lines) > 64 or sum(r.area for r in lines) > 1920 * 1080:
            raise ValueError("profile exceeds ROI budget")
        self.lines = lines  # explicit fixed single-line privacy zones only
        self.hits = self.misses = 0
        self._previous = {}
        self._size = None

    def __call__(self, frame: Frame) -> Analysis:
        if self.lines:
            if self._size is not None and frame.size != self._size:
                raise ValueError("fixed profile requires recalibration")
            self._size = frame.size
            if any(r.is_empty or r.clip(*frame.size) != r for r in self.lines):
                raise ValueError("invalid profile")
            reads = self.pipe.ocr.recognize_lines([frame.image[r.to_slices()] for r in self.lines])
            pairs = [(r, t if score >= .9 else None) for r, (t, score) in zip(self.lines, reads, strict=True)]
        else:
            pairs = [(d.rect.clip(*frame.size), d.text) for d in self.protector._detect(frame)]
        tiles, pending, current = [], [], {}
        for r, text in pairs:
            if not text or r.is_empty or r.area > 512 * 256:
                continue
            crop = frame.image[r.to_slices()]
            alias = self.pipe.aliases.alias_for(text, ReplacementMode.NUMBERED)
            if not alias or normalize_name(text) in normalize_name(alias):
                continue
            key = (alias, r.w, r.h)
            prior = self._previous.get(key)
            if prior is not None and np.array_equal(prior[0], crop):
                self.hits += 1
                current[key] = prior
                tiles.append((r, prior[1]))
                continue
            self.misses += 1
            if len(pending) >= 64 or r.w < 16 or r.h < 8:
                continue
            try:
                local = Rect(0, 0, r.w, r.h)
                region = TextRegion.manual(local)
                region.text = text
                analysis = self.pipe.analyzer.analyze(crop, region)
                # Reconstruct a completely opaque, flat plate. Never copy glyph pixels.
                plate = np.empty_like(crop)
                plate[:] = analysis.style.background_rgb[::-1]
                tile, info = self.pipe.renderer.render(plate, alias, analysis, local)
                if info.fitted:
                    pending.append((r, key, crop, tile))
            except (ValueError, ArithmeticError, RenderError):
                continue
        if pending:
            try:
                verified = self.pipe.ocr.recognize_lines([p[3] for p in pending])
            except OcrUnavailableError:
                verified = [("", 0)] * len(pending)
            for (r, key, crop, tile), (read, score) in zip(pending, verified, strict=True):
                if score >= .85 and normalize_name(read).replace(" ", "") == normalize_name(key[0]).replace(" ", ""):
                    tile.setflags(write=False)
                    tiles.append((r, tile))
                    current[key] = (crop.copy(), tile)
        self._previous = current
        return Analysis(frame, tuple(r for r, _ in pairs), tuple(tiles))
