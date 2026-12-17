---
name: ocr-intelligence
description: "Implement local OCR and classify sensitive game text with measured accuracy."
---

# Ocr Intelligence

## Workflow

Use a replaceable OCR interface returning text, polygon, confidence and frame ID.

Benchmark PaddleOCR or another licensed local backend on crops before choosing; pin compatible dependencies.

Preserve Unicode, handle scaling, outlines and low contrast.

Classify using context, position, user rules and confidence; do not assume every string is a username.

Generate session-local aliases without writing original names to logs.

Track newly appearing text; stale OCR results cannot certify new frames.

Measure detection recall, false positives and recognition error on annotated examples.

Route uncertainty to privacy-failsafe.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
