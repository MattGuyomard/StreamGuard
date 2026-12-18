"""Anonymous local replay, output discarded. No images, names or streams persisted."""
import argparse
from collections import Counter
import hashlib
import shutil
import subprocess
import threading
import time

from measure_presence import cv2, np, scene
from validate_live import Source, StaticImagePipeline, VideoProtector, LiveEngine, _peak_working_set_mb
from streamguard.live.progressive import ProgressiveAnalyzer
from streamguard.live.coverage import State
from streamguard.privacy.failsafe import OPAQUE_BGR
from streamguard.video.audit import name_readable
from streamguard.video.frames import Frame


class Fixture:
    def __init__(self, kind, count):
        self.kind, self.count, self.i, self.ended = kind, count, 0, False

    def read(self):
        if self.i >= self.count:
            self.ended = True
            return None
        image, _ = scene(self.i, self.kind)
        self.i += 1
        return image

    def close(self):
        pass


class Audit:
    def __init__(self, kind):
        self.kind = kind
        self.count = Counter()
        self.seen = set()
        self.reference = []
        self.occluded = []

    def record_state(self, state):
        self.state = state

    visual = None
    placements = ()

    def record_placements(self, placements):
        self.placements = placements

    def write(self, f):
        if self.visual is not None:
            self.visual.record(f, self.state.value, self.placements)
        if not hasattr(self, "state") or self.state == State.BLOCKED:
            return
        self.count[self.state.value] += 1
        digest = hashlib.blake2b(f.image, digest_size=16).digest()
        if digest in self.seen:
            return
        self.seen.add(digest)
        if self.state == State.REPLACED:
            self.count["unique_alias"] += 1
        opaque = cv2.inRange(f.image, OPAQUE_BGR, OPAQUE_BGR)
        self.occluded.append(cv2.countNonZero(opaque)/opaque.size)
        if self.kind:
            original, labels = scene(f.frame_id, self.kind)
            for box in labels:
                sl = box.to_slices()
                self.count["truth"] += 1
                self.count["unchanged"] += int(np.array_equal(f.image[sl], original[sl]))
            if self.kind == "panel":
                from measure_presence import panel_scene
                from visual_truth import legible, retained
                _, private, public = panel_scene(f.frame_id)
                for box in private:
                    sl = box.to_slices()
                    self.count["private_legible"] += int(bool(legible(original[sl], f.image[sl])))
                for box in public:
                    sl = box.pad(2).to_slices()
                    self.count["ui_all"] += 1
                    self.count["ui_preserved"] += int(retained(original[sl], f.image[sl]) == 1)
                    self.count["ui_legible"] += int(bool(legible(original[sl], f.image[sl])))
            else:
                ui = np.s_[85:120, 1415:1600]
                self.count["score_changed"] += int(not np.array_equal(f.image[ui], original[ui]))
        elif len(self.reference) < 6 and (not self.reference or f.frame_id-self.reference[-1].frame_id >= 20):
            self.reference.append(f)

    def neutralize(self):
        self.state = State.BLOCKED

    def close(self):
        pass


def audit_reference(path, frames, pipe):
    cap = cv2.VideoCapture(path)
    checker = VideoProtector(pipe)
    counts = Counter()
    try:
        for f in frames:
            cap.set(1, f.frame_id)
            ok, image = cap.read()
            if not ok:
                raise ValueError("unreadable reference")
            candidates = {d.text for d in checker._detect(Frame.make(f.frame_id, f.pts_ms, image)) if d.text}
            # Same scale on both sides for the UI loss proxy. Never log text.
            from streamguard.classification.rules import Category
            before = pipe.ocr.detect(cv2.resize(image, f.size, interpolation=cv2.INTER_AREA))
            controls = {w.text for w in before.words if w.confidence >= .95 and len(w.text) >= 3
                        and checker.classifier.classify(w).category == Category.NON_SENSITIVE}
            result = pipe.ocr.detect(f.image)
            words = [w.text for w in result.words + result.lines]
            counts["ui_controls"] += len(controls)
            counts["ui_missing"] += sum(not name_readable(words, t) for t in controls)
            counts["candidate_pairs"] += len(candidates)
            counts["matches"] += sum(name_readable(words, t) for t in candidates)
    finally:
        cap.release()
    print("sampled", len(frames), dict(counts), flush=True)


