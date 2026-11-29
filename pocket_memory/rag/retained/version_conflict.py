# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Compare opposite, explicitly attributed process orders in the selected sources."""
import re
from dataclasses import dataclass
from datetime import date

from .citation_guard import apply_guard
from .labeled_passages import lines, make_source
from .source_scope import TITLE, norm
from .version_authority import resolve_authority


ORDER = re.compile(
    r'(?:首先|先行|先)\s*(?P<first>[^，,。；;：:、！？?\n]{1,32}?)[，,、\s]*'
    r'(?:然后|随后|之后再|后再|再行|再)\s*(?P<second>[^，,。；;：:、！？?\n]{1,32})(?=[，,。；;：:！？?\s]|$)')
VERSION = (r'(?:(?:第?[一二三四五六七八九十\d]+版|修订版|修订稿|试行版|试行稿|'
           r'现行版|原版|旧版|新版|初稿|定稿|正式版)|'
           r'(?:草案|方案|版本|规程|办法|制度|规定|稿件)[甲乙丙丁A-Da-d一二三四\d]+|'
           r'[甲乙丙丁A-Da-d](?:稿|版|案))')
LABEL = re.compile(r'^(?:[《【](?P<title>[^》】]{1,60})[》】]|(?P<version>' + VERSION + r'))'
                   r'\s*(?:(?:中)?(?:规定|要求|载明|写明|明确|约定|记载|写道)(?:为)?)?'
                   r'\s*[：:，,]?\s*')
QUALIFIER = re.compile(r'仅|只限|只适用|如果|若|除外|除非|例外|否则|但是|但[须需应]|'
                       r'适用于|情况下|情形下|不适用|不得|禁止|不要求|无需|免于|'
                       r'紧急|特殊|遇到|遇有|必要时|另行|另有')
QUESTION = re.compile(r'先|后[做办]|顺序|次序|孰前|哪(?:一)?(?:步|个|项)在前|'
                      r'以[哪谁]|按哪|执行哪|听哪|采用哪|遵[从循]哪|'
                      r'现行|生效|哪个版本|哪[个一]?[版份稿]|规定.{0,8}(?:冲突|矛盾)|'
                      r'两.{0,5}(?:怎么写|如何规定|分别|说法)')
OTHER_ASK = re.compile(r'多少|多少钱|金额|原因是什么|怎么办理审批|'
                       r'由谁|给谁|交谁|谁[来负审批签办发]|负责人|何时|多久|在哪|在哪里|例外|为什么这样安排|'
                       r'(?:分别)?列出所有|全部步骤|完整流程|所有流程|全部流程')
DATE = re.compile(r'(\d{4})[年/.-](\d{1,2})[月/.-](\d{1,2})日?')
ALTERNATIVES = re.compile(r'先(?P<a>[\w]{2,20}?)\s*[,，]?还是(?:应该|应当|应)?先?'
                          r'(?P<b>[\w]{2,20}?)(?:[呢吗么]?(?=[,，;；。？?！!]|$))')
STATUS = re.compile(r'生效|废止|作废|取代|替代|签发|施行|执行版本|以.{1,24}为准')
OTHER_TIME = re.compile(r'当时|那时|过去|当年|去[年月]|明[年月]|昨天|明天|上个?'
                        r'(?:星期|周|月|季度)|下个?(?:星期|周|月|季度)|年初|年底|'
                        r'\d{4}年|\d{4}[-/.]\d{1,2}|\d{1,2}(?:月|日)|生效前|生效后')


def query_as_of(question):
    """Return (supported, date); None is the current date, never a guessed past day."""
    query = TITLE.sub('', question)
    dates = DATE.findall(query)
    rest = DATE.sub('', query)
    if (len(dates) > 1 or OTHER_TIME.search(rest)
            or (dates and re.search(r'之前|之后|以前|以后|前后|期间', rest))
            or (not dates and re.search(r'截至|截止到', query))):
        return False, None
    try:
        return True, date(*map(int, dates[0])) if dates else None
    except ValueError:
        return False, None


@dataclass(frozen=True)
class Clause:
    label: str
    sid: int
    ranges: tuple
    actions: tuple
    context: str
    named: bool


def heading(text):
    match = LABEL.match(text.lstrip('# ').strip())
    if match and not text.lstrip('# ').strip()[match.end():].strip('：:'):
        return match['title'] or match['version']
    return None


