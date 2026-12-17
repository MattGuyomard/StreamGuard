---
name: gpu-performance
description: "Profile CPU GPU memory and latency; optimize measured bottlenecks."
---

# Gpu Performance

## Workflow

Establish CPU baseline and record hardware, driver, versions, input resolution and target FPS.

Measure capture, transfer, OCR, tracking, render and output separately; report p50/p95/p99 latency, dropped frames, GPU memory and impact on game FPS.

Warm up before timing.

Use bounded queues, region crops, buffer reuse and asynchronous processing where correct.

Select GPU backends only after capability checks; maintain CPU fallback or explicitly unsupported state.

Never reduce detection coverage or release unverified frames to improve a benchmark.

Compare before/after on the same fixtures; label targets versus measured results.

## StreamGuard learnings (0.5.0)
- OCR on GPU: `onnxruntime-directml` (MIT) + RapidOCR `EngineConfig.onnxruntime.use_dml`; check `ort.get_available_providers()` and fall back to CPU. Measured 3.3x on 1440p with identical boxes: always compare outputs, not only time.
- Profile per stage (OCR, tracking, protect) with p50/p95/p99 before optimizing; on real video the keyframe (OCR + render + re-read) dominates, tracking is ~25 ms.
- 0.6.0: use `streamguard.core.profiling.PROFILER` and `tools/profile_video.py` (timings only). Compare variants on the same video with the same audit; absolute times drift with machine load, compare shares.
- An optimisation that reads fewer names is a regression even if faster (incremental OCR, OCR without the angle classifier were both rejected on measurements).

- 0.7.0: pick engines by a real load probe (`system/backends.probe`), not by the provider list. CUDA vs DirectML on RTX 3060: -8 % full frame, -29 % crop; keep CUDA isolated (`.venv-cuda`), the two onnxruntime wheels cannot share an environment.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
