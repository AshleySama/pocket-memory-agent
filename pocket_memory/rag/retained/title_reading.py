# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""A simple lookup can quote a whole short, uniquely named plain-text note."""
import re
import unicodedata

from .labeled_passages import direct

_AMENDMENT = re.compile(r'另有规定|另行规定|补充规定|另须|还须|另需|例外|除外|除非|修订|更正|废止|取代|替代原|以.{0,12}为准|新增要求|调整为|改为|更改为|单独规定')


def norm(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text or '')).casefold()


def whole_title(question, candidate):
    query = norm(question).rstrip('?。')
    query = re.sub(r'^(?:请问|请介绍一下|请说明一下|请介绍|请说明|介绍一下|说明一下)', '', query)
    query = re.sub(r'(?:是什么呢|是什么|包括哪些|有哪些)$', '', query)
    if not 4 <= len(query) <= 48:
        return None
    hits = []
    for note in candidate.notes.values():
        title = norm(note['title'])
        parts = title.split(':')
        if len(parts) == 2 and all(2 <= len(part) <= 24 for part in parts):
            subject, facet = parts
            if query in (title, subject+'的'+facet, subject+facet):
                hits.append((note, subject, facet))
    if len(hits) != 1:
        return None
    note, subject, facet = hits[0]
    try:
        saved = candidate.context.store.get_note(note['id'])
    except KeyError:
        return None
    if saved is None or saved.attachment_path or saved.source_type != 'text':
        return None
    facet_pairs = {facet[i:i+2] for i in range(len(facet)-1)}
    for source in (*candidate.notes.values(), *candidate.documents.values()):
        if source is note:
            continue
        title = norm(source.get('title') or source.get('original_name'))
        if ((subject in title and (any(pair in title.replace(subject, '') for pair in facet_pairs)
                                   or title.startswith(subject+':') or _AMENDMENT.search(title)))
                or source.get('parent_note_id') == note['id']):
            return None
    if note.get('parent_note_id') is not None or candidate.bridge.ocr.get(note['id']):
        return None
    # A separately saved amendment may be carried in prose under another
    # name. Leave multi-source decisions to the ordinary evidence pipeline.
    definition = re.compile(re.escape(subject)+r'(?:的|:)?'+re.escape(facet)+r'(?:是|为|包括|如下|:)')
    for node in candidate.nodes:
        meta = node.metadata
        if meta.get('source_type') == 'note' and meta.get('source_id') == note['id']:
            continue
        content = norm(node.text)
        if ((subject in content or facet in content) and _AMENDMENT.search(content)
                or definition.search(content)):
            return None
    body = note.get('content') or ''
    if not 24 <= len(body) <= 480 or subject not in norm(body):
        return None
    if re.search(r'[<>|#\[\]{}]|https?://|附件|参见|详见|另见', body, re.I):
        return None
    parts = list(re.finditer(r'[^\r\n]+', body))
    if not (1 <= len(parts) <= 3) or any(not re.fullmatch(r'\S.*[。！？!?]', p.group()) for p in parts):
        return None
    return direct(note, [p.span() for p in parts], ' [1]\n\n'.join(p.group() for p in parts))
