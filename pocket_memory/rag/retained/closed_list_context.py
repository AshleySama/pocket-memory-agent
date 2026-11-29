# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Select a complete original paragraph for a narrow, single-list request."""
import re

from .enumerated_list import original_span, source_record
from .projection_context import BINDING
from .question_plan import number, paragraphs
from .section_projection import plain_body


# Synonymous writing/checking operations, independent of the objects being studied.
OPERATIONS = (
    re.compile(r'填写|填报|填入|登记|记录|记载|标注|注明|补录|补上|列明|保存|保留'),
    re.compile(r'检查|核对|核验|核查|复核|查验|校验'),
)
COUNT = r'(?:[1-9][0-9]?|[一二两三四五六七八九十]{1,2})'
COUNTED = re.compile(r'(' + COUNT + r')(?:件事|项|点|条|步|个方面)')
ORDINAL = re.compile(r'(?:^|[：:；;])\s*第(' + COUNT + r')[，,、：:]')
ITEMS = re.compile(r'[^，,。；;：:、和与及]{1,24}(?:、[^，,。；;：:、和与及]{1,24})+(?:和|与|以及)[^，,。；;：:、]{1,24}')
NON_SINGLE = re.compile(r'《|【|\||页签|分别|各自|各有|对比|比较|之间|各类|综合|跨文|同时|以及|并且|还有|另外|另[请问]|并[说列给]|和|与|或|只|仅|除|若|如果|是否|哪些人|能否|能不能|怎么|如何|为什么|原因|不|未|超过|少于|至少|最多|[<>≤≥]')
DEPENDENT = re.compile(r'见下|见上|详见|另见|参见|见附件|如下表|如上表|下述|下列章节|包括但不限于|例如|诸如|举例|'
                       r'\[\[[^\]\n]+\]\]|(?:按(?:照)?|参照|参考|依据|根据|查看|查阅|以)'
                       r'(?:相关|本条|所附|对应|配套|另附|指定|所列|的|\s){0,4}'
                       r'(?:附件|附表|附录|附页|关联笔记|关联文档|另文)')
INTERROGATIVE = re.compile(r'哪些|哪几|哪[一二两三四五六七八九十0-9]|什么|列出|列全|列举')
FIELD_INTERROGATIVE = re.compile(r'哪些|哪几|哪' + COUNT + r'|什么')
PERMISSION = re.compile(r'可否|可不可以|准不准|准许|获准|有权|允许|可以|能否|能不能|'
                        r'(?:能|可|行不行).{0,60}(?:吗|么|嘛)')
FILLER = re.compile(r'需要|应该|应当|必须|哪些|什么|哪几|内容|信息|项目|几项|几件|几个|每份|每个|每项')
LEXEME = re.compile(r'[\u3400-\u9fff]+|[A-Za-z][A-Za-z0-9_]*')
TIME = re.compile(r'([\u3400-\u9fff]{2})(?:之|以)?([前后])')
QUESTION_BREAKS = re.compile(r'已经|以前|以后|之前|之后|需要|应该|应当|必须|哪几|哪些|每份|每项|各个|(?:哪|那)(?:几|'+COUNT+r')(?:项|件事|条|点|步)|对外|[的在向对给于从到把时将按请问，,。！？?；;：:\s]')
FACET = re.compile(r'(?:哪些|哪几(?:个|项|条)?|哪'+COUNT+r'(?:个|项|条))([\u3400-\u9fff]{1,12}?)(?:信息|字段|数据|材料|资料|内容|项目|要求|事项)(?:呢|呀|啊)?[?？。！!\s]*$')
OVERRIDE = re.compile(r'(?:仅|只)(?:限|适用)|(?:另|还|额外)(?:要|应|须|需)|(?:特殊|例外|豁免|例外条款)|(?:除非|否则)|(?:超过|超出|高于|低于|不满|不少于|不超过)')
MAX_NOTE = 700
MAX_CONTEXT_CHARS = 1450
MAX_CONTEXT_NOTES = 3
_SHOULD = re.compile(r'应该|应当|应')
_LIST_INTRO = re.compile(r'的?(?:信息|字段|内容|事项|项目)?(?:包括|包含|是|为|如下)?[：:]?')
_FIELD_ALIASES = (('来源', '出处'), ('联系方式', '联络方式'))
_TYPED_INTRO = re.compile(r'的?([\u3400-\u9fff]{2,8}?)(?:信息|字段)(?:包括|包含|是|为|如下)?[：:]?')
_DOCUMENT_SUBJECT = re.compile(r'每份(内部|外部|公开|归档|电子|书面|共享)(资料|材料)(在[^，,。；;]{2,32})')
_DOCUMENT_FIELD = re.compile(r'URL|URI|网址|文件名|页码|下载日期|下载时间|文档链接|原文链接', re.I)
_LOCATION = re.compile(r'(?:在|于)[^，,。;；：:\s在于]{1,20}?(?:末尾|末页|首页|封面|背面|栏内|页内|之中|之内|上|中|里|内)')


