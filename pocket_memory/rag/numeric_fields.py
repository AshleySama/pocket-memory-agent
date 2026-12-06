# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Bind a calendar value or amount to its stated event or field for reading."""
from datetime import date
import re
import unicodedata


YEAR = r'(?:1\d{3}|2\d{3})'
YEAR_RANGE = re.compile(r'(?<!\d)(' + YEAR + r')\s*(?:年\s*)?[-–—~～至到]\s*(' + YEAR + r')\s*年(?!\d)')
CAL_DATE = re.compile(r'(?<!\d)(' + YEAR + r')(?:年(\d{1,2})月(\d{1,2})日|-(\d{2})-(\d{2}))(?!\d)')
YEAR_ONLY = re.compile(r'(?<!\d)(' + YEAR + r')年(?!\d)')
CLAUSE = re.compile(r'[^；;，,。！？!?\n]+')
INCOMPLETE = re.compile(r'^(?:如果|若|只有|除非|即使|当|截至|此前|其后|否则|但|或|其|该|同日)')
QTY = re.compile(r'(?<!\d)([-+]?\d+(?:\.\d+)?)\s*(万?元|亿?元|万元|个|人|项|台|册|份|公斤|千克|件|[%‰])')
FOUR_DIGITS = re.compile(r'\d{4}')


def _text(s):
    return ''.join(unicodedata.normalize('NFKC',s).split()).strip('，,；;。！？!?')


def calendar_field(text):
    if not FOUR_DIGITS.search(text):
        return None
    value=_text(text)
    spans=[]
    for p,style in ((YEAR_RANGE,'year-range'),(CAL_DATE,'date'),(YEAR_ONLY,'year')):
        for m in p.finditer(value):
            if any(a<=m.start()<b or a<m.end()<=b for a,b,_,_ in spans):
                continue
            if style=='year-range':
                key=(int(m[1]),int(m[2]))
                if key[0]>key[1]:return None
            elif style=='date':
                try:key=(date(int(m[1]),int(m[2] or m[4]),int(m[3] or m[5])).isoformat(),)
                except ValueError:return None
            else:
                key=(int(m[1]),)
            spans.append((m.start(),m.end(),style,key))
    if len(spans)!=1:return None
    a,b,style,key=spans[0]
    prefix,suffix=value[:a],value[b:]
    # Only an adjacent linking copula/temporal preposition is grammatical
    # scaffolding. Never drop an object, a value qualifier or a negation.
    if suffix:
        prefix=re.sub(r'[于在]$','',prefix)
    else:
        prefix=re.sub(r'(?:的(?:日期|时间|年份))?[为是]$|[于在]$','',prefix)
    frame=prefix+suffix
    if not 4<=len(frame)<=80 or not re.search(r'[\u3400-\u9fff]',frame):
        return None
    return style,key,frame


def locate_date(claim, original):
    target=calendar_field(claim)
    if not target:return None
    return _date_location(target, original)


def _date_location(target, original):
    pieces=list(CLAUSE.finditer(original))
    if any(INCOMPLETE.match(m[0].strip()) for m in pieces):
        return None
    if len(pieces)>1 and any(not calendar_field(m[0]) for m in pieces):
        return None
    found=[(m.start(),m.end()) for m in pieces if calendar_field(m[0])==target]
    return found[0] if len(found)==1 else None


def calendar_spans(claim, candidates):
    """Expose a single verified subspan, including its subject and event."""
    target = calendar_field(claim)
    if not target:
        return []
    matches = {}
    for span in candidates:
        offset = _date_location(target, span['quote'])
        if offset is None:
            continue
        start, end = offset
        quote = span['quote'][start:end]
        absolute = (span['char_start'] + start, span['char_start'] + end)
        matches[absolute] = dict(span, char_start=absolute[0], char_end_exclusive=absolute[1], quote=quote)
    return list(matches.values()) if len(matches) == 1 else []


def conflicting_calendar_field(claim, original):
    target = calendar_field(claim)
    if not target:
        return False
    events = [calendar_field(m[0]) for m in CLAUSE.finditer(original)]
    if not events or not all(events):
        return False
    # These are fully parsed event records. A date from another action or a
    # field with different endpoints cannot justify a position in this source.
    return target not in events


def amount_assignments(text):
    result=[]
    for m in CLAUSE.finditer(_text(text)):
        clause=m[0]
        amounts=list(QTY.finditer(clause))
        if len(amounts)!=1:continue
        value=amounts[0]
        prefix=clause[:value.start()]
        field=re.fullmatch(r'(.{2,45}?)(?:[为是]|[：:])',prefix)
        if not field:
            field=re.fullmatch(r'(.{0,42}(?:金额|数量|单价|人数|总额|费用|份数|件数|净重|毛重|预算|报价))',prefix)
        if field and not clause[value.end():].strip('元整'):
            result.append((value.groups(),field[1]))
    return result


def incompatible_amount_role(claim,original):
    """Veto a value attached to the wrong explicit field in a multi-field source."""
    if not QTY.search(claim) or not re.search('[，,；;。]',original):
        return False
    claimed=amount_assignments(claim)
    stated=amount_assignments(original)
    for value,field in claimed:
        same_unit=[(v,name) for v,name in stated if v[1]==value[1]]
        if len({v for v,name in same_unit})<2:
            continue
        def shared_tail(name):
            count=0
            for left,right in zip(reversed(field),reversed(name)):
                if left!=right:break
                count+=1
            return count
        same=max((shared_tail(name) for v,name in same_unit if v==value),default=0)
        competing=max((shared_tail(name) for v,name in same_unit if v!=value),default=0)
        if competing>=2 and competing>=same:return True
    return False
