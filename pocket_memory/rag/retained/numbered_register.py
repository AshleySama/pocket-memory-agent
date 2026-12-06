# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Return a named source's literal numbered entries for a simple collection request."""
from contextlib import closing
from pathlib import Path
import re
import sqlite3

from .citation_guard import CITE, apply_guard
from .enumerated_list import NUM, label_records, outside_records
from .labeled_passages import make_source
from .projection_context import PROGRESS
from .question_plan import number


WORD = r'[\u3400-\u9fffA-Za-z0-9]{2,16}?'
WHICH = r'(?:哪些|什么|哪几项|哪几条|哪几种)'
FIELDS = r'(?P<fields>[\u3400-\u9fff]{2,24}?)'
QUESTIONS = (
    re.compile(r'(?P<owner>'+WORD+r')(?:存在|面临|包含|包括|有)'+WHICH+FIELDS),
    re.compile(r'(?P<owner>'+WORD+r')的'+FIELDS+r'(?:都)?(?:有|包括|包含)?'+WHICH),
)
ACTIONS = {'处理动作', '处理措施', '应对措施', '应对办法', '缓解措施', '整改措施'}
ADMIN = {'负责人', '责任人', '责任部门', '完成时间', '截止时间'}
FIELD = re.compile(r'(?:^|(?<=[。；;\n]))[ \t]*(?P<name>[\u3400-\u9fff]{2,16})[：:]')
# Explicit modifiers of the register itself take precedence over administrative fields.
BINDING = re.compile(r'例外|除非|前提|仅(?:在|对|限|当)|不适用|适用范围|上[述列]|以上各|另(?:见|有|增)|'
                     r'新增|补充|取消|作废|(?:第[四五六七八九十\d]+项)|详见|参见')
SUPPLEMENT = re.compile(r'补充|更正|修订|追加|新增|例外|豁免|尚有|还(?:有|存在|面临)|另(?:有|外|一项)')
CLAIM = re.compile(r'可能|仍需|会导致|无法|难以|延期|缺少|尚未|超过|不足|中断|未能|存在|面临|发现')
MAX_NOTES = 256
MAX_CHUNKS = 512
MAX_CHARS = 300_000


def request(question):
    q = re.sub(r'\s+', '', question).rstrip('？?。')
    q = re.sub(r'^(?:请问|请列出|请列举)', '', q)
    for form in QUESTIONS:
        match = form.fullmatch(q)
        if not match:
            continue
        fields = re.split(r'以及|和|与|及', match['fields'])
        if len(fields) == 1 or (len(fields) == 2 and fields[1] in ACTIONS):
            return match['owner'], fields[0], len(fields) == 2
    return None


def document_passages(database, documents, remaining, *, require_complete=False):
    """Inspect saved document chunks including those not yet embedded. Stop at the budget."""
    if not documents:
        return ()
    if len(documents) > MAX_NOTES:
        return None
    placeholders = ','.join('?' for _ in documents)
    rows = []
    seen = {}
    with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro', uri=True)) as db:
        query = (f'SELECT document_id, CASE WHEN length(text)<=? THEN text END FROM document_chunks '
                 f'WHERE document_id IN ({placeholders}) LIMIT ?')
        for sid, text in db.execute(query, (remaining, *documents, MAX_CHUNKS + 1)):
            if text is None or len(rows) == MAX_CHUNKS or len(text) > remaining:
                return None
            remaining -= len(text)
            rows.append((documents[sid]['title'], text))
            if require_complete and text.strip():
                seen[sid] = seen.get(sid, 0) + 1
        if require_complete:
            library = Path(database).resolve().parent
            meta = db.execute(f'SELECT id,status,chunk_count,file_type,stored_path FROM documents '
                              f'WHERE id IN ({placeholders})', tuple(documents)).fetchall()
            if len(meta) != len(documents):
                return None
            for sid, status, count, kind, stored_path in meta:
                if status == 'ready' and count and seen.get(sid) == count:
                    continue
                # Some libraries retain failed empty TXT imports for retry.
                # Verify the original itself is whitespace; never infer this
                # from an error message or ignore a failed nonempty source.
                if kind != 'txt' or count or seen.get(sid) or not stored_path:
                    return None
                path = (library / stored_path).resolve()
                if not path.is_relative_to(library):
                    return None
                with path.open('rb') as original:
                    prefix = original.read(65)
                if len(prefix)>64 or prefix.removeprefix(b'\xef\xbb\xbf').strip():
                    return None
    return rows


