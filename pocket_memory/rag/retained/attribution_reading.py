# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Answer compact attribution questions from explicit records in one scoped original.

Bindings are grammatical: the subject of a profile, the actor of a decision,
or the court speaking in the operative part of a decision. When an attribution
or a requested qualification cannot be proved the normal reader takes over.
"""
import re

from .citation_guard import apply_guard
from .labeled_passages import make_source
from .monetary_claims import MONEY
from .source_scope import TITLE


NAME = r'[\u3400-\u9fffA-Za-z·]{2,18}?'
CHILD = r'(?:独生女|独生子|女儿|儿子|子女)'
UNSURE = re.compile(r'疑似|传闻|据称|可能|并非|未必|假设|假如|如果|自称|冒称|声称')
CLAUSE = re.compile(r'[^。！？；;\r\n]+')
DECISIONS = r'拒绝|否决|采纳|接受|批准|驳回'
PROPOSALS = r'建议|意见|提议|提案|申请|请求'
STAGE = re.compile(r'(?m)^(?P<label>原判|原审法院|一审法院|二审法院|本院)(?:认为|认定)[，,：:]')
FINDING = r'自首|立功|累犯|从犯|主犯|犯罪未遂|犯罪中止|正当防卫|紧急避险'
PARTY = re.compile(r'(?:被告人|上诉人)([\u3400-\u9fff]{1,5}\d?)(?=违反|违法|犯罪后|因犯|归案|到案|犯[^罪]{1,12}罪)')


def parent_role(q, body):
    requested = re.fullmatch(rf'(?P<who>{NAME})(?:是谁的(?P<child>{CHILD})|的(?:父母|双亲)(?:亲)?(?:分别)?是(?:谁|哪两位)|'
                             rf'是(?:哪两位|哪两个人)的(?P<kind>{CHILD}))', q)
    if not requested:
        return None
    who = re.escape(requested['who'])
    relation = (requested['child'] or requested['kind'] or '')
    role = {'女儿': r'独生女|女儿', '儿子': r'独生子|儿子'}.get(relation, re.escape(relation) if relation else CHILD)
    # The names/roles in both parent slots may themselves be possessive.
    # Keep the compound intact instead of choosing the nearest named relative.
    pair = r'(?P<pair>[^\s。！？；;，,：:、“”「」()（）]{2,32}?(?:与|和|及)[^\s。！？；;，,：:、“”「」()（）]{2,32}?)'
    profile = rf'(?<![\w·]){who}(?:(?:是|系)|\s+(?:男主角|女主角|主人公|主要人物)[。.]\s*)'
    matches = list(re.finditer(profile + pair + rf'(?:的|之)(?P<child>{role})(?=[。！？；;，,\s]|$)', body))
    if not matches or len({m['pair'] for m in matches}) != 1:
        return None
    for m in matches:
        if (UNSURE.search(m[0]) or re.search(r'否认|误称|误作|继子|继女|养子|养女|并非|不是', m[0])
                or re.search(r'(?:不是|并非|未必|并不|谣称|误称|据说|假设|如果|否认)[，,:：“「\s]*$', body[max(0,m.start()-28):m.start()])):
            return None
    for sentence in CLAUSE.finditer(body):
        if (requested['who'] in sentence[0] and re.search(r'父母|双亲|女儿|儿子|身世', sentence[0])
                and re.search(r'有争议|存疑|说法不一|另有说法|辟谣|后来查明|并非|不是',sentence[0])):
            return None
    m = matches[0]
    return [(requested['who']+'是'+m['pair']+'的'+m['child']+'。', [m.span()])]


def proposal_authors(q, body):
    request = re.fullmatch(rf'(?P<who>{NAME})(?P<action>{DECISIONS}|没有采纳|未采纳)(?:了|过)?'
                           rf'(?:谁|哪些人|哪几位|哪几个人)(?:提出)?的(?P<what>{PROPOSALS})', q)
    if not request:
        return None
    who, action, what = request.groups()
    verb = r'(?:拒绝|没有采纳|未采纳)' if action in ('拒绝','没有采纳','未采纳') else re.escape(action)
    author = re.escape(who)
    obj_pattern = rf'[^，,。；;\[\]「」“”]{{2,72}}?的[^的，,。；;\[\]「」“”]{{0,8}}?{what}'
    observed = []
    previous = None
    for sentence in CLAUSE.finditer(body):
        s = re.sub(r'^(?:\s|\[\d+(?:-\d+)?\])+', '', sentence[0])
        start = sentence.end()-len(s)
        if (what in s and re.match(rf'(?:{author}|他|她|其)(?:并|其实|从来)?(?:没有|未|并非|不曾){verb}',s)):
            return None
        match = re.match(rf'(?P<subject>{author}|他|她|其){verb}(?:了|过)?(?P<content>{obj_pattern})(?=[，,\s]|$)',s)
        if match and not UNSURE.search(match[0]):
            refs = []
            if match['subject'] != who:
                # A biography title alone does not resolve a pronoun across
                # speakers. Require an explicit subject in the previous sentence.
                antecedent = previous and re.match(rf'(?:\s|\[\d+(?:-\d+)?\])*({author})(?=与|于|在|曾|任|受|奉|率|获|被|向|提出)', previous[0])
                if not antecedent:
                    previous = sentence
                    continue
                refs.append((previous.start()+antecedent.start(1), previous.end()))
            refs.append((start,start+match.end()))
            observed.append((match['content'],refs))
        previous = sentence
    # If another attributed record names additional proposers, do not silently
    # select a shorter summary. Incomparable statements need the full reader.
    all_objects = {m[1] for m in re.finditer(rf'{verb}(?:了|过)?({obj_pattern})', body)}
    candidates = [(obj,spans) for obj,spans in observed
                  if all(text in obj for text in all_objects)]
    if not candidates:
        return None
    obj, spans = candidates[0]
    return [(who + ('拒绝' if action in ('拒绝','没有采纳','未采纳') else action) + '了' + obj + '。', spans)]


def decision_subject(q):
    q = re.sub(r'^(?:在)?(?:本案|该案|这起案件|本起案件|此案|这份判决书)(?:中|里)?[，,：:\s]*','',q)
    who = r'(?:本案|该案)?(?:的)?(?:被告人|被告|上诉人)'
    finding = rf'(?P<finding>{FINDING})'
    for pattern in (
        rf'(?:本案中?|案件中)?(?:法院)?(?:是否认定|有没有认定|认定)?{who}(?:是否|有无|有没有|是不是|算不算)?'
        rf'(?:构成|属于|有|具有)?{finding}(?:情节)?(?:吗|了|了吗)?',
        rf'{who}(?:是否被|有没有被|被)(?:本案|该案)?法院认定(?:为|有|具有)?{finding}(?:情节)?(?:吗)?',
    ):
        m = re.fullmatch(pattern, q)
        if m:
            return m['finding']
    return None


def case_finding(q, body):
    term = decision_subject(q)
    if not term:
        return None
    records, parties = [], set()
    decisions = list(STAGE.finditer(body))
    for stage in decisions:
        end = body.find('\n', stage.end())
        stop = len(body) if end < 0 else end
        text = body[stage.end():stop]
        parties.update(PARTY.findall(text))
    if len(parties) != 1:
        return None
    who = next(iter(parties))
    for stage in decisions:
        start = stage.end()
        newline = body.find('\n', start)
        for item in CLAUSE.finditer(body, start, len(body) if newline < 0 else newline):
            text = item[0].strip()
            if term not in text:
                continue
            # A definition or argument within a judgment is not its holding.
            if (UNSURE.search(text) or re.search(r'是否|待核|若|法条|第[零一二三四五六七八九十百千\d]+条|辩称|辩护人|辩解|主张|诉称|指控|“|”',text)
                    or not re.match(r'(?:原审)?(?:被告人|上诉人)?' + re.escape(who),text)):
                return None
            marker = re.search(r'(?:并|系|是|有|具有|构成|认定为|认定系|成立|属于|不构成|不具有|不属于|不能认定为)' +
                               re.escape(term) + r'(?:情节)?(?=[，,。；;\s]|$)', text)
            if marker is None or len(text) > 240:
                return None
            negative = bool(re.search(r'无|没有|未|不',text[max(0,marker.start()-3):marker.end()]))
            records.append((stage, item, negative))
    if not records or len({r[2] for r in records}) != 1:
        return None
    stage, item, _ = records[-1]
    prefix = stage['label']+'认定：'
    return [(prefix + item[0].strip()+'。', [stage.span(),item.span()])]


def affirmed_amount(q, body):
    # Only an unqualified affirmance allows an amount in the first operative
    # decision to answer a question about the final award.
    request = re.fullmatch(r'(?:二审|终审)(?:法院|判决)?(?:最终)?(?:确定|确认|判定|判决|维持|认定|判付)?'
                           r'(?:了|的)?(?:什么样的)?(?:赔偿金额|赔偿款|赔偿数额|赔偿总额|赔款)(?:为|是|有)?(?:多少|多少钱|多少元)?',q)
    if not request:
        return None
    orders = list(re.finditer(r'判决如下[：:]\s*',body))
    if len(orders) != 2 or not re.search(r'一审法院(?:认为|认定)|原判认为',body[:orders[0].start()]):
        return None
    first, second = orders
    ending = re.match(r'驳回上诉[，,]\s*维持原判[。.]',body[second.end():])
    if not ending:
        return None
    later = body.find('本判决为终审判决',second.end())
    if later < 0 or re.search(r'改判|部分|撤销|变更|更正|修改',body[second.end():later]):
        return None
    # Bind the first-stage part to a new procedural-stage heading, not to
    # numerical findings or fees in the intervening reasoning.
    next_stage = re.search(r'(?:^|\n)\s*(?:二审中|二审法院|本院认为|本院经审理)',body[first.end():second.start()])
    if not next_stage:
        return None
    first_end = first.end() + next_stage.start()
    if not re.search(r'本院认为|二审法院认为',body[first_end:second.start()]):
        return None
    awards = []
    for item in CLAUSE.finditer(body,first.end(),first_end):
        text = item[0]
        if not re.search(r'赔偿|赔付|赔款',text) or '驳回' in text:
            continue
        amounts = list(MONEY.finditer(text))
        if (len(amounts)!=1 or not re.search(r'(?:限|由|判令)?被告.{1,90}(?:向|赔偿|赔付)', text)
                or not re.search(r'(?:合计|共计|总计|总额|赔款|赔偿款)(?:人民币)?\s*$',text[:amounts[0].start()])):
            return None
        awards.append((item, amounts[0][0]))
    if len(awards)!=1:
        return None
    item, amount = awards[0]
    return [(f'一审判决确定的赔偿金额为{amount}。', [item.span()]),
            (f'二审驳回上诉、维持原判，最终赔偿金额仍为{amount}。', [(second.start(),second.end()+ending.end())])]


def prepare(question, notes, scope, ocr):
    if not scope.explicit or scope.strict or scope.unresolved or len(scope.pairs)!=1:
        return None
    sid, fields = next(iter(scope.pairs.items()))
    if fields!={'content'} or (ocr.get(sid) or '').strip():
        return None
    q = re.sub(r'^(?:请)?(?:根据|依据|参考)\s*《[^》]+》\s*(?:回答)?[，,：:\s]*', '',question)
    if TITLE.search(q):
        return None
    q = re.sub(r'^(?:请问(?:一下)?|请告诉我|请说明)', '',q.strip()).strip(' ？?。')
    note = notes[sid]
    body = note.get('content') or ''
    if not body or len(body) > 80000:
        return None
    for project in (parent_role, proposal_authors, case_finding, affirmed_amount):
        facts = project(q,body)
        if facts:
            lines, sources = [], []
            for i,(text,ranges) in enumerate(facts,1):
                sources.append(make_source(note,ranges,i))
                lines.append(text+f' [{i}]')
            # A conclusion about an upheld amount depends on both operative parts.
            if project is affirmed_amount:
                lines[-1] += '[1]'
            result = apply_guard(dict(answer='\n'.join(lines),sources=[],provided_sources=sources,
                                      trace=dict(generation_calls=0,messages=[],rendering='attributed_original')))
            return dict(mode='single_free_text',sources=sources,direct_record_response=result)
    return None
