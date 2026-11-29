# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""A literal answer for a single, explicitly completed list in saved prose."""
import re

from .closed_list_context import (COUNT, FACET, ITEMS, OPERATIONS, named_fields,
                                  operation_match, question_spec, shared_phrases)
from .enumerated_list import digest, original_span, source_record
from .projection_context import PROGRESS
from .question_plan import number, paragraphs


# Consume the entire tail. A second request or a field subtype belongs to retrieval.
QUESTION_END = re.compile(
    r'(?:哪些|哪几(?:个|项|条|件)?|哪' + COUNT + r'(?:项|条|件事|点|步)|什么)'
    r'(?:信息|字段|内容|事项|材料|资料|项目|要点|东西)?[呢呀啊吗]?[？?。！!\s]*'
    r'(?:把那' + COUNT + r'(?:项|点|条)(?:核对|检查)?(?:内容|事项|要点)?'
    r'(?:说全|列全|列出来)[。！!？?\s]*)?')
GRAMMAR = re.compile(r'都应该|应该|应当|需要|已经|还得|还要|必须|每份|每个|请问|请|的|在|，|,|\s')
HANDOFF = re.compile(r'(?:交付|交出去|交出|提交)(?:以|之)?前$')
# A changed measure, exception, or additional responsibility can govern the list
# without repeating its subject or even using the same verb.
AMENDMENT = re.compile(
    r'除外|除非|以外|除.{1,18}外|否则|例外|豁免|免于|免予|免填|免交|可免|无需|无须|'
    r'另(?:行|有|加|记|需|须|应|要|附)|还(?:须|需|要|应)|也(?:要|须|需|应)|'
    r'补充(?:规定|要求|条件|条款)|追加|加填|补交|加注|增列|加盖|随附|改为|改用|调整为|取消|作废|跳过|省略|不适用|不再|'
    r'仅(?:限|对|适用|在)|只(?:对|限于|适用)|(?:金额|数量|额度).{0,8}(?:达|过|满|高|低)|'
    r'(?:超出|超过|低于|高于|不足).{0,8}(?:[0-9一二三四五六七八九十百千万%]|额度|限额|上限|门槛|时|须|需)|'
    r'(?:开始|即日|之日)起|以.{0,15}为准')
DIRECTIVE = re.compile(r'应|需|须|请|要|不得|不能|禁止|不予|仅|只|若|如遇|适用|有效|到期|截止')
MANDATORY = re.compile(r'一律|应当|应该|务必|必须|须|才可|方可|不得|免填|方能|不予')
FRAMING = re.compile(r'^[^，,。；;]{1,28}(?:定位|目标|用途|作用|价值)(?:是|在于|为)|^适合')
SEQUENCE = re.compile(r'^[^，,。；;]{1,12}先(?:将|把|在).{1,80}[，,]再[^，,。；;]+$')
BOUNDED_STEP = re.compile(r'^[^，,。；;]{1,16}只在[^，,。；;]{1,16}范围内[^，,。；;]+[，,]避免[^，,。；;]+$')
ITEM_START = re.compile(r'^第(' + COUNT + r')[，,、]')
NON_AUTHORITATIVE = re.compile(r'旧版|废止|已过期|草案|反例|错误示范|假设|举例|示例|仅供参考')
# Surrounding material may describe input eligibility, what a statement means,
# or a capability boundary. None grants an exception to an enumerated field.
OTHER_PURPOSE = re.compile(
    r'^[^；;。！？]{1,28}(?:只使用|仅采用|只表达|仅表述|仅表示|能节省)|'
    r'^[^；;。！？]{1,60}(?:不应|不得|不能)(?:进入|上传|公开|披露|代替|取代|写成)')


def descriptive_frame(sentence):
    clauses = re.split(r'[，,]', sentence)
    return FRAMING.match(clauses[0]) and all(
        re.match(r'^(?:而(?:不|非)|并非|不是|不代表|以便|从而)', part.strip())
        for part in clauses[1:])


def independent_purpose(sentence):
    first, *rest = re.split(r'[，,]', sentence)
    return OTHER_PURPOSE.match(first) and all(
        re.match(r'^(?:但|也|仍)?(?:不应|不得|不能)(?:进入|上传|公开|披露|代替|取代|写成)', part.strip())
        for part in rest)


