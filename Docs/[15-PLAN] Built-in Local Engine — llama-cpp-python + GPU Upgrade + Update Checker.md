# [PLAN] Built-in Local Engine — llama-cpp-python + GPU Upgrade + Update Checker

**Status**: Ready for phased implementation
**Scope**: Ship llama-cpp-python as a zero-setup built-in LLM provider alongside Ollama. Add GPU upgrade button (CUDA/Metal/Vulkan) and an update notification system tracking llama-cpp-python (PyPI) + llama.cpp upstream (GitHub).
**Target executor**: Main (Claude Sonnet).
**Phasing**: 3 batches. A: LlamaCppProvider core. B: GPU installer + hardware detection. C: Update checker + UI notifications.
**Test gate**: `npx tsc --noEmit` clean + `python -m pytest tests/ -q` (117+) after each batch.

---

## 0. Why (problem statement)

| Problem | This plan's fix |
|---|---|
| Local mode requires Ollama pre-installed | LlamaCppProvider loads GGUF directly in Python — zero extra install |
| No GPU acceleration without Ollama | One-click GPU upgrade: pip reinstall with CUDA/Metal/Vulkan wheel |
| No visibility into engine updates | Background checker tracks PyPI + GitHub, pushes WS notification |
| User can't see what version is running | Settings panel shows installed version, available version, GPU status |

---

## 1. Provider chain (unchanged contract)

```
ai_provider.py priority order (unchanged):
  1. API provider  (Claude / GPT / Gemini)
  2. OllamaProvider
  3. LlamaCppProvider  ← NEW — fallback if Ollama not running
```

`LlamaCppProvider` is **opt-in by model path**: if `config.json["local_model_path"]` is set and the file exists, the provider activates. Otherwise the chain falls through to Ollama as today.

---

## 2. Batch A — LlamaCppProvider core

### 2.1 New files

```
backend/local_engine/
  __init__.py          ← exports LlamaCppProvider, is_available()
  llama_provider.py    ← provider class
```

### 2.2 `llama_provider.py`

```python
from __future__ import annotations
import asyncio
from functools import partial
from pathlib import Path

_llama_module = None  # lazy import — only load when first used

def _import_llama():
    global _llama_module
    if _llama_module is None:
        try:
            import llama_cpp
            _llama_module = llama_cpp
        except ImportError:
            _llama_module = None
    return _llama_module


def is_available() -> bool:
    return _import_llama() is not None


class LlamaCppProvider:
    """
    Wraps llama-cpp-python for synchronous GGUF inference called from async context.
    All blocking calls run in a thread executor — never on the event loop.
    """

    def __init__(self, model_path: str, n_ctx: int = 8192, n_gpu_layers: int = 0):
        lc = _import_llama()
        if lc is None:
            raise RuntimeError("llama-cpp-python not installed")
        self._llm = lc.Llama(
            model_path=model_path,
            n_ctx=n_ctx,
            n_gpu_layers=n_gpu_layers,  # 0 = CPU; -1 = all layers on GPU
            verbose=False,
        )

    async def generate(self, prompt: str, max_tokens: int = 2048, json_mode: bool = False) -> str:
        loop = asyncio.get_event_loop()
        kwargs: dict = {
            "max_tokens": max_tokens,
            "temperature": 0.3,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        messages = [{"role": "user", "content": prompt}]
        fn = partial(self._llm.create_chat_completion, messages=messages, **kwargs)
        result = await loop.run_in_executor(None, fn)
        return result["choices"][0]["message"]["content"]

    async def generate_structured(self, prompt: str, max_tokens: int = 1024) -> str:
        return await self.generate(prompt, max_tokens=max_tokens, json_mode=True)
```

### 2.3 Wire into `director/ai_provider.py`

Add `LlamaCppProvider` as a third branch in the provider factory:

```python
# In get_provider() factory function:
if provider_type == "llamacpp":
    from local_engine import LlamaCppProvider, is_available
    if not is_available():
        raise RuntimeError("llama-cpp-python not installed. Install it or use Ollama.")
    model_path = config.get("local_model_path", "")
    n_gpu_layers = config.get("local_gpu_layers", 0)
    return LlamaCppProvider(model_path=model_path, n_gpu_layers=n_gpu_layers)
```

### 2.4 `config.json` new fields

