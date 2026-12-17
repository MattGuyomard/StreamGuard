---
name: temporal-inpainting
description: "Remove original text from frames and reconstruct backgrounds without temporal flicker."
---

# Temporal Inpainting

## Workflow

Create a conservative mask including strokes, shadows and antialiasing.

Prefer flat panel reconstruction, then local inpainting for textured regions; benchmark advanced models only if necessary.

On textured backgrounds, rebuild the glyph strokes (foreground incl. outline/shadow dilated by 0.20 x ink height), not the whole box: the pixels between letters are already the clean background (measured -34 % error vs clean ground truth, 0 leaks on 200 texts; a 0.08 margin leaked anti-aliasing: keep the margin). Uniform/gradient fills keep the box (exact fill). Low-confidence segmentation keeps the box (D031).

Candidate learned inpainting if patch cloning fails on 3D panels: MI-GAN (MIT code and weights, ONNX pipeline); benchmark before adopting.

Track regions and use previous validated background estimates only when motion and occlusion checks pass.

Reset tracking at cuts, resolution changes and scene changes.

Avoid ghost text and temporal drift.

Compare with synthetic clean-background ground truth; measure error and temporal instability.

On uncertainty replace the entire region with an opaque mask rather than passing original pixels.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
