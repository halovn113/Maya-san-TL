"""Unit tests for v1.1 engine upgrades:
- Single-segment marker recovery (no longer fails entire chunk on 1 bad ⟦n⟧ segment)
- DirectorDelta generic pronoun/noun filtering + pronoun_notes extraction
- Multi-Key Pool parsing, round-robin rotation, and HTTP 429 failover
- Concurrent wave execution (max_parallel > 1)
"""

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from director.ai_provider import OpenAICompatibleProvider, RoleConfig, parse_api_keys
from director.delta_updater import DirectorDelta, _is_generic_character_name
from translation.translation_loop import TranslationLoop


def test_parse_api_keys_single_and_multi():
    assert parse_api_keys("") == []
    assert parse_api_keys("sk-one") == ["sk-one"]
    assert parse_api_keys("sk-1, sk-2\nsk-3;sk-2") == ["sk-1", "sk-2", "sk-3"]


@pytest.mark.asyncio
async def test_multi_key_pool_rotates_and_fails_over_on_429():
    cfg = RoleConfig(
        provider="deepseek",
        model="deepseek-chat",
        base_url="https://api.example.com/v1",
        api_key="sk-key-A, sk-key-B",
    )
    prov = OpenAICompatibleProvider(cfg)

    seen_auth: list[str] = []

    def _make_resp(status: int, content: str = "ok") -> httpx.Response:
        req = httpx.Request("POST", "https://api.example.com/v1/chat/completions")
        body = {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 5, "completion_tokens": 5}}
        return httpx.Response(status, json=body, request=req)

    # First call: key-A gets 429 -> immediately rotates to key-B and succeeds!
    responses = [_make_resp(429), _make_resp(200, "Xin chào")]

    async def fake_post(url, json=None, headers=None):
        seen_auth.append((headers or {}).get("Authorization", ""))
        return responses.pop(0)

    mock_client = MagicMock()
    mock_client.post = AsyncMock(side_effect=fake_post)
    prov._client = mock_client

    out = await prov.generate("sys", "hi")
    assert out == "Xin chào"
    assert seen_auth == ["Bearer sk-key-A", "Bearer sk-key-B"]


def test_generic_character_name_filter():
    for noise in ("Ta", "Tôi", "Cô bé", "Người đàn ông", "gã đàn ông", "Người kể chuyện", "the girl", "narrator", "I", "我"):
        assert _is_generic_character_name(noise) is True, f"Expected {noise!r} to be filtered"
    for real in ("Dola-sama", "Orsted", "Laplace", "Rudeus", "Szilard", "Ancient Dragon"):
        assert _is_generic_character_name(real) is False, f"Expected {real!r} to be kept"


@pytest.mark.asyncio
async def test_delta_updater_filters_generic_names_and_populates_pronoun_notes(tmp_project_root, fake_ai_config):
    delta = DirectorDelta(tmp_project_root, fake_ai_config, target_lang="vi")

    async def fake_extract(orig, trans):
        return (
            [],
            [
                {"name": "Ta", "self_term": "ta"},
                {"name": "Cô bé", "self_term": "con"},
                {
                    "name": "Dola-sama",
                    "self_term": "ta",
                    "address_default": "ngươi",
                    "relationships": [
                        {"target": "Laplace", "type": "mentor", "pronoun_self": "ta", "pronoun_other": "ngươi"}
                    ],
                },
            ],
            ["Dola-sama huấn luyện Laplace."],
            [],
        )

    delta._extract_with_ai = fake_extract  # type: ignore[method-assign]
    res = await delta.update(
        {"id": "chunk_0001", "chunk_index": 1, "items": [{"text": "Follow me."}]},
        [{"text": "Follow me.", "translation": "Đi theo ta."}],
    )
    assert res["chars_added"] == 1
    names = [e["name"] for e in delta.wiki.get_all("character").values()]
    assert names == ["Dola-sama"]

    state = delta.summary.get_scene_state()
    assert state["active_chars"] == ["Dola-sama"]
    assert any("Dola-sama" in note and "ta/ngươi" in note for note in state["pronoun_notes"])


