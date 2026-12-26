"""Unit tests for translation pipeline optimizations (Pronoun Matrix, Selective Humanize, Delta taper)."""

import pytest
from pathlib import Path
from humanizer.humanizer import Humanizer, needs_polish
from knowledge.knowledge_compiler import KnowledgeCompiler
from translation.translation_loop import TranslationLoop
from tests.fake_provider import FakeAiProvider


def test_needs_polish_filters_clean_short_narration():
    assert needs_polish("他点了点头。", "Hắn gật đầu.") is False
    assert needs_polish("天黑了。", "Trời tối rồi.") is False
    # Dialogue must be polished
    assert needs_polish("“别傻了。”", '"Đừng có ngốc."') is True
    assert needs_polish("He spoke.", "— Anh đi đâu đấy?") is True
    # Translationese calques must be polished
    assert needs_polish("The floor was covered by snow.", "Mặt đất bị bao phủ bởi tuyết.") is True
    assert needs_polish("He looked coldly.", "Hắn nhìn một cách lạnh lùng.") is True
    # Long complex prose (>=90 chars) must be polished
    long_line = "Ngọn gió lạnh buốt từ phương bắc thổi qua khe núi, cuốn theo những cánh hoa tàn rơi lả tả xuống mặt hồ tĩnh lặng."
    assert needs_polish("北风吹过山谷。", long_line) is True


@pytest.mark.asyncio
async def test_selective_humanize_skips_short_clean_lines(tmp_project_root: Path, fake_ai_config):
    h = Humanizer(tmp_project_root, fake_ai_config, selective=True)
    fake = FakeAiProvider(['["Đừng có dại mà tiến lên."]'])
    h._provider = fake

    sources = ["他点了点头。", "“别傻了，别往前走。”", "天黑了。"]
    drafts = ["Hắn gật đầu.", '"Đừng ngốc, đừng đi tới."', "Trời tối rồi."]

    revised = await h.humanize_items(sources, drafts, chunk_id="c1")
    assert revised == ["Hắn gật đầu.", "Đừng có dại mà tiến lên.", "Trời tối rồi."]
    # Only the 1 dialogue line was sent to the LLM
    assert len(fake.calls) == 1
    assert "Hắn gật đầu." not in fake.calls[0]["user_prompt"]


def test_pronoun_matrix_injected_for_active_wiki_characters(tmp_project_root: Path):
    compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi")
    lines = compiler._build_pronoun_matrix([
        {
            "name": "Lâm Phàm",
            "relationships": [
                {"target": "Tô Dao", "pronoun_self": "ta", "pronoun_other": "sư muội"},
                {"target": "Vương Trưởng Lão", "address": "đệ tử / trưởng lão"},
            ],
        },
        {
            "name": "Tô Dao",
            "pronouns": {"self": "muội", "other": "sư huynh"},
        },
    ])
    assert any("Lâm Phàm → Tô Dao: ta / sư muội" in ln for ln in lines)
    assert any("Lâm Phàm → Vương Trưởng Lão: đệ tử / trưởng lão" in ln for ln in lines)
    assert any("Tô Dao: muội / sư huynh" in ln for ln in lines)


def test_delta_taper_cost_defaults(tmp_project_root: Path, fake_ai_config):
    loop = TranslationLoop(tmp_project_root, fake_ai_config)
    assert loop.delta_dense_first == 4
    assert loop.delta_every == 6


def test_humanizer_disables_thinking_by_default(tmp_project_root: Path):
    from director.ai_provider import AiConfig
    from humanizer.humanizer import Humanizer
    cfg = AiConfig(provider="deepseek", model="deepseek-chat", api_key="sk-test")
    h = Humanizer(tmp_project_root, cfg, target_lang="vi")
    assert h._provider.config.enable_thinking is False


def test_circuit_breaker_stops_after_5_consecutive_failures(tmp_project_root: Path, fake_ai_config):
    import asyncio
    from translation.translation_loop import TranslationLoop

    class AlwaysFailProvider:
        async def generate(self, *args, **kwargs):
            raise RuntimeError("Upstream 503 temporary outage")
        async def close(self):
            pass

    loop = TranslationLoop(tmp_project_root, fake_ai_config, target_lang="vi")
    loop.max_concurrent = 1
    loop.translator._provider = AlwaysFailProvider()
    chunks = [
        {"chunk_index": i, "items": [{"text": f"Sentence {i}."}]}
        for i in range(8)
    ]
    res = asyncio.run(loop.translate_chunks(chunks, file_id="cb_test"))
    assert loop._was_paused is True
    assert res["total_chunks"] == 8
    assert res["failed_chunks"] == 5
    assert res["completed_chunks"] == 0


def test_compact_batch_parser_handles_line_delimited_and_quotes(fake_ai_config):
    from translator.translator_ai import TranslatorAI
    tr = TranslatorAI(fake_ai_config)
    raw = '[0] Hắn nói: "Đi thôi!"\n[1] Cô gật đầu.\n[2] Cả hai rời khỏi đại điện.'
    parsed = tr._parse_batch_response(raw, expected=3)
    assert [p["i"] for p in parsed] == [0, 1, 2]
    assert parsed[0]["translation"] == 'Hắn nói: "Đi thôi!"'
    assert parsed[2]["translation"] == "Cả hai rời khỏi đại điện."


