"""Diagnostic logging. Engine code must never log OCR text or player names."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path


def setup_logging(log_dir: str | Path = "logs", level: int = logging.INFO) -> Path:
    path = Path(log_dir)
    path.mkdir(parents=True, exist_ok=True)
    logfile = path / "streamguard.log"
    root = logging.getLogger()
    root.setLevel(level)
    if not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in root.handlers):
        fh = logging.handlers.RotatingFileHandler(logfile, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root.addHandler(fh)
    # Third-party OCR libraries may log recognised text at debug/info level.
    for noisy in ("rapidocr", "RapidOCR", "onnxruntime"):
        logging.getLogger(noisy).setLevel(logging.ERROR)
    return logfile
