# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Project exact description cells from one complete, saved four-column schema."""
import re

from .enumerated_list import original_span, source_record
from .field_boundary import parse_schema
from .source_scope import norm


_SCOPE = re.compile(
    r'^(?:(?:请问|请|只看|仅看|只根据|根据|在)\s*)*'
    r'(?:(?:包含|含有|含)\s*(?P<key>[A-Za-z_][A-Za-z0-9_]*)\s*的\s*)?'
    r'《(?P<title>[^《》]+)》(?:里面|里|内|中)?[，,:：]?')
_NAME = r'(?:(?:分别|各自|各)?(?:对应(?:的)?|叫(?:作|做)?|是)?(?:什么|哪个|哪一个)字段(?:名)?|(?:对应的)?字段名(?:分别)?是什么)'
_TYPE = r'(?:返回什么类型|返回类型(?:分别)?(?:是什么|是什么类型|是哪些)|各自的返回类型是什么)'
_COMPARE_TYPE = r'(?:(?:两者|它们|二者)(?:的)?)?(?:返回)?类型(?:是否(?:相同|一样|一致)|一样吗|相同吗|一致吗|一不一样)'
_TAIL = re.compile(r'的?'+_NAME+r'[,、?。;]*(?:(?:和|以及|并给出)?(?:'+_TYPE+r')|(?:'+_COMPARE_TYPE+r'))[?。!]*$')


def select_rows(request, rows):
    """Cover the full request against whole labels, rejecting alternate parses."""
    descriptions = {}
    for row in rows:
        key = norm(row['description'])
        if key:
            descriptions.setdefault(key,[]).append(row)
    q = norm(request)
    plans = []
    for end in range(1,len(q)):
        tail = _TAIL.fullmatch(q[end:])
        if not tail:
            continue
        subjects = q[:end]
        for first in descriptions:
            if not subjects.startswith(first):
                continue
            rest = subjects[len(first):]
            if not rest:
                labels = [first]
            else:
                connector = re.match(r'以及|和|与|及|、',rest)
                if not connector or rest[connector.end():] not in descriptions:
                    continue
                labels = [first,rest[connector.end():]]
            if len(set(labels))!=len(labels) or any(len(descriptions[key])!=1 for key in labels):
                return None
            compare = bool(re.search(_COMPARE_TYPE,tail[0]))
            if compare and len(labels)<2:
                continue
            selected = [descriptions[key][0] for key in labels]
            if len({r['name'] for r in selected})!=len(selected):
                return None
            if any(sum(r['name']==v['name'] for r in rows)!=1 for v in selected):
                return None
            plans.append((selected,compare))
    return plans[0] if len(plans)==1 else None


def prepare(question, notes):
    if '字段' not in question or '类型' not in question:
        return None
    scope = _SCOPE.match(question)
    if not scope:
        return None
    candidates = [n for n in notes.values() if norm(n['title'])==norm(scope['title'])]
    discriminator = scope['key']
    if discriminator:
        # Resolve only the explicit source locator. A non-TSV namesake that
        # also mentions this identifier makes the source selection ambiguous.
        identifier = re.compile(r'(?<![A-Za-z0-9_])'+re.escape(discriminator)+r'(?![A-Za-z0-9_])')
        candidates = [n for n in candidates if identifier.search(n['content'])]
    if len(candidates)!=1:
        return None
    note = candidates[0]
    if any(n.get('parent_note_id')==note['id'] for n in notes.values()):
        return None
    body = note['content']
    schema = parse_schema(body)
    if not schema or not schema['complete'] or schema['format']!='tsv':
        return None
    rows = schema['rows']
    if discriminator and sum(r['name']==discriminator for r in rows)!=1:
        return None
    plan = select_rows(question[scope.end():],rows)
    if not plan:
        return None
    selected, compare = plan
    spans = [original_span(body,r['char_start'],r['char_end_exclusive'],note) for r in selected]
    source = source_record(note,1,spans[0],spans)
    source.update(display_spans=spans,display_evidence_count=len(spans),
                  display_evidence='\n'.join(s['quote'] for s in spans),
                  location='保存正文 · 字段记录')
    lines = [f"{r['description']}的字段名为 {r['name']}，返回类型为 {r['type']}。[1]" for r in selected]
    if compare:
        same = len({r['type'] for r in selected})==1
        lines.append('两者的返回类型'+('相同。' if same else '不同。')+'[1]')
    response = dict(answer='\n\n'.join(lines),answer_status='answered',sources=[source],
                    provided_sources=[source],trace=dict(messages=[],generation_calls=0,
                                                         rendering='exact-schema-descriptions'))
    return dict(mode='single_free_text',sources=[source],direct_record_response=response)
