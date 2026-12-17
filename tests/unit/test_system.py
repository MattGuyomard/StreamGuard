import sys

import pytest

from streamguard.system.backends import Mode, ProbeResult, choose, preference
from streamguard.system.hardware import GpuInfo, HardwareInfo, detect


def _hw(vendor=None, vram=8192, ram=16384):
    gpus = [GpuInfo("GPU", vendor, 0, vram, 0, False)] if vendor else []
    return HardwareInfo("Windows", "CPU", 8, ram, ram // 2, gpus, ["CPUExecutionProvider"])


@pytest.mark.skipif(sys.platform != "win32", reason="Windows inventory")
def test_detect_reports_cpu_ram_and_never_raises():
    hw = detect()
    assert hw.cpu_logical_cores >= 1 and hw.ram_total_mb > 0
    assert isinstance(hw.gpus, list) and isinstance(hw.errors, list)


def test_preference_depends_on_vendor_not_on_one_card():
    assert preference(_hw("NVIDIA"))[:2] == ["CUDAExecutionProvider", "DmlExecutionProvider"]
    assert preference(_hw("AMD"))[0] == "DmlExecutionProvider"
    assert preference(_hw("Intel"))[0] == "OpenVINOExecutionProvider"
    assert preference(_hw(None)) == ["CPUExecutionProvider"]


def test_choose_takes_the_first_engine_that_really_loads():
    probes = {"CUDAExecutionProvider": ProbeResult("CUDAExecutionProvider", False, reason="missing DLL"),
              "DmlExecutionProvider": ProbeResult("DmlExecutionProvider", True, 5.0),
              "CPUExecutionProvider": ProbeResult("CPUExecutionProvider", True, 1.0)}
    plan = choose(_hw("NVIDIA"), Mode.BALANCED, probes)
    assert plan.provider == "DmlExecutionProvider"
    assert plan.ocr_params == {"EngineConfig.onnxruntime.use_dml": True}


def test_cpu_only_is_announced_and_modes_never_drop_detection():
    probes = {"DmlExecutionProvider": ProbeResult("DmlExecutionProvider", False),
              "CPUExecutionProvider": ProbeResult("CPUExecutionProvider", True)}
    plans = [choose(_hw("AMD", ram=4096), m, probes) for m in Mode]
    assert all(p.provider == "CPUExecutionProvider" and p.warnings for p in plans)
    assert all(p.keyframe_interval <= 4 for p in plans)  # same detection floor in every mode
