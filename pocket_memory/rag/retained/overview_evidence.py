# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Omit distant notes only when a single-subject overview has complete local evidence."""
import re


_QUESTION = re.compile(
    r'(?:请问|我想知道)?(?P<subject>[\w· -]{3,32}?)'
    r'(?:哪里好|哪儿好|好在哪里|(?:有何|有什么|有哪些)(?:特点|特色|优点|优势|亮点|吸引人的地方)'
    r'|的(?:特点|特色|优点|优势|亮点)(?:是什么|有哪些))[？?。！!]*$'
)
_COMPLEX = re.compile(r'[和与及或跟比]|分别|同时|各自|除了|两份|两篇|哪些|什么|上述|前述|这个|那个|它的|是否|何时|条件|例外|除外|不能|不得')
_DEPENDENT = re.compile(r'附录|附件|补充|例外|附则|勘误|更正|修订|另有规定|另行规定|未尽事宜|前述|上文|上述|该处|此处|此地|这里|又称|别称|简称')
_REFERENCE = re.compile(r'\[\[|\]\(|<a\b|《|详见|另见|参见', re.I)
_TAG = re.compile(r'</?[A-Za-z][^<>]*>')
_SHARED_TERM = re.compile(r'(?=([\u3400-\u9fff]{3}))|([a-z][a-z\d_-]{2,})', re.I)


def _terms(text):
    return {a or b for a, b in _SHARED_TERM.findall(text.casefold())}


def unrelated_note_ids(question, trace, ranked, packed, notes):
    """Both existing rankings must independently separate one complete note.

    Work on already loaded originals. Never shorten a citation, separate tabs,
    apply an absolute top-k, or infer that low score alone means irrelevant.
    """
    match = _QUESTION.fullmatch(question.strip())
    if (not match or _COMPLEX.search(match['subject']) or trace.get('scope') or trace.get('scope_resolution')
            or getattr(getattr(notes, 'ask_scope', None), 'restricted', False)
            or trace.get('rerank_model') != 'FlashRank/ms-marco-MultiBERT-L-12'
            or len(packed) < 2):
        return set()
    subject = match['subject'].strip().casefold()
    hits = trace.get('retrieved') or []
    if not hits or not ranked or not subject:
        return set()
    leader_id = ranked[0]['source_id']
    group = [s for s in packed if s['source_id'] == leader_id]
    if (not group or hits[0]['source_id'] != leader_id
            or min(hits[0]['score'], ranked[0]['score']) < 0.5
            or any(s.get('source_verification') != 'unique_original_span' for s in packed)):
        return set()

    leader = notes[leader_id]
    body = leader['content']
    # A short, wholly supplied original is sufficient to discuss this one
    # subject. Retain the old context if even one substantive interval is absent.
    if len(body) > 8000 or _DEPENDENT.search(body) or _REFERENCE.search(body):
        return set()
    spans = sorted((r['char_start'], r['char_end_exclusive']) for s in group
                   for r in s['raw_evidence'] if r['field'] == 'content')
    end = 0
    for lo, hi in spans:
        if body[end:lo].strip():
            return set()
        end = max(end, hi)
    plain = _TAG.sub('', body).casefold()
    if body[end:].strip() or subject not in plain or not leader.get('title'):
        return set()

    others = {h['source_id'] for h in hits} - {leader_id}
    for ranking in (hits, ranked):
        peak = ranking[0]['score']
        if any(row['source_id'] != leader_id and row['score'] >= peak / 10 for row in ranking):
            return set()
    family = leader.get('parent_note_id') or leader_id
    leader_words = _terms(plain + ' ' + leader['title'])
    for sid in others:
        note = notes[sid]
        body = note['content']
        if (note.get('parent_note_id') or sid) == family or len(body) > 8000:
            return set()
        description = ' '.join((note['title'], note.get('tab_name') or '', _TAG.sub('', body))).casefold()
        if (subject in description or leader['title'].casefold() in description
                or note['title'].casefold() in plain or _DEPENDENT.search(description)
                or leader_words.intersection(_terms(description))):
            return set()
    return others.intersection(s['source_id'] for s in packed)
