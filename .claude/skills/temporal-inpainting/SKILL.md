---
name: temporal-inpainting
description: "Remove original text from frames and reconstruct backgrounds without temporal flicker."
---

# Temporal Inpainting

## Workflow

Create a conservative mask including strokes, shadows and antialiasing.

Prefer flat panel reconstruction, then local inpainting for textured regions; benchmark advanced models only if necessary.

Track regions and use previous validated background estimates only when motion and occlusion checks pass.

Reset tracking at cuts, resolution changes and scene changes.

Avoid ghost text and temporal drift.

Compare with synthetic clean-background ground truth; measure error and temporal instability.

On uncertainty replace the entire region with an opaque mask rather than passing original pixels.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
