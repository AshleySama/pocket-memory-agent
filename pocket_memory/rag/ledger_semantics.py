# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Domain-neutral semantics for cross-source quota ledgers and column-scoped sign legends.

Models three distinct column accounting relationships bound to (entity, period, unit, table_role):
1. ``gross_includes_exempt``: primary total column includes an exempt sub-item -> ``used = gross - exempt``
2. ``already_net``: primary column already excluded the sub-item -> ``used = net`` (do not subtract again)
3. ``off_ledger``: separate/off-ledger column or companion table -> neither added to nor subtracted from quota or used
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

from .markdown_table_spans import (
    _norm_plain,
    _strip_formula_suffix,
    parse_document_kv_tables,
    parse_markdown_tables,
)

_CN_DIGITS = {
    '零': 0, '〇': 0, '一': 1, '二': 2, '两': 2, '三': 3, '四': 4,
    '五': 5, '六': 6, '七': 7, '八': 8, '九': 9,
}
_CN_SMALL_UNITS = {'十': 10, '百': 100, '千': 1000}
_CN_BIG_UNITS = {'万': 10000, '亿': 100000000}
_CN_NUM_SEQ = r'[零〇一二两三四五六七八九十百千万亿]+'
_UNIT_PAT = (
    r'(?:%RH|兆秒|毫秒|音分|赫兹|毫西|分巴|分贝|小时|机时|学时|课时|时数|钟头|分钟|分|秒|次|人份|份|片|件|单|'
    r'天|日|格|册|本|张|贴|券|票|支|管|盘|株|箱|盒|台|套|批|组|架|艘|个|只|辆|间|处|座|条|笔|款|枚|发|笼|罐|牛|℃|度|米|吨|升|包|瓶|袋|点|级)'
)
_FEE_QUERY_RE = re.compile(
    r'(?:多少|几)\s*(?:元|万元|块|块钱|钱)|'
    r'(?:超额款|超额费|补钱|报金额|折成钱|折合几元|算钱|金额能定吗|能算出钱|算出钱|是不是零|是否为零)|'
    r'(?:费用|服务费|维护费|电费|补贴|经费|罚款|罚金|违约金|发票|补交|补发|扣款|缴费|收费|金额|款项)[^。？?\n]{0,14}'
    r'(?:多少|几|怎么算|咋算|应开|应交|得扣|得赔|得缴|得补|能报|算得出|能定吗|可定吗)|'
    r'(?:得扣|得赔|得缴|得补发|要扣|要交|需缴|交几块|付几块|报几块|不用补|补\d+元)[^。？?\n]{0,12}(?:多少|几|钱|金额|行吗|对吗|吧)?'
)
_NO_RATE_CLAUSE_RE = re.compile(
    r'(?:单价|费率|超额价|收费标准|结算标准|计费标准)[^。；;\n]{0,14}(?:尚未公布|暂未公布|暂未核定|尚未核定|未公布|未核定|待核定|待批复|尚待批复|待定|未定|另行通知)'
)
_UNSPECIFIED_BASIS_RE = re.compile(
    r'(?:没有|未|尚未|未曾)(?:说明|注明|载明|写明|明确|记载)[^。！？!?\n]{0,28}是否(?:列入|计入|算入|算进|记入|包含|含在|已扣|扣除)'
)
_ALREADY_NET_RE = re.compile(
    r'(?:已(?:经)?(?:扣除|剔除|扣减|刨除|扣完|减完|不含|不包括|净扣|减除))[^。！？!?\n]{0,36}'
    r'(?:直接(?:采用|按|用|取|作为|拿)?净|作为净额|按净额|以净(?:数|额|量|值)|净额|净数|实数|(?:不(?:应|再|得|能|可|用|必|另|重复)|无(?:须|需)|毋庸|切勿|严禁|禁止)(?:再(?:次)?|二次|重复)?(?:扣|减|剔|刨|核减))'
    r'|(?:都|均)?(?:是|系|为)(?:已(?:经)?|事先)?(?:扣除|剔除|扣减|刨除|扣完|减完)[^。！？!?\n]{1,18}?(?:后)?的(?:净额|净数|净量|净值|实数)'
    r'|(?:先|事先)(?:扣除|剔除|扣减|刨除|扣完|减完)[^。！？!?\n]{1,18}?(?:再|后才|才)?把(?:净数|净额|实数)填(?:到|入|进)'
    r'|直接(?:拿|用|以|按)[^\n，,。；;]{1,10}(?:比|对照)(?:定额|额度|配额|限额|限领)'
    r'|(?:直接(?:采用|按|计入|取|作为)|作为|按|以)净(?:额|数|量|值)(?:直接)?(?:结算|计入|核算)?'
    r'|(?:不能|不得|不应|不再|无须|无需|毋庸|切勿|严禁)(?:再(?:次)?|二次|重复)(?:扣|减|剔除|核减|扣除|扣减)'
)
_OFF_LEDGER_RE = re.compile(
    r'独立登记|独立账外|另表|单独登记|既未进入|未进入|不进入|保持在账外|全程账外|一律账外|均属账外|属账外|账外备查|仅作账外|仅供账外|账外|'
    r'不并入|不加进也不扣减|不并入也不冲抵|不计作[^。；;\n]{0,8}用量|不折入[^。；;\n]{0,8}实耗|不能用于抵扣|不得拿来冲抵|既不加也不减|不增减|不加不减'
)
_EXEMPT_RE = re.compile(
    r'不消耗[^\n。；]*额度|不占[^\n。；]*(?:额度|配额|定额)|内含免计|含免计|已经包含免计|已包含免计|包含免计|'
    r'(?:已被|已经被|已)?(?:包含在|记入|算进|算入|列入|计入)[^\n。；]{1,16}(?:内|里|中)?|'
    r'连同[^\n。；]{1,16}一并(?:统计|计入|算入)|'
    r'(?:由|从|自)[^\n。；]{1,12}(?:中)?(?:剔出|剔减|扣除|扣掉|扣去|减去|剔除)|(?:剔出|剔减|扣除|扣掉|扣去|减去|剔除)[^\n。；]{0,12}一次'
)
_ID_CODE_CLAUSE_RE = re.compile(
    r'(?:编码|编号|代码|代号|[位格架柜仓库箱房座工槽道台窑棚室栏]号|仓格|库格|库位|货位|序号)[^。！？!?\n]{0,24}'
    r'(?:只用于定位|仅用于定位|仅作定位|用于定位|用于找[\u4e00-\u9fff]|泊位寻址|寻址|不是[\u4e00-\u9fff]{0,6}数|不代表[\u4e00-\u9fff]{0,6}数|不计入|不参与(?:任何)?(?:额度|计数)|不算[\u4e00-\u9fff]{0,6}数)'
)
_UNIVERSAL_SUBJ_RE = re.compile(
    r'^(?:每(?:个|一|辆|台|间|处|座|名|条|支|组|班|艘)|各|所有|全部|任何|统一|一律|两(?:种|类|项)|本中心|本院|本队|本站|本段|本公司|本规程|本办法|本细则)'
)
_IDENTIFIER_COL_RE = re.compile(
    r'(?:编号|序号|代码|代号|编码|单号|批号|页码|库格|储位|仓位|货位|库位|[位格架柜仓库箱房座工槽道台窑棚室栏]号)$'
)
_CUSTODY_MARKER_RE = re.compile(
    r'寄存|寄[\u4e00-\u9fff]|托管|备查|代存|代看|代管|代转|另表|账外|暂存|外借备查'
)
_RETAIL_DISTRACTOR_RE = re.compile(
    r'工本费|押金|耗材|兑换|入场|门票|售价|零售|内购价|采购价|领用费'
)
_PERIOD_HDR_RE = re.compile(r'月份|月度|账期|期间|季度|日期')
_ITEM_HDR_RE = re.compile(r'票种|券种|品目|品类|类别|券别|票类|标类|单类|签种|单种|项目|品种|名目')
_ENTITY_HDR_RE = re.compile(
    r'车队|分队|班组|工班|窑班|护段|标段|工段|区段|工位|席位|岗位|点位|中队|小队|团队|'
    r'委托|归属|所属|领用方|领料|使用方|客户|门店|分馆|分店|场馆|展馆|船组|病区|诊室|产线|'
    r'馆|方|班|组|队|室|站|台|段|所|处|车间|部门|主体|单位|对象'
)
_EXEMPT_HDR_RE = re.compile(r'免计|豁免|免扣|免算|减免')


def parse_cn_number(token: str) -> float | None:
    """Parse an Arabic or Chinese numeral string into a number."""
    s = str(token or '').strip().replace(',', '')
    if not s:
        return None
    if re.fullmatch(r'[+\-−]?\d+(?:\.\d+)?', s):
        return float(s.replace('−', '-'))
    if not re.fullmatch(_CN_NUM_SEQ, s):
        return None
    if all(ch in _CN_DIGITS for ch in s):
        val = 0
        for ch in s:
            val = val * 10 + _CN_DIGITS[ch]
        return float(val)
    total = 0
    section = 0
    current = 0
    for ch in s:
        if ch in _CN_DIGITS:
            current = _CN_DIGITS[ch]
        elif ch in _CN_SMALL_UNITS:
            unit = _CN_SMALL_UNITS[ch]
            section += (current if current else (1 if unit == 10 and section == 0 else 0)) * unit
            current = 0
        elif ch in _CN_BIG_UNITS:
            big = _CN_BIG_UNITS[ch]
            base = (section + current) or 1
            total += base * big
            section = 0
            current = 0
    return float(total + section + current)


def normalize_numerals_in_text(text: str) -> str:
    """Convert Chinese number words attached to units/thresholds into Arabic numerals for matching."""
    def _repl(m: re.Match) -> str:
        raw_num = m.group(1)
        suffix = m.group(2)
        if raw_num == '零' and suffix.strip() == '点':
            return m.group(0)
        val = parse_cn_number(raw_num)
        if val is None:
            return m.group(0)
        as_str = str(int(val)) if float(val).is_integer() else str(val)
        return as_str + suffix

    return re.sub(
        rf'({_CN_NUM_SEQ})((?:\s*{_UNIT_PAT}|倍|成|折|%(?!月)))',
        _repl,
        str(text or ''),
    )


def units_compatible(u1: str, u2: str) -> bool:
    a, b = str(u1 or '').strip(), str(u2 or '').strip()
    if not a or not b or a == b or a in b or b in a:
        return True
    groups = (
        {'小时', '机时', '学时', '课时', '时数', '钟头', '时'},
        {'次', '次数', '余次'},
        {'天', '日', '天数'},
        {'分', '分钟'},
        {'册', '本', '册数'},
        {'格', '格数'},
        {'单', '单数'},
        {'份', '人份', '份数'},
        {'张', '票', '票数', '券', '券数', '贴', '贴数'},
    )
    return any(a in g and b in g for g in groups)


def _strip_hdr_unit(col_name: str) -> str:
    return re.sub(r'[（(][^）)]*[）)]', '', str(col_name or '')).strip()


def _col_stem(col_name: str) -> str:
    s = _norm_plain(_strip_hdr_unit(col_name))
    s = re.sub(r'^(?:其中|内含|另表|账外|独立|当月|本月|本账期|实际|正式|主列|登记)', '', s)
    s = re.sub(r'(?:兆秒|毫秒|小时|机时|学时|课时|时数|次数|天数|单数|人份|份数|票数|券数|贴数|枚数|张数|数量|数|量|额|值|单|票|券|贴|枚|签)$', '', s)
    return s


def _is_identifier_col(col_name: str) -> bool:
    c = _norm_plain(_strip_hdr_unit(col_name))
    return bool(_IDENTIFIER_COL_RE.search(c))


_ORG_ENTITY_END_RE = re.compile(
    r'(?:车队|分队|班组|工班|窑班|护段|标段|工段|区段|工位|席位|岗位|点位|中队|小队|团队|支队|大队|车间|部门|中心|[班组队室站台号车船库间柜段所处科厂场])$'
)
_ITEM_NOUN_END_RE = re.compile(r'(?:票|券|贴|单|签|卡|证|联|函|表|册|件|箱|盒|袋)$')


def _split_subject_and_item(cand: str) -> tuple[str | None, str]:
    """Split '<entity>的<item>' or '<entity>' or bare '<item>' into (entity_or_None, item_noun)."""
    s = _norm_plain(cand)
    s = re.sub(r'(?:每(?:月|周|季|年|期|账期|班|日|天|度)|月度|年度|当期|月)$', '', s)
    if not s or len(s) < 2 or _UNIVERSAL_SUBJ_RE.search(s):
        return None, ''
    if '的' in s:
        left, right = s.split('的', 1)
        left = left.strip()
        right = re.sub(r'(?:每(?:月|周|季|年|期)|月)$', '', right).strip()
        if len(left) >= 2 and not _UNIVERSAL_SUBJ_RE.search(left):
            if right and 2 <= len(right) <= 8 and not re.match(r'^(?:主列|账面|登记|定额|额度|配额|上限|限额)', right):
                return left, right
            return left, ''
    if _ITEM_NOUN_END_RE.search(s) and not _ORG_ENTITY_END_RE.search(s) and len(s) <= 6:
        return None, s
    return s, ''


def _extract_clause_subject_and_item(clause: str) -> tuple[str | None, str]:
    c = clause.strip()
    m_only = re.search(r'(?:本条|本款|本项)?(?:仅适用于|只适用于|仅限|只限)([\u4e00-\u9fffA-Za-z0-9]{2,16})', c)
    if m_only:
        return _split_subject_and_item(m_only.group(1))
    m_head = re.match(
        r'^([\u4e00-\u9fffA-Za-z0-9]{2,18}?)'
        r'(?:每(?:月|周|季|年|期|账期|班|日|天|度)|月(?:定额|额度|配额|限额|可用|准用|限领|核给)|月度|年度|当期|主列|账面|登记|总|在册|定额|额度|配额|上限|限额)',
        c,
    )
    if m_head:
        raw_cand = m_head.group(1).rstrip('的')
        if (
            len(raw_cand) >= 2
            and not re.search(r'免计|包含|已被|被|在|从|自|已扣|扣除|剔除|扣掉|扣完|刨除|核减|结算|月结|月终|月底|另表|账外|现有|记录|填表|登记人', raw_cand)
        ):
            return _split_subject_and_item(m_head.group(1))
    return None, ''


def _extract_clause_subject_entity(clause: str) -> str | None:
    ent, _ = _extract_clause_subject_and_item(clause)
    return ent


def _extract_item_noun_from_quota_clause(quota_clause: str, unit: str) -> str:
    """Extract specific voucher/ledger item noun before or after `<quota><unit>` if present."""
    _, pre_item = _extract_clause_subject_and_item(quota_clause)
    if pre_item:
        return pre_item
    m = re.search(
        rf'\d+(?:\.\d+)?\s*{re.escape(unit)}([\u4e00-\u9fff]{{2,6}}?)(?:[，,。；;、\s]|$)',
        normalize_numerals_in_text(quota_clause or ''),
    )
    if not m:
        return ''
    cand = m.group(1).strip()
    if re.match(r'^(?:主列|账面|定额|额度|配额|上限|限额|正式|常规|月度|已经|已扣|已含|含免)', cand):
        return ''
    return cand


