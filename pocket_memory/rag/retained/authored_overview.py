# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Answer a named subject from a short, explicit description in its original wording."""
import json
import re
import sqlite3

from pocket_memory.rag.performance import completion
from .citation_guard import CITE, apply_guard
from .labeled_passages import make_source
from .numbered_register import MAX_CHARS, MAX_NOTES, document_passages
from .overview_evidence import _COMPLEX, _QUESTION as OVERVIEW, _REFERENCE


_PRAISE = r'优势|优点|长处|亮点|好处|可取之处|动人之处|吸引人(?:的地方|之处)'
_REMARK = re.compile(r'(?P<owner>[\w· -]{2,32}?)(?:的)?(?:主要|核心|突出|最大)?'
                     r'(?P<attribute>' + _PRAISE + r'|特点|特色)(?:[，,:：]\s*)?(?:是|在于|包括|体现为|如下|有)')
_CHANGE = re.compile(r'修订|修正|更正|取代|替代|生效|废止|勘误|补充|例外|特例|豁免|另行|另有规定|前述|上述|又称|别称|简称')
_SENTENCES = re.compile(r'[^。！？!?\r\n]+[。！？!?]?')
_WRAPPER = re.compile(r'\s*<span(?:\s+style="[^"<>]*")?>(?P<text>[^<>]+)</span>\s*', re.I)
_NEW_TOPIC = re.compile(r'另一个|另一方面.{0,12}(?:项目|主题)|换个话题|题外话|另一(?:种|款|个|项)|作为对比|相比之下')
_QUALIFIED = re.compile(r'不|未|仅|只|若|如遇|须|需|应当|至少|最多|但|除|期限|'
                        r'开放|关闭|暂停|停用|恢复|限于|截至|截止|有效|仍|方可|才可|'
                        r'工作日|周[一二三四五六日末]|[年月日时分]内|[一二三四五六七八九十]天|'
                        r'[、；;]|\d')
_CONTINUATION = re.compile(r'^(?:它|这里|这一|这项|这一点|其中|此外还|还能|还可|可(?:以|按|在|由)|'
                           r'仅(?:在|限|对)|若|如遇|如果|但(?:仅|需|须|应|在)|遇到|无需|不得)')
_SIDE = re.compile(r'(?P<subject>[\w· -]{2,24}?)(?P<verb>擅长|善于|长于|的优势在于|的优势是)')
_COMPARISON = re.compile(r'更适合|更适用于|更可靠|更准确|更便于|更容易|更有利|优于|比.{1,22}更')
_LIMIT = re.compile(r'仅(?:限|在|适用|允许)|只(?:限|有|适用|允许)|不适用|不得|除非|才可|'
                    r'前提|有效期|截止|截至|必须|但须|但应|仍须|仍需|另需|例外')


def _parallel_claims(question, subject, note, plain, start):
    """Bind the requested side literally; let the model select only supporting comparisons."""
    sentences = list(_SENTENCES.finditer(plain))
    if len(sentences) < 2:
        return None
    first = sentences[0][0]
    sides = list(re.finditer(r'[^；;]+', first))
    if len(sides) != 2:
        return None
    a, b = (_SIDE.match(s[0].strip()) for s in sides)
    if (not a or not b or a['subject'] == b['subject'] or a['verb'] != b['verb']
            or subject not in (a['subject'], b['subject']) or not first.endswith(('。','！','？'))
            or re.search(r'两者|二者|两种.{0,4}均|共同|均须|均需|都需|均以|均仅', first)):
        return None
    # Long or conditional discussions need the general reasoning path. This
    # plan is for a complete comparison in a short author-owned passage.
    side, other = sides if a['subject'] == subject else reversed(sides)
    if _LIMIT.search(other[0]):
        return None
    offset = start + sentences[0].start()
    lo = offset + side.start() + len(side[0]) - len(side[0].lstrip())
    base = make_source(note, [(lo, lo + len(side[0].strip()))])
    snippets = []
    for s in sentences[1:]:
        if not s[0].endswith(('。', '！', '？')):
            return None
        for part in re.finditer(r'[^；;]+', s[0]):
            clause = part[0].strip()
            if not clause:
                continue
            if not _COMPARISON.search(clause):
                if _LIMIT.search(clause) or subject in clause:
                    return None
                continue
            lo = start + s.start() + part.start() + len(part[0])-len(part[0].lstrip())
            snippets.append(make_source(note, [(lo, lo+len(clause))], len(snippets)+2))
    if not 1 <= len(snippets) <= 4:
        return None
    items = '\n'.join(f'{s["index"]} {s["evidence"]}' for s in snippets)
    messages = [dict(role='system',content='选出补充说明所问方法优势的原句编号，保留适用情形，不选另一方法或无关内容。没有则填空数组。'),
                dict(role='user',content=f'{question}\n原文对照：{first}\n备选：\n{items}')]
    return dict(mode='single_free_text',sources=[base,*snippets],messages=messages,
                parallel_claims=True)


