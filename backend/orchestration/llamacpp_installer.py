"""
llama-cpp-python install manager — handles optional installation.

Supports:
- CPU version: pip install llama-cpp-python (lightweight)
- CUDA 12.x: pip install llama-cpp-python --extra-index-url <cuda-url>

CUDA wheels from: https://github.com/abetlen/llama-cpp-python/releases
"""

import asyncio
import importlib
import logging
import sys
from pathlib import Path
import subprocess
from enum import Enum

logger = logging.getLogger("novelflow.llamacpp_installer")


class CudaVariant(str, Enum):
    cpu = "cpu"
    cu121 = "cu121"  # CUDA 12.1
    cu124 = "cu124"  # CUDA 12.4
    cu126 = "cu126"  # CUDA 12.6
    rocm = "rocm"    # AMD ROCm


CUDA_INDEX_URLS = {
    CudaVariant.cpu: None,  # default PyPI (CPU-only wheel)
    CudaVariant.cu121: "https://abetlen.github.io/llama-cpp-python/whl/cu121",
    CudaVariant.cu124: "https://abetlen.github.io/llama-cpp-python/whl/cu124",
    CudaVariant.cu126: "https://abetlen.github.io/llama-cpp-python/whl/cu126",
    CudaVariant.rocm: "https://abetlen.github.io/llama-cpp-python/whl/rocm",
}

CUDA_LABELS = {
    CudaVariant.cpu: "CPU-only (~30MB, no GPU needed)",
    CudaVariant.cu121: "CUDA 12.1 (~80MB, NVIDIA GPU)",
    CudaVariant.cu124: "CUDA 12.4 (~80MB, NVIDIA GPU - recommended)",
    CudaVariant.cu126: "CUDA 12.6 (~80MB, NVIDIA GPU - latest)",
    CudaVariant.rocm: "ROCm (AMD GPU, Linux only)",
}


def is_installed() -> bool:
    """Check if llama-cpp-python is importable."""
    try:
        importlib.import_module("llama_cpp")
        return True
    except ImportError:
        return False


def get_version() -> str | None:
    """Get installed version."""
    try:
        mod = importlib.import_module("llama_cpp")
        return getattr(mod, "__version__", "installed")
    except ImportError:
        return None


async def install(variant: CudaVariant = CudaVariant.cpu) -> dict:
    """
    Install llama-cpp-python with the specified variant.

    Returns:
        {"success": bool, "variant": str, "message": str}
    """
    if is_installed():
        ver = get_version()
        return {
            "success": True,
            "variant": variant.value,
            "message": f"Already installed ({ver})",
        }

    index_url = CUDA_INDEX_URLS.get(variant)
    cmd = [sys.executable, "-m", "pip", "install", "llama-cpp-python"]

    if index_url:
        cmd.extend(["--extra-index-url", index_url])

    logger.info(f"Installing llama-cpp-python ({variant.value}): {' '.join(cmd)}")

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await proc.communicate()

        if proc.returncode == 0:
            # Verify import
            importlib.invalidate_caches()
            if is_installed():
                logger.info("llama-cpp-python installed successfully")
                return {
                    "success": True,
                    "variant": variant.value,
                    "message": f"Installed successfully ({variant.value})",
                }
            else:
                return {
                    "success": False,
                    "variant": variant.value,
                    "message": "Install reported success but import failed. Try restarting the backend.",
                }
        else:
            err = stderr.decode()[-500:] if stderr else "Unknown error"
            logger.error(f"Install failed: {err}")
            return {
                "success": False,
                "variant": variant.value,
                "message": f"Install failed: {err[-200:]}",
            }
    except Exception as e:
        logger.exception("Install error")
        return {
            "success": False,
            "variant": variant.value,
            "message": str(e),
        }


# ─── Model Download ──────────────────────────────────────────

PRESET_MODELS = {
    "qwen2.5-0.5b": {
        "name": "Qwen 2.5 0.5B Instruct (Q4_K_M)",
        "size_mb": 350,
        "url": "https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "filename": "qwen2.5-0.5b-instruct-q4_k_m.gguf",
        "description": "Ultra-light model for assistant chatbot. Runs on CPU with ~512MB RAM.",
    },
    "qwen2.5-1.5b": {
        "name": "Qwen 2.5 1.5B Instruct (Q4_K_M)",
        "size_mb": 980,
        "url": "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "filename": "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        "description": "Lightweight model for quick analysis tasks.",
    },
    "qwen2.5-3b": {
        "name": "Qwen 2.5 3B Instruct (Q4_K_M)",
        "size_mb": 1900,
        "url": "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
        "filename": "qwen2.5-3b-instruct-q4_k_m.gguf",
        "description": "Good all-around model for Director role.",
    },
}

DEFAULT_MODELS_DIR = Path(__file__).parent.parent / "models"


async def download_model(model_id: str, target_dir: str | None = None) -> dict:
    """Download a preset GGUF model from HuggingFace."""
    preset = PRESET_MODELS.get(model_id)
    if not preset:
        return {"success": False, "message": f"Unknown model: {model_id}"}

    dest = Path(target_dir or DEFAULT_MODELS_DIR)
    dest.mkdir(parents=True, exist_ok=True)
    dest_file = dest / preset["filename"]

    if dest_file.exists():
        return {"success": True, "message": f"Already downloaded: {dest_file}", "path": str(dest_file)}

    import httpx
    logger.info(f"Downloading {preset['name']} from {preset['url']}")
    try:
        async with httpx.AsyncClient(timeout=300.0, follow_redirects=True) as client:
            async with client.stream("GET", preset["url"]) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length", 0))
                downloaded = 0
                with open(dest_file, "wb") as f:
                    async for chunk in resp.aiter_bytes(chunk_size=8192):
                        f.write(chunk)
                        downloaded += len(chunk)
                        if total and downloaded % (1024 * 256) == 0:
                            pct = int(downloaded * 100 / total)
                            logger.debug(f"Downloaded {downloaded}/{total} ({pct}%)")
        logger.info(f"Downloaded {preset['name']} to {dest_file}")
        return {"success": True, "message": f"Downloaded {preset['name']}", "path": str(dest_file),
                "size": dest_file.stat().st_size, "model_id": model_id}
    except Exception as e:
        logger.exception(f"Download failed for {model_id}")
        if dest_file.exists():
            dest_file.unlink()
        return {"success": False, "message": f"Download failed: {e}"}


def list_downloaded_models(target_dir: str | None = None) -> list[dict]:
    """Scan models directory for GGUF files already on disk.

    Returns list of {"name": str, "path": str, "size_mb": float}.
    """
    dest = Path(target_dir) if target_dir else DEFAULT_MODELS_DIR
    if not dest.exists():
        return []
    models = []
    for f in sorted(dest.glob("*.gguf")):
        size_bytes = f.stat().st_size
        models.append({
            "name": f.stem,
            "path": str(f.resolve()),
            "size_mb": round(size_bytes / (1024 * 1024), 1),
        })
    return models