def owner_names(root_title, owner):
    """Also recognize the specific name without its category, e.g. a project site log."""
    prefix, matched, _ = root_title.partition(owner)
    if not matched:
        return ()
    name = prefix.strip(' \t-—·:：《》【】“”')
    if len(name) >= 2:
        return (prefix+owner, name)
    # The query can already contain the name and category together. Shortening
    # a bare category (项目) would tie unrelated records together.
    if len(owner) > 2:
        qualified = re.fullmatch(r'(.{2,}?)(?:项目|工程|课题|任务|流程|系统|方案)', owner)
        return (owner, qualified[1]) if qualified else (owner,)
    return ()


def competing(title, text, owner, labels, names):
    if not text.strip():
        return False
    if (any(name in title or name in text for name in names)
            or any(label in title for label in labels)
            or (SUPPLEMENT.search(title) and
                (owner in title or owner in text or any(label in text for label in labels)))):
        return True
    subject = re.escape(owner)
    for sentence in re.split(r'[。！？!?；;\n]', text):
        declarations = any(label in sentence for label in labels)
        if declarations:
            for label in labels:
                if re.search(re.escape(label) + r'(?:[一二三四五六七八九十\d]*\s*[：:]|是|为|包括|在于)|'
                             r'(?:^|[|｜>])\s*' + re.escape(label) + r'\s*(?:$|[|｜<])', sentence):
                    return True
            if SUPPLEMENT.search(sentence) or re.search(r'(?:存在|面临|易引发|将导致|已发生|需防范)[^，,。；;]{0,24}'
                                                         + '(?:'+'|'.join(map(re.escape, labels))+')', sentence):
                return True
        if re.search(r'(?:该|本|此|上述|这个)' + subject, sentence):
            if declarations or CLAIM.search(sentence) or SUPPLEMENT.search(sentence):
                return True
        if re.search(subject+r'(?:仍|还|将|目前|可能|会|存在|面临)', sentence) and CLAIM.search(sentence):
            return True
        if declarations and owner in sentence and re.search(r'也?是(?:这?[个项种类]|该|本)?|构成|造成|导致|发生',sentence):
            return True
        if owner in title:
            if SUPPLEMENT.search(sentence) or (owner in sentence and CLAIM.search(sentence)):
                return True
            if declarations and not (
                re.search(r'(?:可(?:以)?(?:把|将)|(?:用于|用来)(?:把|将)?)', sentence)
                and re.search(r'(?:整理|记录|管理|沉淀|汇总|收集)', sentence)
                and not CLAIM.search(sentence)
            ):
                return True
    return False


def row_range(body, rec, action):
    start, value_end, end = rec['start'], rec['display_end'], rec['end']
    tail = body[value_end:end]
    fields = list(FIELD.finditer(tail))
    if tail.strip() and (not fields or tail[:fields[0].start()].strip()):
        return None
    names = [field['name'] for field in fields]
    if len(set(names)) != len(names):
        return None
    responses = [i for i, name in enumerate(names) if name in ACTIONS]
    if len(responses) > 1 or (action and len(responses) != 1):
        return None
    if action:
        # Include the entire record, including responsibility and deadline as
        # qualifications of the requested action; never borrow a neighbouring field.
        i = responses[0]
        field_end = fields[i+1].start() if i+1 < len(fields) else len(tail)
        if not tail[fields[i].end():field_end].strip(' \t\r\n；;。'):
            return None
        return start, end
    if (any(name not in ACTIONS | ADMIN for name in names) or BINDING.search(tail)
            or SUPPLEMENT.search(tail) or re.search(r'但|若|如果|否则|仅当|只有|不再|[。！？]\s*[^\s]',tail)):
        return start, end
    return start, value_end