```json
{
  "local_provider": "llamacpp",
  "local_model_path": "/path/to/qwen3-4b-q4_k_m.gguf",
  "local_gpu_layers": 0,
  "local_n_ctx": 8192
}
```

### 2.5 `requirements.txt`

```
llama-cpp-python>=0.3.0
```

CPU-only pre-built wheel — installs without compilation on Windows/Mac/Linux.

### 2.6 Acceptance — Batch A

```bash
cd backend && python -m pytest tests/ -q    # 117+ pass
python -c "from local_engine import is_available; print(is_available())"  # True
# Manual: set local_model_path to any .gguf, call /api/translate one chunk → result returned
```

---

## 3. Batch B — GPU installer + hardware detection

### 3.1 New file: `backend/local_engine/gpu_installer.py`

```python
import subprocess
import sys
import platform
import shutil
from enum import Enum

class GpuBackend(str, Enum):
    NONE    = "none"
    CUDA    = "cuda"
    METAL   = "metal"
    VULKAN  = "vulkan"
    ROCM    = "rocm"


def detect_hardware() -> dict:
    """
    Returns {
        "gpu_backend": GpuBackend,
        "gpu_name": str | None,
        "cuda_version": str | None,
        "platform": "windows"|"linux"|"darwin"
    }
    """
    plat = platform.system().lower()
    result = {"platform": plat, "gpu_name": None, "cuda_version": None, "gpu_backend": GpuBackend.NONE}

    # NVIDIA
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                text=True, timeout=5
            ).strip().splitlines()[0]
            result["gpu_name"] = out
        except Exception:
            pass
        # CUDA version from nvcc or nvidia-smi
        if shutil.which("nvcc"):
            try:
                ver = subprocess.check_output(["nvcc", "--version"], text=True, timeout=5)
                import re
                m = re.search(r"release (\d+\.\d+)", ver)
                if m:
                    result["cuda_version"] = m.group(1)
            except Exception:
                pass
        result["gpu_backend"] = GpuBackend.CUDA

    # Apple Metal
    elif plat == "darwin":
        result["gpu_backend"] = GpuBackend.METAL
        result["gpu_name"] = "Apple Silicon / Metal"

    # AMD ROCm (Linux only)
    elif plat == "linux" and shutil.which("rocm-smi"):
        result["gpu_backend"] = GpuBackend.ROCM
        result["gpu_name"] = "AMD ROCm"

    # Vulkan fallback
    elif shutil.which("vulkaninfo"):
        result["gpu_backend"] = GpuBackend.VULKAN

    return result


# Wheel index URLs per backend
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
    """Returns a pip install command list, or None if unsupported."""
    pkg = "llama-cpp-python"

    if backend == GpuBackend.CUDA:
        # Pick closest CUDA wheel version
        major = (cuda_version or "12.4").rsplit(".", 1)[0] + ".4"
        url = _WHEEL_INDEXES[GpuBackend.CUDA].get(major) or list(_WHEEL_INDEXES[GpuBackend.CUDA].values())[-1]
        return [sys.executable, "-m", "pip", "install", pkg, "--upgrade",
                "--extra-index-url", url, "--force-reinstall", "--no-cache-dir"]

    if backend in _CMAKE_FLAGS:
        import os
        env_key, env_val = list(_CMAKE_FLAGS[backend].items())[0]
        # Return env override + pip build-from-source
        return [f"ENV:{env_key}={env_val}", sys.executable, "-m", "pip", "install",
                pkg, "--upgrade", "--force-reinstall", "--no-cache-dir"]

    return None
```

### 3.2 New API endpoint: `POST /api/engine/install-gpu`

In `api/router.py`:

```python
@router.post("/api/engine/install-gpu")
async def install_gpu_engine(background_tasks: BackgroundTasks):
    """Detect GPU, run pip install with correct wheel/cmake flags, stream progress via WS."""
    from local_engine.gpu_installer import detect_hardware, build_install_cmd
    hw = detect_hardware()
    cmd = build_install_cmd(hw["gpu_backend"], hw.get("cuda_version"))
    if cmd is None:
        return {"status": "unsupported", "message": "No supported GPU backend detected."}
    background_tasks.add_task(_run_gpu_install, cmd, hw)
    return {"status": "started", "hardware": hw}


async def _run_gpu_install(cmd: list[str], hw: dict):
    """Run pip install as subprocess, stream each line via WS."""
    import subprocess, asyncio, json
    env_overrides = {}
    real_cmd = []
    for part in cmd:
        if part.startswith("ENV:"):
            k, v = part[4:].split("=", 1)
            env_overrides[k] = v
        else:
            real_cmd.append(part)

    import os
    env = {**os.environ, **env_overrides}

    proc = await asyncio.create_subprocess_exec(
        *real_cmd, env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
    )
    async for line in proc.stdout:
        await _ws_broadcast({"type": "engine:install_log", "line": line.decode().rstrip()})
    await proc.wait()
    status = "success" if proc.returncode == 0 else "failed"
    await _ws_broadcast({"type": "engine:install_done", "status": status, "hardware": hw})
```

