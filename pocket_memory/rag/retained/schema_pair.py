# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Two explicitly named fields in a saved, typed data dictionary."""
import re

from .enumerated_list import original_span, source_record
from .evidence_layer import ocr_records, parse_schema
from .field_citation import COLLAPSED
from .source_scope import norm


_IDENT = r'[A-Za-z_][A-Za-z0-9_]*'
_HEADER = re.compile(r'字段\s*字段类型\s*字段说明\s*备注')
_SOURCE = re.compile(r'^(?:请问|请|在|根据|只看)?(?:接口\s*(?:ID\s*[:：]?)?\s*\d+|《[^《》]+》)'
                     r'(?:里面|里|内|中)?的?[，,:：]?',re.I)
_PAIR = re.compile(r'(?P<a>'+_IDENT+r')(?:和|与|及|、)(?P<b>'+_IDENT+r')')
_MEANING = r'[\u3400-\u9fff0-9]{1,20}'
_DEFS = re.compile(r'(?:各|分别)(?:表示什么|是什么意思|是什么含义)[，,、]返回类型(?:分别)?是什么'
                   r'|的?(?:含义|意思)和返回类型(?:分别)?是什么')
_PURPOSE = re.compile(r'(?:我(?:要|想)|请)?区分(?P<x>'+_MEANING+r')(?:与|和)(?P<y>'+_MEANING+r')')
_CHECK = re.compile(r'(?:是不是|是否)(?:都|均)表示(?P<value>'+_MEANING+r')[?？。][请]?(?:各自|分别)'
                    r'(?:解释|写出|列出)(?:其|它们的)?含义和返回类型')


def checked_row(body, ocr, schema, name):
    rows = [r for r in schema['rows'] if r['name']==name]
    if len(rows)!=1:
        return None
    row, = rows
    a,b = row['char_start'],row['char_end_exclusive']
    desc = row['description']
    key = re.compile(r'(?<![A-Za-z0-9_])'+re.escape(name+row['type']))
    matches = list(key.finditer(body))
    if (len(matches)!=1 or matches[0].start()!=a or b<=a
            or body[a:b]!=name+row['type']+row['storage']+desc
            or not re.fullmatch(r'[\u3400-\u9fff\d\s，,、：:。；;（）()-]+',desc)
            or not re.fullmatch(r'[\u3400-\u9fff]{1,32}',re.split(r'[:：]',desc)[0].strip())):
        return None
    # The end must also be a typed field boundary; reject unconstrained
    # trailing prose. Internal ASCII and contradictory OCR are ambiguous.
    next_field=COLLAPSED.match(body,b)
    start_field=COLLAPSED.match(body,a)
    if (not start_field or (start_field['name'],start_field['type'])!=(name,row['type'])
            or not next_field or not re.fullmatch(r'_?[a-z][a-z0-9]*(?:[A-Z][a-z0-9]+)*',next_field['name'])
            or not row['storage'] and row['type'] not in ('Array','Object')):
        return None
    if re.search(r'(?<![A-Za-z0-9_])'+re.escape(name)+r'(?![A-Za-z0-9_])',ocr):
        corroborated=[r for r in ocr_records(ocr) if r['name']==name]
        if len(corroborated)!=1 or norm(corroborated[0]['raw'])!=norm(body[a:b]):
            return None
    return row


def prepare(question, scope, notes, ocr):
    if ('返回类型' not in question or scope.unresolved or scope.constrained
            or not scope.explicit or len(scope.pairs)!=1):
        return None
    sid,fields = next(iter(scope.pairs.items()))
    if fields!={'content'}:
        return None
    source = _SOURCE.match(question.strip())
    if not source:
        return None
    rest = re.sub(r'\s+','',question.strip()[source.end():]).strip('？?。')
    pair = _PAIR.match(rest)
    if not pair or pair['a']==pair['b']:
        return None
    tail=rest[pair.end():]
    check = _CHECK.fullmatch(tail)
    purpose = None
    if not check:
        definition = _DEFS.match(tail)
        if not definition:
            return None
        after=tail[definition.end():].lstrip('？?。')
        purpose=_PURPOSE.fullmatch(after)
        if after and not purpose:
            return None
    note=notes[sid]
    body=note['content']
    if len(_HEADER.findall(body))!=1 or not 0<len(body)<=65536:
        return None
    original_ocr=ocr.get(sid) or ''
    schema=parse_schema(body,original_ocr)
    if not schema or schema['format']!='body_with_ocr_anchors':
        return None
    selected=[checked_row(body,original_ocr,schema,pair[k]) for k in ('a','b')]
    if not all(selected):
        return None
    labels=[re.split(r'[:：]',r['description'])[0].strip() for r in selected]
    if check and check['value'] not in labels:
        return None
    if purpose:
        for label,row,key in zip(labels,selected,('x','y')):
            if purpose[key]!=label and not (row['type']=='String' and purpose[key]=='一个'+label):
                return None
    spans=[original_span(body,r['char_start'],r['char_end_exclusive'],note) for r in selected]
    ref=source_record(note,1,spans[0],spans)
    ref.update(display_spans=spans,display_evidence_count=len(spans),location='保存正文 · 字段记录',
               display_evidence='\n'.join(s['quote'] for s in spans))
    lines=[f"{r['name']} 的返回类型为 {r['type']}，原文说明为“{r['description']}”。[1]" for r in selected]
    if check:
        matching=[r['name'] for r,label in zip(selected,labels) if label==check['value']]
        who='两者都' if len(matching)==2 else '只有 '+matching[0]+' '
        lines.append(f"按这两行的原文，{who}标为“{check['value']}”。[1]")
    result=dict(answer='\n\n'.join(lines),answer_status='answered',sources=[ref],provided_sources=[ref],
                trace=dict(messages=[],generation_calls=0,rendering='typed-source-field-pair'))
    return dict(mode='single_free_text',sources=[ref],direct_record_response=result)
