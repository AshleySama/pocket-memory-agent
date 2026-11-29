# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Answer single event-date lookups from attributed, dated original statements."""
from dataclasses import dataclass
import re

from .citation_guard import apply_guard
from .enumerated_list import original_span, source_record


WHEN = r'(?:什么(?:时间|时候)|哪一?年|哪一?天|何时|何年|几月几日)'
FOUNDED = r'成立|创立|设立|组建|创办'
RENAMED = r'更名|改名'
CAPTURED = r'抓获归案|抓获|落网|被捕'
EVENTS = rf'{FOUNDED}|{RENAMED}|{CAPTURED}|逮捕|拘留|上线|投产|验收|签约|发布|交付|开工|竣工'
ENTITY = r'[\u3400-\u9fffA-Za-z0-9·]{2,64}?'
DATE = re.compile(r'(?<!\d)\d{4}年(?:\d{1,2}月(?:\d{1,2}[日号](?:\s*(?:上午|下午|晚上|凌晨|中午)?\s*'
                  r'\d{1,2}[时点](?:\d{1,2}分)?(?:左右|许)?)?)?)?')
SENTENCE = re.compile(r'[^。；;！？!?\r\n]+[。；;！？!?]?')
UNCERTAIN = re.compile(r'预计|拟于|拟定|拟在|计划|打算|计划将|推迟|取消|更正|有误|不属实|否认|撤销|'
                       r'尚未|未曾|未能|并未|并非|如果|假如|据称|传闻|可能|不早于|不晚于|不迟于|最迟')
TIME_RANGE = re.compile(r'\d{4}年?\s*[至到—–~-]\s*\d{2,4}年')


def guarded(text, event):
    return UNCERTAIN.search(text) or re.search(r'(?:未|没有|不会|拟|将|暂缓|据说)(?:正式|实际|依法)?(?:'+event+')',text)


@dataclass(frozen=True)
class Record:
    start: int
    end: int
    text: str
    date: str


def request(question, title):
    if not re.search(WHEN, question):
        return None
    # Remove only the source preamble. A named object elsewhere is substantive.
    q = re.sub(r'^(?:请)?(?:根据|依据|参考)[《【]' + re.escape(title) +
               r'[》】](?:回答)?[：:,，\s]*', '', question.strip())
    q = re.sub(r'^请问(?:一下)?', '', q).strip('？? 。')
    event = '(?P<event>' + EVENTS + ')'
    subject = '(?P<subject>' + ENTITY + ')'
    for pattern in (
        rf'(?:在|于)?{WHEN}(?:正式)?{event}(?:了)?{subject}',
        rf'{subject}(?:是)?(?:在|于)?{WHEN}(?:被)?(?:正式)?{event}(?:的)?',
        rf'{subject}(?:被)?(?:正式)?{event}(?:的)?(?:日期|时间|年份)?(?:是|在|于)?{WHEN}',
    ):
        match = re.fullmatch(pattern, q)
        if match:
            name = match['subject']
            if re.search(r'是否|什么时候|哪一|分别|如果|同时|相比|之前|之后|期间|最初|首次|第二次|再次|以及|并且|[与和]', name):
                return None
            return name, match['event']
    return None


def compatible(values):
    """A day and a more precise time on that day can describe one event."""
    ordered = sorted(values, key=lambda r: len(r.date), reverse=True)
    if ordered and all(ordered[0].date == r.date or
                       (r.date[-1] in '年月日号' and ordered[0].date.startswith(r.date)) for r in ordered):
        # A precision qualifier is part of the source value (e.g. 九时许).
        return ordered[0]
    return None


def date_records(body):
    for match in SENTENCE.finditer(body):
        text = match[0]
        dates = list(DATE.finditer(text))
        if len(dates) == 1 and not TIME_RANGE.search(text):
            yield Record(*match.span(), text, dates[0][0])


def subject_before_verb(left, name, date, passive):
    # Apply a boundary to the *whole* named actor. E.g. 甲组 is not 新甲组.
    left = left.replace(date, '§').strip()
    prefix = r'(?:^|[，,：:]|§[，,]?)\s*(?:被告人|原告|被告|申请人)?'
    attribution = r'(?:于|在)?§?\s*(?:正式|依法|已)?'
    if passive:
        attribution += r'(?:在[^，。；被将把与和]{1,24})?(?:被(?:[^，。；被将把与和]{2,16}(?:机关|部门|人员|民警|警方))?)?'
    return bool(re.search(prefix + re.escape(name) + attribution + '$', left))


