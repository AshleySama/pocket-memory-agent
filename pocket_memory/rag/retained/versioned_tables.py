# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Compare one named row/column in two selected editions, with dated authority."""
import re
from dataclasses import dataclass
from datetime import date

from .citation_guard import apply_guard
from .field_projection import strip_scopes
from .labeled_passages import make_source
from .table_contract import norm
from .version_authority import resolve_authority
from .version_conflict import query_as_of


AS_OF = re.compile(r'(?:截至|截止到?|在)\s*(\d{4})年(\d{1,2})月(\d{1,2})[日号]')
VERSION_ASK = re.compile(r'(?:现行|生效依据|施行依据|(?:按|采用|适用|执行)(?:哪|何))')
STATUS_WORD = re.compile(r'生效|施行|执行|废止|停用|取代|替代|批准|失效|作废')
CONDITION = re.compile(r'除外|另有|例外|但|除非|仅适用|不适用|如果|如遇|特殊情况|附注|备注|[①-⑳*]')


@dataclass
class EditionValue:
    sid: int
    identity: tuple
    entity: str
    field: str
    value: str
    unit: str
    ranges: list


def row_field(table, question):
    name_col = table['key']
    # Match the whole saved identity. Fuzzy aliases are unsuitable for selecting a version.
    found = [r for r in table['rows'] if norm(r['values'][name_col]) in question]
    fields = [(i, h) for i, h in enumerate(table['headers']) if i != name_col and norm(h) in question]
    if len(found) == len(fields) == 1:
        return found[0], fields[0]


def read_unit(body, table):
    header = table['header_start']
    before = body[:header].rstrip('\r\n')
    unit = re.search(r'(?:^|\n)[ \t]*单位\s*[:：]\s*([^\s|。；;]{1,25})[ \t]*$', before)
    start = unit.start() + (before[unit.start()] == '\n') if unit else header
    residual = body[:start] + '\n' + body[table['rows'][-1]['end']:]
    if any(line.strip() and not STATUS_WORD.search(line) for line in residual.splitlines()):
        return None
    if CONDITION.search(body):
        return None
    return (unit.group(1) if unit else '', (start, len(before)) if unit else None)


def query_contract(q, entity, field):
    supported, as_of = query_as_of(q)
    if not supported:
        return None
    q = AS_OF.sub('', q)
    # Consume every requested fact. For any extra question return control to the reader.
    q = q.replace(norm(entity), '').replace(norm(field), '')
    request = re.compile(
        r'根据|依据|对照|结合|和|与|及|的|两份(?:办法|文件|资料|规定)|两版|这两版|'
        r'各自|分别|各|对比|比较|多少|是什么|为|是|应当|应该|应|目前|现在|当时|'
        r'执行|采用|适用|按|哪(?:一)?(?:版|份)|请|并|给出|说明|提供|'
        r'生效依据|施行依据|引用原文|依据|[\s，,。.?？、：:；;]'
    )
    if request.sub('', q):
        return None
    return as_of or date.today()


def prepare(question, notes, scope, ocr, tables):
    ui_scope = getattr(notes, 'ask_scope', None)
    selected = ui_scope and ui_scope.restricted and not ui_scope.document_ids
    if (not VERSION_ASK.search(question) or not (selected or scope.explicit) or scope.unresolved or scope.strict
            or len(scope.pairs) != 2):
        return None
    q = norm(strip_scopes(question, notes))
    if not VERSION_ASK.search(q):
        return None
    records = []
    for sid, fields in scope.pairs.items():
        if fields != {'content'} or ocr.get(sid) or len(tables[sid]) != 1:
            return None
        note = notes[sid]
        body = note['content']
        if len(body) > 16000 or re.search(r'\[\d+\]', body):
            return None
        table = tables[sid][0]
        match = row_field(table, q)
        units = read_unit(body, table)
        if not match or units is None:
            return None
        row, (pos, field) = match
        unit, unit_range = units
        entity = row['values'][table['key']]
        key = (norm(entity), norm(table['headers'][table['key']]), norm(field))
        value = row['values'][pos]
        if not value or (unit and not re.fullmatch(r'[+−-]?\d[\d,.]*', value)):
            return None
        ranges = [(table['header_start'], table['header_end']), (row['start'], row['end'])]
        if unit_range:
            ranges.append(unit_range)
        records.append(EditionValue(sid, key, entity, field, value, unit, ranges))
    a, b = records
    if a.identity != b.identity or (a.value, norm(a.unit)) == (b.value, norm(b.unit)):
        return None
    as_of = query_contract(q, a.entity, a.field)
    if as_of is None:
        return None
    versions = [(notes[r.sid]['title'], r.sid) for r in records]
    decision = resolve_authority(versions, {s: notes[s] for _, s in versions}, as_of=as_of)
    sources = []
    lines = []

    def cite(sid, ranges):
        index = len(sources) + 1
        sources.append(make_source(notes[sid], ranges, index))
        return f'[{index}]'

    for record in records:
        lines.append(f'《{notes[record.sid]["title"]}》的{record.entity}，{record.field}为'
                     f'{record.value}{record.unit}。' + cite(record.sid, record.ranges))
    proof = []
    for sid, start, end in decision.evidence:
        ref = cite(sid, [(start, end)])
        proof.append(ref)
        lines.append('“' + notes[sid]['content'][start:end] + '”' + ref)
    conclusion = decision.reason
    if decision.winner is not None:
        if not proof:
            return None
        conclusion = f'截至{as_of.isoformat()}，应执行《{versions[decision.winner][0]}》。'
    lines.append(conclusion + ''.join(proof))
    reply = apply_guard(dict(answer='\n'.join(lines), sources=[], provided_sources=sources,
                             trace=dict(generation_calls=0, messages=[], rendering='versioned_table')))
    return dict(mode='single_free_text', sources=sources, direct_record_response=reply)
