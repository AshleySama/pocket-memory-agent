# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Deterministic consistency check for single-row and cross-source ledger arithmetic."""
from __future__ import annotations

import copy
import re

from ..markdown_table_spans import (
    parse_document_kv_tables,
    parse_markdown_tables,
    _norm_plain,
    _strip_formula_suffix,
)

_REMAINDER_Q = re.compile(r'还剩|剩余|剩下|还可用|可用(?:几|多少|机时|小时|次数|额度)|还能(?:用|申请|动用)|余次|实际用了|真正占用|超额|超余')
_INIT_HDR = re.compile(r'期初|原有|初始|总可用|总额|总次|允许外借|年度允许|总天数|上限|核定总|总支|总数量')
_USED_HDR = re.compile(r'核销|已用|已扣|实扣|已消|已外借|已借|已登记|已使用|累计已|已领|已支')
_NON_DEDUCT_HDR = re.compile(r'未到|未扣|待定|取消|撤销')
_NOTE_HDR = re.compile(r'备注|说明|附注')
_STATED_NO_DEDUCT = re.compile(r'(?:不|未|没有)(?:参与)?(?:扣|计入)|免计')
_EMBEDDED_EXCLUDED = re.compile(r'含\s*(\d+)\s*(?:天|日|次|件|小时|机时|个|支|瓶|袋|盒|箱|包|份).*?(?:不计入|不扣|免计)')
_COUNT_UNIT = r'(?:次|天|日|件|小时|机时|个|支|瓶|袋|盒|箱|包|份|张|贴|券|票|管|盘|株)'


def _ent_hit_in_seg(ent: str, txt: str) -> bool:
    from ..ledger_semantics import _distinctive_entity_prefixes
    txt_p = _norm_plain(txt)
    for cand in _distinctive_entity_prefixes(ent):
        if cand and cand in txt_p:
            return True
    return False


def _binding_hit_in_seg(bound: dict, txt: str, same_entity_multi_item: bool) -> bool:
    txt_p = _norm_plain(txt)
    itm = _norm_plain(bound.get('item_label') or bound.get('item_norm') or '')
    if same_entity_multi_item and itm:
        if itm in txt_p:
            return True
        if len(itm) >= 3 and itm[:-1] in txt_p:
            return True
        return False
    return _ent_hit_in_seg(bound['entity'], txt)


def _binding_segment(clean_ans: str, bound: dict, all_bindings: list[dict]) -> str:
    if len(all_bindings) <= 1:
        return clean_ans
    same_ent_multi = sum(1 for ob in all_bindings if ob['entity_norm'] == bound['entity_norm']) > 1
    others = [ob for ob in all_bindings if ob is not bound]
    segs: list[str] = []
    for part in re.split(r'[。\n；;]+', clean_ans):
        if not part.strip():
            continue
        if _binding_hit_in_seg(bound, part, same_ent_multi):
            if any(_binding_hit_in_seg(o, part, same_ent_multi) for o in others):
                for sub in re.split(r'[，,]+', part):
                    if _binding_hit_in_seg(bound, sub, same_ent_multi) or not any(_binding_hit_in_seg(o, sub, same_ent_multi) for o in others):
                        segs.append(sub)
            else:
                segs.append(part)
    return '；'.join(segs) if segs else ''


def _format_unspecified_entity_answer(ub: dict) -> str:
    u = ub['unit']
    label = ub['entity_period_label']
    r_idx = ub['row_index']
    q_idx = ub['rule_index']
    p_col, p_val = ub['primary_col'], ub['primary_val']
    quota = ub['quota']
    ex_parts = '、'.join(f'{c} {v}{u}' for c, v in ub['exempt_items'])
    ex_sum = sum(v for _, v in ub['exempt_items'])
    ig = ub['if_gross']
    in_net = ub['if_net']
    g_tail = f'超额 {ig["used"]} - {quota} = {ig["overage"]}{u}' if ig['overage'] > 0 else f'剩余 {quota} - {ig["used"]} = {ig["remaining"]}{u}'
    n_tail = f'超额 {in_net["used"]} - {quota} = {in_net["overage"]}{u}' if in_net['overage'] > 0 else f'剩余 {quota} - {in_net["used"]} = {in_net["remaining"]}{u}'
    return (
        f'{label}{p_col}为 {p_val}{u}、{ex_parts}[{r_idx}]，月定额为 {quota}{u}[{q_idx}]；'
        f'因现有记录未说明免计项是否已列入{p_col}[{q_idx}]，无法唯一判定最终余量。'
        f'若{p_col}已含免计，则实占 {p_val} - {ex_sum} = {ig["used"]}{u}、{g_tail}[{r_idx}][{q_idx}]；'
        f'若{p_col}已是净数，则实占 {in_net["used"]}{u}、{n_tail}[{r_idx}][{q_idx}]。'
    )