def test_vietphrase_loader_supports_tab_and_equals():
    from local_engine.vietphrase.loader import _parse_line
    assert _parse_line("修仙\ttu tiên") == ("修仙", "tu tiên")
    assert _parse_line("山巅=đỉnh núi/ngọn núi") == ("山巅", "đỉnh núi")
    assert _parse_line("# comment") is None


def test_multilingual_glossary_lookup_variants(tmp_project_root: Path):
    from memory.dictionary import DictionaryManager
    dm = DictionaryManager(tmp_project_root, target_lang="vi")
    dm.add_entry("adventurer", "mạo hiểm giả", category="general")
    dm.add_entry("Superd", "tộc Superd", category="faction")
    dm.add_entry("city", "thành phố", category="place")
    dm.add_entry("김독자", "Kim Dokja", category="name")
    dm.add_entry("林凡", "Lâm Phàm", category="name")
    dm.add_entry("ルーデウス・グレイラット", "Rudeus Greyrat", category="name")

    # English plural + possessive + -ies
    en_hits = {e["source"] for e in dm.lookup_terms("Former adventurers feared Superds' power in the cities.")}
    assert {"adventurer", "Superd", "city"} <= en_hits

    # Korean particle suffix (는/을)
    ko_hits = {e["source"] for e in dm.lookup_terms("김독자는 천천히 검을 들었다.")}
    assert "김독자" in ko_hits

    # CJK + middle dot normalization (· vs ・)
    cjk_hits = {e["source"] for e in dm.lookup_terms("林凡遇到了ルーデウス·グレイラット。")}
    assert {"林凡", "ルーデウス・グレイラット"} <= cjk_hits


def test_scene_state_card_injected_into_compiler(tmp_project_root: Path):
    compiler = KnowledgeCompiler(tmp_project_root, target_lang="vi")
    compiler.summary.update_scene_state(
        active_chars=["Sieg", "Kalman"],
        pronoun_notes=["Kalman → Sieg: ta / cháu"],
        last_beat="Kalman đồng ý nhận Sieg làm đồ đệ.",
    )
    prompt_ctx, _, _ = compiler.build_for_prompt("Sieg bowed to his master.")
    assert "## Current Scene State" in prompt_ctx
    assert "Kalman → Sieg: ta / cháu" in prompt_ctx
    assert "Kalman đồng ý nhận Sieg làm đồ đệ." in prompt_ctx


def test_multilingual_prompt_excludes_vietnamese_rules_for_non_vi():
    from translator.translator_ai import _build_system_prompt
    en_prompt = _build_system_prompt(target_lang="English", genre="japanese", source_lang="ja")
    assert "Vietnamese Pronouns and Kinship" not in en_prompt
    assert "Lời thoại — văn nói tiếng Việt" not in en_prompt
    assert "English → Vietnamese Specifics" not in en_prompt

    vi_prompt = _build_system_prompt(target_lang="vi", genre="", source_lang="en")
    assert "Vietnamese Pronouns and Kinship" in vi_prompt
    # Unknown/empty genre must use concise neutral block, NOT dump all 9 genre blocks
    assert "General Genre Conventions" in vi_prompt
    assert "Chinese Palace/Court Drama" not in vi_prompt


def test_auto_metadata_extracts_synopsis_from_chunks(tmp_project_root: Path):
    from orchestration.metadata_extractor import auto_extract_project_metadata
    sample = tmp_project_root / "source" / "book.txt"
    sample.parent.mkdir(parents=True, exist_ok=True)
    sample.write_text("Chapter 1\n\nA long time ago in the Six-Faced World, dragons ruled the sky above the clouds.", encoding="utf-8")
    chunks = {
        "chunks": [
            {
                "items": [
                    {"text": "Chapter 1"},
                    {"text": "A long time ago in the Six-Faced World, dragons ruled the sky above the clouds."},
                ]
            }
        ]
    }
    extracted = auto_extract_project_metadata(tmp_project_root, sample, existing_metadata={}, chunks=chunks)
    assert "description" in extracted
    assert "Six-Faced World" in extracted["description"]


def test_consistency_pass_word_boundary_no_false_positives(tmp_project_root: Path):
    from consistency.consistency_pass import ConsistencyPass
    from memory.dictionary import DictionaryManager

    dm = DictionaryManager(tmp_project_root, target_lang="vi")
    dm.add_entry("red", "Đỏ", category="general", locked=True)
    dm.add_entry("Orsted", "Orsted", category="name", locked=True)

    cp = ConsistencyPass(tmp_project_root)
    translations = {
        "c0": [
            # "tired" and "hundred" contain substring "red" — must NOT trigger false positive!
            {"text": "He was tired after walking a hundred miles.", "translation": "Cậu mệt mỏi sau khi đi bộ trăm dặm."},
            # Real whole-word "Orsted" missing from translation — MUST trigger!
            {"text": "Orsted drew his sword.", "translation": "Long Thần rút kiếm ra."},
        ]
    }
    issues = cp._check_term_consistency({}, translations, ["c0"])
    originals = [i.original for i in issues]
    assert "red" not in originals
    assert "orsted" in originals


def test_pick_primary_genre_prefers_specific_over_umbrella():
    from orchestration.genres import pick_primary_genre
    assert pick_primary_genre(["fantasy", "isekai"]) == "isekai"
    assert pick_primary_genre(["action", "adventure", "xianxia"]) == "xianxia"
    assert pick_primary_genre(["modern", "game"]) == "game"
    assert pick_primary_genre(["fantasy"]) == "fantasy"
    assert pick_primary_genre([]) == ""