def records(note):
    """Take whole provision sentences; keep subject, conditions and source offsets."""
    body = note['content']
    clauses = []
    current_heading = None
    for a, _, line in lines(body):
        for part in re.finditer(r'[^。！？!?]+(?:[。！？!?]|$)', line):
            text = part[0].strip()
            if not text:
                continue
            start = a + part.start() + len(part[0]) - len(part[0].lstrip())
            span = (start, start + len(text))
            matches = list(ORDER.finditer(text))
            if not matches:
                name = heading(text)
                if name:
                    current_heading = (name, span)
                elif line.startswith('#'):
                    current_heading = None
                # A condition in an adjacent sentence may qualify a rule. A
                # direct comparison cannot safely detach it from the clause.
                if QUALIFIER.search(text):
                    return None
                continue
            if len(matches) != 1 or re.search(r'(?:再|随后|然后).{0,34}(?:再|随后|然后)', text):
                return None
            order = matches[0]
            label = LABEL.match(text)
            label_end = label.end() if label else 0
            if label_end > order.start():
                return None
            ranges = (span,)
            if label:
                name = label['title'] or label['version']
            elif current_heading:
                name, label_span = current_heading
                ranges = (label_span, span)
            else:
                name = note['title']
            prefix = norm(text[label_end:order.start()]).strip(' ,:;')
            prefix = re.sub(r'(?:必须|应当|需要|应|须)$', '', prefix)
            tail = text[order.end():].strip(' ，,；;。.!！?？')
            # An extra requirement or another transaction must be interpreted
            # by the full reader. Do not discard it to manufacture symmetry.
            if (tail or re.search(r'假设|假如|如果|倘若|假定|设想|示例|举例|例如|假想|'
                                  r'反例|错误示范|能否|是否|讨论|考虑|猜测|不曾', prefix)
                    or re.search(r'(?:不|不得|不可|严禁|不能|禁止|无需|不应|不宜|不必|不要|切忌|勿|别)$', prefix)):
                return None
            actions = tuple(norm(order[key]).strip() for key in ('first', 'second'))
            if any(len(action) < 2 for action in actions) or actions[0] == actions[1]:
                return None
            clauses.append(Clause(name, note['id'], ranges, actions, prefix, bool(label or current_heading)))
    return clauses


def comparison(question, clauses, material):
    if len(clauses) != 2:
        return False
    a, b = clauses
    if (norm(a.label) == norm(b.label) or a.actions != b.actions[::-1]
            or (a.sid == b.sid and not (a.named and b.named))
            or a.context != b.context):
        return False
    # Distinct scenarios (e.g. routine vs. rush processing) naturally
    # prescribe different orders; matching verbs alone cannot imply a conflict.
    if a.sid != b.sid and not a.context:
        first = norm(a.label)
        second = norm(b.label)
        common = {first[i:i + 2] for i in range(len(first) - 1)
                  if first[i:i + 2] in second}
        generic = {'办法', '制度', '流程', '规程', '规定', '版本', '草案', '方案', '通知',
                   '工作', '管理', '操作', '修订', '试行', '执行', '文件', '细则'}
        if not common - generic:
            return False
    query = norm(TITLE.sub('', question))
    if OTHER_ASK.search(query) or not QUESTION.search(query):
        return False
    asked = ALTERNATIVES.search(query)
    mentions = [action for action in a.actions if action in query]
    if '还是' in query:
        if not asked:
            return False
        mentions = [asked['a'], asked['b']]
        matches = [[action for action in a.actions if action.startswith(word)] for word in mentions]
        if any(len(found) != 1 for found in matches) or matches[0] == matches[1]:
            return False
    if mentions:
        for extra in re.split(r'[，,；;？?。]|另外|顺便|并请|还[需要]', query)[1:]:
            if (re.search(r'谁|什么|怎么|如何|是否|能否|吗|要不要|需不需要', extra)
                    and not re.search(r'次序|顺序|哪一步|依据|两版|两份|规定|版本|生效|优先|'
                                      r'执行哪|按哪|怎么写|哪份|哪一份', extra)
                    and not all(action in extra for action in a.actions)):
                return False
        if len(mentions) != 2:
            return False
        # A question containing both verbs can still introduce a wholly
        # different process. Check the subject before its first action against
        # the provision context and actual document identity.
        first_mention = min(query.index(action) for action in mentions)
        prefix = DATE.sub('', query[:first_mention])
        prefix = re.sub(r'根据|依据|参考|结合|回答|请问|请|麻烦|想知道|截至|截止到|'
                        r'当日|现在|目前|当前|实际|到底|应该|应当|必须|需要|到底|'
                        r'究竟|顺序|办理|能否|应|先|在|要|是|该|和|与|及|时|[\W_]', '', prefix)
        identity = [norm(material[v.sid]['title']) for v in (a, b)] + [a.context]
        if prefix and not any(prefix in value for value in identity):
            return False
        return True
    # A purely referential question can use its selected sources. A new,
    # unbound subject such as another business process goes to the full reader.
    generic = re.sub(
        r'根据|依据|结合|回答|请问|这两|哪一|哪个|哪份|哪些|两份|两版|两种|这'
        r'|二者|两者|它们|对照|分别|怎么|如何|应该|应当|需要|到底|究竟|'
        r'目前|当前|现在|实际|正式|已经|已|在|为准|以|按|采用|遵循|适用|执行|'
        r'内容|文件|条款|资料|材料|版本|规定|规程|办法|草案|方案|稿件|'
        r'办理|顺序|次序|先后|冲突|优先|说法|生效|依据|有效|'
        r'什么|没有|是否|有没有|哪个|写|哪|一|份|种|版|和|与|说|是|的|谁|该|办|了|吗|呢|各|有|[\W_]',
        '', query)
    return not generic


