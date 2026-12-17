---
name: universal-game-vision
description: "Recognize game HUD elements and design portable game profiles for unseen games."
---

# Universal Game Vision

## Workflow

Separate capture, scene classification, element detection and policy.

Define normalized bounding boxes, resolution, DPI, confidence, timestamps and profile version.

Start with user-selected regions and template matching; add learned detectors only after a labeled benchmark exists.

Distinguish menus, scoreboards, minimaps, chat and world-space labels.

Unknown scenes must be marked unknown, not safe.

Support profile import/export with schema validation and no executable content.

Test unseen games separately from training examples; report coverage per game and scene.

Never read game memory or inject code.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