def direct(record, name, event):
    pattern = CAPTURED if re.fullmatch(CAPTURED, event) else FOUNDED if re.fullmatch(FOUNDED, event) else event
    for verb in re.finditer(pattern, record.text):
        left = record.text[:verb.start()]
        if record.date in left:
            governed = left.split(record.date, 1)[1].lstrip('，, ')
            if re.search(r'[，,；;：:]',governed):
                continue
        # 1995年，甲中心正式上线。 / 甲中心于1995年上线。
        if record.date in left and subject_before_verb(left, name, record.date, re.fullmatch(CAPTURED, event) is not None or event in ('逮捕','拘留')):
            remaining = record.text[verb.end():].strip('。；;，, \t')
            if not remaining or (re.fullmatch(RENAMED, event) and remaining.startswith('为')):
                return True
        # 甲中心成立于2005年。 / 2005年，后勤部门组建了甲中心。
        if (subject_before_verb(left, name, record.date, False)
                and re.fullmatch(r'(?:于|在)' + re.escape(record.date) + r'[。；;]?', record.text[verb.end():])):
            return True
        if (re.fullmatch(FOUNDED, event) and record.date in left and
                re.fullmatch(r'了?' + re.escape(name) + r'[。；;]?', record.text[verb.end():])):
            return True
    return False


def linked_foundings(records, body, name):
    """Join an explicit predecessor to an explicit rename in the same local history."""
    found = []
    rename_claims = set()
    for renamed in records:
        edge = re.search(re.escape(renamed.date) + rf'[，,]\s*(?P<old>{ENTITY})(?:正式)?(?:{RENAMED})为(?P<new>{ENTITY})[。；;]?$',
                         renamed.text)
        if not edge or not name.endswith(edge['new']):
            continue
        rename_claims.add((edge['old'], edge['new'], renamed.date))
        parent = name[:-len(edge['new'])]
        for origin in records:
            if origin.end > renamed.start or renamed.start-origin.end > 800:
                continue
            start = re.search(rf'(?:{FOUNDED})(?:了)?(?P<unit>{ENTITY})[。；;]?$', origin.text)
            if not start or not edge['old'].endswith(start['unit']) or origin.date not in origin.text[:start.start()]:
                continue
            sponsor = edge['old'][:-len(start['unit'])]
            if sponsor and not re.search(re.escape(origin.date) + r'[，,]\s*' + re.escape(sponsor) +
                                         r'(?:将|把|合并|正式|' + FOUNDED + r')',origin.text):
                continue
            if parent and (not sponsor or not parent.endswith(sponsor) or
                           parent not in body[max(0, origin.start-700):renamed.end]):
                continue
            if guarded(origin.text, FOUNDED) or guarded(renamed.text, RENAMED):
                return []
            if any(start['unit'] in s[0] and re.search(FOUNDED,s[0]) and guarded(s[0],FOUNDED)
                   for s in SENTENCE.finditer(body)):
                return []
            found.append((origin, renamed))
    return found if len(rename_claims) == 1 else []


def prepare(question, notes, scope, ocr):
    if not scope.explicit or scope.unresolved or scope.strict or len(scope.pairs) != 1:
        return None
    sid, fields = next(iter(scope.pairs.items()))
    note = notes[sid]
    wanted = request(question, note['title'])
    if not wanted or fields != {'content'} or (ocr.get(sid) or '').strip():
        return None
    name, event = wanted
    body = note.get('content') or ''
    if not body or len(body) > 80000:
        return None
    records = list(date_records(body))
    hits = [r for r in records if direct(r, name, event)]
    # Civil apprehension language does not establish the date of a *formal*
    # arrest. A missing or contested distinction goes back to the full reader.
    named = [s[0] for s in SENTENCE.finditer(body) if name in s[0]]
    if event == '被捕' and any('逮捕' in s for s in named):
        return None
    pattern = FOUNDED if re.fullmatch(FOUNDED, event) else CAPTURED if re.fullmatch(CAPTURED, event) else event
    if any(re.search(pattern, s) and (guarded(s, pattern) or TIME_RANGE.search(s)
                                      or len(DATE.findall(s))>1) for s in named):
        return None
    linked = linked_foundings(records, body, name) if re.fullmatch(FOUNDED, event) else []
    if len(linked) > 1 or any(UNCERTAIN.search(r.text) for r in hits):
        return None
    origins = hits + [origin for origin, _ in linked]
    chosen = compatible(origins)
    if not chosen:
        return None
    matching = [chosen] + ([linked[0][1]] if linked else [])
    sources = []
    lines = []
    for i, row in enumerate(matching, 1):
        span = original_span(body, row.start, row.end, note)
        src = source_record(note, i, span, [span])
        sources.append(src)
        lines.append(f'{row.text.strip()} [{i}]')
    response = apply_guard(dict(answer='\n'.join(lines), sources=[], provided_sources=sources,
                                trace=dict(generation_calls=0, messages=[], rendering='attributed_event_date')))
    return dict(mode='single_free_text', sources=sources, direct_record_response=response)
