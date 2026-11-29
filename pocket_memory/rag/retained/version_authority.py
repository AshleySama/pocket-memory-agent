# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Resolve explicit, attributable statements of policy status in selected source text."""
from dataclasses import dataclass
from datetime import date
import re


@dataclass(frozen=True)
class Decision:
    winner: int | None
    reason: str
    evidence: tuple


_DATE = r'\d{4}(?:年\d{1,2}月\d{1,2}日|[-/.]\d{1,2}[-/.]\d{1,2})'
_SENTENCE = re.compile(r'(?:[^。！？!?；;\r\n]|[；;](?=\s*(?:在此之前|在此以前|此前|在此期间)))+[。！？!?；;]?')
_QUOTED = re.compile(r'“[^”]*(?:”|$)|「[^」]*(?:」|$)|『[^』]*(?:』|$)|"[^"]*(?:"|$)')
_SCOPE = re.compile(r'仅(?:限|适用于|适用|对)|仅在|只适用于|适用范围\s*[:：]|在[^，。；：]{1,12}范围内')
_HYPOTHETICAL = re.compile(r'示例|举例|反例|假设|假如|转述|引用示意|参考样例|据称|传闻|听说|质疑|据说')
_PREDICATE = re.compile(r'^(?:(?:当前|目前|现行)?(?:审批状态|文件状态|版本状态|状态)\s*[:：]\s*)?')
_SELF = r'(?:本(?:版(?:本)?|规定|办法|规程|通知|细则|制度|文件|草案|流程)|该版本)'
_INTERPRETATION = re.compile(r'^由[\u4e00-\u9fff]{1,20}(?:负责)?解释[，,]\s*')
_ABSENCE = re.compile(r'(?:没有|未(?:见|标(?:记|注|明)|注明|载明|明确|提供)|无)(?:标(?:记|注|明)|可核实的)?'
                      r'(?:生效(?:日期|时间|依据|记录)|批准(?:日期|记录|依据)|审批记录)')
_PENDING = re.compile(r'(?:目前|当前|仍然|仍|尚)?(?:待(?:审(?:批|议|核)?|核准|批准)|尚待(?:审批|批准)|未(?:获|经)?批准|'
                      r'(?:尚|暂|仍)?未(?:正式)?生效|仅为草案|征求意见(?:稿|中)|草案待审)(?:中|状态)?')
_RETIRED = re.compile(r'(?:已(?:经)?|现已)?(?:被)?(?:正式)?(?:废止|废除|废弃|作废|撤销|撤回|停用|失效|停止(?:执行|适用|施行))')
_APPROVED = re.compile(r'(?:已(?:经)?(?:获(?:得)?|通过)?|经)(?:[\u4e00-\u9fff]{1,10}(?:会|部|局|处|办))?'
                       r'(?:批准|审批通过|获批|审核通过|审议通过)')
_EFFECT = r'(?:生效|施行|实施|执行)'
_ACTIVE = re.compile(r'(?:(?:已(?:经)?|现已|现行|正式)(?:正式)?(?:生效|施行|实施)|现行有效|当前有效|现行执行中|执行中|生效中)')
_DATED = re.compile(rf'(?:自|从|于|将于|已于)?(?P<day>{_DATE})\s*(?:起|开始)?\s*(?:正式)?(?P<action>{_EFFECT}|废止|作废|停用|失效)|'
                    rf'(?:生效日期|施行日期|生效时间)\s*[:：为]\s*(?P<field>{_DATE})')
_COLLECTIVE = re.compile(r'^(?:两(?:份|版|个版本|项规定)|两者|二者)(?:文件|规定|草案|版本|办法)?(?:都|均|皆|均尚|均未)?')
_AUTHORIZER = re.compile(r'^(?:经)?(?!(?:假如|假设|如果|建议|拟|待|未经|没有|据称|听说|仅))'
                         r'[\u4e00-\u9fff]{0,16}(?:办公室|委员会|管理层|部门|部|局|处|科|办|组|院|会)'
                         r'(?:已经|已)?(?:正式)?(?:批准|核准|决定)\s*[:：]?\s*')


def _status(predicate, as_of, historical):
    """Match the entire status clause. A subordinate phrase cannot establish effect."""
    text = _PREDICATE.sub('', predicate.strip(' \t:：，,。；;'), count=1)
    approved = _APPROVED.match(text)
    if approved:
        rest = text[approved.end():].lstrip(' ，,并且')
        if not rest:
            return None if historical else 'approved'
        text = rest
    if _PENDING.fullmatch(text):
        return None if historical else 'pending'
    if _ABSENCE.match(text) and not re.search(r'但是|但|不过', text):
        return 'absence'
    dated = _DATED.fullmatch(text)
    if dated:
        try:
            day = date(*map(int, re.findall(r'\d+', dated['day'] or dated['field'])))
        except ValueError:
            return None
        withdrawn = dated['action'] in {'废止', '作废', '停用', '失效'}
        if day > as_of:
            return None if withdrawn else 'future'
        return 'retired' if withdrawn else 'active'
    if not historical and _ACTIVE.fullmatch(text):
        return 'active'
    if not historical and _RETIRED.fullmatch(text):
        return 'retired'
    return None


