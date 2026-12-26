"""
Sequential subtitle alignment engine.

Given source entries (correct dialogue, wrong timing) and reference entries
(correct timing, wrong dialogue), grafts source text onto reference slots.

See also: ai_aligner.py for semantic AI-based alignment.
"""

from __future__ import annotations
from pathlib import Path


def parse_subtitle(path: str | Path) -> list[dict]:
    """Parse any supported subtitle format into a list of {index, start, end, text}."""
    path = Path(path)
    ext = path.suffix.lower()
    if ext == ".srt":
        from parser.srt_parser import SrtParser
        data = SrtParser().parse(path)
        return data["entries"]
    elif ext in (".ass", ".ssa"):
        from parser.ass_parser import AssParser
        data = AssParser().parse(path)
        return data["entries"]
    elif ext == ".vtt":
        from parser.vtt_parser import VttParser
        data = VttParser().parse(path)
        return data["entries"]
    else:
        raise ValueError(f"Unsupported subtitle format: {ext}")


def export_subtitle(entries: list[dict], ext: str) -> str:
    """Serialize aligned entries back to subtitle text in the given format."""
    ext = ext.lower()
    if ext == ".srt":
        blocks = []
        for e in entries:
            start = e["start"].replace(".", ",")
            end = e["end"].replace(".", ",")
            blocks.append(f"{e['index']}\n{start} --> {end}\n{e['text']}")
        return "\n\n".join(blocks) + "\n"

    elif ext in (".ass", ".ssa"):
        # Minimal: output as plain ASS Dialogue lines (no style header).
        # The endpoint patches these into the ref file's header to preserve fonts/styles.
        lines = []
        for e in entries:
            lines.append(
                f"Dialogue: 0,{e['start']},{e['end']},Default,,0,0,0,,{e['text']}"
            )
        return "\n".join(lines)

    elif ext == ".vtt":
        blocks = ["WEBVTT", ""]
        for e in entries:
            blocks.append(f"{e['index']}")
            blocks.append(f"{e['start']} --> {e['end']}")
            blocks.append(e["text"])
            blocks.append("")
        return "\n".join(blocks)

    raise ValueError(f"Unknown subtitle format: {ext}")


def _make_output_filename(src_name: str, ref_name: str) -> str:
    from pathlib import PurePosixPath
    stem = PurePosixPath(src_name).stem
    ext = PurePosixPath(ref_name).suffix
    return f"{stem}_aligned{ext}"


def align_sequential(
    source_entries: list[dict],
    ref_entries: list[dict],
) -> dict:
    """
    Align source dialogue onto reference timing using proportional distribution.

    Returns:
        {
            "entries": [{index, start, end, text}, ...],   # N entries
            "warnings": [str, ...],
            "strategy": "sequential",
            "source_count": M,
            "ref_count": N,
            "count_matched": bool,
        }
    """
    S, R = source_entries, ref_entries
    M, N = len(S), len(R)
    warnings: list[str] = []
    aligned: list[dict] = []

    if M == 0 or N == 0:
        raise ValueError("Empty subtitle list")

    # --- early warnings ---
    if abs(M - N) / max(M, N) > 0.1:
        warnings.append(
            f"Số dòng lệch {abs(M - N)} ({M} source / {N} ref) — kiểm tra kết quả"
        )
    if M / N > 2.0 or N / M > 2.0:
        warnings.append(
            f"Tỉ lệ lệch {max(M, N) / min(M, N):.1f}× — Sequential có thể cho kết quả kém; thử AI alignment"
        )

    source_usage: dict[int, int] = {}  # src_index → times used

    for i in range(N):
        if M == N:
            src_start, src_end = i, i + 1
        else:
            src_start = int(i * M / N)
            src_end = int((i + 1) * M / N)
            if src_end <= src_start:
                src_end = src_start + 1

        src_texts = []
        for j in range(src_start, min(src_end, M)):
            src_texts.append(S[j]["text"])
            source_usage[j] = source_usage.get(j, 0) + 1

        text = "\n".join(src_texts) if src_texts else ""
        if not text:
            warnings.append(f"Slot #{i + 1}: không có text source tương ứng")
        elif len(text) > 200:
            warnings.append(f"Slot #{i + 1}: text dài ({len(text)} ký tự) — thử AI alignment")

        aligned.append({
            "index": i + 1,
            "start": R[i]["start"],
            "end": R[i]["end"],
            "text": text,
        })

    for j, count in source_usage.items():
        if count >= 3:
            warnings.append(f"Source dòng #{j + 1} xuất hiện trong {count} slot liên tiếp")

    return {
        "entries": aligned,
        "warnings": warnings,
        "strategy": "sequential",
        "source_count": M,
        "ref_count": N,
        "count_matched": M == N,
    }
