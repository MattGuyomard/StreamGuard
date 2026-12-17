"""Reproducible offline video-engine benchmark on synthetic clips.

Usage:  .venv\\Scripts\\python tools\\benchmark_video.py [--frames 96] [--size 480x270]
            [--intervals 2,4,8] [--out benchmarks\\results]

For each OCR keyframe interval K it measures: processed frames per second, per-stage
timings (p50/p95), added latency (buffer of K frames at the clip fps), frames in/out
(dropped = in - out), frame states, peak working set, and leaks: frames of the output in
which the OCR still reads a declared fictitious name. Results describe these synthetic clips
on this machine only; they are not a guarantee for real games or for real-time capture.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
import time
from importlib import metadata
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from streamguard.config import AppConfig  # noqa: E402
from streamguard.pipeline.static_pipeline import StaticImagePipeline, text_matches  # noqa: E402
from streamguard.style.fonts import FontLibrary  # noqa: E402
from streamguard.testing.synthetic_video import generate_video  # noqa: E402
from streamguard.video.frames import ListSink, ListSource  # noqa: E402
from streamguard.video.protector import FrameState, VideoPolicy, VideoProtector  # noqa: E402


def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None


def leaks(ocr, frames, truth) -> list[int]:
    out = []
    for f, t in zip(frames, truth):
        read = ocr.detect(np.array(f.image))
        texts = [w.text for w in read.words + read.lines]
        if any(text_matches(x, name) for name, _ in t.texts for x in texts):
            out.append(f.frame_id)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=96)
    ap.add_argument("--size", default="480x270")
    ap.add_argument("--intervals", default="2,4,8")
    ap.add_argument("--out", default=str(ROOT / "benchmarks" / "results"))
    args = ap.parse_args()
    w, h = (int(v) for v in args.size.lower().split("x"))
    intervals = [int(v) for v in args.intervals.split(",")]

    fonts = FontLibrary.discover([ROOT / "assets" / "fonts"])
    pipe = StaticImagePipeline(AppConfig(), fonts=fonts)
    pipe.ocr.warmup()
    n = args.frames
    clip = generate_video(fonts, n_frames=n, size=(w, h), cut=n * 5 // 8, appear=n // 5 + 1,
                          disappear=n * 2 // 5 - 1)

    runs = []
    for k in intervals:
        sink = ListSink()
        prot = VideoProtector(pipe, VideoPolicy(known_names=clip.names), keyframe_interval=k)
        t = time.perf_counter()
        rep = prot.process(ListSource(clip.frames, clip.fps), sink)
        wall = time.perf_counter() - t
        leaked = leaks(pipe.ocr, sink.frames, clip.truth)
        states = {s.value: sum(f.state is s for f in rep.frames) for s in FrameState}
        runs.append({
            "keyframe_interval": k,
            "frames_in": rep.frames_in,
            "frames_out": rep.frames_out,
            "dropped": rep.frames_in - rep.frames_out,
            "keyframes": rep.keyframes,
            "cuts": rep.cuts,
            "processed_fps": round(rep.processed_fps, 2),
            "wall_s": round(wall, 2),
            "added_latency_ms_at_source_fps": round(k * 1000 / clip.fps, 1),
            "max_buffered": rep.max_buffered,
            "timings_ms": {a: {q: round(v, 1) for q, v in b.items()} for a, b in rep.timings_ms.items()},
            "states": states,
            "leaked_frames": leaked,
            "peak_memory_mb": round(rep.peak_memory_mb, 0) if rep.peak_memory_mb else None,
        })
        print(f"K={k}: {rep.processed_fps:.2f} i/s, {rep.keyframes} OCR, états {states}, "
              f"fuites {len(leaked)}, perdues {rep.frames_in - rep.frames_out}, "
              f"latence +{k * 1000 / clip.fps:.0f} ms, mémoire pic {rep.peak_memory_mb or 0:.0f} Mo")

    result = {
        "kind": "video_synthetic",
        "clip": {"frames": n, "size": [w, h], "fps": clip.fps, "cut": clip.cut,
                 "appear": clip.appear, "disappear": clip.disappear, "names": len(clip.names)},
        "machine": {"platform": platform.platform(), "processor": platform.processor(),
                    "python": platform.python_version()},
        "versions": {p: _version(p) for p in ("rapidocr", "onnxruntime-directml", "onnxruntime", "opencv-python-headless", "numpy")},
        "runs": runs,
        "note": "Synthetic offline clip; per-frame OCR audit uses the same OCR as detection.",
    }
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / time.strftime("video_%Y%m%d_%H%M%S.json")
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Résultats : {path}")
    return 0 if all(not r["leaked_frames"] for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
