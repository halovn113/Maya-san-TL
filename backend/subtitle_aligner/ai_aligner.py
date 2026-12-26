"""
AI-based subtitle alignment — semantic matching for difficult cases.

Used when sequential 1:1 proportional alignment would produce poor results
(e.g., different episode structure, reordered lines, added/removed content).
"""
from __future__ import annotations
import json
from pathlib import Path
from director.ai_provider import create_provider, create_provider_from_role, RoleConfig
from orchestration.global_config import load_global_config


# ── Prompts ──────────────────────────────────────────────────

_AI_ALIGN_PROMPT = """\
You are a subtitle alignment expert. Given two subtitle line lists, map each reference slot to the source lines that contain the corresponding dialogue.

Reference slots (correct timing, {N} entries):
{ref_block}

Source lines (correct dialogue, {M} entries):
{source_block}

Output a JSON object: {{ "mapping": [{{ "ref_index": 0, "source_indices": [0] }}, ...] }}
- ref_index is 0-based
- source_indices is a list of 0-based source line indices to merge for this slot
- Every ref_index 0..{N_minus_1} must appear exactly once
- source_indices may be empty [] if no source line corresponds (will produce empty slot)
- source_indices may contain multiple indices if merging is needed
"""

_AI_ALIGN_PROMPT_CROSS = """\
You are a subtitle alignment expert. The source and reference subtitles are in different languages, so you CANNOT use text content for matching. Instead, use timing patterns, duration, gaps between entries, and scene structure.

Source lines (correct dialogue, approximate timing, {N} entries):
{source_block}

Reference slots (accurate timing, {M} entries — text NOT shown because language differs):
{ref_block}

Output a JSON object: {{ "mapping": [{{ "ref_index": 0, "source_indices": [0] }}, ...] }}
- ref_index is 0-based index into reference slots
- source_indices is a list of 0-based source line indices to merge for this slot
- Every ref_index 0..{M_minus_1} must appear exactly once
- source_indices may be empty [] if no source line corresponds (gap — keep slot empty)
- source_indices may contain multiple indices if source has more lines than ref (merging)
- HINT: Duration patterns help — a short ref slot likely maps to a single source line, a long ref slot may embed dialogue from multiple source lines
- HINT: Gaps (empty time) between entries often indicate scene boundaries — use them as anchors
"""


# ── Format helpers ───────────────────────────────────────────

def _format_block(entries: list[dict]) -> str:
    """Compact: [index] start→end text[:80]"""
    return "\n".join(
        f"[{i}] {e['start']}→{e['end']} {e['text'][:80]}"
        for i, e in enumerate(entries)
    )


def _format_block_timing_only(entries: list[dict]) -> str:
    """Compact: [index] start→end  (no text — used for cross-language ref)."""
    return "\n".join(
        f"[{i}] {e['start']}→{e['end']}  duration={_duration_s(e):.1f}s"
        for i, e in enumerate(entries)
    )


def _duration_s(entry: dict) -> float:
    """Parse duration of a subtitle entry in seconds (best-effort)."""
    def _ts(s: str) -> float:
        # Accept HH:MM:SS.mmm or HH:MM:SS,mmm or H:MM:SS.mm
        s = s.replace(",", ".")
        parts = s.split(":")
        if len(parts) == 3:
            h, m, sec = parts
            return int(h) * 3600 + int(m) * 60 + float(sec)
        return 0.0
    try:
        return _ts(e["end"]) - _ts(e["start"])
    except Exception:
        return 0.0


def _format_with_timing(entries: list[dict]) -> str:
    """Full format with timing for source (cross-lang mode needs timing)."""
    return "\n".join(
        f"[{i}] {e['start']}→{e['end']}  {e['text'][:80]}"
        for i, e in enumerate(entries)
    )


# ── Core alignment ───────────────────────────────────────────

