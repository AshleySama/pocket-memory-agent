# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Project an explicit order and attributed remedies for a blocked step."""
import re

from .citation_guard import apply_guard
from .labeled_passages import make_source


TARGET = r'(?P<target>[A-Za-z0-9\u3400-\u9fff·_-]{2,28}?)'
WHY = r'(?:为什么|为何|怎么|什么原因导致)'
FAILED = (r'(?:刷|拿|领|得|取|办|交|报|做|查|找)不(?:出来|到|了|成|上去)|'
          r'(?:获取|领取|提交|办理|完成|申请|通过|交接|签收|发放)(?:不了|失败|不通过)|'
          r'(?:无法|不能)(?:获取|领取|提交|办理|完成|申请|通过|签收)')
ONGOING = r'(?:一直|始终|总是|总|老是)?'
FAILURE = ONGOING + r'(?:' + FAILED + r')'
QTAIL = r'(?:[，,]?(?:这|那)?(?:可能)?(?:是)?(?:什么原因|怎么回事|怎么办|如何排查|该怎么处理))?'
ASK = (
    re.compile(TARGET + r'(?:' + WHY + r')?' + FAILURE + QTAIL),
    re.compile(WHY + r'(?:我|我们)?' + FAILURE + TARGET),
)
HEADER = re.compile(r'(?m)^(?:标题[：:]\s*|#{1,4}\s+)([^\r\n]+)')
ARTICLE = re.compile(r'(?m)^文章\s*\d+\s*$')
ORDER = re.compile(r'(?P<label>[^，,。；;！!？?\r\n：:]{0,28}?(?:顺序|次序))'
                   r'(?:必须|应当|应|通常)?(?:是|为|如下)?\s*[：:]\s*'
                   r'(?P<items>[^。；;\r\n]{3,225})')
ITEM = re.compile(r'(?P<name>[A-Za-z0-9\u3400-\u9fff _-]{2,28})'
                  r'(?:[（(][^()（）\r\n,，、。]{1,42}[）)])?')
QUALIFIER = re.compile(r'仅|只适用|除外|例外|除非|相反|作废|撤销|变更|另行|另有|仅限|更正')
DISPUTE = re.compile(r'(?:上(?:个|述|一(?:个|条)?)|前(?:述|一(?:个|条)?))'
                     r'(?:\s*(?:答案|回答|说法|办法|建议|方案))?\s*(?:不对|有误|不准确|不正确|错误)')
STATEMENT = re.compile(r'[^。；;\r\n]+')
CAUSE_BOUNDARY = re.compile(r'\s+(?=(?:还|另)?有(?:一|另)种可能|还有一种情况|另一个原因)')
GUIDANCE = re.compile(r'可能是|原因(?:是|在于|为)|(?:建议|请)(?:先|检查|核对|重试|重新|确认|开启|改用)|'
                      r'先.{1,52}(?:再|然后|不出就)|(?:如果|若).{2,60}(?:可|能|则|应|请)|'
                      r'^多.{1,5}(?:几次|几遍)|(?:取消|撤回).{0,14}(?:单独|重新)|'
                      r'(?:必须|务必|不得|禁止)|除非|例外|除外')
ABSOLUTE = re.compile(r'[,，](?:一般|通常)?[^，,\s]{0,9}(?:肯定|保证|一定|百分之百|百分百)'
                      r'(?:能|会)[^，,\s]{1,12}(?=\s|$)')
CONDITION = re.compile(r'除非|仅|只有|必须|需先|不得|前提|否则|但(?:应|要|须)|'
                       r'若|如果|限于|例外|条件|遇到|未获|尚未|不同意|暂停')
BENEFIT = re.compile(r'(?:如果|若)(?:有|启用|使用|开启)([\w\-]{2,16})[，,](?:能|可|将)')


def blocked_target(question, note):
    query = re.sub(r'^(?:请)?(?:根据|依据|参考)[《【]' + re.escape(note['title']) +
                   r'[》】](?:回答)?[：:,，\s]*', '', question.strip())
    query = re.sub(r'^请问(?:一下)?', '', query).strip('？? 。')
    for pattern in ASK:
        match = pattern.fullmatch(query)
        if match:
            return match['target']
    return None


