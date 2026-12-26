"""
Tests for Subtitle Alignment — Graft Source Dialogue onto Reference Timing.
"""
from pathlib import Path
import json
import pytest

from subtitle_aligner.aligner import align_sequential, parse_subtitle, export_subtitle


# ─── Test helpers ─────────────────────────────────────────────

def _entry(index: int, start: str = "00:00:01,000", end: str = "00:00:04,000", text: str = "Hello") -> dict:
    return {"index": index, "start": start, "end": end, "text": text}


# ─── Sequential Aligner ──────────────────────────────────────

class TestSequentialAligner:
    def test_equal_count_1to1(self):
        """M == N → perfect 1:1 mapping."""
        src = [_entry(i, text=f"source_{i}") for i in range(3)]
        ref = [_entry(i, text=f"ref_{i}") for i in range(3)]
        result = align_sequential(src, ref)
        assert result["count_matched"] is True
        assert len(result["entries"]) == 3
        assert result["entries"][0]["text"] == "source_0"
        assert result["entries"][1]["text"] == "source_1"
        assert result["entries"][2]["text"] == "source_2"
        assert result["entries"][0]["start"] == ref[0]["start"]
        assert result["entries"][0]["end"] == ref[0]["end"]

    def test_more_source_merges(self):
        """M > N → multiple source lines merged into one slot."""
        src = [_entry(i, text=f"source_{i}") for i in range(6)]
        ref = [_entry(i) for i in range(3)]
        result = align_sequential(src, ref)
        assert result["source_count"] == 6
        assert result["ref_count"] == 3
        # With 6 source/3 ref, each slot gets floor((i+1)*6/3) - floor(i*6/3) = 2 lines
        assert len(result["entries"]) == 3
        assert "\n" in result["entries"][0]["text"]  # merged

    def test_fewer_source_spreads(self):
        """M < N → source lines spread across slots (some repeat)."""
        src = [_entry(i, text=f"source_{i}") for i in range(2)]
        ref = [_entry(i) for i in range(5)]
        result = align_sequential(src, ref)
        assert result["source_count"] == 2
        assert result["ref_count"] == 5
        assert len(result["entries"]) == 5
        # All entries should have non-empty text (proportional distribution avoids gaps)
        assert all(e["text"] for e in result["entries"])

    def test_large_mismatch_warning(self):
        """M/N > 2 → warning generated."""
        src = [_entry(i) for i in range(10)]
        ref = [_entry(i) for i in range(3)]
        result = align_sequential(src, ref)
        warnings = " ".join(result["warnings"]).lower()
        assert any("lệch" in w for w in result["warnings"])

    def test_empty_source_raises(self):
        """ValueError on empty source."""
        with pytest.raises(ValueError, match="Empty"):
            align_sequential([], [_entry(0)])

    def test_empty_ref_raises(self):
        """ValueError on empty ref."""
        with pytest.raises(ValueError, match="Empty"):
            align_sequential([_entry(0)], [])

    def test_long_merged_text_warns(self):
        """Slot text > 200 chars → warning."""
        src = [_entry(0, text="X" * 210)]
        ref = [_entry(0)]
        result = align_sequential(src, ref)
        assert any("dài" in w for w in result["warnings"])

    def test_missing_text_warns(self):
        """Source used in many slots → warning about repetition."""
        src = [_entry(0, text="short")]
        ref = [_entry(i) for i in range(5)]
        result = align_sequential(src, ref)
        # With 1 source / 5 ref, all slots map to source line 0
        # Warning triggers on source line appearing in 3+ slots
        has_repeat_warning = any("xuất hiện" in w for w in result["warnings"])
        assert has_repeat_warning, f"Expected repetition warning, got: {result['warnings']}"

    def test_warning_when_source_repeated_thrice(self):
        """Source line used in 3+ slots → warning."""
        src = [_entry(0, text="A")]
        ref = [_entry(i) for i in range(5)]
        result = align_sequential(src, ref)
        # With 1 source / 5 ref, source line 0 is used in multiple slots
        assert any("xuất hiện" in w for w in result["warnings"])


# ─── Parse / Export ──────────────────────────────────────────

