# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Read-only saved-original preview. Never changes model inputs or citations."""
import hashlib
import json
import re


_OVERVIEW = re.compile(
    r'^(?:请问|请介绍一下|我想知道)?(?P<topic>[\w· -]{2,40}?)'
    r'(?:好在哪里|哪里|哪儿|怎么样|有什么|有哪些|有何|的特点|的特色|的优势|的优点)'
    r'[^，,。！？?；;、：:]{0,16}[？?。！!]*$'
)
_MULTIPART = re.compile(r'[、与和及或跟比]|分别|同时|各自|除了|相比|两份|两篇|各有|例外|除外')
_CROSS_REFERENCE = re.compile(r'\[\[|《|另见|详见|参见')
_QUALIFIER = re.compile(r'另有规定|例外|但书|如遇|若该|若遇|前述|上述|未尽事宜')
_DEPENDENT_TITLE = re.compile(r'附录|附件|补充|例外|附则|勘误|更正|修订')


def _overview_note_ids(local, sources):
    """Hide distant ranking noise only for a single explicitly grounded topic."""
    prepared = getattr(local, 'prepared', None) or {}
    ordinary = prepared.get('ordinary_prepared')
    if not ordinary or len(ordinary) != 3:
        return None
    trace = ordinary[2]
    if (trace.get('standard_route') not in ('reranked_source_contract', 'ranked_original_sentence_coverage')
            or trace.get('rerank_model') != 'FlashRank/ms-marco-MultiBERT-L-12'):
        return None
    question = (getattr(local, 'question', '') or '').strip()
    match = _OVERVIEW.fullmatch(question)
    if not match or _MULTIPART.search(question):
        return None
    topic = match['topic'].strip().casefold()
    if len(topic) < 2:
        return None

    # All candidate families compete, including documents that cannot yet be
    # shown by the note-only preview. A missing/foreign score keeps the full view.
    families = {}
    for source in sources:
        score = source.get('score')
        if not isinstance(score, (int, float)) or not 0 <= score <= 1:
            return None
        key = (source.get('source_type'), source.get('parent_note_id') or source.get('source_id'))
        families.setdefault(key, []).append(source)
    if len(families) < 2:
        return None
    peak = max(s['score'] for group in families.values() for s in group)
    if peak < 0.5:
        return None
    leaders = [s for group in families.values() for s in group if s['score'] == peak
               and (topic in (s.get('title') or '').casefold()
                    or topic in (s.get('evidence') or '').casefold())]
    if not leaders:
        return None
    leader_titles = {s['title'] for s in leaders if s.get('title')}
    allowed = set()
    for key, group in families.items():
        score = max(s['score'] for s in group)
        for source in group:
            title = source.get('title') or ''
            evidence = source.get('evidence') or ''
            mentions_topic = topic in title.casefold() or topic in evidence.casefold()
            if mentions_topic and _CROSS_REFERENCE.search(evidence):
                return None
            if (mentions_topic or score >= peak / 10 or _DEPENDENT_TITLE.search(title)
                    or _QUALIFIER.search(evidence)
                    or any(f'《{t}》' in evidence or f'[[{t}' in evidence for t in leader_titles)):
                allowed.add(key)
    return allowed


def revision_token(server, revision=None):
    revision = server.store.source_revision() if revision is None else revision
    return hashlib.sha256(json.dumps([server.preview_epoch, revision]).encode()).hexdigest()


def source_preview(server, sources):
    local = getattr(server.rag_pipeline, 'local', None)
    revision = getattr(local, 'revision', None)
    if revision is None or revision != server.store.source_revision():
        return None
    items, seen = [], set()
    allowed = _overview_note_ids(local, sources)
    # No re-ranking, truncation, guessing offsets, or generated excerpt fallback.
    for source in sources:
        if allowed is not None:
            key = (source.get('source_type'), source.get('parent_note_id') or source.get('source_id'))
            if key not in allowed:
                continue
        for member in source.get('citation_members', []):
            if member.get('verification') != 'exact_saved_original':
                continue
            spans = member.get('spans', [])
            if not spans or not all(isinstance(s.get('quote'), str) and s['quote']
                                    and s.get('source_revision') for s in spans):
                continue
            ident = member.get('id')
            if not ident or ident in seen:
                continue
            seen.add(ident)
            sid = member.get('source_id')
            if member.get('source_type') != 'note' or not isinstance(sid, int):
                continue
            parent = member.get('parent_note_id')
            url = f'/api/notes/{parent}?tab_id={sid}' if parent is not None else f'/api/notes/{sid}'
            items.append(dict(id=ident, title=source.get('title') or '未命名资料',
                              source_type='note', source_id=sid, parent_note_id=parent,
                              url=url, tab_name=member.get('tab_name') or '',
                              display_spans=[dict(span) for span in spans],
                              display_evidence='\n'.join(s['quote'] for s in spans),
                              location='图片识别文字（请核对原图）' if any(
                                  s.get('field') == 'ocr_text' for s in spans) else '正文',
                              quotes=[s['quote'] for s in spans]))
    return dict(revision=revision_token(server, revision), items=items,
                label='相关原文，尚未整理为回答')