def _reference_pattern(name):
    # Book title quotes provide an unambiguous boundary even for overlapping names.
    return rf'(?:《{re.escape(name)}》|{re.escape(name)}(?![甲乙丙丁版稿本\dA-Za-z]))'


def _linked_transition(text, refs, when):
    """Bind ‘同日’ and ‘此前’ only to one named enactment in the same sentence."""
    for new in range(2):
        old = 1 - new
        enactment = re.match(rf'{refs[new]}[：:，,\s]*(?:{_APPROVED.pattern}[，,]\s*)?'
                             rf'(?:自|从|将于|于)?({_DATE})\s*(?:起|开始)?(?:正式)?{_EFFECT}[，,；;]\s*', text)
        if not enactment:
            continue
        try:
            starts = date(*map(int, re.findall(r'\d+', enactment[1])))
        except ValueError:
            continue
        second = text[enactment.end():]
        if re.fullmatch(rf'{refs[old]}(?:自)?(?:同日|该日)(?:起)?(?:正式)?(?:废止|作废|停用|失效)', second):
            return new, ('active', 'retired') if starts <= when else ('future', None)
        if re.fullmatch(rf'(?:在此之前|在此以前|此前)[，,\s]*(?:仍|继续|仍然|仍按|仍然按)'
                        rf'(?:按|按照)?(?:执行|施行|适用|沿用){refs[old]}', second):
            return new, ('future', 'active') if starts > when else ('active', None)
    return None