def extract_quota_rules(text: str) -> list[dict[str, Any]]:
    """Extract all (entity, item_noun)-scoped or universal quota rules from a section/chunk, preserving order-invariance."""
    raw = str(text or '').strip()
    if not raw:
        return []
    q_patterns = [
        re.compile(
            rf'(?:每(?:个|一|辆|台|间|处|座|名|条|支|组|班|艘)?[\u4e00-\u9fff]{{0,6}})*'
            rf'(?:每(?:月|周|季|年|期|账期|班|日|天|度)|月度|年度|每账期|当期|月)?[\u4e00-\u9fff]{{0,6}}?'
            rf'(?:能动用|可动用|可用|准用|限用|限领|核给|核定|配给|享有|给定|定额[为是]?|额度[为是]?|上限[为是]?|限额[为是]?|配额[为是]?)\s*'
            rf'(\d+(?:\.\d+)?)\s*({_UNIT_PAT})'
        ),
        re.compile(
            rf'(\d+(?:\.\d+)?)\s*({_UNIT_PAT})\s*(?:正式|常规|月度|年度|每期|账期)?[\u4e00-\u9fff]{{0,6}}(?:额度|定额|上限|限额|配额)'
        ),
    ]

    sent_records: list[dict[str, Any]] = []
    for block_idx, block_str in enumerate(re.split(r'\n\s*\n', raw)):
        running_entity: str | None = None
        for line_idx, para in enumerate(re.split(r'\n+', block_str.strip())):
            para_s = para.strip()
            if not para_s:
                continue
            p_idx = block_idx * 1000 + line_idx
            p_restrict = None
            m_pr = re.match(r'^(?:本条|本款|本段)(?:仅适用于|只适用于|仅限|只限)([\u4e00-\u9fffA-Za-z0-9]{2,14})', para_s)
            if m_pr and not _UNIVERSAL_SUBJ_RE.search(m_pr.group(1)):
                p_restrict, _ = _split_subject_and_item(m_pr.group(1))
            for m_s in re.finditer(r'[^。！？!?\n]+[。！？!?]?', para_s):
                st = m_s.group().strip()
                if not st:
                    continue
                explicit_subj, _ = _extract_clause_subject_and_item(st)
                explicit_subj = explicit_subj or p_restrict
                is_shared_clause = bool(
                    _OFF_LEDGER_RE.search(st)
                    or _NO_RATE_CLAUSE_RE.search(st)
                    or _ID_CODE_CLAUSE_RE.search(st)
                    or _RETAIL_DISTRACTOR_RE.search(st)
                    or re.search(r'各(?:班|组|台|室|队|车队|分队)|所有|全部|统一|按(?:券种|票种|品目|类别)', st)
                )
                if explicit_subj:
                    running_entity = explicit_subj
                    subj = explicit_subj
                elif is_shared_clause:
                    running_entity = None
                    subj = None
                else:
                    subj = running_entity
                sent_records.append({
                    'para': p_idx,
                    'block': block_idx,
                    'text': st,
                    'norm': normalize_numerals_in_text(st),
                    'entity': subj,
                    'explicit_entity': explicit_subj,
                })

    quota_anchors: list[dict[str, Any]] = []
    for idx_sr, sr in enumerate(sent_records):
        sub_clauses = [sc.strip() for sc in re.split(r'[，,；;、]+', sr['text']) if sc.strip()]
        running_sub_entity = sr['entity']
        matched_subs: list[tuple[str, str | None, str, float, str]] = []
        for sc in sub_clauses:
            sc_norm = normalize_numerals_in_text(sc)
            qm = None
            for pat in q_patterns:
                qm = pat.search(sc_norm)
                if qm:
                    break
            if not qm:
                continue
            sc_ent, sc_item = _extract_clause_subject_and_item(sc)
            if sc_ent:
                running_sub_entity = sc_ent
            q_val = float(qm.group(1))
            unit_s = qm.group(2)
            item_n = sc_item or _extract_item_noun_from_quota_clause(sc, unit_s)
            matched_subs.append((sc, sc_ent or running_sub_entity, item_n, q_val, unit_s))
        if matched_subs:
            for sc, ent_v, item_n, q_val, unit_s in matched_subs:
                quota_anchors.append({
                    'sr_idx': idx_sr,
                    'para': sr['para'],
                    'block': sr['block'],
                    'quota': int(q_val) if q_val.is_integer() else q_val,
                    'unit': unit_s,
                    'item_noun': item_n,
                    'target_entity': ent_v,
                    'quota_clause': sc if len(matched_subs) > 1 else sr['text'],
                    'full_sentence': sr['text'],
                })
            continue
        qm = None
        for pat in q_patterns:
            qm = pat.search(sr['norm'])
            if qm:
                break
        if qm:
            q_val = float(qm.group(1))
            unit_s = qm.group(2)
            quota_anchors.append({
                'sr_idx': idx_sr,
                'para': sr['para'],
                'block': sr['block'],
                'quota': int(q_val) if q_val.is_integer() else q_val,
                'unit': unit_s,
                'item_noun': _extract_item_noun_from_quota_clause(sr['text'], unit_s),
                'target_entity': sr['entity'],
                'quota_clause': sr['text'],
                'full_sentence': sr['text'],
            })

    if not quota_anchors:
        return []

    known_entities = {qa['target_entity'] for qa in quota_anchors if qa['target_entity']}
    for sr in sent_records:
        if sr['explicit_entity'] is None and known_entities:
            hits = [ent for ent in known_entities if ent in _norm_plain(sr['text'])]
            if len(hits) == 1:
                sr['entity'] = hits[0]

    rules_out: list[dict[str, Any]] = []
    multi_anchor = len({qa['target_entity'] for qa in quota_anchors}) > 1
    for qa in quota_anchors:
        t_ent = qa['target_entity']
        already_net_clauses: list[str] = []
        exempt_clauses: list[str] = []
        unspecified_clauses: list[str] = []
        off_ledger_clauses: list[str] = []
        overage_clauses: list[str] = []
        no_rate_clauses: list[str] = []
        rate_clauses: list[str] = []
        id_code_clauses: list[str] = []

        for idx_sr, sr in enumerate(sent_records):
            s_ent = sr['entity']
            if t_ent is not None and s_ent is not None and s_ent != t_ent:
                continue
            if t_ent is None and s_ent is not None and multi_anchor:
                continue
            st = sr['text']
            entity_scoped_match = (
                (t_ent is None and s_ent is None)
                or (t_ent is not None and s_ent == t_ent)
                or (not multi_anchor and s_ent is None)
            )
            prev_st = sent_records[idx_sr - 1]['text'] if idx_sr > 0 and sent_records[idx_sr - 1]['block'] == sr['block'] else ''
            prev_ent = sent_records[idx_sr - 1]['entity'] if idx_sr > 0 and sent_records[idx_sr - 1]['block'] == sr['block'] else None
            window = (prev_st + ' ' + st).strip() if (prev_st and prev_ent == t_ent) else st

            if _ID_CODE_CLAUSE_RE.search(st):
                id_code_clauses.append(st)
            if _NO_RATE_CLAUSE_RE.search(st) and (s_ent in (None, t_ent)):
                no_rate_clauses.append(st)
            if re.search(r'超额[^。；;\n]{0,16}(?:元|万元)|(?:单价|费率|超额价)[^。；;\n]{0,12}(?:元|万元)', st) and (s_ent in (None, t_ent)):
                rate_clauses.append(st)
            if re.search(r'超过(?:额度|配额|定额)|超额[^。；;\n]{0,12}(?:按零|逐张|登记|另列)', st) and (s_ent in (None, t_ent)):
                overage_clauses.append(st)
            if _OFF_LEDGER_RE.search(st):
                off_ledger_clauses.append(st)
                continue
            if entity_scoped_match and _UNSPECIFIED_BASIS_RE.search(st):
                unspecified_clauses.append(st)
                continue
            if entity_scoped_match and (_ALREADY_NET_RE.search(st) or _ALREADY_NET_RE.search(window)):
                already_net_clauses.append(st)
                continue
            if entity_scoped_match and _EXEMPT_RE.search(st):
                exempt_clauses.append(st)

        if unspecified_clauses and not already_net_clauses and not exempt_clauses:
            scoped_raw = '\n'.join(
                [qa['full_sentence'], *unspecified_clauses, *off_ledger_clauses, *id_code_clauses]
            )
            rules_out.append({
                'quota': qa['quota'],
                'unit': qa['unit'],
                'item_noun': qa['item_noun'],
                'target_entity': t_ent,
                'competing_entities': sorted(known_entities - ({t_ent} if t_ent else set())),
                'basis_unspecified': True,
                'quota_clauses': [qa['quota_clause']],
                'unspecified_clauses': list(dict.fromkeys(unspecified_clauses)),
                'already_net_clauses': [],
                'exempt_clauses': [],
                'off_ledger_clauses': list(dict.fromkeys(off_ledger_clauses)),
                'overage_clauses': list(dict.fromkeys(overage_clauses)),
                'no_rate_clauses': list(dict.fromkeys(no_rate_clauses)),
                'rate_clauses': list(dict.fromkeys(rate_clauses)),
                'id_code_clauses': list(dict.fromkeys(id_code_clauses)),
                'raw_text': scoped_raw,
            })
            continue

        if not (already_net_clauses or exempt_clauses or off_ledger_clauses):
            continue

        scoped_raw = '\n'.join(
            [qa['full_sentence'], *already_net_clauses, *exempt_clauses, *off_ledger_clauses, *overage_clauses, *no_rate_clauses, *rate_clauses, *id_code_clauses]
        )
        rules_out.append({
            'quota': qa['quota'],
            'unit': qa['unit'],
            'item_noun': qa['item_noun'],
            'target_entity': t_ent,
            'competing_entities': sorted(known_entities - ({t_ent} if t_ent else set())),
            'basis_unspecified': False,
            'quota_clauses': [qa['quota_clause']],
            'unspecified_clauses': [],
            'already_net_clauses': list(dict.fromkeys(already_net_clauses)),
            'exempt_clauses': list(dict.fromkeys(exempt_clauses)),
            'off_ledger_clauses': list(dict.fromkeys(off_ledger_clauses)),
            'overage_clauses': list(dict.fromkeys(overage_clauses)),
            'no_rate_clauses': list(dict.fromkeys(no_rate_clauses)),
            'rate_clauses': list(dict.fromkeys(rate_clauses)),
            'id_code_clauses': list(dict.fromkeys(id_code_clauses)),
            'raw_text': scoped_raw,
        })
    return rules_out


def extract_quota_rule(text: str) -> dict[str, Any] | None:
    """Return a single unambiguous quota rule when only one deterministic rule exists."""
    rules = [r for r in extract_quota_rules(text) if not r.get('basis_unspecified')]
    if len(rules) == 1 and rules[0].get('target_entity') is None:
        return rules[0]
    return rules[0] if len(rules) == 1 else None


def _identify_table_key_roles(
    cols: list[str],
    clean_cells: list[str],
    candidate_indices: list[int] | None = None,
) -> dict[str, int | None]:
    """Identify entity_idx, period_idx, and item_idx regardless of column order."""
    idxs = list(candidate_indices) if candidate_indices is not None else list(range(len(cols)))
    period_idx: int | None = None
    item_idx: int | None = None
    entity_idx: int | None = None

    for i in idxs:
        h = _norm_plain(_strip_hdr_unit(cols[i]))
        v = _norm_plain(clean_cells[i]) if i < len(clean_cells) else ''
        if period_idx is None and (
            _PERIOD_HDR_RE.search(h)
            or bool(re.fullmatch(r'(?:\d{1,2}|[一二三四五六七八九十]{1,2})月(?:份)?|第[一二三四1-4]季度', v))
        ):
            period_idx = i
            continue
        if item_idx is None and _ITEM_HDR_RE.search(h):
            item_idx = i
            continue

    remaining = [i for i in idxs if i not in (period_idx, item_idx)]
    for i in remaining:
        h = _norm_plain(_strip_hdr_unit(cols[i]))
        if _ENTITY_HDR_RE.search(h):
            entity_idx = i
            break
    if entity_idx is None:
        for i in remaining:
            v = _norm_plain(clean_cells[i]) if i < len(clean_cells) else ''
            if _ORG_ENTITY_END_RE.search(v):
                entity_idx = i
                break
    if entity_idx is None and remaining:
        entity_idx = remaining[0]
    if item_idx is None:
        leftover = [i for i in remaining if i != entity_idx]
        for i in leftover:
            v = _norm_plain(clean_cells[i]) if i < len(clean_cells) else ''
            if _ITEM_NOUN_END_RE.search(v) and not re.fullmatch(r'\d+(?:\.\d+)?', v):
                item_idx = i
                break

    return {'entity_idx': entity_idx, 'period_idx': period_idx, 'item_idx': item_idx}


