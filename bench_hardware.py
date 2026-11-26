"""Read local hardware facts without requiring extra software."""

import ctypes as C
from ctypes import wintypes as W
import json
import platform
import subprocess
from uuid import UUID


class MemoryStatus(C.Structure):
    """Represent the Windows MEMORYSTATUSEX structure."""

    _fields_ = [("length", W.DWORD), ("load", W.DWORD), *[
        (field, C.c_uint64) for field in (
            "total", "available", "page_total", "page_available", "virtual_total",
            "virtual_available", "virtual_extended",
        )
    ]]


class AdapterDescription(C.Structure):
    """Represent the DXGI_ADAPTER_DESC1 structure."""

    _fields_ = [
        ("name", C.c_wchar * 128), ("vendor", W.UINT), ("device", W.UINT),
        ("subsystem", W.UINT), ("revision", W.UINT), ("dedicated", C.c_size_t),
        ("dedicated_system", C.c_size_t), ("shared", C.c_size_t),
        ("luid_low", W.DWORD), ("luid_high", W.LONG), ("flags", W.UINT),
    ]


def _method(obj: C.c_void_p, slot: int, result: type, *args: type) -> C._CFuncPtr:
    """Resolve a COM method at its interface vtable slot."""
    table = C.cast(obj, C.POINTER(C.POINTER(C.c_void_p))).contents
    return C.WINFUNCTYPE(result, C.c_void_p, *args)(table[slot])


def windows_adapters() -> list[dict]:
    """Enumerate non-software DXGI adapters and their memory capacities."""
    factory_id = UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le
    guid = (C.c_ubyte * 16).from_buffer_copy(factory_id)
    create = C.WinDLL("dxgi.dll", winmode=0x800).CreateDXGIFactory1
    create.argtypes = (C.c_void_p, C.POINTER(C.c_void_p))
    create.restype = W.LONG
    factory = C.c_void_p()
    if create(C.byref(guid), C.byref(factory)) < 0:
        raise OSError("DXGI factory unavailable")
    rows = []
    try:
        # IDXGIFactory1::EnumAdapters1 and IUnknown::Release.
        enumerate_one = _method(factory, 12, W.LONG, W.UINT, C.POINTER(C.c_void_p))
        for index in range(64):
            adapter = C.c_void_p()
            result = enumerate_one(factory, index, C.byref(adapter))
            if result & 0xffffffff == 0x887a0002:  # DXGI_ERROR_NOT_FOUND
                break
            if result < 0:
                raise OSError("DXGI adapter enumeration failed")
            try:
                desc = AdapterDescription()
                # IDXGIAdapter1::GetDesc1. Ignore remote and software adapters.
                describe = _method(adapter, 10, W.LONG, C.POINTER(AdapterDescription))
                if describe(adapter, C.byref(desc)) < 0:
                    raise OSError("DXGI adapter description unavailable")
                if not desc.flags & 3:
                    rows.append({"name": desc.name.strip(), "dedicated_bytes": desc.dedicated,
                                 "shared_limit_bytes": desc.shared})
            finally:
                _method(adapter, 2, W.ULONG)(adapter)
        else:
            raise OSError("DXGI adapter enumeration did not finish")
    finally:
        _method(factory, 2, W.ULONG)(factory)
    return rows


def _macos_probe(*command: str, timeout: float) -> str | None:
    """Run a fixed macOS system query within a bounded wait."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", check=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _macos_hardware(record: dict) -> None:
    """Fill a Mac snapshot; leave live available memory and VRAM unreported."""
    sysctl = "/usr/sbin/sysctl"
    memory = _macos_probe(sysctl, "-n", "hw.memsize", timeout=1)
    if memory and memory.isascii() and memory.isdigit() and len(memory) <= 20:
        record["ram_total_bytes"] = int(memory) or None
    record["cpu"] = _macos_probe(sysctl, "-n", "machdep.cpu.brand_string", timeout=1)
    if record["architecture"] == "arm64" or _macos_probe(
        sysctl, "-n", "hw.optional.arm64", timeout=1
    ) == "1":
        record.update(architecture="arm64", memory_kind="unified")
    elif record["architecture"] in ("i386", "x86_64"):
        record["memory_kind"] = "system"

    raw = _macos_probe("/usr/sbin/system_profiler", "-json", "-detailLevel", "mini",
                       "SPDisplaysDataType", timeout=3)
    if not raw:
        return
    try:
        profile = json.loads(raw)
    except ValueError:
        return
    displays = profile.get("SPDisplaysDataType") if isinstance(profile, dict) else None
    if isinstance(displays, list):
        models = [entry.get("sppci_model") for entry in displays if isinstance(entry, dict)]
        names = dict.fromkeys(
            name.strip() for name in models if isinstance(name, str) and name.strip()
        )
        record["graphics"] = ", ".join(names) or None


def read_hardware() -> dict:
    """Return available host facts and preserve unavailable probes as null."""
    system = platform.system()
    record = {"system": system, "architecture": platform.machine(), "cpu": None,
              "ram_total_bytes": None, "ram_available_bytes": None, "adapters": None,
              "memory_kind": None, "graphics": None}
    if system == "Darwin":
        _macos_hardware(record)
        return record
    if system != "Windows":
        return record
    import winreg

    record["memory_kind"] = "system"
    try:
        key_path = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path) as key:
            record["cpu"] = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except OSError:
        pass
    memory = MemoryStatus(length=C.sizeof(MemoryStatus))
    status = C.WinDLL("kernel32.dll", winmode=0x800).GlobalMemoryStatusEx
    status.argtypes = (C.POINTER(MemoryStatus),)
    status.restype = W.BOOL
    if status(C.byref(memory)):
        record.update(ram_total_bytes=memory.total, ram_available_bytes=memory.available)
    try:
        record["adapters"] = windows_adapters()
    except OSError:
        pass
    return record