def prepare(question, notes, scope, ocr, documents, database):
    if scope.explicit or scope.strict or scope.unresolved or scope.constrained:
        return None
    parsed = request(question)
    if parsed is None or len(notes) > MAX_NOTES:
        return None
    owner, label, action = parsed
    total = sum(len(note['content']) + len(ocr.get(sid, '')) for sid, note in notes.items())
    if total > MAX_CHARS:
        return None
    def title(note):
        from . import pilot
        return pilot.note_display_title(note, notes)
    hits = [n for n in notes.values() if owner in title(n) and label in n['content']
            and re.search(r'(?m)^[ \t]*(?:[-*][ \t]+)?'+re.escape(label)+r'(?:1|一)[：:]', n['content'])]
    if len(hits) != 1:
        return None
    note = hits[0]
    body = note['content']
    if (len(body)>24_000 or CITE.search(body)
            or sum(1 for _ in re.finditer(r'(?m)^[ \t]*(?:[-*][ \t]+)?'+re.escape(label)+NUM,body))>16):
        return None
    rows = label_records(body, label, note)
    if (not rows or not 2 <= len(rows) <= 16
            or [r['ordinal'] for r in rows] != list(range(1,len(rows)+1))
            or re.search(r'</?\w+\b|\|[^\n]+\|', body)
            or ocr.get(note['id'], '').strip()):
        return None
    context = []
    for a, b, _ in outside_records(body, rows):
        for part in re.finditer(r'[^\r\n]+', body[a:b]):
            paragraph = part[0].strip()
            if (PROGRESS.match(paragraph) and label not in paragraph
                    and not BINDING.search(paragraph) and not SUPPLEMENT.search(paragraph)):
                continue
            # Keep the author's register heading, including timing/other
            # qualifications. An explicit count must match the numbered body.
            count = re.search('('+NUM+r')(?:项|条|类|种|个)'+re.escape(label), paragraph)
            if (a > rows[0]['start'] or len(paragraph)>70 or label not in paragraph
                    or (count and number(count[1]) != len(rows))
                    or not (count or re.fullmatch(r'[^。，,；;]{0,40}'+re.escape(label)
                                                  +r'(?:清单|登记表|列表|汇总|记录)[。：:]?',paragraph))):
                return None
            context.append((a+part.start(), a+part.end()))
    ranges = [row_range(body, row, action) for row in rows]
    if None in ranges:
        return None
    labels = (label, '隐患') if label == '风险' else (label,)
    family = note.get('parent_note_id') or note['id']
    root_title = notes.get(family,note)['title']
    names = owner_names(root_title, owner)
    if any(any(term in doc['title'] for term in (*labels, *names)) for doc in documents.values()):
        return None
    for sid, other in notes.items():
        if sid == note['id']:
            continue
        same_family = family == (other.get('parent_note_id') or sid)
        for text in (other['content'], ocr.get(sid, '')):
            if ((same_family and text.strip())
                    or competing(title(other), text, owner, labels, names)):
                return None
    try:
        chunks = document_passages(database, documents, MAX_CHARS - total)
    except (OSError, sqlite3.Error):
        return None
    if chunks is None or any(competing(t, text, owner, labels, names) for t, text in chunks):
        return None
    source = make_source(note, context + ranges)
    heading = f'《{title(note)}》列出的{label}' + ('及相应措施' if action else '') + '如下。'
    if context:
        heading += '原文记载“' + ' '.join(body[a:b] for a,b in context) + '” [1]'
    lines = [body[a:b]+' [1]' for a,b in ranges]
    result = apply_guard(dict(answer=heading+'\n\n'+'\n\n'.join(lines), provided_sources=[source],
                              trace=dict(generation_calls=0, messages=[], rendering='numbered_register')))
    return dict(mode='single_free_text', sources=[source], direct_record_response=result)