def consumes_subject(question, note, quote, operation):
    action = operation_match(question, operation)
    if not action or not QUESTION_END.fullmatch(question[action.end():]):
        return False
    original = operation_match(quote, operation)
    if not original:
        return False
    lead = quote[:original.start()]
    prefix = question[:action.start()].strip()
    # A question may name its usage setting. It must exist in this note.
    setting = re.match(r'^(.{2,12})时[，,]', prefix)
    if setting:
        local = next((p for _, _, p in paragraphs(note['content']) if quote in p), '')
        occasion = re.sub(r'^对[内外]', '', setting[1])
        if len(occasion) < 2 or occasion not in local or setting[1] not in note['content']:
            return False
        prefix = prefix[setting.end():]
    prefix = re.sub(r'(?:需要|还得|应该|应当|必须|要|得)[，,\s]*$', '', prefix).strip('，, ')
    handoff = HANDOFF.search(prefix)
    if handoff:
        # An unspecified handoff can follow an already completed event. A new
        # recipient, other deadline, or different event must consume its own text.
        completed = re.search(r'([\u3400-\u9fff]{2})后', lead)
        if not completed or completed[1] not in prefix[:handoff.start()]:
            return False
        prefix = prefix[:handoff.start()]
    pieces = [p for p in GRAMMAR.split(prefix) if p]
    if not pieces:
        return False
    # Require literal contiguous subject terms. Titles may supply a qualified
    # object name (e.g. a full document type); list VALUES cannot bind a subject.
    offsets = []
    for piece in pieces:
        term = piece
        # A title can qualify a short noun in the lead; bind its complete
        # suffix and keep that noun's position in the relation below.
        if term not in lead and piece in note['title']:
            term = next((piece[i:] for i in range(len(piece)-1) if piece[i:] in lead), '')
        if not term or term not in lead or lead.count(term) != 1:
            return False
        offsets.append(lead.index(term))
    if offsets == sorted(offsets):
        return True
    # "签署后的合同" and "合同签署后" express one object and one temporal
    # modifier. This exception must never exchange two participants or a place.
    return (len(pieces) == 2 and not re.search(r'[在向给由从对]', prefix)
            and ('的' in prefix) and any(
                pieces[0] == m[0] or pieces[0] == m[1]
                for m in re.finditer(r'([\u3400-\u9fff]{2})[前后]', lead)))


def framed_numbered_list(sentences, *, completed_heading=False):
    """A different finite list has a heading and one sentence per ordinal.

    A trailing unlabelled sentence never inherits its neighbour's classification.
    """
    if len(sentences) < 3:
        return False
    heading, *items = sentences
    count = re.search(r'(' + COUNT + r')项', heading)
    if not count or number(count[1]) != len(items):
        return False
    recorded = completed_heading and re.fullmatch(
        r'[^，,。；;：:]{1,36}(?:已(?:经)?完成|完成了)' + COUNT + r'项(?:工作|任务|事项)', heading)
    if not (PROGRESS.match(heading) or heading.endswith(('取舍','进展','进度')) or recorded):
        return False
    return all((m := ITEM_START.match(item)) and number(m[1]) == i
               for i, item in enumerate(items, start=1))


def has_outside_obligation(body, quote, title, subject_terms, operation):
    """Opaque surrounding text defaults to the existing whole-note reader."""
    for _, _, paragraph in paragraphs(body):
        if NON_AUTHORITATIVE.search(paragraph) or re.search(r'\[\d+\]', paragraph):
            return True
        if quote and quote in paragraph:
            other = paragraph.replace(quote, '', 1)
            if not other.strip():
                continue
            if AMENDMENT.search(other) or operation.search(other):
                return True
            # Adjacent clauses must identify a separate context or capability.
            # An unexplained instruction immediately beside the list may bind it.
            sentences = [s.strip() for s in re.split(r'[。！？；;\n]', other) if s.strip()]
            if any(not independent_purpose(s) for s in sentences):
                return True
            continue
        overlaps = any(t in paragraph or t in title for t in subject_terms)
        for clause in re.split(r'[。！？；;\n]', paragraph):
            for amendment in AMENDMENT.finditer(clause):
                # A negated description ("不是一份无需审核的正式结论") does
                # not grant an exemption. Do not apply that reading to a new
                # predicate after a comma, to the requested act, or to a limit.
                preceding = re.split(r'[,，]', clause[:amendment.start()])[-1]
                if (amendment[0] in ('无需', '无须') and not operation.search(clause)
                        and re.search(r'(?:不是|并非|不等于|不代表)[^，,]{0,20}$', preceding)):
                    continue
                return True
            if quote is None and not overlaps:
                continue
            act = operation.search(clause)
            if act and DIRECTIVE.search(clause[:act.start()]):
                return True
            if re.search(r'请(?:另|在|转|加|补|交)|(?:还|也|仍)(?:必须|得)|必须|务必',clause):
                return True
        sentences = [s.strip() for s in re.split(r'[。！？；;\n]', paragraph) if s.strip()]
        numbered = framed_numbered_list(sentences)
        if numbered and MANDATORY.search(paragraph):
            return True
        if quote is None:
            # Another document mentioning this subject is usable only as an
            # independently marked retrospective. Unknown supplements stay on 4B.
            if overlaps and not (numbered and PROGRESS.match(paragraph)):
                return True
        elif not numbered and any(not (
                descriptive_frame(s) or SEQUENCE.fullmatch(s) or BOUNDED_STEP.fullmatch(s))
                for s in sentences):
            # A framing sentence cannot classify the next independent sentence.
            return True
    return False


