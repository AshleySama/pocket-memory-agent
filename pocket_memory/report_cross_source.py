# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Deterministic row-level scope eligibility, companion rule backfill, cross-source math, and draft grounding."""
from __future__ import annotations

import re
from typing import Any

from .rag.ledger_semantics import (
    _distinctive_entity_prefixes,
    _identify_table_key_roles,
    _norm_plain,
    _period_aliases,
    classify_ledger_columns,
    extract_quota_rule,
    extract_quota_rules,
    normalize_numerals_in_text,
    parse_column_sign_conventions,
)


_SELECTIVE_RE = re.compile(r'只|仅|不要|排除|不编入|不列入|不纳入|不含|不包括|除.{1,12}外')
_NEG_CLAUSE_RE = re.compile(
    r'(?:不要|不编入|不列入|不纳入|排除|不含|不包括|不收录|切勿编入)'
    r'(?:(?![。；;\n]|[，,]\s*(?:但|但是|不过|同时|仅|只|请保留|保留)).)*'
)
_HIST_COMPARE_RE = re.compile(r'新旧|对比|比较|沿革|变化|演变|原先|旧规|旧通知|废止前')
_FORMULA_SUFFIX_RE = re.compile(r'[（(]公式[：:]=.*$')


def strip_formula_note(val: str) -> str:
    s = str(val or '').strip()
    m = _FORMULA_SUFFIX_RE.search(s)
    if m and s.endswith(('）', ')')):
        return s[:m.start()].strip()
    return s


def parse_kv_table_parts(header_text: str, row_text: str) -> tuple[str, list[str], list[str]]:
    """Parse an imported .xlsx/.docx KV header+row block into (sheet_name, columns, cells)."""
    sheet = ''
    cols: list[str] = []
    for raw_line in (header_text or '').splitlines():
        line = raw_line.strip()
        if line.startswith('工作表：'):
            sheet = line[len('工作表：'):].strip()
        elif line.startswith('表头：'):
            cols = [c.strip() for c in line[len('表头：'):].split('|') if c.strip()]
    if not cols:
        return sheet, [], []
    escaped_cols = '|'.join(re.escape(c) for c in sorted(cols, key=len, reverse=True))
    row_line = (row_text or '').strip()
    kv_map: dict[str, str] = {}
    pattern = re.compile(rf'(?:^|；)\s*({escaped_cols})：(.*?)(?=(?:；\s*(?:{escaped_cols})：)|$)')
    for m in pattern.finditer(row_line):
        kv_map[m.group(1)] = m.group(2).strip()
    if not kv_map:
        return sheet, cols, []
    cells = [kv_map.get(c, '') for c in cols]
    return sheet, cols, cells


def parse_any_table_row(pieces: list[dict[str, Any]], unit_tab: str = '') -> tuple[str, list[str], list[str]]:
    """Extract (sheet_name, columns, cells) from a table_row fact's source blocks."""
    if not pieces:
        return '', [], []
    tail = pieces[-1]
    if tail.get('kind') != 'table_row':
        return '', [], []
    header = next((b for b in pieces if b.get('kind') == 'table_header'), None)
    if header is None:
        return '', [], []
    delim = tail.get('table_delimiter') or header.get('table_delimiter') or '|'
    if delim == 'kv' or header['text'].lstrip().startswith(('表头：', '工作表：')):
        sheet, cols, cells = parse_kv_table_parts(header['text'], tail['text'])
        if not sheet and unit_tab.startswith('工作表：'):
            sheet = unit_tab[len('工作表：'):].split('，', 1)[0].strip()
        return sheet, cols, cells
    if delim == '\t':
        cols = [v.strip() for v in header['text'].splitlines()[0].split('\t')]
        cells = [v.strip() for v in tail['text'].split('\t')]
    else:
        def _pipe_cells(line: str) -> list[str]:
            s = line.strip()
            if s.startswith('|'):
                s = s[1:]
            if s.endswith('|') and not s.endswith('\\|'):
                s = s[:-1]
            return [c.strip().replace('\\|', '|') for c in re.split(r'(?<!\\)\|', s)]
        cols = _pipe_cells(header['text'].splitlines()[0])
        cells = _pipe_cells(tail['text'])
    sheet = ''
    if unit_tab.startswith('工作表：'):
        sheet = unit_tab[len('工作表：'):].split('，', 1)[0].strip()
    return sheet, cols, cells if len(cols) == len(cells) else []


def split_positive_negative_focus(focus: str) -> tuple[str, str]:
    neg_parts = _NEG_CLAUSE_RE.findall(focus or '')
    pos_text = _NEG_CLAUSE_RE.sub(' ', focus or '')
    return pos_text, ' '.join(neg_parts)


def _extract_explicit_neg_entities(neg_focus: str) -> list[str]:
    out: list[str] = []
    for cl in re.split(r'[，,。；;\n]|也不要|不要|不编入|不列入|不纳入|排除|不含|不包括|不收录|切勿编入', neg_focus):
        for item in re.split(r'[、]|或者|或|以及|及|和|与', cl):
            tok = item.strip()
            tok = re.sub(r'^(?:已被替代的|已替换的|已被替换的|已更换的|已作废的|已废止的|原有的|原先的)', '', tok).strip()
            tok = re.sub(r'(?:的)?(?:工作表|旧址旧时刻|旧时地|旧址|旧时刻|旧点|旧时|旧规|旧章|记录|信息|内容|数据|条款|情况|便签|便条)$', '', tok).strip()
            if not 2 <= len(tok) <= 12:
                continue
            if re.search(r'其他|其它|无关|自行|添加|编造|新增|时限|费用|签批|职责|例外|原材料|没有|未提|罚则|流程|背景', tok):
                continue
            if tok not in out:
                out.append(tok)
    return out


