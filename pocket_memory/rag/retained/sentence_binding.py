# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Rebind a single answer to a uniquely supplied, complete original sentence."""
import re

from .citation_guard import apply_guard


_ANSWER = re.compile(
    r'\s*([^\[\]【】。！？!?；;\r\n]+)\s*\[(\d+)\][。.]?'
    r'(?:\s*(?:支持资料编号|支持来源|引用来源|来源编号)\s*[：:]\s*\[\2\])?\s*')
_DEFINITION = re.compile(r'([\w·-]{2,32})是([\w·-]{2,36})[，,](.{10,})')
_QUALIFIER = re.compile(r'不|未|仅|只|除|若|假|若非|否则|前提|条件|据称|据说|认为|主张|可能|原定|曾经')
_PUNCT = str.maketrans({'。':'，','、':'，'})


def original_for_invalid_label(question, raw, sources, notes):
    """Recover a rejected quote only when every word and clause break is attested."""
    match = re.fullmatch(r'\s*([\u3400-\u9fff，。、]{16,240})\s*\[(\d+)\][。.]?\s*',raw)
    if not match or any(s.get('index') == int(match[2]) for s in sources):
        return None
    if (not sources or len({s.get('source_id') for s in sources}) != 1
            or any(s.get('kind') != 'content' or s.get('source_type') != 'note' for s in sources)):
        return None
    claim = match[1].rstrip('。').translate(_PUNCT)
    named = re.sub(r'《[^》]*》','',question)
    if not any(a+b in claim for a,b in zip(named,named[1:]) if a.isalpha() and b.isalpha()):
        return None
    sid = sources[0]['source_id']
    body = notes.get(sid,{}).get('content') or ''
    anchor = re.escape(claim).replace('，',r'[。，、]')
    matches = list(re.finditer(anchor,body))
    if len(matches) != 1:
        return None
    start,end = matches[0].span()
    if end >= len(body) or body[end] != '。':
        return None
    # Never remove the beginning of a sentence (negation, scope or condition).
    left = body[:start]
    if left.strip() and not re.search(r'(?:[。！？\r\n]\s*|\[\d{1,3}\]\s+[\u3400-\u9fff]{1,10}\s+)$',left):
        return None
    if re.match(r'\s*(?:但|不过|除外|然而|除非|仅当|前提)',body[end+1:]):
        return None
    quote = body[start:end+1]
    valid = [s for s in sources if claim in ''.join(s.get('evidence','').split()).translate(_PUNCT)]
    if len(valid) != 1:
        return None
    return valid[0]['index'],quote,start,end+1


def bind_single_sentence(question, response, notes):
    trace = response.get('trace', {})
    raw = trace.get('answer_before_citation_guard')
    if trace.get('finish_reason', 'stop') != 'stop' or not isinstance(raw, str):
        return response
    sources = response.get('provided_sources') or []
    if not response.get('sources'):
        original = original_for_invalid_label(question,raw,sources,notes)
        if original:
            idx,quote,start,end = original
            result = dict(response,answer=f'{quote} [{idx}]',sources=[],trace=dict(trace))
            result = apply_guard(result)
            result['trace']['restored_original_quote'] = dict(supplied_index=idx,
                source_id=sources[0]['source_id'],field='content',char_start=start,char_end_exclusive=end)
            return result
    match = _ANSWER.fullmatch(raw)
    if not match:
        return response
    claim, original_id = match[1].strip(), int(match[2])
    old = next((s for s in sources if s.get('index') == original_id), None)
    if not old or old.get('source_type') != 'note' or old.get('kind') != 'content':
        return response
    sid = old.get('source_id')
    if any(s.get('source_type') != 'note' or s.get('source_id') != sid for s in sources):
        return response
    # A quoted title alone cannot establish who or what the question is about.
    q = re.sub(r'《[^》]*》', '', question)
    body = notes.get(sid, {}).get('content') or ''
    aligned = []
    for source in sources:
        if source.get('kind') != 'content':
            continue
        for span in source.get('raw_evidence') or ():
            start, end, quote = (span.get(k) for k in ('char_start','char_end_exclusive','quote'))
            if (span.get('field') != 'content' or not isinstance(start, int) or not isinstance(end, int)
                    or not 0 <= start < end <= len(body) or body[start:end] != quote
                    or quote not in source.get('evidence', '') or not quote.endswith('。')
                    or (start and body[start-1] not in '。！？\r\n')):
                continue
            text = quote[:-1]
            if re.search(r'[。！？!?；;“”「」\[\]\r\n]', text):
                continue
            definition = _DEFINITION.fullmatch(text)
            if definition:
                subject, description, predicate = definition.groups()
                # Only a definitional apposition can have been omitted. The
                # named subject and every character of its predicate must match.
                if (subject in q and predicate not in old.get('evidence', '')
                        and not _QUALIFIER.search(description)
                        and claim == subject + predicate):
                    aligned.append((source['index'], quote, start, end))
    if len(aligned) != 1 or aligned[0][0] == original_id:
        return response
    idx, quote, start, end = aligned[0]
    result = dict(response, answer=f'{quote} [{idx}]', sources=[], trace=dict(trace))
    result = apply_guard(result)
    result['trace']['original_sentence_binding'] = dict(
        original_answer=match[0], original_index=original_id, supplied_index=idx,
        source_id=sid, field='content', char_start=start, char_end_exclusive=end)
    return result
