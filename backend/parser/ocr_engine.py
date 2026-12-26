"""
Pluggable OCR engine for image files and scanned PDFs.

3-tier fallback (no mandatory heavy dependencies):
1. RapidOCR (rapidocr / rapidocr_onnxruntime) — best offline CJK + Latin accuracy
2. Tesseract (pytesseract + tesseract binary)
3. Windows native WinRT OCR (Windows.Media.Ocr.OcrEngine via PowerShell) — zero-install on Windows 10/11
"""

import json
import logging
import platform
import shutil
import subprocess
from pathlib import Path

logger = logging.getLogger("novelflow.parser.ocr")

_RAPID_ENGINE = None
_RAPID_CHECKED = False

_WIN_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ImgPath = $env:NOVELFLOW_OCR_IMG
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
  $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
  $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
  $netTask = $asTask.Invoke($null, @($WinRtTask))
  $netTask.Wait(-1) | Out-Null
  return $netTask.Result
}
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null

$fs = [System.IO.File]::OpenRead($ImgPath)
try {
  $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
  $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
  if (-not $engine) {
    $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    if ($langs.Count -gt 0) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0]) }
  }
  if (-not $engine) { Write-Output '[]'; exit 0 }
  $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
  $lines = @($result.Lines | ForEach-Object { $_.Text })
  ConvertTo-Json -InputObject $lines -Compress
} finally {
  $fs.Dispose()
}
"""


def _get_rapidocr():
    global _RAPID_ENGINE, _RAPID_CHECKED
    if _RAPID_CHECKED:
        return _RAPID_ENGINE
    _RAPID_CHECKED = True
    for mod_name in ("rapidocr", "rapidocr_onnxruntime"):
        try:
            mod = __import__(mod_name)
            cls = getattr(mod, "RapidOCR", None)
            if cls is not None:
                _RAPID_ENGINE = cls()
                logger.info("OCR engine ready: %s", mod_name)
                return _RAPID_ENGINE
        except Exception:
            continue
    return None


def available_engine() -> str:
    """Return the name of the best available OCR engine on this host."""
    if _get_rapidocr() is not None:
        return "rapidocr"
    try:
        import pytesseract  # noqa: F401
        if shutil.which("tesseract"):
            return "tesseract"
    except ImportError:
        pass
    if platform.system() == "Windows" and shutil.which("powershell"):
        return "windows_ocr"
    return "none"


def ocr_image(image_path: str | Path) -> tuple[list[str], str]:
    """Run OCR on an image file. Returns (lines, engine_name)."""
    path = Path(image_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Image not found: {path}")

    # 1. RapidOCR
    rapid = _get_rapidocr()
    if rapid is not None:
        res = rapid(str(path))
        # RapidOCR v1 returns (list_of_[box, text, score], elapsed); v2 returns object with .txts
        if hasattr(res, "txts") and res.txts:
            return [str(t).strip() for t in res.txts if str(t).strip()], "rapidocr"
        if isinstance(res, tuple) and res[0]:
            return [str(row[1]).strip() for row in res[0] if len(row) > 1 and str(row[1]).strip()], "rapidocr"
        return [], "rapidocr"

    # 2. Tesseract
    try:
        import pytesseract
        from PIL import Image
        if shutil.which("tesseract"):
            raw = pytesseract.image_to_string(Image.open(path))
            lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
            return lines, "tesseract"
    except Exception as e:
        logger.debug("Tesseract OCR skipped: %s", e)

    # 3. Windows Native WinRT OCR (zero dependencies on Windows 10/11)
    if platform.system() == "Windows" and shutil.which("powershell"):
        import os
        env = {**os.environ, "NOVELFLOW_OCR_IMG": str(path)}
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", _WIN_OCR_SCRIPT],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            try:
                parsed = json.loads(proc.stdout.strip())
                if isinstance(parsed, str):
                    lines = [parsed.strip()] if parsed.strip() else []
                elif isinstance(parsed, list):
                    lines = [str(x).strip() for x in parsed if str(x).strip()]
                else:
                    lines = []
                return lines, "windows_ocr"
            except json.JSONDecodeError:
                pass
        else:
            logger.warning("Windows OCR failed (rc=%s): %s", proc.returncode, (proc.stderr or "")[:200])

    return [], "none"
