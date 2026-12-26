"""Read-only, user-approved heading/TOC mapping for rebuilt book exports."""
import hashlib
import json
import re

from translation.improvement import align, normalize
from translator.text_guards import visible_text
from orchestration.translation_revision import file_hash

_TOC = re.compile(r'^(?:table of contents|contents|mục lục|目次)\s*$', re.I)
_NUMBERED = re.compile(r'^(?:chapter|chương)\s+(?:\d+|[IVXLCDM]+)(?:\s*[:.\-–—]\s*\S.*|\s*)$', re.I)
_UNNUMBERED = re.compile(r'^(?:prologue|epilogue|preface|afterword|introduction|mở đầu|ngoại truyện|lời tác giả|lời nói đầu)(?:\s*[:\-–—]\s*\S.*)?$', re.I)


def heading_kind(item):
    text = visible_text(item.get('display_text', item.get('text', ''))).strip()
    if not text or len(text) > 240 or _TOC.fullmatch(text):
        return None
    if re.search(r'^[•▪*\-]|https?://|["“”「」]', text):
        return None
    if len(re.findall(r'\b(?:chapter|chương)\s+(?:\d+|[IVXLCDM]+)\b', text, re.I)) > 1:
        return None
    if item.get('node_kind') == 'heading' or item.get('type') == 'heading':
        return ('structural', 2)
    markdown = re.fullmatch(r'(#{1,6})\s+(.+)', text)
    if markdown:
        return ('markdown', min(len(markdown[1]), 3))
    if _NUMBERED.fullmatch(text):
        return ('numbered', 2)
    if _UNNUMBERED.fullmatch(text):
        return ('unnumbered', 2)
    return None


def _toc_entry(text):
    text = text.strip()
    return (bool(re.match(r'^[•▪●◦]\s*', text))
            or len(re.findall(r'\b(?:chapter|chương)\s+\d+', text, re.I)) >= 2
            or bool(re.fullmatch(r'.{1,180}\.{2,}\s*\d+', text)))


def _snapshot(root, file_id, source_data, draft):
    # Bind source mapping and translation content, including metadata; no persisted sidecar.
    digest = hashlib.sha256(json.dumps({'source': source_data, 'draft': draft}, sort_keys=True, ensure_ascii=False).encode())
    manifest = source_data.get('source_document', {})
    filename = manifest.get('filename')
    if filename:
        from pathlib import Path
        if Path(filename).name != filename or any(c in filename for c in '\\/:'):
            raise ValueError('Invalid original source filename')
        actual = file_hash(root / 'source' / filename)
        if actual != manifest.get('sha256'):
            raise ValueError('Original source document changed; reimport before mapping headings')
        digest.update(actual.encode())
    return digest.hexdigest()