@pytest.mark.asyncio
async def test_single_segment_marker_recovery_saves_chunk(tmp_project_root, fake_ai_config):
    loop = TranslationLoop(tmp_project_root, fake_ai_config, enable_delta=False, max_parallel=1)
    loop.compiler.dictionary.add_entry(source="Dragon Roar Mountain", target="Núi Rồng Gầm", category="place", locked=True)

    calls = {"n": 0}

    async def fake_translate_batch(items, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            # First batch call: segment 0 clean, segment 1 has marker error
            return [
                {"text": items[0]["text"], "translation": "Ngọn núi rất cao.", "model": "fake"},
                {"text": items[1]["text"], "translation": "Đỉnh núi mờ sương.", "error": "Locked terminology markers changed", "model": "fake"},
            ]
        # Single-segment retry without ⟦n⟧ masking succeeds cleanly!
        assert len(items) == 1
        assert "⟦" not in items[0]["text"]
        return [{"text": items[0]["text"], "translation": "Núi Rồng Gầm chìm trong sương.", "model": "fake"}]

    loop.translator.translate_batch = fake_translate_batch  # type: ignore[method-assign]

    chunk = {
        "id": "chunk_0040",
        "chunk_index": 40,
        "items": [
            {"text": "The mountain was tall."},
            {"text": "Dragon Roar Mountain was shrouded in mist."},
        ],
    }
    out = await loop._translate_single_chunk(chunk, 40)
    assert calls["n"] == 2
    assert out["items"][0]["translation"] == "Ngọn núi rất cao."
    assert out["items"][1]["translation"] == "Núi Rồng Gầm chìm trong sương."


@pytest.mark.asyncio
async def test_single_segment_soft_guard_recovery_saves_chunk(tmp_project_root, fake_ai_config):
    loop = TranslationLoop(tmp_project_root, fake_ai_config, enable_delta=False, max_parallel=1)
    calls = {"n": 0}

    async def fake_translate_batch(items, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            return [
                {"text": items[0]["text"], "translation": "Câu bình thường.", "model": "fake"},
                {
                    "text": items[1]["text"],
                    "translation": "“Ồ!”",
                    "error": "Short document segment expanded abnormally",
                    "model": "fake",
                },
            ]
        assert len(items) == 1
        assert kwargs.get("quality_guard_level") == "fast"
        return [{"text": items[0]["text"], "translation": "Ồ, ra vậy!", "model": "fake"}]

    loop.translator.translate_batch = fake_translate_batch  # type: ignore[method-assign]

    chunk = {
        "id": "chunk_0369",
        "chunk_index": 369,
        "items": [
            {"text": "A normal sentence."},
            {"text": "Oh!"},
        ],
    }
    out = await loop._translate_single_chunk(chunk, 369)
    assert calls["n"] == 2
    assert out["items"][0]["translation"] == "Câu bình thường."
    assert out["items"][1]["translation"] == "Ồ, ra vậy!"


def test_delta_updater_disables_thinking_by_default(tmp_project_root):
    from director.ai_provider import AiConfig

    cfg = AiConfig(mode="shared", provider="deepseek", model="deepseek-flash", api_key="sk-test", enable_thinking=None)
    delta = DirectorDelta(tmp_project_root, cfg, target_lang="vi")
    prov = delta.provider
    assert getattr(prov.config, "enable_thinking", None) is False


@pytest.mark.asyncio
async def test_consistency_fix_without_humanizer_patches_only_dirty_chunk(tmp_path):
    import json
    from api.translation import _apply_consistency_fix_pipelined

    out_dir = tmp_path / "translated"
    out_dir.mkdir(parents=True)
    out_path = out_dir / "f1_translated.json"
    out_path.write_text(
        json.dumps([
            {"id": "c0", "items": [{"text": "Keep me", "translation": "Giữ nguyên"}]},
            {"id": "c1", "items": [{"text": "Fix me", "translation": "Bản cũ"}]},
        ]),
        encoding="utf-8",
    )

    sm = MagicMock()
    sm.get_session.return_value = {"chunk_ids": ["c0", "c1"]}

    translated_indices: list[int] = []

    class _FakePipe:
        session_manager = sm

        async def _translate_single_chunk(self, chunk, idx):
            translated_indices.append(idx)
            return {"items": [{"text": "Fix me", "translation": "Bản đã sửa"}]}

    fixed = await _apply_consistency_fix_pipelined(
        _FakePipe(),
        None,  # humanizer=None (default when Humanize is OFF)
        tmp_path,
        "f1",
        "s1",
        ["c1"],
        [{"id": "c0", "items": []}, {"id": "c1", "items": []}],
    )
    assert fixed == 1
    assert translated_indices == [1]  # NEVER re-translated c0!
    patched = json.loads(out_path.read_text(encoding="utf-8"))
    assert patched[0]["items"][0]["translation"] == "Giữ nguyên"
    assert patched[1]["items"][0]["translation"] == "Bản đã sửa"