### 3.3 New API endpoint: `GET /api/engine/hardware`

```python
@router.get("/api/engine/hardware")
async def get_hardware():
    from local_engine.gpu_installer import detect_hardware
    from local_engine import is_available
    import importlib.metadata
    version = None
    try:
        version = importlib.metadata.version("llama-cpp-python")
    except Exception:
        pass
    return {
        "llama_cpp_installed": is_available(),
        "llama_cpp_version": version,
        **detect_hardware(),
    }
```

### 3.4 Frontend: GPU upgrade panel (Settings page)

New section in Settings:

```
Local Engine
─────────────────────────────────────────────
llama-cpp-python 0.3.4   [CPU]   ✓ installed

Detected: NVIDIA RTX 3060  (CUDA 12.4)
[⬇ Install CUDA acceleration]

─── Other backends ───
○ Metal (Mac only)
○ Vulkan (AMD / Intel GPU)
○ ROCm (AMD Linux)

[Install selected]
```

On click → POST `/api/engine/install-gpu` → WS stream log → show terminal-style output inline → "✓ CUDA enabled. Restart to apply."

After install, backend auto-sets `local_gpu_layers: -1` in config.

### 3.5 Acceptance — Batch B

```bash
GET /api/engine/hardware  → {llama_cpp_installed: true, gpu_backend: "cuda"|"none", ...}
# GPU install: POST /api/engine/install-gpu → WS log streams → engine:install_done received
npx tsc --noEmit    # clean
python -m pytest tests/ -q    # 117+ pass
```

---

## 4. Batch C — Update checker + UI notifications

### 4.1 `backend/local_engine/version_checker.py`

```python
import asyncio
import json
import time
from pathlib import Path

_CACHE_FILE = Path(__file__).parent.parent / "data" / "engine_update_cache.json"
_CACHE_TTL = 86400  # 24 hours

_PYPI_URL   = "https://pypi.org/pypi/llama-cpp-python/json"
_GITHUB_URL = "https://api.github.com/repos/ggerganov/llama.cpp/releases/latest"


async def check_updates() -> dict:
    """
    Returns {
        "pypi_latest": "0.3.x",
        "installed": "0.3.y",
        "pypi_update_available": bool,
        "llama_cpp_latest_tag": "bXXXX",
        "llama_cpp_latest_notes": str,
        "checked_at": int (unix ts)
    }
    Reads from cache if fresh; fetches otherwise.
    """
    cache = _load_cache()
    if cache and time.time() - cache.get("checked_at", 0) < _CACHE_TTL:
        return cache

    import importlib.metadata, httpx
    installed = None
    try:
        installed = importlib.metadata.version("llama-cpp-python")
    except Exception:
        pass

    result: dict = {"installed": installed, "checked_at": int(time.time())}

    async with httpx.AsyncClient(timeout=10) as client:
        # PyPI check
        try:
            r = await client.get(_PYPI_URL)
            data = r.json()
            latest = data["info"]["version"]
            result["pypi_latest"] = latest
            result["pypi_update_available"] = (
                installed is not None and _version_gt(latest, installed)
            )
        except Exception:
            result["pypi_latest"] = None
            result["pypi_update_available"] = False

        # GitHub llama.cpp upstream check
        try:
            r = await client.get(_GITHUB_URL, headers={"Accept": "application/vnd.github+json"})
            rel = r.json()
            result["llama_cpp_latest_tag"] = rel.get("tag_name")
            body = rel.get("body", "")
            # Extract first 3 lines of release notes
            notes = "\n".join(line for line in body.splitlines()[:3] if line.strip())
            result["llama_cpp_latest_notes"] = notes
        except Exception:
            result["llama_cpp_latest_tag"] = None
            result["llama_cpp_latest_notes"] = None

    _save_cache(result)
    return result


def _version_gt(a: str, b: str) -> bool:
    """True if version a > b (simple numeric comparison)."""
    try:
        from packaging.version import Version
        return Version(a) > Version(b)
    except Exception:
        return a != b


def _load_cache() -> dict | None:
    try:
        return json.loads(_CACHE_FILE.read_text())
    except Exception:
        return None


def _save_cache(data: dict):
    try:
        _CACHE_FILE.write_text(json.dumps(data, indent=2))
    except Exception:
        pass
```