# Read a short, self-contained rule literally. Keep every clause, including
# the applicable location and supplements, under its own source identity.
# Unknown prose and amendments changing the meaning of the base rule need 4B.
_SCOPE = re.compile(r'本(?:条|规程|办法|规定|细则|规范|指南|手册|制度|要求)(?:仅?适用于[^，。；]{2,20}|供[^，。；]{2,20}使用)。')
_ADDITIONAL = re.compile(r'[^，,；;。！？]{1,25}?(?:[，,])?(?:还|另|额外|同时)(?:须|需|应当|应|要)'
                         r'[^，,；;。！？]{2,40}。')
_CONTRAST = re.compile(r'仅|只|例外|除|代替|改|免|不|无须|无需|废|如上|见上|下列|第.{1,2}项|同上')
_WAIVER = re.compile(r'[^，,；;。！？]{2,25}?(?:免填|无需填写|无须登记)([^，,；;。！？]{2,14})。')
_SENTENCE = re.compile(r'[^。！？!?\r\n]+。')


def policy_reference(title):
    name = re.escape(title)
    return re.compile(r'(?:《' + name + r'》|\[\['+name+
                      r'\]\])(?:的?补充(?:规定|要求|说明)?|有如下补充|补充如下)[。：:]')


def additive_field_clause(text):
    # A single addition and its explicit exemption may be quoted together.
    # Keep both clauses, with their own conditions; never resolve an ambiguous
    # field/pronoun by silently attaching it to another policy.
    parts = re.split(r'[；;]', text)
    addition = parts[0] if len(parts) == 1 else parts[0] + '。'
    if not _ADDITIONAL.fullmatch(addition) or _CONTRAST.search(addition):
        return False
    if len(parts) == 1:
        return True
    if len(parts) != 2:
        return False
    waiver = _WAIVER.fullmatch(parts[1])
    action = operation_match(addition, OPERATIONS[0])
    if not waiver or not action:
        return False
    field = waiver[1]
    stated = addition[action.end():-1]
    return bool(stated and (field == stated or (
        field.startswith('该') and len(field) > 2 and stated.endswith(field[1:])
        and not re.search(r'、|和|与|或|及|，|,',stated))))


def short_field_policy(notes, sources, focus):
    # A typed request may ask for a subset (e.g. contact versus inventory).
    # Only the existing unqualified, fully consumed request enters here.
    if len(sources) > 3:
        return None
    rule_note = notes[focus['source_id']]
    link = policy_reference(rule_note['title'])
    entries = []
    for index, source in enumerate(sources, 1):
        note = notes[source['source_id']]
        body = note['content']
        if (len(body) > 320 or NON_AUTHORITATIVE.search(note['title']+body)
                or source['source_revision'] != digest(body)
                or source.get('tab_name') != note.get('tab_name')
                or source.get('parent_note_id') != note.get('parent_note_id')):
            return None
        clauses = list(_SENTENCE.finditer(body))
        if (not 1 <= len(clauses) <= 5 or ''.join(m[0].strip() for m in clauses)
                != ''.join(line.strip() for line in body.splitlines())):
            return None
        # Weak lexical overlap is enough to route material for model reading,
        # never to assert that a second policy actually applies.
        if index > 1 and not link.fullmatch(clauses[0][0]):
            return None
        facts = []
        for pos, m in enumerate(clauses):
            clause = m[0]
            if index == 1 and (m.start(),m.end(),clause) == (focus['char_start'],focus['char_end_exclusive'],focus['quote']):
                facts.append(focus)
            elif index == 1 and pos == 0 and _SCOPE.fullmatch(clause):
                facts.append(original_span(body,m.start(),m.end(),note))
            elif index > 1 and pos == 0:
                continue
            elif additive_field_clause(clause):
                facts.append(original_span(body,m.start(),m.end(),note))
            else:
                return None
        if not facts or (index == 1 and focus not in facts):
            return None
        cited = source_record(note,index,focus if index == 1 else facts[0],facts)
        cited.update(display_context=body,display_spans=facts,display_evidence_count=len(facts),
                     display_evidence=' '.join(span['quote'] for span in facts))
        entries.append(cited)
    answer = '\n'.join(''.join(span['quote'] for span in src['raw_evidence']) + f" [{src['index']}]"
                       for src in entries)
    result = dict(answer=answer, answer_status='answered', sources=entries, provided_sources=entries,
                  trace=dict(messages=[],generation_calls=0,rendering='verbatim-field-policy'))
    return dict(mode='single_free_text',sources=entries,direct_record_response=result)