def topical_sections(body, title, target):
    """A heading binds advice to its issue. Preserve offsets in the saved text."""
    headers = list(HEADER.finditer(body))
    if not headers:
        return [(0, len(body))] if target in title and len(body) <= 1400 else []
    sections = []
    for i, header in enumerate(headers):
        if target not in header[1]:
            continue
        start = header.end()
        end = headers[i + 1].start() if i + 1 < len(headers) else len(body)
        marker = ARTICLE.search(body, start, end)
        sections.append((start, marker.start() if marker else end))
    return sections


def order_for(section, lo, target):
    chains = list(ORDER.finditer(section))
    if len(chains) != 1:
        return None
    chain = chains[0]
    premise = re.split(r'[。；;\n]',section[:chain.start()])[-1] + chain['label']
    if (CONDITION.search(premise) or QUALIFIER.search(chain[0]) or
            re.search(r'(?:并非|不是|不一定|不用|不需要|无固定|通常)', chain[0])):
        return None
    values = re.split(r'\s*(?:→|->|[，,、])\s*', chain['items'].strip())
    members = [ITEM.fullmatch(value) for value in values]
    if not 2 <= len(members) <= 12 or not all(members):
        return None
    names = [m['name'].strip() for m in members]
    # A source can abbreviate a member of a named family (X之Y → X).
    selected = [i for i, name in enumerate(names) if target == name or
                any(target.startswith(name + join) and target[len(name + join):] in chain['label']
                    for join in ('之', '的') if len(target) > len(name + join))]
    if len(set(names)) != len(names) or len(selected) != 1:
        return None
    i = selected[0]
    parts = ['一条记录给出的顺序是' + ' → '.join(values) + '。']
    if i:
        parts.append(target + '的前一项是' + names[i - 1] + '。')
    if i + 1 < len(names):
        parts.append('、'.join(names[i + 1:]) + '列在它之后。')
    return ''.join(parts), (lo + chain.start(), lo + chain.end()), chain.end()


def supporting_ranges(text, origin, covered_tools):
    """Retain qualification tails even when an imported sentence contains spaces."""
    spans = []
    for m in STATEMENT.finditer(text):
        edges = [m.start()] + [b.start() for b in CAUSE_BOUNDARY.finditer(text,m.start(),m.end())] + [m.end()]
        for start, end in zip(edges, edges[1:]):
            clean = text[start:end].strip()
            start = text.index(clean, start, end) if clean else end
            if not GUIDANCE.search(clean):
                continue
            if len(clean) > 220:
                return None
            # A quoted guarantee is not evidence that this step always works.
            # If the guarantee is an isolated clause, retain adjacent advice
            # and conditionals as separate verbatim spans. Qualifiers inside
            # the clause make it unsuitable for this projection.
            claim = ABSOLUTE.search(clean)
            windows = [(0,len(clean))]
            if claim and not QUALIFIER.search(claim[0]):
                windows = [(0,claim.start()), (claim.end(),len(clean))]
            for left,right in windows:
                phrase = clean[left:right].strip()
                if not GUIDANCE.search(phrase):
                    continue
                pos = start + clean.index(phrase,left,right)
                benefit = BENEFIT.search(phrase)
                if benefit and benefit.start() and not CONDITION.search(phrase[:benefit.start()]):
                    pos += benefit.start()
                    phrase = phrase[benefit.start():]
                # Drop a second bare endorsement only if an explicit conditional
                # recommendation for the identical tool is already in this file.
                for tool in covered_tools:
                    resource = re.escape(tool)
                    phrase = re.sub(r'[,，](?:最好|建议)(?:有|使用|启用|开启)' + resource + '$','',phrase)
                    numbered = re.match(r'1[.、．\s]*' + resource + r'[,，]\s*2[.、．\s]+',phrase)
                    if numbered:
                        pos += numbered.end()
                        phrase = phrase[numbered.end():]
                    phrase = re.sub(r'\s+(?:开|开启|启用|使用)' + resource +
                                    r'(?:即可|重试|刷|办理|处理)?$','',phrase)
                spans.append((origin + pos,origin + pos + len(phrase)))
    return spans