def operation_match(text, operation):
    if operation is not OPERATIONS[0]:
        return operation.search(text)
    locations = [m.span() for m in _LOCATION.finditer(text)]
    actions = [m for m in operation.finditer(text) if not any(
        a < m.start() and m.end() <= b for a,b in locations)]
    # A verb occurring in the name of a clearly bounded location does not
    # occupy the predicate slot. Ambiguous multiple operations remain opaque.
    return actions[0] if len(actions) == 1 else None


def field_type_in_values(kind, values):
    return kind in values or any(kind in names and any(name in values for name in names)
                                 for names in _FIELD_ALIASES)


def named_fields(kind, values):
    names = next((aliases for aliases in _FIELD_ALIASES if kind in aliases), (kind,))
    return [value for value in values if value.startswith(names)]


def same_field_list(claim, quote):
    """Resolve a reading location for a paraphrased lead and verbatim list.

    Only the recording verb, its redundant list introduction, and the position
    of the same modal may change. Keep subject, location, condition, polarity,
    quantity, and the complete ordered values. No query or preselected span
    contributes to this match.
    """
    def parts(text):
        text = re.sub(r'\s+', '', text).strip('。！.!')
        action = OPERATIONS[0].search(text)
        if not action or OPERATIONS[0].search(text, action.end()):
            return None
        lead, tail = text[:action.start()], text[action.end():]
        mods = _SHOULD.findall(lead)
        if len(mods) > 1 or re.search(r'不|未|无须|无需|可|或|除非|如果|仅',lead):
            return None
        subject = _SHOULD.sub('',lead)
        if '每' in subject and subject.endswith('都'):
            subject = subject[:-1]
        elif '每' in subject and '都' in subject and '都应' in lead:
            subject = subject.replace('都','',1)
        if len(subject) < 4:
            return None
        return subject, bool(mods), tail

    original = parts(quote)
    answer = parts(claim)
    if not original or not answer or original[1] != answer[1]:
        return False
    fields = original[2]
    if not ITEMS.fullmatch(fields) or '等' in fields or not answer[2].endswith(fields):
        return False
    if original[0] != answer[0]:
        # Only a quantified document and its unchanged location may alternate
        # the two record nouns. Generic/physical materials, changed qualifiers
        # and unrelated subjects are not aliases. Require a document field in
        # the actual copied values, independently of the user's phrasing.
        source_subject = _DOCUMENT_SUBJECT.fullmatch(original[0])
        claim_subject = _DOCUMENT_SUBJECT.fullmatch(answer[0])
        if (not source_subject or not claim_subject or not _DOCUMENT_FIELD.search(fields)
                or source_subject[1] != claim_subject[1] or source_subject[3] != claim_subject[3]):
            return False
    intro = answer[2][:-len(fields)]
    if _LIST_INTRO.fullmatch(intro):
        return True
    typed = _TYPED_INTRO.fullmatch(intro)
    return bool(typed and field_type_in_values(typed[1], fields))


def question_spec(question):
    if (len(question) > 120 or NON_SINGLE.search(question)
            or len(INTERROGATIVE.findall(question)) != 1):
        return None
    operations = [op for op in OPERATIONS if op.search(question)]
    if len(operations) != 1:
        return None
    if operations[0] is OPERATIONS[0]:
        # A field record answers a lookup. It does not settle a follow-on
        # permission, even when the user uses just one question mark.
        field = FIELD_INTERROGATIVE.search(question)
        tail = question[field.end():].rstrip('。！？?! \t') if field else ''
        if PERMISSION.search(question) or re.search(r'[，,；;。！？?!]\s*\S', tail):
            return None
    counts = {number(m[1]) for m in COUNTED.finditer(question)}
    if len(counts) > 1 or None in counts:
        return None
    count = next(iter(counts), None)
    if count is None and not re.search(r'哪些|哪几|列举|列出', question):
        return None
    return operations[0], count


def shared_phrases(question, lead, operation):
    """Maximal literal overlaps, excluding the requested operation and count."""
    def pieces(text):
        text = FILLER.sub(' ', COUNTED.sub(' ', operation.sub(' ', text)))
        return [m[0].casefold() for m in LEXEME.finditer(text)]

    q = pieces(question)
    common = set()
    for part in pieces(lead):
        for start in range(len(part)-1):
            end = start+2
            while end <= len(part) and any(part[start:end] in chunk for chunk in q):
                end += 1
            if end > start+2:
                common.add(part[start:end-1])
    # A shared phrase may contain many bigrams. Count maximal matches only.
    return [word for word in common if not any(word != other and word in other for other in common)]


