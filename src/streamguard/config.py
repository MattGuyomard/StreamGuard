"""Versioned application configuration (JSON).

Unknown keys are ignored (forward-compatible reads); a newer ``schema_version`` than the
code understands is rejected instead of being silently misread.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields, is_dataclass
from pathlib import Path
from typing import Any

from streamguard.core.errors import ConfigError

SCHEMA_VERSION = 1


@dataclass
class OcrConfig:
    backend: str = "rapidocr"
    min_confidence: float = 0.5
    use_gpu: bool = True  # DirectML when onnxruntime-directml is installed, else CPU (D038)
    # Longest side given to the detector. RapidOCR's default (2000) shrinks 1440p/4K frames and
    # loses small HUD text (scoreboards); 4096 keeps native resolution up to 4K (~+40 % time).
    max_side_len: int = 4096
    provider: str | None = None


@dataclass
class ProtectionConfig:
    default_mode: str = "numbered"
    placeholder_text: str = "<Joueur>"
    numbered_prefix: str = "Joueur"
    anonymous_text: str = "Anonyme"
    verify_with_ocr: bool = True  # re-read protected zones and fall back to opaque on a leak
    mask_padding_ratio: float = 0.15
    known_names: list[str] = field(default_factory=list)  # kept in memory/config only by user choice


@dataclass
class RenderConfig:
    font_dirs: list[str] = field(default_factory=lambda: ["assets/fonts"])
    use_system_fonts: bool = True
    match_fonts: bool = True


@dataclass
class PrivacyConfig:
    log_ocr_text: bool = False  # never enable for real sessions
    save_raw_captures: bool = False


@dataclass
class AppConfig:
    schema_version: int = SCHEMA_VERSION
    ocr: OcrConfig = field(default_factory=OcrConfig)
    protection: ProtectionConfig = field(default_factory=ProtectionConfig)
    render: RenderConfig = field(default_factory=RenderConfig)
    privacy: PrivacyConfig = field(default_factory=PrivacyConfig)


def _merge(obj: Any, data: dict) -> Any:
    for f in fields(obj):
        if f.name not in data:
            continue
        cur = getattr(obj, f.name)
        val = data[f.name]
        if is_dataclass(cur):
            if not isinstance(val, dict):
                raise ConfigError(f"section '{f.name}' must be an object")
            _merge(cur, val)
        else:
            setattr(obj, f.name, val)
    return obj


def load_config(path: str | os.PathLike[str]) -> AppConfig:
    p = Path(path)
    if not p.exists():
        return AppConfig()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ConfigError(f"cannot read configuration {p.name}: {exc.__class__.__name__}") from exc
    if not isinstance(data, dict):
        raise ConfigError("configuration root must be an object")
    version = data.get("schema_version", SCHEMA_VERSION)
    if not isinstance(version, int) or version > SCHEMA_VERSION or version < 1:
        raise ConfigError(f"unsupported configuration schema_version {version!r}")
    cfg = _merge(AppConfig(), data)
    cfg.schema_version = SCHEMA_VERSION
    return cfg


def save_config(cfg: AppConfig, path: str | os.PathLike[str]) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(asdict(cfg), indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
