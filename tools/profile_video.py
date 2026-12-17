"""Per-stage profile of the offline video engine on any local video (nothing leaves the machine).

Usage:  .venv\\Scripts\\python tools\\profile_video.py VIDEO [--k 4] [--frames 0] [--no-prescan]
            [--cpu] [--json out.json]

Prints, for every stage (OCR detection/recognition, classification, verification, style,
background, text rendering, tracking, copies, decode/encode, change detection), the number of
calls, total time and p50/p95/p99, plus the share of the wall time. No text read in the video
is printed or written: the report holds timings only. The output video goes to a temporary
file that is deleted at the end.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from streamguard.config import AppConfig  # noqa: E402
from streamguard.core.profiling import PROFILER  # noqa: E402
from streamguard.pipeline.static_pipeline import StaticImagePipeline  # noqa: E402
from streamguard.video.frames import VideoFileSink, VideoFileSource  # noqa: E402
from streamguard.video.protector import FrameState, VideoPolicy, VideoProtector  # noqa: E402


class _Limited:
    """First ``n`` frames of a source (n = 0: all)."""

    def __init__(self, src, n):
        self.src, self.n, self.info = src, n, src.info

    def frames(self):
        for f in self.src.frames():
            if self.n and f.frame_id >= self.n:
                break
            yield f

    def close(self):
        self.src.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--k", type=int, default=4)
    ap.add_argument("--frames", type=int, default=0)
    ap.add_argument("--no-prescan", action="store_true")
    ap.add_argument("--cpu", action="store_true", help="force the CPU OCR provider")
    ap.add_argument("--json")
    a = ap.parse_args()

    cfg = AppConfig()
    cfg.ocr.use_gpu = not a.cpu
    pipe = StaticImagePipeline(cfg)
    pipe.ocr.warmup()
    prot = VideoProtector(pipe, VideoPolicy(), keyframe_interval=a.k)
    t = time.perf_counter()
    if not a.no_prescan:
        prot.prescan(_Limited(VideoFileSource(a.video), a.frames))
    prescan_s = time.perf_counter() - t
    PROFILER.reset()
    src = _Limited(VideoFileSource(a.video), a.frames)
    fd, out = tempfile.mkstemp(suffix=".mp4")
    os.close(fd)
    try:
        sink = VideoFileSink(out, src.info.fps, (src.info.width, src.info.height))
        rep = prot.process(src, sink)
    finally:
        os.unlink(out)
    prof = PROFILER.report()
    wall_ms = rep.wall_s * 1000
    result = {
        "machine": platform.processor(), "ocr_device": getattr(pipe.ocr, "device", "?"),
        "video": {"size": [src.info.width, src.info.height], "fps": src.info.fps, "frames": rep.frames_out},
        "k": a.k, "prescan_s": round(prescan_s, 1), "wall_s": rep.wall_s, "processed_fps": rep.processed_fps,
        "keyframes": rep.keyframes, "states": {s.value: sum(f.state is s for f in rep.frames) for s in FrameState},
        "peak_memory_mb": rep.peak_memory_mb, "stages": prof,
    }
    print(f"{rep.frames_out} frames, {rep.wall_s:.1f} s, {rep.processed_fps} fps, {rep.keyframes} keyframes, "
          f"OCR on {result['ocr_device']}")
    print(f"{'stage':28} {'n':>6} {'total s':>8} {'% wall':>7} {'p50':>8} {'p95':>8} {'p99':>8}")
    for k, v in prof.items():
        print(f"{k:28} {v['n']:6d} {v['total'] / 1000:8.2f} {100 * v['total'] / wall_ms:6.1f}% "
              f"{v['p50']:8.2f} {v['p95']:8.2f} {v['p99']:8.2f}")
    print("(stages nest: ocr.* are inside kf.* and verify.ocr; render.* inside the protection)")
    if a.json:
        Path(a.json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
