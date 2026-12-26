"""
GPU hardware detection and installer for llama-cpp-python GPU backends.
Supports CUDA, Metal, Vulkan, ROCm.
"""

from __future__ import annotations
import shutil
import subprocess
import sys
import platform
from enum import Enum


class GpuBackend(str, Enum):
    NONE   = "none"
    CUDA   = "cuda"
    METAL  = "metal"
    VULKAN = "vulkan"
    ROCM   = "rocm"


def detect_hardware() -> dict:
    """
    Returns {
        "gpu_backend": GpuBackend,
        "gpu_name": str | None,
        "cuda_version": str | None,
        "platform": "windows"|"linux"|"darwin"
    }
    Detection order: NVIDIA (nvidia-smi) → Apple Metal → AMD ROCm → Vulkan.
    """
    plat = platform.system().lower()
    result = {"platform": plat, "gpu_name": None, "cuda_version": None, "gpu_backend": GpuBackend.NONE}

    # NVIDIA — nvidia-smi is the most reliable indicator
    nvidia_smi = shutil.which("nvidia-smi")
    if nvidia_smi:
        try:
            out = subprocess.check_output(
                [nvidia_smi, "--query-gpu=name", "--format=csv,noheader"],
                text=True, timeout=5,
            ).strip().splitlines()[0]
            result["gpu_name"] = out
        except Exception:
            pass
        try:
            nvcc = shutil.which("nvcc")
            if nvcc:
                ver = subprocess.check_output([nvcc, "--version"], text=True, timeout=5)
                import re
                m = re.search(r"release (\d+\.\d+)", ver)
                if m:
                    result["cuda_version"] = m.group(1)
        except Exception:
            pass
        if not result.get("cuda_version") and nvidia_smi:
            # Fallback: query CUDA version from nvidia-smi
            try:
                ver = subprocess.check_output(
                    [nvidia_smi, "--query-gpu=driver_version", "--format=csv,noheader"],
                    text=True, timeout=5,
                )
                # Driver version is not CUDA version, but better than nothing
                # We'll just note CUDA is present
                result["cuda_version"] = "12.x"  # approximate
            except Exception:
                pass
        result["gpu_backend"] = GpuBackend.CUDA

    # Apple Metal
    elif plat == "darwin":
        result["gpu_backend"] = GpuBackend.METAL
        try:
            import subprocess
            out = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True, timeout=5)
            result["gpu_name"] = out.strip()
        except Exception:
            result["gpu_name"] = "Apple Silicon / Metal"

    # AMD ROCm (Linux only)
    elif plat == "linux" and shutil.which("rocm-smi"):
        result["gpu_backend"] = GpuBackend.ROCM
        result["gpu_name"] = "AMD ROCm"

    # Vulkan fallback
    elif shutil.which("vulkaninfo"):
        result["gpu_backend"] = GpuBackend.VULKAN

    return result


# Wheel index URLs per CUDA version (from abetlen/llama-cpp-python releases)
_WHEEL_INDEXES = {
    GpuBackend.CUDA: {
        "12.4": "https://abetlen.github.io/llama-cpp-python/whl/cu124",
        "12.5": "https://abetlen.github.io/llama-cpp-python/whl/cu125",
        "12.6": "https://abetlen.github.io/llama-cpp-python/whl/cu126",
    },
}

_CMAKE_FLAGS = {
    GpuBackend.METAL:  {"CMAKE_ARGS": "-DLLAMA_METAL=on"},
    GpuBackend.VULKAN: {"CMAKE_ARGS": "-DGGML_VULKAN=1"},
    GpuBackend.ROCM:   {"CMAKE_ARGS": "-DGGML_HIPBLAS=on"},
}


def build_install_cmd(backend: GpuBackend, cuda_version: str | None = None) -> list[str] | None:
    """
    Returns a pip install command list, or None if the backend is unsupported/CPU-only.
    For CUDA: picks the closest pre-built wheel index URL.
    For other backends: returns cmake flags + pip build-from-source.
    """
    pkg = "llama-cpp-python"

    if backend == GpuBackend.CUDA:
        major = ".".join((cuda_version or "12.4").split(".")[:2])
        url = _WHEEL_INDEXES[GpuBackend.CUDA].get(major)
        if url is None:
            url = list(_WHEEL_INDEXES[GpuBackend.CUDA].values())[-1]
        return [sys.executable, "-m", "pip", "install", pkg, "--upgrade",
                "--extra-index-url", url, "--force-reinstall", "--no-cache-dir"]

    if backend in _CMAKE_FLAGS:
        env_key, env_val = list(_CMAKE_FLAGS[backend].items())[0]
        return [f"ENV:{env_key}={env_val}", sys.executable, "-m", "pip", "install",
                pkg, "--upgrade", "--force-reinstall", "--no-cache-dir"]

    return None