def _format_bound_entity_answer(bound: dict, question: str) -> str:
    u = bound['unit']
    label = bound['entity_period_label']
    r_idx = bound['row_index']
    q_idx = bound['rule_index']
    off_rule_idx = bound.get('off_rule_index') or q_idx
    id_rule_idx = bound.get('id_rule_index') or q_idx
    rate_rule_idx = bound.get('rate_rule_index') or q_idx
    used = bound['used']
    rem = bound['remaining']
    over = bound['overage']
    quota = bound['quota']
    p_col, p_val = bound['primary_col'], bound['primary_val']
    ext_off_rows = bound.get('external_off_ledger_rows') or []
    rule_obj = bound.get('bound_rule') or {}

    sents: list[str] = []
    if bound.get('id_code_asked') and bound.get('id_code_items'):
        ic_cite = f'[{r_idx}][{id_rule_idx}]' if id_rule_idx != r_idx else f'[{r_idx}]'
        for ic_col, ic_val in bound['id_code_items']:
            sents.append(f'{label}{ic_col} {ic_val} 是定位编码，不代表领用数量，不计入实占用量{ic_cite}。')

    if bound['mode'] == 'gross_includes_exempt' and bound['exempt_items']:
        ex_parts = '、'.join(f'{c.removeprefix("其中")} {v}{u}' for c, v in bound['exempt_items'])
        ex_sum = sum(v for _, v in bound['exempt_items'])
        sents.append(
            f'{label}{p_col}为 {p_val}{u}（含{ex_parts}）[{r_idx}]，'
            f'按规定扣除一次[{q_idx}]，实占为 {p_val} - {ex_sum} = {used}{u}[{r_idx}][{q_idx}]；'
        )
    elif bound['mode'] == 'already_net' and bound['net_ignored_items']:
        ig_parts = '、'.join(f'{c} {v}{u}' for c, v in bound['net_ignored_items'])
        if any(v > 0 for _, v in bound['net_ignored_items']):
            sents.append(
                f'{label}{p_col}为 {p_val}{u}（表内登记{ig_parts}已扣除，直接按净额结算不再重复扣减）[{r_idx}][{q_idx}]，'
                f'实占为 {used}{u}[{r_idx}][{q_idx}]；'
            )
        else:
            sents.append(f'{label}{p_col}为净额 {used}{u}[{r_idx}][{q_idx}]；')
    else:
        sents.append(f'{label}{p_col}实占为 {used}{u}[{r_idx}]；')

    if over > 0:
        sents.append(
            f'对照定额 {quota}{u}[{q_idx}]，已超额 {used} - {quota} = {over}{u}（剩余可用 0{u}）[{r_idx}][{q_idx}]。'
        )
    else:
        sents.append(
            f'对照定额 {quota}{u}[{q_idx}]，未超额，剩余 {quota} - {used} = {rem}{u}[{r_idx}][{q_idx}]。'
        )

    for o_col, o_val in bound['off_ledger_items']:
        oc = f'[{r_idx}][{off_rule_idx}]' if off_rule_idx != r_idx else f'[{r_idx}]'
        sents.append(f'{o_col} {o_val}{u}保持在账外，不计入{p_col}也不增减定额（不加不减）{oc}。')
    if bound.get('asks_off_explicit'):
        for eo in ext_off_rows:
            oidx = eo.get('source_index')
            cites = []
            if isinstance(oidx, int):
                cites.append(f'[{oidx}]')
            if isinstance(off_rule_idx, int) and off_rule_idx != oidx:
                cites.append(f'[{off_rule_idx}]')
            ocite = ''.join(cites) or f'[{q_idx}]'
            sents.append(f'另表{eo["col"]} {eo["val"]}{u}属账外备查，既不加也不减实占额度{ocite}。')

    comp_map = rule_obj.get('companion_clause_sources') or {}
    if bound.get('missing_fee_rate') and over > 0:
        rcite = f'[{rate_rule_idx}]' if isinstance(rate_rule_idx, int) else f'[{q_idx}]'
        distractor_notes: list[str] = []
        for comp_idx, comp_clauses in comp_map.items():
            for c_txt in comp_clauses:
                if re.search(r'零售|工本费|耗材|押金|售价|内购', c_txt) and any(
                    tok in _norm_plain(question or '')
                    for tok in re.findall(r'[\u4e00-\u9fff]{2,4}', _norm_plain(c_txt))
                    if tok not in ('零售价', '每张', '每盒', '一张', '一盒', '售价', '单价')
                ):
                    c_clean = c_txt.strip().rstrip('。；; ')
                    distractor_notes.append(f'{c_clean}属其他品目/零售价，不适用本项超额结算[{comp_idx}]')
        distractor_str = f'（{"；".join(dict.fromkeys(distractor_notes))}）' if distractor_notes else ''
        sents.append(f'因该项超额单价待核定/未公布{rcite}{distractor_str}，超额款无法计算（不能确定）。')
    elif bound.get('fee_asked') and over == 0:
        sents.append(f'因未超额，应付超额款确定为 0元（无需补费，无单价亦不影响未超额按零结清）[{r_idx}][{q_idx}]。')
    elif bound.get('fee_asked') and bound.get('rate_info') and over > 0 and bound.get('overage_fee') is not None:
        ri = bound['rate_info']
        rc_idx = ri.get('source_index') or q_idx
        consumable_notes: list[str] = []
        for comp_idx, comp_clauses in comp_map.items():
            for c_txt in comp_clauses:
                c_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', c_txt))
                c_bgs = {c_cjk[k:k + 2] for k in range(len(c_cjk) - 1)} - {'每张', '每盒', '每米', '每支', '售价', '单价', '购买', '仅限', '耗材', '此价', '工本', '本费', '超额', '结算', '按票', '按券', '零售'}
                if re.search(r'零售|工本费|耗材|售价|押金', c_txt) and any(bg in _norm_plain(question or '') for bg in c_bgs):
                    consumable_notes.append(f'（{c_txt.strip().rstrip("。；; ")}不适用本项超额结算[{comp_idx}]）')
        c_note_str = ''.join(dict.fromkeys(consumable_notes))
        fee_cites = ''.join(f'[{x}]' for x in dict.fromkeys(c for c in (r_idx, q_idx, rc_idx) if isinstance(c, int)))
        sents.append(
            f'按超额单价 {ri["rate"]}{ri["money_unit"]}/{ri["rate_unit"]}[{rc_idx}]计算{c_note_str}，'
            f'应付超额款为 {over} × {ri["rate"]} = {bound["overage_fee"]}{ri["money_unit"]}{fee_cites}。'
        )
    return ''.join(sents)