def answer_parallel(prepared, engine):
    primary,*options = prepared['sources']
    keys = [s['index'] for s in options]
    fmt = dict(type='json_object',schema=dict(type='array',maxItems=len(keys),
                                         items=dict(type='integer',enum=keys)))
    messages = prepared['messages']
    output = completion(engine._llm,messages=messages,response_format=fmt,temperature=0,max_tokens=24)
    ch = output['choices'][0]
    try:
        ids = json.loads(ch['message']['content'])
    except (ValueError, TypeError):
        ids = None
    valid = (ch['finish_reason']=='stop' and isinstance(ids,list)
             and all(type(v) is int and v in keys for v in ids))
    used = [primary] + ([s for s in options if s['index'] in ids] if valid else [])
    answer = '\n\n'.join(s['evidence'].rstrip('；;。')+'。 ['+str(s['index'])+']' for s in used)
    if not valid:
        answer += '\n\n其余适用情形尚未核实。'
    return apply_guard(dict(answer=answer,sources=[],provided_sources=used,trace=dict(
        generation_calls=1,messages=messages,response_format=fmt,usage=output.get('usage'),
        finish_reason=ch['finish_reason'],rendering='parallel_claims')))


def _about_subject(sentence, subject, title):
    if subject in sentence or title in sentence or _CONTINUATION.match(sentence):
        return True
    terms = re.findall(r'(?=([\u3400-\u9fff]{2}))', title + ' ' + subject)
    if any(term in sentence for term in terms):
        return True
    # A named place or object may subsequently use its head noun alone.
    # Require an actual noun boundary instead of matching a suffix inside
    # a different name (for example a second type of machine).
    head = subject[-1]
    return bool(re.fullmatch(r'[\u3400-\u9fff]', head)
                and re.search(r'(?:^|[，；。于在向从至沿])' + re.escape(head), sentence))


def prepare(question, notes, scope, ocr, documents, database, source_lookup=None):
    overview = OVERVIEW.fullmatch(question.strip())
    if not overview or scope.explicit or scope.strict or scope.unresolved or scope.constrained:
        return None
    subject = overview['subject'].strip()
    if _COMPLEX.search(subject) or len(notes) > MAX_NOTES:
        return None
    budget = MAX_CHARS - sum(len(n['content']) + len(ocr.get(i, '')) for i, n in notes.items())
    if budget < 0:
        return None
    target = [n for n in notes.values() if subject in n['content']]
    if len(target) != 1:
        return None
    note = target[0]
    body = note['content']
    wrapper = _WRAPPER.fullmatch(body)
    start = wrapper.start('text') if wrapper else 0
    plain = wrapper['text'] if wrapper else body
    if (not 8 <= len(plain) <= 440 or subject not in plain or ocr.get(note['id'], '').strip()
            or re.search(r'[<>|#\[\]&]', plain) or CITE.search(plain) or _REFERENCE.search(plain)
            or _CHANGE.search(plain) or _NEW_TOPIC.search(plain)):
        return None
    paragraphs = list(re.finditer(r'[^\r\n]+', plain))
    if not 1 <= len(paragraphs) <= 3:
        return None
    parallel = _parallel_claims(question, subject, note, plain, start)
    statements = [(p, m) for p in paragraphs for s in _SENTENCES.finditer(p[0])
                  if (m := _REMARK.match(s[0].strip()))]
    if parallel is None:
        if (len(statements) != 1 or statements[0][1]['owner'] != subject or
                any(subject not in p[0] for p in paragraphs) or
                (statements[0][1]['attribute'] in {'特点', '特色'} and not re.search(r'特点|特色', question))):
            return None
        if any(not _about_subject(s[0].strip(), subject, note['title'])
               for p in paragraphs for s in _SENTENCES.finditer(p[0]) if s[0].strip()):
            return None
    family = note.get('parent_note_id') or note['id']
    def competing(title, text):
        if subject in title or subject in text or note['title'] in text:
            return True
        partial = (subject[:2], subject[-2:])
        if any(k in title for k in partial) and _CHANGE.search(title + text):
            return True
        return any(_CHANGE.search(p) and any(k in p for k in partial)
                   for p in re.split(r'[。！？!?\r\n]+', text))

    for i, other in notes.items():
        if i != note['id'] and ((other.get('parent_note_id') or i) == family
                or competing(other['title'], other['content'] + '\n' + ocr.get(i, ''))):
            return None
    if any(competing(d['title'], '') for d in documents.values()):
        return None
    try:
        chunks = document_passages(database, documents, budget, require_complete=True)
    except (OSError, sqlite3.Error):
        return None
    if chunks is None or any(competing(title, text) for title, text in chunks):
        return None
    if source_lookup:
        try:
            record = source_lookup(note['id'])
        except KeyError:
            return None
        if record is None or (record.attachment_path and record.ocr_status != 'done'):
            return None
    if parallel:
        return parallel

    ranges = []
    answer = []
    primary = statements[0][0]
    for p in (primary, *(other for other in paragraphs if other is not primary)):
        text = p[0].strip()
        if not text or text[-1] not in '。！!?？':
            return None
        quotes = []
        for s in _SENTENCES.finditer(p[0]):
            sentence = s[0].strip()
            if not sentence:
                continue
            # Retain qualifications and the sentences directly describing the
            # named subject. A separate scene-setting paragraph is optional.
            if p is not primary and subject not in sentence and not _QUALIFIED.search(sentence):
                continue
            lo = start + p.start() + s.start() + len(s[0]) - len(s[0].lstrip())
            ranges.append((lo, lo + len(sentence)))
            quotes.append(sentence)
        if quotes:
            answer.append(''.join(quotes) + ' [1]')
    source = make_source(note, sorted(ranges))
    result = apply_guard(dict(answer='\n\n'.join(answer), provided_sources=[source], sources=[],
                              trace=dict(generation_calls=0, messages=[], rendering='authored_overview')))
    return dict(mode='single_free_text', sources=[source], direct_record_response=result)
