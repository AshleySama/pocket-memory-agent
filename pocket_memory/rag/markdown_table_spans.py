# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Verified coordinates for mixed Markdown-table + prose notes.

 enforces two strict invariants:
1. Non-table prose lines inside a note that also contains a Markdown pipe table
   retain their exact saved character offsets for prose focus matching.
2. Markdown table data rows are only highlighted when both row identity and
   asserted cell value(s) match AND no column header in the answer is swapped
   onto another column's cell value (preventing role-swap false positives).
"""
from __future__ import annotations

import hashlib
import re
import unicodedata


_PIPE_LINE = re.compile(r'^[ \t]*\|.*\|[ \t]*$')
_SEP_CELL = re.compile(r'^:?-{2,}:?$')
_CITE = re.compile(r'\[\s*(\d+)\s*\]')
_NUM_TOKEN = re.compile(r'[+-]?\d+(?:\.\d+)?')
_EMPTY_MARKERS = frozenset({'', '-', '—', '–', '/', '无', '空', '未填', '暂无'})


def _norm(value: str) -> str:
    return ''.join(re.findall(r'[\w\u3400-\u9fff+-]', unicodedata.normalize('NFKC', str(value or '')).casefold()))


def _norm_plain(value: str) -> str:
    return ''.join(re.findall(r'[\w\u3400-\u9fff]', unicodedata.normalize('NFKC', str(value or '')).casefold()))


def _split_pipe_cells(line: str) -> list[str]:
    stripped = line.strip()
    if not (stripped.startswith('|') and stripped.endswith('|')):
        return []
    inner = stripped[1:-1]
    return [c.strip().strip('*`').replace('\\|', '|') for c in re.split(r'(?<!\\)\|', inner)]


def _is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(_SEP_CELL.fullmatch(c.replace(' ', '')) for c in cells)


def parse_markdown_tables(body: str) -> list[dict]:
    """Return verified unmerged pipe tables with exact character offsets in body."""
    lines = []
    pos = 0
    for raw in body.splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        lines.append((pos, pos + len(line), line))
        pos += len(raw)

    tables = []
    i = 0
    n = len(lines)
    while i < n:
        start, end, line = lines[i]
        if not _PIPE_LINE.match(line):
            i += 1
            continue
        block = []
        while i < n and _PIPE_LINE.match(lines[i][2]):
            cells = _split_pipe_cells(lines[i][2])
            if len(cells) < 2:
                break
            block.append((lines[i][0], lines[i][1], lines[i][2], cells))
            i += 1
        if len(block) < 2:
            continue
        headers = block[0][3]
        if len(headers) < 2 or any(not h for h in headers) or len({_norm_plain(h) for h in headers}) != len(headers):
            continue
        data_start = 2 if len(block) >= 3 and _is_separator_row(block[1][3]) else 1
        rows = []
        valid = True
        for r_start, r_end, r_line, cells in block[data_start:]:
            if _is_separator_row(cells):
                continue
            if len(cells) != len(headers):
                valid = False
                break
            rows.append({
                'char_start': r_start,
                'char_end_exclusive': r_end,
                'quote': body[r_start:r_end],
                'cells': cells,
                'record': list(zip(headers, cells)),
            })
        if valid and rows:
            tables.append({
                'char_start': block[0][0],
                'char_end_exclusive': block[-1][1],
                'header_span': (block[0][0], block[0][1]),
                'headers': headers,
                'rows': rows,
            })
    return tables


def has_markdown_table(text: str) -> bool:
    return bool(parse_markdown_tables(str(text or '')))


def non_table_prose_ranges(body: str, a: int, b: int) -> list[tuple[int, int]]:
    """Return sub-intervals of [a, b) excluding Markdown pipe-table blocks."""
    tables = parse_markdown_tables(body)
    if not tables:
        return [(a, b)] if a < b else []
    excluded = [(max(a, t['char_start']), min(b, t['char_end_exclusive']))
                for t in tables if t['char_start'] < b and t['char_end_exclusive'] > a]
    if not excluded:
        return [(a, b)] if a < b else []
    excluded.sort()
    out = []
    cursor = a
    for lo, hi in excluded:
        if cursor < lo:
            out.append((cursor, lo))
        cursor = max(cursor, hi)
    if cursor < b:
        out.append((cursor, b))
    return out


def _strip_formula_suffix(value: str) -> str:
    return re.sub(r'[（(]公式[:：](?:[^（）()]|\([^()]*\))*[）)]', '', str(value or '')).strip()


def _cell_supported_in_text(header: str, value: str, text: str) -> bool:
    v = _strip_formula_suffix(value)
    if not v:
        return False
    norm_text = _norm(text)
    plain_text = _norm_plain(text)
    if v in _EMPTY_MARKERS:
        if v == '空':
            h_plain = _norm_plain(header)
            return bool(('为空' in text or '是空' in text or '空白' in text or '空栏' in text)
                        and (not h_plain or any(part in plain_text for part in (h_plain, h_plain[-2:]))))
        return False
    v_nums = _NUM_TOKEN.findall(v)
    t_nums = _NUM_TOKEN.findall(text)
    if v_nums:
        # Check exact unsigned digits if sign is expressed verbally (e.g. -4秒 <-> 慢4秒, +6秒 <-> 快6秒)
        for num in v_nums:
            unsigned = num.lstrip('+-')
            if num in t_nums:
                continue
            if num.startswith('-') and unsigned in [x.lstrip('+-') for x in t_nums] and re.search(r'慢|负|少|减|亏|低|提前|超前', text):
                continue
            if num.startswith('+') and unsigned in [x.lstrip('+-') for x in t_nums] and re.search(r'快|正|多|增|高|落后|滞后|超时', text):
                continue
            if not num.startswith(('+', '-')) and unsigned in [x.lstrip('+-') for x in t_nums]:
                continue
            return False
        v_alpha = re.sub(r'[+-]?\d+(?:\.\d+)?', '', _norm_plain(v))
        if v_alpha and v_alpha not in plain_text:
            # Allow unit omission only when header itself carries the unit (e.g. header='已封袋数', value='7')
            if len(v_alpha) > 2 or v_alpha not in _norm_plain(header):
                return False
        return True
    v_plain = _norm_plain(v)
    if len(v_plain) >= 2 and re.search(r'(?:合计|总计|小计|汇总)$', v_plain):
        if re.search(r'合计|总共|总计|小计|汇总|合起来|加起来|一共', text):
            return True
    if len(v_plain) >= 1 and v_plain in plain_text:
        return True
    if _KEY_OR_PERIOD_HDR.search(header) and _key_val_in_context(v_plain, plain_text):
        return True
    return False


def _has_role_swap(headers: list[str], cells: list[str], answer_text: str, other_pks: set[str] | None = None) -> bool:
    """Detect if another column's header is bound to this column's distinct value."""
    clean_clauses = [
        _norm_plain(_CITE.sub('', cl))
        for line in answer_text.splitlines()
        for cl in re.split(r'[，,；;。！？!?]', line)
        if _norm_plain(_CITE.sub('', cl))
    ]
    norm_headers = [_norm_plain(h) for h in headers]
    norm_cells = [_norm_plain(c) for c in cells]
    this_pk = norm_cells[0] if norm_cells else ''
    peer_pks = {p for p in (other_pks or set()) if p and p != this_pk}

    for j, (h_j, v_j) in enumerate(zip(norm_headers, norm_cells)):
        # Column 0 (primary key) and temporal/period key columns (e.g. "5月主列券数为34") are qualifiers, not swappable attributes
        if j == 0 or len(v_j) < 2 or v_j in _EMPTY_MARKERS or _KEY_OR_PERIOD_HDR.search(headers[j]):
            continue
        # Only check distinct values across this row
        if norm_cells.count(v_j) > 1:
            continue
        for clause in clean_clauses:
            if peer_pks and any(opk in clause for opk in peer_pks) and (not this_pk or this_pk not in clause):
                continue
            v_pos = clause.find(v_j)
            if v_pos < 0:
                continue
            own_pos = clause.find(h_j) if len(h_j) >= 2 else -1
            own_dist = abs((own_pos + len(h_j)) - v_pos) if own_pos >= 0 and own_pos <= v_pos else (
                abs(own_pos - (v_pos + len(v_j))) if own_pos >= 0 else 999
            )
            for k, h_k in enumerate(norm_headers):
                if k == j or k == 0 or len(h_k) < 2 or h_k == h_j:
                    continue
                # Skip if h_k is a substring of h_j or v_j
                if h_k in h_j or h_k in v_j:
                    continue
                k_pos = clause.find(h_k)
                if k_pos < 0:
                    continue
                v_k = norm_cells[k]
                # If column k's own value also appears right next to h_k (scanning all occurrences), h_k belongs to v_k
                if v_k and any(
                    abs((k_pos + len(h_k)) - m.start()) <= 3 or abs(k_pos - (m.start() + len(v_k))) <= 3
                    for m in re.finditer(re.escape(v_k), clause)
                ):
                    continue
                # Check tight binding between wrong header h_k and value v_j (e.g. "经办人周林", "经办人是周林")
                if k_pos < v_pos:
                    gap = clause[k_pos + len(h_k):v_pos]
                    if len(gap) <= 3 and re.fullmatch(r'(?:是|为|叫|由|系|任)?', gap) and len(gap) < own_dist:
                        return True
                else:
                    # If h_k is immediately followed by its own numeric value (e.g. "<modifier>主列券数为21"), h_k is not taking v_j
                    after_hk = clause[k_pos + len(h_k):]
                    if re.match(r'^(?:为|是|有|共|达)?[+-]?\d', after_hk):
                        continue
                    gap = clause[v_pos + len(v_j):k_pos]
                    if len(gap) <= 3 and re.fullmatch(r'(?:是|为|任|担任|负责)?', gap) and len(gap) < own_dist:
                        return True
    return False


def _verified_member_ranges(source: dict, note, body: str, revision: str) -> list[tuple[int, int]]:
    ranges = []
    for member in source.get('citation_members') or ():
        if member.get('verification') != 'exact_saved_original':
            continue
        if member.get('source_id') != note.id:
            continue
        if any(key in member and member[key] != getattr(note, key, None) for key in ('parent_note_id', 'tab_name')):
            continue
        for sp in member.get('spans') or ():
            if sp.get('field') != 'content' or sp.get('source_revision') != revision:
                continue
            a, b = sp.get('char_start'), sp.get('char_end_exclusive')
            if isinstance(a, int) and isinstance(b, int) and 0 <= a < b <= len(body) and body[a:b] == sp.get('quote'):
                ranges.append((a, b))
    if not ranges and source.get('source_field') in (None, 'content') and not re.search(r'<(?:table|tr)\b', body, re.I):
        ev = str(source.get('evidence') or '').strip()
        if ev:
            at = body.find(ev)
            if at >= 0 and body.find(ev, at + 1) < 0:
                ranges.append((at, at + len(ev)))
            else:
                # EvidenceRegistry skips _wrapped_passage when evidence contains pipe tables;
                # admit individual pipe-table rows only when header + that exact row appear verbatim & uniquely in both ev and body.
                for t in parse_markdown_tables(body):
                    hdr_line = body[t['header_span'][0]:t['header_span'][1]].strip()
                    for r in t['rows']:
                        if (hdr_line in ev or len(r['cells']) >= 3) and r['quote'].strip() in ev and body.count(r['quote']) == 1:
                            ranges.append((r['char_start'], r['char_end_exclusive']))
    return ranges


def locate_markdown_table_spans(question: str, answer: str, source: dict, store) -> dict:
    """Return display_spans for uniquely supported, role-verified Markdown table rows."""
    if store is None or source.get('source_type') != 'note' or source.get('structured_rows'):
        return {}
    sid = source.get('source_id')
    if not isinstance(sid, int):
        return {}
    try:
        note = store.get_note(sid)
        body = note.content
        if note.id != sid or not isinstance(body, str):
            return {}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}
    if any(k in source and source[k] != getattr(note, k, None) for k in ('parent_note_id', 'tab_name')):
        return {}

    revision = hashlib.sha256(body.encode('utf-8')).hexdigest()
    verified_ranges = _verified_member_ranges(source, note, body, revision)
    if not verified_ranges:
        return {}

    tables = [
        t for t in parse_markdown_tables(body)
        if any(
            any(lo <= r['char_start'] and r['char_end_exclusive'] <= hi for lo, hi in verified_ranges)
            for r in t['rows']
        )
    ]
    if not tables:
        return {}

def _extract_table_claims(answer: str, idx: int | None) -> list[str]:
    from .answer_anchor import sourced_claims
    claims: list[str] = []
    for c in sourced_claims(answer, idx):
        t = c['text'].strip()
        if t and not _PIPE_LINE.match(t):
            claims.append(t)
    if idx:
        all_cited_nums = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', str(answer or ''))}
        footer_cites_idx = bool(re.search(
            rf'(?:支持资料编号|支持来源|参考资料编号|引用资料编号|来源编号)[^\n]*\[\s*{int(idx)}\s*\]',
            str(answer or ''),
        ))
        for line in str(answer or '').splitlines():
            s_line = line.strip().lstrip('> ').strip()
            if not s_line or re.match(r'^\s*(?:支持资料编号|支持来源|参考资料编号|引用资料编号|来源编号)\s*[:：]', s_line):
                continue
            if _PIPE_LINE.match(s_line):
                # Keep echoed data rows only (never separator or header lines) when idx is cited
                cells = _split_pipe_cells(s_line)
                if cells and not _is_separator_row(cells) and (int(idx) in all_cited_nums):
                    row_txt = '；'.join(c for c in cells if c)
                    if row_txt and row_txt not in claims:
                        claims.append(row_txt)
                continue
            if re.search(rf'\[\s*{int(idx)}\s*\]', s_line) or all_cited_nums == {int(idx)} or footer_cites_idx:
                cleaned_line = _CITE.sub('', s_line).strip()
                if cleaned_line and not cleaned_line.endswith(('：', ':')) and cleaned_line not in claims:
                    claims.append(cleaned_line)
        if not claims and int(idx) in all_cited_nums:
            for line in str(answer or '').splitlines():
                s_line = line.strip().lstrip('> ').strip()
                if not s_line or _PIPE_LINE.match(s_line) or re.match(r'^\s*(?:支持资料编号|支持来源|参考资料编号|引用资料编号|来源编号)\s*[:：]', s_line):
                    continue
                cleaned_line = _CITE.sub('', s_line).strip()
                if len(cleaned_line) >= 4 and cleaned_line not in claims:
                    claims.append(cleaned_line)
    return claims


_KEY_OR_PERIOD_HDR = re.compile(
    r'车队|分队|工班|窑班|护段|标段|工段|区段|中队|小队|团队|车间|部门|主体|单位|工位|对象|名称|编号|标记|工单|批号|车号|车辆|设备|机号|仪器|样张|卷册|版本|版名|线路|展厅|讲堂|教室|科室|班组|教研室|专项组|月份|结算月|账期|季度|年度|日期|期间|班次|批次|券别|票种|票类|券种|品目|品类|标类|单类|名目|类别|'
    r'委托|归属|所属|领用方|领料|使用方|申领|客户|门店|场馆|展馆|分馆|分店|船组|病区|诊室|产线|材料|物料|材质|耗材|规格|物品|产品|商品|货品|配件|器材|项目|馆|方'
)
_VALUE_ATTR_HDR = re.compile(
    r'人|员|长|签字|检查|校读|核验|清点|初检|复核|复听|校核|承印|地点|位置|存放|入库|去向|用途|仓|库|格|柜|架|匣|窗|位|状态|备注|说明|处理|处置|结论|原因|意见|评语'
)
_NON_KEY_STATUS_OR_QTY_HDR = re.compile(
    r'状态|结果|结论|是否|备注|说明|处理|处置|原因|意见|评语|情况|进度|去向|用途|数量|片数|件数|根数|金额|费用|单价|总价|价格|差额|余额|占比|比例'
)
_PURE_NUM_VAL = re.compile(r'^[+\-−]?\d+(?:\.\d+)?(?:[%‰])?$')
_ID_PK_HDR = re.compile(r'编号|序号|单号|工单|批号|代码|代号|编码|车号|机号|船号|炉号')


def _key_val_in_context(val: str, ctx_plain: str, all_distinct_vals: set[str] | None = None) -> bool:
    if len(val) < 2 or _PURE_NUM_VAL.fullmatch(val):
        return False
    if val in ctx_plain:
        return True
    v_base = val.removesuffix('份')
    cn_months = ['一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月']
    if v_base in cn_months:
        m_i = cn_months.index(v_base) + 1
        return f'{m_i}月' in ctx_plain
    m_num = re.fullmatch(r'(\d{1,2})月', v_base)
    if m_num and 1 <= int(m_num.group(1)) <= 12:
        return cn_months[int(m_num.group(1)) - 1] in ctx_plain
    from .ledger_semantics import _distinctive_entity_prefixes
    for stem in _distinctive_entity_prefixes(val)[1:]:
        if stem in ctx_plain:
            if not all_distinct_vals or sum(1 for dv in all_distinct_vals if dv.startswith(stem)) <= 1:
                return True
    return False


def _competing_key_columns(
    headers: list[str],
    clean_rows: list[list[str]],
    combined_context: str,
    question: str = '',
) -> dict[int, set[str]]:
    """Return {col_idx: mentioned_norm_values} for competing entity/item/period key columns regardless of column index."""
    ctx_plain = _norm_plain(combined_context)
    q_plain = _norm_plain(question)
    asks_total = bool(re.search(r'合计|总计|小计|汇总|合起来|合一块|加起来|加一块|一共|总共', combined_context))
    mentioned: dict[int, set[str]] = {}
    for c_idx, hdr in enumerate(headers):
        col_vals = [_norm_plain(r[c_idx]) for r in clean_rows if c_idx < len(r) and _norm_plain(r[c_idx])]
        non_summary = [v for v in col_vals if not re.search(r'(?:合计|总计|小计|汇总)$', v)]
        if not non_summary:
            continue
        if all(_PURE_NUM_VAL.fullmatch(v) for v in non_summary):
            continue
        distinct_vals = set(non_summary)
        if len(distinct_vals) < 2:
            continue
        is_named_key_col = (
            c_idx == 0
            or (bool(_KEY_OR_PERIOD_HDR.search(hdr)) and (not _VALUE_ATTR_HDR.search(hdr) or re.search(r'工位|单位', hdr)))
        )
        if is_named_key_col:
            hits = {v for v in distinct_vals if _key_val_in_context(v, ctx_plain, distinct_vals)}
        elif q_plain and not _NON_KEY_STATUS_OR_QTY_HDR.search(hdr):
            # Domain-neutral key discovery: any non-numeric, non-status column whose distinct value is named in the question
            non_status_vals = {
                v for v in distinct_vals
                if len(v) >= 2 and not re.match(r'^(?:已|未|无|有|是|否|不|待|可|需|应|免)', v)
            }
            hits = {v for v in non_status_vals if _key_val_in_context(v, q_plain, non_status_vals)}
        else:
            hits = set()
        if hits:
            if asks_total:
                hits.update(v for v in col_vals if re.search(r'(?:合计|总计|小计|汇总)$', v))
            mentioned[c_idx] = hits
    return mentioned


def locate_markdown_table_spans(question: str, answer: str, source: dict, store) -> dict:
    """Return display_spans for uniquely supported, role-verified Markdown table rows."""
    if store is None or source.get('source_type') != 'note' or source.get('structured_rows'):
        return {}
    sid = source.get('source_id')
    if not isinstance(sid, int):
        return {}
    try:
        note = store.get_note(sid)
        body = note.content
        if note.id != sid or not isinstance(body, str):
            return {}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {}
    if any(k in source and source[k] != getattr(note, k, None) for k in ('parent_note_id', 'tab_name')):
        return {}

    revision = hashlib.sha256(body.encode('utf-8')).hexdigest()
    verified_ranges = _verified_member_ranges(source, note, body, revision)
    if not verified_ranges:
        return {}

    tables = [
        t for t in parse_markdown_tables(body)
        if any(
            any(lo <= r['char_start'] and r['char_end_exclusive'] <= hi for lo, hi in verified_ranges)
            for r in t['rows']
        )
    ]
    if not tables:
        return {}

    claims = _extract_table_claims(answer, source.get('index'))
    if not claims:
        return {}
    combined_claims = '；'.join(claims)
    combined_context = (question or '') + '；' + combined_claims

    matched_spans = []
    has_non_table_prose = any(body[lo:hi].strip() for lo, hi in non_table_prose_ranges(body, 0, len(body)))

    q_codes = {m.casefold() for m in re.findall(r'[A-Za-z]{1,8}[-_]\d+', str(question or ''))}
    ans_states_absent = bool(re.search(r'未提及|未记载|没有|不存在|查不到|无[^\n。]{0,12}记录|无法核实|无法确认', str(answer or '')))
    for table in tables:
        headers = table['headers']
        rows = table['rows']
        if q_codes and ans_states_absent and not any(qc in r['quote'].casefold() for r in rows for qc in q_codes):
            continue
        clean_all = [[_strip_formula_suffix(c) for c in r['cells']] for r in rows]
        all_pks = {_norm_plain(r[0]) for r in clean_all if r and len(_norm_plain(r[0])) >= 2}
        competing_keys = _competing_key_columns(headers, clean_all, combined_context, question=question)
        col_counts = [
            {_norm_plain(r['cells'][col_idx]): sum(1 for other in rows if _norm_plain(other['cells'][col_idx]) == _norm_plain(r['cells'][col_idx]))
             for r in rows}
            for col_idx in range(len(headers))
        ]
        table_matched = []
        for row in rows:
            if not any(lo <= row['char_start'] and row['char_end_exclusive'] <= hi for lo, hi in verified_ranges):
                continue
            cells = row['cells']
            if any(
                _norm_plain(_strip_formula_suffix(cells[c_idx]))
                and _norm_plain(_strip_formula_suffix(cells[c_idx])) not in allowed_set
                for c_idx, allowed_set in competing_keys.items()
            ):
                continue
            if _has_role_swap(headers, cells, combined_claims, other_pks=all_pks):
                if cells and _cell_supported_in_text(headers[0], cells[0], combined_context):
                    return {}
                continue
            in_claim = [
                col_idx for col_idx, (h, v) in enumerate(zip(headers, cells))
                if _cell_supported_in_text(h, v, combined_claims)
            ]
            in_context = [
                col_idx for col_idx, (h, v) in enumerate(zip(headers, cells))
                if _cell_supported_in_text(h, v, combined_context)
            ]
            pk_norm = _norm_plain(_strip_formula_suffix(cells[0])) if cells else ''
            pk_is_numeric = bool(_PURE_NUM_VAL.fullmatch(pk_norm)) and not bool(_ID_PK_HDR.search(headers[0] if headers else ''))
            unique_pk_in_claim = (
                0 in in_claim and len(pk_norm) >= 2
                and not pk_is_numeric
                and col_counts[0].get(pk_norm, 0) == 1
                and not re.search(r'(?:合计|总计|小计|汇总)$', pk_norm)
            )
            if not in_claim or (len(set(in_context)) < 2 and not unique_pk_in_claim):
                continue
            distinguishing_in_claim = any(
                col_counts[c][_norm_plain(cells[c])] < len(rows)
                for c in in_claim
            )
            matching_peers = [
                other for other in rows
                if all(_norm_plain(other['cells'][c]) == _norm_plain(cells[c]) for c in in_context)
            ]
            if len(matching_peers) == 1 and (distinguishing_in_claim or len(in_claim) >= 2 or unique_pk_in_claim):
                table_matched.append(row)

        if table_matched and (len(table_matched) < len(rows) or has_non_table_prose):
            for r in table_matched:
                matched_spans.append({
                    'field': 'content',
                    'source_id': note.id,
                    'parent_note_id': note.parent_note_id,
                    'tab_name': note.tab_name,
                    'char_start': r['char_start'],
                    'char_end_exclusive': r['char_end_exclusive'],
                    'quote': r['quote'],
                    'source_revision': revision,
                })
            # When a matched row carries a signed or zero-point numeric value, also locate its verified table-front sign/zero legend sentences
            if has_non_table_prose and any(
                re.fullmatch(r'[+\-−]?\d+(?:\.\d+)?', c.strip())
                for r in table_matched for c in r['cells']
            ):
                from .ledger_semantics import parse_column_sign_conventions
                col_convs = parse_column_sign_conventions(body, headers)
                legend_quotes = {info['sentence'] for info in col_convs.values() if info.get('sentence')}
                has_zero_cell = any(c.strip() == '0' for r in table_matched for c in r['cells'])
                for p_lo, p_hi in non_table_prose_ranges(body, 0, len(body)):
                    sub = body[p_lo:p_hi]
                    for lq in legend_quotes:
                        at = sub.find(lq)
                        if at < 0:
                            continue
                        # Expand to full sentence boundaries in sub so semicolon-joined single-sentence legends highlight cleanly
                        sent_lo = sub.rfind('。', 0, at)
                        sent_lo = max(sub.rfind('\n', 0, at), sent_lo)
                        s_a = p_lo + (0 if sent_lo < 0 else sent_lo + 1)
                        while s_a < p_lo + at and body[s_a].isspace():
                            s_a += 1
                        s_b = p_lo + at + len(lq)
                        while s_b < p_hi and body[s_b] not in '。！？!?\n':
                            s_b += 1
                        while s_b < p_hi and body[s_b] in '。！？!?':
                            s_b += 1
                        if any(v_lo <= s_a and s_b <= v_hi for v_lo, v_hi in verified_ranges) and body.count(body[s_a:s_b]) == 1:
                            matched_spans.append({
                                'field': 'content',
                                'source_id': note.id,
                                'parent_note_id': note.parent_note_id,
                                'tab_name': note.tab_name,
                                'char_start': s_a,
                                'char_end_exclusive': s_b,
                                'quote': body[s_a:s_b],
                                'source_revision': revision,
                            })
                    if has_zero_cell and re.search(r'0|零|无偏', str(answer or '')):
                        for zm in re.finditer(r'[^。！？!?\n]*(?:0|零)[^。！？!?\n]{0,14}(?:表示|代表|指|为)[^。！？!?\n]{0,10}(?:无偏|零偏|未偏)[^。！？!?\n]*[。！？!?]?', sub):
                            zt = zm.group().strip()
                            if not zt:
                                continue
                            z_a = p_lo + zm.start() + len(zm.group()) - len(zm.group().lstrip())
                            z_b = z_a + len(zt)
                            if any(v_lo <= z_a and z_b <= v_hi for v_lo, v_hi in verified_ranges) and body.count(body[z_a:z_b]) == 1:
                                matched_spans.append({
                                    'field': 'content',
                                    'source_id': note.id,
                                    'parent_note_id': note.parent_note_id,
                                    'tab_name': note.tab_name,
                                    'char_start': z_a,
                                    'char_end_exclusive': z_b,
                                    'quote': body[z_a:z_b],
                                    'source_revision': revision,
                                })

    if not matched_spans:
        return {}
    dedup = {(s['char_start'], s['char_end_exclusive']): s for s in matched_spans}
    matched_spans = [dedup[k] for k in sorted(dedup)]
    return {
        'display_spans': matched_spans,
        'display_evidence': '\n'.join(s['quote'] for s in matched_spans),
        'display_evidence_count': len(matched_spans),
        'display_evidence_kind': 'verified_table_row_focus',
        'display_partial_focus': False,
        'display_alignment_semantics': 'header_role_verified_table_row',
    }


def parse_document_kv_tables(body: str) -> list[dict]:
    """Parse DocumentExtractor XLSX/DOCX table chunks (`表头：H1 | H2\\nH1：V1；H2：V2`)."""
    lines = []
    pos = 0
    for raw in str(body or '').splitlines(keepends=True):
        line = raw.rstrip('\r\n')
        lines.append((pos, pos + len(line), line))
        pos += len(raw)

    tables = []
    i = 0
    n = len(lines)
    while i < n:
        h_start, h_end, line = lines[i]
        if not line.startswith('表头：'):
            i += 1
            continue
        headers = [h.strip() for h in line[len('表头：'):].split('|') if h.strip()]
        i += 1
        if len(headers) < 2:
            continue
        header_set = set(headers)
        header_pat = '|'.join(re.escape(h) for h in sorted(headers, key=len, reverse=True))
        seg_split_re = re.compile(rf'；(?=\s*(?:{header_pat})\s*：)')
        rows = []
        while i < n:
            r_start, r_end, r_line = lines[i]
            if not r_line.strip() or r_line.startswith('表头：') or r_line.startswith('工作表：'):
                break
            pairs = {}
            for seg in seg_split_re.split(r_line):
                if '：' not in seg:
                    continue
                k, val = seg.split('：', 1)
                k = k.strip()
                if k in header_set:
                    pairs[k] = val.strip()
            if not pairs:
                break
            cells = [pairs.get(h, '') for h in headers]
            rows.append({
                'char_start': r_start,
                'char_end_exclusive': r_end,
                'quote': body[r_start:r_end],
                'cells': cells,
                'record': list(zip(headers, cells)),
            })
            i += 1
        if rows:
            tables.append({
                'char_start': h_start,
                'char_end_exclusive': rows[-1]['char_end_exclusive'],
                'header_span': (h_start, h_end),
                'headers': headers,
                'rows': rows,
            })
    return tables


def locate_document_table_spans(question: str, answer: str, source: dict, store) -> dict:
    """Return verified row-level document_text spans for imported XLSX/DOCX table chunks."""
    if store is None or source.get('source_type') != 'document' or source.get('chunk_id') is None:
        return {}
    sid = source.get('source_id')
    try:
        chunk = store.get_document_chunk(int(source['chunk_id']))
        if chunk.document_id != sid:
            return {}
    except (KeyError, TypeError, ValueError):
        return {}
    body = chunk.text
    tables = parse_document_kv_tables(body)
    if not tables:
        return {}

    claims = _extract_table_claims(answer, source.get('index'))
    if not claims:
        return {}
    combined_claims = '；'.join(claims)
    combined_context = (question or '') + '；' + combined_claims
    revision = hashlib.sha256(body.encode('utf-8')).hexdigest()

    matched_spans = []
    q_codes = {m.casefold() for m in re.findall(r'[A-Za-z]{1,8}[-_]\d+', str(question or ''))}
    ans_states_absent = bool(re.search(r'未提及|未记载|没有|不存在|查不到|无[^\n。]{0,12}记录|无法核实|无法确认', str(answer or '')))
    for table in tables:
        headers = table['headers']
        rows = table['rows']
        if q_codes and ans_states_absent and not any(qc in r['quote'].casefold() for r in rows for qc in q_codes):
            continue
        clean_all = [[_strip_formula_suffix(c) for c in r['cells']] for r in rows]
        all_pks = {_norm_plain(r[0]) for r in clean_all if r and len(_norm_plain(r[0])) >= 2}
        competing_keys = _competing_key_columns(headers, clean_all, combined_context, question=question)
        col_counts = [
            {_norm_plain(_strip_formula_suffix(r['cells'][c_idx])): sum(
                1 for other in rows
                if _norm_plain(_strip_formula_suffix(other['cells'][c_idx])) == _norm_plain(_strip_formula_suffix(r['cells'][c_idx]))
            ) for r in rows}
            for c_idx in range(len(headers))
        ]
        table_matched = []
        for row in rows:
            clean_cells = [_strip_formula_suffix(c) for c in row['cells']]
            if any(
                _norm_plain(clean_cells[c_idx])
                and _norm_plain(clean_cells[c_idx]) not in allowed_set
                for c_idx, allowed_set in competing_keys.items()
            ):
                continue
            if _has_role_swap(headers, clean_cells, combined_claims, other_pks=all_pks):
                if clean_cells and _cell_supported_in_text(headers[0], clean_cells[0], combined_context):
                    return {}
                continue
            in_claim = [
                col_idx for col_idx, (h, v) in enumerate(zip(headers, clean_cells))
                if _cell_supported_in_text(h, v, combined_claims)
            ]
            in_context = [
                col_idx for col_idx, (h, v) in enumerate(zip(headers, clean_cells))
                if _cell_supported_in_text(h, v, combined_context)
            ]
            pk_norm = _norm_plain(clean_cells[0]) if clean_cells else ''
            pk_is_numeric = bool(_PURE_NUM_VAL.fullmatch(pk_norm)) and not bool(_ID_PK_HDR.search(headers[0] if headers else ''))
            unique_pk_in_claim = (
                0 in in_claim and len(pk_norm) >= 2
                and not pk_is_numeric
                and col_counts[0].get(pk_norm, 0) == 1
                and not re.search(r'(?:合计|总计|小计|汇总)$', pk_norm)
            )
            if not in_claim or (len(set(in_context)) < 2 and not unique_pk_in_claim):
                continue
            distinguishing_in_claim = any(
                col_counts[c][_norm_plain(clean_cells[c])] < len(rows)
                for c in in_claim
            )
            matching_peers = [
                other for other in rows
                if all(_norm_plain(_strip_formula_suffix(other['cells'][c])) == _norm_plain(clean_cells[c]) for c in in_context)
            ]
            if len(matching_peers) == 1 and (distinguishing_in_claim or len(in_claim) >= 2 or unique_pk_in_claim):
                table_matched.append(row)

        if (
            not table_matched
            and 2 <= len(headers) <= 4
            and re.search(r'条款|规则|口径|说明|规定|标准|维度|指标|要求', ' '.join(headers))
            and any(len(c) >= 20 for r_cells in clean_all for c in r_cells)
        ):
            _RULE_STOP = {
                '请问', '怎么', '如何', '什么', '哪些', '应该', '应当', '必须', '需要', '可以',
                '资料', '原文', '说明', '规则', '条款', '标准', '情况', '部门', '季度', '计算',
            }
            def _rule_bigrams(txt: str) -> set[str]:
                c = ''.join(re.findall(r'[\u4e00-\u9fff]+', str(txt or '')))
                return {c[k:k + 2] for k in range(max(0, len(c) - 1)) if c[k:k + 2] not in _RULE_STOP}

            from .citation_display import _has_rule_polarity_conflict, _missing_conditional_consequent
            ctx_bgs = _rule_bigrams(combined_context)
            claim_bgs = _rule_bigrams(combined_claims)
            _within_re = re.compile(r'(?:未|不)超(?:过|额|限|标|出)?|以内|之内|剩余(?:可用)?|余下|差额为')
            _exceed_re = re.compile(r'(?<![未不])(?:仍|已)?超(?:过|额|限|标|出)')
            ans_within_only = bool(_within_re.search(combined_claims)) and not bool(_exceed_re.search(combined_claims))
            ans_exceed_only = bool(_exceed_re.search(combined_claims)) and not bool(_within_re.search(combined_claims))
            scored_rule_rows = []
            for row in rows:
                rq = row['quote']
                if _has_rule_polarity_conflict(combined_claims, rq, candidates=rows):
                    continue
                if _missing_conditional_consequent(combined_claims, rq):
                    continue
                if ans_within_only and _exceed_re.search(rq) and not _within_re.search(rq):
                    continue
                if ans_exceed_only and _within_re.search(rq) and not _exceed_re.search(rq):
                    continue
                r_bgs = _rule_bigrams(rq)
                key_bgs = _rule_bigrams(row['cells'][0]) if row['cells'] else set()
                ov_claim = len(claim_bgs & r_bgs)
                ov_ctx = len(ctx_bgs & r_bgs)
                key_bonus = 3 if len(ctx_bgs & key_bgs) >= 2 else 0
                score = ov_claim * 2 + ov_ctx + key_bonus
                if ov_claim >= 2 and ov_ctx >= 4:
                    scored_rule_rows.append((score, row))
            if scored_rule_rows:
                scored_rule_rows.sort(key=lambda x: -x[0])
                if len(scored_rule_rows) == 1 or scored_rule_rows[0][0] >= scored_rule_rows[1][0] + 2:
                    table_matched.append(scored_rule_rows[0][1])

        for r in table_matched:
            matched_spans.append({
                'field': 'document_text',
                'document_id': chunk.document_id,
                'chunk_id': chunk.id,
                'char_start': r['char_start'],
                'char_end_exclusive': r['char_end_exclusive'],
                'quote': r['quote'],
                'source_revision': revision,
            })

    if not matched_spans:
        return {}
    matched_spans.sort(key=lambda s: s['char_start'])
    return {
        'display_spans': matched_spans,
        'display_document_spans': matched_spans,
        'display_evidence': '\n'.join(s['quote'] for s in matched_spans),
        'display_evidence_count': len(matched_spans),
        'display_evidence_kind': 'verified_document_table_row_focus',
        'display_partial_focus': False,
        'display_alignment_semantics': 'header_role_verified_table_row',
    }