def apply_scope_eligibility(
    focus: str,
    groups: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    facts: list[dict[str, Any]],
    units: list[dict[str, Any]],
) -> None:
    """Deterministically set scope_eligible=False on excluded peer rows, bare titles, excluded objects, and superseded notices."""
    if not (focus or '').strip():
        return
    by_block = {b['id']: b for b in blocks}
    by_fact = {f['id']: f for f in facts}
    by_unit = {u['unit_id']: u for u in units}

    # 1. Bare document title units (body identical to source title) carry no substantive claim.
    for g in groups:
        if len(g['fact_ids']) == 1:
            f = by_fact[g['fact_ids'][0]]
            u = by_unit[f['unit_id']]
            body_clean = u['body'].strip()
            if len(body_clean) <= 24 and body_clean == u['title'].strip():
                g['scope_eligible'] = False

    pos_focus, neg_focus = split_positive_negative_focus(focus)
    pos_low = pos_focus.lower()
    neg_low = neg_focus.lower()
    explicit_neg_entities = _extract_explicit_neg_entities(neg_focus)

    # 2. Selective / exclusion table row filtering across peer schemas
    if _SELECTIVE_RE.search(focus):
        row_meta: dict[str, dict[str, Any]] = {}
        families: dict[tuple[Any, tuple[str, ...]], list[dict[str, Any]]] = {}
        for g in groups:
            if not g.get('scope_eligible', True) or len(g['fact_ids']) != 1:
                continue
            f = by_fact[g['fact_ids'][0]]
            pieces = [by_block[sid] for sid in f['source_ids']]
            u = by_unit[f['unit_id']]
            sheet, cols, cells = parse_any_table_row(pieces, u.get('tab', ''))
            if not cols or not cells:
                continue
            clean_cells = [strip_formula_note(c) for c in cells]
            meta = dict(group=g, source_id=(u['kind'], u['source_id']), unit_id=u['unit_id'],
                        sheet=sheet, cols=tuple(cols), cells=clean_cells)
            row_meta[g['id']] = meta
            families.setdefault((meta['source_id'], meta['cols']), []).append(meta)

        for (_, _cols), fam in families.items():
            # 2a. Sheet-level filter among peer sheets sharing the exact same columns
            sheets = {m['sheet'] for m in fam if len(m['sheet']) >= 2}
            if len(sheets) >= 2:
                pos_sheets = {s for s in sheets if s.lower() in pos_low}
                neg_sheets = {s for s in sheets if s.lower() in neg_low and s not in pos_sheets}
                for m in fam:
                    if m['sheet'] in neg_sheets:
                        m['group']['scope_eligible'] = False
                    elif 0 < len(pos_sheets) < len(sheets) and m['sheet'] not in pos_sheets:
                        m['group']['scope_eligible'] = False

            # 2b. Role-aware entity / period / item discrimination within each remaining sheet/table
            by_subtable: dict[str, list[dict[str, Any]]] = {}
            for m in fam:
                if m['group'].get('scope_eligible', True):
                    by_subtable.setdefault(m['sheet'] or m['unit_id'], []).append(m)

            for sub_rows in by_subtable.values():
                sample_roles = _identify_table_key_roles(list(sub_rows[0]['cols']), sub_rows[0]['cells']) if sub_rows else {'entity_idx': 0, 'period_idx': None, 'item_idx': None}
                ent_i = sample_roles['entity_idx'] if sample_roles['entity_idx'] is not None else 0
                per_i = sample_roles['period_idx']
                itm_i = sample_roles['item_idx']

                pks = {m['cells'][ent_i] for m in sub_rows if ent_i < len(m['cells']) and len(m['cells'][ent_i]) >= 2}
                if len(pks) >= 2:
                    def _ent_in_txt(ent_s: str, txt_l: str) -> bool:
                        if ent_s.lower() in txt_l:
                            return True
                        for st in _distinctive_entity_prefixes(ent_s)[1:]:
                            if st.lower() in txt_l and sum(1 for p_o in pks if _norm_plain(p_o).startswith(st)) <= 1:
                                return True
                        return False

                    pos_pks = {pk for pk in pks if _ent_in_txt(pk, pos_low)}
                    neg_pks = {pk for pk in pks if _ent_in_txt(pk, neg_low) and pk not in pos_pks}
                    for m in sub_rows:
                        pk = m['cells'][ent_i] if ent_i < len(m['cells']) else ''
                        if pk in neg_pks:
                            m['group']['scope_eligible'] = False
                        elif 0 < len(pos_pks) < len(pks) and pk not in pos_pks:
                            m['group']['scope_eligible'] = False

                # 2c. Secondary period / item discriminators when >=2 rows share same entity
                surviving = [m for m in sub_rows if m['group'].get('scope_eligible', True)]
                by_pk: dict[str, list[dict[str, Any]]] = {}
                for m in surviving:
                    if ent_i < len(m['cells']):
                        by_pk.setdefault(m['cells'][ent_i], []).append(m)
                for pk_rows in by_pk.values():
                    if len(pk_rows) >= 2:
                        for sec_i in [idx_s for idx_s in (per_i, itm_i, 1 if ent_i == 0 else 0) if idx_s is not None and idx_s != ent_i]:
                            c_vals = {m['cells'][sec_i] for m in pk_rows if sec_i < len(m['cells']) and len(m['cells'][sec_i]) >= 2}
                            pos_c = {
                                v for v in c_vals
                                if v.lower() in pos_low or any(a.lower() in pos_low for a in _period_aliases(v))
                            }
                            if 0 < len(pos_c) < len(c_vals):
                                for m in pk_rows:
                                    if sec_i < len(m['cells']) and m['cells'][sec_i] not in pos_c:
                                        m['group']['scope_eligible'] = False

        # 2c-extra: When >=2 distinct table schemas exist under selective mode ("仅列/只列...") and at least one
        # table schema has a positive entity/sheet match in pos_focus, exclude whole unrelated tables whose
        # sheet/section title, row primary keys, AND metric column headers all have zero mention in pos_focus.
        if len(families) >= 2:
            fam_has_pos: dict[tuple[Any, tuple[str, ...]], bool] = {}
            for fkey, fam in families.items():
                _sid, cols_t = fkey
                sh_hit = any(len(m['sheet']) >= 2 and m['sheet'].lower() in pos_low for m in fam)
                pk_hit = False
                for m in fam:
                    if not m['cells']:
                        continue
                    r_roles = _identify_table_key_roles(list(cols_t), m['cells'])
                    e_i = r_roles['entity_idx'] if r_roles['entity_idx'] is not None else 0
                    if e_i < len(m['cells']) and len(m['cells'][e_i]) >= 2 and any(
                        cand.lower() in pos_low for cand in _distinctive_entity_prefixes(m['cells'][e_i])
                    ):
                        pk_hit = True
                        break
                col_stems = {
                    re.sub(r'[（(][^）)]*[）)]', '', c).strip()
                    for c in cols_t[1:]
                    if len(re.sub(r'[（(][^）)]*[）)]', '', c).strip()) >= 2
                }
                col_hit = any(
                    cs.lower() in pos_low or any(cs[k:k + 2] in pos_focus for k in range(len(cs) - 1) if cs[k:k + 2] not in ('数量', '次数', '课时', '机时', '册数', '份数', '备注', '账期', '月份', '季度', '张数', '编码'))
                    for cs in col_stems
                )
                fam_has_pos[fkey] = bool(sh_hit or pk_hit or col_hit)
            if any(fam_has_pos.values()):
                for fkey, fam in families.items():
                    if not fam_has_pos[fkey]:
                        for m in fam:
                            m['group']['scope_eligible'] = False

        # 2d. Prose group explicit-exclusion filter
        if explicit_neg_entities:
            pos_entities = set(re.findall(r'[A-Za-z]{1,8}[-_]\d+', pos_focus))
            for pm in re.finditer(
                r'(?:写清[：:]?\s*|[；;，,。：:]\s*)([\u4e00-\u9fff]{2,8}?(?:车队|护段|标段|班组|组|班|罐|泊位|站|台|号|厅|线|车|船|室|区|盘|匣|箱|包|袋))',
                pos_focus,
            ):
                pos_entities.add(pm.group(1).strip())
            for g in groups:
                if not g.get('scope_eligible', True) or g['id'] in row_meta:
                    continue
                g_text = '\n'.join(by_block[sid]['text'] for sid in g['source_ids'])
                g_meta = ' '.join(
                    (by_unit[uid].get('title', '') + ' ' + by_unit[uid].get('tab', ''))
                    for uid in (g.get('unit_ids') or ())
                    if uid in by_unit
                )
                hay_g = g_text + '\n' + g_meta
                if any(ne in hay_g and ne not in pos_focus for ne in explicit_neg_entities):
                    if not any(pe in g_text for pe in pos_entities):
                        g['scope_eligible'] = False

        # 2e. Peer-object prose clause filter (prose analogue of 2b)
        prose_by_u: dict[str, list[tuple[dict[str, Any], str, str]]] = {}
        _obj_clause_re = re.compile(
            r'^(?:(?:旧通知|原规定|新通知)[：:\s]*)?(?:(?:\d{4}年)?(?:\d{1,2}|[一二三四五六七八九十]{1,3})月(?:\d{1,2}|[一二三四五六七八九十]{1,3})日(?:当天|当日)?(?:起|生效|施行)[，,]?\s*)?'
            r'([\u4e00-\u9fffA-Za-z0-9]{2,14}?)(?:的[\u4e00-\u9fff]{2,6})?(?:应在|须在|最晚于|改在|改为|改送|送到|送至|每日|每天|每月|每期|月定额)'
        )
        for g in groups:
            if g['id'] in row_meta:
                continue
            g_text = '\n'.join(by_block[sid]['text'] for sid in g['source_ids']).strip()
            m_obj = _obj_clause_re.match(g_text)
            subj = m_obj.group(1).removesuffix('的') if m_obj else ''
            for uid in g.get('unit_ids') or ():
                prose_by_u.setdefault(uid, []).append((g, g_text, subj))
        for _uid, u_items in prose_by_u.items():
            subjs = {subj for _g, _txt, subj in u_items if len(subj) >= 2 and not re.match(r'^(?:每个|每一|各|所有|全部|本|两种)', subj)}
            if len(subjs) >= 2:
                pos_subjs = {s for s in subjs if any(cand.lower() in pos_low for cand in _distinctive_entity_prefixes(s))}
                if 0 < len(pos_subjs) < len(subjs):
                    for g_item, _txt, subj in u_items:
                        if subj and subj not in pos_subjs:
                            g_item['scope_eligible'] = False

    # 3. Date-supersession filter on prose notices (supports both Arabic and Chinese dates!)
    if not _HIST_COMPARE_RE.search(focus):
        from .rag.retained.reading_contract import extract_cutover_notice, find_old_schedule, parse_any_month_day
        parsed_focus_dt = parse_any_month_day(pos_focus) or parse_any_month_day(focus)
        if parsed_focus_dt:
            y_f_s, m_f, d_f, _ = parsed_focus_dt
            prose_groups = []
            for g in groups:
                if not g.get('scope_eligible', True):
                    continue
                if any(by_block[sid].get('kind') == 'table_row' for sid in g['source_ids']):
                    continue
                g_text = '\n'.join(by_block[sid]['text'] for sid in g['source_ids'])
                prose_groups.append((g, g_text))
            for _g_new, new_text in prose_groups:
                cut_sup = extract_cutover_notice(new_text)
                sup = re.search(
                    r'(?:自\s*)?(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日(?:当天|当日)?(?:起\s*(?:生效|施行)?|(?:生效|施行))[。，,\s]*([\s\S]*)$',
                    new_text,
                )
                if not sup and not cut_sup:
                    continue
                if not cut_sup and not re.search(r'取代|替代|废止|作废|不再执行|只调整|仅调整|只改|仅改|变更通知|改窗通知|迁移通告|换点', new_text):
                    continue
                if cut_sup:
                    y_n_s, m_n, d_n = cut_sup['ny_s'], cut_sup['nm'], cut_sup['nd']
                    active_subj = cut_sup['subj']
                else:
                    y_n_s, m_n_s, d_n_s, clause_body = sup.groups()
                    m_n, d_n = int(m_n_s), int(d_n_s)
                    subj_m = re.search(
                        r'(?:本次|本通知)?(?:只调整|仅调整|只改|仅改|仅将|将)?\s*([\u4e00-\u9fffA-Za-z0-9]{2,14}?)(?:[，,：:]\s*(?:交接|送交|报送|归还|投递|收发|办理|窗口|时间))?(?:改在|改为|改到|调整为|变更为|改送|迁至)',
                        clause_body.strip() or new_text,
                    )
                    active_subj = re.sub(r'^(?:本通知|本次|只调整|仅调整|只改|仅改|仅将|将|起|生效)+', '', subj_m.group(1)).strip() if subj_m else ''
                if y_f_s and y_n_s and int(y_f_s) < int(y_n_s):
                    continue
                if (not y_f_s or not y_n_s or int(y_f_s) == int(y_n_s)) and (m_f, d_f) < (m_n, d_n):
                    continue
                old_m = re.search(r'(?:取代|替代)原先([^。；\n]{2,50})', new_text)
                old_part = old_m.group(1) if old_m else ''
                old_tokens = set(re.findall(r'\d{1,2}:\d{2}', old_part))
                for cjk in re.findall(r'[\u4e00-\u9fff]{2,}', re.sub(r'须|在|前|还至|交到|条款|规定|原先', ' ', old_part)):
                    for k in range(len(cjk) - 1):
                        old_tokens.add(cjk[k:k + 2])

                for g_cand, cand_text in prose_groups:
                    if g_cand is _g_new:
                        continue
                    is_superseded = False
                    cand_u_meta = ' '.join(
                        (by_unit[uid].get('title', '') + ' ' + by_unit[uid].get('tab', ''))
                        for uid in (g_cand.get('unit_ids') or ())
                        if uid in by_unit
                    )
                    if old_tokens:
                        hits = {tok for tok in old_tokens if tok in cand_text}
                        if len(hits) >= 2 and (
                            cand_text.lstrip().startswith('旧通知')
                            or bool(re.search(r'旧通知|原规定|原通知|原章|原约|旧班', cand_text + ' ' + cand_u_meta))
                        ):
                            is_superseded = True
                    if not is_superseded and active_subj and active_subj in cand_text:
                        old_sched_rows = find_old_schedule(cand_text)
                        old_peer_subjs = {r[0] for r in old_sched_rows if r[0] != active_subj}
                        peer_explicitly_requested = any(ps.lower() in pos_low and ps.lower() not in neg_low for ps in old_peer_subjs)
                        if not peer_explicitly_requested and (
                            re.search(r'旧通知|原规定|原通知|原章|原约|旧班', cand_text + ' ' + cand_u_meta)
                            or bool(old_sched_rows)
                        ):
                            is_superseded = True
                        elif not peer_explicitly_requested:
                            cand_dt = parse_any_month_day(cand_text)
                            if cand_dt and re.search(r'起|生效|施行', cand_text):
                                yc_s, mc, dc, _ = cand_dt
                                if yc_s and y_n_s and int(yc_s) < int(y_n_s):
                                    is_superseded = True
                                elif (not yc_s or not y_n_s or int(yc_s) == int(y_n_s)) and (mc, dc) < (m_n, d_n):
                                    is_superseded = True
                    if is_superseded:
                        other_entities = [
                            seg.strip() for seg in re.split(r'[。；;\n]', cand_text)
                            if seg.strip()
                            and (not active_subj or active_subj not in seg)
                            and '旧通知' not in seg
                        ]
                        needed_elsewhere = any(
                            any(
                                w in pos_focus and w not in neg_focus
                                for w in re.findall(r'[\u4e00-\u9fff]{2,6}(?:箱|车|船|袋|包|厅|廊|线|柜|盘|版|图)', seg)
                            )
                            for seg in other_entities
                        )
                        if not needed_elsewhere:
                            g_cand['scope_eligible'] = False
                            cand_uids = set(g_cand.get('unit_ids', ()))
                            for g_sib, sib_text in prose_groups:
                                if g_sib is g_cand or set(g_sib.get('unit_ids', ())) != cand_uids:
                                    continue
                                if (
                                    len(sib_text) <= 28
                                    and (
                                        not re.search(r'\d|[。！？；;：:]', sib_text.strip())
                                        or not any(w in pos_focus for w in re.findall(r'[\u4e00-\u9fff]{2,4}', sib_text))
                                    )
                                ):
                                    g_sib['scope_eligible'] = False