def explicit_field_labels(question, owner, sources, note, focus):
    """Describe labels in a complete one-sentence rule, without inferring a taxonomy."""
    facet = FACET.search(question)
    quote = focus['quote']
    if not facet or len(sources) != 1 or note['content'].strip() != quote:
        return None
    # The category cannot be erased to establish the semantic answer. Strip
    # it solely to check that every OTHER slot (object, place, occasion and
    # operation) belongs to this exact sentence.
    bare = question[:facet.start(1)] + question[facet.end(1):]
    if not consumes_subject(bare,note,quote,OPERATIONS[0]):
        return None
    nodes, _ = owner.scope(question)
    if any(n.metadata.get('source_type') != 'note' or n.metadata.get('source_id') != note['id']
           for n in nodes):
        return None
    act = operation_match(quote,OPERATIONS[0])
    if not act or not ITEMS.fullmatch(quote[act.end():].rstrip('。')):
        return None
    labels = [v.strip() for v in re.split(r'、|以及|和|与',quote[act.end():].rstrip('。'))]
    kind = facet[1]
    matches = named_fields(kind,labels)
    if matches:
        wording = f'原文中可以直接对应“{kind}”的字段是'+'、'.join(matches)+'。'
        if len(matches) < len(labels):
            wording += '原文未给其余登记项标注这一类别。'
    elif kind in note['title'] and kind not in quote:
        # A title is not a field mapping. Supply the exact available rule so
        # the user can still inspect aliases and interpret the named category.
        wording = f'原文未单列“{kind}”字段，无法确认哪些属于这一类。登记要求为：{quote}'
    else:
        return None
    cited = source_record(note,1,focus,[focus])
    result = dict(answer=wording+' [1]', answer_status='answered' if matches else 'insufficient_evidence',
                  sources=[cited],provided_sources=[cited],
                  trace=dict(messages=[],generation_calls=0,rendering='explicit-field-labels'))
    return dict(mode='single_free_text',sources=[cited],direct_record_response=result)


def project(question, owner, sources):
    spec = question_spec(question)
    if not spec or not sources:
        return None
    operation, _ = spec
    source = sources[0]
    note = owner.notes[source['source_id']]
    focus, = source['display_spans']
    quote = focus['quote']
    start, end = focus['char_start'], focus['char_end_exclusive']
    # Read the witness back from the snapshot independently, including revision
    # and exact offsets. The displayed citation advertises only these characters.
    if (NON_AUTHORITATIVE.search(note['title'])
            or focus['source_id'] != note['id'] or focus['field'] != 'content'
            or focus.get('tab_name') != note.get('tab_name')
            or focus.get('parent_note_id') != note.get('parent_note_id')
            or focus['source_revision'] != digest(note['content'])
            or not (0 <= start < end <= len(note['content']))
            or note['content'][start:end] != quote):
        return None
    if not consumes_subject(question, note, quote, operation):
        if operation is OPERATIONS[0]:
            return explicit_field_labels(question,owner,sources,note,focus)
        return None
    if operation is OPERATIONS[0]:
        policy = short_field_policy(owner.notes, sources, focus)
        if policy is not None or len(sources) > 1:
            return policy
    lead = quote[:operation_match(quote,operation).end()]
    terms = shared_phrases(question, lead, operation)
    for entry in sources:
        original = owner.notes[entry['source_id']]
        if has_outside_obligation(original['content'], quote if original is note else None,
                                  original['title'], terms, operation):
            return None
    cited = source_record(note, 1, focus, [focus])
    cited['display_context'] = note['content']
    result = dict(answer=quote + ' [1]', answer_status='answered', sources=[cited],
                  provided_sources=[cited], trace=dict(messages=[], generation_calls=0,
                  rendering='verbatim-closed-checklist'))
    return dict(mode='single_free_text', sources=[cited], direct_record_response=result)
