"""Reproducible static-engine benchmark on synthetic fixtures.

Usage:  .venv\\Scripts\\python tools\\benchmark_static.py [--samples 24] [--out benchmarks\\results]

Measures, per background kind: OCR recall of the fictitious names, leaks (original still
read by the OCR after protection), replacement readability, style estimation errors,
background reconstruction error and timings. Results only describe these synthetic
fixtures on this machine; they are not a guarantee for real games.
"""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from collections import defaultdict
from importlib import metadata
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from streamguard.anonymize.aliases import ReplacementMode  # noqa: E402
from streamguard.config import AppConfig  # noqa: E402
from streamguard.pipeline.static_pipeline import RegionRequest, StaticImagePipeline, text_matches  # noqa: E402
from streamguard.privacy.failsafe import RegionStatus  # noqa: E402
from streamguard.reconstruction.inpaint import Reconstructor, build_removal_mask  # noqa: E402
from streamguard.style.fonts import FontLibrary  # noqa: E402
from streamguard.testing.synthetic import BACKGROUNDS, generate_sample  # noqa: E402



def _version(pkg: str) -> str | None:
    try:
        return metadata.version(pkg)
    except metadata.PackageNotFoundError:
        return None

def pct(values, q):
    return float(np.percentile(values, q)) if values else float("nan")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", type=int, default=24)
    ap.add_argument("--out", default=str(ROOT / "benchmarks" / "results"))
    args = ap.parse_args()

    fonts = FontLibrary.discover([ROOT / "assets" / "fonts"])
    pipe = StaticImagePipeline(AppConfig(), fonts=fonts)
    t = time.perf_counter()
    pipe.ocr.warmup()
    warmup_ms = (time.perf_counter() - t) * 1000

    per_bg = defaultdict(lambda: defaultdict(list))
    totals = defaultdict(int)
    for seed in range(args.samples):
        bg = BACKGROUNDS[seed % len(BACKGROUNDS)]
        s = generate_sample(seed, fonts, background=bg)
        m = per_bg[bg]
        t = time.perf_counter()
        an = pipe.analyze(s.image_bgr)
        m["analyze_ms"].append((time.perf_counter() - t) * 1000)
        reqs = []
        for gt in s.texts:
            totals["names"] += 1
            hit = next((w for w in an.ocr.words if text_matches(w.text, gt.text)), None)
            m["detected"].append(1 if hit else 0)
            if hit is None:
                continue
            reqs.append((gt, hit))
            # Style estimation vs ground truth
            st = pipe.analyzer.analyze(s.image_bgr, hit)
            m["fill_err"].append(float(np.linalg.norm(np.array(st.style.fill_rgb) - np.array(gt.fill))))
            m["ink_h_err"].append(abs(st.style.ink_height_px - gt.ink_height))
            m["outline_ok"].append(int((st.style.outline_rgb is not None) == (gt.outline is not None)))
            m["shadow_ok"].append(int((st.style.shadow_rgb is not None) == (gt.shadow is not None)))
            m["font_exact"].append(int(st.style.font is not None and st.style.font.font.path == gt.font.path))
            mask = build_removal_mask(s.image_bgr.shape, st)
            rec = Reconstructor().remove(s.image_bgr, mask, st)
            m["bg_mae"].append(float(np.abs(rec.image.astype(int) - s.clean_bgr.astype(int))[mask].mean()))
            m[f"method_{rec.method}"].append(1)
        t = time.perf_counter()
        res = pipe.protect(s.image_bgr, [RegionRequest(h, ReplacementMode.NUMBERED) for _, h in reqs],
                           known_regions=an.ocr.words)
        m["protect_ms"].append((time.perf_counter() - t) * 1000)
        after = pipe.ocr.detect(res.image)
        read = [w.text for w in after.words + after.lines]
        for gt, _ in reqs:
            leaked = any(text_matches(x, gt.text) for x in read)
            m["leak"].append(int(leaked))
        for rep in res.reports:
            m["opaque_fallback"].append(int(rep.status is RegionStatus.OPAQUE_FALLBACK))
            m["fitted"].append(int(bool(rep.render.get("fitted", False))))
        aliases_read = sum(1 for x in read if x and x.lower().startswith("joueur"))
        m["alias_readable"].append(min(1.0, aliases_read / max(1, len(reqs))))
        changed = np.any(res.image != s.image_bgr, axis=2)
        m["outside_changes"].append(int(np.any(changed & ~res.modified_mask)))

    def agg(m):
        out = {"samples_names": len(m["detected"])}
        for k, v in m.items():
            if not v:
                continue
            if k.endswith("_ms"):
                out[k] = {"p50": round(pct(v, 50), 1), "p95": round(pct(v, 95), 1), "max": round(max(v), 1)}
            elif k.startswith("method_"):
                out[k] = len(v)
            else:
                out[k] = round(statistics.fmean(v), 4)
        return out

    report = {
        "date": time.strftime("%Y-%m-%d %H:%M"),
        "machine": {"os": platform.platform(), "cpu": platform.processor(), "python": platform.python_version()},
        "versions": {p: _version(p) for p in ("rapidocr", "onnxruntime-directml", "onnxruntime", "opencv-python-headless", "numpy", "pillow")},
        "samples": args.samples,
        "ocr_warmup_ms": round(warmup_ms, 1),
        "fonts_available": len(fonts.candidates),
        "per_background": {bg: agg(m) for bg, m in per_bg.items()},
    }
    allm = defaultdict(list)
    for m in per_bg.values():
        for k, v in m.items():
            allm[k] += v
    report["overall"] = agg(allm)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"static_{time.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report["overall"], indent=2))
    print(f"\nreport: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