def resolve_authority(versions, notes, *, as_of=None):
    """Return a conclusion and half-open (source_id, start, end) original text spans.

    Version identities are explicit (name, source_id) pairs. An independent notice
    can establish status only by naming the version to which its predicate applies.
    """
    fallback = '所选资料给出两种规定，缺少能确定哪一版适用的生效依据。'
    if len(versions) != 2:
        return Decision(None, fallback, ())
    names = [name.strip().strip('《》').strip() for name, _ in versions]
    if not all(names) or names[0] == names[1]:
        return Decision(None, fallback, ())
    refs = [_reference_pattern(name) for name in names]
    today = date.today()
    when = as_of or today
    historical = when != today
    states = [set(), set()]
    spans = []
    replacements = []
    restricted = False
    shared_absence = ''
    for sid, note in notes.items():
        body = note.get('content') or ''
        owners = [i for i, (_, source_id) in enumerate(versions) if source_id == sid]
        if _HYPOTHETICAL.search(note.get('title') or ''):
            continue
        quoted = [m.span() for m in _QUOTED.finditer(body)]
        scoped_document = bool(_SCOPE.search(note.get('title') or '') or
                               re.search(r'(?:^|[\n。；])\s*(?:适用范围[:：]|本(?:版|规定|办法|通知|文件)仅(?:限|适用))', body))
        prior_enactment = None
        for match in _SENTENCE.finditer(body):
            text = match[0].strip()
            previous, prior_enactment = prior_enactment, None
            if (not text or text.endswith(('？', '?')) or _HYPOTHETICAL.search(text) or
                    any(a < match.end() and b > match.start() for a, b in quoted)):
                continue
            offset = match.start() + len(match[0]) - len(match[0].lstrip())
            span = (sid, offset, offset + len(text))
            text = text.rstrip('。；;！!').strip()
            if _SCOPE.search(text) or scoped_document:
                if owners or any(re.search(ref, text) for ref in refs):
                    restricted = True
                    if _SCOPE.search(text):
                        spans.append(span)
                continue
            text = _AUTHORIZER.sub('', text, count=1)
            if previous and len(owners) == 1:
                owner = owners[0]
                other = 1 - owner
                other_title = rf'(?:《[^》\n]+》[（(]{refs[other]}[）)]|{refs[other]})'
                if re.fullmatch(rf'{other_title}(?:同时|自同日起|同日)(?:废止|停用|作废|失效)', text):
                    # A future enactment must not retire an earlier edition today.
                    if previous == 'active':
                        states[other].add('retired')
                        replacements.append((owner, span))
                    spans.append(span)
                    continue
            transition = _linked_transition(text, refs, when)
            if transition:
                new, (new_status, old_status) = transition
                states[new].add(new_status)
                if old_status:
                    states[1-new].add(old_status)
                if old_status == 'retired':
                    replacements.append((new, span))
                spans.append(span)
                continue
            # A clause with no named subject can be a shared absence/pending record
            # only when both version provisions were identified in this same source.
            collective = _COLLECTIVE.match(text)
            if collective and owners == [0, 1]:
                predicate = text[collective.end():]
                status = _status(predicate, when, historical)
                if status in ('absence', 'pending'):
                    for indices in states:
                        indices.add(status)
                    spans.append(span)
                    if status == 'absence':
                        shared_absence = predicate
                continue
            # Commas introducing another named subject start an independent clause.
            # Other commas stay attached (e.g. approval followed by its effective date).
            segments = re.split(rf'[，,]\s*(?=(?:{refs[0]}|{refs[1]}))', text)
            for part in segments:
                subject = None
                predicate = part.strip()
                for i in sorted(range(2), key=lambda idx: len(names[idx]), reverse=True):
                    named = re.match(refs[i], predicate)
                    if named:
                        subject = i
                        predicate = predicate[named.end():].lstrip(' ：:，,')
                        break
                if subject is None:
                    if len(owners) != 1:
                        continue
                    subject = owners[0]
                    predicate = re.sub(rf'^{_SELF}', '', predicate, count=1).lstrip(' ：:，,')
                    predicate = _INTERPRETATION.sub('', predicate, count=1)
                other = 1 - subject
                # Explicit replacement alone establishes precedence only together
                # with independent proof the replacing text is in force.
                if re.fullmatch(rf'(?:已|已经|现已)?(?:由|被){refs[other]}(?:正式)?(?:取代|代替|替代)', predicate):
                    if not historical:
                        replacements.append((other, span))
                    continue
                relation = re.fullmatch(rf'(?:(.+?)[，,]\s*)?(并|同时)?(?:已|已经)?(?:正式)?(?:取代|代替|替代|废止){refs[other]}', predicate)
                if relation:
                    prefix = relation[1]
                    if prefix:
                        state = _status(prefix, when, historical)
                        if state != 'active':
                            if state:
                                states[subject].add(state)
                                spans.append(span)
                            continue
                        states[subject].add('active')
                        spans.append(span)
                    if not historical or (prefix and _DATED.fullmatch(prefix) and relation[2] == '同时'):
                        replacements.append((subject, span))
                    continue
                status = _status(predicate, when, historical)
                if status:
                    states[subject].add(status)
                    spans.append(span)
                    if owners == [subject] and len(segments) == 1 and _DATED.fullmatch(predicate):
                        prior_enactment = status

    evidence = tuple(dict.fromkeys([*spans, *(s for _, s in replacements)]))
    if restricted:
        return Decision(None, '资料含适用范围限制，需要先核对该事项是否落入相应范围，才能确定执行版本。', evidence)
    eligible = [i for i in range(2) if states[i] == {'active'}]
    replacing = {i for i, _ in replacements}
    if len(replacing) > 1:
        return Decision(None, '两版的替代记录互相矛盾，资料不足以确定应执行哪一版。', evidence)
    if len(replacing) == 1 and next(iter(replacing)) in eligible:
        winner = next(iter(replacing))
        return Decision(winner, f'「{names[winner]}」有生效依据，资料还明确记载它取代「{names[1-winner]}」。', evidence)
    for i, status in enumerate(states):
        if 'active' in status and status.intersection({'pending', 'future', 'retired'}):
            return Decision(None, f'「{names[i]}」同时出现生效和待生效或停用记录，现有资料不足以确认执行版本。', evidence)
    if all('active' in s for s in states):
        return Decision(None, '两版都有生效表述，所选资料未能确定适用顺序或哪版取代另一版。', evidence)
    if len(eligible) == 1:
        winner = eligible[0]
        other = 1 - winner
        unavailable = {'pending': '仍待批准或尚未生效', 'future': '所列生效日期尚未到达', 'retired': '已有停用依据'}
        reasons = [label for code, label in unavailable.items() if code in states[other]]
        if reasons and not replacements:
            return Decision(winner, f'「{names[winner]}」有生效依据，「{names[other]}」' + '，且'.join(reasons) + '。', evidence)
        if not replacements and states[other] <= {'approved', 'absence'}:
            return Decision(None, f'资料能确认「{names[winner]}」已生效，但不足以确认「{names[other]}」的效力或两版的优先关系。', evidence)
    if any('future' in s for s in states):
        return Decision(None, '资料中的生效日期尚未到达，现有证据不足以确定当前应执行哪一版。', evidence)
    if any('approved' in s for s in states):
        return Decision(None, '资料中的批准记录没有说明何时生效，也不足以判定两版的适用顺序。', evidence)
    if shared_absence and all(s == {'absence'} for s in states):
        return Decision(None, f'原文记载两版{shared_absence}，因此无法确认哪一版应当执行。', evidence)
    return Decision(None, fallback, evidence)
