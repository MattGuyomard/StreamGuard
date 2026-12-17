"""Hardware inventory, read-only and without administrator rights.

- GPUs and dedicated video memory: DXGI (``CreateDXGIFactory1`` / ``EnumAdapters1``), the same
  API Windows uses for its own adapter list; works for NVIDIA, AMD and Intel.
- RAM: ``GlobalMemoryStatusEx``. CPU: name read from the registry (read-only), core count.
- Inference engines: ONNX Runtime providers present in the installed wheel. Whether a provider
  really loads is checked separately by ``backends.probe`` (a provider can be listed and still
  fail, e.g. CUDA without its DLLs).

Nothing here changes the system. Every probe is best effort: a failure yields "unknown",
never an exception, so the application can always start and explain what it found.
"""

from __future__ import annotations

import ctypes
import logging
import os
import platform
import sys
from ctypes import wintypes
from dataclasses import asdict, dataclass, field

log = logging.getLogger(__name__)

VENDORS = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x1022: "AMD", 0x8086: "Intel", 0x1414: "Microsoft"}


@dataclass
class GpuInfo:
    name: str
    vendor: str
    vendor_id: int
    dedicated_vram_mb: int
    shared_memory_mb: int
    software: bool  # WARP / Basic Render Driver


@dataclass
class HardwareInfo:
    os: str
    cpu_name: str
    cpu_logical_cores: int
    ram_total_mb: int
    ram_available_mb: int
    gpus: list[GpuInfo] = field(default_factory=list)
    onnx_providers: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def main_gpu(self) -> GpuInfo | None:
        hw = [g for g in self.gpus if not g.software]
        return max(hw, key=lambda g: g.dedicated_vram_mb) if hw else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d["main_gpu"] = asdict(self.main_gpu) if self.main_gpu else None
        return d


# ---------------------------------------------------------------------------------- DXGI
class _GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8)]


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]


class _DXGI_ADAPTER_DESC1(ctypes.Structure):
    _fields_ = [("Description", ctypes.c_wchar * 128), ("VendorId", wintypes.UINT), ("DeviceId", wintypes.UINT),
                ("SubSysId", wintypes.UINT), ("Revision", wintypes.UINT), ("DedicatedVideoMemory", ctypes.c_size_t),
                ("DedicatedSystemMemory", ctypes.c_size_t), ("SharedSystemMemory", ctypes.c_size_t),
                ("AdapterLuid", _LUID), ("Flags", wintypes.UINT)]


_IID_IDXGIFactory1 = _GUID(0x770AAE78, 0xF26F, 0x4DBA, (ctypes.c_ubyte * 8)(0xA8, 0x29, 0x25, 0x3C, 0x83, 0xD1, 0xB3, 0x87))
_DXGI_ADAPTER_FLAG_SOFTWARE = 2
_DXGI_ERROR_NOT_FOUND = 0x887A0002


def _vcall(obj: ctypes.c_void_p, index: int, restype, *args_types):
    vtbl = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *args_types)(vtbl[index])


def process_vram_bytes() -> int | None:
    """Process-local DXGI segment usage on node 0 of each hardware adapter."""
    usage = []
    try:
        _gpus_dxgi(usage)
    except (OSError, AttributeError):
        return None
    return sum(usage) if usage else None


def _local_usage(adapter):
    iid = _GUID(0x645967A4, 0x1392, 0x4310,
                (ctypes.c_ubyte * 8)(0xa7, 0x98, 0x80, 0x53, 0xce, 0x3e, 0x93, 0xfd))
    obj = ctypes.c_void_p()
    query = _vcall(adapter, 0, ctypes.c_long, ctypes.POINTER(_GUID), ctypes.POINTER(ctypes.c_void_p))
    if query(adapter, ctypes.byref(iid), ctypes.byref(obj)) != 0:
        raise OSError("IDXGIAdapter3 unavailable")
    try:
        info = (ctypes.c_uint64 * 4)()  # budget, usage, available reservation, reservation
        read = _vcall(obj, 14, ctypes.c_long, wintypes.UINT, wintypes.UINT, ctypes.c_void_p)
        if read(obj, 0, 0, ctypes.byref(info)) != 0:
            raise OSError("QueryVideoMemoryInfo unavailable")
        return info[1]
    finally:
        _vcall(obj, 2, wintypes.ULONG)(obj)


