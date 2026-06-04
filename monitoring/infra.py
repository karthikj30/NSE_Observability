"""Host infrastructure metrics — background sampler aligned with Task Manager."""

from __future__ import annotations

import copy
import platform
import shutil
import subprocess
import threading
import time
from typing import Any

_LOCK = threading.Lock()
_CACHE: dict[str, Any] = {
    "gpu_usage_percent": 0.0,
    "gpu_memory_percent": 0.0,
    "gpu_temp_celsius": 0.0,
    "cpu_usage_percent": 0.0,
    "ram_usage_percent": 0.0,
    "source": "starting",
    "updated_at": 0.0,
}
_SAMPLER_THREAD: threading.Thread | None = None
_NVML_INIT = False


def _win_no_window() -> int:
    return getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _read_windows_perf() -> dict[str, float] | None:
    """CPU = % Processor Time, RAM = physical used %, GPU = max 3D engine (like Task Manager)."""
    if platform.system() != "Windows":
        return None
    script = r"""
$ErrorActionPreference = 'SilentlyContinue'
$cpu = [math]::Round((Get-Counter '\Processor(_Total)\% Processor Time').CounterSamples[0].CookedValue, 1)
$os = Get-CimInstance Win32_OperatingSystem
$ram = [math]::Round((1 - $os.FreePhysicalMemory / $os.TotalVisibleMemorySize) * 100, 1)
$gpu = 0.0
$g = Get-Counter '\GPU Engine(*engtype_3D)\Utilization Percentage'
if ($g) { $gpu = [math]::Round(($g.CounterSamples | Measure-Object CookedValue -Maximum).Maximum, 1) }
"$cpu|$ram|$gpu"
"""
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", script],
            text=True,
            timeout=8,
            creationflags=_win_no_window(),
        ).strip()
        cpu_s, ram_s, gpu_s = out.split("|", 2)
        return {
            "cpu_usage_percent": float(cpu_s),
            "ram_usage_percent": float(ram_s),
            "gpu_usage_percent_windows": float(gpu_s),
        }
    except Exception:
        return None


def _read_psutil_quick() -> dict[str, float] | None:
    try:
        import psutil
    except ImportError:
        return None
    try:
        return {
            "cpu_usage_percent": round(psutil.cpu_percent(interval=0.2), 1),
            "ram_usage_percent": round(psutil.virtual_memory().percent, 1),
        }
    except Exception:
        return None


def _read_nvidia() -> dict[str, float] | None:
    global _NVML_INIT
    try:
        import pynvml

        if not _NVML_INIT:
            pynvml.nvmlInit()
            _NVML_INIT = True
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        util = pynvml.nvmlDeviceGetUtilizationRates(handle)
        mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
        temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
        return {
            "gpu_usage_percent": float(util.gpu),
            "gpu_memory_percent": round(100.0 * mem.used / max(mem.total, 1), 1),
            "gpu_temp_celsius": float(temp),
        }
    except Exception:
        pass

    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.check_output(
            [
                exe,
                "--query-gpu=utilization.gpu,utilization.memory,temperature.gpu,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=3,
            creationflags=_win_no_window(),
        )
        line = out.strip().splitlines()[0]
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5:
            return None
        used, total = float(parts[3]), float(parts[4])
        return {
            "gpu_usage_percent": float(parts[0]),
            "gpu_memory_percent": round(100.0 * used / max(total, 1), 1),
            "gpu_temp_celsius": float(parts[2]),
        }
    except Exception:
        return None


def _collect_sample() -> dict[str, Any]:
    sources: list[str] = []
    cpu = 0.0
    ram = 0.0
    gpu_win = 0.0

    win = _read_windows_perf()
    if win:
        cpu = win["cpu_usage_percent"]
        ram = win["ram_usage_percent"]
        gpu_win = win.get("gpu_usage_percent_windows", 0.0)
        sources.append("windows")

    if cpu == 0.0 or ram == 0.0:
        psu = _read_psutil_quick()
        if psu:
            if cpu == 0.0:
                cpu = psu["cpu_usage_percent"]
            if ram == 0.0:
                ram = psu["ram_usage_percent"]
            if "psutil" not in sources:
                sources.append("psutil")

    gpu = _read_nvidia() or {}
    gpu_pct = round(max(float(gpu.get("gpu_usage_percent", 0) or 0), gpu_win), 1)
    if gpu:
        sources.append("nvidia")

    return {
        "cpu_usage_percent": cpu,
        "ram_usage_percent": ram,
        "gpu_usage_percent": gpu_pct,
        "gpu_memory_percent": float(gpu.get("gpu_memory_percent", 0) or 0),
        "gpu_temp_celsius": float(gpu.get("gpu_temp_celsius", 0) or 0),
        "source": "+".join(sources) if sources else "host",
        "updated_at": time.time(),
    }


def _sampler_loop() -> None:
    while True:
        try:
            snap = _collect_sample()
            with _LOCK:
                _CACHE.clear()
                _CACHE.update(snap)
        except Exception:
            pass
        time.sleep(1.0)


def ensure_sampler_running() -> None:
    global _SAMPLER_THREAD
    if _SAMPLER_THREAD and _SAMPLER_THREAD.is_alive():
        return
    try:
        snap = _collect_sample()
        with _LOCK:
            _CACHE.update(snap)
    except Exception:
        pass
    _SAMPLER_THREAD = threading.Thread(target=_sampler_loop, name="infra-sampler", daemon=True)
    _SAMPLER_THREAD.start()


def read_infra_metrics() -> dict[str, float]:
    """Cached sample; refreshed ~every 1s (+ initial sync prime on startup)."""
    ensure_sampler_running()
    with _LOCK:
        age = time.time() - float(_CACHE.get("updated_at") or 0)
        stale = age > 2.0 or float(_CACHE.get("cpu_usage_percent") or 0) == 0
    if stale:
        try:
            snap = _collect_sample()
            with _LOCK:
                _CACHE.update(snap)
        except Exception:
            pass
    with _LOCK:
        return copy.copy(_CACHE)  # type: ignore[return-value]
