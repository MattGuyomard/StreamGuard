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

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