def _reconcile_cross_source_ledger(question: str, response: dict) -> dict | None:
    """Verify single- or multi-(entity, item) cross-source ledger arithmetic, directions, fee rates, and companion citations."""
    from ..ledger_semantics import bind_cross_source_ledgers, bind_unspecified_basis_ledgers
    from .citation_guard import apply_guard
    provided = response.get('provided_sources') or []
    if len(provided) < 2:
        return None
    bindings = bind_cross_source_ledgers(question, provided)
    if not bindings:
        unspec = bind_unspecified_basis_ledgers(question, provided)
        if not unspec or any(not isinstance(u.get('row_index'), int) or not isinstance(u.get('rule_index'), int) for u in unspec):
            return None
        raw_u = str(response.get('answer') or '')
        clean_u = re.sub(r'\[\d+\]', '', raw_u)
        nums_u = {
            float(x) if '.' in x else int(x)
            for x in re.findall(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])', clean_u)
        }
        unspec_ok = bool(re.search(r'无法(?:唯一)?(?:判定|确定|定下)|不能(?:唯一)?(?:判定|确定|定下)|说不准|无法定', clean_u))
        for ub in unspec:
            ig, in_n = ub['if_gross'], ub['if_net']
            g_res = ig['overage'] if ig['overage'] > 0 else ig['remaining']
            n_res = in_n['overage'] if in_n['overage'] > 0 else in_n['remaining']
            if not ({ig['used'], g_res, in_n['used'], n_res} <= nums_u):
                unspec_ok = False
                break
        if unspec_ok:
            return None
        rebuilt_u = '\n'.join(_format_unspecified_entity_answer(ub) for ub in unspec)
        pending_u = copy.deepcopy(response)
        pending_u['answer'] = rebuilt_u
        for k in ('citation_validation', 'answer_status', 'retrieved_evidence'):
            pending_u.pop(k, None)
        pending_u['sources'] = []
        updated_u = apply_guard(pending_u, repair_callback=None)
        updated_u['trace']['unspecified_ledger_reconciled'] = [ub['entity'] for ub in unspec]
        return updated_u

    if any(not isinstance(b.get('row_index'), int) or not isinstance(b.get('rule_index'), int) for b in bindings):
        return None

    raw_answer = str(response.get('answer') or '')
    current_sources = response.get('sources') or []
    answer = raw_answer
    # Translate display [k] back to provided_sources index space before checking/completing citations
    if provided and current_sources:
        def _src_id_key(sobj: dict) -> tuple:
            return (
                sobj.get('citation_source_id') or '',
                sobj.get('source_type'),
                sobj.get('source_id'),
                sobj.get('chunk_id'),
                sobj.get('evidence'),
            )
        prov_idx_map = {_src_id_key(ps): int(ps['index']) for ps in provided if isinstance(ps.get('index'), int)}
        disp_to_prov = {
            int(cs['index']): prov_idx_map[_src_id_key(cs)]
            for cs in current_sources
            if isinstance(cs.get('index'), int) and _src_id_key(cs) in prov_idx_map
        }
        if any(k != v for k, v in disp_to_prov.items()):
            def _to_prov_cite(m_c: re.Match) -> str:
                ns = [int(x) for x in re.findall(r'\d+', m_c.group(1))]
                if ns and all(x in disp_to_prov for x in ns):
                    return ''.join(f'[{disp_to_prov[x]}]' for x in ns)
                return m_c.group(0)
            answer = re.sub(r'[\[【]([\d,，、\s]+)[\]】]', _to_prov_cite, raw_answer)

    clean_ans = re.sub(r'\[\d+\]', '', answer)

    asks_used = bool(re.search(r'实际用|已用|用了|用掉|实占|净占|真正占|一共占|占了|占几|占多少|正式[^\n？?]{0,6}(?:占|用)|计费|咋算|怎么结|怎么算|进不进账', question or ''))
    asks_rem = bool(re.search(r'还剩|只剩|剩余|剩下|余下|还可用|可用|还能|余次|余几|余量|余额|有余|结余|谁余|差多少|差几|超余|名额|撑多久|撑几', question or ''))
    asks_over = bool(re.search(r'超额|超了|超出|超标|超限|超几|谁超|多几|多用|超没超|算没算超|有没有超|超余|正好', question or ''))
    asks_off = bool(re.search(r'备查|托管|寄存|寄[\u4e00-\u9fff]|暂存|代存|代看|代管|代转|另表|账外', question or ''))
    any_fee_asked = any(b.get('fee_asked') for b in bindings)
    any_id_asked = any(b.get('id_code_asked') for b in bindings)

    if not (asks_used or asks_rem or asks_over or asks_off or any_fee_asked or any_id_asked):
        return None

    needs_rebuild = False
    # Global contradiction: nonsensical "超余 = <used>" or claiming an existing sub-column is unlisted
    if re.search(r'超余\s*[=＝:：为是]\s*\d+', clean_ans):
        needs_rebuild = True
    if any(b.get('exempt_items') or b.get('net_ignored_items') for b in bindings) and re.search(
        r'未单独列(?:示|出)|没有单独列(?:示|出)|未单列|表内未列', clean_ans
    ):
        needs_rebuild = True

    cited_nums = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', answer)}
    allowed_ledger_idxs: set[int] = set()

    for b in bindings:
        r_idx, q_idx = b['row_index'], b['rule_index']
        off_r_idx = b.get('off_rule_index') or q_idx
        id_r_idx = b.get('id_rule_index') or q_idx
        rate_r_idx = b.get('rate_rule_index') or q_idx
        allowed_ledger_idxs.update({r_idx, q_idx, off_r_idx, id_r_idx, rate_r_idx})
        for eo in (b.get('external_off_ledger_rows') or ()):
            if isinstance(eo.get('source_index'), int):
                allowed_ledger_idxs.add(eo['source_index'])
        comp_map = (b.get('bound_rule') or {}).get('companion_clause_sources') or {}
        allowed_ledger_idxs.update(k for k in comp_map if isinstance(k, int))

        seg = _binding_segment(clean_ans, b, bindings)
        if not seg:
            needs_rebuild = True
            break
        seg_nums = [
            float(x) if '.' in x else int(x)
            for x in re.findall(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])', seg)
        ]
        used, rem, over, quota, p_val = b['used'], b['remaining'], b['overage'], b['quota'], b['primary_val']
        u = b['unit']

        # 0. Identifier column non-counting question check
        if b.get('id_code_asked'):
            if not re.search(r'定位|找格|找位|寻址|编码|代码|代号|不是[\u4e00-\u9fff]{0,4}数|不代表[\u4e00-\u9fff]{0,4}(?:数|枚数|张数)|不计|不算', clean_ans):
                needs_rebuild = True
                break

        # 1. Double-deduction or false "no exempt item" check on already_net, or missed deduction on gross_includes_exempt
        if b['mode'] == 'already_net' and b['net_ignored_items']:
            ig_sum = sum(v for _, v in b['net_ignored_items'])
            if ig_sum > 0:
                wrong_used = p_val - ig_sum
                wrong_rem = abs(quota - wrong_used)
                if wrong_used in seg_nums or (wrong_rem != over and wrong_rem != rem and wrong_rem in seg_nums):
                    needs_rebuild = True
                    break
                if re.search(r'无免计|没有免计', seg):
                    needs_rebuild = True
                    break
        elif b['mode'] == 'gross_includes_exempt' and b['exempt_items']:
            if re.search(rf'(?:自己占|实占|正式已用|实际占)\s*[为是：:=＝]?\s*{p_val}\s*{re.escape(u)}?', seg):
                needs_rebuild = True
                break

        # 2. Signed direction & mutual-exclusivity consistency:
        # Never report BOTH positive overage AND positive remainder for the same binding!
        if over > 0:
            if re.search(
                r'无法(?:确定|判断|核实|计算|得知)[^。；\n]{0,8}(?:是否)?超|未提及[^。\n]{0,16}超|'
                r'(?:未|没|不)超(?:额|定额|配额|额度|上限|标|出|量)?|没超过(?:规定)?(?:上限|定额|额度)|符合定额|未超\b|不用补|'
                r'(?:余量|剩余|还剩|还余)\s*[为是：:=＝]?\s*[1-9]\d*',
                seg,
            ):
                needs_rebuild = True
                break
            if (asks_over or asks_rem or b.get('fee_asked')) and not re.search(
                rf'(?:超额|超出|超量|超了|超|多用|多出|多)\s*(?:[=＝:：为是]|\d+\s*[-−]\s*\d+\s*=\s*)?\s*{over}\s*{re.escape(u)}?',
                seg,
            ):
                needs_rebuild = True
                break
            # Reject any wrong overage count like "超2张" when over == 4!
            wrong_overs = [
                int(m_wo) for m_wo in re.findall(rf'(?:超额|超出|超量|超了|超)\s*[=＝:：为是]?\s*(\d+)\s*{re.escape(u)}', seg)
                if int(m_wo) != over
            ]
            if wrong_overs:
                needs_rebuild = True
                break
        else:
            if re.search(r'(?<![不未没无])(?:已超额|(?:超额|超量|超了)\s*[=＝:：为是]?\s*[1-9]|超出定额|超过定额|差\s*[1-9]\d*\s*张)', seg):
                needs_rebuild = True
                break
            if asks_rem and rem not in seg_nums:
                needs_rebuild = True
                break
            if asks_rem:
                wrong_rems = [
                    int(m_wr) for m_wr in re.findall(rf'(?:余量|剩余(?:可用)?|还剩|还余|余)\s*[为是：:=＝]?\s*(\d+)\s*{re.escape(u)}', seg)
                    if int(m_wr) != rem
                ]
                if wrong_rems:
                    needs_rebuild = True
                    break

        if (asks_used or asks_rem or asks_over) and used not in seg_nums:
            needs_rebuild = True
            break

        ext_off_rows = b.get('external_off_ledger_rows') or []
        if ext_off_rows and b.get('asks_off_explicit') and not all(eo['val'] in seg_nums for eo in ext_off_rows):
            needs_rebuild = True
            break

        # 3. Fee rate checks
        if b.get('missing_fee_rate') and over > 0:
            has_refusal = bool(re.search(r'无法计算|不能(?:折成|算出|计算|确定)|未公布|未核定|待核定|无法折算|不能定|无法确定[^\n。]{0,8}(?:金额|款|钱|费)', seg + ' ' + clean_ans))
            fabricated_total = bool(
                re.search(r'金额可定|(?:超额款|超额费|应付|应缴|需补|需交)\s*[为是：:=＝]?\s*\d+(?:\.\d+)?\s*(?:元|万元)(?![/／每])', seg)
            )
            distractor_prices = [
                float(m_p) if '.' in m_p else int(m_p)
                for comp_clauses in comp_map.values()
                for c_txt in comp_clauses
                if re.search(r'零售|工本费|耗材|押金|售价', c_txt)
                and any(
                    tok in _norm_plain(question or '')
                    for tok in re.findall(r'[\u4e00-\u9fff]{2,4}', _norm_plain(c_txt))
                    if tok not in ('零售价', '每张', '每盒', '一张', '一盒', '售价', '单价')
                )
                for m_p in re.findall(r'(\d+(?:\.\d+)?)\s*(?:元|万元)', c_txt)
            ]
            missing_distractor_mention = bool(distractor_prices) and not all(dp in (
                [float(x) if '.' in x else int(x) for x in re.findall(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])', clean_ans)]
            ) for dp in distractor_prices)
            if not has_refusal or fabricated_total or missing_distractor_mention:
                needs_rebuild = True
                break
        elif b.get('fee_asked') and over == 0:
            if re.search(
                r'超额(?:金额|款)?无法(?:计算|确定)|(?:是否为零|是不是零)[^。；\n]{0,8}(?:无法|不能|说不准)|'
                r'(?:需补|应付|应缴|需缴|超额款|超额费)[^，,。；;\n]{0,14}[1-9]\d*(?:\.\d+)?\s*(?:元|万元)',
                seg + ' ' + clean_ans,
            ):
                needs_rebuild = True
                break
            if 0 not in seg_nums and not re.search(r'零元|0\s*元|无需补|不用补|不交超额|无需交', seg + ' ' + clean_ans):
                needs_rebuild = True
                break
        elif b.get('fee_asked') and b.get('rate_info') and over > 0 and b.get('overage_fee') is not None:
            if b['overage_fee'] not in seg_nums:
                needs_rebuild = True
                break
            wrong_fees = [
                int(m_wf) for m_wf in re.findall(r'(?:超额款|超额费|应付(?:超额款)?)\s*[为是：:=＝]?\s*(\d+)\s*元', seg)
                if int(m_wf) != b['overage_fee']
            ]
            if wrong_fees:
                needs_rebuild = True
                break

    if not needs_rebuild and any(b.get('missing_fee_rate') for b in bindings) and bool(cited_nums - allowed_ledger_idxs):
        needs_rebuild = True

    if not needs_rebuild:
        # Ensure every bound row/rule/companion citation is attached AND derived equations carry both [row_idx][rule_idx]!
        patched = answer.rstrip()
        changed_cites = False
        for b in bindings:
            r_i, q_i = b['row_index'], b['rule_index']
            if isinstance(r_i, int) and isinstance(q_i, int) and r_i != q_i:
                # Attach missing [r_i] or [q_i] to any sentence computing used/remaining/overage equations for this binding
                eq_vals = [str(b['used'])]
                if b['overage'] > 0:
                    eq_vals.append(str(b['overage']))
                else:
                    eq_vals.append(str(b['remaining']))
                sents_raw = re.split(r'([。！？!?\n]+)', patched)
                rejoined: list[str] = []
                for idx_s in range(0, len(sents_raw), 2):
                    s_body = sents_raw[idx_s]
                    s_sep = sents_raw[idx_s + 1] if idx_s + 1 < len(sents_raw) else ''
                    if s_body and re.search(r'\d+\s*[-−×*]\s*\d+\s*=\s*(?:' + '|'.join(map(re.escape, eq_vals)) + r')(?!\d)', s_body):
                        s_cites = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', s_body)}
                        for need_c in (r_i, q_i):
                            if need_c not in s_cites:
                                s_body = s_body + f'[{need_c}]'
                                changed_cites = True
                    rejoined.append(s_body + s_sep)
                patched = ''.join(rejoined)

        # Clarify ambiguous "主列...，已扣除免计..." on gross_includes_exempt AND deduplicate adjacent [k][k]
        for b in bindings:
            if b.get('mode') == 'gross_includes_exempt':
                clarified = re.sub(
                    r'(主列[^，,。；;\n]{0,12}[，,])\s*已扣除(免计[^，,。；;\n]{1,12}?)(?=(?:\[\s*\d+\s*\])*\s*[，,]\s*(?:正式|实占|实际))',
                    r'\1扣除\2后',
                    patched,
                )
                if clarified != patched:
                    patched = clarified
                    changed_cites = True
        deduped_cites = re.sub(r'(\[\s*\d+\s*\])(?:\s*\1)+', r'\1', patched)
        if deduped_cites != patched:
            patched = deduped_cites
            changed_cites = True

        cited_after = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', patched)}
        required_pairs: list[tuple[int, str]] = []
        for b in bindings:
            for req_i in (b['row_index'], b['rule_index']):
                if isinstance(req_i, int) and all(x[0] != req_i for x in required_pairs):
                    required_pairs.append((req_i, 'core'))
            if (b.get('external_off_ledger_rows') or b.get('off_ledger_items')) and re.search(r'账外|另表|寄存|托管|代存|代看|备查|不加|不增减|不计', clean_ans):
                for eo in (b.get('external_off_ledger_rows') or ()):
                    if isinstance(eo.get('source_index'), int) and all(x[0] != eo['source_index'] for x in required_pairs):
                        required_pairs.append((eo['source_index'], 'off'))
                if isinstance(b.get('off_rule_index'), int) and all(x[0] != b['off_rule_index'] for x in required_pairs):
                    required_pairs.append((b['off_rule_index'], 'off'))
            if b.get('id_code_asked') and isinstance(b.get('id_rule_index'), int) and all(x[0] != b['id_rule_index'] for x in required_pairs):
                required_pairs.append((b['id_rule_index'], 'id_code'))
            if b.get('missing_fee_rate') and isinstance(b.get('rate_rule_index'), int) and all(x[0] != b['rate_rule_index'] for x in required_pairs):
                required_pairs.append((b['rate_rule_index'], 'fee'))
            elif b.get('fee_asked') and b.get('rate_info') and isinstance(b['rate_info'].get('source_index'), int):
                ri_i = b['rate_info']['source_index']
                if all(x[0] != ri_i for x in required_pairs):
                    required_pairs.append((ri_i, 'fee'))

        missing_pairs = [(idx, role) for idx, role in required_pairs if idx not in cited_after]
        if not missing_pairs and not changed_cites:
            return None
        for m_idx, m_role in missing_pairs:
            tag_s = f'[{m_idx}]'
            role_pat = {
                'off': r'([^。！？!?\n]*(?:账外|另表|寄存|托管|暂存|代存|代看|备查|不加不减|既不加也不减|不增减)[^。！？!?\n]*)([。！？!?]|$)',
                'fee': r'([^。！？!?\n]*(?:单价|费率|超额款|超额费|无法计算|不能确定|元)[^。！？!?\n]*)([。！？!?]|$)',
                'id_code': r'([^。！？!?\n]*(?:定位|找格|寻址|编码|代码|代号|架号|格号|仓格|库格|桩位|浮筒)[^。！？!?\n]*)([。！？!?]|$)',
            }.get(m_role)
            if role_pat and re.search(role_pat, patched):
                patched = re.sub(role_pat, lambda m_hit: m_hit.group(1) + tag_s + m_hit.group(2), patched, count=1)
            elif patched.endswith(('。', '！', '？')):
                patched = patched[:-1] + tag_s + patched[-1]
            else:
                patched = patched + tag_s
        pending = copy.deepcopy(response)
        pending['answer'] = patched
        for k in ('citation_validation', 'answer_status', 'retrieved_evidence'):
            pending.pop(k, None)
        pending['sources'] = []
        updated = apply_guard(pending, repair_callback=None)
        updated['trace']['cross_source_citation_completed'] = [idx for idx, _ in missing_pairs]
        return updated

    rebuilt = '\n'.join(_format_bound_entity_answer(b, question) for b in bindings)
    pending = copy.deepcopy(response)
    pending['answer'] = rebuilt
    for k in ('citation_validation', 'answer_status', 'retrieved_evidence'):
        pending.pop(k, None)
    pending['sources'] = []
    updated = apply_guard(pending, repair_callback=None)
    updated['trace']['cross_source_ledger_reconciled'] = {
        'entities': [
            {
                'entity': b['entity'],
                'item': b.get('item_label') or '',
                'mode': b['mode'],
                'used': b['used'],
                'quota': b['quota'],
                'remaining': b['remaining'],
                'overage': b['overage'],
                'missing_fee_rate': b['missing_fee_rate'],
            }
            for b in bindings
        ]
    }
    return updated


