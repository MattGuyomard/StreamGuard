---
name: realtime-video
description: "Build a bounded real-time capture and processing pipeline with frame identity."
---

# Realtime Video

## Workflow

Use a capture abstraction with image, file and live-window backends; validate DXcam limitations for display capture and evaluate Windows Graphics Capture for selected windows.

Define monotonic timestamps and immutable frame IDs.

Keep original preview separate from protected output.

Use bounded queues, cancellation and explicit backpressure; never pair stale masks with unrelated frames.

Process tracked regions between detections only within validated policy.

Handle resize, minimize, device loss, sleep and capture recursion.

Establish 1080p60 as a target, not a promise.

Test startup, shutdown and rapid transitions with synthetic video.

## StreamGuard learnings
- 0.7.0: `streamguard.live.engine.LiveEngine` = capture / analysis / output threads, bounded queues, output delay, slate when no analysis covers a frame or when the frame moved (motion guard), immediate stop. Measured: analysis at 0.6-0.7/s is not enough for a fast camera; aim for >= 5/s plus tracking between analyses.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
