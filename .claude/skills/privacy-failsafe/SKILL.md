---
name: privacy-failsafe
description: "Prevent accidental release of known sensitive regions and fail closed on uncertainty."
---

# Privacy Failsafe

## Workflow

Define states STARTING, PROTECTED, DEGRADED and BLOCKED.

Output only frames approved for configured policy; at startup, timeout, unknown scene, invalid mask or processing failure, output opaque protected regions or a safe slate when scope is unknown.

A last safe frame may be reused only with an explicit stale indicator and bounded duration.

Test raw-frame bypass, one-frame disclosures, scene cuts, reconnects and queue overflow.

Keep raw previews local, never log sensitive text or save raw captures by default.

Explain that unknown semantic leaks, visual landmarks and audio cannot be guaranteed covered.

Never claim zero leaks outside validated fixtures.

## Deliverable

Report changed files, actual verification commands/results, limitations and the next step. Do not invent benchmark or test results.