def anchors(question, lead, operation):
    maximal = shared_phrases(question, lead, operation)
    return any(any(b in fragment for fragment in lead.casefold().split(a)) and
               any(b in fragment for fragment in question.casefold().split(a))
               for a in maximal for b in maximal if a != b)


def compatible_modifiers(question, lead, sentence, title, operation):
    # Entities and named subtypes must occur in the governing sentence or title.
    # A match on the head of a compound cannot justify a different subtype.
    context = (title + ' ' + sentence).casefold()
    literal = re.findall(r'“([^”]+)”|「([^」]+)」|"([^"]+)"|([A-Za-z][A-Za-z0-9_-]*|\d+)', question)
    if any(next(v for v in group if v).casefold() not in context for group in literal):
        return False
    facet = FACET.search(question)
    if facet and facet[1] not in context:
        # A field qualifier can name the same concept in different words.
        # Accept an alias only among the listed original field values. A
        # mention in the title or a nearby paragraph does not establish it.
        act = operation_match(sentence, operation)
        if not act:
            return False
        list_values = sentence[act.end():]
        if not field_type_in_values(facet[1], list_values):
            return False
    for possessive in re.finditer(r'(?:^|[，,。\s])([\u3400-\u9fff]{2,16})的([\u3400-\u9fff]{2,16})', question):
        modifier = QUESTION_BREAKS.split(possessive[1])[-1]
        if len(modifier) >= 2 and modifier not in context and possessive[2][:2] in context:
            return False
    subjects = QUESTION_BREAKS.split(operation.sub(' ', question))
    for subject in subjects:
        if len(subject) < 4:
            continue
        # Reject a new subtype before a literal object anchor, even if the same
        # adjective occurs elsewhere in the note with a different object.
        for pos in range(2, len(subject)-1):
            if subject[pos:pos+2] in lead and subject[:pos+2] not in context:
                return False
    return True


def matching_lead(question, sentence, operation, count):
    """The list values themselves can never make an unrelated lead look relevant."""
    match = operation_match(sentence, operation)
    if not match:
        return None
    lead = sentence[:match.end()]
    if len(lead) > 220 or not anchors(question, lead, operation):
        return None
    qt = dict(TIME.findall(question))
    if any(event in qt and qt[event] != when for event, when in TIME.findall(lead)):
        return None
    tail = sentence[match.end():].rstrip('。.!！')
    if (not tail or DEPENDENT.search(sentence)
            or re.search(r'不应|无需|不再|禁止|不得|暂缓|暂停|豁免|若|如果|除非|仅限',lead)):
        return False
    marked = list(ORDINAL.finditer(tail))
    if marked:
        stated = COUNTED.search(tail[:marked[0].start()])
        total = number(stated[1]) if stated else None
        if not total or (count and total != count):
            return False
        if [number(m[1]) for m in marked] != list(range(1, total+1)):
            return False
        ends = [m.start() for m in marked[1:]] + [len(tail)]
        return all(tail[m.end():end].strip(' ；;') for m,end in zip(marked,ends))
    if not ITEMS.fullmatch(tail) or '等' in tail:
        return False
    total = len(re.split('、|以及|和|与', tail))
    return (count is None or total == count) and total >= 3


