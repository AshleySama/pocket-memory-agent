# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Read a bounded, numbered OCR text table without consulting the note body.

Only literal ordered headings, a complete row, and an unambiguous column layout
may produce a value. A line wrap inferred from a single record is insufficient.
"""
import re

from .source_scope import norm


_NUMBER = re.compile(r'([1-9]\d{0,3})([^\d\s].{1,64})')
_HEADER = re.compile(r'[\w\u3400-\u9fff]{1,20}')
_INPUT = re.compile(r'(.{2,12}?)(输入(?:资料|材料|数据|文件|信息))')
_READ = re.compile(r'(?:要|需|需要)?(?:读|读取|用|使用)(?:什么|哪些)(?:资料|数据|材料|文件|信息)?')
_OUTPUT = re.compile(r'(?:会|要)?(?:输出|产出|交付)(?:什么|哪些)?(?:结果|内容|信息)?')
_ASK_TAIL = re.compile(r'(?:分别|各自|现在|目前|当前|的|是|什么|哪些|如何|怎样|请问|请列出|请列明)*')


def _headings(lines):
    labels = [s for s,_,_ in lines]
    if (not 4 <= len(labels) <= 15 or labels[0] not in ('编号','序号','行号','ID')
            or not labels[1].endswith(('名称','姓名','标题','对象')) or not all(_HEADER.fullmatch(h) for h in labels)):
        return None
    # A physically merged input heading can be separated only in an actual
    # input/output header pair. The reconstructed width is checked below.
    merged = False
    expanded = []
    for h in labels:
        glued = _INPUT.fullmatch(h)
        if (glued and glued[1].endswith(('场景','范围','用途','环节','阶段','对象'))
                and any(other.startswith('输出') for other in labels)):
            if merged:
                return None
            expanded.extend(glued.groups())
            merged = True
        else:
            expanded.append(h)
    return (expanded,merged) if len(expanded)==len(set(map(norm,expanded))) else None


def _split_row(headers, values, peers):
    if len(values) == len(headers):
        return values, None
    if len(values)!=len(headers)+1:
        return None
    # Strong corpus-local wrap anchors cross a literal heading boundary,
    # e.g. a value ending in its column's role name, split across two lines.
    # Require the same fragments at the same distance from the row end in
    # two other complete records. Never guess free-text continuation lines.
    layouts = []
    for j, h in enumerate(headers):
        left,right = values[j:j+2]
        word = left+right
        if not (word.endswith(h) and 0<len(right)<len(h) and not left.endswith(h)):
            continue
        remaining = len(values) - j
        if sum(len(p)>=remaining and p[len(p)-remaining:len(p)-remaining+2]==[left,right] for p in peers)<2:
            continue
        layouts.append((values[:j]+[word]+values[j+2:],j))
    return layouts[0] if len(layouts)==1 else None


def _fields(question,name,headers):
    q = norm(question)
    if q.count(norm(name))!=1:
        return None
    lead, tail = q.split(norm(name))
    lead = re.sub(r'《[^》]+》|【[^】]+】','',lead)
    lead = re.sub(r'只读|只看|只按|仅根据|仅看|仅用|根据|依据|(?:已(?:经)?)?保存|'
                  r'ocr|文本|原文|读取|使用|请问|请|的|里|中|[，,：:。]','',lead)
    if lead:
        return None
    pieces = [p for p in re.split(r'[,，、；;?？。]|以及|和|与',tail) if p]
    fields=[]
    for i,part in enumerate(pieces):
        if i==0:
            part=part.removeprefix('的')
        if _READ.fullmatch(part):
            matches=[h for h in headers if h.startswith('输入')]
        elif _OUTPUT.fullmatch(part):
            matches=[h for h in headers if h.startswith('输出')]
        else:
            matches=[h for h in headers if norm(h) in part and _ASK_TAIL.fullmatch(part.replace(norm(h),'',1))]
        if len(matches)!=1 or matches[0] in fields:
            return None
        fields.append(matches[0])
    return fields or None


def match(question, body):
    if not body or len(body)>16000:
        return None
    lines = [(m[0].strip(),m.start(),m.end()) for m in re.finditer(r'[^\r\n]+',body) if m[0].strip()]
    starts = [(i,m) for i,(s,_,_) in enumerate(lines) if (m:=_NUMBER.fullmatch(s))]
    if not 3<=len(starts)<=200 or [int(m[1]) for _,m in starts]!=list(range(1,len(starts)+1)):
        return None
    header_end = starts[0][0]
    parsed = _headings(lines[:header_end])
    if not parsed:
        return None
    all_headers,merged = parsed
    headers = all_headers[2:]
    hits = [idx for idx,(_,m) in enumerate(starts) if norm(m[2]) in norm(question)]
    if len(hits)!=1 or len({norm(m[2]) for _,m in starts})!=len(starts):
        return None
    ix, = hits
    start, name_match = starts[ix]
    title = name_match[2]
    wanted = _fields(question,title,headers)
    if not wanted:
        return None
    rows = []
    for n,(i,_) in enumerate(starts):
        end = starts[n+1][0] if n+1<len(starts) else len(lines)
        rows.append([s for s,_,_ in lines[i+1:end]])
    # A split heading changes the implied number of columns. Require other
    # rows to independently corroborate that width, including any proven wrap.
    if any(len(row)<len(headers) for row in rows):
        return None
    if merged and sum(_split_row(headers,row,rows[:j]+rows[j+1:]) is not None
                      for j,row in enumerate(rows) if j!=ix)<2:
        return None
    layout = _split_row(headers,rows[ix],rows[:ix]+rows[ix+1:])
    if layout is None:
        return None
    cells,wrapped = layout
    spans = []
    for label in wanted:
        col = headers.index(label)
        first = start+1+col+int(wrapped is not None and wrapped<col)
        last = first+int(wrapped==col)
        a,b = lines[first][1],lines[last][2]
        if norm(body[a:b])!=norm(cells[col]):
            return None
        spans.append((a,b))
    end = starts[ix+1][0] if ix+1<len(starts) else len(lines)
    return dict(name=title,fields=[(h,cells[headers.index(h)]) for h in wanted],value_spans=spans,
                header_span=(lines[0][1],lines[header_end-1][2]),row_span=(lines[start][1],lines[end-1][2]))
