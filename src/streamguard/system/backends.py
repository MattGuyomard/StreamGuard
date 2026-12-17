"""Inference engine selection and the three user modes.

``probe`` checks that an ONNX Runtime provider really runs (a provider listed by the wheel can
still fail to load, e.g. CUDA without its DLLs): it opens the bundled OCR detection model with
that provider alone and runs it once. ``choose`` returns the fastest engine that passed, in a
preference order that depends on the GPU vendor, never on one specific card.

Modes change cost and look, never the detection that protects the stream: every mode keeps
the same OCR cadence floor, verification and look-ahead. If a PC cannot keep that floor, the
engine masks (fail closed) and the UI says the configuration is insufficient (D048).
"""

from __future__ import annotations

import enum
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from streamguard.system.hardware import HardwareInfo

log = logging.getLogger(__name__)

# ONNX Runtime provider -> RapidOCR engine parameter enabling it
PROVIDERS = {
    "TensorrtExecutionProvider": None,  # not wired in RapidOCR yet: probed and reported only
    "CUDAExecutionProvider": "EngineConfig.onnxruntime.use_cuda",
    "DmlExecutionProvider": "EngineConfig.onnxruntime.use_dml",
    "OpenVINOExecutionProvider": None,  # RapidOCR uses the separate openvino engine
    "CPUExecutionProvider": None,
}


class Mode(enum.Enum):
    PERFORMANCE = "performance"
    BALANCED = "balanced"
    QUALITY = "quality"


@dataclass
class ProbeResult:
    provider: str
    ok: bool
    ms: float = 0.0
    reason: str = ""


@dataclass
class EnginePlan:
    provider: str
    ocr_params: dict
    mode: Mode
    keyframe_interval: int
    lookahead_frames: int
    shared_column_style: bool
    render_quality: str  # "full" | "fast"
    probes: list[ProbeResult] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _det_model() -> Path | None:
    try:
        import rapidocr

        models = Path(rapidocr.__file__).parent / "models"
        found = sorted(models.glob("*det*.onnx"))
        return found[0] if found else None
    except Exception:  # noqa: BLE001
        return None


def probe(provider: str, model: Path | None = None) -> ProbeResult:
    """Open the OCR detection model with ``provider`` only and run it once."""
    model = model or _det_model()
    if model is None:
        return ProbeResult(provider, False, reason="no model to probe")
    try:
        import onnxruntime as ort

        if provider == "CUDAExecutionProvider" and provider in ort.get_available_providers():
            ort.preload_dlls()
        if provider not in ort.get_available_providers():
            return ProbeResult(provider, False, reason="not in this onnxruntime build")
        so = ort.SessionOptions()
        so.log_severity_level = 3
        sess = ort.InferenceSession(str(model), so, providers=[provider])
        if sess.get_providers()[0] != provider:
            return ProbeResult(provider, False, reason="fell back to " + sess.get_providers()[0])
        inp = sess.get_inputs()[0]
        x = np.zeros((1, 3, 64, 64), np.float32)
        t = time.perf_counter()
        sess.run(None, {inp.name: x})
        return ProbeResult(provider, True, round((time.perf_counter() - t) * 1000, 1))
    except Exception as exc:  # noqa: BLE001 - any failure means "not usable here"
        return ProbeResult(provider, False, reason=f"{exc.__class__.__name__}: {str(exc)[:120]}")


def preference(hw: HardwareInfo) -> list[str]:
    gpu = hw.main_gpu
    order: list[str] = []
    if gpu is not None and gpu.vendor == "NVIDIA":
        order += ["CUDAExecutionProvider", "DmlExecutionProvider"]
    elif gpu is not None and gpu.vendor == "Intel":
        order += ["OpenVINOExecutionProvider", "DmlExecutionProvider"]
    elif gpu is not None:
        order += ["DmlExecutionProvider"]
    order.append("CPUExecutionProvider")
    return order


def choose(hw: HardwareInfo, mode: Mode = Mode.BALANCED, probes: dict[str, ProbeResult] | None = None) -> EnginePlan:
    probes = dict(probes or {})
    chosen = "CPUExecutionProvider"
    for p in preference(hw):
        if PROVIDERS.get(p) is None and p != "CPUExecutionProvider":
            continue  # not wired into the OCR engine yet
        r = probes.get(p) or probe(p)
        probes[p] = r
        if r.ok:
            chosen = p
            break
    params = {PROVIDERS[chosen]: True} if PROVIDERS.get(chosen) else {}
    warnings: list[str] = []
    gpu = hw.main_gpu
    if chosen == "CPUExecutionProvider":
        warnings.append("Aucune accélération GPU utilisable : protection sur le processeur, plus lente.")
    if hw.ram_total_mb and hw.ram_total_mb < 8 * 1024:
        warnings.append("Moins de 8 Go de RAM : le tampon d'anticipation est réduit.")
    lookahead = 30 if (hw.ram_total_mb or 0) >= 8 * 1024 else 10
    plan = {
        Mode.PERFORMANCE: dict(keyframe_interval=4, shared_column_style=True, render_quality="fast"),
        Mode.BALANCED: dict(keyframe_interval=4, shared_column_style=True, render_quality="full"),
        Mode.QUALITY: dict(keyframe_interval=2, shared_column_style=True, render_quality="full"),
    }[mode]
    if gpu is not None and gpu.dedicated_vram_mb and gpu.dedicated_vram_mb < 2048 and chosen != "CPUExecutionProvider":
        warnings.append("Moins de 2 Go de mémoire vidéo : le jeu et StreamGuard se partagent peu de mémoire.")
    return EnginePlan(chosen, params, mode, lookahead_frames=lookahead, probes=list(probes.values()),
                      warnings=warnings, **plan)