def classify_ledger_columns(
    cols: list[str],
    cells: list[str],
    rule: dict[str, Any],
    *,
    table_sheet: str = '',
    allow_unspecified: bool = False,
) -> dict[str, Any] | None:
    """Bind a table row's numeric columns against a single entity- & item-compatible quota rule."""
    if len(cols) < 2 or len(cols) != len(cells):
        return None
    if rule.get('basis_unspecified') and not allow_unspecified:
        return None
    # A dedicated off-ledger/custody/backup sheet (or any sheet explicitly named in off_ledger_clauses) is NEVER a primary quota ledger!
    if table_sheet:
        if _CUSTODY_MARKER_RE.search(table_sheet) and not re.search(r'主账|月账|总账|正式', table_sheet):
            return None
        for off_cl in rule.get('off_ledger_clauses') or ():
            for quoted_name in re.findall(r'[《「“]([^》」”]{2,14})[》」”]', off_cl):
                if _norm_plain(quoted_name) in _norm_plain(table_sheet):
                    return None

    clean_cells = [_strip_formula_suffix(c) for c in cells]
    num_cols: list[tuple[int, str, float]] = []
    id_col_indices: set[int] = set()
    for idx, (col, val) in enumerate(zip(cols, clean_cells)):
        if _is_identifier_col(col):
            id_col_indices.add(idx)
            continue
        if re.fullmatch(r'\d+(?:\.\d+)?', val):
            num_cols.append((idx, col, float(val)))
    if not num_cols:
        return None

    already_net_blob = '；'.join(rule.get('already_net_clauses') or ())
    exempt_blob = '；'.join(rule.get('exempt_clauses') or ())
    off_blob = '；'.join(rule.get('off_ledger_clauses') or ())
    scoped_raw = str(rule.get('raw_text') or '')
    is_unspec = bool(rule.get('basis_unspecified'))

    off_indices: list[int] = []
    exempt_indices: list[int] = []
    net_sub_indices: list[int] = []

    off_subjects = '；'.join(
        re.split(r'独立登记|单独登记|既未进入|未进入|不进入|全程账外|一律账外|均属账外|属账外|保持在账外|只作账外|一律只作账外', cl, maxsplit=1)[0]
        for cl in (rule.get('off_ledger_clauses') or ())
    )

    for idx, col, _val in num_cols:
        stem = _col_stem(col)
        col_plain = _norm_plain(_strip_hdr_unit(col))
        is_exempt_hdr = bool(_EXEMPT_HDR_RE.search(col_plain))
        is_explicit_primary = (not col.startswith(('其中', '内含', '免计'))) and (not is_exempt_hdr) and bool(
            (stem and len(stem) >= 2 and (
                re.search(rf'{re.escape(stem)}[\u4e00-\u9fff]{{0,4}}(?:里|中|内)?(?:已合入|已包含|已包括|已经包含|(?<!被)包含(?!在)|内含|含免计|(?:已(?:经)?|是|系|都|均)(?:已)?(?:扣除|剔除|扣减|扣完|不含))', scoped_raw)
                or re.search(rf'(?:由|从|自){re.escape(stem)}[\u4e00-\u9fff]{{0,4}}(?:中)?(?:剔出|扣除|扣掉|扣去|减去)', scoped_raw)
                or re.search(rf'(?:已被|已经被)?(?:包含在|记入|算入|列入){re.escape(stem)}', scoped_raw)
                or re.search(rf'填(?:到|入|进){re.escape(stem)}|拿{re.escape(stem)}比定额', scoped_raw)
                or re.search(rf'(?:未进入|不进入|不并入){re.escape(stem)}', scoped_raw)
            ))
            or re.match(r'^主列', col_plain)
        )
        if is_explicit_primary:
            continue
        # 1. Off-ledger / custody column check (never allow a custody column to act as primary usage!)
        if _CUSTODY_MARKER_RE.search(col_plain) or (
            off_blob and (
                col.startswith(('另表', '账外'))
                or (stem and len(stem) >= 2 and stem in _norm_plain(off_subjects))
            )
        ):
            off_indices.append(idx)
            continue
        if is_unspec and (is_exempt_hdr or col.startswith(('其中', '内含', '免计'))):
            exempt_indices.append(idx)
            continue
        # 2. Already-net sub-column check (do NOT subtract again!)
        if already_net_blob:
            if is_exempt_hdr:
                net_sub_indices.append(idx)
                continue
            if stem and len(stem) >= 2:
                ded_m = re.search(
                    r'(?:已(?:经)?|先|事先|(?:是|系|为)(?:已(?:经)?)?)(?:扣除|剔除|扣减|刨除|扣完|减完|不含|不包括|净扣|减除)([^，,。；;\n]{1,18})',
                    already_net_blob,
                )
                ded_target = _norm_plain(ded_m.group(1)) if ded_m else ''
                before_ded = re.split(r'(?:已(?:经)?|先|事先|(?:是|系|为)(?:已(?:经)?)?)(?:扣除|剔除|扣减|刨除|扣完|减完|不含|不包括|净扣|减除)', already_net_blob, maxsplit=1)[0]
                after_ded = already_net_blob[len(before_ded):]
                sub_tokens = [stem] + [stem[k:k + 2] for k in range(len(stem) - 1) if stem[k:k + 2] not in ('统计', '记录', '明细')]
                if (ded_target and any(st in ded_target for st in sub_tokens)) or any(
                    st in _norm_plain(after_ded) and st not in _norm_plain(before_ded) for st in sub_tokens
                ):
                    net_sub_indices.append(idx)
                    continue
        # 3. Gross-includes-exempt sub-column check (only when rule has exempt_clauses and is NOT already_net)
        if exempt_blob and not already_net_blob:
            if (is_exempt_hdr or col.startswith(('其中', '内含', '免计'))) and (
                not stem or stem in _norm_plain(exempt_blob) or any(ch in exempt_blob for ch in stem) or is_exempt_hdr
            ):
                exempt_indices.append(idx)
                continue
            if stem and len(stem) >= 2 and stem in _norm_plain(exempt_blob):
                if not re.match(r'^(?:总|在册|账面|主列|登记|累计|全期|当月|本月)', col_plain):
                    exempt_indices.append(idx)
                    continue

    primary_candidates = [
        (idx, col, val) for idx, col, val in num_cols
        if idx not in off_indices and idx not in exempt_indices and idx not in net_sub_indices
    ]
    if len(primary_candidates) != 1:
        return None
    p_idx, p_col, p_val = primary_candidates[0]
    if _CUSTODY_MARKER_RE.search(_norm_plain(p_col)):
        return None

    # When already_net_blob explicitly names a primary column,
    # reject an unrelated single-number table that has neither that primary column nor the deducted sub-column!
    if already_net_blob and not net_sub_indices:
        net_plain = _norm_plain(already_net_blob)
        if rule.get('target_entity'):
            net_plain = net_plain.replace(rule['target_entity'], '')
        p_stem = _col_stem(p_col)
        p_plain = _norm_plain(_strip_hdr_unit(p_col))
        before_ded = _norm_plain(re.split(r'(?:已(?:经)?|(?:是|系)(?:已(?:经)?)?)(?:扣除|剔除|扣减|刨除|不含|不包括|净扣|减除)', already_net_blob, maxsplit=1)[0])
        if rule.get('target_entity'):
            before_ded = before_ded.replace(rule['target_entity'], '')
        mentions_explicit_col = bool(
            (before_ded and len(before_ded) >= 2 and not re.search(r'登记人|填表人|经办人|两种|两类|各', before_ded))
            or '主列' in net_plain
        )
        if mentions_explicit_col:
            if not (
                p_plain in net_plain
                or (p_stem and len(p_stem) >= 2 and p_stem in net_plain)
                or ('主列' in net_plain and '主列' in p_plain)
            ):
                return None

    col_unit_m = re.search(rf'[（(]\s*({_UNIT_PAT})\s*[）)]|({_UNIT_PAT})(?:数|量|额)?$', p_col)
    col_unit = (col_unit_m.group(1) or col_unit_m.group(2)) if col_unit_m else ''
    if col_unit and not units_compatible(col_unit, rule['unit']):
        return None

    def _fmt(n: float) -> int | float:
        return int(n) if float(n).is_integer() else round(n, 4)

    key_indices = [
        i for i in range(len(cols))
        if i not in (p_idx, *off_indices, *exempt_indices, *net_sub_indices, *id_col_indices)
    ]
    roles = _identify_table_key_roles(cols, clean_cells, key_indices)
    entity_idx = roles['entity_idx']
    period_idx = roles['period_idx']
    item_idx = roles['item_idx']

    if entity_idx is not None and rule.get('target_entity'):
        row_ent = _norm_plain(clean_cells[entity_idx])
        if row_ent != rule['target_entity']:
            return None
    rule_item = _norm_plain(rule.get('item_noun') or '')
    row_item_raw = clean_cells[item_idx].strip() if item_idx is not None and item_idx < len(clean_cells) else ''
    row_item_norm = _norm_plain(row_item_raw)
    if item_idx is not None and rule_item and row_item_norm and row_item_norm != rule_item:
        return None

    quota = float(rule['quota'])
    exempt_sum = sum(float(clean_cells[i]) for i in exempt_indices)

    if is_unspec:
        if not exempt_indices or exempt_sum > p_val:
            return None
        used_gross = p_val - exempt_sum
        used_net = p_val
        return {
            'mode': 'basis_unspecified',
            'quota': _fmt(quota),
            'unit': rule['unit'],
            'primary_col': p_col,
            'primary_idx': p_idx,
            'primary_val': _fmt(p_val),
            'exempt_items': [(cols[i], _fmt(float(clean_cells[i]))) for i in exempt_indices],
            'net_ignored_items': [],
            'off_ledger_items': [(cols[i], _fmt(float(clean_cells[i]))) for i in off_indices],
            'id_code_items': [(cols[i], clean_cells[i].strip()) for i in sorted(id_col_indices) if clean_cells[i].strip()],
            'if_gross': {
                'used': _fmt(used_gross),
                'remaining': _fmt(max(0.0, quota - used_gross)),
                'overage': _fmt(max(0.0, used_gross - quota)),
            },
            'if_net': {
                'used': _fmt(used_net),
                'remaining': _fmt(max(0.0, quota - used_net)),
                'overage': _fmt(max(0.0, used_net - quota)),
            },
            'key_indices': key_indices,
            'entity_idx': entity_idx,
            'period_idx': period_idx,
            'item_idx': item_idx,
            'row_item': row_item_raw,
            'row_item_norm': row_item_norm or rule_item,
            'cells': clean_cells,
            'cols': cols,
            'bound_rule': rule,
        }

    if exempt_indices and not already_net_blob:
        if exempt_sum > p_val:
            return None
        mode = 'gross_includes_exempt'
        used = p_val - exempt_sum
    elif already_net_blob:
        mode = 'already_net'
        used = p_val
    elif off_indices:
        mode = 'off_ledger_only'
        used = p_val
    else:
        return None

    remaining = max(0.0, quota - used)
    overage = max(0.0, used - quota)

    return {
        'mode': mode,
        'quota': _fmt(quota),
        'unit': rule['unit'],
        'primary_col': p_col,
        'primary_idx': p_idx,
        'primary_val': _fmt(p_val),
        'exempt_items': [(cols[i], _fmt(float(clean_cells[i]))) for i in exempt_indices],
        'net_ignored_items': [(cols[i], _fmt(float(clean_cells[i]))) for i in net_sub_indices],
        'off_ledger_items': [(cols[i], _fmt(float(clean_cells[i]))) for i in off_indices],
        'id_code_items': [(cols[i], clean_cells[i].strip()) for i in sorted(id_col_indices) if clean_cells[i].strip()],
        'used': _fmt(used),
        'remaining': _fmt(remaining),
        'overage': _fmt(overage),
        'key_indices': key_indices,
        'entity_idx': entity_idx,
        'period_idx': period_idx,
        'item_idx': item_idx,
        'row_item': row_item_raw,
        'row_item_norm': row_item_norm or rule_item,
        'cells': clean_cells,
        'cols': cols,
        'bound_rule': rule,
    }


def _period_aliases(val: str) -> set[str]:
    v = _norm_plain(val).removesuffix('份')
    if not v:
        return set()
    out = {v, v + '份'}
    cn_months = ['一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月']
    if v in cn_months:
        idx = cn_months.index(v) + 1
        out.update({f'{idx}月', f'{idx}月份'})
    m_num = re.fullmatch(r'(\d{1,2})月', v)
    if m_num and 1 <= int(m_num.group(1)) <= 12:
        cn_m = cn_months[int(m_num.group(1)) - 1]
        out.update({cn_m, cn_m + '份'})
    return out


def _split_atomic_price_clauses(ev_text: str) -> list[tuple[str, str]]:
    """Yield (full_context_clause, span_clause) pairs splitting multi-item semicolon/comma/enumeration rate lists."""
    out: list[tuple[str, str]] = []
    price_or_pend_re = re.compile(r'\d+(?:\.\d+)?\s*(?:万元|元)|待核定|未核定|尚未核定|未公布|暂未公布|待定')
    joined_ev = re.sub(r'([：:；;，,、])\s*\n+\s*', r'\1', str(ev_text or ''))
    for m_s in re.finditer(r'[^。！？!?\n]+[。！？!?]?', joined_ev):
        st = m_s.group().strip()
        if not st:
            continue
        header = ''
        body = st
        m_col = re.match(r'^([^：:]{2,22})[：:]\s*(.+)$', st)
        if m_col and re.search(r'超额|单价|费率|收费|结算', m_col.group(1)):
            header = m_col.group(1).strip()
            body = m_col.group(2).strip()
        semi_parts = [sp.strip() for sp in re.split(r'[；;]+', body) if sp.strip()]
        for sp in semi_parts:
            comma_raw = [cp.strip() for cp in re.split(r'[，,、]+', sp) if cp.strip()]
            merged_commas: list[str] = []
            for cp in comma_raw:
                if merged_commas and (not price_or_pend_re.search(cp) or not price_or_pend_re.search(merged_commas[-1])):
                    merged_commas[-1] = merged_commas[-1] + '，' + cp
                else:
                    merged_commas.append(cp)
            if len(merged_commas) == 1 and not header and len(semi_parts) == 1:
                out.append((st, st))
            else:
                for atom in merged_commas:
                    atom_clean = atom.rstrip('。；;，,、 ')
                    ctx = f'{header}：{atom_clean}' if header else atom_clean
                    out.append((ctx, atom_clean))
    return out


_GENERIC_STEM_STOP = {
    '第一', '第二', '第三', '第四', '本月', '当月', '上月', '下月', '全年', '本年',
    '一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月',
    '合计', '总计', '小计', '汇总', '平均', '备注', '说明', '主列', '在册', '账面',
}


def _distinctive_entity_prefixes(pk_val: str) -> list[str]:
    """Return [full_entity, org_stripped_stem, structural_proper_prefixes] for unambiguous stem matching."""
    v = _norm_plain(pk_val)
    if len(v) < 2:
        return []
    out = [v]
    s1 = re.sub(
        r'(?:工位|席位|岗位|点位|台位|窗口|车队|分队|班组|工班|窑班|护段|标段|工段|区段|中队|小队|支队|大队|车间|部门|中心|[班组台队室站库间柜匣袋样车船号段所处科厂场])$',
        '',
        v,
    )
    if len(s1) >= 2 and s1 not in _GENERIC_STEM_STOP and s1 not in out:
        out.append(s1)
    # Structural proper-noun prefixes for compound <proper_name><role_modifier> stems (uniqueness verified against all_known_entities!)
    if re.fullmatch(r'[\u4e00-\u9fff]+', s1):
        if len(s1) >= 5 and s1[:3] not in _GENERIC_STEM_STOP and s1[:3] not in out:
            out.append(s1[:3])
        if len(s1) >= 4 and s1[:2] not in _GENERIC_STEM_STOP and s1[:2] not in out:
            out.append(s1[:2])
    return out


def _entity_mentioned_in_query(pk_val: str, q_plain: str, all_known_entities: set[str]) -> tuple[bool, int]:
    """Match full entity name or unique abbreviated stem before an organizational role/classifier."""
    cands = _distinctive_entity_prefixes(pk_val)
    if not cands:
        return False, -1
    if cands[0] in q_plain:
        return True, q_plain.find(cands[0])
    for stem in cands[1:]:
        if stem in q_plain:
            same_stem = [e for e in all_known_entities if e.startswith(stem)]
            if len(same_stem) <= 1:
                return True, q_plain.find(stem)
    return False, -1


def _atomic_clause_item_head(span_cl: str, entity_plain: str = '') -> str:
    """Extract the leading item/voucher/form noun of an atomic price or pending-rate subclause."""
    s = _norm_plain(span_cl)
    s = re.sub(r'^(?:其中|另外|此外|至于|关于|对于)', '', s)
    if entity_plain and s.startswith(entity_plain):
        s = s[len(entity_plain):].lstrip('的')
    s = re.sub(r'^(?:超额|超出|超用)(?:的)?', '', s)
    m = re.match(
        r'^([\u4e00-\u9fffA-Za-z0-9]{2,10}?)(?:的)?(?:超额|超出|超用|每|按|\d|单价|费率|收费|结算|待核定|未核定|尚未核定|未公布|暂未公布|待定)',
        s,
    )
    if not m:
        return ''
    head = m.group(1)
    if _UNIVERSAL_SUBJ_RE.search(head) or head in ('超额', '超出', '本项', '该项', '此类', '各类', '统一', '目前', '现行'):
        return ''
    return head


