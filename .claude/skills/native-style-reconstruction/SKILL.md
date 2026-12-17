---
name: native-style-reconstruction
description: "Replace detected text with visually consistent local rendering."
---

# Native Style Reconstruction

## Workflow

Estimate foreground color, size, baseline, alignment, weight, outline, shadow, opacity and spacing from the original crop.

Use licensed font candidates and compare rasterized samples; do not extract proprietary fonts from games.

Render replacement in the same coordinate system with antialiasing and appropriate clipping.

Fit aliases without disturbing adjacent UI.

Compare original and replacement against synthetic ground truth and manually review real crops.

Report approximation rather than claiming exact font identification.

If clean replacement fails, use an opaque protective label; never retain readable original characters.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