def backfill_missing_companion_groups(
    focus: str,
    outline: list[dict[str, Any]],
    selected: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    inventory: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    units: list[dict[str, Any]],
    selection: dict[str, Any],
) -> list[str]:
    """Backfill scope-eligible companion quota/threshold rule groups in the snapshot when a paired table row was selected alone."""
    if not outline or not selected:
        return []
    by_fact = {f['id']: f for f in inventory}
    by_block = {b['id']: b for b in blocks}
    by_unit = {u['unit_id']: u for u in units}
    selected_fids = {f['id'] for f in selected}
    included_gids = set(selection.get('included_group_ids') or ())

    eligible_prose_groups: list[tuple[dict[str, Any], str, set[str]]] = []
    prose_by_unit: dict[str, list[dict[str, Any]]] = {}
    for g in groups:
        if not g.get('scope_eligible', True):
            continue
        if any(by_block[sid].get('kind') == 'table_row' for sid in g['source_ids']):
            continue
        g_text = '\n'.join(by_block[sid]['text'] for sid in g['source_ids'])
        uids = set(g.get('unit_ids') or ())
        eligible_prose_groups.append((g, g_text, uids))
        for uid in uids:
            prose_by_unit.setdefault(uid, []).append(g)

    backfilled: list[str] = []

    def _add_group_to_chapter(g: dict[str, Any], ch: dict[str, Any]) -> None:
        gid = g['id']
        if gid not in included_gids:
            included_gids.add(gid)
            backfilled.append(gid)
        for fid in g['fact_ids']:
            if fid not in ch['fact_ids']:
                ch['fact_ids'].append(fid)
            if fid not in selected_fids:
                selected_fids.add(fid)
                selected.append(by_fact[fid])

    asks_quota = bool(re.search(r'已占|已用|可用|剩余|余次|额度|定额|机时|账外|开放日', focus or ''))
    asks_disposal = bool(re.search(r'处置|处理|方向|时差|横移|偏离|挂牌|重套|观察', focus or ''))

    for ch in outline:
        for fid in list(ch.get('fact_ids', [])):
            f = by_fact.get(fid)
            if f is None:
                continue
            pieces = [by_block[sid] for sid in f['source_ids']]
            if not pieces or pieces[-1].get('kind') != 'table_row':
                continue
            u = by_unit[f['unit_id']]
            _sheet, cols, raw_cells = parse_any_table_row(pieces, u.get('tab', ''))
            if not cols or not raw_cells:
                continue
            cells = [strip_formula_note(c) for c in raw_cells]

            # Check 1: Quota/deduction/off-ledger rule companion (strictly scope_eligible & entity-compatible!)
            if asks_quota:
                asks_over_or_fee = bool(re.search(r'超额|超出|单价|费率|收费|罚款|金额', focus or ''))
                def _group_is_relevant_quota_companion(ug: dict[str, Any], matched_rule: dict[str, Any]) -> bool:
                    if not ug.get('scope_eligible', True):
                        return False
                    ug_txt = '\n'.join(by_block[sid]['text'] for sid in ug['source_ids'])
                    competing = set(matched_rule.get('competing_entities') or ())
                    if competing and any(ce in _norm_plain(ug_txt) for ce in competing):
                        return False
                    if any(cl in ug_txt for cl in (matched_rule['quota_clauses'] + matched_rule['already_net_clauses'] + matched_rule['exempt_clauses'] + matched_rule['off_ledger_clauses'])):
                        return True
                    if asks_over_or_fee and any(cl in ug_txt for cl in (matched_rule['overage_clauses'] + matched_rule['no_rate_clauses'])):
                        return True
                    return False

                already_paired = False
                for uid, u_groups in prose_by_unit.items():
                    if any(ug['id'] in included_gids for ug in u_groups):
                        combined_u_txt = '\n'.join(
                            by_block[sid]['text'] for ug in u_groups if ug.get('scope_eligible', True) for sid in ug['source_ids']
                        )
                        for rule in extract_quota_rules(combined_u_txt):
                            if classify_ledger_columns(cols, cells, rule) is not None:
                                for ug in u_groups:
                                    if ug['id'] not in included_gids and _group_is_relevant_quota_companion(ug, rule):
                                        _add_group_to_chapter(ug, ch)
                                already_paired = True
                                break
                        if already_paired:
                            break
                if not already_paired:
                    for uid, u_groups in prose_by_unit.items():
                        combined_u_txt = '\n'.join(
                            by_block[sid]['text'] for ug in u_groups if ug.get('scope_eligible', True) for sid in ug['source_ids']
                        )
                        for rule in extract_quota_rules(combined_u_txt):
                            if classify_ledger_columns(cols, cells, rule) is not None:
                                for ug in u_groups:
                                    if _group_is_relevant_quota_companion(ug, rule):
                                        _add_group_to_chapter(ug, ch)
                                already_paired = True
                                break
                        if already_paired:
                            break

            # Check 2: Signed-table threshold/disposal rule companion in the same unit
            has_signed_cell = any(re.fullmatch(r'[+\-−]\d+(?:\.\d+)?', c.strip()) for c in cells)
            if asks_disposal and has_signed_cell:
                same_unit_groups = prose_by_unit.get(f['unit_id'], [])
                for ug in same_unit_groups:
                    ug_txt = '\n'.join(by_block[sid]['text'] for sid in ug['source_ids'])
                    if re.search(r'超过|达到|不足|恰好|以内|就要处理|只作观察|只记观察|处置约定', ug_txt):
                        if ug['id'] not in included_gids:
                            _add_group_to_chapter(ug, ch)

    if backfilled:
        # Keep selected in canonical inventory order and sync selection metadata
        ordered_selected = [f for f in inventory if f['id'] in selected_fids]
        selected[:] = ordered_selected
        selection['included_group_ids'] = [g['id'] for g in groups if g['id'] in included_gids]
        selection['excluded_group_ids'] = [g['id'] for g in groups if g['id'] not in included_gids]
        selection['included_groups'] = len(selection['included_group_ids'])
        selection['excluded_groups'] = len(selection['excluded_group_ids'])
        selection['backfilled_group_ids'] = backfilled
    return backfilled


