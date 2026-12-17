"""Fail-closed helpers.

Rules (see docs/ARCHITECTURE.md):
* a region that cannot be cleanly replaced becomes an opaque block (zone is known);
* when the scope is unknown (pipeline failure) the whole output becomes a neutral slate;
* the original frame is never returned as a "protected" result.
"""

from __future__ import annotations

from enum import Enum

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SLATE_BGR = (32, 28, 26)
OPAQUE_BGR = (38, 34, 32)


class RegionStatus(str, Enum):
    REPLACED = "replaced"  # original removed, replacement text rendered, verification passed
    MASKED = "masked"  # opaque block requested by the user (mask mode)
    OPAQUE_FALLBACK = "opaque_fallback"  # engine could not guarantee a clean replacement
    FAILED = "failed"  # region failed and could not be located: whole output blocked


class OutputState(str, Enum):
    PROTECTED = "protected"  # all selected regions handled
    DEGRADED = "degraded"  # at least one region fell back to opaque protection
    BLOCKED = "blocked"  # safe slate shown instead of the frame
    UNPROTECTED_BY_USER = "no_selection"  # nothing selected: output equals input by user choice


def safe_slate(size: tuple[int, int], message: str = "StreamGuard - protection active") -> np.ndarray:
    """Neutral image of ``size`` = (width, height). Contains no pixel of the source."""
    w, h = size
    img = Image.new("RGB", (max(1, w), max(1, h)), SLATE_BGR[::-1])
    if w >= 160 and h >= 40:
        d = ImageDraw.Draw(img)
        try:
            font = ImageFont.load_default(size=max(12, h // 24))
        except TypeError:  # pragma: no cover - old Pillow
            font = ImageFont.load_default()
        l, t, r, b = d.textbbox((0, 0), message, font=font)
        d.text(((w - (r - l)) // 2, (h - (b - t)) // 2), message, font=font, fill=(150, 156, 166))
    return np.asarray(img)[:, :, ::-1].copy()
