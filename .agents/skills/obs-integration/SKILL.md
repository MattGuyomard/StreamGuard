---
name: obs-integration
description: "Connect sanitized video output to OBS and test routing without public streaming."
---

# Obs Integration

## Workflow

Start with a dedicated sanitized output window captured by OBS Window Capture; separate controls and raw preview from that window.

Evaluate a native OBS source or shared GPU transport only after the MVP.

OBS WebSocket is for control and status, not video transport.

Do not silently change existing scenes or start broadcasts.

Use a dedicated test scene, ensure raw game sources are absent, and record locally (prefer MKV then remux if needed).

Verify resolution, aspect ratio, frame pacing, reconnect and safe slate.

Document audio as separate and unprotected unless explicitly implemented.

Test recorded output frame by frame.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