def select_context(question, owner, ocr):
    spec = question_spec(question)
    if spec is None:
        return None
    operation, count = spec
    allowed, scope = owner.scope(question)
    if scope:
        return None  # Explicit source/tab routing owns these questions.
    # Inspect the entire permitted snapshot or decline. A partial catalogue
    # cannot establish uniqueness. No embedding, extra retrieval or model call.
    ids = {n.metadata['source_id'] for n in allowed if n.metadata.get('source_type') == 'note'}
    non_notes = [n for n in allowed if n.metadata.get('source_type') != 'note']
    size = (sum(len(owner.notes[sid]['content']) + len(ocr.get(sid, '')) for sid in ids)
            + sum(len(n.text) for n in non_notes))
    if size > 240000:
        return None
    winner = None
    def sentences(text):
        return re.finditer(r'[^。！？!?\r\n]+(?:[。！？!?]|(?=[\r\n]|$))', text)

    for text in [n.text for n in non_notes] + [ocr.get(i, '') for i in ids]:
        if any(matching_lead(question, s[0], operation, count) is not None for s in sentences(text)):
            return None
    for sid in ids:
        note = owner.notes[sid]
        body = note['content']
        blocks = paragraphs(body)
        for a,b,paragraph in blocks:
            for sentence in sentences(paragraph):
                match = matching_lead(question, sentence[0], operation, count)
                if match is None:
                    continue
                if (not match or winner is not None or not plain_body(body)
                        or not sentence[0].endswith(('。','！')) or len(body) > MAX_NOTE
                        or ocr.get(sid,'').strip() or DEPENDENT.search(body)):
                    return None
                lead = sentence[0][:operation_match(sentence[0],operation).end()]
                if not compatible_modifiers(question, lead, sentence[0], note['title'], operation):
                    return None
                primary = original_span(body, a+sentence.start(), a+sentence.end(), note)
                winner = (sid, primary, lead)
    if winner is None:
        return None

    sid, primary, lead = winner
    phrases = shared_phrases(question, lead, operation)
    siblings = {i for i in ids if i != sid and
                (owner.notes[i].get('parent_note_id') or i) ==
                (owner.notes[sid].get('parent_note_id') or sid)}
    if siblings:
        return None  # Another tab may govern this rule without restating its subject.
    originals = [('note',i,owner.notes[i]['title'],owner.notes[i]['content']+'\n'+ocr.get(i,''))
                 for i in ids]
    originals.extend(('other',n.metadata.get('source_id'),n.metadata.get('title',''),n.text)
                     for n in non_notes)
    frequency = {p: len({(kind,i) for kind,i,title,text in originals if p in title or p in text})
                 for p in phrases}
    extra = {}
    # A reference to the governing source binds the *whole* supplement even
    # when the actual condition occurs in the next paragraph and repeats none
    # of the field names. Keep its identity and its original position.
    source_title = owner.notes[sid]['title'].strip()
    title_owners = {(kind,i) for kind,i,title,_ in originals if title.strip() == source_title}
    reference = (re.compile(r'《' + re.escape(source_title) + r'》|\[\[' +
                            re.escape(source_title) + r'\]\]') if source_title else None)
    setting = re.match(r'^(.{2,12})时[，,]', question)
    for kind,i,title,text in originals:
        if kind=='note' and i==sid:
            continue
        linked = reference.search(text) if reference else None
        if linked and len(title_owners) != 1:
            return None
        for sentence in sentences(text):
            context = title + ' ' + sentence[0]
            overlap = [p for p in phrases if p in context]
            cites_rule = bool(linked and sentence.start() <= linked.start() < sentence.end())
            # A condition on the named use occasion can apply without using
            # the registration verb. Explicit outward/inward-use conditions
            # also govern more specific occasions qualified the same way.
            occasion = setting[1] if setting else ''
            directed_use = (occasion[:2] + '使用' if occasion.startswith(('对外','对内'))
                            else '')
            if not overlap and not cites_rule and not (
                    occasion and (occasion in sentence[0] or directed_use and directed_use in sentence[0])
                    and (OVERRIDE.search(sentence[0]) or re.search(r'须|需|应当|前提|审批|有效|凭|限|例外', sentence[0]))):
                continue
            # A rarer shared subject can carry a satellite condition even if
            # this second document does not repeat the list or its operation.
            # For ubiquitous words, explicit exceptions still take precedence.
            if (cites_rule or not overlap or any(frequency[p] <= 2 for p in overlap)
                    or OVERRIDE.search(sentence[0])
                    or (len(overlap) >= 2 and BINDING.search(sentence[0]))):
                if kind != 'note' or ocr.get(i,'').strip():
                    return None  # Fragment-only material has no verified whole original here.
                other = owner.notes[i]
                if (len(other['content']) > MAX_NOTE or not plain_body(other['content'])
                        or DEPENDENT.search(reference.sub('',other['content']) if cites_rule else other['content'])):
                    return None
                # Cite each potential qualification under its own original
                # identity. Never let a secondary mention remove the proved
                # primary source, or silently truncate other possible terms.
                extra.setdefault(i, original_span(other['content'], sentence.start(), sentence.end(), other))
    if (1 + len(extra) > MAX_CONTEXT_NOTES
            or sum(len(owner.notes[i]['content']) for i in [sid,*extra]) > MAX_CONTEXT_CHARS):
        return None
    # Keep the WHOLE short note; arbitrary surrounding prose can qualify it.
    # Only the navigation highlight is scoped to the literal list sentence.
    sources = []
    for i, focus in [(sid,primary), *sorted(extra.items())]:
        note = owner.notes[i]
        body = note['content']
        context = original_span(body, 0, len(body), note)
        source = source_record(note, len(sources)+1, focus, [context])
        source.update(source_verification='saved_original_spans', node_id=f'closed-list:{i}:0:{len(body)}',
                      location=f'保存正文 · 0–{len(body)}')
        sources.append(source)
    return sources
