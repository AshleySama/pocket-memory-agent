# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Withhold an unsupported percentage when the same answer admits the gap."""
import re
from difflib import SequenceMatcher

from .citation_guard import apply_guard


_RATIO = r'(?:比例|占比|比率|百分比|百分率)'
_PERCENT = re.compile(r'\d+(?:\.\d+)?\s*[%％]')
_MISSING = re.compile(r'(?:未明确(?:说明|给出|记载)?|未(?:提及|载明|说明)|没有(?:明确)?(?:给出|记载))[^。，；\n]{0,16}'+_RATIO
                      +r'|'+_RATIO+r'[^。，；\n]{0,10}(?:未明确|未给出|没有说明)')
_OTHER_FORM = re.compile(r'百分之|千分之|全额|全部承担|全数|[一二三四五六七八九十]成|一半|半数|分之|\d\s*[/:：]\s*\d')


def reconcile_ratio(question, response, notes):
    text = response.get('answer') or ''
    q = re.sub(r'《[^》]*》', '', question)
    if (not re.search(_RATIO, q) or re.search(r'计算|换算|推算|分别|[？?；;].+\S', q)
            or not _MISSING.search(text)):
        return response
    lead = re.split(r'[。！？!?\n]', text.strip(), maxsplit=1)[0]
    claims = _PERCENT.findall(lead)
    supplied = response.get('provided_sources') or []
    if len(claims) != 1 or not supplied:
        return response
    # Someone may have written the rate as a fraction or in Chinese. In that
    # case this check alone cannot show that the number lacks a source.
    cited = set(re.findall(r'\[(\d+)\]', lead))
    local = [s for s in supplied if not cited or str(s['index']) in cited]
    evidence = '\n'.join(s.get('evidence','') for s in local)
    if (not evidence or _OTHER_FORM.search(evidence)
            or re.sub(r'\s','',claims[0]).replace('％','%') in re.sub(r'\s','',evidence).replace('％','%')):
        return response
    candidates = {}
    for s in local:
        if s.get('kind') != 'content' or s.get('source_type') != 'note':
            continue
        body = notes.get(s.get('source_id'), {}).get('content') or ''
        for m in re.finditer(r'[^。！？!?；;，,\r\n]+',s.get('evidence','')):
            quote = m[0].strip()
            if not 12 <= len(quote) <= 100 or not re.search(r'\d',quote) or _PERCENT.search(quote):
                continue
            pos = body.find(quote)
            if pos < 0 or body.find(quote,pos+1) >= 0:
                continue
            shared = SequenceMatcher(None, q, quote, autojunk=False).find_longest_match()
            if shared.size >= 6:
                candidates[(s['source_id'],pos,quote)] = (shared.size, s)
    if not candidates:
        return response
    highest = max(score for score,s in candidates.values())
    matches = [(key,s) for key,(score,s) in candidates.items() if score == highest]
    if len(matches) != 1:
        return response
    (sid, start, quote), source = matches[0]
    result = dict(response, answer=f'本次找到的原文记载“{quote}”。[{source["index"]}] '
                  '仅凭这项记录无法确认所问比例。',sources=[],
                  trace=dict(response.get('trace',{})))
    result = apply_guard(result)
    result['trace']['unsupported_percentage_withheld'] = dict(source_id=sid, start=start, quote=quote)
    return result