def preview(root, file_id, source_data, draft):
    _, rows = align(source_data.get('chunks', []), draft)
    items, headings, regions, warnings = [], [], [], []
    # Short labels in source must stay addressable even if output is incomplete.
    output_chunks = {chunk.get('chunk_index', ci): chunk for ci, chunk in enumerate(normalize(draft))}
    for ci, ii, source, translated in rows:
        source_text = visible_text(source.get('display_text', source.get('text', '')))
        chunk = source_data['chunks'][ci]
        output_chunk = output_chunks.get(chunk.get('chunk_index', ci), {})
        translated_ok = bool(output_chunk.get('translated') and translated and not translated.get('error')
                             and isinstance(translated.get('translation'), str) and translated['translation'].strip())
        text = visible_text(translated['translation']) if translated_ok else source_text
        identity = f'ref:{source["source_ref"]}' if 'source_ref' in source else f'chunk:{ci}:item:{ii}'
        item_id = 'p_' + hashlib.sha256(identity.encode()).hexdigest()[:20]
        items.append({'id': item_id, 'chunk_index': ci, 'item_index': ii,
                      'source': source_text, 'text': text, 'translated': translated_ok,
                      'heading_kind': heading_kind(source)})
    toc_indices = set()
    for index, item in enumerate(items):
        if not _TOC.fullmatch(item['source'].strip()):
            continue
        end = index + 1
        while end < len(items) and _toc_entry(items[end]['source']):
            end += 1
        # A standalone TOC label alone is ambiguous; leave it untouched.
        if end == index + 1:
            warnings.append({'code': 'uncertain_toc', 'item_id': item['id']})
            continue
        ids = [entry['id'] for entry in items[index:end]]
        toc_indices.update(range(index, end))
        regions.append({'id': 'toc_' + item['id'][2:], 'item_ids': ids,
                        'chunk_index': item['chunk_index'], 'item_index': item['item_index'],
                        'excerpt': '\n'.join(entry['source'] for entry in items[index:end])[:1800],
                        'item_count': len(ids)})
    for index, item in enumerate(items):
        if index in toc_indices or item['heading_kind'] is None:
            continue
        reason, level = item['heading_kind']
        title = re.sub(r'^#{1,6}\s+', '', item['text'].strip())
        headings.append({'id': item['id'], 'chunk_index': item['chunk_index'], 'item_index': item['item_index'],
                         'source_title': item['source'].strip(), 'target_title': title,
                         'level': level, 'reason': reason, 'confidence': 'candidate'})
        if not item['translated']:
            warnings.append({'code': 'source_heading_fallback', 'item_id': item['id']})
    return {'snapshot': _snapshot(root, file_id, source_data, draft), 'headings': headings,
            'toc_regions': regions, 'warnings': warnings,
            'limitations': ['rebuilt_translation_only', 'no_page_numbers', 'candidate_mapping_requires_confirmation']}


def build_view(root, file_id, source_data, draft, options):
    mapping = preview(root, file_id, source_data, draft)
    if options.get('snapshot') != mapping['snapshot']:
        raise ValueError('Source or translation changed; preview book structure again')
    ids = options.get('selected_heading_ids', [])
    omitted = options.get('omit_toc_region_ids', [])
    overrides = options.get('title_overrides', {})
    if (not isinstance(ids, list) or not ids or any(not isinstance(value, str) for value in ids)
            or len(ids) != len(set(ids)) or not isinstance(omitted, list)
            or any(not isinstance(value, str) for value in omitted) or len(omitted) != len(set(omitted))
            or not isinstance(overrides, dict)):
        raise ValueError('Invalid book structure selection')
    known = {item['id']: item for item in mapping['headings']}
    regions = {item['id']: item for item in mapping['toc_regions']}
    if set(ids) - set(known) or set(omitted) - set(regions) or set(overrides) - set(ids):
        raise ValueError('Unknown heading or TOC region')
    for title in overrides.values():
        if not isinstance(title, str) or not 0 < len(title.strip()) <= 240 or any(ord(c) < 32 for c in title):
            raise ValueError('Invalid heading title')
    selected = {key: {**known[key], 'title': overrides.get(key, known[key]['target_title']).strip()}
                for key in ids}
    skip = {item_id for key in omitted for item_id in regions[key]['item_ids']}
    # Reconstruct the same flat IDs and source-ordered text without changing data.
    _, rows = align(source_data['chunks'], draft)
    output_chunks = {chunk.get('chunk_index', ci): chunk for ci, chunk in enumerate(normalize(draft))}
    blocks = []
    for ci, ii, source, translated in rows:
        identity = f'ref:{source["source_ref"]}' if 'source_ref' in source else f'chunk:{ci}:item:{ii}'
        item_id = 'p_' + hashlib.sha256(identity.encode()).hexdigest()[:20]
        if item_id in skip:
            continue
        if item_id in selected:
            entry = selected[item_id]
            blocks.append({'kind': 'heading', 'id': item_id, 'text': entry['title'], 'level': entry['level']})
        else:
            ok = output_chunks.get(source_data['chunks'][ci].get('chunk_index', ci), {}).get('translated')
            text = translated.get('translation') if ok and translated and not translated.get('error') else None
            text = text if isinstance(text, str) and text.strip() else source.get('display_text', source.get('text', ''))
            blocks.append({'kind': 'body', 'id': item_id, 'text': visible_text(text)})
    return {'blocks': blocks, 'headings': [block for block in blocks if block['kind'] == 'heading'],
            'toc_title': 'Mục lục', 'warnings': mapping['warnings']}
