"""Prerequisite check: ``python -m streamguard.selfcheck``. Exit code 0 = ready."""

from __future__ import annotations

import sys
import time


def main() -> int:
    ok = True

    def line(status: str, what: str, detail: str = "") -> None:
        print(f"[{status:^4}] {what}{(' - ' + detail) if detail else ''}")

    if sys.version_info[:2] < (3, 12) or sys.version_info[:2] >= (3, 15):
        line("FAIL", "Python", f"{sys.version.split()[0]} (3.12-3.14 attendu)")
        ok = False
    else:
        line("OK", "Python", sys.version.split()[0])
    for mod in ("numpy", "cv2", "PIL", "onnxruntime", "rapidocr", "PySide6.QtWidgets"):
        try:
            __import__(mod)
            line("OK", f"module {mod}")
        except Exception as exc:  # noqa: BLE001
            line("FAIL", f"module {mod}", exc.__class__.__name__)
            ok = False
    try:
        from streamguard.style.fonts import FontLibrary

        n = len(FontLibrary.discover(["assets/fonts"]).candidates)
        line("OK" if n else "WARN", "polices locales", f"{n} disponible(s)")
    except Exception as exc:  # noqa: BLE001
        line("FAIL", "polices", exc.__class__.__name__)
        ok = False
    try:
        from streamguard.ocr.rapidocr_backend import RapidOcrBackend

        t = time.perf_counter()
        RapidOcrBackend().warmup()
        line("OK", "OCR local (RapidOCR / ONNX Runtime CPU)", f"chargé en {(time.perf_counter() - t) * 1000:.0f} ms")
    except Exception as exc:  # noqa: BLE001
        line("FAIL", "OCR local", exc.__class__.__name__)
        ok = False
    print("Prêt." if ok else "Des prérequis manquent : relancez setup.bat.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
