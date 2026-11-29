# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""A requested cross-tab list identity cannot be established by count alone."""
import re

from .closed_list_context import COUNT
from .enumerated_list import original_span, source_record
from .source_scope import HOME, MEMBER, SourceScopes, member


_REFERENCE = re.compile(
    r'(?P<tab>' + MEMBER + r')(?:中|里|上)?(?:所|曾)?(?:说|列|提|写)(?:到|及|过|出|明|的){0,3}'
    r'(?P<count>' + COUNT + r'[项个条种类点步])(?P<label>[\u3400-\u9fffA-Za-z]{2,18}?)'
    r'(?=吗|呢|么|能否|是否|能逐|在本|在这|有没有|能在|[，,。；;？?]|$)')
_CHECK = re.compile(r'逐项|逐条|一一|能否找到|找得到|能找到|是否列[出明]|有没有列|是否对应|能对上')
_LIST_MARKER = re.compile(r'(?m)^\s*(?:[-*+•·]\s+|[（(]?[\d一二三四五六七八九十]+[.、．)）])'
                          r'|第[一二三1-3][，、,:：]|其[一二三][，、,:：]|首先[，,]|其次[，,]|最后[，,]')


def prepare(question, notes):
    if not _CHECK.search(question) or not re.search(r'(?:只|仅)(?:看|用|读|按|根据|限)',question):
        return None
    reference = _REFERENCE.search(question)
    if not reference or re.search(r'另外|并且|再请|还要回答|同时|分别解释|以及',question):
        return None
    resolved = SourceScopes(notes).resolve(question)
    if not resolved or resolved['status']!='resolved' or len(resolved['allowed'])!=1:
        return None
    sid = int(next(iter(resolved['allowed'])).split(':')[1])
    note = notes[sid]
    origin = member(reference['tab'])
    family = note.get('parent_note_id') or sid
    local = member(note.get('tab_name') or '首页')
    if local in HOME:
        local = '首页'
    if origin in HOME:
        origin = '首页'
    if (local == origin or not note.get('parent_note_id') and local != '首页'
            or origin!='首页' and sum((n.get('parent_note_id')==family and
                    member(n.get('tab_name') or n['title'])==origin) for n in notes.values())!=1):
        return None
    body = note['content']
    label = reference['label']
    origin_names = HOME if origin=='首页' else {reference['tab']}
    if (not body.strip() or len(body)>3500 or label[-2:] in body or any(n in body for n in origin_names)
            or re.search(r'\[\[|详见|另见|省略|\.\.\.|…',body) or _LIST_MARKER.search(body)):
        return None
    # We can certify only the absence of an explicit mapping in the full,
    # permitted tab. No access to the other tab's text is necessary.
    span = original_span(body,0,len(body),note)
    src = source_record(note,1,span,[span])
    src.update(coverage_complete=True,location=f'保存正文 · {local}',display_context=body)
    target = reference['count']+label
    text = f'仅凭“{local}”无法逐项确认{reference["tab"]}所说的{target}。在所选页中未能核实哪些内容对应那份清单。[1]'
    response = dict(answer=text,sources=[src],provided_sources=[src],answer_status='insufficient_evidence',
                    trace=dict(messages=[],generation_calls=0,rendering='scoped-list-identity-check'))
    return dict(mode='single_free_text',sources=[src],direct_record_response=response)