### 4.2 Startup hook in `main.py`

```python
@app.on_event("startup")
async def startup_check_engine_updates():
    from local_engine.version_checker import check_updates
    result = await check_updates()
    if result.get("pypi_update_available"):
        logger.info(
            f"llama-cpp-python update available: {result['installed']} → {result['pypi_latest']}"
        )
```

### 4.3 New API endpoint: `GET /api/engine/updates`

```python
@router.get("/api/engine/updates")
async def get_engine_updates():
    from local_engine.version_checker import check_updates
    return await check_updates()
```

### 4.4 Frontend notification

In `App.tsx`, on app load call `GET /api/engine/updates`. If `pypi_update_available`:
- Show a subtle banner in Settings panel only (not a toast — not urgent)
- `"llama-cpp-python 0.3.y available (installed: 0.3.x) — Update"`
- Click → POST `/api/engine/install-gpu` với `{upgrade_only: true}` (reinstall same backend, newer version)

If `llama_cpp_latest_tag` changed:
- Show info-only note: `"llama.cpp upstream bXXXX — new features may arrive in next llama-cpp-python release"`
- No action button (informational only)

### 4.5 i18n keys

```json
"settings.engine.title": "Local Engine"
"settings.engine.installed": "Installed"
"settings.engine.updateAvailable": "Update available"
"settings.engine.installCuda": "Install CUDA acceleration"
"settings.engine.installing": "Installing..."
"settings.engine.installDone": "GPU enabled. Restart to apply."
"settings.engine.installFailed": "Install failed. Check log."
"settings.engine.upstreamNote": "llama.cpp {tag} — new features may arrive in next release"
"settings.engine.noGpu": "No supported GPU detected"
"settings.engine.cpuOnly": "CPU only"
```

Add to all 5 locale files.

### 4.6 Acceptance — Batch C

```bash
GET /api/engine/updates → {pypi_latest, installed, pypi_update_available, llama_cpp_latest_tag}
# cache file written to backend/data/engine_update_cache.json
# second call within 24h returns cached result (no network)
npx tsc --noEmit    # clean
python -m pytest tests/ -q    # 117+ pass
```

---

## 5. End-state file tree

```
New:
  backend/local_engine/__init__.py
  backend/local_engine/llama_provider.py
  backend/local_engine/gpu_installer.py
  backend/local_engine/version_checker.py

Modified:
  backend/director/ai_provider.py       (LlamaCppProvider branch)
  backend/translator/translator_ai.py   (LlamaCppProvider branch)
  backend/api/router.py                 (/engine/hardware, /engine/install-gpu, /engine/updates)
  backend/main.py                       (startup update check)
  backend/requirements.txt              (llama-cpp-python>=0.3.0, httpx, packaging)
  frontend/src/App.tsx                  (update banner + engine panel)
  frontend/src/services/api.ts          (engine API calls)
  5 locale files
```

---

## 6. Hard prohibitions

- **DO NOT** run `pip install` on the event loop thread — use `asyncio.create_subprocess_exec`.
- **DO NOT** import `llama_cpp` at module load time — lazy import only (avoids crash if not installed).
- **DO NOT** block model load on the event loop — `LlamaCppProvider.__init__` must be called in executor if loading takes >1s (large models).
- **DO NOT** bundle GGUF model files in the repo.
- **DO NOT** break Ollama or API providers — `LlamaCppProvider` is additive.
- **DO NOT** show update notifications as intrusive toasts — settings panel only.
- **DO NOT** auto-update — user must click. Silent auto-update of a compiled package is risky.

---

## 7. Out of scope

- Model browser / GGUF downloader from HuggingFace (separate plan).
- Speculative decoding / draft models.
- llama.cpp custom kernel support (Hy-MT2 STQ / hy_v3) — tracked separately, depends on upstream merge.
- Quantization of user's own models.
- Multi-GPU / tensor parallel.