async def _do_single_window(
    source_window: list[dict],
    ref_window: list[dict],
    provider,
    offset: int,
    cross_languages: bool = False,
) -> list[dict]:
    """Run AI alignment on one window (up to 100 ref slots)."""
    M, N = len(source_window), len(ref_window)

    if cross_languages:
        prompt = _AI_ALIGN_PROMPT_CROSS.format(
            M=N, N=M,  # note: swapped for prompt semantics — source entries come first
            M_minus_1=N - 1,
            source_block=_format_with_timing(source_window),
            ref_block=_format_block_timing_only(ref_window),
        )
    else:
        prompt = _AI_ALIGN_PROMPT.format(
            N=N, M=M, N_minus_1=N - 1,
            ref_block=_format_block(ref_window),
            source_block=_format_block(source_window),
        )

    raw = await provider.generate(
        system_prompt="",
        user_prompt=prompt,
        max_tokens=N * 20,
    )

    data = json.loads(raw)
    mapping: list[dict] = data["mapping"]

    aligned = []
    for item in sorted(mapping, key=lambda x: x["ref_index"]):
        ri = item["ref_index"]
        src_idxs = item.get("source_indices", [])
        text_lines = [source_window[j]["text"] for j in src_idxs if j < len(source_window)]
        text = "\n".join(text_lines)
        aligned.append({
            "index": offset + ri + 1,
            "start": ref_window[ri]["start"],
            "end": ref_window[ri]["end"],
            "text": text,
        })

    return aligned


async def align_with_ai(
    source_entries: list[dict],
    ref_entries: list[dict],
    project_id: str | None = None,
    cross_languages: bool = False,
) -> dict:
    """
    Align source dialogue onto reference timing using AI semantic matching.

    When *cross_languages* is True, the ref text is omitted from the prompt
    (it is in a different language and would confuse semantic matching).
    The AI relies on timing patterns, duration, and position instead.
    """
    M, N = len(source_entries), len(ref_entries)
    warnings: list[str] = []

    if M == 0 or N == 0:
        raise ValueError("Empty subtitle list")

    # Create AI provider
    if project_id:
        from orchestration.project_manager import get_project_manager
        pm = await get_project_manager()
        project = await pm.get_project(project_id)
        if project:
            import json as _json
            config = _json.loads(Path(project["root_path"]).joinpath("config.json").read_text())
            ai_config = config.get("ai", {})
            if ai_config.get("mode") == "separate":
                role_cfg = ai_config.get("translator", ai_config.get("director", {}))
            else:
                role_cfg = ai_config.get("shared", ai_config.get("director", {}))
            provider = create_provider_from_role(RoleConfig.from_dict(role_cfg))  # type: ignore
        else:
            provider = _default_provider()
    else:
        provider = _default_provider()

    WINDOW_SIZE = 100
    OVERLAP = 10

    if N <= WINDOW_SIZE:
        aligned = await _do_single_window(
            source_entries, ref_entries, provider, 0,
            cross_languages=cross_languages,
        )
    else:
        aligned = []
        for win_start in range(0, N, WINDOW_SIZE):
            win_end = min(win_start + WINDOW_SIZE, N)
            ref_window = ref_entries[win_start:win_end]
            src_win_start = max(0, int(win_start * M / N) - OVERLAP)
            src_win_end = min(M, int(win_end * M / N) + OVERLAP)
            source_window = source_entries[src_win_start:src_win_end]
            window_result = await _do_single_window(
                source_window, ref_window, provider, win_start,
                cross_languages=cross_languages,
            )
            aligned.extend(window_result)

    if abs(M - N) / max(M, N) > 0.1:
        warnings.append(
            f"Số dòng lệch {abs(M - N)} ({M} source / {N} ref)"
        )

    for entry in aligned:
        if not entry["text"]:
            warnings.append(f"Slot #{entry['index']}: AI không tìm được source tương ứng (empty)")

    return {
        "entries": aligned,
        "warnings": warnings,
        "strategy": "ai",
        "source_count": M,
        "ref_count": N,
        "count_matched": M == N,
    }


def _default_provider():
    """Create a default AI provider from global config."""
    cfg = load_global_config()
    return create_provider(cfg)
