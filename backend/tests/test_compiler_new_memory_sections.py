"""Integration test: KnowledgeCompiler injects timeline/research/world sections."""
from pathlib import Path

from knowledge.knowledge_compiler import KnowledgeCompiler
from memory.timeline import TimelineManager
from memory.research import ResearchManager
from memory.worldbuilding import WorldManager


def test_build_for_prompt_includes_new_sections(tmp_path: Path):
    TimelineManager(tmp_path).add_event("Vua chết", "Vua bị ám sát", chapter=1, order=1)
    ResearchManager(tmp_path).add_fact("Katana", "Rèn từ tamahagane", keywords=["katana"], category="historical")
    WorldManager(tmp_path).add_entry(
        "magic_system", "Phép thuật máu",
        description="Dùng máu làm giá", rules=["Trả giá bằng tuổi thọ"], keywords=["phép thuật máu"],
    )

    compiler = KnowledgeCompiler(tmp_path)
    context, metadata, output = compiler.build_for_prompt(
        "Anh ta rút katana và dùng phép thuật máu để chiến đấu.",
        current_chapter=1,
    )

    assert "## Timeline" in context
    assert "## Research Facts" in context
    assert "## World Rules" in context
    assert output.relevant_timeline
    assert len(output.relevant_research) == 1
    assert len(output.relevant_world) == 1


def test_build_for_prompt_omits_sections_when_empty(tmp_path: Path):
    compiler = KnowledgeCompiler(tmp_path)
    context, _, output = compiler.build_for_prompt("Không có gì liên quan.", current_chapter=1)

    assert "## Timeline" not in context
    assert "## Research Facts" not in context
    assert "## World Rules" not in context
    assert output.relevant_research == []
    assert output.relevant_world == []
