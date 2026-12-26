"""Preset confirmation stages every change; no network or real project writes."""
import json

import pytest

from memory import DictionaryManager, VersionTracker
from translation.docx_findings import memory_hash
from translation.domain_presets import apply_preset, ORADO_RULE


def request(root, terms):
    return {'snapshot_hash': memory_hash(root), 'terms': terms, 'context_rule': ORADO_RULE}


def test_keep_replace_scope_and_noop_version(tmp_path):
    (tmp_path / 'config.json').write_text(json.dumps({'target_lang': 'vi'}), encoding='utf-8')
    manager = DictionaryManager(tmp_path, target_lang='vi')
    manager.add_entry('round', 'hiệp', locked=True)
    DictionaryManager(tmp_path, target_lang='en').add_entry('round', 'round', locked=True)
    terms = [{'source': 'round', 'target': 'vòng', 'action': 'keep'}, {'source': 'tile', 'target': 'quân', 'action': 'add'}]
    result = apply_preset(tmp_path, request(tmp_path, terms))
    assert result['added'] == 1 and result['preserved'] == 1
    assert DictionaryManager(tmp_path, target_lang='vi').find_term('round')['target'] == 'hiệp'
    terms[0]['action'] = 'replace'
    terms[1]['action'] = 'keep'
    result = apply_preset(tmp_path, request(tmp_path, terms))
    assert result['replaced'] == 1
    assert DictionaryManager(tmp_path, target_lang='vi').find_term('round')['target'] == 'vòng'
    assert DictionaryManager(tmp_path, target_lang='en').find_term('round')['target'] == 'round'
    version = VersionTracker(tmp_path).get('dictionary')
    before = memory_hash(tmp_path)
    apply_preset(tmp_path, request(tmp_path, terms))
    assert VersionTracker(tmp_path).get('dictionary') == version
    assert memory_hash(tmp_path) == before


def test_invalid_last_term_and_stale_preview_write_nothing(tmp_path):
    terms = [{'source': 'tile', 'target': 'quân', 'action': 'add'}, {'source': 'round', 'target': '', 'action': 'add'}]
    data = request(tmp_path, terms)
    before = memory_hash(tmp_path)
    with pytest.raises(ValueError):
        apply_preset(tmp_path, data)
    assert memory_hash(tmp_path) == before
    data['terms'] = terms[:1]
    (tmp_path / 'config.json').write_text('{}', encoding='utf-8')
    changed = memory_hash(tmp_path)
    with pytest.raises(RuntimeError, match='since preview'):
        apply_preset(tmp_path, data)
    assert memory_hash(tmp_path) == changed


def test_write_failure_rolls_back_prior_files(tmp_path, monkeypatch):
    import orchestration.translation_revision as revision
    terms = [{'source': 'tile', 'target': 'quân', 'action': 'add'}]
    before = memory_hash(tmp_path)
    write = revision.atomic_write
    calls = 0

    def fail_second(path, content):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError('simulated disk failure')
        write(path, content)

    monkeypatch.setattr(revision, 'atomic_write', fail_second)
    with pytest.raises(OSError, match='disk failure'):
        apply_preset(tmp_path, request(tmp_path, terms))
    assert memory_hash(tmp_path) == before
    assert not (tmp_path / 'knowledge/dictionary/entries.json').exists()
