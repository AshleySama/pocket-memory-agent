# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Attach a saved reporting-period heading to an already selected passage."""
import hashlib
import re

from .registry import actual_sources


_PERIOD = re.compile(r'(?<!\d)(?:20\d{2}年(?:第?[一二三四1-4]季度|上半年|下半年)?|'
                     r'(?:[一二三四五六七八九十]{1,2})五(?=[”"’』]?时期))')
_REPORT = re.compile(r'(?:[“"‘『]?(?:20\d{2}年(?:第?[一二三四1-4]季度|上半年|下半年)?|'
                     r'[一二三四五六七八九十]{1,2}五)[”"’』]?)(?:时期|度)?'
                     r'(?:工作|经营|生产|业务|建设|项目)?(?:回顾|总结|计划|规划|安排|报告|目标|执行情况)')
_NUMBERED = re.compile(r'^(?:[一二三四五六七八九十]+[、．.]|[（(][一二三四五六七八九十\d]+[）)])')


def period_sections(body):
    sections = []
    active = None
    for line in re.finditer(r'[^\r\n]+', body):
        heading = line[0].strip()
        if not heading:
            continue
        clean = re.sub(r'^#{1,6}\s*', '', heading)
        is_report = bool(_REPORT.fullmatch(clean))
        # Only visibly subordinate numbered subheads may inherit the time scope.
        # An unrecognized short heading or new embedded article ends it.
        barrier = (len(heading) <= 55 and not re.search(r'[。！？!?；;]', heading)
                   and not _NUMBERED.match(heading)) or bool(re.match(r'^(?:文章\s*\d|Title:|标题[:：]|#)', heading))
        if active and (is_report or barrier):
            sections.append((*active, line.start()))
            active = None
        if is_report:
            term = _PERIOD.search(clean)
            if term:
                active = (term[0], line.start(), line.end())
    if active:
        sections.append((*active, len(body)))
    return sections


def with_period_heading(question, sources, notes):
    core = re.sub(r'《[^》]*》', '', question)
    periods = set(_PERIOD.findall(core))
    if (len(periods) != 1 or not re.search(r'多少|几(?:倍|户|人|元|项|个)', core)
            or not sources or len({s.get('source_id') for s in sources}) != 1
            or any(s.get('source_type') != 'note' or s.get('kind') != 'content' for s in sources)):
        return None
    body = notes.get(sources[0].get('source_id'), {}).get('content') or ''
    matches = [s for s in period_sections(body) if s[0] in periods]
    if len(matches) != 1:
        return None
    _, start, end, boundary = matches[0]
    title = body[start:end]
    if any(title in s.get('evidence', '') for s in sources):
        return None
    result = []
    for s in sources:
        raw = s.get('raw_evidence') or []
        if (not raw or not any(re.search(r'\d', str(x.get('quote',''))) for x in raw)
                or not all(x.get('field') == 'content' and type(a := x.get('char_start')) is int
                           and type(b := x.get('char_end_exclusive')) is int
                           and end <= a < b <= boundary and body[a:b] == x.get('quote') for x in raw)):
            result.append(s)
            continue
        quoted = dict(field='content', char_start=start, char_end_exclusive=end, quote=title)
        evidence = title + '\n' + s['evidence']
        key = hashlib.sha256((s['node_id'] + str((start,end)) + evidence).encode()).hexdigest()[:24]
        result.append(dict(s, raw_evidence=[quoted,*raw], evidence=evidence, excerpt=evidence,
                           node_id='period:'+key, evidence_id='period:'+key,
                           prompt_block=f'[{s["index"]}] {s["title"]}\n{evidence}'))
    return result if any(a is not b for a,b in zip(result,sources)) else None


def prepare(question, staged, stable):
    if staged.get('mode') != 'preserved_v19' or staged.get('ordinary_prepared') is not None:
        return None
    original = actual_sources(staged)
    revised = with_period_heading(question, original, stable.notes)
    if revised is None:
        return None
    messages = stable.contract.messages(question, revised)
    count = stable.contract.count(messages)
    if count + 512 + 128 > 3072:
        return None
    return dict(mode='single_free_text', sources=revised, messages=messages, input_tokens=count,
                context_fits=True, baseline_route=staged['baseline_preparation']['route'],
                evidence_bridge=dict(selection='original_reporting_period_heading'), assembly=[])
