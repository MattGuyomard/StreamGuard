"""Reproducible, local, no broadcast. Only synthetic crops can be exported."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

import cv2
import numpy as np
import onnxruntime as ort

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from streamguard.core.geometry import Rect
from streamguard.live.analyzer import LiveAnalyzer
from streamguard.live.engine import LiveEngine, ReplaySource
from streamguard.pipeline.static_pipeline import StaticImagePipeline
from streamguard.privacy.failsafe import OPAQUE_BGR, safe_slate
from streamguard.video.audit import name_readable
from streamguard.video.frames import Frame
from streamguard.video.protector import VideoProtector, _peak_working_set_mb

NAME = Rect(65, 75, 260, 54)
UI = Rect(80, 175, 280, 50)
FLASH = Rect(860, 375, 260, 54)


def fixture(i, changing):
    img = np.full((1080, 1920, 3), 42, np.uint8)
    cv2.putText(img, f"Player{123 + (i if changing else 0)}", (71, 113), 0, 1.3,
                (255, 255, 255), 2, cv2.LINE_AA)
    cv2.putText(img, "Score 800", (85, 210), 0, 1, (200, 220, 100), 2)
    cv2.circle(img, (100 + i * 13 % 1700, 650), 25, (37, 150, 215), -1)
    if i == 17:
        cv2.putText(img, "Guest321", (866, 413), 0, 1.3, (255, 255, 255), 2)
    return img


class Source:
    def __init__(self, path, count, changing):
        self.video = ReplaySource(path) if path else None
        self.i, self.count, self.ended, self.changing = 0, count, False, changing

    def read(self):
        if self.i >= self.count:
            self.ended = True
            return None
        i = self.i
        self.i += 1
        if not self.video:
            return fixture(i, self.changing)
        data = self.video.read()
        if data is None:
            self.ended = True
            return None
        return cv2.resize(data, (1920, 1080), interpolation=cv2.INTER_AREA)

    def close(self):
        if self.video:
            self.video.close()


class Audit:
    def __init__(self, args):
        self.args = args
        self.slate = safe_slate((1920, 1080))
        self.seen = set()
        self.useful = self.leaks = self.false_positive = self.distinct = self.visible = 0
        self.height_errors = []
        self.saved = False
        self.reference = []
        self.samples = []
        self.flash = []
        self.intact_glyphs = 0

    def write(self, f):
        if np.array_equal(f.image, self.slate):
            return
        self.visible += 1
        digest = hashlib.blake2b(f.image, digest_size=16).digest()
        if digest in self.seen:
            return
        self.seen.add(digest)
        self.distinct += 1
        if self.args.video:
            if len(self.reference) < 8:
                self.reference.append(f)
            return
        truth = fixture(f.frame_id, self.args.change)
        sl = NAME.to_slices()
        tile = f.image[sl]
        if np.array_equal(truth[sl], tile):
            self.leaks += 1
        elif not np.all(tile == OPAQUE_BGR) and np.ptp(tile) > 80:
            self.useful += 1
            self.samples.append(tile.copy())
            heights = [int(np.count_nonzero((v[..., 0] > 128).any(axis=1))) for v in (truth[sl], tile)]
            self.height_errors.append(abs(heights[0]-heights[1]))
            if self.args.preview and not self.saved:
                if not cv2.imwrite(self.args.preview, np.vstack((truth[sl], tile))):
                    raise OSError("preview unavailable")
                self.saved = True
        if f.frame_id == 17:
            original = truth[FLASH.to_slices()]
            result = f.image[FLASH.to_slices()]
            self.flash.append(result.copy())
            if self.args.preview:
                cv2.imwrite(str(Path(self.args.preview).with_suffix(".flash.png")), np.vstack((original, result)))
        for zone in ((NAME, FLASH) if f.frame_id == 17 else (NAME,)):
            before = truth[zone.to_slices()]
            after = f.image[zone.to_slices()]
            # A bright overlap alone also occurs with a valid alias. Check complete
            # original connected components including their anti-aliased edges.
            n, labels, stats, _ = cv2.connectedComponentsWithStats((before[..., 0] > 45).astype(np.uint8))
            for k in range(1, n):
                sel = labels == k
                if stats[k, 4] > 12 and np.array_equal(before[sel], after[sel]):
                    self.intact_glyphs += 1
        self.false_positive += int(not np.array_equal(f.image[UI.to_slices()], truth[UI.to_slices()]))

    def close(self):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--fps", type=float, default=10)
    parser.add_argument("--delay", type=float, default=.35)
    parser.add_argument("--gap", type=float, default=.4)
    parser.add_argument("--change", action="store_true")
    parser.add_argument("--preview")
    args = parser.parse_args()
    if not 1 <= args.count <= 4096:
        parser.error("count outside the bounded audit window")
    pipe = StaticImagePipeline()
    pipe.ocr.warmup()
    analyzer = LiveAnalyzer(VideoProtector(pipe), () if args.video else (NAME, FLASH))
    source = Source(args.video, args.count, args.change)
    sink = Audit(args)
    engine = LiveEngine(analyzer, source, sink, capture_fps=args.fps, delay_s=args.delay,
                        max_gap_s=args.gap, kind="floating" if args.video else "hud")
    # Count actual ORT runs (including recognition microbatches) separately from analyses.
    counters = dict.fromkeys(("det", "rec", "cls"), 0)
    for k in counters:
        session = getattr(pipe.ocr._engine, "text_" + k).session.session
        run = session.run

        def counted(*a, key=k, call=run, **kw):
            counters[key] += 1
            return call(*a, **kw)
        session.run = counted
    t = time.process_time()
    stats = engine.run()
    data = stats.summary()
    data.update(provider=pipe.ocr.provider, cpu_cores=round((time.process_time()-t)/stats.wall_s, 2),
                peak_mb=_peak_working_set_mb(), unique_non_slate=sink.distinct,
                inference_hz={k: round(n/stats.wall_s, 2) for k, n in counters.items()},
                hits=analyzer.hits, misses=analyzer.misses, layer_hits=pipe.renderer.cache_hits,
                layer_misses=pipe.renderer.cache_misses)
    if args.video:
        # Exploratory lower bound only. Re-read native source independently after timing.
        checker = VideoProtector(pipe)
        cap = cv2.VideoCapture(args.video)
        candidates = leaks = 0
        try:
            for f in sink.reference:
                cap.set(cv2.CAP_PROP_POS_FRAMES, f.frame_id)
                ok, img = cap.read()
                if not ok:
                    raise OSError("reference frame unavailable")
                names = {d.text for d in checker._detect(Frame.make(f.frame_id, f.pts_ms, img)) if d.text}
                result = pipe.ocr.detect(f.image)
                words = [w.text for w in result.words + result.lines]
                candidates += len(names)
                leaks += sum(name_readable(words, t) for t in names)
        finally:
            cap.release()
        data.update(audited=len(sink.reference), reference_candidates=candidates, candidate_matches=leaks)
    else:
        reads = pipe.ocr.recognize_lines(sink.samples + sink.flash)
        data.update(unique_alias_frames=sink.useful, useful_fps=round(sink.useful/stats.wall_s, 2),
                    unchanged_primary=sink.leaks, intact_glyphs=sink.intact_glyphs, flash_checked=len(sink.flash), ui_false_positive=sink.false_positive,
                    residual_ocr=sum(any(tag in t.lower() for tag in ("player", "guest")) for t, _ in reads),
                    height_mae=float(np.mean(sink.height_errors)) if sink.height_errors else None)
    print(json.dumps(data, indent=1))
    return int(bool(stats.errors))


if __name__ == "__main__":
    raise SystemExit(main())