def _find_applicable_overage_fee_rate(
    sources: list[dict[str, Any]],
    entity: str,
    unit: str,
    primary_col: str,
    rule: dict[str, Any],
    known_entities: set[str] | None = None,
) -> dict[str, Any] | None:
    """Return structured applicable overage fee rate ONLY when explicitly scoped to this entity & quota item's overage."""
    item_noun = _norm_plain(rule.get('item_noun') or '')
    ent_plain = _norm_plain(entity)
    pcol_plain = _norm_plain(primary_col)
    other_entities = {
        _norm_plain(e)
        for e in (known_entities or set()) | set(rule.get('competing_entities') or ())
        if _norm_plain(e) and _norm_plain(e) != ent_plain
    }
    # Check if an explicit no-rate clause applies to this entity and item (ignoring clauses scoped to another entity or different item)
    for nr_cl in rule.get('no_rate_clauses') or ():
        for nr_ctx, nr_span in _split_atomic_price_clauses(nr_cl):
            if not _NO_RATE_CLAUSE_RE.search(nr_ctx):
                continue
            nr_plain = _norm_plain(nr_ctx)
            nr_span_plain = _norm_plain(nr_span)
            if any(oe in nr_plain for oe in other_entities) and ent_plain not in nr_plain:
                continue
            nr_head = _atomic_clause_item_head(nr_span, ent_plain)
            nr_items = [
                v for v in re.findall(r'[\u4e00-\u9fff]{2,5}(?:券|贴|票|单|签|卡|册|件)', nr_span_plain)
                if not v.endswith(('超额票', '免计票', '超额券', '免计券', '超额单', '免计单'))
            ]
            if item_noun:
                if nr_head and nr_head != item_noun and item_noun not in nr_span_plain:
                    continue
                if nr_items and item_noun not in nr_span_plain:
                    continue
            if not item_noun or item_noun in nr_span_plain or '均待' in nr_plain or '统一' in nr_plain or (not nr_head and not nr_items):
                return None

    rate_patterns = (
        re.compile(rf'(\d+(?:\.\d+)?)\s*(万元|元)\s*[/／每]\s*({_UNIT_PAT})'),
        re.compile(rf'(?:每|按)\s*({_UNIT_PAT})[^。；;，,、\n]{{0,14}}?(\d+(?:\.\d+)?)\s*(万元|元)'),
        re.compile(rf'(?:单价|费率|超额价|收费标准|结算单价)\s*[为是：:]\s*(\d+(?:\.\d+)?)\s*(万元|元)(?:\s*[/／每]\s*({_UNIT_PAT}))?'),
    )

    for s in sources:
        ev = str(s.get('evidence', ''))
        for ctx_cl, span_cl in _split_atomic_price_clauses(ev):
            if not ctx_cl or _NO_RATE_CLAUSE_RE.search(ctx_cl):
                continue
            cl_plain = _norm_plain(ctx_cl)
            span_plain = _norm_plain(span_cl)
            # 1. Must explicitly govern overage/excess quota settlement (rejects retail/consumable/replacement/deposit prices)
            if not re.search(r'超额|超出|超用|超标|超限', ctx_cl):
                continue
            if _RETAIL_DISTRACTOR_RE.search(ctx_cl):
                continue
            # 2. Reject if scoped to another entity!
            if any(oe in cl_plain for oe in other_entities) and ent_plain not in cl_plain:
                continue
            lead_before_over = cl_plain.split('超额', 1)[0] if '超额' in cl_plain else ''
            if lead_before_over and ent_plain not in lead_before_over:
                lead_clean = re.sub(
                    rf'(?:的|每月|月度|当期|各类|本项|每\s*(?:{_UNIT_PAT})|按品目|按票种|按类别|按标类)$',
                    '',
                    lead_before_over,
                ).strip()
                if (
                    len(lead_clean) >= 2
                    and not _UNIVERSAL_SUBJ_RE.search(lead_clean)
                    and lead_clean != item_noun
                    and (not item_noun or item_noun not in lead_clean)
                    and lead_clean not in pcol_plain
                ):
                    continue
            # 3. If rule specifies a concrete item noun, reject any atomic rate whose item head or item noun is a different item!
            if item_noun:
                atom_head = _atomic_clause_item_head(span_cl, ent_plain)
                if atom_head and atom_head != item_noun and item_noun not in span_plain:
                    continue
                other_items = [
                    v for v in re.findall(r'[\u4e00-\u9fff]{2,5}(?:券|贴|票|单|签|卡|册|件)', span_plain)
                    if v != item_noun and not v.endswith(('超额票', '免计票', '超额券', '免计券', '超额单', '免计单'))
                ]
                if other_items and item_noun not in span_plain:
                    continue

            price_val: float | None = None
            money_unit = '元'
            rate_unit = ''
            for p_idx, rpat in enumerate(rate_patterns):
                mr = rpat.search(span_cl) or rpat.search(ctx_cl)
                if not mr:
                    continue
                if p_idx == 0:
                    price_val, money_unit, rate_unit = float(mr.group(1)), mr.group(2), mr.group(3)
                elif p_idx == 1:
                    rate_unit, price_val, money_unit = mr.group(1), float(mr.group(2)), mr.group(3)
                else:
                    price_val, money_unit, rate_unit = float(mr.group(1)), mr.group(2), (mr.group(3) or '')
                break
            if price_val is None:
                continue
            if rate_unit and not units_compatible(rate_unit, unit):
                continue
            fmt_rate = int(price_val) if price_val.is_integer() else round(price_val, 4)
            return {
                'rate': fmt_rate,
                'money_unit': money_unit,
                'rate_unit': rate_unit or unit,
                'clause': span_cl,
                'source_index': s.get('index'),
            }
    return None


def _has_applicable_overage_fee_rate(
    sources: list[dict[str, Any]],
    entity: str,
    unit: str,
    primary_col: str,
    rule: dict[str, Any],
    known_entities: set[str] | None = None,
) -> bool:
    return _find_applicable_overage_fee_rate(sources, entity, unit, primary_col, rule, known_entities) is not None


def _collect_cross_chunk_companion_clauses(question: str, sources: list[dict[str, Any]]) -> dict[str, list[tuple[int | None, str]]]:
    """Collect shared off-ledger, identifier-code, missing-rate, and distractor-rate clauses across companion rule chunks."""
    q_plain = _norm_plain(question or '')
    off_list: list[tuple[int | None, str]] = []
    id_code_list: list[tuple[int | None, str]] = []
    no_rate_list: list[tuple[int | None, str]] = []
    distractor_rate_list: list[tuple[int | None, str]] = []
    q_price_nums = set(re.findall(r'(\d+(?:\.\d+)?)\s*(?:元|万元)', str(question or '')))

    for s in sources:
        ev = str(s.get('evidence', ''))
        if '表头：' in ev or '|' in ev:
            continue
        s_idx = s.get('index')
        chunk_has_no_rate = bool(_NO_RATE_CLAUSE_RE.search(ev))
        for m_s in re.finditer(r'[^。！？!?\n]+[。！？!?]?', ev):
            st = m_s.group().strip()
            if not st:
                continue
            if _OFF_LEDGER_RE.search(st):
                off_list.append((s_idx, st))
            if _ID_CODE_CLAUSE_RE.search(st):
                id_code_list.append((s_idx, st))
            for ctx_sub, span_sub in _split_atomic_price_clauses(st):
                if _NO_RATE_CLAUSE_RE.search(ctx_sub):
                    idx_pos = st.find(span_sub)
                    sub_nr = span_sub
                    if idx_pos >= 0:
                        end_pos = idx_pos + len(span_sub)
                        if end_pos < len(st) and st[end_pos] in '；;。':
                            sub_nr = st[idx_pos:end_pos + 1]
                    no_rate_list.append((s_idx, sub_nr))
                elif re.search(r'\d+(?:\.\d+)?\s*(?:元|万元)', ctx_sub):
                    st_plain = _norm_plain(span_sub)
                    st_nums = set(re.findall(r'(\d+(?:\.\d+)?)\s*(?:元|万元)', span_sub))
                    shared_item = any(
                        tok in q_plain
                        for tok in re.findall(r'[\u4e00-\u9fff]{2,5}', st_plain)
                        if tok not in ('每张', '每米', '每支', '每件', '每单', '单价', '费率', '超额', '结算')
                    )
                    if chunk_has_no_rate or (q_price_nums & st_nums) or shared_item or _RETAIL_DISTRACTOR_RE.search(ctx_sub):
                        idx_pos = st.find(span_sub)
                        sub_dr = span_sub
                        if idx_pos >= 0:
                            end_pos = idx_pos + len(span_sub)
                            if end_pos < len(st) and st[end_pos] in '；;。':
                                sub_dr = st[idx_pos:end_pos + 1]
                        distractor_rate_list.append((s_idx, sub_dr))
    return {
        'off': off_list,
        'id_code': id_code_list,
        'no_rate': no_rate_list,
        'distractor_rate': distractor_rate_list,
    }


def _collect_known_table_entities(sources: list[dict[str, Any]]) -> set[str]:
    out: set[str] = set()
    for src in sources:
        ev_pre = str(src.get('evidence', ''))
        for pr in extract_quota_rules(ev_pre):
            if pr.get('target_entity'):
                out.add(pr['target_entity'])
        for tbl_pre in parse_markdown_tables(ev_pre) + parse_document_kv_tables(ev_pre):
            hdrs_pre = tbl_pre['headers']
            for r_pre in tbl_pre['rows']:
                cells_pre = [_strip_formula_suffix(c) for c in r_pre['cells']]
                if not cells_pre or len(cells_pre) != len(hdrs_pre):
                    continue
                if any(re.search(r'合计|总计|小计|汇总', c) for c in cells_pre[:2]):
                    continue
                roles_pre = _identify_table_key_roles(hdrs_pre, cells_pre)
                e_idx = roles_pre['entity_idx']
                if e_idx is not None and e_idx < len(cells_pre):
                    ev_norm = _norm_plain(cells_pre[e_idx])
                    if len(ev_norm) >= 2 and not re.search(r'合计|总计|小计|汇总', ev_norm):
                        out.add(ev_norm)
    return out