def _gpus_dxgi(usage=None) -> list[GpuInfo]:
    dxgi = ctypes.WinDLL("dxgi")
    factory = ctypes.c_void_p()
    hr = dxgi.CreateDXGIFactory1(ctypes.byref(_IID_IDXGIFactory1), ctypes.byref(factory))
    if hr != 0:
        raise OSError(f"CreateDXGIFactory1 failed 0x{hr & 0xFFFFFFFF:08X}")
    out: list[GpuInfo] = []
    try:
        enum = _vcall(factory, 12, ctypes.c_long, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p))
        i = 0
        while i < 16:
            adapter = ctypes.c_void_p()
            hr = enum(factory, i, ctypes.byref(adapter))
            if (hr & 0xFFFFFFFF) == _DXGI_ERROR_NOT_FOUND or hr != 0:
                break
            try:
                desc = _DXGI_ADAPTER_DESC1()
                if _vcall(adapter, 10, ctypes.c_long, ctypes.POINTER(_DXGI_ADAPTER_DESC1))(adapter, ctypes.byref(desc)) == 0:
                    if usage is not None and not desc.Flags & _DXGI_ADAPTER_FLAG_SOFTWARE:
                        usage.append(_local_usage(adapter))
                    out.append(GpuInfo(desc.Description, VENDORS.get(desc.VendorId, f"0x{desc.VendorId:04X}"),
                                       desc.VendorId, desc.DedicatedVideoMemory // 2**20,
                                       desc.SharedSystemMemory // 2**20,
                                       bool(desc.Flags & _DXGI_ADAPTER_FLAG_SOFTWARE)))
            finally:
                _vcall(adapter, 2, wintypes.ULONG)(adapter)
            i += 1
    finally:
        _vcall(factory, 2, wintypes.ULONG)(factory)
    return out


# ---------------------------------------------------------------------------------- RAM / CPU
class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", wintypes.DWORD), ("dwMemoryLoad", wintypes.DWORD), ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _ram_mb() -> tuple[int, int]:
    st = _MEMORYSTATUSEX()
    st.dwLength = ctypes.sizeof(st)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
        raise OSError("GlobalMemoryStatusEx failed")
    return st.ullTotalPhys // 2**20, st.ullAvailPhys // 2**20


def _cpu_name() -> str:
    try:
        import winreg  # read-only access

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return str(winreg.QueryValueEx(k, "ProcessorNameString")[0]).strip()
    except OSError:
        return platform.processor() or "unknown"


def _onnx_providers() -> list[str]:
    try:
        import onnxruntime as ort

        return list(ort.get_available_providers())
    except Exception:  # noqa: BLE001
        return []


def detect() -> HardwareInfo:
    errors: list[str] = []
    total = avail = 0
    gpus: list[GpuInfo] = []
    if sys.platform == "win32":
        try:
            total, avail = _ram_mb()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"ram: {exc.__class__.__name__}")
        try:
            gpus = _gpus_dxgi()
        except Exception as exc:  # noqa: BLE001
            errors.append(f"gpu: {exc.__class__.__name__}")
        cpu = _cpu_name()
    else:
        cpu = platform.processor() or "unknown"
        errors.append("hardware inventory is implemented for Windows only")
    return HardwareInfo(f"{platform.system()} {platform.release()} ({platform.version()})", cpu,
                        os.cpu_count() or 1, int(total), int(avail), gpus, _onnx_providers(), errors)
