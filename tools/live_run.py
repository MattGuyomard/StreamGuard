"""Live prototype measurements (no broadcast, nothing uploaded).

  Replay a video at its real rate through the live engine, write the protected result:
      .venv\\Scripts\\python tools\\live_run.py replay VIDEO OUT.mp4 [--delay 1.5] [--seconds 0]
  Capture the primary screen for N seconds; output frames are discarded (stats only):
      .venv\\Scripts\\python tools\\live_run.py screen [--seconds 15] [--fps 30]

Prints capture/analysis/output rates, analysis latency, output delay (p50/p95/p99), frames
blanked because no analysis covered them, and process CPU time. No text is printed.
Stop at any time with Ctrl+C (immediate stop of all loops).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from streamguard.config import AppConfig  # noqa: E402
from streamguard.live.progressive import ProgressiveAnalyzer
from streamguard.live.engine import LiveEngine, ReplaySource, ScreenSource  # noqa: E402
from streamguard.pipeline.static_pipeline import StaticImagePipeline  # noqa: E402
from streamguard.system.backends import Mode, choose  # noqa: E402
from streamguard.system.hardware import detect as detect_hw  # noqa: E402
from streamguard.video.frames import VideoFileSink  # noqa: E402
from streamguard.video.protector import VideoPolicy, VideoProtector  # noqa: E402


class _NullSink:
    def write(self, frame):
        pass

    def close(self):
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["replay", "screen"])
    ap.add_argument("video", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--delay", type=float, default=1.5)
    ap.add_argument("--seconds", type=float, default=0)
    ap.add_argument("--fps", type=float, default=0)
    ap.add_argument("--max-gap", type=float, default=1.0)
    a = ap.parse_args()

    hw = detect_hw()
    plan = choose(hw, Mode.BALANCED)
    cfg = AppConfig()
    cfg.ocr.provider = plan.provider
    pipe = StaticImagePipeline(cfg)
    pipe.ocr.warmup()
    prot = VideoProtector(pipe, VideoPolicy(lookahead_frames=0))

    detect = ProgressiveAnalyzer(prot)

    if a.mode == "replay":
        src = ReplaySource(a.video)
        fps = a.fps or src.fps
        import cv2

        cap = cv2.VideoCapture(a.video)
        size = (int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
        cap.release()
        sink = VideoFileSink(a.out, fps, size)
    else:
        src = ScreenSource()
        fps = a.fps or 30.0
        sink = _NullSink()
    eng = LiveEngine(detect, src, sink, kind="auto", capture_fps=fps, delay_s=a.delay, max_gap_s=a.max_gap)
    cpu0, t0 = time.process_time(), time.perf_counter()
    st = eng.run(duration_s=a.seconds or None)
    cpu = time.process_time() - cpu0
    s = st.summary()
    s.update({"engine": pipe.ocr.provider, "sessions": pipe.ocr.sessions, "gpu": hw.main_gpu.name if hw.main_gpu else None,
              "cpu_cores_busy": round(cpu / max(1e-9, time.perf_counter() - t0), 2), "delay_s": a.delay, "max_gap_s": a.max_gap})
    s.update({"ocr_calls": pipe.ocr.calls, "region_counts": dict(detect.counts)})
    print(json.dumps(s, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