def bind_cross_source_ledgers(question: str, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bind one or more explicitly queried (entity, item) pairs to their unique primary ledger rows, rules, off-ledger rows, and fee rates."""
    q_plain = _norm_plain(question or '')
    if not q_plain:
        return []
    if re.match(r'^\s*(?:请问|帮我(?:查下|算下|看看))?\s*(?:它|其|这个|那个|这辆|那辆|这台|那台|这艘|那艘|这箱|那箱)', str(question or '')) and len(q_plain) <= 12:
        return []

    rules: list[tuple[dict[str, Any], dict[str, Any]]] = []
    tables_per_source: list[tuple[dict[str, Any], dict[str, Any]]] = []
    fee_asked = bool(_FEE_QUERY_RE.search(str(question or '')))
    companion_clauses = _collect_cross_chunk_companion_clauses(question, sources)
    all_prelim_entities = _collect_known_table_entities(sources)

    for src in sources:
        ev = str(src.get('evidence', ''))
        for parsed_rule in extract_quota_rules(ev):
            if parsed_rule.get('basis_unspecified'):
                continue
            rule_copy = dict(parsed_rule)
            rule_copy['off_ledger_clauses'] = list(rule_copy['off_ledger_clauses'])
            rule_copy['id_code_clauses'] = list(rule_copy.get('id_code_clauses') or [])
            rule_copy['no_rate_clauses'] = list(rule_copy['no_rate_clauses'])
            rule_copy['companion_clause_sources'] = {}
            for c_idx, c_txt in companion_clauses['off']:
                if c_txt not in rule_copy['off_ledger_clauses']:
                    rule_copy['off_ledger_clauses'].append(c_txt)
                if isinstance(c_idx, int):
                    rule_copy['companion_clause_sources'].setdefault(c_idx, []).append(c_txt)
            for c_idx, c_txt in companion_clauses['id_code']:
                if c_txt not in rule_copy['id_code_clauses']:
                    rule_copy['id_code_clauses'].append(c_txt)
                if isinstance(c_idx, int):
                    rule_copy['companion_clause_sources'].setdefault(c_idx, []).append(c_txt)
            item_noun = _norm_plain(rule_copy.get('item_noun') or '')
            t_ent_norm = _norm_plain(rule_copy.get('target_entity') or '')
            other_rule_ents = {e for e in all_prelim_entities if e and e != t_ent_norm}
            for c_idx, c_txt in companion_clauses['no_rate']:
                c_plain = _norm_plain(c_txt)
                if t_ent_norm and any(oe in c_plain for oe in other_rule_ents) and t_ent_norm not in c_plain:
                    continue
                c_head = _atomic_clause_item_head(c_txt, t_ent_norm)
                c_items = re.findall(r'[\u4e00-\u9fff]{2,5}(?:券|贴|票|单|签|卡|册|件)', c_plain)
                if item_noun:
                    if c_head and c_head != item_noun and item_noun not in c_plain:
                        continue
                    if c_items and item_noun not in c_plain:
                        continue
                if not item_noun or item_noun in c_plain or '均待' in c_plain or (not c_head and not c_items):
                    if c_txt not in rule_copy['no_rate_clauses']:
                        rule_copy['no_rate_clauses'].append(c_txt)
                    if isinstance(c_idx, int):
                        rule_copy['companion_clause_sources'].setdefault(c_idx, []).append(c_txt)
            if fee_asked:
                for c_idx, c_txt in companion_clauses['distractor_rate']:
                    c_plain = _norm_plain(c_txt)
                    c_head = _atomic_clause_item_head(c_txt, t_ent_norm)
                    # Skip any valid overage rate (either our own item's valid rate or a sibling quota item's valid rate),
                    # keeping ONLY retail/consumable/deposit/replacement distractors!
                    if not _RETAIL_DISTRACTOR_RE.search(c_txt):
                        if item_noun and (item_noun in c_plain or (c_head and c_head != item_noun)):
                            continue
                    if isinstance(c_idx, int):
                        rule_copy['companion_clause_sources'].setdefault(c_idx, []).append(c_txt)
            rules.append((src, rule_copy))
        for tbl in parse_markdown_tables(ev) + parse_document_kv_tables(ev):
            tables_per_source.append((src, tbl))

    if not rules or not tables_per_source:
        return []

    all_known_entities = set(all_prelim_entities)
    known_rule_items = {_norm_plain(r_obj.get('item_noun') or '') for _, r_obj in rules if r_obj.get('item_noun')}
    asks_off_explicit = bool(
        re.search(r'备查|托管|寄存|寄[\u4e00-\u9fff]|暂存|代存|代看|代管|代转|另表|账外|怎么结|咋结|核准|分开讲', str(question or ''))
    )

    matches: list[dict[str, Any]] = []
    for r_src, rule in rules:
        loc_title = _norm_plain(str(r_src.get('title', '')) + ' ' + str(r_src.get('location', '')))
        m_loc_only = re.search(r'(?:仅适用于|只适用于|仅限|只限|限)([\u4e00-\u9fffA-Za-z0-9]{2,12})', loc_title)
        loc_restrict = _norm_plain(m_loc_only.group(1)) if m_loc_only else None
        rule_item = _norm_plain(rule.get('item_noun') or '')

        for t_src, tbl in tables_per_source:
            headers = tbl['headers']
            rows = tbl['rows']
            t_sheet = str(tbl.get('sheet') or '') + ' ' + str(t_src.get('location') or '')
            if rule_item and not any(_ITEM_HDR_RE.search(_norm_plain(h)) for h in headers):
                other_sheet_items = [
                    it for it in known_rule_items
                    if it != rule_item and it in _norm_plain(t_sheet)
                ]
                if other_sheet_items and rule_item not in _norm_plain(t_sheet):
                    continue
            for row in rows:
                cells = [_strip_formula_suffix(c) for c in row['cells']]
                if not cells or any(re.search(r'合计|总计|小计|汇总', c) for c in cells[:2]):
                    continue
                classified = classify_ledger_columns(headers, cells, rule, table_sheet=t_sheet)
                if classified is None:
                    continue
                pk_idx = classified['entity_idx']
                per_idx = classified['period_idx']
                itm_idx = classified['item_idx']
                if pk_idx is None:
                    continue
                pk_val = _norm_plain(cells[pk_idx])
                ent_hit, ent_pos = _entity_mentioned_in_query(pk_val, q_plain, all_known_entities)
                if not ent_hit:
                    continue
                if rule.get('target_entity') and rule['target_entity'] != pk_val:
                    continue
                if loc_restrict and loc_restrict != pk_val:
                    continue

                row_item_norm = classified.get('row_item_norm') or rule_item
                item_pos = q_plain.find(row_item_norm) if (row_item_norm and row_item_norm in q_plain) else 9999

                # Check period_idx disambiguation across rows of the same (entity, item)
                matched_period_aliases: set[str] = set()
                period_label = ''
                if per_idx is not None:
                    p_val_norm = _norm_plain(cells[per_idx])
                    all_periods_in_tbl = {
                        _norm_plain(_strip_formula_suffix(r_o['cells'][per_idx]))
                        for r_o in rows
                        if per_idx < len(r_o['cells']) and _norm_plain(_strip_formula_suffix(r_o['cells'][per_idx]))
                    }
                    mentioned_periods = {
                        pv for pv in all_periods_in_tbl
                        if len(pv) >= 2 and any(alias in q_plain for alias in _period_aliases(pv))
                    }
                    same_ent_item_periods = {
                        _norm_plain(_strip_formula_suffix(r_o['cells'][per_idx]))
                        for r_o in rows
                        if pk_idx < len(r_o['cells'])
                        and _norm_plain(_strip_formula_suffix(r_o['cells'][pk_idx])) == pk_val
                        and (itm_idx is None or _norm_plain(_strip_formula_suffix(r_o['cells'][itm_idx])) == _norm_plain(cells[itm_idx]))
                    }
                    p_aliases = _period_aliases(p_val_norm)
                    p_in_q = any(alias in q_plain for alias in p_aliases)
                    if mentioned_periods and p_val_norm not in mentioned_periods:
                        continue
                    if len(same_ent_item_periods) > 1 and not p_in_q:
                        continue
                    if p_in_q or len(same_ent_item_periods) == 1:
                        period_label = cells[per_idx].strip()
                        matched_period_aliases.update(p_aliases)

                # Check item_idx disambiguation when user mentions specific item(s) of this entity
                item_label = ''
                if itm_idx is not None:
                    i_val_norm = _norm_plain(cells[itm_idx])
                    same_ent_items = {
                        _norm_plain(_strip_formula_suffix(r_o['cells'][itm_idx]))
                        for r_o in rows
                        if pk_idx < len(r_o['cells'])
                        and _norm_plain(_strip_formula_suffix(r_o['cells'][pk_idx])) == pk_val
                        and (per_idx is None or _norm_plain(_strip_formula_suffix(r_o['cells'][per_idx])) == _norm_plain(cells[per_idx]))
                    }
                    mentioned_ent_items = {iv for iv in same_ent_items if len(iv) >= 2 and iv in q_plain}
                    if mentioned_ent_items and i_val_norm not in mentioned_ent_items:
                        continue
                    item_label = cells[itm_idx].strip()
                elif rule_item and rule_item in q_plain:
                    item_label = rule.get('item_noun') or ''

                # Check extra non-(entity, period, item) key columns if any exist
                extra_key_ok = True
                extra_labels: list[str] = []
                for k_idx in classified['key_indices']:
                    if k_idx in (pk_idx, per_idx, itm_idx):
                        continue
                    k_val = _norm_plain(cells[k_idx])
                    if not k_val:
                        continue
                    all_k_vals = {
                        _norm_plain(_strip_formula_suffix(r_o['cells'][k_idx]))
                        for r_o in rows
                        if k_idx < len(r_o['cells']) and _norm_plain(_strip_formula_suffix(r_o['cells'][k_idx]))
                    }
                    mentioned_k = {kv for kv in all_k_vals if len(kv) >= 2 and kv in q_plain}
                    if mentioned_k and k_val not in mentioned_k:
                        extra_key_ok = False
                        break
                    if k_val in q_plain:
                        extra_labels.append(cells[k_idx].strip())
                if not extra_key_ok:
                    continue

                rate_info = _find_applicable_overage_fee_rate(
                    sources, cells[pk_idx].strip(), classified['unit'], classified['primary_col'], rule, all_known_entities
                )
                has_rate = rate_info is not None
                overage_fee = None
                if rate_info is not None and classified['overage'] > 0:
                    raw_fee = float(classified['overage']) * float(rate_info['rate'])
                    overage_fee = int(raw_fee) if raw_fee.is_integer() else round(raw_fee, 4)

                has_dedicated_custody_sheet = any(
                    _CUSTODY_MARKER_RE.search(_norm_plain(str(ot.get('sheet') or '') + ' ' + str(osrc.get('location') or '')))
                    for osrc, ot in tables_per_source if ot is not tbl
                )
                ext_off_rows: list[dict[str, Any]] = []
                if rule['off_ledger_clauses'] or has_dedicated_custody_sheet:
                    off_clause_plain = _norm_plain(' '.join(rule['off_ledger_clauses']))
                    off_rule_idxs = [
                        c_idx for c_idx, _ in companion_clauses['off'] if isinstance(c_idx, int)
                    ]
                    for o_src, o_tbl in tables_per_source:
                        if o_tbl is tbl:
                            continue
                        o_hdrs = o_tbl['headers']
                        o_sheet = _norm_plain(str(o_tbl.get('sheet') or '') + ' ' + str(o_src.get('location') or ''))
                        for o_row in o_tbl['rows']:
                            o_cells = [_strip_formula_suffix(c) for c in o_row['cells']]
                            if len(o_cells) != len(o_hdrs) or not o_cells:
                                continue
                            o_roles = _identify_table_key_roles(o_hdrs, o_cells)
                            o_ent_idx = o_roles['entity_idx']
                            o_per_idx = o_roles['period_idx']
                            o_itm_idx = o_roles['item_idx']
                            if o_ent_idx is None or _norm_plain(o_cells[o_ent_idx]) != pk_val:
                                continue
                            if matched_period_aliases and o_per_idx is not None:
                                o_per = _norm_plain(o_cells[o_per_idx])
                                if o_per and not (_period_aliases(o_per) & matched_period_aliases):
                                    continue
                            if row_item_norm and o_itm_idx is not None:
                                o_itm = _norm_plain(o_cells[o_itm_idx])
                                if o_itm and o_itm != row_item_norm:
                                    continue
                            for oc_idx, (oh, ov) in enumerate(zip(o_hdrs, o_cells)):
                                if oc_idx in (o_ent_idx, o_per_idx, o_itm_idx) or _is_identifier_col(oh) or not re.fullmatch(r'\d+(?:\.\d+)?', ov):
                                    continue
                                oh_stem = _col_stem(oh)
                                if (
                                    _CUSTODY_MARKER_RE.search(oh)
                                    or (oh_stem and len(oh_stem) >= 2 and oh_stem in off_clause_plain)
                                    or (_CUSTODY_MARKER_RE.search(o_sheet) and not _is_identifier_col(oh))
                                ):
                                    num_ov = float(ov)
                                    fmt_ov = int(num_ov) if num_ov.is_integer() else round(num_ov, 4)
                                    ext_off_rows.append({
                                        'source_index': o_src.get('index'),
                                        'off_rule_index': off_rule_idxs[0] if off_rule_idxs else r_src.get('index'),
                                        'col': oh,
                                        'val': fmt_ov,
                                        'row_quote': o_row['quote'],
                                    })

                id_code_items = classified.get('id_code_items') or []
                id_code_asked = bool(id_code_items) and (
                    any(ic_val in q_plain for _, ic_val in id_code_items if len(ic_val) >= 2)
                    or any(_col_stem(ic_col) and len(_col_stem(ic_col)) >= 2 and _col_stem(ic_col) in q_plain for ic_col, _ in id_code_items)
                    or bool(re.search(r'(?:架号|格号|仓格|库格|柜号|库位|货位|箱位|桩位|浮筒|编号|编码|代码|代号)[^？?\n]{0,18}(?:算不算|计不计|加不加|进不进|要不要|是啥|是什么|加上|算进)', str(question or '')))
                )
                id_rule_idxs = [c_idx for c_idx, _ in companion_clauses['id_code'] if isinstance(c_idx, int)]
                # Scope no_rate_idxs to this specific item if possible
                scoped_no_rate_idxs = [
                    c_idx for c_idx, c_txt in companion_clauses['no_rate']
                    if isinstance(c_idx, int) and (not row_item_norm or row_item_norm in _norm_plain(c_txt) or not _atomic_clause_item_head(c_txt, pk_val))
                ]
                label_parts = [cells[pk_idx].strip()]
                if period_label:
                    label_parts.append(period_label)
                if item_label and item_label not in label_parts[0]:
                    label_parts.append(item_label)
                label_parts.extend(extra_labels)

                matches.append({
                    **classified,
                    'row_source': t_src,
                    'rule_source': r_src,
                    'row_index': t_src.get('index'),
                    'rule_index': r_src.get('index'),
                    'off_rule_index': next((eo['off_rule_index'] for eo in ext_off_rows if eo.get('off_rule_index')), (
                        companion_clauses['off'][0][0] if rule['off_ledger_clauses'] and companion_clauses['off'] and isinstance(companion_clauses['off'][0][0], int) else r_src.get('index')
                    )),
                    'id_rule_index': id_rule_idxs[0] if id_rule_idxs else r_src.get('index'),
                    'id_code_asked': id_code_asked,
                    'rate_rule_index': (rate_info.get('source_index') if rate_info else (scoped_no_rate_idxs[0] if scoped_no_rate_idxs else r_src.get('index'))),
                    'rate_info': rate_info,
                    'rate_unsettled': not has_rate,
                    'overage_fee': overage_fee,
                    'entity': cells[pk_idx].strip(),
                    'entity_norm': pk_val,
                    'item_label': item_label or (rule.get('item_noun') or ''),
                    'item_norm': row_item_norm or '',
                    'entity_q_pos': ent_pos,
                    'item_q_pos': item_pos,
                    'entity_period_label': ''.join(label_parts),
                    'row_quote': row['quote'],
                    'external_off_ledger_rows': ext_off_rows,
                    'asks_off_explicit': asks_off_explicit,
                    'fee_asked': fee_asked,
                    'missing_fee_rate': bool(fee_asked and not has_rate),
                })

    by_ent_item: dict[tuple[str, str], dict[tuple[Any, ...], dict[str, Any]]] = {}
    for m in matches:
        key_pair = (m['entity_norm'], m['item_norm'])
        sig = (m['row_index'], m['rule_index'], m['row_quote'], m['quota'], m['mode'])
        by_ent_item.setdefault(key_pair, {})[sig] = m

    if not by_ent_item:
        return []
    # Every matched (entity, item) must have a unique binding (rejects ambiguous multi-row/multi-rule collisions!)
    if any(len(group) != 1 for group in by_ent_item.values()):
        return []

    resolved = [next(iter(group.values())) for group in by_ent_item.values()]
    resolved.sort(key=lambda b: (b.get('entity_q_pos', 9999), b.get('item_q_pos', 9999)))
    return resolved


def bind_unspecified_basis_ledgers(question: str, sources: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bind entities whose rule explicitly states that primary-vs-exempt inclusion is unspecified (dual-hypothesis check)."""
    q_plain = _norm_plain(question or '')
    if not q_plain:
        return []
    all_known_entities = _collect_known_table_entities(sources)
    unspec_rules: list[tuple[dict[str, Any], dict[str, Any]]] = []
    tables_per_source: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for src in sources:
        ev = str(src.get('evidence', ''))
        for pr in extract_quota_rules(ev):
            if pr.get('basis_unspecified'):
                unspec_rules.append((src, pr))
        for tbl in parse_markdown_tables(ev) + parse_document_kv_tables(ev):
            tables_per_source.append((src, tbl))
    if not unspec_rules or not tables_per_source:
        return []

    out: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    for r_src, rule in unspec_rules:
        rule_item = _norm_plain(rule.get('item_noun') or '')
        for t_src, tbl in tables_per_source:
            t_sheet = str(tbl.get('sheet') or '') + ' ' + str(t_src.get('location') or '')
            for row in tbl['rows']:
                cells = [_strip_formula_suffix(c) for c in row['cells']]
                classified = classify_ledger_columns(tbl['headers'], cells, rule, table_sheet=t_sheet, allow_unspecified=True)
                if classified is None:
                    continue
                pk_idx = classified['entity_idx']
                per_idx = classified['period_idx']
                itm_idx = classified['item_idx']
                if pk_idx is None:
                    continue
                pk_val = _norm_plain(cells[pk_idx])
                ent_hit, _ = _entity_mentioned_in_query(pk_val, q_plain, all_known_entities)
                if not ent_hit:
                    continue
                if per_idx is not None:
                    p_val_norm = _norm_plain(cells[per_idx])
                    all_periods = {
                        _norm_plain(_strip_formula_suffix(ro['cells'][per_idx]))
                        for ro in tbl['rows']
                        if per_idx < len(ro['cells']) and _norm_plain(_strip_formula_suffix(ro['cells'][per_idx]))
                    }
                    mentioned_p = {pv for pv in all_periods if any(a in q_plain for a in _period_aliases(pv))}
                    if mentioned_p and p_val_norm not in mentioned_p:
                        continue
                row_item_norm = classified.get('row_item_norm') or rule_item
                k_pair = (pk_val, row_item_norm)
                if k_pair in seen_keys:
                    continue
                seen_keys.add(k_pair)
                label_parts = [cells[pk_idx].strip()]
                if per_idx is not None:
                    label_parts.append(cells[per_idx].strip())
                if itm_idx is not None:
                    label_parts.append(cells[itm_idx].strip())
                out.append({
                    **classified,
                    'row_index': t_src.get('index'),
                    'rule_index': r_src.get('index'),
                    'entity': cells[pk_idx].strip(),
                    'entity_norm': pk_val,
                    'item_norm': row_item_norm,
                    'entity_period_label': ''.join(label_parts),
                    'row_quote': row['quote'],
                })
    return out


def bind_cross_source_ledger(question: str, sources: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Uniquely bind one ledger row, one entity-compatible quota rule, and any companion off-ledger rows."""
    bindings = bind_cross_source_ledgers(question, sources)
    return bindings[0] if len(bindings) == 1 else None


def parse_column_sign_conventions(block_text: str, headers: list[str]) -> dict[int, dict[str, str]]:
    """Parse sign-direction definitions and scope each subclause ONLY to its matching metric column."""
    text = str(block_text or '')
    prose_only = '\n'.join(ln for ln in text.splitlines() if not ln.strip().startswith('|'))
    if not prose_only.strip():
        return {}

    raw_sents = [
        s.strip() for s in re.split(r'[。！？!?\n]+', prose_only)
        if re.search(r'正数|负数|正号|负号|加号|减号|正值|负值|为正|为负', s)
    ]
    if not raw_sents:
        return {}

    patterns = [
        re.compile(
            r'(?:正数|正号|加号|正值|为正)(?:为|表示|代表|指)([\u4e00-\u9fff]{2,10})'
            r'[，,；;\s]*(?:负数|负号|减号|负值|为负)(?:为|表示|代表|指)([\u4e00-\u9fff]{2,10})'
        ),
        re.compile(
            r'(?:负数|负号|减号|负值|为负)(?:为|表示|代表|指)([\u4e00-\u9fff]{2,10})'
            r'[，,；;\s]*(?:正数|正号|加号|正值|为正)(?:为|表示|代表|指)([\u4e00-\u9fff]{2,10})'
        ),
        re.compile(
            r'([朝向偏往沿距][\u4e00-\u9fff]{1,10}?)(?:(?:一端|方向|一侧)(?:漂移|偏移|偏离|移动|走|偏|移)?|(?:漂移|偏移|偏离|移动|走|偏|移))[，,]\s*[^，,；;。\n]{0,8}?记(?:减号|负号)'
            r'[；;，,\s]*([朝向偏往沿距][\u4e00-\u9fff]{1,10}?)(?:(?:一端|方向|一侧)(?:漂移|偏移|偏离|移动|走|偏|移)?|(?:漂移|偏移|偏离|移动|走|偏|移))[，,]\s*[^，,；;。\n]{0,8}?记(?:加号|正号)'
        ),
        re.compile(
            r'([朝向偏往沿距][\u4e00-\u9fff]{1,10}?)(?:(?:一端|方向|一侧)(?:漂移|偏移|偏离|移动|走|偏|移)?|(?:漂移|偏移|偏离|移动|走|偏|移))[，,]\s*[^，,；;。\n]{0,8}?记(?:加号|正号)'
            r'[；;，,\s]*([朝向偏往沿距][\u4e00-\u9fff]{1,10}?)(?:(?:一端|方向|一侧)(?:漂移|偏移|偏离|移动|走|偏|移)?|(?:漂移|偏移|偏离|移动|走|偏|移))[，,]\s*[^，,；;。\n]{0,8}?记(?:减号|负号)'
        ),
        re.compile(
            r'记(?:正号|加号)(?:为|表示|代表)([\u4e00-\u9fff]{2,10})[，,；;\s]*记(?:减号|负号)(?:为|表示|代表)([\u4e00-\u9fff]{2,10})'
        ),
        re.compile(
            r'记(?:减号|负号)(?:为|表示|代表)([\u4e00-\u9fff]{2,10})[，,；;\s]*记(?:正号|加号)(?:为|表示|代表)([\u4e00-\u9fff]{2,10})'
        ),
    ]

    def _match_pair(seg: str) -> tuple[str, str] | None:
        for p_idx, pat in enumerate(patterns):
            m = pat.search(seg)
            if m:
                return (m.group(1), m.group(2)) if p_idx in (0, 3, 4) else (m.group(2), m.group(1))
        return None

    legend_clauses: list[str] = []
    for full_s in raw_sents:
        subs = [sc.strip() for sc in re.split(r'[；;]+', full_s) if sc.strip()]
        matched_subs = [sc for sc in subs if _match_pair(sc) is not None]
        if len(matched_subs) >= 2:
            legend_clauses.extend(matched_subs)
        else:
            legend_clauses.append(full_s)

    col_map: dict[int, dict[str, str]] = {}
    norm_headers = [_norm_plain(re.sub(r'[（(][^）)]*[）)]', '', h)) for h in headers]

    for clause in legend_clauses:
        pair = _match_pair(clause)
        if pair is None:
            continue
        pos_w, neg_w = pair
        clause_plain = _norm_plain(clause)
        matched_cols: list[int] = []
        for c_idx, h_clean in enumerate(norm_headers):
            if len(h_clean) < 2:
                continue
            h_grams = {h_clean[k:k + 2] for k in range(len(h_clean) - 1)} - {'偏移', '偏差', '差值', '读数', '数值', '记录', '时差', '漂移'}
            if h_clean in clause_plain or any(g in clause_plain for g in h_grams):
                matched_cols.append(c_idx)
            elif h_clean.endswith(('时差', '漂移', '差')) and len(h_clean) >= 3 and h_clean[:2] in clause_plain:
                matched_cols.append(c_idx)

        for c_idx, raw_h in enumerate(headers):
            unit_m = re.search(r'[（(]([^）)]{1,6})[）)]', raw_h)
            unit_s = unit_m.group(1) if unit_m else ''
            if not unit_s:
                u_inline = (
                    re.search(r'(%RH|兆秒|毫秒|音分|赫兹|毫西|分巴|秒|分钟|分|小时|格|牛|℃|度|%|毫米|mm|点|级)', raw_h)
                    or re.search(r'(%RH|兆秒|毫秒|音分|赫兹|毫西|分巴|秒|分钟|分|小时|格|牛|℃|度|%|毫米|mm|点|级)', clause)
                )
                unit_s = u_inline.group(1) if u_inline else ''
            if matched_cols:
                if c_idx in matched_cols:
                    col_map[c_idx] = {'pos': pos_w, 'neg': neg_w, 'unit': unit_s, 'sentence': clause}
            else:
                if -1 not in col_map or (not col_map[-1]['unit'] and unit_s):
                    col_map[-1] = {'pos': pos_w, 'neg': neg_w, 'unit': unit_s, 'sentence': clause}

    return col_map


def locate_document_quota_rule_spans(
    question: str,
    answer: str,
    source: dict[str, Any],
    all_sources: list[dict[str, Any]],
    store: Any,
) -> dict[str, Any]:
    """Return exact persisted document_text spans strictly within the supplied & entity-bound quota/companion rules."""
    if store is None or source.get('source_type') != 'document' or source.get('kind') != 'document':
        return {}
    chunk_id = source.get('chunk_id')
    if chunk_id is None:
        return {}
    bindings = bind_cross_source_ledgers(question, all_sources)
    unspec_bindings = bind_unspecified_basis_ledgers(question, all_sources) if not bindings else []
    if not bindings and not unspec_bindings:
        return {}
    src_idx = source.get('index')
    try:
        chunk = store.get_document_chunk(int(chunk_id))
        if chunk is None or chunk.document_id != source.get('source_id'):
            return {}
    except (KeyError, IndexError, AttributeError, TypeError, ValueError):
        return {}

    body = chunk.text
    supplied_ev = str(source.get('evidence') or '').strip()
    if not supplied_ev:
        return {}
    # Restrict span search strictly to the supplied evidence window inside chunk.text
    ev_pos = body.find(supplied_ev)
    search_lo = ev_pos if ev_pos >= 0 else 0
    search_hi = (ev_pos + len(supplied_ev)) if ev_pos >= 0 else len(body)
    window_body = body[search_lo:search_hi]
    revision = hashlib.sha256(body.encode('utf-8')).hexdigest()

    clean_ans = re.sub(r'\[\d+\]', '', str(answer or ''))
    nums_in_ans = {
        float(x) if '.' in x else int(x)
        for x in re.findall(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])', clean_ans)
    }

    all_table_entities = _collect_known_table_entities(all_sources)
    spans: list[dict[str, Any]] = []
    seen_ranges: set[tuple[int, int]] = set()

    if unspec_bindings:
        queried_unspec_ents = {b['entity_norm'] for b in unspec_bindings}
        unqueried_competing = all_table_entities - queried_unspec_ents
        for ub in unspec_bindings:
            if src_idx != ub.get('rule_index'):
                continue
            rule = ub['bound_rule']
            for cl in dict.fromkeys(c.strip() for c in (rule.get('quota_clauses') or []) + (rule.get('unspecified_clauses') or []) if c and c.strip()):
                if unqueried_competing and any(ce in _norm_plain(cl) for ce in unqueried_competing):
                    continue
                rel_at = window_body.find(cl)
                if rel_at < 0:
                    continue
                start = search_lo + rel_at
                end = start + len(cl)
                if end < search_hi and body[end] in '。；;':
                    end += 1
                exact_cl = body[start:end]
                if (start, end) not in seen_ranges and exact_cl:
                    seen_ranges.add((start, end))
                    spans.append(dict(
                        field='document_text',
                        document_id=chunk.document_id,
                        chunk_id=chunk.id,
                        char_start=start,
                        char_end_exclusive=end,
                        quote=exact_cl,
                        source_revision=revision,
                    ))
        if not spans:
            return {}
        spans.sort(key=lambda x: x['char_start'])
        return dict(
            display_spans=spans,
            display_document_spans=spans,
            display_evidence='\n'.join(s['quote'] for s in spans),
            display_evidence_count=len(spans),
            display_evidence_kind='verified_quota_rule_focus',
            display_partial_focus=False,
        )

    queried_entity_norms = {b['entity_norm'] for b in bindings}
    queried_item_norms = {b['item_norm'] for b in bindings if b.get('item_norm')}

    for bound in bindings:
        rule = bound['bound_rule']
        comp_map = rule.get('companion_clause_sources') or {}
        if (
            src_idx != bound.get('rule_index')
            and src_idx not in comp_map
            and src_idx != bound.get('rate_rule_index')
            and src_idx != bound.get('id_rule_index')
        ):
            continue
        mentions_calc = (
            (bound['used'] in nums_in_ans)
            or (bound['remaining'] in nums_in_ans)
            or (bound['overage'] > 0 and bound['overage'] in nums_in_ans)
        )
        if not mentions_calc:
            continue

        has_any_off = bool(bound['off_ledger_items'] or bound.get('external_off_ledger_rows'))
        mentions_off = (has_any_off or bool(rule['off_ledger_clauses'])) and bool(
            re.search(r'账外|另表|不加不减|既不加也不减|不增减|不加进|不并入|不进入|未进入|不计|寄存|托管|代存|代看|代转|备查', clean_ans)
        )
        mentions_id_code = bool(bound.get('id_code_asked')) or any(
            (ic_col and ic_col in clean_ans) or (ic_val and ic_val in clean_ans)
            for ic_col, ic_val in (bound.get('id_code_items') or ())
        ) or bool(
            re.search(r'定位编码|用于找格|找格编码|寻址编码|泊位寻址|只作寻址|仅作寻址|只用于定位|仅用于定位|不代表[\u4e00-\u9fff]{0,4}(?:数|枚数|张数)', clean_ans)
        )
        mentions_over = bound['overage'] > 0 and bool(re.search(r'超额|超出|超了|超\s*\d|按零|剩余可用.*0', clean_ans))
        mentions_no_rate = (bound['overage'] > 0 and bool(bound.get('missing_fee_rate'))) or (
            bound['overage'] > 0 and bool(re.search(r'未公布|未核定|待核定|未记载.*单价|无法计算.*(?:金额|费|钱|款)|不能(?:确定|折成|算出)(?:金额|超额款)?', clean_ans))
        )

        target_clauses: list[str] = []
        if src_idx == bound.get('rule_index'):
            target_clauses.extend(rule['quota_clauses'])
            if bound['mode'] == 'gross_includes_exempt':
                target_clauses.extend(rule['exempt_clauses'])
            elif bound['mode'] == 'already_net':
                target_clauses.extend(rule['already_net_clauses'])
            if mentions_over:
                target_clauses.extend(rule['overage_clauses'])
            if bound.get('rate_info') and bound['rate_info'].get('source_index') == src_idx and (bound.get('fee_asked') or bound.get('overage_fee') in nums_in_ans):
                target_clauses.append(bound['rate_info']['clause'])
        if mentions_off:
            target_clauses.extend(rule['off_ledger_clauses'])
        if mentions_id_code:
            target_clauses.extend(rule.get('id_code_clauses') or ())
        if mentions_no_rate:
            target_clauses.extend(rule['no_rate_clauses'])
            for comp_cl in comp_map.get(src_idx, ()):
                if _RETAIL_DISTRACTOR_RE.search(comp_cl) and any(
                    tok in _norm_plain(question or '') + _norm_plain(clean_ans)
                    for tok in re.findall(r'[\u4e00-\u9fff]{2,4}', _norm_plain(comp_cl))
                    if tok not in ('零售价', '每张', '每盒', '一张', '一盒', '售价', '单价')
                ):
                    target_clauses.append(comp_cl)
        elif bound.get('fee_asked'):
            for comp_cl in comp_map.get(src_idx, ()):
                c_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', comp_cl))
                c_bgs = {c_cjk[k:k + 2] for k in range(len(c_cjk) - 1)} - {'每张', '每盒', '每米', '每支', '售价', '单价', '购买', '仅限', '耗材', '此价', '工本', '本费', '超额', '结算', '按票', '按券', '零售'}
                if _RETAIL_DISTRACTOR_RE.search(comp_cl) and any(
                    bg in _norm_plain(question or '') + _norm_plain(clean_ans)
                    for bg in c_bgs
                ):
                    target_clauses.append(comp_cl)
        if bound.get('rate_info') and bound['rate_info'].get('source_index') == src_idx and (bound.get('fee_asked') or bound.get('overage_fee') in nums_in_ans):
            target_clauses.append(bound['rate_info']['clause'])

        # Exclude unqueried sibling entities/items while preserving ANY entity/item that WAS queried!
        unqueried_competing = (set(rule.get('competing_entities') or ()) | all_table_entities) - queried_entity_norms
        for cl in dict.fromkeys(c.strip() for c in target_clauses if c and c.strip()):
            if unqueried_competing and any(ce in _norm_plain(cl) for ce in unqueried_competing):
                continue
            cl_head = _atomic_clause_item_head(cl, bound['entity_norm'])
            if queried_item_norms and cl_head and cl_head not in queried_item_norms and not _RETAIL_DISTRACTOR_RE.search(cl):
                continue
            rel_at = window_body.find(cl)
            if rel_at < 0:
                continue
            start = search_lo + rel_at
            end = start + len(cl)
            if end < search_hi and body[end] in '。；;':
                end += 1
            exact_cl = body[start:end]
            if (start, end) not in seen_ranges and exact_cl:
                seen_ranges.add((start, end))
                spans.append(dict(
                    field='document_text',
                    document_id=chunk.document_id,
                    chunk_id=chunk.id,
                    char_start=start,
                    char_end_exclusive=end,
                    quote=exact_cl,
                    source_revision=revision,
                ))

    if not spans:
        return {}
    spans.sort(key=lambda x: x['char_start'])
    return dict(
        display_spans=spans,
        display_document_spans=spans,
        display_evidence='\n'.join(s['quote'] for s in spans),
        display_evidence_count=len(spans),
        display_evidence_kind='verified_quota_rule_focus',
        display_partial_focus=False,
    )


# ---------------------------------------------------------------------------
# Cross-table inventory / balance operand binding (column- & row-order neutral)
# ---------------------------------------------------------------------------

_INV_BALANCE_Q_RE = re.compile(
    r'(?:刨掉|刨去|扣掉|扣除|减去|去掉|除掉|算上|算完|除去)[^。？?\n]{0,18}?(?:还|只|尚|净|实)?(?:压着|剩(?:下)?|余(?:下)?|留(?:着)?|有|差)(?:多少|几)'
    r'|(?:还压着|压着|手里还剩|手上还剩|手头还剩|库里还剩|还剩(?:下)?|只剩(?:下)?|还余(?:下)?|尚余|还留着?|净留|净余|余下|剩余)[^。？?\n]{0,8}(?:多少|几)'
    r'|(?:领走|领出|发出|发出去|用掉|用去|出库|支走|拿走)[^。？?\n]{0,14}?(?:后|的)?[^。？?\n]{0,10}?(?:还|只|尚)?(?:压着|剩(?:下)?|余(?:下)?|留(?:着)?|有)(?:多少|几)'
)
_INV_HYPO_DELTA_RE = re.compile(
    r'(?:要是|如果|假如|若|再(?:领|用|发|借|请|扣|减|补|加|拆|发掉|分出去|支走|核销))[^。？?\n]{0,14}(?:\d+|[一二两三四五六七八九十半]+)'
)
_INV_OPENING_PRE_RE = re.compile(r'领用前|领出前|发出前|出库前|使用前|班前|开班|期初|初期|初始')
_INV_OPENING_FLOW_RE = re.compile(
    r'开班|期初|初期|初始|盘点|启封|领用前|领出前|发出前|出库前|使用前|班前|班初|早盘|早班|'
    r'现有|原有|原存|库存|在库|备料|起初|入库|进货|实存|账面|底数|备存|领入|配发|下发|拨入|'
    r'到货|实配|核发|核配|基数|起存|点验|存量|台账'
)
_INV_OUTBOUND_FLOW_RE = re.compile(
    r'领用|领出|领走|申领|支取|支用|发出|发料|出库|出仓|消耗|耗用|用去|用掉|取用|拿走|借出|'
    r'拨出|调出|核销|分发|发放|实领|已领|已用|已发|扣减|扣除|损耗|报损|报废|拆用|领料'
)
_INV_ADDITION_FLOW_RE = re.compile(r'补货|补料|补领|退回|退料|返库|归还|追加|新增|回库')
_INV_NON_QTY_HDR_RE = re.compile(
    r'单价|费率|价格|金额|费用|成本|售价|日期|时间|月份|年度|编号|序号|单号|批号|'
    r'存放格|货架|仓格|库位|货位|储位|位置|地点|去向|用途|备注|说明|状态|结论|电话|手机|签字|经办|负责'
)
_INV_MATERIAL_HDR_RE = re.compile(
    r'材料|物料|材质|耗材|物品|品名|品目|品类|产品|商品|货品|规格件|规格|配件|器材|零件|器件|用品|物资|备品|备件|品种|型号'
)
_INV_ATTR_SKIP_HDR_RE = re.compile(
    r'去向|用途|备注|说明|状态|结论|原因|意见|评语|存放格|货架|仓格|库位|货位|储位|位置|地点|签字|经办人'
)
_INV_ENTITY_HINT_HDR_RE = re.compile(
    r'委托|归属|所属|领用方|领料|使用方|申领|合作|客户|门店|场馆|展馆|分馆|分店|船组|病区|诊室|产线|'
    r'车队|分队|班组|工班|工段|区段|中队|小队|团队|车间|部门|主体|单位|对象|馆|方|班|组|队|室|站|院|所|厂|校|区'
)
_INV_QTY_UNIT_PAT = (
    r'(?:片|件|个|只|根|张|块|幅|盘|套|本|册|盒|箱|袋|瓶|支|管|把|条|卷|包|副|双|组|台|辆|座|株|枚|桶|罐|瓶|升|米|克|千克|公斤|吨|份|人份|次)'
)
_INV_NO_ADJUST_RE = re.compile(
    r'(?:没有|未|均无|均未|无|都没|都没有|并未)(?:中途)?(?:补货|补料|补充|增补|退回|退库|退料|归还|返库|补退)'
    r'|(?:领出|发出|用出)后(?:没有|未|均未|无)(?:退回|退库|退料|归还|返库)'
)
_INV_ACTUAL_ADJUST_NUM_RE = re.compile(
    r'(?:补货|补料|补充|退回|退库|退料|返库|追加|新增)[^\n。；;]{0,8}?(?:\d+|[一二两三四五六七八九十]+)\s*' + _INV_QTY_UNIT_PAT
)


def is_inventory_balance_question(question: str) -> bool:
    q = str(question or '').strip()
    if not q or _INV_HYPO_DELTA_RE.search(q):
        return False
    return bool(_INV_BALANCE_Q_RE.search(q))


def _parse_inv_qty(raw_val: str) -> tuple[float, str] | None:
    s = _strip_formula_suffix(raw_val).strip().replace(',', '')
    if not s:
        return None
    m = re.fullmatch(rf'(\d+(?:\.\d+)?)\s*({_INV_QTY_UNIT_PAT})?', s)
    if not m:
        return None
    return float(m.group(1)), (m.group(2) or '')


def _extract_inv_header_unit(hdr: str) -> str:
    h = str(hdr or '').strip()
    m = re.search(rf'[（(]\s*({_INV_QTY_UNIT_PAT})\s*[）)]|({_INV_QTY_UNIT_PAT})(?:数|量)$', h)
    return (m.group(1) or m.group(2)) if m else ''


def _classify_inv_flow_role(qty_hdr: str, sheet_ctx: str) -> str | None:
    h = _norm_plain(_strip_hdr_unit(qty_hdr))
    sc = _norm_plain(sheet_ctx)
    if _INV_OPENING_PRE_RE.search(h):
        return 'opening'
    if _INV_OUTBOUND_FLOW_RE.search(h):
        return 'outbound'
    if _INV_ADDITION_FLOW_RE.search(h):
        return 'inbound_add'
    if _INV_OPENING_FLOW_RE.search(h):
        return 'opening'
    if _INV_OUTBOUND_FLOW_RE.search(sc) and not _INV_OPENING_PRE_RE.search(sc):
        return 'outbound'
    if _INV_ADDITION_FLOW_RE.search(sc):
        return 'inbound_add'
    if _INV_OPENING_FLOW_RE.search(sc):
        return 'opening'
    return None


def _inv_fmt_num(val: float) -> int | float:
    return int(val) if float(val).is_integer() else round(val, 4)


def _inv_key_val_matches_q(val_norm: str, q_plain: str, col_distinct: set[str]) -> bool:
    if len(val_norm) < 2 or re.fullmatch(r'[+\-−]?\d+(?:\.\d+)?', val_norm):
        return False
    if val_norm in q_plain:
        return True
    for stem in _distinctive_entity_prefixes(val_norm)[1:]:
        if len(stem) >= 2 and stem in q_plain:
            if sum(1 for dv in col_distinct if dv.startswith(stem)) <= 1:
                return True
    return False


def _inv_is_non_numeric_col(rows: list[list[str]], col_idx: int) -> bool:
    vals = [_strip_formula_suffix(r[col_idx]).strip() for r in rows if col_idx < len(r) and _strip_formula_suffix(r[col_idx]).strip()]
    if not vals:
        return False
    return all(_parse_inv_qty(v) is None for v in vals)


def _find_no_adjust_note(
    sources: list[dict[str, Any]],
    entity_norm: str,
    material_norm: str,
) -> dict[str, Any] | None:
    for src in sources:
        ev = str(src.get('evidence', ''))
        if '|' in ev or '表头：' in ev:
            continue
        for m_s in re.finditer(r'[^。！？!?\n]+[。！？!?]?', ev):
            st = m_s.group().strip()
            if not st or not _INV_NO_ADJUST_RE.search(st):
                continue
            st_norm = _norm_plain(st)
            if material_norm and material_norm not in st_norm and not re.search(r'所有|全部|各类|各材料|各物料|均无|均未', st_norm):
                continue
            if entity_norm and entity_norm not in st_norm and not re.search(r'两家|两支|两馆|各|所有|全部|均|都没|都没有', st_norm):
                continue
            return {
                'source_index': src.get('index'),
                'source_type': src.get('source_type'),
                'source_id': src.get('source_id'),
                'chunk_id': src.get('chunk_id'),
                'parent_note_id': src.get('parent_note_id'),
                'tab_name': src.get('tab_name'),
                'quote': st,
            }
    return None


def bind_cross_table_inventory(question: str, sources: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Bind target (entity, material, period) across opening & outbound tables independent of column or row order.

    Returns a canonical record shared by prompt annotation, consistency verification, and span highlighting.
    Status values: ``resolved``, ``missing_opening``, ``ambiguous``.
    """
    if not sources or not is_inventory_balance_question(question):
        return None
    if bind_cross_source_ledgers(question, sources) or bind_unspecified_basis_ledgers(question, sources):
        return None
    q_plain = _norm_plain(question or '')
    if not q_plain:
        return None

    # Bail out cleanly if a prose note reports an explicit numeric restock/return adjustment (beyond simple A - B)
    for src in sources:
        ev_chk = str(src.get('evidence', ''))
        if '|' not in ev_chk and '表头：' not in ev_chk and _INV_ACTUAL_ADJUST_NUM_RE.search(ev_chk):
            return None

    parsed_tables: list[dict[str, Any]] = []
    for src in sources:
        ev = str(src.get('evidence', ''))
        if '|' not in ev and '表头：' not in ev:
            continue
        sheet_label = ''
        m_sh = re.search(r'工作表[：:]\s*([^\n，,]+)', ev + '\n' + str(src.get('location') or ''))
        if m_sh:
            sheet_label = m_sh.group(1).strip()
        sheet_ctx = f'{sheet_label} {src.get("location") or ""} {src.get("title") or ""}'
        for tbl in parse_document_kv_tables(ev) + parse_markdown_tables(ev):
            headers = tbl['headers']
            rows = tbl['rows']
            if len(headers) < 2 or not rows:
                continue
            clean_rows = [[_strip_formula_suffix(c).strip() for c in r['cells']] for r in rows if len(r['cells']) == len(headers)]
            if len(clean_rows) != len(rows):
                continue
            qty_cols: list[tuple[int, str, str]] = []
            for ci, hdr in enumerate(headers):
                if _is_identifier_col(hdr) or _INV_NON_QTY_HDR_RE.search(_strip_hdr_unit(hdr)):
                    continue
                parsed_vals = [_parse_inv_qty(r[ci]) for r in clean_rows]
                if all(pv is not None for pv in parsed_vals):
                    cell_units = {pv[1] for pv in parsed_vals if pv and pv[1]}
                    h_unit = _extract_inv_header_unit(hdr) or (next(iter(cell_units)) if len(cell_units) == 1 else '')
                    qty_cols.append((ci, hdr, h_unit))
            if len(qty_cols) != 1:
                continue
            q_ci, q_hdr, q_unit = qty_cols[0]
            role = _classify_inv_flow_role(q_hdr, sheet_ctx)
            if role not in ('opening', 'outbound', 'inbound_add'):
                continue
            parsed_tables.append({
                'source': src,
                'source_index': src.get('index'),
                'sheet': sheet_label or str(src.get('location') or src.get('title') or ''),
                'headers': headers,
                'rows': rows,
                'clean_rows': clean_rows,
                'qty_col': q_ci,
                'qty_hdr': q_hdr,
                'qty_unit': q_unit,
                'role': role,
            })

    open_tables = [t for t in parsed_tables if t['role'] == 'opening']
    out_tables = [t for t in parsed_tables if t['role'] == 'outbound']
    add_tables = [t for t in parsed_tables if t['role'] == 'inbound_add']
    if not open_tables or not out_tables:
        return None

    # Step 1: Identify material column, period column, and candidate entity columns per table
    for t in parsed_tables:
        hdrs = t['headers']
        crows = t['clean_rows']
        mat_col: int | None = None
        per_col: int | None = None
        for ci, hdr in enumerate(hdrs):
            if ci == t['qty_col'] or not _inv_is_non_numeric_col(crows, ci):
                continue
            h_clean = _norm_plain(_strip_hdr_unit(hdr))
            if per_col is None and _PERIOD_HDR_RE.search(h_clean):
                per_col = ci
                continue
            if mat_col is None and _INV_MATERIAL_HDR_RE.search(h_clean):
                mat_col = ci
                continue
        t['material_col'] = mat_col
        t['period_col'] = per_col

    # Collect queried material value (if any material column value appears in question)
    queried_materials: set[str] = set()
    for t in parsed_tables:
        mc = t['material_col']
        if mc is None:
            continue
        col_vals = {_norm_plain(r[mc]) for r in t['clean_rows'] if _norm_plain(r[mc])}
        for v in col_vals:
            if _inv_key_val_matches_q(v, q_plain, col_vals):
                queried_materials.add(v)
    target_material_norm = ''
    if len(queried_materials) == 1:
        target_material_norm = next(iter(queried_materials))
    elif len(queried_materials) > 1:
        # Prefer the longest exact material phrase present in question
        exact_mats = [m for m in queried_materials if m in q_plain]
        if exact_mats:
            target_material_norm = max(exact_mats, key=len)

    # Filter tables to those relevant to the queried material (when multiple unrelated workbooks exist in sources)
    def _table_matches_material(t: dict[str, Any]) -> bool:
        if not target_material_norm or t['material_col'] is None:
            return True
        mc = t['material_col']
        return any(_norm_plain(r[mc]) == target_material_norm for r in t['clean_rows'])

    rel_open = [t for t in open_tables if _table_matches_material(t)]
    rel_out = [t for t in out_tables if _table_matches_material(t)]
    rel_add = [t for t in add_tables if _table_matches_material(t)]
    if not rel_open or not rel_out:
        return None
    rel_all = rel_open + rel_out + rel_add

    # Step 2: Discover entity column and target entity across relevant tables (Pass A: direct question hit)
    pass_a_hits: list[tuple[dict[str, Any], int, str, set[str]]] = []
    for t in rel_all:
        hdrs = t['headers']
        crows = t['clean_rows']
        mc = t['material_col']
        pc = t['period_col']
        # Restrict rows to queried material when evaluating entity values
        scoped_rows = [
            r for r in crows
            if not target_material_norm or mc is None or _norm_plain(r[mc]) == target_material_norm
        ]
        if not scoped_rows:
            continue
        best_col = None
        for ci, hdr in enumerate(hdrs):
            if ci in (t['qty_col'], mc, pc) or not _inv_is_non_numeric_col(crows, ci):
                continue
            h_clean = _norm_plain(_strip_hdr_unit(hdr))
            if _INV_ATTR_SKIP_HDR_RE.search(h_clean):
                continue
            col_vals_all = {_norm_plain(r[ci]) for r in crows if _norm_plain(r[ci])}
            col_vals_scoped = {_norm_plain(r[ci]) for r in scoped_rows if _norm_plain(r[ci])}
            matched_in_q = {v for v in col_vals_scoped if _inv_key_val_matches_q(v, q_plain, col_vals_all)}
            if len(matched_in_q) == 1:
                priority = (
                    2 if _INV_ENTITY_HINT_HDR_RE.search(h_clean) else 1,
                    1 if len(col_vals_all) >= 2 else 0,
                    len(next(iter(matched_in_q))),
                )
                if best_col is None or priority > best_col[0]:
                    best_col = (priority, ci, next(iter(matched_in_q)), col_vals_all)
        if best_col is not None:
            _, ci, ent_v, all_v = best_col
            t['entity_col'] = ci
            pass_a_hits.append((t, ci, ent_v, all_v))
        else:
            t['entity_col'] = None

    if not pass_a_hits:
        return None
    discovered_entities = {ent_v for _, _, ent_v, _ in pass_a_hits}
    if len(discovered_entities) != 1:
        return None
    target_ent_norm = next(iter(discovered_entities))
    known_ent_headers = {_norm_plain(_strip_hdr_unit(t['headers'][ci])) for t, ci, _, _ in pass_a_hits}
    known_peer_vals = set().union(*(all_v for _, _, _, all_v in pass_a_hits)) - {target_ent_norm}

    # Pass B: Align entity column on any relevant table that missed Pass A (e.g. target entity row deleted from opening sheet!)
    for t in rel_all:
        if t['entity_col'] is not None:
            continue
        hdrs = t['headers']
        crows = t['clean_rows']
        mc = t['material_col']
        pc = t['period_col']
        cand_cols: list[tuple[tuple[int, int], int]] = []
        for ci, hdr in enumerate(hdrs):
            if ci in (t['qty_col'], mc, pc) or not _inv_is_non_numeric_col(crows, ci):
                continue
            h_clean = _norm_plain(_strip_hdr_unit(hdr))
            if _INV_ATTR_SKIP_HDR_RE.search(h_clean):
                continue
            col_vals = {_norm_plain(r[ci]) for r in crows if _norm_plain(r[ci])}
            if h_clean in known_ent_headers:
                cand_cols.append(((3, len(col_vals & known_peer_vals)), ci))
            elif col_vals & known_peer_vals:
                cand_cols.append(((2, len(col_vals & known_peer_vals)), ci))
            elif _INV_ENTITY_HINT_HDR_RE.search(h_clean):
                cand_cols.append(((1, len(col_vals)), ci))
        if cand_cols:
            cand_cols.sort(key=lambda item: item[0], reverse=True)
            t['entity_col'] = cand_cols[0][1]

    # Step 3: Filter rows per table strictly by (entity, material, period)
    def _filter_table_rows(t: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        mc = t['material_col']
        pc = t['period_col']
        ec = t['entity_col']
        q_ci = t['qty_col']
        matched: list[dict[str, Any]] = []
        competing: list[dict[str, Any]] = []
        all_periods = (
            {_norm_plain(r[pc]) for r in t['clean_rows'] if _norm_plain(r[pc])}
            if pc is not None else set()
        )
        mentioned_periods = {
            pv for pv in all_periods if any(alias in q_plain for alias in _period_aliases(pv))
        } if all_periods else set()

        for raw_row, clean_cells in zip(t['rows'], t['clean_rows']):
            if target_material_norm and mc is not None and _norm_plain(clean_cells[mc]) != target_material_norm:
                continue
            if mentioned_periods and pc is not None and _norm_plain(clean_cells[pc]) not in mentioned_periods:
                continue
            parsed_q = _parse_inv_qty(clean_cells[q_ci])
            if parsed_q is None:
                continue
            q_val, cell_u = parsed_q
            row_ent_raw = clean_cells[ec].strip() if ec is not None else ''
            row_ent_norm = _norm_plain(row_ent_raw)
            row_mat_raw = clean_cells[mc].strip() if mc is not None else ''
            rec = {
                'source_index': t['source_index'],
                'source': t['source'],
                'sheet': t['sheet'],
                'qty_hdr': t['qty_hdr'],
                'qty_val': _inv_fmt_num(q_val),
                'unit': t['qty_unit'] or cell_u,
                'entity': row_ent_raw,
                'entity_norm': row_ent_norm,
                'material': row_mat_raw,
                'quote': raw_row['quote'],
                'char_start': raw_row['char_start'],
                'char_end_exclusive': raw_row['char_end_exclusive'],
            }
            if ec is not None:
                if row_ent_norm == target_ent_norm:
                    matched.append(rec)
                else:
                    competing.append(rec)
            else:
                matched.append(rec)
        return matched, competing

    matched_open: list[dict[str, Any]] = []
    competing_open: list[dict[str, Any]] = []
    open_tables_checked: list[dict[str, Any]] = []
    for t in rel_open:
        if t['entity_col'] is None:
            continue
        open_tables_checked.append(t)
        m_r, c_r = _filter_table_rows(t)
        matched_open.extend(m_r)
        competing_open.extend(c_r)

    matched_out: list[dict[str, Any]] = []
    competing_out: list[dict[str, Any]] = []
    for t in rel_out:
        if t['entity_col'] is None:
            continue
        m_r, c_r = _filter_table_rows(t)
        matched_out.extend(m_r)
        competing_out.extend(c_r)

    matched_add: list[dict[str, Any]] = []
    for t in rel_add:
        if t['entity_col'] is None:
            continue
        m_r, _ = _filter_table_rows(t)
        matched_add.extend(m_r)

    if not open_tables_checked or not matched_out:
        return None

    # Resolve canonical display strings & compatible unit
    entity_display = (matched_open[0]['entity'] if matched_open else matched_out[0]['entity']) or target_ent_norm
    material_display = (matched_open[0]['material'] if matched_open else matched_out[0]['material']) or target_material_norm
    q_unit_m = re.search(rf'(?:多少|几)(?:个)?({_INV_QTY_UNIT_PAT})', question or '')
    q_asked_unit = q_unit_m.group(1) if q_unit_m else ''
    open_units = [r['unit'] for r in matched_open if r['unit']]
    out_units = [r['unit'] for r in matched_out if r['unit']]
    if open_units and out_units and not units_compatible(open_units[0], out_units[0]):
        return None
    unit_display = (open_units[0] if open_units else (out_units[0] if out_units else q_asked_unit))

    no_adjust_note = _find_no_adjust_note(sources, target_ent_norm, target_material_norm)

    # Case A: Missing opening record for target entity (while opening table has competing entity's value for same material!)
    if len(matched_open) == 0 and len(competing_open) >= 1:
        comp_nums = {r['qty_val'] for r in competing_open}
        out_total = _inv_fmt_num(sum(float(r['qty_val']) for r in matched_out))
        fake_results = {_inv_fmt_num(float(r['qty_val']) - float(out_total)) for r in competing_open}
        return {
            'status': 'missing_opening',
            'entity': entity_display,
            'entity_norm': target_ent_norm,
            'material': material_display,
            'material_norm': target_material_norm,
            'unit': unit_display,
            'opening_row': None,
            'opening_source_index': open_tables_checked[0]['source_index'],
            'opening_sheet': open_tables_checked[0]['sheet'],
            'outbound_rows': matched_out,
            'outbound_total': out_total,
            'addition_rows': matched_add,
            'competing_open_rows': competing_open,
            'competing_out_rows': competing_out,
            'competing_values': comp_nums,
            'forbidden_fake_results': fake_results,
            'no_adjust_note': no_adjust_note,
        }

    # Case B: Ambiguous opening records (> 1 matching opening row for same entity + material)
    if len(matched_open) > 1:
        distinct_open = {(r['source_index'], r['char_start'], r['qty_val']) for r in matched_open}
        if len(distinct_open) > 1:
            return {
                'status': 'ambiguous',
                'entity': entity_display,
                'entity_norm': target_ent_norm,
                'material': material_display,
                'material_norm': target_material_norm,
                'unit': unit_display,
                'opening_rows': matched_open,
                'outbound_rows': matched_out,
                'no_adjust_note': no_adjust_note,
            }

    if len(matched_open) != 1:
        return None

    open_row = matched_open[0]
    out_total = _inv_fmt_num(sum(float(r['qty_val']) for r in matched_out))
    add_total = _inv_fmt_num(sum(float(r['qty_val']) for r in matched_add))
    remaining = _inv_fmt_num(float(open_row['qty_val']) - float(out_total) + float(add_total))
    valid_nums = {open_row['qty_val'], out_total, remaining, *(r['qty_val'] for r in matched_out), *(r['qty_val'] for r in matched_add)}
    comp_nums = {
        r['qty_val']
        for r in competing_open + competing_out
        if r['qty_val'] not in valid_nums
    }
    fake_results = {
        _inv_fmt_num(float(r['qty_val']) - float(out_total) + float(add_total))
        for r in competing_open
        if _inv_fmt_num(float(r['qty_val']) - float(out_total) + float(add_total)) not in valid_nums
    }
    return {
        'status': 'resolved',
        'entity': entity_display,
        'entity_norm': target_ent_norm,
        'material': material_display,
        'material_norm': target_material_norm,
        'unit': unit_display,
        'opening_row': open_row,
        'outbound_rows': matched_out,
        'outbound_total': out_total,
        'addition_rows': matched_add,
        'addition_total': add_total,
        'remaining': remaining,
        'competing_open_rows': competing_open,
        'competing_out_rows': competing_out,
        'competing_values': comp_nums,
        'forbidden_fake_results': fake_results,
        'no_adjust_note': no_adjust_note,
    }


def locate_cross_table_inventory_spans(
    question: str,
    answer: str,
    source: dict[str, Any],
    all_sources: list[dict[str, Any]],
    store: Any,
) -> dict[str, Any] | None:
    """Return SQLite-verified row/sentence spans derived strictly from ``bind_cross_table_inventory``.

    Returns ``None`` when this source is not governed by an active cross-table inventory binding.
    Returns ``{'display_spans': []}`` (explicit empty override) when an opening sheet lacks the target entity,
    so downstream heuristic table matchers never highlight a competing entity's row.
    """
    if store is None or not all_sources:
        return None
    binding = bind_cross_table_inventory(question, all_sources)
    if binding is None or binding['status'] == 'ambiguous':
        return None
    src_idx = source.get('index')
    if src_idx is None:
        return None

    def _verify_doc_span(quote: str, doc_id: int, chunk_id: int) -> dict[str, Any] | None:
        try:
            chunk = store.get_document_chunk(int(chunk_id))
            if chunk is None or chunk.document_id != doc_id:
                return None
        except (KeyError, IndexError, AttributeError, TypeError, ValueError):
            return None
        body = chunk.text
        pos = body.find(quote)
        if pos < 0:
            return None
        rev = hashlib.sha256(body.encode('utf-8')).hexdigest()
        return {
            'field': 'document_text',
            'document_id': chunk.document_id,
            'chunk_id': chunk.id,
            'char_start': pos,
            'char_end_exclusive': pos + len(quote),
            'quote': body[pos:pos + len(quote)],
            'source_revision': rev,
        }

    def _verify_note_span(quote: str, sid: int, src_obj: dict[str, Any]) -> dict[str, Any] | None:
        try:
            note = store.get_note(int(sid))
            if note.id != sid or not isinstance(note.content, str):
                return None
            if any(k in src_obj and src_obj[k] != getattr(note, k, None) for k in ('parent_note_id', 'tab_name')):
                return None
        except (KeyError, IndexError, AttributeError, TypeError, ValueError):
            return None
        body = note.content
        pos = body.find(quote)
        if pos < 0:
            return None
        rev = hashlib.sha256(body.encode('utf-8')).hexdigest()
        return {
            'field': 'content',
            'source_id': sid,
            'parent_note_id': note.parent_note_id,
            'tab_name': note.tab_name,
            'char_start': pos,
            'char_end_exclusive': pos + len(quote),
            'quote': body[pos:pos + len(quote)],
            'source_revision': rev,
        }

    # 1. Opening sheet with missing target entity: block neighbor-row highlighting!
    if binding['status'] == 'missing_opening' and src_idx == binding.get('opening_source_index'):
        return {
            'display_spans': [],
            'display_document_spans': [],
            'display_evidence': '',
            'display_evidence_count': 0,
            'display_partial_focus': False,
        }

    # 2. Bound table rows for this source card (opening, outbound, addition)
    bound_rows: list[dict[str, Any]] = []
    if binding.get('opening_row') and binding['opening_row'].get('source_index') == src_idx:
        bound_rows.append(binding['opening_row'])
    for r in binding.get('outbound_rows') or ():
        if r.get('source_index') == src_idx:
            bound_rows.append(r)
    for r in binding.get('addition_rows') or ():
        if r.get('source_index') == src_idx:
            bound_rows.append(r)

    if bound_rows:
        spans: list[dict[str, Any]] = []
        seen_k: set[tuple[int, int]] = set()
        for r in bound_rows:
            sp = None
            if source.get('source_type') == 'document' and source.get('chunk_id') is not None:
                sp = _verify_doc_span(r['quote'], int(source['source_id']), int(source['chunk_id']))
            elif source.get('source_type') == 'note' and isinstance(source.get('source_id'), int):
                sp = _verify_note_span(r['quote'], int(source['source_id']), source)
            if sp and (sp['char_start'], sp['char_end_exclusive']) not in seen_k:
                seen_k.add((sp['char_start'], sp['char_end_exclusive']))
                spans.append(sp)
        if spans:
            spans.sort(key=lambda x: x['char_start'])
            out = {
                'display_spans': spans,
                'display_evidence': '\n'.join(s['quote'] for s in spans),
                'display_evidence_count': len(spans),
                'display_evidence_kind': 'verified_cross_table_inventory_row',
                'display_partial_focus': False,
                'display_alignment_semantics': 'entity_material_verified_table_row',
            }
            if source.get('source_type') == 'document':
                out['display_document_spans'] = spans
            return out

    # 3. Companion no-restock/no-return note card when cited
    note_info = binding.get('no_adjust_note')
    if note_info and note_info.get('source_index') == src_idx:
        sp = None
        if source.get('source_type') == 'note' and isinstance(source.get('source_id'), int):
            sp = _verify_note_span(note_info['quote'], int(source['source_id']), source)
        elif source.get('source_type') == 'document' and source.get('chunk_id') is not None:
            sp = _verify_doc_span(note_info['quote'], int(source['source_id']), int(source['chunk_id']))
        if sp:
            out = {
                'display_spans': [sp],
                'display_evidence': sp['quote'],
                'display_evidence_count': 1,
                'display_evidence_kind': 'verified_inventory_note_focus',
                'display_partial_focus': False,
                'display_alignment_semantics': 'verified_no_adjustment_clause',
            }
            if source.get('source_type') == 'document':
                out['display_document_spans'] = [sp]
            return out

    return None
