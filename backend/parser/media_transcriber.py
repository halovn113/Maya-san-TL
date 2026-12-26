"""
Video / Audio → SRT Transcriber (2.3 — inspired by VideoCaptioner).

Supports 2 zero-bloat backends without forcing multi-GB downloads:
1. Local `faster-whisper` (if installed) — 100% offline.
2. OpenAI-compatible Audio Transcriptions API (`/audio/transcriptions`,
   works with OpenAI Whisper, Groq Whisper Large v3, or local Whisper servers).
"""

import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger("novelflow.parser.media_transcriber")

SUPPORTED_MEDIA_EXTS = {
    ".mp4", ".mkv", ".mov", ".webm", ".avi",
    ".mp3", ".wav", ".m4a", ".flac", ".ogg",
}


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h = ms_total // 3_600_000
    m = (ms_total % 3_600_000) // 60_000
    s = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def segments_to_srt(segments: list[tuple[float, float, str]]) -> str:
    """Convert [(start_sec, end_sec, text), ...] into standard SRT subtitle text."""
    blocks: list[str] = []
    idx = 1
    for start, end, text in segments:
        clean = (text or "").strip()
        if not clean:
            continue
        blocks.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{clean}")
        idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def _transcribe_local_faster_whisper(media_path: Path, language: str = "auto", model_size: str = "base") -> str:
    from faster_whisper import WhisperModel  # type: ignore[import-not-found]

    model = WhisperModel(model_size, device="auto", compute_type="int8")
    lang_arg = None if not language or language == "auto" else language
    seg_iter, _ = model.transcribe(str(media_path), language=lang_arg, vad_filter=True)
    segs = [(float(s.start), float(s.end), str(s.text)) for s in seg_iter]
    return segments_to_srt(segs)


async def _transcribe_whisper_api(
    media_path: Path,
    base_url: str,
    api_key: str,
    model: str = "whisper-1",
    language: str = "auto",
) -> str:
    import httpx

    url = f"{base_url.rstrip('/')}/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    form_data: dict[str, str] = {"model": model, "response_format": "srt"}
    if language and language != "auto":
        form_data["language"] = language

    async with httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=20.0)) as client:
        with media_path.open("rb") as fh:
            files = {"file": (media_path.name, fh, "application/octet-stream")}
            resp = await client.post(url, headers=headers, data=form_data, files=files)
            resp.raise_for_status()
            return resp.text


async def transcribe_media_to_srt(
    media_path: str | Path,
    backend: str = "auto",
    language: str = "auto",
    api_base_url: str = "",
    api_key: str = "",
    api_model: str = "whisper-1",
    local_model: str = "base",
) -> tuple[str, str]:
    """Transcribe a video/audio file to SRT text. Returns (srt_text, backend_used)."""
    import asyncio

    path = Path(media_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Media file not found: {path}")
    if path.suffix.lower() not in SUPPORTED_MEDIA_EXTS:
        raise ValueError(f"Unsupported media format: {path.suffix}")

    if backend in ("auto", "local"):
        try:
            srt = await asyncio.to_thread(_transcribe_local_faster_whisper, path, language, local_model)
            return srt, f"faster-whisper:{local_model}"
        except ImportError:
            if backend == "local":
                raise RuntimeError("faster-whisper is not installed. Run: pip install faster-whisper") from None

    if backend in ("auto", "api"):
        if not api_base_url:
            raise RuntimeError(
                "No local faster-whisper installed and no Whisper API endpoint configured. "
                "Install faster-whisper (pip install faster-whisper) or configure an OpenAI/Groq Whisper API key."
            )
        srt = await _transcribe_whisper_api(path, api_base_url, api_key, api_model, language)
        return srt, f"whisper-api:{api_model}"

    raise ValueError(f"Unknown transcription backend: {backend}")