def check_brief_item_completeness(
    focus: str,
    outline: list[dict[str, Any]],
    selected: list[dict[str, Any]],
    derived_by_ch: dict[str, list[dict[str, Any]]],
    blocks: list[dict[str, Any]],
    units: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Return completeness issues if focus asks for derived quota/disposal conclusions but snapshot lacks rule support."""
    issues: list[dict[str, Any]] = []
    all_derived_kinds = {dn.get('kind') for notes in (derived_by_ch or {}).values() for dn in notes}
    by_block = {b['id']: b for b in blocks}
    by_unit = {u['unit_id']: u for u in units}

    has_signed_row = False
    has_numeric_ledger_row = False
    for f in selected:
        pieces = [by_block[sid] for sid in f['source_ids']]
        if pieces and pieces[-1].get('kind') == 'table_row':
            _sh, cols, cells = parse_any_table_row(pieces, by_unit[f['unit_id']].get('tab', ''))
            clean_c = [strip_formula_note(c) for c in cells]
            if any(re.fullmatch(r'[+\-−]\d+(?:\.\d+)?', c) for c in clean_c):
                has_signed_row = True
            elif sum(bool(re.fullmatch(r'\d+(?:\.\d+)?', c)) for c in clean_c) >= 2 and len(cols) >= 3:
                has_numeric_ledger_row = True

    if has_numeric_ledger_row and re.search(r'(?:已占|已用|用掉|实占|净占|用了)[^。；\n]{0,16}(?:和|与|及|、|，)?[^。；\n]{0,10}(?:剩余|可用|还剩|余下|余额|余量|结余)', focus or ''):
        if 'quota_subtraction' not in all_derived_kinds:
            issues.append(dict(
                stage='completeness-check',
                kind='missing_quota_rule',
                message='所选资料快照缺少与台账行配套的定额或核减规则，无法核算出完整可用余额，状态降为 partial',
            ))
    if has_signed_row and re.search(r'(?:时差|横移|偏差|偏移)[^。；\n]{0,8}(?:和|与|及)处置', focus or ''):
        if 'signed_threshold_action' not in all_derived_kinds:
            issues.append(dict(
                stage='completeness-check',
                kind='missing_threshold_rule',
                message='所选资料快照缺少与带符号读数配套的阈值处置规则，无法给出处置结论，状态降为 partial',
            ))
    return issues


def link_and_derive_cross_source(
    outline: list[dict[str, Any]],
    selected_facts: list[dict[str, Any]],
    blocks: list[dict[str, Any]],
    units: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Co-locate paired ledger+rule facts when split, and compute verified multi-ref notes per chapter ID."""
    by_block = {b['id']: b for b in blocks}
    by_unit = {u['unit_id']: u for u in units}
    chapter_of: dict[str, dict[str, Any]] = {
        fid: ch for ch in outline for fid in ch.get('fact_ids', [])
    }

    row_entries = []
    prose_facts = []
    prose_by_unit: dict[str, list[dict[str, Any]]] = {}
    for f in selected_facts:
        pieces = [by_block[sid] for sid in f['source_ids']]
        u = by_unit[f['unit_id']]
        if pieces and pieces[-1].get('kind') == 'table_row':
            sheet, cols, cells = parse_any_table_row(pieces, u.get('tab', ''))
            defs = [b['text'] for b in pieces if b.get('kind') == 'table_definition']
            if cols and cells:
                row_entries.append(dict(fact=f, sheet=sheet, cols=cols,
                                        cells=[strip_formula_note(c) for c in cells],
                                        defs='\n'.join(defs)))
        else:
            prose_facts.append(f)
            prose_by_unit.setdefault(f['unit_id'], []).append(f)

    def _move_fact_to_chapter(fid: str, target_ch: dict[str, Any]) -> None:
        src_ch = chapter_of.get(fid)
        if src_ch is None or src_ch is target_ch:
            return
        if len(src_ch['fact_ids']) <= 1:
            return
        src_ch['fact_ids'] = [x for x in src_ch['fact_ids'] if x != fid]
        if fid not in target_ch['fact_ids']:
            target_ch['fact_ids'].append(fid)
        chapter_of[fid] = target_ch

    derived_by_chapter: dict[str, list[dict[str, Any]]] = {}

    # Pattern A: Quota Ledger Row + Generalized Entity-Bound Quota/Exemption/Already-Net/Off-Ledger Section Rules
    for uid, u_pfacts in prose_by_unit.items():
        u_obj = by_unit.get(uid, {})
        u_meta = _norm_plain(str(u_obj.get('title', '')) + ' ' + str(u_obj.get('tab', '')))
        m_u_only = re.search(r'(?:仅适用于|只适用于|仅限|只限|限)([\u4e00-\u9fffA-Za-z0-9]{2,12})', u_meta)
        u_restrict = _norm_plain(m_u_only.group(1)) if m_u_only else None
        combined_ptext = '\n'.join(pf['text'] for pf in u_pfacts)
        rules_in_unit = extract_quota_rules(combined_ptext)
        if not rules_in_unit:
            continue
        for rule in rules_in_unit:
            for rm in row_entries:
                classified = classify_ledger_columns(rm['cols'], rm['cells'], rule, table_sheet=rm['sheet'])
                if classified is None or classified['entity_idx'] is None:
                    continue
                pk_idx = classified['entity_idx']
                pk_plain = _norm_plain(rm['cells'][pk_idx])
                if rule.get('target_entity') and rule['target_entity'] != pk_plain:
                    continue
                if u_restrict and u_restrict != pk_plain:
                    continue
                rf = rm['fact']
                # Filter u_pfacts to only those belonging to this bound rule (never drag in a sibling entity's fact!)
                competing = set(rule.get('competing_entities') or ())
                rule_pfacts = [
                    pf for pf in u_pfacts
                    if not (competing and any(ce in _norm_plain(pf['text']) for ce in competing))
                ]
                if not rule_pfacts:
                    continue
                ch_r = chapter_of.get(rf['id'])
                ch_p = chapter_of.get(rule_pfacts[0]['id'])
                target_ch = ch_r or ch_p
                if target_ch is None:
                    continue
                if ch_r is not None and ch_p is not None and ch_r is not ch_p:
                    if rm['cells'][pk_idx] in ch_p['title'] or any(k in ch_p['title'] for k in ('维护', '额度', '机时', '配额', '定额', '核销', '月结', '结算', '棚位', '票', '券')):
                        _move_fact_to_chapter(rf['id'], ch_p)
                        target_ch = ch_p
                    else:
                        for pf in rule_pfacts:
                            _move_fact_to_chapter(pf['id'], ch_r)
                        target_ch = ch_r

                u_str = classified['unit']
                p_col = classified['primary_col']
                p_val = classified['primary_val']
                used = classified['used']
                quota_val = classified['quota']
                rem = classified['remaining']
                over = classified['overage']
                key_parts = [rm['cells'][k] for k in classified['key_indices'] if rm['cells'][k]]
                entity_label = ''.join(key_parts) or rm['cells'][0]

                refs = list(dict.fromkeys([*rf['refs'], *(r for pf in rule_pfacts for r in pf['refs'])]))
                fids = list(dict.fromkeys([rf['id'], *(pf['id'] for pf in rule_pfacts)]))

                clauses_out = []
                if classified['mode'] == 'gross_includes_exempt':
                    ex_desc = '、'.join(f'{c} {v} {u_str}' for c, v in classified['exempt_items'])
                    ex_sum = sum(v for _, v in classified['exempt_items'])
                    clauses_out.append(
                        f'跨源核算结果：{entity_label}{p_col} {p_val} {u_str}（含免计项 {ex_desc}），'
                        f'正式占额为 {p_val} − {ex_sum} = {used} {u_str}'
                    )
                elif classified['mode'] == 'already_net':
                    ig_desc = '、'.join(f'{c} {v} {u_str}' for c, v in classified['net_ignored_items'])
                    clauses_out.append(
                        f'跨源核算结果：{entity_label}{p_col} {p_val} {u_str}（已扣除 {ig_desc}，直接采用净额不重复扣减），'
                        f'正式占额为 {used} {u_str}'
                    )
                else:
                    clauses_out.append(f'跨源核算结果：{entity_label}{p_col}正式占额为 {used} {u_str}')

                if over <= 0:
                    clauses_out.append(f'按每期额度 {quota_val} {u_str} 计算，剩余可用额度为 {quota_val} − {used} = {rem} {u_str}')
                else:
                    clauses_out.append(f'因超过额度 {quota_val} {u_str}，剩余可用按 0 {u_str} 列示，超额为 {used} − {quota_val} = {over} {u_str}')

                for o_col, o_val in classified['off_ledger_items']:
                    clauses_out.append(f'{o_col} {o_val} {u_str} 独立登记在另表，既未进入{p_col}也不占正式额度，保持在账外（不加不减）')

                note_text = '；'.join(clauses_out) + '。'
                derived_by_chapter.setdefault(target_ch['id'], []).append(
                    dict(text=note_text, refs=refs, fact_ids=fids, kind='quota_subtraction')
                )

    # Pattern B: Signed Table Row + Column-Scoped Sign Definition + Inclusive/Exclusive Threshold Disposal Rule
    for rm in row_entries:
        defs_text = rm['defs']
        if not defs_text:
            continue
        col_convs = parse_column_sign_conventions(defs_text, rm['cols'])
        if not col_convs:
            continue
        signed_cols = [
            idx for idx, c in enumerate(rm['cells'])
            if re.fullmatch(r'[+\-−]\d+(?:\.\d+)?', c.strip())
        ]
        if not signed_cols:
            continue
        rf = rm['fact']
        for signed_idx in signed_cols:
            conv = col_convs.get(signed_idx)
            if conv is None and -1 in col_convs and len(signed_cols) == 1:
                conv = col_convs[-1]
            if conv is None:
                continue
            raw_cell = rm['cells'][signed_idx].strip().replace('−', '-')
            val_num = float(raw_cell)
            abs_num = abs(val_num)
            abs_str = str(int(abs_num)) if abs_num.is_integer() else str(abs_num)
            col_hdr_raw = rm['cols'][signed_idx] if signed_idx < len(rm['cols']) else ''
            hdr_u_m = re.search(r'[（(]([^）)]{1,6})[）)]', col_hdr_raw) or re.search(r'(秒|分钟|分|小时|格|℃|度|%|毫米|mm)$', col_hdr_raw)
            unit_ch = (hdr_u_m.group(1) if hdr_u_m else '') or conv.get('unit') or '秒'
            pos_word, neg_word = conv['pos'], conv['neg']
            dir_word = '零偏离' if val_num == 0 else (neg_word if val_num < 0 else pos_word)

            for pf in prose_facts:
                ptext_norm = normalize_numerals_in_text(pf['text'])
                matched_action = None
                cmp_desc = ''

                # B1: Inclusive threshold with directional branches and under-threshold clause
                inc_m = re.search(
                    r'达到\s*(\d+(?:\.\d+)?)\s*(?:秒|分|分钟|小时|天|℃|度|格|%|毫米|mm)?[^：:。\n]{0,18}[：:]([^。\n]+)',
                    ptext_norm,
                )
                under_m = re.search(
                    r'(?:不足|低于|小于|未达到)\s*(\d+(?:\.\d+)?)\s*(?:秒|分|分钟|小时|天|℃|度|格|%|毫米|mm)?([^；;。\n]+)',
                    ptext_norm,
                )
                if inc_m:
                    inc_thr_s, inc_branches_raw = inc_m.group(1), inc_m.group(2)
                    inc_thr = float(inc_thr_s)
                    if abs_num >= inc_thr and val_num != 0:
                        for br in re.split(r'[，,；;]', inc_branches_raw):
                            br = br.strip()
                            # Match direction word or its distinctive core characters (e.g. "朝装订脊" <-> "朝脊偏")
                            dir_chars = [ch for ch in dir_word if ch not in '朝向偏往沿一端方向侧']
                            if dir_word in br or (dir_chars and all(ch in br for ch in dir_chars[:1]) and any(ch in br for ch in dir_chars[-1:])):
                                act_part = re.sub(r'^[^的]{1,10}的', '', br).strip()
                                matched_action = act_part or br
                                cmp_desc = f'正好达到 {inc_thr_s}{unit_ch}（含等号界线）' if abs_num == inc_thr else f'达到并超过 {inc_thr_s}{unit_ch}'
                                break
                    elif under_m and abs_num < float(under_m.group(1)):
                        matched_action = under_m.group(2).strip()
                        cmp_desc = f'不足 {under_m.group(1)}{unit_ch}'

                # B2: Exclusive threshold ("超前超过3秒须重校零点；滞后超过3秒须补录偏差。恰好3秒或以内只作观察。")
                if matched_action is None:
                    branches = re.findall(
                        r'([\u4e00-\u9fff]{2,8})超过\s*(\d+(?:\.\d+)?)\s*(?:秒|分|分钟|小时|天|℃|度|格|%|毫米|mm)?(?:须|应|需)([^；;。\n]+)',
                        ptext_norm,
                    )
                    eq_m = re.search(
                        r'(?:恰好|正好|等于)?\s*(\d+(?:\.\d+)?)\s*(?:秒|分|分钟|小时|天|℃|度|格|%|毫米|mm)?(?:或以内|以内|及以内)([^；;。\n]+)',
                        ptext_norm,
                    )
                    if branches:
                        for b_dir, b_thr_s, b_act in branches:
                            b_thr = float(b_thr_s)
                            if (b_dir in dir_word or dir_word in b_dir) and abs_num > b_thr:
                                matched_action = '须' + b_act.strip()
                                cmp_desc = f'超过 {b_thr_s}{unit_ch}'
                                break
                        if matched_action is None and eq_m and abs_num <= float(eq_m.group(1)):
                            matched_action = eq_m.group(2).strip()
                            cmp_desc = f'未超过 {eq_m.group(1)}{unit_ch}'

                # B3: Column-scoped general `>=` / `>` threshold ("<列名>绝对值达到N就<动作>。<列名>绝对值超过M才<动作>。")
                if matched_action is None:
                    h_clean_b3 = _norm_plain(re.sub(r'[（(][^）)]*[）)]', '', col_hdr_raw))
                    h_stem_b3 = re.sub(r'(?:偏移|偏差|差值|时差|漂移|读数|差)$', '', h_clean_b3)
                    for sent_b3 in re.split(r'[。！？!?\n]+', ptext_norm):
                        sent_b3 = sent_b3.strip()
                        if not sent_b3 or re.search(r'为正表示|为负表示|正值为|负值为|正数为|负数为', sent_b3):
                            continue
                        m_gt_b3 = re.search(
                            r'([\u4e00-\u9fff]{2,10}?)(?:的)?(?:偏离幅度|偏差幅度|绝对值|幅度)?(?:超过|大于|高于)\s*(\d+(?:\.\d+)?)\s*([\u4e00-\u9fffA-Za-z%]{0,4}?)\s*(?:才|方|始|即|就|须|应|要)([^，,。；;\n]{2,14})(?:[，,]\s*(?:等于或小于|不超过|小于或等于|未超过|不大于)\s*\d+(?:\.\d+)?\s*[\u4e00-\u9fffA-Za-z%]{0,4}?\s*([^。；;\n]{2,14}))?',
                            sent_b3,
                        )
                        m_ge_b3 = None if m_gt_b3 else re.search(
                            r'([\u4e00-\u9fff]{2,10}?)(?:的)?(?:偏离幅度|偏差幅度|绝对值|幅度)?(?:达到(?:或超过)?|不少于|不低于|大于或等于)\s*(\d+(?:\.\d+)?)\s*([\u4e00-\u9fffA-Za-z%]{0,4}?)\s*(?:就|即|须|应|要|才)([^，,。；;\n]{2,14})(?:[，,]\s*(?:低于|不足|小于|未达到|不到)\s*\d+(?:\.\d+)?\s*[\u4e00-\u9fffA-Za-z%]{0,4}?\s*([^。；;\n]{2,14}))?',
                            sent_b3,
                        )
                        m_b3 = m_gt_b3 or m_ge_b3
                        if not m_b3:
                            continue
                        c_n3, th_s3, u_s3, t_act3, s_act3 = m_b3.groups()
                        cn3_norm = _norm_plain(c_n3)
                        if not (cn3_norm in h_clean_b3 or h_clean_b3 in cn3_norm or (len(h_stem_b3) >= 2 and h_stem_b3 in cn3_norm)):
                            continue
                        th_v3 = float(th_s3)
                        u_lbl3 = (u_s3 or '').strip() or unit_ch
                        if m_gt_b3:
                            if abs_num > th_v3:
                                matched_action = f'应{t_act3.strip()}'
                                cmp_desc = f'超过 {th_s3}{u_lbl3}'
                            else:
                                matched_action = s_act3.strip() if s_act3 else f'不{t_act3.strip()}'
                                cmp_desc = f'未超过 {th_s3}{u_lbl3}'
                        else:
                            if abs_num >= th_v3:
                                matched_action = f'应{t_act3.strip()}'
                                cmp_desc = f'正好达到 {th_s3}{u_lbl3}' if abs_num == th_v3 else f'达到并超过 {th_s3}{u_lbl3}'
                            else:
                                matched_action = s_act3.strip() if s_act3 else f'不{t_act3.strip()}'
                                cmp_desc = f'未达到 {th_s3}{u_lbl3}'
                        break

                if not matched_action:
                    continue
                ch_r = chapter_of.get(rf['id'])
                ch_p = chapter_of.get(pf['id'])
                target_ch = ch_r or ch_p
                if ch_r is not None and ch_p is not None and ch_r is not ch_p:
                    _move_fact_to_chapter(pf['id'], ch_r)
                    target_ch = ch_r
                if target_ch is None:
                    continue
                refs = list(dict.fromkeys(rf['refs'] + pf['refs']))
                fids = list(dict.fromkeys([rf['id'], pf['id']]))
                if val_num == 0:
                    note_text = (
                        f'口径与处置结论：{rm["cells"][0]}{rm["cols"][signed_idx]}记录值为 0{unit_ch}（零值无偏离，{cmp_desc}），'
                        f'按处置规则{matched_action}。'
                    )
                else:
                    note_text = (
                        f'口径与处置结论：{rm["cells"][0]}记录值为 {raw_cell}{unit_ch}；'
                        f'按表前“正数为{pos_word}，负数为{neg_word}”口径属{dir_word} {abs_str}{unit_ch}（{cmp_desc}），'
                        f'按处置约定{matched_action}。'
                    )
                derived_by_chapter.setdefault(target_ch['id'], []).append(
                    dict(text=note_text, refs=refs, fact_ids=fids, kind='signed_threshold_action')
                )
                break

    return derived_by_chapter


_FABRICATED_DUTY_RE = re.compile(
    r'遗漏|补录|瞒报|漏报|迟报|严禁擅自|违者|追责|处罚|问责|上报异常|异常报备|报备负责人|上报负责人|报备|上报|备案|'
    r'及时上报|立即上报|立即核查|核实原因|签字确认后归档|做好交接记录|确保无误|明确记录|以工作表登记为准|后续生产安排|继续使用的有效数量|可继续使用的有效|当月可继续使用|'
    r'实际在架状态一致|实际库存一致|与计算结果不符|数据不符|按上述公式计算|按实测值记录|'
    r'系统(?:已)?核实|跨源算术|跨源核算'
)
_UNGROUNDED_POLICY_RE = re.compile(
    r'下月|次月|下期|次期|跨月|跨期|结转|滚存|顺延|清零|初始额度|期初额度|'
    r'月(?:份|度)?内(?:完成|用完|使用完毕|结清|消耗)|(?:月结|月底|期末|当月|本月)(?:前|内)?(?:完成|用完|使用完毕|结清|消耗)|'
    r'超期占用|逾期占用|逾期作废|当月作废|(?:不得|严禁|禁止)超额(?:使用|动用|领用)|'
    r'退款|退费|退还|通知收件人|通知相关人员|停用凭证|冻结账户|注销资格|视为违规|按违规处理|仅用于|只用于|专用于'
)
_PROHIBITION_RE = re.compile(r'不得|严禁|禁止|不准|切勿|严防|杜绝')
_PERMISSION_WAIVER_RE = re.compile(r'可以|可由|允许|准予|无须|无需|不必|不用')
_UNIVERSAL_RE = re.compile(r'(?:所有|全部|一切|一律|任何)[^，,；;。！？]{1,24}(?:均|都|必须|须|应|一律|视为)')
_INTERNAL_FID_RE = re.compile(r'(?:根据|依据|按照|参照)?\s*\bF\d+(?:\s*[、,，和与及]\s*F\d+)*\s*(?:定义|规定|约定|条款|均需同时执行)?')


def _cjk_bigrams(text: str) -> set[str]:
    clean = ''.join(re.findall(r'[\u4e00-\u9fff]+', text))
    return {clean[i:i + 2] for i in range(len(clean) - 1)}


def _extract_allowed_numbers(text: str) -> set[str]:
    norm_t = normalize_numerals_in_text(text)
    nums = set(re.findall(r'\d+(?:\.\d+)?', norm_t))
    if '零' in text:
        nums.add('0')
    return nums


def sanitize_drafted_paragraphs(
    drafted: list[dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    derived_notes: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Enforce per-paragraph fact-bound number, sign, deadline, role, action, and prohibition grounding."""
    cleaned_out: list[dict[str, Any]] = []
    all_notes = list(derived_notes or ())

    for para in drafted:
        para_fids = set(para.get('fact_ids') or ())
        bound_facts = [by_id[fid] for fid in para.get('fact_ids', ()) if fid in by_id]
        para_notes = [dn for dn in all_notes if any(fid in para_fids for fid in (dn.get('fact_ids') or ()))]
        bound_text = '\n'.join(f['text'] for f in bound_facts) + '\n' + '\n'.join(dn.get('text', '') for dn in para_notes)

        para_allowed_nums = _extract_allowed_numbers(bound_text)
        norm_bound_sign = bound_text.replace('−', '-')
        bound_signed = set(re.findall(r'(?<![A-Za-z0-9])[+-]\d+(?:\.\d+)?', norm_bound_sign))

        bound_has_neg = bool(re.search(r'不得|严禁|禁止|不准|不能|不可|勿|未取得', bound_text))
        bound_has_perm = bool(_PERMISSION_WAIVER_RE.search(bound_text))
        bound_has_univ = bool(re.search(r'所有|全部|一切|一律|每辆|每台|每个|各', bound_text))
        bound_bg = _cjk_bigrams(bound_text)

        # Collect exact source prohibition phrases and prohibited (actor, action) pairs
        exact_prohibitions: list[tuple[str, str, str, set[str]]] = []
        prohibited_action_bgs: list[set[str]] = []
        prohibited_actors: list[str] = []
        for pm in re.finditer(r'([\u4e00-\u9fffA-Za-z0-9]{0,12}?)(不得|严禁|禁止|不准|不能|不可)([^，,；;。！？\n]{2,20})', bound_text):
            act_subj = re.sub(r'^(?:.*(?:[。！？；;，,\n]|但|而|若|如|则)|(?:该|本|各|对|将|把))', '', pm.group(1)).strip()
            neg_kw, neg_obj = pm.group(2), pm.group(3).strip()
            if len(act_subj) >= 2:
                prohibited_actors.append(act_subj)
            obj_bg = _cjk_bigrams(neg_obj)
            prohibited_action_bgs.append(obj_bg)
            exact_prohibitions.append((act_subj, neg_kw, neg_obj, obj_bg))

        # Collect exact (subject_prefix, full_predicate) bindings for "自动..." and "<modal>..." in bound_text
        allowed_auto_bindings: list[tuple[str, str]] = []
        for am in re.finditer(r'([\u4e00-\u9fffA-Za-z0-9]{0,12}?)自动([^，,；;。！？!?\n]{1,18})', bound_text):
            a_subj = re.sub(r'^(?:.*(?:[。！？；;，,\n]|但|而|若|如|则)|(?:该|本|各))', '', am.group(1)).strip()
            a_pred = am.group(2).strip()
            if a_pred:
                allowed_auto_bindings.append((a_subj, a_pred))
        allowed_auto_phrases = {f'自动{ap}' for _, ap in allowed_auto_bindings}

        # Normalize redundant deadline paraphrases to the exact source time qualifier
        cleaned_raw = _INTERNAL_FID_RE.sub('', para['text'])
        cleaned_raw = re.sub(r'[（(]\s*[）)]', '', cleaned_raw)
        for m_dl in re.finditer(r'(?:最晚|最迟)?\s*(?:不得|不能|不可|不)?(?:晚于|迟于|超过)\s*(\d{1,2}:\d{2})', cleaned_raw):
            dl_tm = m_dl.group(1)
            if f'最迟{dl_tm}' in bound_text:
                cleaned_raw = cleaned_raw.replace(m_dl.group(0), f'最迟{dl_tm}')
            elif f'最晚{dl_tm}' in bound_text:
                cleaned_raw = cleaned_raw.replace(m_dl.group(0), f'最晚{dl_tm}')
            elif f'{dl_tm}前' in bound_text:
                cleaned_raw = cleaned_raw.replace(m_dl.group(0), f'{dl_tm}前')
        for m_red in list(re.finditer(r'(最(?:晚|迟))\s*(\d{1,2}:\d{2})\s*(?:之)?前', cleaned_raw)):
            qual_w, tm_w = m_red.group(1), m_red.group(2)
            if f'{qual_w}{tm_w}' in bound_text and f'{tm_w}前' not in bound_text:
                cleaned_raw = cleaned_raw.replace(m_red.group(0), f'{qual_w}{tm_w}')
        cleaned_raw = re.sub(r'最{2,}(晚|迟)', r'最\1', cleaned_raw)

        if '自动' not in bound_text:
            # Normalize "自动降级为X" -> "降为X" when bound_text says "降为X"; other ungrounded "自动..." actions are checked per clause below
            if '降为' in bound_text and '降级为' not in bound_text:
                cleaned_raw = re.sub(r'自动降级为', '降为', cleaned_raw)
            cleaned_raw = re.sub(r'自动(?=降级为|降为|转为)', '', cleaned_raw)

        cleaned_raw = re.sub(r'[，,；;\s]{2,}', '，', cleaned_raw).strip('，,；; ')
        kept_sentences: list[str] = []

        for raw_sent in re.findall(r'[^。！？!?\n]+[。！？!?]?', cleaned_raw):
            sent = raw_sent.strip()
            if not sent:
                continue
            sent_nums = re.findall(r'\d+(?:\.\d+)?', normalize_numerals_in_text(sent))
            if any(num not in para_allowed_nums for num in sent_nums):
                continue
            norm_sent_sign = sent.replace('−', '-')
            sent_signed = set(re.findall(r'(?<![A-Za-z0-9])[+-]\d+(?:\.\d+)?', norm_sent_sign))
            if sent_signed and bound_signed and any(sn not in bound_signed for sn in sent_signed):
                continue
            if bound_signed and all(s.startswith('-') for s in bound_signed):
                m_leg = re.search(r'(?:正数|正值)(?:为|表示|代表)([\u4e00-\u9fff]{2,6})[，,；;\s]*(?:负数|负值)(?:为|表示|代表)([\u4e00-\u9fff]{2,6})', bound_text)
                if m_leg and m_leg.group(1) in sent and m_leg.group(2) not in sent:
                    continue
            elif bound_signed and all(s.startswith('+') for s in bound_signed):
                m_leg = re.search(r'(?:正数|正值)(?:为|表示|代表)([\u4e00-\u9fff]{2,6})[，,；;\s]*(?:负数|负值)(?:为|表示|代表)([\u4e00-\u9fff]{2,6})', bound_text)
                if m_leg and m_leg.group(2) in sent and m_leg.group(1) not in sent:
                    continue

            punct = sent[-1] if sent[-1] in '。！？!?' else '。'
            core = sent[:-1] if sent[-1] in '。！？!?' else sent
            clauses = [c.strip() for c in re.split(r'[，,；;]', core) if c.strip()]
            good_clauses: list[str] = []
            for cl in clauses:
                # 1. Fabricated audit/reporting duties, cross-period carryover/expiry, or ungrounded automatic/system actions
                m_fab = _FABRICATED_DUTY_RE.search(cl)
                if m_fab and m_fab.group(0) not in bound_text:
                    continue
                m_pol = _UNGROUNDED_POLICY_RE.search(cl)
                if m_pol and m_pol.group(0) not in bound_text:
                    continue
                if '自动' in cl:
                    if not allowed_auto_bindings:
                        # Try rewriting ungrounded "自动<pred>" to source modal "<须/应/必须/需><pred>" if exact pred is in bound_text
                        m_un_auto = re.search(r'([\u4e00-\u9fffA-Za-z0-9]{0,12}?)自动([^，,；;。！？!?\n]{1,18})', cl)
                        if m_un_auto:
                            u_pred = m_un_auto.group(2).strip()
                            m_mod_u = re.search(rf'(须|应|必须|需)(?={re.escape(u_pred)})', bound_text)
                            if m_mod_u:
                                cl = cl[:m_un_auto.start(2) - 2] + m_mod_u.group(1) + u_pred + cl[m_un_auto.end(2):]
                            else:
                                continue
                        else:
                            continue
                    else:
                        ungrounded_auto = False
                        for m_auto_full in list(re.finditer(r'([\u4e00-\u9fffA-Za-z0-9]{0,12}?)自动([^，,；;。！？!?\n]{1,18})', cl)):
                            c_subj = m_auto_full.group(1).strip()
                            c_pred = m_auto_full.group(2).strip()
                            exact_ok = False
                            for b_subj, b_pred in allowed_auto_bindings:
                                if c_pred == b_pred or c_pred.startswith(b_pred):
                                    if not b_subj or not c_subj or b_subj in c_subj or c_subj.endswith(b_subj):
                                        exact_ok = True
                                        break
                            if exact_ok:
                                continue
                            # Check if bound_text governs this (c_subj, c_pred) or c_pred with a mandatory modal ("须/应/必须/需")
                            m_subj_mod = (
                                re.search(rf'{re.escape(c_subj)}(须|应|必须|需)(?={re.escape(c_pred)})', bound_text)
                                if c_subj else None
                            ) or re.search(rf'(须|应|必须|需)(?={re.escape(c_pred)})', bound_text)
                            if m_subj_mod:
                                auto_pos = cl.find('自动' + c_pred)
                                if auto_pos >= 0:
                                    cl = cl[:auto_pos] + m_subj_mod.group(1) + c_pred + cl[auto_pos + 2 + len(c_pred):]
                            else:
                                ungrounded_auto = True
                                break
                        if ungrounded_auto:
                            continue
                # 1b. Ungrounded responsibility/duty expansion ("负责…工作", "承担…职责", "履行…职责")
                if ('负责' in cl or '承担' in cl or '职责' in cl) and not any(k in bound_text for k in ('负责', '承担', '职责')):
                    if re.search(r'负责[^，,。；;\n]{1,24}(?:工作|业务|事项|管理|职责)|承担[^，,。；;\n]{1,24}(?:职责|工作|任务|义务)|履行[^，,。；;\n]{1,20}职责', cl):
                        cl_rewritten = re.sub(
                            r'([\u4e00-\u9fffA-Za-z0-9]{2,12})(?:负责|承担)([\d一二三四五六七八九十]+月(?:份)?的?)?[^，,。；;\n]*?(?:工作|业务|事项|管理|职责|任务)$',
                            '',
                            cl,
                        ).strip()
                        if not cl_rewritten:
                            continue
                        cl = cl_rewritten

                # 1c. Clause-level factual grounding: reject clauses with >=4 CJK content chars that share ZERO bigrams with bound_text
                content_cjk = re.sub(r'系统|平台|程序|自动|将|会|应|须|需|要|并|且|同时|全部|所有|一律|进行|予以|该|本|其', '', ''.join(re.findall(r'[\u4e00-\u9fff]+', cl)))
                if len(content_cjk) >= 4 and bound_bg and len(_cjk_bigrams(content_cjk) & bound_bg) == 0:
                    continue

                # 2. Ungrounded prohibition OR altered prohibition object
                if _PROHIBITION_RE.search(cl):
                    if not bound_has_neg:
                        continue
                    cl_action = _PROHIBITION_RE.sub('', cl)
                    cl_act_bg = _cjk_bigrams(cl_action)
                    if len(cl_act_bg & bound_bg) < 1:
                        continue
                    # Preserve actor-bound source prohibition keyword & predicate without cross-object contamination
                    m_cl_neg = re.search(r'(不得|严禁|禁止|不准)([^，,；;。！？\n]{2,20})', cl)
                    if m_cl_neg and exact_prohibitions:
                        cl_prefix = cl[:m_cl_neg.start()].strip()
                        draft_kw = m_cl_neg.group(1).strip()
                        draft_obj = m_cl_neg.group(2).strip()
                        draft_bg = _cjk_bigrams(draft_obj)
                        actor_matches = [
                            (sa, skw, sobj, sbg)
                            for sa, skw, sobj, sbg in exact_prohibitions
                            if sa and len(sa) >= 2 and sa in cl_prefix
                        ]
                        if len(actor_matches) >= 2:
                            max_sa_len = max(len(x[0]) for x in actor_matches)
                            actor_matches = [x for x in actor_matches if len(x[0]) == max_sa_len]
                        if len(actor_matches) == 1:
                            _, skw, sobj, _ = actor_matches[0]
                            if (skw, sobj) != (draft_kw, draft_obj):
                                cl = cl[:m_cl_neg.start()] + f'{skw}{sobj}'
                        elif not actor_matches:
                            already_exact = any(
                                skw == draft_kw and sobj == draft_obj
                                for _, skw, sobj, _ in exact_prohibitions
                            )
                            if not already_exact:
                                scored_p = [
                                    (len(draft_bg & sbg), skw, sobj)
                                    for _, skw, sobj, sbg in exact_prohibitions
                                    if len(draft_bg & sbg) >= 1
                                ]
                                scored_p.sort(key=lambda x: -x[0])
                                if len(scored_p) == 1 or (len(scored_p) >= 2 and scored_p[0][0] > scored_p[1][0]):
                                    _, skw, sobj = scored_p[0]
                                    new_pre = cl[:m_cl_neg.start()]
                                    if new_pre.startswith('降级后的') and len(sobj) >= 4 and new_pre.endswith(sobj[-4:]):
                                        new_pre = '降级后'
                                    cl = new_pre + f'{skw}{sobj}'

                # 3. Reversed polarity (permission/waiver on a prohibited action or prohibited actor)
                if (_PERMISSION_WAIVER_RE.search(cl) or '直接完成' in cl) and not _PROHIBITION_RE.search(cl) and '不' not in cl:
                    cl_bg = _cjk_bigrams(cl)
                    hits_prohib_action = any(len(cl_bg & p_bg) >= 1 for p_bg in prohibited_action_bgs)
                    hits_prohib_actor = any(pa in cl for pa in prohibited_actors)
                    if hits_prohib_action and (hits_prohib_actor or not bound_has_perm or '只有' in bound_text):
                        continue
                    if hits_prohib_actor and '只有' in bound_text:
                        continue
                    if not bound_has_perm and bound_has_neg:
                        continue
                # 4. Universal scope expansion absent from bound facts
                if _UNIVERSAL_RE.search(cl) and not bound_has_univ:
                    continue
                good_clauses.append(cl)
            if len(good_clauses) == 1 and len(clauses) >= 2 and len(good_clauses[0]) <= 5 and re.fullmatch(r'[\u4e00-\u9fff\d]+(?:后|前|时|内|下|中|外)', good_clauses[0]):
                good_clauses = []
            if good_clauses:
                rebuilt = '，'.join(good_clauses)
                if not rebuilt.endswith(('。', '！', '？', '!', '?')):
                    rebuilt += punct
                kept_sentences.append(rebuilt)

        final_text = ''.join(kept_sentences).strip()
        fb_parts = [f['text'].strip() for f in bound_facts] + [dn['text'].strip() for dn in para_notes]
        cleaned_out.append(dict(para, text=final_text, _raw_fallback='；'.join(p for p in fb_parts if p)))

    non_empty = [p for p in cleaned_out if len(p['text']) >= 8]
    covered_fids = {fid for p in non_empty for fid in p['fact_ids']}
    rebuilt_out: list[dict[str, Any]] = []
    for p in cleaned_out:
        fb = p.pop('_raw_fallback', '')
        if len(p['text']) >= 8:
            rebuilt_out.append(p)
        elif not set(p['fact_ids']).issubset(covered_fids):
            p['text'] = fb
            rebuilt_out.append(p)
            covered_fids.update(p['fact_ids'])
    cleaned_out = rebuilt_out or [dict(drafted[0], text='；'.join(f['text'].strip() for f in by_id.values()))]

    # Ensure mandatory conditional negations, qualifications, downgrade rules, AND schedule deadlines survive!
    full_chapter_text = '\n'.join(p['text'] for p in cleaned_out)
    mandatory_patterns = (
        re.compile(r'((?:未取得|未经)[^。；;\n]{2,24}[，,]?(?:不得|不能|不可)[^。；;\n]{2,28}[。]?)'),
        re.compile(r'((?:不得|不能|不可|无须|无需)因[^。；;\n]{2,24}而不[^。；;\n]{2,20}[。]?)'),
        re.compile(r'((?:但|但是|除非|否则)[^。；;\n]{4,44}[。]?)'),
        re.compile(r'(仍可[^。；;\n]{4,36}[。]?)'),
        re.compile(r'(只有[^。；;\n]{2,26}(?:才(?:可|能|算)|可以|可)[^。；;\n]{2,24}[。]?)'),
        re.compile(r'((?:若|如)?[^。；;\n]{0,16}参与过[^。；;\n]{2,20}(?:核签|复签|签发)[^。；;\n]{2,32}[。]?)'),
        re.compile(r'((?:若|如)[^。；;\n]{2,28}(?:降为|只能记作)[^。；;\n]{2,28}[。]?)'),
        re.compile(r'([^。；;\n]{0,16}(?:断网|离线|故障|停电)[^。；;\n]{2,24}[。]?)'),
    )
    for fid, f in by_id.items():
        ftxt = f['text']
        # Restore missing schedule clock deadline if dropped from chapter prose
        for m_sched in re.finditer(r'([^。\n]*?(?:最晚|最迟|每日|每天)?\s*(\d{1,2}:\d{2})(?:前)?[^。\n]*[。]?)', ftxt):
            sched_sent, clock_tok = m_sched.group(1).strip(), m_sched.group(2)
            if clock_tok not in full_chapter_text:
                owner_p = next((p for p in cleaned_out if fid in p['fact_ids']), cleaned_out[-1] if cleaned_out else None)
                if owner_p is not None:
                    sep = '' if owner_p['text'].endswith(('。', '！', '？')) else '。'
                    tail_s = sched_sent if sched_sent.endswith('。') else sched_sent + '。'
                    owner_p['text'] = owner_p['text'] + sep + tail_s
                    full_chapter_text += '\n' + tail_s
        for m_pat in mandatory_patterns:
            for req_m in m_pat.finditer(ftxt):
                req_clause = req_m.group(1).strip(' ；;，,')
                if len(req_clause) < 5:
                    continue
                key_bg = _cjk_bigrams(req_clause)
                overlap = len(key_bg & _cjk_bigrams(full_chapter_text))
                needed_overlap = min(3, max(2, len(key_bg) // 2))
                if overlap < needed_overlap:
                    owner_p = next((p for p in cleaned_out if fid in p['fact_ids']), cleaned_out[-1] if cleaned_out else None)
                    if owner_p is not None:
                        sep = '' if owner_p['text'].endswith(('。', '！', '？')) else '。'
                        tail_clause = req_clause if req_clause.endswith('。') else req_clause + '。'
                        owner_p['text'] = owner_p['text'] + sep + tail_clause
                        full_chapter_text += '\n' + tail_clause

    return cleaned_out
