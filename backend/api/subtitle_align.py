"""
Subtitle alignment endpoint — Graft Source Dialogue onto Reference Timing.

POST /api/subtitle-align
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import APIRouter, UploadFile, File, Form, HTTPException

from subtitle_aligner.aligner import align_sequential, parse_subtitle, export_subtitle, _make_output_filename

router = APIRouter(prefix="/api")


@router.post("/subtitle-align")
async def subtitle_align(
    source_file: UploadFile = File(...),
    ref_file: UploadFile = File(...),
    strategy: str = Form(default="sequential"),
    cross_languages: str = Form(default="false"),
    project_id: str = Form(default=""),
):
    """
    Align source dialogue onto reference timing.

    Accepts: SRT, ASS/SSA, VTT.
    Returns aligned entries + warnings + downloadable output content.
    """
    if strategy not in ("sequential", "ai"):
        raise HTTPException(status_code=400, detail=f"Unknown strategy: {strategy}")

    with tempfile.TemporaryDirectory() as tmp:
        src_path = Path(tmp) / (source_file.filename or "source.srt")
        ref_path = Path(tmp) / (ref_file.filename or "ref.srt")
        src_path.write_bytes(await source_file.read())
        ref_path.write_bytes(await ref_file.read())

        source_entries = parse_subtitle(src_path)
        ref_entries = parse_subtitle(ref_path)

        if strategy == "ai":
            from subtitle_aligner.ai_aligner import align_with_ai
            result = await align_with_ai(
                source_entries, ref_entries, project_id or None,
                cross_languages=cross_languages.lower() == "true",
            )
        else:
            result = align_sequential(source_entries, ref_entries)

        # Build downloadable output
        ext = ref_path.suffix.lower()

        if ext in (".ass", ".ssa"):
            # Patch aligned dialogue lines into the ref file's header
            ref_content = ref_path.read_text(encoding="utf-8-sig")
            header_lines: list[str] = []
            for line in ref_content.split("\n"):
                if line.strip().lower().startswith("dialogue:"):
                    continue
                header_lines.append(line)
            dialogue_lines = export_subtitle(result["entries"], ext)
            result["output_content"] = "\n".join(header_lines) + "\n" + dialogue_lines
        else:
            result["output_content"] = export_subtitle(result["entries"], ext)

    result["output_filename"] = _make_output_filename(
        source_file.filename or "source.srt",
        ref_file.filename or "ref.srt",
    )

    return result