def records_for(note, target):
    body = note['content']
    sections = topical_sections(body, note['title'], target)
    if any(QUALIFIER.search(h[1]) and target not in h[1] for h in HEADER.finditer(body)):
        return []
    covered_tools = {m[1] for start,end in sections for m in BENEFIT.finditer(body,start,end)}
    ordered = []
    advice = []
    has_remedy = False
    for start, end in sections:
        excerpt = body[start:end]
        if len(excerpt) > 2300 or re.search(r'已作废|废止|撤销原|取代旧|现变更为|勘误|更正为', excerpt):
            return []
        if ORDER.search(excerpt):
            order = order_for(excerpt, start, target)
            if not order or ordered:
                return []
            summary, span, last = order
            ordered.append((summary, [span]))
            tail = excerpt[last:].strip('。 \t\n\r')
            if not tail:
                continue
            # Conditions following the chain belong to that chain. Keep both
            # sides of an explicit disagreement together instead of merging
            # mutually disputed advice into a new mandatory prerequisite.
            if len(tail) > 250:
                return []
            offset = body.index(tail, start + last, end)
            turn = DISPUTE.search(tail)
            if turn:
                former = tail[:turn.start()].strip('。 \t\r\n')
                other = tail[turn.end():].strip('。 \t\r\n')
                if not former or not other:
                    return []
                has_remedy = True
                boundary = offset + turn.start()
                # A trailing social aside or statement of completion adds no
                # action to the alternative. Keep any actual condition intact.
                aside = re.search(r'(?<=。)\s*(?:顺便|顺带|希望能帮到|祝你)',other)
                if aside and not (CONDITION.search(other[aside.start():]) or QUALIFIER.search(other[aside.start():])):
                    other = other[:aside.start()].strip()
                other_end = body.index(other, boundary, end) + len(other)
                ordered.extend([
                    ('一位答复者建议：“' + former + '”。', [(offset, boundary)]),
                    ('另一位答复者提出不同处理：“' + other.rstrip('。') + '”。',
                     [(boundary, other_end)]),
                ])
            else:
                has_remedy = bool(GUIDANCE.search(tail))
                ordered.append(('同段的补充说明：“' + tail + '”。', [(offset, offset + len(tail))]))
            continue
        if DISPUTE.search(excerpt):
            return []
        # Only use complete short advice/causal clauses. Never infer an
        # unconditional remedy from a conditional quote or a retry anecdote.
        ranges = supporting_ranges(excerpt, start, covered_tools)
        if ranges is None:
            return []
        if ranges:
            phrases = ['“' + body[a:b] + '”' for a,b in ranges]
            advice.append(('资料另有排查建议：' + '；'.join(phrases) + '。', ranges))
    records = ordered + advice
    if (not ordered or not (has_remedy or advice) or len(records) > 8 or
            sum(len(s) for s, _ in records) > 1050):
        return []
    return records


def prepare(question, notes, scope, ocr):
    if not scope.explicit or scope.strict or scope.unresolved or len(scope.pairs) != 1:
        return None
    sid, fields = next(iter(scope.pairs.items()))
    if fields != {'content'} or (ocr.get(sid) or '').strip():
        return None
    note = notes[sid]
    target = blocked_target(question, note)
    body = note.get('content') or ''
    if not target or len(body) > 100000 or re.search(r'\[\d+\]', body):
        return None
    records = records_for(note, target)
    if not records:
        return None
    sources = []
    lines = []
    for i, (text, ranges) in enumerate(records, 1):
        sources.append(make_source(note, ranges, i))
        lines.append(text + f' [{i}]')
    reply = apply_guard(dict(answer='\n'.join(lines), sources=[], provided_sources=sources,
                             trace=dict(generation_calls=0, messages=[], rendering='ordered_troubleshooting')))
    return dict(mode='single_free_text', sources=sources, direct_record_response=reply)
