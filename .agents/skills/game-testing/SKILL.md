---
name: game-testing
description: "Create reproducible tests for privacy, rendering and compatibility across games."
---

# Game Testing

## Workflow

Use synthetic fixtures with known text and clean backgrounds, then consented screenshots and prerecorded clips, then live tests.

Cover pixel fonts, scoreboards, moving labels, menus, unknown games, Unicode, resolution changes and rapid cuts.

Split fixtures by game to avoid overfitting.

Measure region recall, false positives, leaked frames on annotated sequences, style similarity, latency and resource usage.

Include unit, integration and failure-injection tests; use pytest and deterministic seeds where appropriate.

Report untested games as untested.

Do not publish real streams during development.

Store fixture provenance and avoid personal data in Git.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
