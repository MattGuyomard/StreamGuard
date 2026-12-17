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

Share one style (font and size) across names of the same list or column: per-name font search on a few pixels of text gives inconsistent picks (measured: 8 fonts for 8 rows of one scoreboard). Vote once per column, reuse for every row (`VideoProtector._column_fonts`, D032).

Render a replacement once and reuse it: cache the verified result (original pixels, protected pixels, changed mask) and composite it while the original pixels at the tracked position are unchanged (`video/sprites.py`, D030). Never cache an unverified replacement; any pixel mismatch (style, background, scale) means a full re-render.

Prefer real licensed fonts rendered in the measured style over generative scene-text-editing models for game UI: sharper, deterministic (no flicker), real-time. See `docs/RESEARCH-SCENE-TEXT.md` for the licence review (SRNet GPL-3.0, FontDiffuser non-commercial, diffusion STE too slow).

Compare original and replacement against synthetic ground truth and manually review real crops.

Report approximation rather than claiming exact font identification.

If clean replacement fails, use an opaque protective label; never retain readable original characters.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