class TestParseExport:
    def test_srt_roundtrip(self, tmp_path: Path):
        """Parse a minimal SRT, align, export → re-parsable."""
        src_srt = tmp_path / "source.srt"
        src_srt.write_text(
            "1\n00:00:01,000 --> 00:00:04,000\nHello\n"
            "\n"
            "2\n00:00:05,000 --> 00:00:08,000\nWorld\n",
            encoding="utf-8",
        )
        ref_srt = tmp_path / "ref.srt"
        ref_srt.write_text(
            "1\n00:00:02,000 --> 00:00:03,000\nHi\n"
            "\n"
            "2\n00:00:06,000 --> 00:00:09,000\nThere\n",
            encoding="utf-8",
        )
        source_entries = parse_subtitle(src_srt)
        ref_entries = parse_subtitle(ref_srt)
        assert len(source_entries) == 2
        assert len(ref_entries) == 2
        result = align_sequential(source_entries, ref_entries)
        output = export_subtitle(result["entries"], ".srt")
        # Re-parse the output
        out_path = tmp_path / "out.srt"
        out_path.write_text(output, encoding="utf-8")
        parsed = parse_subtitle(out_path)
        assert len(parsed) == 2
        assert parsed[0]["text"] == "Hello"
        assert parsed[1]["text"] == "World"
        # Timing should match ref; parser normalizes comma→dot
        assert parsed[0]["start"] == "00:00:02.000"
        assert parsed[1]["start"] == "00:00:06.000"

    def test_vtt_roundtrip(self, tmp_path: Path):
        """Parse minimal VTT, align, export."""
        src_vtt = tmp_path / "source.vtt"
        src_vtt.write_text(
            "WEBVTT\n\n"
            "1\n00:00:01.000 --> 00:00:04.000\nA\n"
            "\n"
            "2\n00:00:05.000 --> 00:00:08.000\nB\n",
            encoding="utf-8",
        )
        ref_vtt = tmp_path / "ref.vtt"
        ref_vtt.write_text(
            "WEBVTT\n\n"
            "1\n00:00:02.000 --> 00:00:03.000\nX\n"
            "\n"
            "2\n00:00:06.000 --> 00:00:09.000\nY\n",
            encoding="utf-8",
        )
        source_entries = parse_subtitle(src_vtt)
        ref_entries = parse_subtitle(ref_vtt)
        result = align_sequential(source_entries, ref_entries)
        output = export_subtitle(result["entries"], ".vtt")
        out_path = tmp_path / "out.vtt"
        out_path.write_text(output, encoding="utf-8")
        parsed = parse_subtitle(out_path)
        assert len(parsed) == 2
        assert parsed[0]["text"] == "A"
        assert parsed[1]["text"] == "B"
        assert parsed[0]["start"] == "00:00:02.000"

    def test_ass_roundtrip(self, tmp_path: Path):
        """Parse minimal ASS, align, export dialogue block."""
        src_ass = tmp_path / "source.ass"
        src_ass.write_text(
            "[Script Info]\nTitle: Test\n\n"
            "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: Default,Arial,20,0,0,0,0,100,100,0,0,1,2,1,2,10,10,10,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:04.00,Default,,0,0,0,,Hello\n"
            "Dialogue: 0,0:00:05.00,0:00:08.00,Default,,0,0,0,,World\n",
            encoding="utf-8",
        )
        ref_ass = tmp_path / "ref.ass"
        ref_ass.write_text(
            "[Script Info]\nTitle: Ref\n\n"
            "[V4+ Styles]\nStyle: Default,Arial,16,0,0,0,0,100,100,0,0,1,2,1,2,10,10,10,1\n\n"
            "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:02.00,0:00:03.00,Default,,0,0,0,,Hi\n"
            "Dialogue: 0,0:00:06.00,0:00:09.00,Default,,0,0,0,,There\n",
            encoding="utf-8",
        )
        source_entries = parse_subtitle(src_ass)
        ref_entries = parse_subtitle(ref_ass)
        assert len(source_entries) == 2
        assert len(ref_entries) == 2
        result = align_sequential(source_entries, ref_entries)
        # For ASS: patch aligned dialogue into ref header
        ref_content = ref_ass.read_text(encoding="utf-8-sig")
        header_lines = [l for l in ref_content.split("\n") if not l.strip().lower().startswith("dialogue:")]
        dialogue_block = export_subtitle(result["entries"], ".ass")
        output = "\n".join(header_lines) + "\n" + dialogue_block
        out_path = tmp_path / "out.ass"
        out_path.write_text(output, encoding="utf-8")
        parsed = parse_subtitle(out_path)
        assert len(parsed) == 2
        assert parsed[0]["text"] == "Hello"
        assert parsed[0]["start"] == "0:00:02.00"

    def test_unsupported_format_raises(self, tmp_path: Path):
        """Unsupported extension → ValueError."""
        bad = tmp_path / "test.txt"
        bad.write_text("hello", encoding="utf-8")
        with pytest.raises(ValueError, match="Unsupported"):
            parse_subtitle(bad)