def gpu_samples(stop, samples):
    if not shutil.which("nvidia-smi"):
        return
    try:
        with subprocess.Popen(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits",
                               "-lms", "500"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as proc:
            try:
                for line in proc.stdout:
                    if stop.is_set():
                        break
                    if line.strip().isdigit():
                        samples.append(int(line))
            finally:
                proc.terminate()
    except OSError:
        return


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--video")
    parser.add_argument("--scene", choices=["arena", "race", "panel"], default="arena")
    parser.add_argument("--count", type=int, default=120)
    parser.add_argument("--fps", type=float, default=30)
    parser.add_argument("--delay", type=float, default=.65)
    parser.add_argument("--provider", default="DmlExecutionProvider")
    parser.add_argument("--trace", action="store_true", help="print bounded frame IDs and slate causes")
    parser.add_argument("--truth", choices=["A", "B"])
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--cpu-lines", action="store_true")
    parser.add_argument("--batch", type=int)
    args = parser.parse_args()
    if not 1 <= args.count <= 4096:
        parser.error("bounded to 4096 images")
    from streamguard.config import AppConfig
    cfg = AppConfig()
    cfg.ocr.provider = args.provider
    pipe = StaticImagePipeline(cfg)
    detector = None
    if args.cpu_lines:
        from streamguard.ocr.presence import PresenceDetector
        from streamguard.ocr.rapidocr_backend import RapidOcrBackend
        detector = PresenceDetector(pipe.ocr)
        pipe.ocr = RapidOcrBackend(provider="CPUExecutionProvider")
        pipe.ocr.warmup()
    analyzer = ProgressiveAnalyzer(VideoProtector(pipe), detector=detector, batch=args.batch)
    source = Source(args.video, args.count, False) if args.video else Fixture(args.scene, args.count)
    sink = Audit(None if args.video else args.scene)
    if args.truth:
        from visual_truth import VisualAudit
        if not args.video or not args.video.endswith({"A": "011940.mp4", "B": "181229.mp4"}[args.truth]):
            parser.error("annotation source mismatch")
        sink.visual = VisualAudit(args.truth)
    engine = LiveEngine(analyzer, source, sink, kind="auto", capture_fps=args.fps, delay_s=args.delay, max_gap_s=.5)
    stop, gpu = threading.Event(), []
    monitor = threading.Thread(target=gpu_samples, args=(stop, gpu), daemon=True)
    monitor.start()
    start = time.process_time()
    try:
        st = engine.run()
    finally:
        stop.set()
    wall = st.wall_s
    print(st.summary(), flush=True)
    if args.trace:
        print("slate_trace", list(st.trace), flush=True)
    print("cores", round((time.process_time()-start)/wall, 2), "peak RAM MB", _peak_working_set_mb(),
          "GPU device %", round(float(np.mean(gpu)), 1) if gpu else None, "samples", len(gpu),
          "frames", st.captured, st.emitted, "unique", len(sink.seen), "states", dict(sink.count),
          "opaque fraction", round(float(np.mean(sink.occluded)), 3) if sink.occluded else None,
          "useful fps", round(sink.count["unique_alias"]/wall, 2), flush=True)
    print("calls/s", round(analyzer.detector.calls/wall, 2), round(pipe.ocr.calls["rec"]/wall, 2),
          dict(analyzer.counts), flush=True)
    monitor.join(1)
    if args.video and args.audit and not st.errors:
        audit_reference(args.video, sink.reference, pipe)
    if sink.visual:
        results = sink.visual.check(args.video)
        print("visual", results, "annotated alias fps", round(results["matched_frames"]/wall, 2) if "matched_frames" in results else None, flush=True)
    return int(bool(st.errors))


if __name__ == "__main__":
    raise SystemExit(main())