def reconcile_remainder_arithmetic(question: str, response: dict) -> dict:
    finish_reason = response.get('trace', {}).get('finish_reason', 'stop')
    if finish_reason in ('stop', 'length'):
        cross_fixed = _reconcile_cross_source_ledger(question, response)
        if cross_fixed is not None:
            return cross_fixed
    if not _REMAINDER_Q.search(str(question or '')):
        return response
    if finish_reason not in ('stop', 'length'):
        return response
    answer = str(response.get('answer') or '')
    if not answer or not _STATED_NO_DEDUCT.search(answer):
        return response

    q_plain = _norm_plain(question)
    candidates = []
    embedded_candidates = []
    for src in response.get('provided_sources') or ():
        ev = str(src.get('evidence', ''))
        for tbl in parse_markdown_tables(ev) + parse_document_kv_tables(ev):
            headers = tbl['headers']
            init_cols = [i for i, h in enumerate(headers) if _INIT_HDR.search(h)]
            used_cols = [i for i, h in enumerate(headers) if _USED_HDR.search(h)]
            ign_cols = [i for i, h in enumerate(headers) if _NON_DEDUCT_HDR.search(h)]
            note_cols = [i for i, h in enumerate(headers) if _NOTE_HDR.search(h)]
            if len(init_cols) != 1 or len(used_cols) != 1:
                continue
            i_col, u_col = init_cols[0], used_cols[0]
            key_cols = [i for i in range(len(headers)) if i not in (i_col, u_col, *ign_cols)]
            for row in tbl['rows']:
                cells = [_strip_formula_suffix(c) for c in row['cells']]
                if not any(len(_norm_plain(cells[k])) >= 2 and _norm_plain(cells[k]) in q_plain for k in key_cols):
                    continue
                try:
                    a_val = int(re.findall(r'\d+', cells[i_col])[0])
                    b_val = int(re.findall(r'\d+', cells[u_col])[0])
                    c_vals = [int(re.findall(r'\d+', cells[c])[0]) for c in ign_cols if re.findall(r'\d+', cells[c])]
                except (IndexError, ValueError):
                    continue
                emb_match = None
                for nc in note_cols:
                    m = _EMBEDDED_EXCLUDED.search(cells[nc])
                    if m:
                        emb_match = int(m.group(1))
                        break
                if emb_match is not None and a_val >= b_val >= emb_match > 0:
                    embedded_candidates.append((a_val, b_val, emb_match))
                elif a_val >= b_val >= 0:
                    candidates.append((a_val, b_val, c_vals))

    if len(embedded_candidates) == 1 and not candidates:
        a_val, b_val, emb_c = embedded_candidates[0]
        actual_used = b_val - emb_c
        expected_rem = a_val - actual_used
        naive_rem = a_val - b_val
        new_answer = answer
        changed = False
        used_pats = [
            re.compile(rf'(实际计入[^。；\n]{{0,18}}?(?:是|为)\s*){b_val}(?=\s*{_COUNT_UNIT})'),
            re.compile(rf'(已用(?:天数|次数)[^。；\n]{{0,8}}?(?:是|为)\s*){b_val}(?=\s*{_COUNT_UNIT})'),
        ]
        for up in used_pats:
            if up.search(new_answer):
                new_answer = up.sub(rf'\g<1>{actual_used}', new_answer)
                changed = True
        if re.search(rf'{a_val}\s*[-−]\s*{b_val}\s*=\s*{naive_rem}(?!\d)', new_answer):
            new_answer = re.sub(
                rf'{a_val}\s*[-−]\s*{b_val}\s*=\s*{naive_rem}(?!\d)',
                f'{a_val} - {actual_used} = {expected_rem}',
                new_answer,
            )
            changed = True
        if re.search(rf'((?:真正)?(?:还剩|剩余|剩下)\s*){naive_rem}(?=\s*{_COUNT_UNIT})', new_answer):
            new_answer = re.sub(
                rf'((?:真正)?(?:还剩|剩余|剩下)\s*){naive_rem}(?=\s*{_COUNT_UNIT})',
                rf'\g<1>{expected_rem}',
                new_answer,
            )
            changed = True
        if not changed:
            return response
        out = copy.deepcopy(response)
        out['answer'] = new_answer
        raw = out.get('trace', {}).get('answer_before_citation_guard')
        if isinstance(raw, str):
            for up in used_pats:
                raw = up.sub(rf'\g<1>{actual_used}', raw)
            raw = re.sub(rf'{a_val}\s*[-−]\s*{b_val}\s*=\s*{naive_rem}(?!\d)', f'{a_val} - {actual_used} = {expected_rem}', raw)
            raw = re.sub(rf'((?:真正)?(?:还剩|剩余|剩下)\s*){naive_rem}(?=\s*{_COUNT_UNIT})', rf'\g<1>{expected_rem}', raw)
            out['trace']['answer_before_citation_guard'] = raw
        out['trace']['remainder_arithmetic_reconciled'] = {
            'initial': a_val, 'stated_used': b_val, 'excluded_embedded': emb_c, 'actual_used': actual_used, 'remainder': expected_rem,
        }
        return out

    if finish_reason != 'stop' or len(candidates) != 1:
        return response
    a_val, b_val, c_vals = candidates[0]
    expected = a_val - b_val

    patterns = [
        re.compile(rf'(?<!\d){a_val}\s*\+\s*{b_val}\s*=\s*{a_val + b_val}(?!\d)'),
    ]
    for c_val in c_vals:
        if c_val > 0:
            patterns.append(re.compile(rf'(?<!\d){a_val}\s*[-−]\s*{b_val}\s*\+\s*{c_val}\s*=\s*{a_val - b_val + c_val}(?!\d)'))
            patterns.append(re.compile(rf'(?<!\d){a_val}\s*[-−]\s*{b_val}\s*[-−]\s*{c_val}\s*=\s*{a_val - b_val - c_val}(?!\d)'))

    replacement_str = f'{a_val} - {b_val} = {expected}'
    new_answer = answer
    changed = False
    for pat in patterns:
        if pat.search(new_answer):
            new_answer = pat.sub(replacement_str, new_answer)
            changed = True
    prose_fixes = []
    for c_val in c_vals:
        if c_val > 0:
            wrong_sum = a_val - b_val + c_val
            if wrong_sum != expected:
                p_pat = re.compile(rf'((?:还剩|剩余|剩下)\s*){wrong_sum}(?=\s*{_COUNT_UNIT})')
                if p_pat.search(new_answer):
                    new_answer = p_pat.sub(rf'\g<1>{expected}', new_answer)
                    prose_fixes.append((p_pat, rf'\g<1>{expected}'))
                    changed = True
    if not changed:
        return response

    out = copy.deepcopy(response)
    out['answer'] = new_answer
    raw = out.get('trace', {}).get('answer_before_citation_guard')
    if isinstance(raw, str):
        for pat in patterns:
            raw = pat.sub(replacement_str, raw)
        for p_pat, rep in prose_fixes:
            raw = p_pat.sub(rep, raw)
        out['trace']['answer_before_citation_guard'] = raw
    out['trace']['remainder_arithmetic_reconciled'] = {
        'initial': a_val, 'deducted': b_val, 'remainder': expected,
    }
    return out
