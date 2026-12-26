"""Optional user-approved domain vocabulary, never automatically applied to projects."""
ORADO_TERMS = [
    ('batu', 'quân'), ('tiles', 'quân'), ('tile', 'quân'), ('titik', 'nút'), ('pips', 'nút'),
    ('ronde', 'vòng'), ('rounds', 'vòng'), ('round', 'vòng'),
    ('Balak Sempurna', 'Balak hoàn hảo'), ('Perfect Double', 'Balak hoàn hảo'),
    ('Juru Kunci', 'Hạng chót'), ('Last Place (Juru Kunci)', 'Hạng chót'), ('Juara Meja', 'Nhất bàn'), ('Table Winner', 'Nhất bàn'),
    ('Table Champion', 'Nhất bàn'), ('Juara 1 (P1)', 'Nhất bàn (P1)'),
    ('1st Place (P1)', 'Nhất bàn (P1)'), ('Full Swiss', 'Swiss toàn phần'),
    ('Scorecard', 'Bảng điểm'), ('Cut-off Time', 'Thời gian chốt đăng ký'),
]
def apply_preset(root, data):
    """Stage the complete batch, then replace files with rollback on write failure."""
    import json
    import tempfile
    from pathlib import Path
    from memory import DictionaryManager, VersionTracker
    from memory.rules import RuleManager
    from translation.docx_findings import memory_hash
    from orchestration.translation_revision import atomic_write
    if data.get('snapshot_hash') != memory_hash(root):
        raise RuntimeError('Glossary or rules changed since preview; reload before confirming')
    supplied = data.get('terms')
    allowed = dict(ORADO_TERMS)
    if not isinstance(supplied, list) or len(supplied) > len(allowed):
        raise ValueError('Invalid preset terms')
    seen = set()
    for term in supplied:
        if (not isinstance(term, dict) or term.get('source') not in allowed or term['source'] in seen
                or term.get('action') not in {'keep', 'replace', 'add'}
                or not isinstance(term.get('target'), str) or not 0 < len(term['target'].strip()) <= 200):
            raise ValueError('Invalid preset term, action or duplicate alias')
        seen.add(term['source'])
    instructions = data.get('context_rule', ORADO_RULE)
    if not isinstance(instructions, str) or not 0 < len(instructions.strip()) <= 10000:
        raise ValueError('Invalid context rule')
    paths = ['knowledge/dictionary/entries.json', 'knowledge/dictionary/_meta.json', 'knowledge/rules.json', 'knowledge/_versions.json']
    before = {name: (root / name).read_bytes() if (root / name).exists() else None for name in paths}
    with tempfile.TemporaryDirectory(prefix='orado-preset-') as directory:
        staged = Path(directory)
        for name in paths:
            if before[name] is not None:
                (staged / name).parent.mkdir(parents=True, exist_ok=True)
                (staged / name).write_bytes(before[name])
        if (root / 'config.json').exists():
            config = json.loads((root / 'config.json').read_text(encoding='utf-8'))
            (staged / 'config.json').write_text(json.dumps({'target_lang': config.get('target_lang', '')}), encoding='utf-8')
        manager = DictionaryManager(staged, target_lang='vi')
        added = replaced = preserved = 0
        for term in supplied:
            existing = manager.find_term(term['source'])
            if term['action'] == 'keep':
                preserved += 1
                continue
            if existing:
                if term['action'] != 'replace':
                    raise ValueError('Replacing an existing term requires explicit replace confirmation')
                if existing.get('target') != term['target'].strip() or not existing.get('locked'):
                    manager.update_entry(existing['id'], target=term['target'].strip(), locked=True, origin='user')
                    replaced += 1
            else:
                if term['action'] != 'add':
                    raise ValueError('Term to replace no longer exists')
                manager.add_entry(term['source'], term['target'].strip(), locked=True, origin='curated')
                added += 1
        rules = RuleManager(staged, target_lang='vi')
        rule = next((rule for rule in rules.list_all() if rule.get('name') == 'ORADO Domino / Tournament' and rule.get('target_lang') == 'vi'), None)
        rule_changed = False
        if rule is None:
            rule = rules.add('ORADO Domino / Tournament', custom_instructions=instructions.strip(), target_lang='vi')
            rule_changed = True
        elif rule.get('custom_instructions') != instructions.strip():
            rule = rules.update(rule['id'], custom_instructions=instructions.strip())
            rule_changed = True
        if added or replaced or rule_changed:
            VersionTracker(staged).increment('dictionary')
        changed = [name for name in paths if (staged / name).exists() and (staged / name).read_bytes() != before[name]]
        if data.get('snapshot_hash') != memory_hash(root):
            raise RuntimeError('Project terminology changed during confirmation')
        written = []
        try:
            for name in changed:
                atomic_write(root / name, (staged / name).read_bytes())
                written.append(name)
        except OSError:
            for name in reversed(written):
                if before[name] is None:
                    (root / name).unlink(missing_ok=True)
                else:
                    atomic_write(root / name, before[name])
            raise
    return {'added': added, 'replaced': replaced, 'preserved': preserved, 'rule_id': rule['id']}


ORADO_RULE = '''For this Domino tournament document translated into Vietnamese:
- float/di-float towards the nearest score group below means "đẩy xuống nhóm điểm thấp hơn"; floated up to fill a higher table means "đôn lên bàn trên". Preserve the direction in the source.
- Table proves/scorecard means a statistical "bảng"; Table 1/players per table means a playing "bàn".
- P1/table winner is "Nhất bàn", not champion of the entire tournament.
- Choose Vietnamese word order at paragraph level while keeping styling and linked terminology attached to the correct words. Never duplicate conditionals or punctuation across text slots.'''