def prepare(question, notes, scope, ocr, *, has_documents=False):
    ui_scope = getattr(notes, 'ask_scope', None)
    selected = bool(ui_scope and ui_scope.restricted and not ui_scope.document_ids)
    query = norm(TITLE.sub('', question))
    exhaustive = not (scope.explicit or selected)
    asked = ALTERNATIVES.search(query)
    if (scope.strict or scope.unresolved or not scope.pairs or not QUESTION.search(query)
            or (not exhaustive and len(scope.pairs) > 4)):
        return None
    if exhaustive and (not asked or has_documents or len(notes) > 8 or set(notes) != set(scope.pairs)
                       or sum(len(n.get('content') or '') for n in notes.values()) > 24000):
        return None
    material = {}
    other_notes = []
    clauses = []
    for sid, fields in scope.pairs.items():
        note = notes.get(sid)
        if not note or fields != {'content'} or (ocr.get(sid) or '').strip():
            return None
        body = note.get('content') or ''
        if not body or len(body) > 25000 or re.search(r'\[\d+\]', body):
            return None
        if exhaustive and not all(term in norm(body) for term in asked.groups()):
            other_notes.append(note)
            continue
        found = records(note)
        if found is None or (exhaustive and not found):
            return None
        if exhaustive:
            covered = {v.ranges[-1] for v in found}
            for a, b, line in lines(body):
                if (all(term in norm(line) for term in asked.groups())
                        and not any(a <= start < end <= b for start, end in covered)):
                    return None
        material[sid] = note
        clauses.extend(found)
    if not comparison(question, clauses, material):
        return None
    if exhaustive:
        for note in other_notes:
            # A separate status notice, an unresolved competing version, or
            # an ordered provision concerning these actions needs full reading.
            text = norm(note['title'] + '\n' + note['content'])
            if (STATUS.search(text) or any(norm(v.label) in text for v in clauses)
                    or (ORDER.search(text) and any(term in text for term in asked.groups()))):
                return None
    date_supported, as_of = query_as_of(query)
    if not date_supported:
        return None
    decision = resolve_authority([(v.label, v.sid) for v in clauses], material, as_of=as_of)
    sources = []
    answer = []
    for version in clauses:
        note = material[version.sid]
        sources.append(make_source(note, version.ranges, len(sources) + 1))
        start, end = version.ranges[-1]
        quote = note['content'][start:end]
        prefix = '' if quote.startswith((version.label, '《'+version.label+'》')) else version.label+'：'
        answer.append(prefix+quote+f' [{len(sources)}]')
    support_ids = []
    for sid, start, end in dict.fromkeys(decision.evidence):
        if sid not in material or not (0 <= start < end <= len(material[sid]['content'])):
            return None
        idx = next((i for i, v in enumerate(clauses, 1)
                    if v.sid == sid and (start, end) in v.ranges), None)
        if idx is None:
            sources.append(make_source(material[sid], [(start, end)], len(sources)+1))
            idx = len(sources)
            quote = material[sid]['content'][start:end]
            answer.append('关于版本效力，原文写道：“'+quote+'”'+f' [{idx}]')
        support_ids.append(idx)
    if decision.winner is not None and not support_ids:
        return None
    reason = decision.reason
    if decision.winner is not None:
        i = decision.winner
        first, second = clauses[i].actions
        reason += f' 按{clauses[i].label}所列条件办理时，先{first}，再{second}。'
        support_ids.append(i + 1)
    links = ''.join(f'[{i}]' for i in dict.fromkeys(support_ids or [1, 2]))
    answer.append(reason+' '+links)
    reply = apply_guard(dict(answer='\n'.join(answer), sources=[], provided_sources=sources,
                             trace=dict(generation_calls=0, messages=[], rendering='version_conflict')))
    return dict(mode='single_free_text', sources=sources, direct_record_response=reply)
