# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Read explicit duties of one named party, retaining the condition and its antecedent."""
import re

from .citation_guard import apply_guard
from .labeled_passages import make_source
from .source_scope import TITLE


SUBJECT = r'[\u3400-\u9fffA-Za-z]{2,22}'
ASK = re.compile(rf'(?P<role>{SUBJECT}?)(?:(?:的|之)(?:责任|責任|职责|職責)(?:有哪[些几項项]|是什[么麼]|有哪些|是什么)'
                 r'|(?:需要|应当|應當|要|须|須)?(?:承担|承擔|負|负)(?:什么|什麼|哪些)(?:责任|責任))')
DUTY = re.compile(r'负(?:有|担)?[^，,。；;]{0,16}责任|負(?:有|擔)?[^，,。；;]{0,16}責任|'
                  r'承[担擔][^，,。；;]{0,16}[责責]任|[负負][责責]|[职職][责責]')
CONDITION = re.compile(r'^(?:如|當|当|若|在|對於|对于|除|僅在|仅在|遇)')
REF = re.compile(r'(?:前[項项款]|上[一]?款)')
OTHER_REF = re.compile(r'上述|前述|下列|另見|另见|另行|依附件|见附件|如有例外')
FOLLOWUP = re.compile(r'^(?:但|惟|除(?:非|外|另)|前[款项項述]|上述|该责任|該責任|该职责|該職責|其(?:中|責任|责任)|另有|例外)')
SENTENCE = re.compile(r'[^。！？!?；;\r\n]+[。！？!?；;]?')
ARTICLE = re.compile(r'^\s*(?:#{1,6}\s+|第[一二三四五六七八九十百\d]+[条條章節节])')


def split_sentences(body):
    for match in SENTENCE.finditer(body):
        sentence = match[0].strip()
        if not sentence:
            continue
        start = match.start() + len(match[0]) - len(match[0].lstrip())
        yield start, start + len(sentence), sentence


def binding(sentence, role):
    clauses = re.split('[，,]', sentence)
    for index, clause in enumerate(clauses):
        if not clause.strip().startswith(role):
            continue
        tail = clause.strip()[len(role):]
        if (not re.match(r'^(?:僅|仅|就|对|對|應|应|需|须|須|承担|承擔|負|负|'
                         r'不|無|无|可以|得|必须|必須|只)', tail) or not DUTY.search(tail)):
            continue
        if index and not CONDITION.match(sentence):
            return None
        return ''.join(clauses[:index]), tail
    return None


def prior_duty(body, current_start, condition):
    prefix = body[:current_start].rstrip()
    paragraph = prefix[prefix.rfind('\n') + 1:]
    if not paragraph or ARTICLE.match(paragraph):
        return None
    matches = []
    for a, b, s in split_sentences(paragraph):
        owner = re.match(rf'^({SUBJECT}?)(?=就|對|对|應|应|負|负|承[担擔])', s)
        if owner and owner[1] in condition and binding(s, owner[1]) and not REF.search(s):
            matches.append((len(prefix) - len(paragraph) + a, len(prefix) - len(paragraph) + b))
    return matches[0] if len(matches) == 1 else None


def prepare(question, notes, scope, ocr):
    if not scope.explicit or scope.strict or scope.unresolved or len(scope.pairs) != 1:
        return None
    query = TITLE.sub('', question)
    query = re.sub(r'^(?:请|請)?(?:根据|依據|依据|参考)?\s*(?:回答|说明|說明|请问|請問)?[，,：:\s]*', '', query)
    match = ASK.fullmatch(query.strip('？?。 \t'))
    if not match:
        return None
    role = match['role']
    sid, fields = next(iter(scope.pairs.items()))
    if fields != {'content'} or (ocr.get(sid) or '').strip():
        return None
    note = notes[sid]
    body = note.get('content') or ''
    if not body or len(body) > 36000 or re.search(r'\[\d+\]', body):
        return None
    records = []
    for start, end, sentence in split_sentences(body):
        if role not in sentence or not DUTY.search(sentence):
            continue
        if ARTICLE.match(sentence):
            continue
        bound = binding(sentence, role)
        if not bound:
            # Another party's duty may mention the requested party as its object.
            # Unrecognised constructions cannot establish complete role coverage.
            other = re.match(rf'^({SUBJECT}?)(?=就|對|对|應|应|負|负|承[担擔])', sentence)
            if other and other[1] != role and binding(sentence, other[1]):
                continue
            return None
        following = body[end:].lstrip()
        if OTHER_REF.search(sentence) or FOLLOWUP.match(following):
            return None
        spans = [(start, end)]
        if REF.search(sentence):
            prior = prior_duty(body, start, bound[0])
            if not prior:
                return None
            spans.insert(0, prior)
        records.append(spans)
    if not 1 <= len(records) <= 6:
        return None
    sources, lines = [], []
    for spans in records:
        idx = len(sources) + 1
        sources.append(make_source(note, spans, idx))
        lines.append(''.join(body[a:b] for a,b in spans) + f' [{idx}]')
    response = apply_guard(dict(answer='\n'.join(lines), sources=[], provided_sources=sources,
                                trace=dict(generation_calls=0, messages=[], rendering='role_duties')))
    return dict(mode='single_free_text', sources=sources, direct_record_response=response)
