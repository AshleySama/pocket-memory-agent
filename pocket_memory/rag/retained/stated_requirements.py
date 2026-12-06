# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Project a short author's explicit requirements while retaining surrounding qualifications."""
import re
import sqlite3

from .citation_guard import CITE, apply_guard
from .labeled_passages import make_source
from .numbered_register import MAX_CHARS, MAX_NOTES, document_passages


_QUESTION = re.compile(
    r'(?:请问)?(?P<subject>[\w· -]{3,24}?)'
    r'(?:(?:需要|应当|应该|必须|要)(?:达成|达到|做到|满足|具备)'
    r'(?:什么(?:要求|条件|目标|标准)?|哪些(?:要求|条件|标准|目标)|哪几点)'
    r'|的(?:基本|核心)?要求(?:有哪些|是什么))[？?。]*$'
)
_MODAL = r'(?:至少|务必|始终|同时|还|都)*(?:必须|须|应当|应该|需要|应|要)'
_AMENDMENT = re.compile(r'补充|修订|勘误|例外|豁免|还须|另须|另有要求|另有规定|不适用|作废|替代|取代')
_REFERENCE = re.compile(r'\[\[|《|详见|参见|另见|依附件|简称|别称|原名|此前|旧版')
_SENTENCE = re.compile(r'[^。！？!?\r\n]+[。！？!?]?')
_CONTINUATION = re.compile(r'^(?:这套|这项|上述|其中|此外|否则|宁可|其余|如有|若有)')
_DUTY = re.compile(r'必须|应当|应该|需要|不得|(?<![对应适相反回响供])应(?![用急答对])|须|需(?!求)')


def prepare(question, notes, scope, ocr, documents, database):
    match = _QUESTION.fullmatch(question.strip())
    if (not match or scope.strict or scope.unresolved or scope.constrained or scope.explicit
            or len(notes) > MAX_NOTES):
        return None
    subject = match['subject'].strip()
    if re.search(r'和|与|及|或|分别|各自|这个|那个|这些|上述|两份|不能|除了', subject):
        return None
    total = sum(len(n['content']) + len(ocr.get(sid, '')) for sid, n in notes.items())
    if total > MAX_CHARS:
        return None
    hits = [n for n in notes.values() if subject in n['content'] or subject in n['title']]
    if len(hits) != 1:
        return None
    note = hits[0]
    body = note['content']
    if (len(body) > 650 or len(body.strip().splitlines()) > 5 or ocr.get(note['id'], '').strip()
            or _REFERENCE.search(body) or CITE.search(body) or re.search(r'</?\w|\|', body)):
        return None
    sentences = list(_SENTENCE.finditer(body))
    # The named subject must govern an actual mandatory enumeration. A nearby
    # object mention or list of examples does not establish requirements.
    statement = re.compile(r'^(?:[\u3400-\u9fff]{1,10}的)?' + re.escape(subject)
                           + r'\s*[，,]?\s*' + _MODAL + r'[^。！？]*、')
    rules = [s for s in sentences if statement.match(s[0].strip())]
    if len(rules) != 1 or re.search(r'例如|比如|可能|据称|有人认为|是否', rules[0][0]):
        return None
    # Keep all source qualifications; defer mixed-subject or multi-section
    # notes with a second independent requirement to ordinary retrieval.
    if any(_AMENDMENT.search(s[0]) and subject not in s[0] for s in sentences):
        return None
    family = note.get('parent_note_id') or note['id']
    def competes(title, text):
        if subject in title or subject in text or note['title'] in text:
            return True
        terms = (subject[:2], subject[-2:])
        if _AMENDMENT.search(title) and any(term in title + text for term in terms):
            return True
        return any(_AMENDMENT.search(s[0]) and any(term in s[0] for term in terms)
                   for s in _SENTENCE.finditer(text))
    for sid, other in notes.items():
        if sid != note['id'] and ((other.get('parent_note_id') or sid) == family
                or competes(other['title'], other['content'] + '\n' + ocr.get(sid, ''))):
            return None
    if any(competes(doc['title'], '') for doc in documents.values()):
        return None
    try:
        chunks = document_passages(database, documents, MAX_CHARS - total)
    except (OSError, sqlite3.Error):
        return None
    if chunks is None or any(competes(title, text) for title, text in chunks):
        return None
    primary = rules[0]
    def bigrams(text):
        return set(re.findall(r'(?=([\u3400-\u9fff]{2}))', text))
    vocabulary = bigrams(subject + ' ' + note['title'] + ' ' + primary[0])
    for index, s in enumerate(sentences):
        sentence = s[0].strip()
        if s == primary:
            continue
        terms = bigrams(sentence)
        connected = bool(vocabulary & terms)
        contrast = (index + 1 < len(sentences) and sentences[index+1] == primary
                    and re.search(r'不等于|并不|并非|不是', sentence)
                    and not _DUTY.search(sentence))
        if not (connected or contrast or _CONTINUATION.match(sentence)):
            return None
        # A new grammatical subject can impose an independent obligation even
        # in the same paragraph. Don't attribute it to the preceding topic.
        duty = _DUTY.search(sentence)
        if duty and not (subject in sentence[:duty.start()] or _CONTINUATION.match(sentence)
                         or (re.match(r'^(若|如|当|除|只有|仅当|在)', sentence) and connected)):
            return None
        vocabulary.update(terms)
    ranges = [(s.start() + len(s[0]) - len(s[0].lstrip()), s.end()) for s in sentences]
    source = make_source(note, ranges)
    # Present the answer first and keep the author's surrounding explanations
    # in their original paragraphs, including unlabelled conditions/deadlines.
    paragraphs = []
    for s in sentences:
        if s == primary:
            continue
        if (paragraphs and not body[paragraphs[-1][-1].end():s.start()].strip()
                and '\n' not in body[paragraphs[-1][-1].end():s.start()]):
            paragraphs[-1].append(s)
        else:
            paragraphs.append([s])
    answer = '\n\n'.join([primary[0].strip() + ' [1]'] +
                         [''.join(s[0].strip() for s in paragraph) + ' [1]' for paragraph in paragraphs])
    result = apply_guard(dict(answer=answer, sources=[], provided_sources=[source],
                              trace=dict(generation_calls=0, messages=[], rendering='stated_requirements')))
    return dict(mode='single_free_text', sources=[source], direct_record_response=result)
