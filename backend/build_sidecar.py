"""
Build standalone Python FastAPI backend sidecar (.exe) for Tauri v2.

Output:
  ../frontend/src-tauri/binaries/maya-san-backend-x86_64-pc-windows-msvc.exe

Run:
  cd backend
  python build_sidecar.py
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent
BINARIES_DIR = BACKEND_DIR.parent / "frontend" / "src-tauri" / "binaries"
DIST_DIR = BACKEND_DIR / "_sidecar_dist"
BUILD_DIR = BACKEND_DIR / "_sidecar_build"


def target_triple() -> str:
    sys_name = platform.system().lower()
    machine = platform.machine().lower()
    if sys_name == "windows":
        arch = "aarch64" if "arm" in machine else "x86_64"
        return f"{arch}-pc-windows-msvc"
    if sys_name == "darwin":
        arch = "aarch64" if "arm" in machine else "x86_64"
        return f"{arch}-apple-darwin"
    arch = "aarch64" if "arm" in machine or "aarch64" in machine else "x86_64"
    return f"{arch}-unknown-linux-gnu"


def main() -> int:
    triple = target_triple()
    ext = ".exe" if platform.system().lower() == "windows" else ""
    out_name = f"maya-san-backend-{triple}{ext}"
    BINARIES_DIR.mkdir(parents=True, exist_ok=True)

    # Hidden imports required by dynamically imported routers, parsers, exporters & uvicorn
    hidden_imports = [
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "aiosqlite",
        "multipart",
        "python_multipart",
        "websockets",
        "httpx",
        "langdetect",
        "ebooklib",
        "docx",
        "openpyxl",
        "PyPDF2",
        "fitz",
        "pymupdf",
        "reportlab",
        "yaml",
        "PIL",
        "bs4",
        # Local project packages imported lazily inside functions
        "api",
        "api.router",
        "api.project",
        "api.session",
        "api.knowledge",
        "api.translation",
        "api.director",
        "api.console",
        "api.story",
        "api.learn",
        "api.rules",
        "api.crawl",
        "api.global_endpoints",
        "api.chapter",
        "api.usage",
        "api.subtitle_align",
        "database.connection",
        "orchestration.project_manager",
        "orchestration.import_service",
        "orchestration.session_manager",
        "orchestration.metadata_extractor",
        "orchestration.genres",
        "orchestration.language_manager",
        "director.ai_provider",
        "director.bootstrap",
        "director.delta_updater",
        "translation.translation_loop",
        "translator.translator_ai",
        "consistency.consistency_pass",
        "humanizer.humanizer",
        "usage.meter",
        "usage.pricing",
        "usage.runtime",
    ]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",  # Rust launches it with CREATE_NO_WINDOW on Windows
        "--name",
        "maya-san-backend",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR),
        "--specpath",
        str(BUILD_DIR),
        "--paths",
        str(BACKEND_DIR),
    ]

    # Bundle static data dictionaries / kb if present
    for rel in ("data/dictionaries", "kb"):
        p = BACKEND_DIR / rel
        if p.exists():
            sep = ";" if platform.system().lower() == "windows" else ":"
            cmd += ["--add-data", f"{p}{sep}{rel}"]

    # Collect submodules for lazily loaded parsers & exporters
    for pkg in ("parser", "exporter", "uvicorn", "langdetect"):
        cmd += ["--collect-submodules", pkg]

    for mod in hidden_imports:
        cmd += ["--hidden-import", mod]

    # Exclude dev/test/heavy optional ML libraries to keep sidecar compact & fast
    for excl in (
        "pytest", "tkinter", "matplotlib", "scipy", "pandas", "IPython", "notebook",
        "torch", "torchvision", "torchaudio", "transformers", "datasets", "pyarrow",
        "bitsandbytes", "sqlalchemy", "tensorflow", "keras", "jax", "onnxruntime",
        "faster_whisper", "whisper", "ctranslate2", "llama_cpp", "gradio", "streamlit",
    ):
        cmd += ["--exclude-module", excl]

    cmd.append(str(BACKEND_DIR / "main.py"))

    print("Running:", " ".join(cmd[:16]), "...")
    rc = subprocess.call(cmd, cwd=str(BACKEND_DIR))
    if rc != 0:
        print(f"PyInstaller failed with exit code {rc}")
        return rc

    built = DIST_DIR / f"maya-san-backend{ext}"
    if not built.is_file():
        print(f"Expected sidecar binary not found: {built}")
        return 1

    dest = BINARIES_DIR / out_name
    shutil.copy2(built, dest)
    size_mb = dest.stat().st_size / (1024 * 1024)
    print(f"Sidecar ready: {dest} ({size_mb:.1f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
