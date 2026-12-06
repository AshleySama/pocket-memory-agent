# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Check that a short, verbatim selection can express the kind of answer requested."""
from __future__ import annotations

import re


_TOTAL = re.compile(
    r'一共|总共|共计|合计|总计|累计|加起来|加在一起|加一块|合起来|合一块|汇总|总和|相差|相减|相加|差额|差几|差多少|平均(?:数|值)|平均每|实际计入|实际用|真正占用|'
    r'(?:真正)?(?:(?:还|只|尚)(?:能|可|会|够)?(?:剩|余|留|空|压着)|还剩|只剩|剩余|剩下|余下|空余|空出|富余|多出|还能用|还能撑|还可用|可用|还能坐|坐得下|容得下|装得下|放得下|够不够坐|够坐吗|手里还剩|手上还剩|手头还剩|库里还剩)(?:几|多少|多久|吗|[?？])|'
    r'(?:刨掉|刨去|扣掉|扣除|减去|去掉|除掉|除去)[^。？?\n]{0,16}?(?:还|只|尚|净|实)?(?:压着|剩(?:下)?|余(?:下)?|留(?:着)?|有)(?:多少|几)|'
    r'(?:照|按)[^。？?\n]{1,24}?(?:算|折算|核算)|算上[^。？?\n]{1,20}?(?:一共|总共|还有|还剩|手里还剩|手上还剩|要做|多少|几)|'
    r'(?:该|应|能|可|得|要|待)(?:给[^。？?\n]{0,8}?)?(?:结|结算|结清|付|支付|给|发|发放|拿|领|报|报销|退|补)[^。？?\n]{0,12}?(?:多少|几)|能结清吗|够结吗|结得清吗|'
    r'(?:分出去|支走|用去|核销|发出去|送签|送过签|领去|拆用)[^。？?\n]{0,12}?后(?:净留|还留|尚留|实留|剩|余)(?:几|多少)|'
    r'(?:再|要是|如果|假如|若|把)?(?:多|少|先|又|再|新|额外|刚)?(?:请掉?|休掉?|用掉?|花掉?|扣掉?|减掉?|除去|刨去|领走?|拿走?|借走?|借出|发出|发掉|分出去|支走|退回|退掉|补订|加订|加印|追加|加上|补上|算进|算入)[^。？?\n]{0,12}?(?:\d+|[一二两三四五六七八九十半]+)\s*[\u4e00-\u9fff]{1,4}|'
    r'(?:比例|比率|占比|[\u3400-\u9fff]{1,3}率)(?:是|为|有|到底|大约|大概|约为|约)?(?:多少|多高|几成|如何)'
)
_UNIT_RATE_QUESTION_RE = re.compile(
    r'每(?:人)?(?:每)?(?:个|段|街段|天|日|出差日|次|趟|单|件|份|页|张|块|册|套|箱|盒|台|小时|课时|学时|米|公里|千米|批|场|项|人份|班|点|户|栋|间|座|盘|袋|瓶|支|只|幅|卷|根)'
    r'|单价|费率|(?:收费|补贴|补助|津贴|餐补|报销|计费|结算|发放|劳务费|打样费|工本费)标准(?:是|为)?(?:多少|几|啥|什么)'
)
_INSTANCE_SCOPE_IN_QUESTION_RE = re.compile(
    r'一共|总共|共计|合计|总计|这(?:一)?(?:趟|回|次|单|批|笔|场)|那(?:一)?(?:趟|回|次|单|批|场)|本(?:次|趟|单|批)|'
    r'(?:\d+|[一二两三四五六七八九十]+)\s*(?:个)?(?:段|街段|天|日|出差日|次|趟|单|件|份|页|张|块|册|套|箱|盒|台|小时|课时)'
)
_UNIT_RATE_SENTENCE_RE = re.compile(
    r'每(?:人)?(?:每)?[\u4e00-\u9fff]{1,6}?\s*\d+(?:\.\d+)?\s*(?:元|块|万元)'
    r'|\d+(?:\.\d+)?\s*(?:元|块)\s*/\s*[\u4e00-\u9fff]{1,6}'
    r'|按(?:实际)?[^。；;\n]{1,18}?(?:数|量|天数|次数|时数|段数|件数|份数|页数|里程|面积)(?:结算|计发|计算|计付|核发|发放|补贴|补助|报销|收费|计酬|给付)'
)
_GENERIC_QUERY_WORDS = {
    '请问', '多少', '多少钱', '多少元', '几个', '几段', '几天', '几份', '几张', '几块', '怎么', '如何',
    '按照', '咱们', '我们', '公司', '办法', '规定', '标准', '规矩', '制度', '说明', '纪要', '手账',
    '外勤', '补贴', '补助', '津贴', '餐补', '费用', '金额', '报销', '结算', '该结', '应结', '该给',
    '这回', '这次', '这趟', '那趟', '这单', '这批', '来跑', '去跑', '复核', '实际', '走访',
}
_ASK_QUANTITY = re.compile(
    r'(?:多少|几)(?:个)?(倍|元|万元|亿元|块钱|块|公里|千米|米|公斤|千克|克|毫升|升|杯|人份|份|台|件|单|人|名|位|座|座位|席|间|场|节|堂|趟|班|列|天|小时|机时|学时|课时|时数|钟头|分钟|秒|次|项|册|本|页|支|瓶|袋|盒|箱|包|张|贴|券|票|管|株|条|折|片|把|只|块|组|辆|盘|格)'
)
_ASK_COUNT_FIELD = re.compile(
    r'(?:片数|次数|支数|管数|株数|天数|人数|人份|份数|单数|件数|数量|数额|金额|费用|电费|补贴|余次|超额|超了|时差|偏差|偏移|横移|湿偏|温偏|机时|学时|课时|时数|格数)[^。？?\n]{0,10}(?:多少|几|多久)'
)
_NUMBER = r'(?:\d+(?:[.,]\d+)*|[〇零一二两三四五六七八九十百千万亿]+)'
_DEPENDS = re.compile(r'^(?:及后|此后|随后|其后|继而|进而|因此|因而|由此|从而|最终|最后|故而|这也|该事件|这件事)')
_DEFINITION = re.compile(r'指的是什么|指什么|是指什么|是什么|什么意思|如何定义')
_WAIVER = re.compile(r'无需|无须|不需要|不必|不用|不要求|免于|免[交缴收付审]|不收取|可以不')
_FULL_COUNT_NUM_TOKEN = (
    r'(?<![\d零〇一二两三四五六七八九十百千万.])(?:\d+|[一二两三四五六七八九十百]+)(?![\d零〇一二两三四五六七八九十百千万.])'
)
_LIST_HEAD_NOUNS = (
    r'(?:习惯|原则|要点|措施|步骤|事项|要求|规则|守则|准则|规矩|规定|条款|条文|'
    r'流程|工序|动作|环节|阶段|维度|要素|特征|特点|优势|缺点|问题|风险|任务|目标|'
    r'方法|办法|方式|做法|标准|条件|原因|理由|禁忌|纪律|重点|关键点|注意事项)'
)
_LIST_EXPLICIT_HEAD_UNIT = (
    r'(?:件事|(?:(?:个|条|项|步|点|大|种|类|道|款)\s*)?(?:核心|关键|主要|基本|具体|重要|日常|现行|全部|所有)?'
    + _LIST_HEAD_NOUNS
    + r')'
)
_SINGLE_ATTR_AFTER_WHAT_PAT = (
    r'\s*(?:材质|材料|颜色|底色|色号|尺寸|规格|型号|重量|厚度|长度|宽度|高度|温度|湿度|'
    r'价格|单价|金额|费率|补贴|时间|时刻|日期|地点|位置|地方|人|人员|部门|岗位|意思|含义|编号|代号)'
)
_LIST_QUERY_TAIL_PAT = (
    r'(?:是什么(?!' + _SINGLE_ATTR_AFTER_WHAT_PAT + r')|是啥|为哪些|有哪些|包括(?:什么|哪些)|'
    r'分别(?:是|为|怎么|如何|说|讲|写)|都(?:是什么|是啥|有哪些|说|讲|列|写|告诉)|'
    r'说(?:一)?下|说说|讲(?:一)?下|讲讲|列(?:一)?下|列出|列举|写出来|告诉我)'
)
_PLURAL_COUNTED_LIST_RE = re.compile(
    r'哪\s*(' + _FULL_COUNT_NUM_TOKEN + r')\s*'
    r'(?:个|条|项|点|步|种|件|样|张|类|大|方面|习惯|原则|要点|措施|步骤|原因|条件|要求|规则|阶段|环节|维度|要素|特征|特点|优势|缺点|问题|风险|任务|目标|核心|关键)(?!字|词)'
    r'(?!\s*(?:之间|中间|里|中|内|上|下)的)'
)
_NATURAL_COUNTED_HEAD_SUFFIX_RE = re.compile(
    r'(?<![第这那前头后最其每共满超少多余过足够齐到于])(' + _FULL_COUNT_NUM_TOKEN + r')\s*'
    + _LIST_EXPLICIT_HEAD_UNIT
    + r'(?!字|词)(?!\s*(?:之间|中间|里|中|内|上|下|前|后)?的\s*[\u4e00-\u9fff])'
    + r'[^。？?；;\n]{0,8}?'
    + _LIST_QUERY_TAIL_PAT
)
_NATURAL_COUNTED_BARE_SUFFIX_RE = re.compile(
    r'(?<![第这那前头后最其每共满超少多余过足够齐到于])(' + _FULL_COUNT_NUM_TOKEN + r')\s*'
    r'(?:条|项|步)(?!字|词)'
    r'(?=\s*(?:分别|各自|各|都|全|全部|具体|到底|究竟)?\s*(?:是什么|是啥|为哪些|有哪些|包括|怎么|如何|说|讲|列|写|告诉|介绍))'
    r'\s*(?:分别|各自|各|都|全|全部|具体|到底|究竟)?\s*'
    + _LIST_QUERY_TAIL_PAT
)
_NATURAL_COUNTED_LIST_PREFIX_RE = re.compile(
    r'(?:列出|列举|列一下|说下|说一下|说说|讲下|讲一下|讲讲|写出|写一下|写出来|告诉我|介绍(?:一下)?)'
    r'[^，,。？?；;\n]{0,14}?'
    r'(?<![第这那前头后最其每共满超少多余过足够齐到于])(' + _FULL_COUNT_NUM_TOKEN + r')\s*'
    r'(?:' + _LIST_EXPLICIT_HEAD_UNIT + r'|(?:条|项|步)(?=\s*(?:[，,。？?！!；;\s]|$)))'
    r'(?!字|词)'
)
_LIST_ITEM_LINE_RE = re.compile(
    r'^\s*(?:'
    r'\d+(?:\.(?!\d)|[．、\)）])\s*'
    r'|[（(]\d+[）)]\s*'
    r'|[一二三四五六七八九十]+[、\.．\)）]\s*'
    r'|[（(][一二三四五六七八九十]+[）)]\s*'
    r'|[①②③④⑤⑥⑦⑧⑨⑩]\s*'
    r'|[-*•·]\s+'
    r')'
)
_SINGLE_ORDINAL_ITEM_RE = re.compile(
    r'第\s*(?:\d+|[零〇一二三四五六七八九十百]+)\s*(?:条|项|步|点|个|件|种|类|道|款|阶段|环节)'
)
_ANY_ONE_LIST_RE = re.compile(r'任选一|任意一|随便(?:说|举|挑|选)一|举一个|举一例|说一条即可|挑一条')
_COUNT_ONLY_LIST_RE = re.compile(
    r'(?:一共|总共|共计|共有|有)\s*(?:几|多少)\s*(?:条|项|步|点|个|件事|件|种|类)'
)
_LIST_STOP_BIGRAMS = {
    '请问', '怎么', '如何', '什么', '哪些', '哪几', '要做', '要做', '需要', '应该', '应当', '可以',
    '这个', '那个', '这套', '那套', '这里', '那里', '时候', '处理', '操作', '注意', '事项', '要点',
    '步骤', '清单', '要求', '内容', '具体', '分别', '各自', '以及', '还有', '还是', '如果', '要是',
    '的话', '回来', '时候', '进行', '完成', '一下', '一起', '一下', '一个', '一只', '一条', '一项',
}


def requested_counted_list_size(question: str) -> int | None:
    """Return requested item count (>= 2) for plural counted list queries after checking full numerals, ordinals, and headwords."""
    from ..ledger_semantics import parse_cn_number
    q = str(question or '').strip()
    m = _PLURAL_COUNTED_LIST_RE.search(q)
    if not m and not re.search(r'(?:只|仅)(?:管|问|看|做|说|挑)|其中', q):
        m = (
            _NATURAL_COUNTED_HEAD_SUFFIX_RE.search(q)
            or _NATURAL_COUNTED_BARE_SUFFIX_RE.search(q)
            or _NATURAL_COUNTED_LIST_PREFIX_RE.search(q)
        )
    if not m:
        return None
    val = parse_cn_number(m.group(1))
    if val is None:
        return None
    iv = int(val)
    return iv if iv >= 2 else None


def extract_list_items(text: str) -> list[str]:
    """Extract distinct numbered/bulleted list items from text in reading order."""
    raw = str(text or '')
    if not raw.strip():
        return []
    line_items = [ln.strip() for ln in raw.splitlines() if _LIST_ITEM_LINE_RE.match(ln)]
    if len(line_items) >= 2:
        return line_items
    sent_items = [seg.strip() for seg in re.split(r'[。！？!?\r\n]+', raw) if _LIST_ITEM_LINE_RE.match(seg)]
    return sent_items if len(sent_items) > len(line_items) else line_items


def passage_has_multiline_list(text: str) -> bool:
    return len(extract_list_items(text)) >= 2


def _cjk_bigrams_and_ascii(text: str) -> set[str]:
    toks: set[str] = set()
    for seg in re.findall(r'[\u4e00-\u9fff]+|[A-Za-z0-9]{2,}', str(text or '')):
        if seg.isascii():
            toks.add(seg.casefold())
        else:
            for i in range(len(seg) - 1):
                bg = seg[i:i + 2]
                if bg not in _LIST_STOP_BIGRAMS and not re.search(r'[的了吗呢吧呀啊哪谁啥这那我你他她得要该把在从到是和与及就都也]', bg):
                    toks.add(bg)
    return toks


def classify_list_request(question: str, staged_texts: list[str] | None = None) -> dict:
    """Distinguish whole-list (counted/open), single-item, subset, count-only, or any-one intent structurally."""
    q = str(question or '').strip()
    if _ANY_ONE_LIST_RE.search(q):
        return {'kind': 'any_one_example', 'requested_n': 1}
    if _COUNT_ONLY_LIST_RE.search(q) and not re.search(r'哪|什么|啥|怎么|如何|列出|列举|分别', q):
        return {'kind': 'count_only', 'requested_n': None}
    req_n = requested_counted_list_size(q)
    if req_n is not None:
        return {'kind': 'whole_list_counted', 'requested_n': req_n}
    if _SINGLE_ORDINAL_ITEM_RE.search(q):
        return {'kind': 'single_item', 'requested_n': 1}
    if re.search(
        r'(?:做|干|弄|查|核|收|交|办|注意|准备|带|留)些(?:啥|什么)|都(?:得|要|需|该)(?:做|干|弄|查|核|收|交|办)?(?:啥|什么)|哪些|哪几|列出|列举|从头到尾|全套|整套',
        q,
    ):
        return {'kind': 'whole_list_open', 'requested_n': None}
    # A specific conditional scenario ("正好碰上盘点呢？" / "要是没电了呢？") targets one applicable rule, not a whole list
    if re.search(r'碰上|遇到|赶上|恰逢|如果|要是|假如|万一|的话', q):
        return {'kind': 'single_item', 'requested_n': 1}

    # Structurally inspect whether the question narrows to 1 or a proper subset of items in the best-matching list block
    blocks = [str(t or '') for t in (staged_texts or ()) if passage_has_multiline_list(str(t or ''))]
    if not blocks:
        if re.search(r'哪些|哪几|列出|列举', q):
            return {'kind': 'whole_list_open', 'requested_n': None}
        return {'kind': 'none', 'requested_n': None}

    q_toks = _cjk_bigrams_and_ascii(q)
    best_block = max(blocks, key=lambda b: len(q_toks & _cjk_bigrams_and_ascii(b)))
    items = extract_list_items(best_block)
    if len(items) < 2:
        return {'kind': 'none', 'requested_n': None}
    non_list_lines = [ln for ln in best_block.splitlines() if ln.strip() and not _LIST_ITEM_LINE_RE.match(ln)]
    header_toks = _cjk_bigrams_and_ascii('\n'.join(non_list_lines))
    item_tok_sets = [_cjk_bigrams_and_ascii(it) for it in items]
    tok_item_freq: dict[str, int] = {}
    for ts in item_tok_sets:
        for tok in ts:
            tok_item_freq[tok] = tok_item_freq.get(tok, 0) + 1

    # A token uniquely discriminates an item only if it is absent from list headers AND appears in exactly 1 item
    narrowed_indices = []
    for idx, ts in enumerate(item_tok_sets, 1):
        unique_hits = [
            tok for tok in (q_toks & ts)
            if tok not in header_toks and tok_item_freq.get(tok, 0) == 1
        ]
        if unique_hits:
            narrowed_indices.append(idx)

    if len(narrowed_indices) == 1 and not re.search(r'哪些|哪几|全部|所有|完整|列出|列举', q):
        return {'kind': 'single_item', 'requested_n': 1, 'matched_indices': narrowed_indices}
    if 2 <= len(narrowed_indices) < len(items) and not re.search(r'全部|所有|完整', q):
        return {'kind': 'subset_items', 'requested_n': len(narrowed_indices), 'matched_indices': narrowed_indices}
    if not narrowed_indices and needs_calculation(q):
        return {'kind': 'none', 'requested_n': None}
    return {'kind': 'whole_list_open', 'requested_n': None}


def _clean_place(pl: str) -> str:
    cleaned = re.sub(r'^(?:前\s*)?(?:送至|送到|还至|交到|交至|改送|改到|改在|在|到|至|去|送|交|还)\s*', '', (pl or '').strip())
    cleaned = re.sub(
        r'(?:双人签收|当面签收|当面核件|当面点收|定点交接|定点碰头|定点办理|定点签收|固定时点|固定时刻|固定|定点|每日|每天|交给[\u4e00-\u9fff]{2,4}|签收|登记|核验|核件|归档|封存|办理|交接|接收|碰头)$',
        '',
        cleaned,
    )
    return cleaned.strip()


def parse_any_month_day(text: str) -> tuple[str | None, int, int, str] | None:
    from ..ledger_semantics import parse_cn_number
    m = re.search(
        r'(?:(\d{4})\s*年)?\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*月\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*[日号]',
        text or '',
    )
    if not m:
        return None
    y_s, m_raw, d_raw = m.groups()
    mv = parse_cn_number(m_raw)
    dv = parse_cn_number(d_raw)
    if mv is None or dv is None:
        return None
    return y_s, int(mv), int(dv), m.group(0)


def _classify_time_qualifier(clause: str, clock_str: str) -> tuple[str, str]:
    """Return (qual_kind, rendered_time_expr) preserving exact fixed-time vs before vs latest semantics."""
    m = re.search(
        rf'(不得晚于|不得迟于|不晚于|不迟于|最晚|最迟|固定|定点|每日|每天|应在|须在|于)?\s*(?:固定|定点|每日|每天)?\s*{re.escape(clock_str)}\s*(前|之前|以前)?',
        clause or '',
    )
    if not m:
        return 'at', clock_str
    pre = m.group(1) or ''
    suf = m.group(2) or ''
    if pre in ('最晚', '最迟'):
        return 'latest', f'{pre}{clock_str}'
    if pre in ('不得晚于', '不得迟于', '不晚于', '不迟于'):
        return 'latest', f'最迟{clock_str}'
    if suf in ('前', '之前', '以前'):
        return 'before', f'{clock_str}前'
    if (
        pre in ('每日', '每天', '固定', '定点')
        or re.search(rf'(?:每日|每天|固定|定点)\s*{re.escape(clock_str)}', clause or '')
        or re.search(r'固定时点|固定时刻|定点(?:交接|碰头|办理|签收)|碰头', clause or '')
    ):
        lbl = '固定' if (pre == '固定' or '固定' in (clause or '')) else '每日'
        return 'daily_fixed', f'{lbl}{clock_str}'
    return 'at', clock_str


def _extract_place_from_clause(clause: str, clock_str: str) -> str:
    if clock_str:
        wo_time = re.sub(
            rf'(?:不得晚于|不得迟于|不晚于|不迟于|最晚|最迟|固定|定点|每日|每天|当日|当天)?\s*(?:当日|当天|每日|每天|固定|定点)?\s*{re.escape(clock_str)}\s*(?:前|之前|以前)?',
            ' ',
            clause or '',
        )
    else:
        wo_time = clause or ''
    for pat in (
        r'(?:改送|送至|送到|还至|交到|交至|改至|改到|改在|在|到|去)\s*(?:送至|送到|交到|交至|还至|交|送|还)?\s*([\u4e00-\u9fff]{2,10}?)(?:双人签收|当面签收|当面核件|当面点收|定点交接|定点碰头|定点办理|定点签收|固定时点|固定时刻|固定|定点|每日|每天|最晚|最迟|交给|签收|登记|核验|核件|归档|封存|办理|交接|接收|碰头|[，,。；;\s]|$)',
        r'(?:改送|送|交|还)\s*([\u4e00-\u9fff]{1,8}(?:台|柜|间|窗|室|库|处|站|区|架|匣|亭|口|旁|侧|廊|桥|门|楼|馆|厅|场|院|点|段|港|渡|坪))(?:[，,。；;\s]|$)',
    ):
        mp = re.search(pat, wo_time)
        if mp:
            cand = _clean_place(mp.group(1))
            if len(cand) >= 2 and not re.match(r'^(?:原处|原地|原章|原约|当班|值班|当日|当天|同日|次日)', cand):
                return cand
    return ''


def extract_cutover_notice(ev_text: str) -> dict | None:
    """Parse effective-date schedule amendment notices regardless of Chinese/Arabic dates, sentence order, or issue timestamps."""
    from ..ledger_semantics import parse_cn_number
    raw = str(ev_text or '')
    date_tok = r'(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*月\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*[日号]'
    eff_m = re.search(
        r'(?:自\s*)?(?:(\d{4})\s*年)?\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*月\s*(\d{1,2}|[一二三四五六七八九十]{1,3})\s*[日号](?:当天|当日)?(?:\s*起\s*(?:生效|施行|执行)?|\s*(?:生效|施行|执行))',
        raw,
    )
    if not eff_m:
        return None
    ny_s, nm_raw, nd_raw = eff_m.groups()
    nm_v = parse_cn_number(nm_raw)
    nd_v = parse_cn_number(nd_raw)
    if nm_v is None or nd_v is None:
        return None
    nm_i, nd_i = int(nm_v), int(nd_v)

    iss_m = re.search(
        rf'({date_tok})(?:\s*\d{{1,2}}:\d{{2}})?\s*(?:签发|印发|发布)|(?:签发|印发)(?:日期|时间)?[为是：:]\s*(?:\d{{4}}年)?({date_tok})',
        raw,
    )
    issue_dt = ''
    if iss_m:
        raw_iss = (iss_m.group(1) or iss_m.group(2) or '').strip()
        p_iss = parse_any_month_day(raw_iss)
        issue_dt = f'{p_iss[1]}月{p_iss[2]}日' if p_iss else raw_iss

    mod_verb_re = re.compile(r'只调整|仅调整|只变更|仅变更|只修改|仅修改|只改动|仅改动|只改|仅改|只换|仅换|仅将|只将|改在|改为|改到|改至|改送|调整为|变更为')
    if not re.search(r'生效|施行|执行|取代|废止|其余.*照原', raw) and not mod_verb_re.search(raw):
        return None
    subj_name = ''
    clock_str = ''
    place_str = ''
    qual_kind = 'at'
    time_expr = ''
    change_sentences: list[str] = []
    extra_conditions: list[str] = []

    for sent_m in re.finditer(r'[^。！？!?\n]+[。！？!?]?', raw):
        sent = sent_m.group().strip()
        if not sent or re.match(r'^(?:其余|其他|未列明)', sent):
            continue
        # Strip issue-event timestamps (e.g. "2月7日09:05签发") so issue clock is never confused with execution deadline
        sent_no_issue = re.sub(
            rf'(?:于\s*)?(?:\d{{4}}年)?{date_tok}(?:\s*\d{{1,2}}:\d{{2}})?\s*(?:签发|印发|发布)[，,。；;\s]*',
            '',
            sent,
        )
        sent_no_issue = re.sub(r'\d{1,2}:\d{2}\s*(?:签发|印发|发布)', '', sent_no_issue)

        has_mod = bool(mod_verb_re.search(sent_no_issue))
        tm_m = re.search(r'(\d{1,2}:\d{2})', sent_no_issue)
        has_cond = bool(re.search(r'(?:不得|不能|不可|无须|无需)因[^，,。；;\n]+', sent_no_issue))
        if not (has_mod or tm_m or has_cond):
            continue
        if not has_mod and not tm_m and not has_cond and re.search(r'生效|施行|执行|签发', sent):
            continue

        sent_for_subj = re.sub(
            rf'^(?:本(?:通告|通知|便函|函)|此(?:函|通知|通告))?\s*(?:自\s*)?(?:\d{{4}}\s*年)?{date_tok}(?:当天|当日)?(?:\s*起\s*(?:生效|施行|执行)?|\s*(?:生效|施行|执行))[，,；;：:\s]*',
            '',
            sent_no_issue,
        )
        contributed = False
        if not subj_name:
            m_only = re.search(
                r'(?:本次|本通知|本通告|本函|此函)?(?:只调整|仅调整|只变更|仅变更|只修改|仅修改|只改动|仅改动|只改|仅改|只换|仅换|仅将|只将)\s*([\u4e00-\u9fffA-Za-z0-9]{2,14}?)(?=[，,。；;：:\s]|(?:的)?(?:交接|送交|报送|归还|投递|收发|办理|窗口|时间)|改在|改为|改到|改至|改送|调整为|变更为|最晚|最迟|不得晚于|不得迟于|每日|每天|固定|于|在|\d)',
                sent_for_subj,
            )
            if m_only:
                subj_name = m_only.group(1).strip()
                contributed = True
            elif has_mod or tm_m:
                head_before_verb = re.split(
                    r'(?:[，,：:]\s*)?(?:交接|送交|报送|归还|投递|收发|办理|窗口|时间)?(?:改在|改为|改到|改至|改送|调整为|变更为|最晚|最迟|不得晚于|不得迟于|每日|每天|固定|应在|须在|于)',
                    sent_for_subj,
                    maxsplit=1,
                )[0]
                cand_subj = re.sub(r'^(?:起|生效|施行|当天起|当日|本次|本通知|本通告|本函|此函|将)\s*', '', head_before_verb).strip(' ，,。：:')
                if 2 <= len(cand_subj) <= 14 and not re.search(r'签发|生效|施行|不得因', cand_subj):
                    subj_name = cand_subj
                    contributed = True

        cand_pl = _extract_place_from_clause(sent_for_subj, tm_m.group(1) if tm_m else '')
        if cand_pl and not place_str:
            place_str = cand_pl
            contributed = True
        if tm_m and not clock_str:
            clock_str = tm_m.group(1)
            qual_kind, time_expr = _classify_time_qualifier(sent_for_subj, clock_str)
            contributed = True
        for m_cond in re.finditer(r'((?:不得|不能|不可|无须|无需)因[^，,。；;\n]+)', sent):
            c_txt = m_cond.group(1).strip()
            if c_txt not in extra_conditions:
                extra_conditions.append(c_txt)
                contributed = True
        if contributed and sent not in change_sentences:
            change_sentences.append(sent)

    if len(subj_name) < 2 or not clock_str or not place_str:
        return None
    return {
        'ny_s': ny_s,
        'nm': nm_i,
        'nd': nd_i,
        'new_dt_str': f'{ny_s + "年" if ny_s else ""}{nm_i}月{nd_i}日',
        'issue_dt_str': issue_dt,
        'subj': subj_name,
        'new_tm': clock_str,
        'new_pl': place_str,
        'new_qual_kind': qual_kind,
        'new_time_expr': time_expr,
        'change_sentence': change_sentences[0] if change_sentences else '',
        'change_sentences': change_sentences,
        'extra_conditions': extra_conditions,
        'has_peer_clause': bool(re.search(r'其余|其他|照原章|照原约|按原|不变', raw)),
    }


def find_old_schedule_detailed(ev_old: str, target_subj: str | None = None) -> list[dict]:
    """Parse baseline/original schedule entries with exact time qualifiers."""
    raw = str(ev_old or '')
    if extract_cutover_notice(raw):
        return []
    out_rows: list[dict] = []
    for cm in re.finditer(r'[^。！？!?\n；;]+[。！？!?；;]?', raw):
        cl = cm.group().strip()
        if not cl or re.search(r'签发|起生效|起施行|其余.*照原', cl):
            continue
        tm_m = re.search(r'(\d{1,2}:\d{2})', cl)
        if not tm_m:
            continue
        o_tm = tm_m.group(1)
        o_pl = _extract_place_from_clause(cl, o_tm)
        if not o_pl:
            continue
        subj_part = re.split(
            rf'(?:送至|送到|交到|交至|还至|应在|须在|最晚|最迟|固定|定点|每日|每天|于|(?:在|到|去|送|交)\s*{re.escape(o_pl)}|{re.escape(o_tm)})',
            cl,
            maxsplit=1,
        )[0]
        subj_part = re.sub(
            r'^(?:(?:\d{4}\s*年)?[\d一二三四五六七八九十]{1,3}\s*月\s*[\d一二三四五六七八九十]{1,3}\s*[日号](?:当天|当日)?\s*起[：:，,\s]*)?',
            '',
            subj_part,
        )
        subj_part = re.sub(r'^(?:原章规定|原约规定|原规定|按原章|按原约|原本|起)[：:，,\s]*', '', subj_part).strip(' ，,。；;：:')
        if len(subj_part) < 2 or len(subj_part) > 14:
            continue
        if target_subj is not None and subj_part != target_subj:
            continue
        qual_kind, time_expr = _classify_time_qualifier(cl, o_tm)
        is_fixed_pt = bool(re.search(r'固定(?:时点|时刻|\s*\d)|定点|碰头|当面', cl))
        out_rows.append({
            'subj': subj_part,
            'time': o_tm,
            'place': o_pl,
            'qual_kind': qual_kind,
            'time_expr': time_expr,
            'is_fixed_point': is_fixed_pt,
            'clause': cl,
        })
    return out_rows


def find_old_schedule(ev_old: str, target_subj: str | None = None) -> list[tuple[str, str, str]]:
    return [(r['subj'], r['time'], r['place']) for r in find_old_schedule_detailed(ev_old, target_subj)]


def _render_schedule_clause(subj: str, pl: str, tm: str, qual_kind: str, time_expr: str, *, is_fixed_point: bool = False) -> str:
    if qual_kind == 'latest':
        return f'{subj}{time_expr}在{pl}交接'
    if qual_kind == 'before':
        return f'{subj}于{time_expr}送交{pl}'
    if qual_kind == 'daily_fixed':
        if is_fixed_point:
            return f'{subj}{time_expr}在{pl}定点交接（双方按此固定时点碰头，并非在此之前交完即可）'
        return f'{subj}{time_expr}送到{pl}交接'
    return f'{subj}于{tm}在{pl}交接'


def is_unit_rate_question(question: str) -> bool:
    q = question or ''
    if not _UNIT_RATE_QUESTION_RE.search(q):
        return False
    # Asking explicitly for a per-unit price ("每卷多少钱" / "每幅多少元") stays a unit-rate question even with a trip/batch qualifier
    if re.search(
        r'每(?:人)?(?:每)?(?:个|段|街段|天|日|次|趟|单|件|份|页|张|块|册|套|箱|盒|台|小时|课时|学时|米|公里|批|场|项|班|座|盘|袋|瓶|支|只|幅|卷|根)\s*(?:多少|几)(?:钱|元|块)?',
        q,
    ) and not re.search(r'一共|总共|共计|合计|总计|结清', q):
        return True
    return not bool(_INSTANCE_SCOPE_IN_QUESTION_RE.search(q))


def _distinctive_query_ngrams(question: str) -> set[str]:
    q_clean = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', ' ', question or '')
    grams: set[str] = set()
    for seg in q_clean.split():
        if seg.isascii():
            if len(seg) >= 2:
                grams.add(seg.casefold())
            continue
        for sz in (2, 3):
            for i in range(len(seg) - sz + 1):
                g = seg[i:i + sz]
                if g not in _GENERIC_QUERY_WORDS and not re.search(r'[的了吗呢吧呀啊哪谁几啥这那去来给按把在从到是和与及]', g):
                    grams.add(g)
    return grams


def selected_is_unit_rate_only_for_instance(question: str, sentences: list[str], pool_sentences: list[str] | None = None) -> bool:
    """Reject a verbatim unit-rate rule when the user asked for a person/trip/batch payable total or settlement."""
    if not sentences or is_unit_rate_question(question):
        return False
    text = '\n'.join(sentences)
    if not _UNIT_RATE_SENTENCE_RE.search(text):
        return False
    # If the selected sentence already states a pre-computed total for a named instance without being purely a rate clause, allow it
    non_rate_money = [
        s for s in sentences
        if re.search(r'\d+(?:\.\d+)?\s*(?:元|万元)', s) and not _UNIT_RATE_SENTENCE_RE.search(s)
    ]
    if non_rate_money:
        return False
    q = question or ''
    if _INSTANCE_SCOPE_IN_QUESTION_RE.search(q) or re.search(r'结清|该结|应结|该给|应给|该发|应发|应付|实发|给[\u4e00-\u9fff]{1,4}(?:结|发|付|算|报)', q):
        return True
    if pool_sentences and re.search(r'多少|几|钱|元|补|费|酬|津贴|报销|结', q):
        q_grams = _distinctive_query_ngrams(q)
        missing_from_sel = {g for g in q_grams if g not in text}
        if missing_from_sel:
            for other in pool_sentences:
                if other in sentences:
                    continue
                if any(g in other for g in missing_from_sel):
                    return True
    return False


def pool_requires_workload_rate_synthesis(question: str, pool_sentences: list[str]) -> bool:
    """Detect before sentence-picker call when staged passages pair a unit-rate rule with a separate workload/missing-workload record."""
    if not pool_sentences or is_unit_rate_question(question):
        return False
    q = question or ''
    if not re.search(r'多少|几|钱|元|补|费|酬|津贴|报销|结', q):
        return False
    rate_sents = [s for s in pool_sentences if _UNIT_RATE_SENTENCE_RE.search(s)]
    if not rate_sents:
        return False
    rate_joined = '\n'.join(rate_sents)
    q_grams = _distinctive_query_ngrams(q)
    missing_from_rate = {g for g in q_grams if g not in rate_joined}
    if not missing_from_rate:
        return False
    for s in pool_sentences:
        if s in rate_sents:
            continue
        if any(g in s for g in missing_from_rate) and (
            re.search(r'\d+|[一二两三四五六七八九十]+|未登记|没有登记|未记录|尚未登记|没记|未记|未统计', s)
        ):
            return True
    return False


def needs_calculation(question):
    if is_unit_rate_question(question or ''):
        return False
    return bool(_TOTAL.search(question))


def needs_general_fallback(question):
    return needs_calculation(question) or bool(_ASK_QUANTITY.search(question) or _ASK_COUNT_FIELD.search(question) or _DEFINITION.search(question))


def answers_requested_form(question, sentences, pool_sentences=None):
    if selected_is_unit_rate_only_for_instance(question or '', list(sentences or ()), pool_sentences):
        return False
    eff_pool = list(pool_sentences) if pool_sentences is not None else list(sentences or ())
    if eff_pool:
        pool_list_items = [s for s in eff_pool if _LIST_ITEM_LINE_RE.match(str(s or ''))]
        if len(pool_list_items) >= 2:
            intent = classify_list_request(question or '', ['\n'.join(str(x or '') for x in eff_pool)])
            sel_list_items = [s for s in (sentences or ()) if _LIST_ITEM_LINE_RE.match(str(s or ''))]
            if intent['kind'] == 'whole_list_counted':
                req_n = intent['requested_n'] or len(pool_list_items)
                if pool_sentences is None and req_n > 3:
                    return False
                if req_n > len(pool_list_items) or len(sel_list_items) < req_n:
                    return False
            elif intent['kind'] == 'whole_list_open':
                if pool_sentences is None and len(pool_list_items) > 3:
                    return False
                if len(sel_list_items) < len(pool_list_items):
                    return False
    text = '\n'.join(sentences)
    unit = _ASK_QUANTITY.search(question)
    if unit:
        name = unit[1]
        variants = {
            '人': r'(?:人|名|位)', '名': r'(?:人|名|位)', '位': r'(?:人|名|位)',
            '元': r'(?:万|亿)?元', '块钱': r'(?:万|亿)?(?:元|块)', '块': r'(?:元|块)',
            '公里': r'(?:公里|千米)', '千米': r'(?:公里|千米)',
            '公斤': r'(?:千克|公斤)', '千克': r'(?:公斤|千克)',
        }
        if not re.search(_NUMBER + r'\s*(?:' + variants.get(name, re.escape(name)) + r')', text):
            return False
    if _DEFINITION.search(question) and sentences and _DEPENDS.match(sentences[0].lstrip()):
        return False
    return True


def unwitnessed_waiver(claim, original):
    return bool(_WAIVER.search(claim) and not _WAIVER.search(original))


def consistent_decision(question: str, answer: str) -> str:
    """Keep the documented reason for uncertainty in a single yes/no answer."""
    if not re.search(r'吗[?？。]?$|能否|是否|可否', question.strip()):
        return answer
    if re.search(r'[?？].*\S|分别|除此|另外|以及|同时|并且', question.strip().rstrip('?？')):
        return answer
    verdict = re.match(r'^\s*(?:不能|可以|不可以|是的|不是|能|是|否)[。！!]\s*', answer)
    if not verdict:
        return answer
    explanation = answer[verdict.end():]
    if (not re.match(r'^(?:现有|所给|所选|提供的)?(?:资料|材料|原文|文中|记录|文件)(?:中)?(?:未|没|不足)', explanation)
            or re.search(r'但是|不过|至于|另外|而对于|另一方面|[\r\n]|[《“「]', explanation)):
        return answer
    if re.search(r'(?:因此|所以|故)[，,]?\s*(?:现有资料)?(?:无法|不能)(?:判断|确定|确认)', explanation):
        return explanation
    return answer


_SELF_CORRECTION_RE = re.compile(r'故错误关联|上述错误|更正如下|正确答案应为|最终答案\s*[：:]|不适用于\s*(?:\d{4}年)?\d{1,2}月\d{1,2}日')
_CONCLUSION_LINE_RE = re.compile(r'^\s*(?:最终答案|最终结论|结论|综上(?:所述)?|更正)\s*[：:]\s*(.+)$', re.M)
_RESTRICTIVE_MOD_RE = re.compile(
    r'(?P<mod>(?:从未|未曾|未经|未参与|不曾|非本[\u4e00-\u9fff]{1,4}|无姓名|持[\u4e00-\u9fff]{2,8}|具备[\u4e00-\u9fff]{2,8})[\u4e00-\u9fff]{0,10}?的)'
    r'(?P<noun>[\u4e00-\u9fff]{2,5})'
    r'(?P<pred>[\u4e00-\u9fff]{2,6})'
)


def _parse_clock_mins(text: str) -> tuple[int, str] | None:
    all_clocks = _parse_all_clock_mins(text)
    return (all_clocks[0][0], all_clocks[0][1]) if all_clocks else None


def _parse_all_clock_mins(text: str) -> list[tuple[int, str, str]]:
    """Parse one or more HH:MM or spoken Chinese clock expressions in order, inheriting AM/PM across list items."""
    from ..ledger_semantics import parse_cn_number
    s = str(text or '')
    out: list[tuple[int, str, str]] = []
    token_re = re.compile(
        r'(\d{1,2}):(\d{2})'
        r'|(上午|下午|晚上|傍晚|凌晨|中午)?\s*(\d{1,2}|[零一二两三四五六七八九十]{1,3})\s*点(?:\s*(半|整|(\d{1,2}|[零一二三四五六七八九十]{1,3})\s*分?))?'
    )
    last_ampm = ''
    last_end = -999
    for m in token_re.finditer(s):
        if m.group(1) is not None:
            hr, mins = int(m.group(1)), int(m.group(2))
            hhmm = f'{hr:02d}:{mins:02d}'
            out.append((hr * 60 + mins, hhmm, m.group(0).strip()))
            last_end = m.end()
            continue
        ampm, hr_s, half_or_min, min_s = m.group(3), m.group(4), m.group(5), m.group(6)
        hr_v = parse_cn_number(hr_s)
        if hr_v is None:
            continue
        hr = int(hr_v)
        eff_ampm = ampm or ''
        if not eff_ampm and last_ampm and (m.start() - last_end) <= 6 and re.fullmatch(r'[\s、，,和及与或至到]*', s[last_end:m.start()]):
            eff_ampm = last_ampm
        if ampm:
            last_ampm = ampm
        if eff_ampm in ('下午', '晚上', '傍晚') and hr < 12:
            hr += 12
        elif eff_ampm == '中午' and hr < 11:
            hr += 12
        mins = 30 if half_or_min == '半' else (0 if half_or_min in (None, '', '整') else int(parse_cn_number(min_s) or 0))
        hhmm = f'{hr:02d}:{mins:02d}'
        out.append((hr * 60 + mins, hhmm, m.group(0).strip()))
        last_end = m.end()
    return out


def reconcile_answer_consistency(question: str, response: dict) -> dict:
    """Enforce whole-answer consistency: strip self-contradicting drafts, check clock/cutover/threshold relations, and keep restrictive modifiers."""
    answer = str(response.get('answer') or '')
    if not answer.strip():
        return response
    changed = False
    new_answer = answer

    # 1. Strip self-contradicting opening draft when model explicitly self-corrects or ends with a contradicting conclusion
    concl_matches = list(_CONCLUSION_LINE_RE.finditer(new_answer))
    first_nonempty = next((ln.strip() for ln in new_answer.splitlines() if ln.strip()), '')
    opening_contradicts_concl = False
    if concl_matches and first_nonempty:
        concl_txt = concl_matches[-1].group(1)
        concl_times = set(re.findall(r'\d{1,2}:\d{2}', concl_txt))
        first_times = set(re.findall(r'\d{1,2}:\d{2}', first_nonempty))
        place_re = re.compile(r'[\u4e00-\u9fff]{1,5}(?:柜|台|架|室|库|匣|窗|间|亭|口|旁)')
        concl_places = set(place_re.findall(concl_txt))
        first_places = set(place_re.findall(first_nonempty))
        if (concl_times and first_times and concl_times != first_times) or (concl_places and first_places and concl_places != first_places):
            opening_contradicts_concl = True

    if _SELF_CORRECTION_RE.search(new_answer) or opening_contradicts_concl:
        disavowed = set(re.findall(r'[“「]([^”」]{2,12})[”」][^。\n]{0,20}非[^。\n]{0,20}错误关联', new_answer))
        kept_lines = []
        for raw_ln in new_answer.splitlines():
            ln = raw_ln.strip()
            if not ln:
                continue
            if opening_contradicts_concl and ln == first_nonempty:
                continue
            if re.match(r'^(?:说明|解析|问题|正确答案应为|支持资料编号)\s*[：:]?$', ln):
                continue
            if re.search(r'错误关联|无直接关联|需进一步确认|未明确是否指', ln):
                continue
            if disavowed and any(bad in ln for bad in disavowed):
                continue
            ln = re.sub(r'^(?:最终答案|最终结论|结论)\s*[：:]\s*', '', ln)
            ln = re.sub(r'^-\s*', '', ln)
            if ln:
                kept_lines.append(ln)
        orig_cites = set(re.findall(r'\[\d+\]', new_answer))
        rebuilt_candidate = '\n'.join(kept_lines).strip()
        new_cites = set(re.findall(r'\[\d+\]', rebuilt_candidate))
        if rebuilt_candidate and new_cites and new_cites <= orig_cites:
            new_answer = rebuilt_candidate
            changed = True

    # 2. Align citation numbers to provided_sources index space before structural checks
    provided_list = response.get('provided_sources') or ()
    current_list = response.get('sources') or ()
    sources = provided_list or current_list
    if provided_list and current_list:
        def _src_ident(src_obj: dict) -> tuple:
            return (
                src_obj.get('citation_source_id') or '',
                src_obj.get('source_type'),
                src_obj.get('source_id'),
                src_obj.get('chunk_id'),
                src_obj.get('evidence'),
            )
        prov_map = {_src_ident(ps): int(ps['index']) for ps in provided_list if isinstance(ps.get('index'), int)}
        disp_to_prov = {
            int(fs['index']): prov_map[_src_ident(fs)]
            for fs in current_list
            if isinstance(fs.get('index'), int) and _src_ident(fs) in prov_map
        }
        if any(k != v for k, v in disp_to_prov.items()):
            def _restore_supplied_cite(m_cite: re.Match) -> str:
                nums = [int(n) for n in re.findall(r'\d+', m_cite.group(1))]
                if nums and all(n in disp_to_prov for n in nums):
                    return ''.join(f'[{disp_to_prov[n]}]' for n in nums)
                return m_cite.group(0)
            new_answer = re.sub(r'[\[【]([\d,，、\s]+)[\]】]', _restore_supplied_cite, new_answer)

    all_ev = '\n'.join(str(s.get('evidence', '')) for s in sources)
    for m_start in re.finditer(r'(?:自\s*)?((?:\d{4}年)?\d{1,2}月\d{1,2}日)(?:当天)?(?:起)?(?:生效|施行|执行|起)', all_ev):
        dt = m_start.group(1)
        if f'{dt}之前' in all_ev or f'{dt}以前' in all_ev:
            continue
        bad_pat = re.compile(rf'(?:适用于|执行于|针对|在)\s*{re.escape(dt)}\s*(?:之前|以前)(?:的条款|的时期)?(?:或|及|以及)?')
        if bad_pat.search(new_answer):
            new_answer = bad_pat.sub(f'自{dt}起生效且在', new_answer)
            changed = True

    # 2b & 2d & 2e. Schedule cutover, exact time relation, multi-clock arrival comparison, and unchanged-peer / dual-object guards
    q_parsed_dt = parse_any_month_day(question or '')
    if q_parsed_dt and sources:
        qy_s, qm, qd, asked_dt_str = q_parsed_dt
        new_rule_hit = None
        for s in sources:
            ev_s = str(s.get('evidence', ''))
            info = extract_cutover_notice(ev_s)
            if info and info['subj'] in (question or ''):
                ny_s, nm, nd = info['ny_s'], info['nm'], info['nd']
                # Skip single-object pre-cutover rewrite if a sibling untouched peer is ALSO asked in the same question
                peer_asked_too = any(
                    pr['subj'] != info['subj'] and pr['subj'] in (question or '')
                    for s_o in sources if s_o.get('index') != s.get('index')
                    for pr in find_old_schedule_detailed(str(s_o.get('evidence', '')))
                )
                if not peer_asked_too and (not qy_s or not ny_s or int(qy_s) == int(ny_s)) and (qm, qd) < (nm, nd):
                    new_rule_hit = (s.get('index'), info)
                    break

        if new_rule_hit is not None:
            new_idx, info = new_rule_hit
            nm, nd = info['nm'], info['nd']
            new_dt_str, issue_dt_str = info['new_dt_str'], info['issue_dt_str']
            subj_name, new_tm, new_pl = info['subj'], info['new_tm'], info['new_pl']
            for s_old in sources:
                if s_old.get('index') == new_idx:
                    continue
                old_matches = find_old_schedule_detailed(str(s_old.get('evidence', '')), subj_name)
                if old_matches:
                    om_rec = old_matches[0]
                    old_tm, old_pl = om_rec['time'], om_rec['place']
                    old_qkind, old_texpr = om_rec['qual_kind'], om_rec['time_expr']
                    old_idx = s_old.get('index')
                    rendered_old = _render_schedule_clause(subj_name, old_pl, old_tm, old_qkind, old_texpr)
                    iss_note = f'{issue_dt_str}仅签发、' if issue_dt_str else ''

                    # Remove unasked "其余对象照原章办理" when asking about the modified object itself before cutover
                    cleaned_peer_tail = re.sub(
                        r'[，,。；;\s]*其余(?:对象)?照原(?:章|约|规定)办理\s*(?:\[\s*\d+\s*\])?[。]?\s*$',
                        '。',
                        new_answer,
                    )
                    if cleaned_peer_tail != new_answer:
                        new_answer = cleaned_peer_tail
                        changed = True

                    # Preserve fixed clock time without inventing "前" when source is daily_fixed
                    if old_qkind == 'daily_fixed' and f'{old_tm}前' in new_answer:
                        new_answer = new_answer.replace(f'于{old_tm}前送交', f'{old_texpr}送到').replace(f'{old_tm}前', old_texpr)
                        changed = True

                    all_props = _parse_all_clock_mins(question or '')
                    old_parsed = _parse_clock_mins(old_tm)

                    # Multi-arrival clock comparison (e.g. 3 arrival times in Arabic or spoken Chinese!)
                    if len(all_props) >= 2 and old_parsed is not None:
                        old_mins, _ = old_parsed
                        prefers_gan = bool(re.search(r'赶得上|赶上|赶不赶得上', question or ''))
                        item_descs: list[str] = []
                        has_early, has_exact, has_late = False, False, False
                        for p_mins, p_hhmm, p_raw in all_props:
                            lbl = p_hhmm if p_raw == p_hhmm else f'{p_raw}（{p_hhmm}）'
                            diff = abs(old_mins - p_mins)
                            if p_mins < old_mins:
                                has_early = True
                                v_str = '赶得上' if prefers_gan else '来得及'
                                item_descs.append(f'{lbl}比{old_tm}早{diff}分钟，{v_str}')
                            elif p_mins == old_mins:
                                has_exact = True
                                v_str = '刚好赶上（踩点合规）' if prefers_gan else '刚好踩点（来得及）'
                                item_descs.append(f'{lbl}与{old_texpr}刚好踩点，{v_str}')
                            else:
                                has_late = True
                                v_str = '赶不上' if prefers_gan else '晚了（来不及）'
                                item_descs.append(f'{lbl}比{old_tm}晚{diff}分钟，{v_str}')
                        clean_na = re.sub(r'\[\d+\]', '', new_answer)
                        contradicts_multi = (
                            (has_late and bool(re.search(r'(?:均在|都在|全部在)[^。；;\n]{0,12}(?:前|以内|之前)|全都赶得上|都来得及', clean_na)))
                            or bool(re.search(r'无法(?:比较|判断|确定|换算)|未提供.*时刻|不能比较', clean_na))
                            or old_pl not in clean_na
                            or old_tm not in clean_na
                            or not all(p_hhmm in clean_na or p_raw in clean_na for _, p_hhmm, p_raw in all_props)
                            or (has_early and not re.search(r'早|赶得上|来得及', clean_na))
                            or (has_exact and not re.search(r'刚好|正好|踩点|等于', clean_na))
                            or (has_late and not re.search(r'晚|赶不上|来不及|超时|超过', clean_na))
                        )
                        if contradicts_multi:
                            new_answer = (
                                f'{asked_dt_str}尚未施行新规（便函/通告{iss_note}自{new_dt_str}起施行）[{new_idx}]，'
                                f'当日{rendered_old}[{old_idx}]：{"；".join(item_descs)}[{old_idx}]。'
                            )
                            changed = True
                        break

                    # Single arrival feasibility check
                    asks_feasibility = bool(re.search(r'来得及|赶得上|赶上|按时|合规吗|可以.{0,14}吗|能.{0,14}吗|去新地方|该去', question or ''))
                    prop_parsed = (all_props[0][0], all_props[0][1]) if len(all_props) == 1 else None
                    yesno_prefix = ''
                    expected_on_time: bool | None = None
                    if asks_feasibility:
                        if (new_pl in (question or '') and old_pl not in (question or '')) or re.search(r'新地方|新窗口|新柜|新台', question or ''):
                            yesno_prefix = '不能/来不及（当日尚未改去新地点），' if re.search(r'来得及|赶得上|可以|能|合规', question or '') else '不用去新地方（当日仍按原安排），'
                            expected_on_time = False
                        elif prop_parsed is not None and old_parsed is not None:
                            prop_mins, prop_str = prop_parsed
                            old_mins, _ = old_parsed
                            diff = abs(old_mins - prop_mins)
                            prefers_gan = bool(re.search(r'赶得上|赶上', question or ''))
                            pos_word = '赶得上（来得及）' if prefers_gan else '来得及'
                            neg_word = '来不及（赶不上）'
                            if prop_mins < old_mins:
                                expected_on_time = True
                                yesno_prefix = f'{pos_word}（{prop_str}比{old_tm}早{diff}分钟），'
                            elif prop_mins == old_mins:
                                expected_on_time = True
                                yesno_prefix = f'{pos_word}（{prop_str}刚好在{old_texpr}时限内），'
                            else:
                                expected_on_time = False
                                yesno_prefix = f'{neg_word}（{prop_str}比{old_tm}晚{diff}分钟），'

                    misleading_changed_open = bool(re.search(
                        rf'(?:交接|送交|报送|归还|投递|办理)?已(?:换地方|变更|改在|改为|调整|按(?:新规|变更|通告|通知))|当日[^。；;\n]*(?:{re.escape(new_tm)}|{re.escape(new_pl)})',
                        new_answer,
                    ))
                    contradicting_verdict = False
                    if expected_on_time is True and re.search(r'赶不上|来不及|已超过|超过截止|超了|超时|晚了', new_answer):
                        contradicting_verdict = True
                    elif expected_on_time is False and prop_parsed is not None and re.search(r'(?<![不未没])(?:赶得上|来得及|按时赶上)', new_answer):
                        contradicting_verdict = True
                    elif prop_parsed is not None and re.search(r'无法(?:判断|确定|核实|得知)[^。；;\n]{0,12}(?:赶得上|来得及|按时|合规)', new_answer):
                        contradicting_verdict = True

                    if (
                        ((new_pl in new_answer or new_tm in new_answer) and (old_pl not in new_answer or old_tm not in new_answer))
                        or misleading_changed_open
                        or contradicting_verdict
                        or (old_pl not in new_answer or old_tm not in new_answer)
                    ):
                        new_answer = (
                            f'{yesno_prefix}{asked_dt_str}尚未施行新安排（{iss_note}自{new_dt_str}起施行）[{new_idx}]，'
                            f'当日仍按原安排办理：{rendered_old}[{old_idx}]。'
                        )
                        changed = True
                    elif old_pl in new_answer and old_tm in new_answer:
                        added_yesno_cite = False
                        if yesno_prefix and not re.search(r'来得及|来不及|赶得上|赶不上|不用去|不能|不可|不合规|踩线合规', new_answer):
                            cite_tag = f'[{new_idx}]' if isinstance(new_idx, int) and not re.search(rf'\[\s*{new_idx}\s*\]', new_answer) and '新地点' in yesno_prefix else ''
                            new_answer = yesno_prefix + (f'（自{new_dt_str}起施行{cite_tag}）' if cite_tag else '') + new_answer
                            added_yesno_cite = bool(cite_tag)
                            changed = True
                        new_answer = re.sub(
                            r'^([\u4e00-\u9fff0-9]{1,4}月[\u4e00-\u9fff0-9]{1,4}[日号])未生效',
                            r'\1新规尚未生效',
                            new_answer,
                        )
                        if not re.search(rf'{nm}\s*月\s*{nd}\s*[日号]', new_answer) and not any(
                            p_dt and (p_dt[1], p_dt[2]) == (nm, nd)
                            for m_d in re.finditer(r'[\u4e00-\u9fff0-9]{1,3}月[\u4e00-\u9fff0-9]{1,3}[日号]', new_answer)
                            for p_dt in [parse_any_month_day(m_d.group(0))]
                        ):
                            if '尚未生效' in new_answer or '未生效' in new_answer:
                                new_answer = re.sub(r'尚?未生效', f'尚未达施行日（{iss_note}自{new_dt_str}起施行）[{new_idx}]', new_answer, count=1)
                                added_yesno_cite = True
                                changed = True
                            elif '生效日前' in new_answer:
                                new_answer = new_answer.replace('生效日前', f'施行日（{iss_note}{new_dt_str}起施行）[{new_idx}]前', 1)
                                added_yesno_cite = True
                                changed = True
                        elif issue_dt_str and re.search(r'签发|签过|签了', question or '') and issue_dt_str not in new_answer:
                            iss_m_num = parse_any_month_day(issue_dt_str)
                            has_iss_any = iss_m_num and any(
                                p_dt and (p_dt[1], p_dt[2]) == (iss_m_num[1], iss_m_num[2])
                                for m_d in re.finditer(r'[\u4e00-\u9fff0-9]{1,3}月[\u4e00-\u9fff0-9]{1,3}[日号]', new_answer)
                                for p_dt in [parse_any_month_day(m_d.group(0))]
                            )
                            if not has_iss_any:
                                new_answer = f'便函/通告于{issue_dt_str}签发、自{new_dt_str}起施行[{new_idx}]；' + new_answer
                                added_yesno_cite = True
                                changed = True
                        if (
                            not added_yesno_cite
                            and isinstance(new_idx, int)
                            and not re.search(rf'\[\s*{new_idx}\s*\]', new_answer)
                        ):
                            new_answer = f'{asked_dt_str}早于新规施行日（{iss_note}自{new_dt_str}起施行）[{new_idx}]；' + new_answer
                            changed = True
                    break

        # Post-cutover single-object purity, dual-object joint resolution, & unchanged-peer resolution
        for s in sources:
            ev_s = str(s.get('evidence', ''))
            info = extract_cutover_notice(ev_s)
            if not info or not info['has_peer_clause']:
                continue
            ny_s, nm, nd = info['ny_s'], info['nm'], info['nd']
            changed_obj, new_tm, new_pl = info['subj'], info['new_tm'], info['new_pl']
            new_texpr, new_qkind = info['new_time_expr'], info['new_qual_kind']
            extra_conds = info.get('extra_conditions') or []
            new_idx = s.get('index')
            new_dt_str = info['new_dt_str']
            is_before_cutover = (not qy_s or not ny_s or int(qy_s) == int(ny_s)) and (qm, qd) < (nm, nd)

            # Collect all peer/old rows from sibling sources
            sibling_old_entries: list[tuple[int, dict]] = []
            for s_old in sources:
                old_idx = s_old.get('index')
                if old_idx == new_idx or not isinstance(old_idx, int):
                    continue
                for r_old in find_old_schedule_detailed(str(s_old.get('evidence', ''))):
                    sibling_old_entries.append((old_idx, r_old))

            queried_peers = [(oi, ro) for oi, ro in sibling_old_entries if ro['subj'] != changed_obj and ro['subj'] in (question or '')]

            # Case A: BOTH changed_obj AND one or more untouched peers are queried together
            if changed_obj in (question or '') and queried_peers and isinstance(new_idx, int):
                p_idx_0, p_rec_0 = queried_peers[0]
                p_obj, p_tm, p_pl = p_rec_0['subj'], p_rec_0['time'], p_rec_0['place']
                p_qkind, p_texpr = p_rec_0['qual_kind'], p_rec_0['time_expr']
                p_fixed = bool(p_rec_0.get('is_fixed_point'))
                clean_dual = re.sub(r'\[\d+\]', '', new_answer)
                if is_before_cutover:
                    own_old = [ro for _, ro in sibling_old_entries if ro['subj'] == changed_obj]
                    if own_old and (own_old[0]['place'] not in clean_dual or p_pl not in clean_dual or new_pl in clean_dual):
                        r_a = _render_schedule_clause(changed_obj, own_old[0]['place'], own_old[0]['time'], own_old[0]['qual_kind'], own_old[0]['time_expr'])
                        r_b = _render_schedule_clause(p_obj, p_pl, p_tm, p_qkind, p_texpr, is_fixed_point=p_fixed)
                        new_answer = f'{asked_dt_str}早于新规施行日（自{new_dt_str}起施行）[{new_idx}]，两项均按原安排：{r_a}[{p_idx_0}]；{r_b}[{p_idx_0}]。'
                        changed = True
                else:
                    dual_bad = (
                        new_pl not in clean_dual
                        or p_pl not in clean_dual
                        or bool(re.search(rf'{re.escape(changed_obj)}[^。；;\n]{{0,10}}(?:没有变更|未变更|未改|仍在)', clean_dual))
                        or bool(re.search(rf'{re.escape(p_obj)}[^。；;\n]{{0,12}}{re.escape(new_pl)}', clean_dual))
                    )
                    if dual_bad:
                        r_new = _render_schedule_clause(changed_obj, new_pl, new_tm, new_qkind, new_texpr)
                        r_peer = _render_schedule_clause(p_obj, p_pl, p_tm, p_qkind, p_texpr, is_fixed_point=p_fixed)
                        new_answer = (
                            f'自{new_dt_str}起新规只改{changed_obj}、其余对象照原章办理[{new_idx}]：'
                            f'{asked_dt_str}{r_new}[{new_idx}]；{p_obj}未变更，仍在{p_pl}（{p_texpr}）交接/碰头[{new_idx}][{p_idx_0}]。'
                        )
                        changed = True
                break

            # Case B: ONLY changed_obj is queried on/after cutover
            if changed_obj in (question or ''):
                if not is_before_cutover and isinstance(new_idx, int):
                    asks_peers_or_old = bool(re.search(r'其余|其他|原章|原约|原来|以前|之前', question or ''))
                    if not asks_peers_or_old:
                        own_old_rows = [ro for _, ro in sibling_old_entries if ro['subj'] == changed_obj]
                        o_tm = own_old_rows[0]['time'] if own_old_rows else ''
                        o_pl = own_old_rows[0]['place'] if own_old_rows else ''
                        clean_post = re.sub(r'\[\d+\]', '', new_answer)
                        # Check if extra_conditions was asked or needed and omitted, or if answer leaks old schedule / "原章未明确" / "其余对象"
                        cond_needed_missing = False
                        for ec in extra_conds:
                            ec_core = re.sub(r'^(?:不得|不能|不可|无须|无需)因', '', ec)
                            ec_nouns = [ec_core[k:k + 2] for k in range(max(0, len(ec_core) - 1)) if ec_core[k:k + 2] not in ('而不', '不交', '交接')]
                            asks_ec = bool(re.search(r'理由|能不|行不行|拒收|不交|可以不', question or '')) or any(en in (question or '') for en in ec_nouns)
                            if asks_ec and not any(en in clean_post for en in ec_nouns[:2]):
                                cond_needed_missing = True
                        leaks_superseded_or_false_unspec = (
                            (o_tm and o_tm not in (question or '') and o_tm in clean_post)
                            or (o_pl and o_pl not in (question or '') and o_pl in clean_post)
                            or '其余' in clean_post
                            or bool(re.search(r'原章[^。\n]{0,12}未明确|未说明原', clean_post))
                            or new_pl not in clean_post
                            or new_tm not in clean_post
                        )
                        if cond_needed_missing or leaks_superseded_or_false_unspec:
                            rendered_new = _render_schedule_clause(changed_obj, new_pl, new_tm, new_qkind, new_texpr)
                            cond_tail = f'，且{"；".join(extra_conds)}' if extra_conds else ''
                            cond_verdict = '（不能以此为由不交或拒收）' if extra_conds and re.search(r'不交|跳过|拒收|可以不|行吗|行不行|理由', question or '') else ''
                            new_answer = f'自{new_dt_str}起施行，{rendered_new}{cond_tail}{cond_verdict}[{new_idx}]。'
                            changed = True
                        else:
                            # Strip any stray citation other than [new_idx] when answering strictly post-cutover single modified object
                            cited_post = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', new_answer)}
                            if cited_post != {new_idx}:
                                new_answer = re.sub(r'(?:\[\s*\d+\s*\])+', f'[{new_idx}]', new_answer)
                                changed = True
                break

            # Case C: Unchanged peer_obj is queried
            if queried_peers and isinstance(new_idx, int):
                old_idx, peer_rec = queried_peers[0]
                peer_obj = peer_rec['subj']
                peer_tm, peer_pl = peer_rec['time'], peer_rec['place']
                peer_qkind, peer_texpr = peer_rec['qual_kind'], peer_rec['time_expr']
                peer_fixed = bool(peer_rec.get('is_fixed_point') or re.search(r'固定(?:时点|时刻|\s*\d)|定点|碰头|当面', peer_rec['clause']))
                rendered_peer = _render_schedule_clause(peer_obj, peer_pl, peer_tm, peer_qkind, peer_texpr, is_fixed_point=peer_fixed)
                clean_peer_ans = re.sub(r'\[\d+\]', '', new_answer)

                peer_wrongly_bound_to_new = bool(
                    re.search(
                        rf'{re.escape(peer_obj)}[^。；;\n]{{0,16}}?(?<![不未没])\s*(?:{re.escape(new_tm)}|{re.escape(new_pl)})',
                        clean_peer_ans,
                    )
                )
                # Check if user proposes an early drop-off clock time before a fixed face-to-face meeting time
                q_clocks_peer = _parse_all_clock_mins(question or '')
                peer_tm_parsed = _parse_clock_mins(peer_tm)
                early_prop_str = ''
                if peer_fixed and q_clocks_peer and peer_tm_parsed and q_clocks_peer[0][0] < peer_tm_parsed[0]:
                    early_prop_str = q_clocks_peer[0][1]

                asks_fixed_vs_dl = bool(re.search(r'碰头|固定|定点|此前交完|之前交完|之前扔下|先送完|提前.*送|算按约|截止', question or ''))
                falsely_refused = bool(re.search(r'未说明|无法(?:确定|判断|得知|核实)|未提及|不清楚|无从得知', clean_peer_ans))
                contradicts_fixed_point = peer_fixed and bool(
                    re.search(
                        r'(?<![不非未])(?:为|是|属|算|能算|可以算|可视为)?[^，,。；;\n]{0,8}?(?:交完|送完|扔下|放下)(?:就行|即可|可以|算)|'
                        r'(?<![不非未])(?:能算|可以算|算)(?:按约|完成)?碰头',
                        clean_peer_ans,
                    )
                )
                missing_fixed_exp = peer_fixed and asks_fixed_vs_dl and (
                    not re.search(r'固定|定点|当面', clean_peer_ans)
                    or not re.search(r'不能|不可|不算|并非|不是', clean_peer_ans)
                )
                if (peer_pl not in clean_peer_ans or peer_tm not in clean_peer_ans) or peer_wrongly_bound_to_new or falsely_refused or contradicts_fixed_point or missing_fixed_exp:
                    early_note = (
                        f'，{early_prop_str}提前先送完不能算按约完成碰头（须在{peer_texpr}当面碰头核件）'
                        if early_prop_str else (
                            f'，不能把{peer_tm}之前提前放下当作完成碰头（须按{peer_texpr}当面碰头）'
                            if peer_fixed and asks_fixed_vs_dl else ''
                        )
                    )
                    if is_before_cutover:
                        new_answer = (
                            f'{asked_dt_str}早于新规施行日（自{new_dt_str}起施行），且新规只改{changed_obj}、其余照原章办理[{new_idx}]；'
                            f'因此{peer_obj}未变更，仍在{peer_pl}{peer_texpr}碰头/交接{early_note}[{old_idx}]。'
                        )
                    else:
                        new_answer = (
                            f'{peer_obj}未换地方：{asked_dt_str}虽在自{new_dt_str}起施行的新规之后，但该新规只改{changed_obj}、其余照原章办理[{new_idx}]；'
                            f'因此{peer_obj}仍在{peer_pl}{peer_texpr}当面碰头/交接{early_note}[{old_idx}]。'
                        )
                    changed = True
                elif peer_pl in clean_peer_ans and peer_tm in clean_peer_ans:
                    if peer_qkind == 'daily_fixed' and f'{peer_tm}前' in new_answer and not re.search(rf'{re.escape(peer_tm)}前[^。；;\n]*(?:不行|不能|不算)', new_answer):
                        new_answer = new_answer.replace(f'{peer_tm}前', peer_texpr)
                        changed = True
                    false_new_pat = re.compile(
                        r'[，,]?\s*(?:因此|故|所以)?(?<![不未])(?:已按|按|适用|执行|依)新(?:规定|通告|通知|规)(?:执行|办理)?'
                    )
                    if false_new_pat.search(new_answer):
                        new_answer = false_new_pat.sub(
                            f'，但该新规只改{changed_obj}、其余照原章办理[{new_idx}]，故{peer_obj}未调整（未换地方）、仍按原规定执行',
                            new_answer,
                            count=1,
                        )
                        changed = True
                    elif changed_obj not in new_answer:
                        new_answer = f'新规自{new_dt_str}起只改{changed_obj}、其余照原章办理[{new_idx}]；' + new_answer
                        changed = True
                break

    # 2f. Per-sentence absent-code single-sheet citation hygiene (NEVER clobber sibling policy sentences!)
    q_codes_absent = [c for c in re.findall(r'[A-Za-z]{1,8}[-_]\d+', question or '') if c.casefold() not in all_ev.casefold()]
    if q_codes_absent and sources and re.search(r'未提及|未找到|找不到|没有|不存在|未记载|查不到', new_answer):
        named_ws_idxs = []
        for s in sources:
            m_ws = re.search(r'工作表[:：]\s*([^\s·/|，,；;\n]+)', str(s.get('location') or '') + '\n' + str(s.get('evidence') or ''))
            if m_ws and m_ws.group(1).strip() in (question or '') and isinstance(s.get('index'), int):
                named_ws_idxs.append(int(s['index']))
        if len(named_ws_idxs) == 1:
            keep_i = named_ws_idxs[0]
            sent_parts = re.split(r'([。！？!?\n]+)', new_answer)
            rebuilt_parts: list[str] = []
            cites_fixed = False
            for idx_p in range(0, len(sent_parts), 2):
                s_body = sent_parts[idx_p]
                s_sep = sent_parts[idx_p + 1] if idx_p + 1 < len(sent_parts) else ''
                mentions_absent_code = any(ac.casefold() in s_body.casefold() for ac in q_codes_absent)
                if mentions_absent_code and re.search(r'未提及|未找到|找不到|没有|不存在|未记载|查不到', s_body):
                    s_cites = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', s_body)}
                    if s_cites and s_cites != {keep_i}:
                        s_body = re.sub(r'(?:\[\s*\d+\s*\])+', f'[{keep_i}]', s_body)
                        cites_fixed = True
                rebuilt_parts.append(s_body + s_sep)
            if cites_fixed:
                new_answer = ''.join(rebuilt_parts)
                changed = True

    # 2c. Clean misleading "适用新规" transition when applying unchanged baseline rule
    if re.search(r'未改|未换|没有改|没有换|没换|没改|不改|不换|照原章|办法不变', new_answer) and re.search(r'(?<![不未])适用新规', new_answer):
        new_answer = re.sub(
            r'[，,]?\s*(?:因此|故|所以|应|仍)?(?<![不未])适用新规(?:定)?',
            '，新通告仅调整另一对象，其余照原章办理',
            new_answer,
        )
        changed = True

    # 2g. Role-table swap contradiction & column-scoped threshold comparator guards
    if sources:
        from ..markdown_table_spans import parse_document_kv_tables, parse_markdown_tables, _has_role_swap, _norm_plain, _strip_formula_suffix
        from ..ledger_semantics import normalize_numerals_in_text, _distinctive_entity_prefixes
        q_plain_rc = _norm_plain(question or '')
        for s_tbl in sources:
            s_t_idx = s_tbl.get('index')
            if not isinstance(s_t_idx, int):
                continue
            for tbl_rc in parse_markdown_tables(str(s_tbl.get('evidence', ''))) + parse_document_kv_tables(str(s_tbl.get('evidence', ''))):
                hdrs_rc = tbl_rc['headers']
                if len(hdrs_rc) < 3:
                    continue
                queried_rc_rows = [
                    r_rc for r_rc in tbl_rc['rows']
                    if r_rc['cells'] and any(cand in q_plain_rc for cand in _distinctive_entity_prefixes(_strip_formula_suffix(r_rc['cells'][0])))
                ]
                if len(queried_rc_rows) != 1:
                    continue
                cells_rc = [_strip_formula_suffix(c).strip() for c in queried_rc_rows[0]['cells']]
                if len(cells_rc) == len(hdrs_rc) and all(re.fullmatch(r'[\u4e00-\u9fff]{2,6}', v) for v in cells_rc[1:]) and len(set(cells_rc[1:])) == len(cells_rc[1:]):
                    if _has_role_swap(hdrs_rc, cells_rc, re.sub(r'\[\d+\]', '', new_answer)):
                        verdict_pre = '不对（与记录不符）。' if re.search(r'吧[？?]?$|是不是|对下|对不对|对吗|核对', question or '') else ''
                        pairs_str = '，'.join(f'{h.strip()}是{v}' for h, v in zip(hdrs_rc[1:], cells_rc[1:]))
                        new_answer = f'{verdict_pre}{cells_rc[0]}的{pairs_str}[{s_t_idx}]。'
                        changed = True
                        break

        # Column-scoped sign direction completion (when direction is explicitly asked) & threshold comparator (`>=` vs `>`)
        from ..ledger_semantics import parse_column_sign_conventions
        asks_dir_explicit = bool(re.search(r'方向|表示什么|代表什么|偏哪|往哪', question or ''))
        if asks_dir_explicit:
            for s_sd in sources:
                ev_sd = str(s_sd.get('evidence', ''))
                for tbl_sd in parse_markdown_tables(ev_sd):
                    hdrs_sd = tbl_sd['headers']
                    convs_sd = parse_column_sign_conventions(ev_sd, hdrs_sd)
                    if not convs_sd:
                        continue
                    q_rows_sd = [
                        rsd for rsd in tbl_sd['rows']
                        if rsd['cells'] and any(cand in q_plain_rc for cand in _distinctive_entity_prefixes(rsd['cells'][0]))
                    ]
                    if len(q_rows_sd) != 1:
                        continue
                    for c_i, cell_sd in enumerate(q_rows_sd[0]['cells']):
                        conv_c = convs_sd.get(c_i)
                        cs_sd = cell_sd.strip().replace('−', '-')
                        if conv_c and re.fullmatch(r'[+-]?\d+(?:\.\d+)?', cs_sd) and float(cs_sd) != 0:
                            dw_sd = conv_c['neg'] if float(cs_sd) < 0 else conv_c['pos']
                            hdr_clean_sd = re.sub(r'[（(][^）)]*[）)]', '', hdrs_sd[c_i]).strip()
                            if dw_sd and dw_sd not in new_answer and hdr_clean_sd in new_answer and cs_sd in new_answer:
                                ins_pat = re.compile(rf'({re.escape(hdr_clean_sd)}(?:差)?\s*(?:为|是|=)?\s*{re.escape(cs_sd)})')
                                if ins_pat.search(new_answer):
                                    new_answer = ins_pat.sub(rf'\1（表示{dw_sd}）', new_answer, count=1)
                                    changed = True

        direction_only_rc = bool(re.search(
            r'只看方向|只要方向|只问方向|只答方向|只核对方向|只帮我核对方向|别给做法|不给做法|别写处置|不写处置|别给处置|不给处置|不要处置|不谈处置|只问[\u4e00-\u9fff]{1,6}[。？?]?$|只对照|仅对照|只对比|仅对比',
            (question or '').strip(),
        ))
        if direction_only_rc:
            # Strip unasked threshold-disposal lines if the model leaked them despite direction-only restriction
            kept_dir_lines = [
                ln for ln in new_answer.splitlines()
                if ln.strip() and not re.search(r'(?:达到|超过)\s*\d+[^。\n]{0,14}(?:就|时|才|含等号|不含等号)|尚未制定处置标准', ln)
            ]
            if kept_dir_lines and len(kept_dir_lines) < len([ln for ln in new_answer.splitlines() if ln.strip()]):
                cand_dir_ans = '\n'.join(kept_dir_lines).strip()
                if re.search(r'\[\s*\d+\s*\]', cand_dir_ans):
                    new_answer = cand_dir_ans
                    changed = True
        if not direction_only_rc:
            parsed_col_thresholds: list[dict] = []
            for s_r in sources:
                r_idx_s = s_r.get('index')
                if not isinstance(r_idx_s, int):
                    continue
                ev_norm_num = normalize_numerals_in_text(str(s_r.get('evidence', '')))
                for sent_th in re.split(r'[。！？!?\n]+', ev_norm_num):
                    sent_th = sent_th.strip()
                    if not sent_th or sent_th.startswith('|') or re.search(r'为正表示|为负表示|正值为|负值为|正数为|负数为', sent_th):
                        continue
                    m_gt = re.search(
                        r'([\u4e00-\u9fff]{2,10}?)(?:的)?(?:偏离幅度|偏差幅度|绝对值|幅度)?(?:超过|大于|高于)\s*(\d+(?:\.\d+)?)\s*([\u4e00-\u9fffA-Za-z%]{0,4}?)\s*(?:才|方|始|即|就|须|应|要)([^，,。；;\n]{2,14})(?:[，,]\s*(?:等于或小于|不超过|小于或等于|未超过|不大于)\s*\d+(?:\.\d+)?\s*(?=\3)\3\s*([^。；;\n]{2,14}))?',
                        sent_th,
                    )
                    if m_gt:
                        c_n, th_s, u_s, t_act, s_act = m_gt.groups()
                        parsed_col_thresholds.append({
                            'r_idx': r_idx_s, 'col_norm': _norm_plain(c_n), 'op': '>',
                            'th_val': float(th_s), 'th_str': th_s, 'unit': (u_s or '').strip(),
                            'trig_act': t_act.strip(), 'safe_act': (s_act or '').strip(),
                        })
                        continue
                    m_ge = re.search(
                        r'([\u4e00-\u9fff]{2,10}?)(?:的)?(?:偏离幅度|偏差幅度|绝对值|幅度)?(?:达到(?:或超过)?|不少于|不低于|大于或等于)\s*(\d+(?:\.\d+)?)\s*([\u4e00-\u9fffA-Za-z%]{0,4}?)\s*(?:就|即|须|应|要|才)([^，,。；;\n]{2,14})(?:[，,]\s*(?:低于|不足|小于|未达到|不到)\s*\d+(?:\.\d+)?\s*(?=\3)\3\s*([^。；;\n]{2,14}))?',
                        sent_th,
                    )
                    if m_ge:
                        c_n, th_s, u_s, t_act, s_act = m_ge.groups()
                        parsed_col_thresholds.append({
                            'r_idx': r_idx_s, 'col_norm': _norm_plain(c_n), 'op': '>=',
                            'th_val': float(th_s), 'th_str': th_s, 'unit': (u_s or '').strip(),
                            'trig_act': t_act.strip(), 'safe_act': (s_act or '').strip(),
                        })

            if parsed_col_thresholds:
                for s_t in sources:
                    for tbl_m in parse_markdown_tables(str(s_t.get('evidence', ''))):
                        hdrs_m = tbl_m['headers']
                        q_rows_m = [
                            rm for rm in tbl_m['rows']
                            if rm['cells'] and any(cand in q_plain_rc for cand in _distinctive_entity_prefixes(rm['cells'][0]))
                        ]
                        if len(q_rows_m) != 1:
                            continue
                        row_cells_m = q_rows_m[0]['cells']

                        # Evaluate every column rule on this row
                        col_evals: list[dict] = []
                        for rule_th in parsed_col_thresholds:
                            c_norm = rule_th['col_norm']
                            c_stem = re.sub(r'(?:偏移|偏差|差值|时差|漂移|读数|差)$', '', c_norm)
                            matched_c_idx = None
                            for c_idx_m, h_m in enumerate(hdrs_m):
                                h_norm = _norm_plain(re.sub(r'[（(][^）)]*[）)]', '', h_m))
                                if c_idx_m > 0 and c_idx_m < len(row_cells_m) and (c_norm in h_norm or h_norm in c_norm or (len(c_stem) >= 2 and c_stem in h_norm)):
                                    matched_c_idx = c_idx_m
                                    break
                            if matched_c_idx is None:
                                continue
                            raw_v = row_cells_m[matched_c_idx].strip().replace('−', '-')
                            if not re.fullmatch(r'[+-]?\d+(?:\.\d+)?', raw_v):
                                continue
                            abs_v = abs(float(raw_v))
                            trig = (abs_v > rule_th['th_val']) if rule_th['op'] == '>' else (abs_v >= rule_th['th_val'])
                            col_evals.append({
                                **rule_th,
                                'hdr': re.sub(r'[（(][^）)]*[）)]', '', hdrs_m[matched_c_idx]).strip(),
                                'col_stem': c_stem if len(c_stem) >= 2 else c_norm[:2],
                                'raw_v': raw_v,
                                'abs_v': int(abs_v) if abs_v.is_integer() else abs_v,
                                'triggered': trig,
                            })

                        if not col_evals:
                            continue

                        # Repair per-column segments strictly within clauses belonging to that column!
                        semi_chunks = re.split(r'([；;。\n]+)', new_answer)
                        rebuilt_chunks: list[str] = []
                        th_changed = False
                        any_trig = any(ce['triggered'] for ce in col_evals)
                        any_not_trig = any(not ce['triggered'] for ce in col_evals)

                        for ch_i in range(0, len(semi_chunks), 2):
                            chunk_txt = semi_chunks[ch_i]
                            chunk_sep = semi_chunks[ch_i + 1] if ch_i + 1 < len(semi_chunks) else ''
                            if not chunk_txt.strip():
                                rebuilt_chunks.append(chunk_txt + chunk_sep)
                                continue

                            # Fix false bundled summary clause when one column triggered and another did not
                            has_col_name_in_ch = any(ce['col_stem'] in chunk_txt or ce['col_norm'] in _norm_plain(chunk_txt) for ce in col_evals)
                            has_false_bundle_act = (
                                any_trig and any_not_trig and not has_col_name_in_ch and (
                                    bool(re.search(r'(?<![不未没])(?:一起上|都上|都要|均需|都得|一并)', chunk_txt))
                                    or (
                                        any(ce['triggered'] and ce['trig_act'] in chunk_txt for ce in col_evals)
                                        and any(
                                            (not ce['triggered'])
                                            and bool(re.search(rf'(?<![不未没免无])(?<!无需)(?<!不用)(?<!不必){re.escape(ce["trig_act"])}', chunk_txt))
                                            for ce in col_evals
                                        )
                                    )
                                )
                            )
                            if has_false_bundle_act:
                                trig_items = [
                                    f'{ce["hdr"]}（达到{ce["th_str"]}{ce["unit"]}即触发）应{ce["trig_act"]}'
                                    if ce['op'] == '>=' else f'{ce["hdr"]}应{ce["trig_act"]}'
                                    for ce in col_evals if ce['triggered']
                                ]
                                safe_items = [
                                    f'{ce["hdr"]}（须超过{ce["th_str"]}{ce["unit"]}才触发，等于{ce["th_str"]}{ce["unit"]}未超过）{ce["safe_act"] or ("不" + ce["trig_act"])}'
                                    if ce['op'] == '>' else f'{ce["hdr"]}{ce["safe_act"] or ("不" + ce["trig_act"])}'
                                    for ce in col_evals if not ce['triggered']
                                ]
                                cites_in_ch = ''.join(re.findall(r'\[\s*\d+\s*\]', chunk_txt))
                                prefix_w = '踩线按各栏规则区分：' if re.search(r'踩线|压线|等于阈值', chunk_txt) else '不对，'
                                chunk_txt = f'{prefix_w}{"；".join(trig_items)}，而{"；".join(safe_items)}{cites_in_ch}'
                                th_changed = True
                                rebuilt_chunks.append(chunk_txt + chunk_sep)
                                continue

                            cols_in_chunk = [ce for ce in col_evals if ce['col_stem'] in chunk_txt or ce['col_norm'] in _norm_plain(chunk_txt)]
                            if len(cols_in_chunk) >= 2:
                                comma_subs = re.split(r'([，,]+)', chunk_txt)
                            else:
                                # Keep whole single-column sentence intact so repeated action mentions (e.g. "达到X标准，应X") are replaced together!
                                comma_subs = [chunk_txt]

                            fixed_subs: list[str] = []
                            for cs_i in range(0, len(comma_subs), 2):
                                sub_t = comma_subs[cs_i]
                                sub_sep = comma_subs[cs_i + 1] if cs_i + 1 < len(comma_subs) else ''
                                target_ces = [ce for ce in col_evals if ce['col_stem'] in sub_t or ce['col_norm'] in _norm_plain(sub_t)]
                                if not target_ces and len(cols_in_chunk) == 1:
                                    target_ces = cols_in_chunk
                                if len(target_ces) == 1:
                                    ce = target_ces[0]
                                    t_act = ce['trig_act']
                                    # Mask out quoted rule phrases like “超过4才X” before checking whether the clause's own verdict asserts X
                                    masked_sub = re.sub(rf'(?:超过|达到)[^，,。；;\n]{{0,6}}(?:才|就){re.escape(t_act)}', lambda m_q: '§' * len(m_q.group(0)), sub_t)
                                    unneg_pat = re.compile(
                                        rf'(?<![不未没免无])(?<!无需)(?<!不用)(?<!不必)(?<!不该)(?<!不应)(?:(?:因此|所以|故)[，,]?\s*)?(?:(?:已)?(?:达到|超过)[^，,。；;\n]{{0,10}}标准[，,]?\s*)?(?:该|应该|应当|需要|需|须|应|必须|要|得|就|也应|也要|一并)?\s*{re.escape(t_act)}'
                                    )
                                    neg_pat = re.compile(rf'(?:不|无需|不用|不必|未达到[^，,。；;\n]{{0,6}}){re.escape(t_act)}')
                                    if not ce['triggered'] and (unneg_pat.search(masked_sub) or (ce['op'] == '>' and '含等号' in sub_t and '不含等号' not in sub_t)):
                                        cites_sub = ''.join(re.findall(r'\[\s*\d+\s*\]', sub_t))
                                        if ce['safe_act']:
                                            m_pos = unneg_pat.search(masked_sub)
                                            if m_pos:
                                                rep_phrase = f'未超过{ce["th_str"]}{ce["unit"]}，{ce["safe_act"]}'
                                                sub_t = sub_t[:m_pos.start()] + rep_phrase + sub_t[m_pos.end():]
                                                sub_t = re.sub(rf'(?:已)?(?:达到|超过)\s*{re.escape(ce["th_str"])}\s*{re.escape(ce["unit"])}?\s*(?=未超过)', '', sub_t)
                                            else:
                                                sub_t = f'{ce["hdr"]}为{ce["raw_v"]}，未超过{ce["th_str"]}{ce["unit"]}，{ce["safe_act"]}{cites_sub}'
                                        else:
                                            sub_t = (
                                                f'{ce["hdr"]}为{ce["raw_v"]}（绝对值{ce["abs_v"]}），'
                                                f'规则为超过{ce["th_str"]}{ce["unit"]}才{t_act}（不含等号），等于{ce["th_str"]}{ce["unit"]}未超过，不{t_act}{cites_sub}'
                                                if ce['op'] == '>' and ce['abs_v'] == ce['th_val']
                                                else f'{ce["hdr"]}为{ce["raw_v"]}（绝对值{ce["abs_v"]}），未超过{ce["th_str"]}{ce["unit"]}，不{t_act}{cites_sub}'
                                            )
                                        th_changed = True
                                    elif ce['triggered'] and neg_pat.search(masked_sub):
                                        cmp_w = '超过' if ce['op'] == '>' else '达到'
                                        sub_t = neg_pat.sub(f'绝对值{ce["abs_v"]}{cmp_w}{ce["th_str"]}{ce["unit"]}，应{t_act}', sub_t, count=1)
                                        th_changed = True
                                fixed_subs.append(sub_t + sub_sep)
                            rebuilt_chunks.append(''.join(fixed_subs) + chunk_sep)

                        if th_changed:
                            new_answer = ''.join(rebuilt_chunks)
                            changed = True

    ev_th_acts = [
        m_ta.group(1).strip()
        for s in sources
        for m_ta in re.finditer(
            r'(?:超过|大于|高于|达到|满|不少于|不低于)\s*\d+(?:\.\d+)?\s*[^\d，,。；;\n]{0,4}?\s*(?:才|时|就|即|须|应|要)\s*([^。；;\n，,]{2,14})',
            str(s.get('evidence', '')),
        )
    ]
    if re.search(r'无需|无偏差|不暂停|维持原样|免调|照常|与基准相同|不贴|不系|不停', new_answer) and (
        bool(re.search(r'暂停复校|调整|调位|重做|停用|复调|停火|更换|送检|复测', new_answer))
        or any(act_t and act_t in new_answer for act_t in ev_th_acts)
    ):
        asym_bad_re = re.compile(r'(?:[，,；;。\n]\s*)+(?:结论\s*[：:]?\s*)?(?:因此|所以|故|综上)?[，,]?\s*(?:两项|两个标记)(?:均未|都未|均没|都没|都不用|都|均)[“「『‘\']?(?:过行|过关|通过|超标|达标|使用|做)?[”」』’\']?[^。\n]*[。]?')
        if asym_bad_re.search(new_answer):
            new_answer = asym_bad_re.sub('；因此不能两项一概而论（仅一项无需处置，另一项已达/超阈值须按规处置）。', new_answer)
            changed = True

    # 3. Restore restrictive actor/object eligibility modifiers & conditional signing triggers omitted during paraphrasing
    by_idx = {s.get('index'): str(s.get('evidence', '')) for s in sources if s.get('index')}
    for idx, ev in by_idx.items():
        if not re.search(rf'\[\s*{int(idx)}\s*\]', new_answer):
            continue
        for mod_m in _RESTRICTIVE_MOD_RE.finditer(ev):
            mod = mod_m.group('mod')
            noun = mod_m.group('noun')
            pred_head = mod_m.group('pred')[:3]
            mod_core = mod[:-1]
            target_seq = noun + pred_head
            if target_seq in new_answer and mod_core not in new_answer:
                restore_pat = re.compile(rf'(?<=[在由安排让请派供把将])({re.escape(noun)})(?={re.escape(pred_head)})')
                if restore_pat.search(new_answer):
                    new_answer = restore_pat.sub(mod + r'\1', new_answer, count=1)
                    changed = True
        never_m = re.search(r'从未参与([^的，,。；;\s]{2,6})', ev)
        if never_m:
            exact_term = never_m.group(1)
            expanded_pat = re.compile(rf'从未参与过?[^，,。；;\n]{{0,6}}?的?{re.escape(exact_term)}')
            if f'从未参与{exact_term}' not in new_answer and expanded_pat.search(new_answer):
                new_answer = expanded_pat.sub(f'从未参与{exact_term}', new_answer)
                changed = True
        act_dg_m = re.search(r'(?:参与过|参加过)([^，,。；;\n]{2,12}?)(?:的人|人员)(核签|复签|复核|签发|签字|签了)[，,]\s*([^，,。；;\n]{0,10}?(?:降为|降级为|改作|只能记作)([\u4e00-\u9fff]{2,8}))', ev)
        if act_dg_m:
            part_obj, act_verb, dg_phrase, dg_doc = act_dg_m.groups()
            # Fix hallucinated downgrade document name when source specifies an exact downgraded title
            wrong_dg_pat = re.compile(r'(?:会)?(?:变成|变为|降成|降为|改为)([\u4e00-\u9fff]{2,8})')
            for m_wdg in list(wrong_dg_pat.finditer(new_answer)):
                if m_wdg.group(1) != dg_doc and dg_doc in new_answer:
                    new_answer = new_answer[:m_wdg.start()] + f'{dg_phrase}[{idx}]' + new_answer[m_wdg.end():]
                    changed = True
                    break
            dg_pat = re.compile(rf'((?:参与过|参加过){re.escape(part_obj)}[^，,。；;\n]{{0,6}})([，,]\s*(?:则|就|会)?[^，,。；;\n]{{0,8}}?降为)')
            m_ans_dg = dg_pat.search(new_answer)
            if m_ans_dg and act_verb not in m_ans_dg.group(1) and '签' not in m_ans_dg.group(1):
                new_answer = dg_pat.sub(rf'\1并实际{act_verb}时\2', new_answer, count=1)
                changed = True
            qual_m = re.search(r'([^。；;\n]{2,20}?(?:须由|必须由|应由|仅限)从未参与[^。；;\n]{2,18})', ev)
            if qual_m and dg_doc in new_answer and '从未参与' not in new_answer and re.search(r'谁能|谁有资格|签|降|变啥|会变', question or ''):
                new_answer = f'{qual_m.group(1)}[{idx}]；' + new_answer
                changed = True
        dg_m = re.search(r'只能记作([\u4e00-\u9fff]{2,6})[，,]\s*不能(?:用作|作为|算作)([\u4e00-\u9fff]{2,8})', ev)
        if dg_m:
            dg_role, target_role = dg_m.groups()
            if dg_role not in new_answer and re.search(rf'不能(?:算作|用作|作为|记作|算){re.escape(target_role)}', new_answer):
                new_answer = re.sub(
                    rf'(不能(?:算作|用作|作为|记作|算){re.escape(target_role)})',
                    rf'只能记作{dg_role}，\1',
                    new_answer,
                    count=1,
                )
                changed = True

    # 4. Table-cell false-refusal guard: never deny a requested column value when the uniquely matched row in supplied sources states it
    if sources and re.search(r'未提及|未说明|未明确|未记载|未提供|没有提及|没有说明|没有提供|未写明', new_answer):
        from ..markdown_table_spans import parse_document_kv_tables, parse_markdown_tables, _norm_plain, _strip_formula_suffix
        from ..ledger_semantics import _distinctive_entity_prefixes
        q_norm_cell = _norm_plain(question or '')
        for s_tc in sources:
            tc_idx = s_tc.get('index')
            if not isinstance(tc_idx, int):
                continue
            ev_tc = str(s_tc.get('evidence', ''))
            for tbl_tc in parse_markdown_tables(ev_tc) + parse_document_kv_tables(ev_tc):
                hdrs_tc = tbl_tc['headers']
                if len(hdrs_tc) < 2:
                    continue
                ent_col_tc = None
                matched_tc_rows = []
                for cand_col in range(len(hdrs_tc)):
                    m_rows_c = [
                        r_tc for r_tc in tbl_tc['rows']
                        if len(r_tc['cells']) > cand_col
                        and any(cand in q_norm_cell for cand in _distinctive_entity_prefixes(_strip_formula_suffix(r_tc['cells'][cand_col])))
                    ]
                    if len(m_rows_c) == 1:
                        ent_col_tc = cand_col
                        matched_tc_rows = m_rows_c
                        break
                if ent_col_tc is None or len(matched_tc_rows) != 1:
                    continue
                cells_tc = [_strip_formula_suffix(c).strip() for c in matched_tc_rows[0]['cells']]
                ent_tc = cells_tc[ent_col_tc]
                for col_i in range(min(len(hdrs_tc), len(cells_tc))):
                    if col_i == ent_col_tc:
                        continue
                    h_clean_tc = re.sub(r'[（(][^）)]*[）)]', '', hdrs_tc[col_i]).strip()
                    h_norm_tc = _norm_plain(h_clean_tc)
                    v_tc = cells_tc[col_i].strip()
                    if len(h_norm_tc) < 2 or not v_tc or v_tc in ('-', '—', '/', '无', '暂无', '待定'):
                        continue
                    if h_norm_tc in q_norm_cell and v_tc not in new_answer:
                        neg_col_re = re.compile(
                            rf'[^，,。！？!?\n]*(?:未提及|未说明|未明确|未记载|未提供|没有提及|没有说明|没有提供|未写明)[^，,。！？!?\n]*{re.escape(h_clean_tc[:2])}[^，,。！？!?\n]*[。！？!?]?'
                        )
                        if neg_col_re.search(new_answer):
                            replacement_clause = f'{ent_tc}的{h_clean_tc}为{v_tc}[{tc_idx}]。'
                            new_answer = neg_col_re.sub(replacement_clause, new_answer, count=1).strip()
                            changed = True
                            break
                if changed:
                    break

    # 4a. Cross-table inventory operand verification (shared with prompt annotation and span highlighting)
    if sources:
        from ..ledger_semantics import bind_cross_table_inventory
        inv_bound = bind_cross_table_inventory(question, list(sources))
        if inv_bound is not None:
            clean_inv = re.sub(r'\[\s*\d+\s*\]', '', new_answer)
            ans_nums_inv = {
                float(x) if '.' in x else int(x)
                for x in re.findall(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])', clean_inv)
            }
            ent_inv = inv_bound['entity']
            mat_inv = inv_bound.get('material') or ''
            u_inv = inv_bound.get('unit') or ''
            mat_phrase = f'的{mat_inv}' if mat_inv else ''
            note_inv = inv_bound.get('no_adjust_note')
            note_idx = note_inv.get('source_index') if note_inv else None

            if inv_bound['status'] == 'resolved':
                op_r = inv_bound['opening_row']
                out_rs = inv_bound['outbound_rows']
                add_rs = inv_bound.get('addition_rows') or ()
                has_open = op_r['qty_val'] in ans_nums_inv
                has_out = all(r['qty_val'] in ans_nums_inv for r in out_rs)
                has_rem = inv_bound['remaining'] in ans_nums_inv
                comp_hit = any(
                    v in ans_nums_inv and not re.search(rf'(?:而非|不是|不借用|不得借用|勿混用)[^。；;\n]{{0,12}}{re.escape(str(v))}', clean_inv)
                    for v in (inv_bound.get('competing_values') or ())
                )
                fake_hit = any(v in ans_nums_inv for v in (inv_bound.get('forbidden_fake_results') or ()))
                if not (has_open and has_out and has_rem) or comp_hit or fake_hit:
                    op_idx = op_r['source_index']
                    out_clause = '、'.join(f'{r["sheet"]}{r["qty_hdr"]}{r["qty_val"]}{u_inv}[{r["source_index"]}]' for r in out_rs)
                    add_clause = (
                        '，另补退' + '、'.join(f'{r["qty_val"]}{u_inv}[{r["source_index"]}]' for r in add_rs)
                        if add_rs else ''
                    )
                    no_adj_clause = f'，当班无补货、无退回[{note_idx}]' if isinstance(note_idx, int) else ''
                    expr_tokens = [str(op_r['qty_val'])] + [f'- {r["qty_val"]}' for r in out_rs] + [f'+ {r["qty_val"]}' for r in add_rs]
                    calc_cites = ''.join(
                        f'[{i}]' for i in dict.fromkeys(
                            x for x in [op_idx, *(r['source_index'] for r in out_rs), *(r['source_index'] for r in add_rs)]
                            if isinstance(x, int)
                        )
                    )
                    new_answer = (
                        f'{ent_inv}{mat_phrase}在{op_r["sheet"]}中{op_r["qty_hdr"]}为{op_r["qty_val"]}{u_inv}[{op_idx}]，'
                        f'{out_clause}{add_clause}{no_adj_clause}，'
                        f'还余{" ".join(expr_tokens)} = {inv_bound["remaining"]}{u_inv}{calc_cites}。'
                    )
                    changed = True

            elif inv_bound['status'] == 'missing_opening':
                op_idx = inv_bound.get('opening_source_index')
                op_sheet = inv_bound.get('opening_sheet') or '期初盘点表'
                out_rs = inv_bound['outbound_rows']
                borrowed_fake = any(v in ans_nums_inv for v in (inv_bound.get('forbidden_fake_results') or ()))
                asserts_sub_eq = bool(re.search(r'\d+(?:\.\d+)?\s*[-−]\s*\d+(?:\.\d+)?\s*=\s*\d+(?:\.\d+)?', clean_inv))
                states_missing = bool(re.search(
                    r'缺少|缺乏|缺失|未记录|未登记|没有记录|没有登记|无[^。；;\n]{0,14}(?:期初|开班|盘点|启封|初始|备料|实存|领用前|记录)|无法计算|不能计算|无法确定',
                    clean_inv,
                ))
                has_out = all(r['qty_val'] in ans_nums_inv for r in out_rs)
                if borrowed_fake or asserts_sub_eq or not states_missing or not has_out:
                    op_cite = f'[{op_idx}]' if isinstance(op_idx, int) else ''
                    out_clause = '、'.join(f'{r["sheet"]}{r["qty_hdr"]}为{r["qty_val"]}{u_inv}[{r["source_index"]}]' for r in out_rs)
                    out_cites = ''.join(
                        f'[{i}]' for i in dict.fromkeys(r['source_index'] for r in out_rs if isinstance(r.get('source_index'), int))
                    )
                    new_answer = (
                        f'{op_sheet}中缺少{ent_inv}{mat_phrase}的期初/盘点记录（不得借用同材料其他对象的数值）{op_cite}；'
                        f'仅查到{out_clause}，因缺少{ent_inv}的期初量，无法计算剩余数量{op_cite}{out_cites}。'
                    )
                    changed = True

    # 4b. Missing-duration per-diem guard: never fabricate "2 days" solely from a general "departure/return count as 1 day" rule when target trip days & dates are absent
    if sources and needs_calculation(question or '') and re.search(r'元|钱|补|费|报销|酬|津贴', question or ''):
        q_has_explicit_days = bool(
            re.search(
                r'(?:\d+|[一二两三四五六七八九十]+)\s*(?:个)?(?:出差|驻外|驻场|驻点|巡检|巡测|培训|参会|外勤)?(?:天|日)(?![期号])',
                re.sub(r'\d{1,2}\s*月\s*\d{1,2}\s*[日号]', ' ', question or ''),
            )
        )
        rate_src = None
        for s_pd in sources:
            ev_pd = str(s_pd.get('evidence', ''))
            m_pd = re.search(
                r'(每(?:人)?(?:每)?(?:个)?(?:出差|培训|参会|驻外|驻场|外勤)?(?:天|日)[^。；;\n]{0,12}?(\d+(?:\.\d+)?)\s*元)',
                ev_pd,
            )
            if m_pd and isinstance(s_pd.get('index'), int):
                rate_src = (int(s_pd['index']), m_pd.group(1).strip(), float(m_pd.group(2)))
                break
        if rate_src is not None and not q_has_explicit_days:
            r_pd_idx, r_pd_phrase, r_pd_val = rate_src
            raw_non_rule_sents = [
                sent_x.strip()
                for s_x in sources
                for sent_x in re.split(r'[。！？!?\n]+', str(s_x.get('evidence', '')))
                if sent_x.strip()
                and not re.search(r'每(?:人)?(?:每)?(?:个)?(?:出差|培训|参会|驻外|驻场|外勤)?(?:天|日)|出发日.*返程日.*按一|按1个?出差日', sent_x)
            ]
            q_lead_m = re.match(r'^(?:请问|帮我(?:查下|算下|看看)\s*)?([\u4e00-\u9fff]{2,4}?)(?:参加|负责|赴|去|这次|这趟|这回|那趟|在|出差|驻外|驻场)', (question or '').strip())
            q_lead_subj = q_lead_m.group(1) if q_lead_m else ''
            q_grams_pd = _distinctive_query_ngrams(question or '') - {'参加', '负责', '出差', '驻外', '驻场', '巡展', '巡检', '工作'}
            all_non_rule_txt = '\n'.join(raw_non_rule_sents)
            matched_q_grams = {g for g in q_grams_pd if g in all_non_rule_txt}
            subj_sents_pd = []
            for sx in raw_non_rule_sents:
                if re.search(r'尚未登记|未登记|没有登记|未记录|未提供.*(?:天数|日期)|(?:物料|库房|仓库|耗材)[^。；;\n]{0,10}(?:盘点|复盘|清点)', sx):
                    continue
                m_sx_subj = re.match(r'^([\u4e00-\u9fff]{2,4}?)(?:参加|负责|赴|去|出差|驻外|驻场|走访|送回|承担|在)', sx)
                if q_lead_subj and m_sx_subj and m_sx_subj.group(1) != q_lead_subj and q_lead_subj not in sx:
                    continue
                if matched_q_grams and not any(g in sx for g in matched_q_grams) and m_sx_subj:
                    continue
                subj_sents_pd.append(sx)
            joined_non_rule = '\n'.join(subj_sents_pd)
            joined_no_cal = re.sub(r'\d{1,2}\s*月\s*\d{1,2}\s*[日号]', ' ', joined_non_rule)
            has_explicit_days = bool(
                re.search(r'(?:共|计|为期|合计|出差|行程|持续|驻外|驻场)\s*(?:\d+|[一二两三四五六七八九十]+)\s*(?:个)?(?:出差)?(?:天|日)|(?:\d+|[一二两三四五六七八九十]+)\s*(?:个)?(?:出差日|天)(?:行程|出差)?', joined_no_cal)
            )
            distinct_dates = list(dict.fromkeys(re.findall(r'\d{1,2}\s*月\s*\d{1,2}\s*[日号]', joined_non_rule)))
            if not has_explicit_days and len(distinct_dates) < 2:
                if re.search(r'=\s*\d+(?:\.\d+)?\s*元|(?:共|一共|合计|可领|能拿)\s*\d+(?:\.\d+)?\s*元|×\s*2\s*天|2\s*×', new_answer) or (
                    str(int(r_pd_val * 2)) in new_answer and '无法推算天数' in new_answer
                ):
                    other_idxs = [int(s_x['index']) for s_x in sources if isinstance(s_x.get('index'), int) and int(s_x['index']) != r_pd_idx]
                    trip_cite = f'[{other_idxs[0]}]' if other_idxs else ''
                    new_answer = f'标准为{r_pd_phrase}[{r_pd_idx}]，但现有行程资料未提供具体出差天数或起止日期{trip_cite}，缺少天数信息，无法计算总金额[{r_pd_idx}]。'
                    changed = True

    # 5. Intra-answer self-contradictory or unasked "未提及..." tail pruning (preserves genuine missing-data / partial-missing answers)
    if re.search(r'未提及|未说明|未明确|未记载|未提供|没有提及|没有说明|未写明', new_answer):
        color_morpheme_re = re.compile(r'[红橙黄绿青蓝紫黑白灰棕褐粉金银铜杏墨]|琥珀|米白|米黄|象牙|卡其|藏青|孔雀蓝|松石|浅雾')
        # 5a. Intra-sentence compound-color contradiction ("材质为雾面琥珀棕马口铁[2]，但资料中未提及具体颜色[2]。")
        intra_color_re = re.compile(
            r'([^。！？!?\n]+?)[，,]\s*(?:但|不过|惟)?(?:现有|所给)?(?:资料|材料|原文|文中)?(?:中)?'
            r'(?:未提及|未说明|未明确|未记载|没有提及|没有说明)[^。！？!?\n]{0,8}?(?:具体|详细|明确)?(?:的)?(?:颜色|底色|配色)(?:\s*\[\s*\d+\s*\])*'
        )
        def _strip_intra_color(m_ic: re.Match) -> str:
            head_ic = m_ic.group(1)
            if color_morpheme_re.search(head_ic) and re.search(r'\[\s*\d+\s*\]', head_ic):
                return head_ic
            return m_ic.group(0)
        cand_ic = intra_color_re.sub(_strip_intra_color, new_answer)
        if cand_ic != new_answer:
            new_answer = cand_ic
            changed = True

        neg_marker_re = re.compile(
            r'(?:现有|所给|提供的)?(?:资料|材料|原文|文中|记录|文件)?(?:中)?(?:但|不过|另外)?(?:均)?'
            r'(?:未提及|未说明|未明确|未记载|未提供|没有提及|没有说明|未写明)(.+)'
        )
        miss_any_re = re.compile(r'未提及|未说明|未明确|未记载|未提供|没有提及|没有说明|未写明|无法计算|无法确定|缺少')
        sent_tokens = re.split(r'([。！？!?]+[）)]?|\n+)', new_answer)
        pos_bodies = [
            sent_tokens[k].strip()
            for k in range(0, len(sent_tokens), 2)
            if sent_tokens[k].strip()
            and re.search(r'\[\s*\d+\s*\]', sent_tokens[k])
            and not miss_any_re.search(sent_tokens[k])
        ]
        if pos_bodies:
            pos_joined = '。'.join(pos_bodies)
            pos_clean = re.sub(r'\[\s*\d+\s*\]', '', pos_joined)
            has_placement_step = bool(
                re.search(
                    r'(?:放回|放入|放进|放至|放在|交回|交到|交至|送回|送到|归还至|归还到|收进|收回|挂回|摆回|置于|存放在|暂存在)[\u4e00-\u9fffA-Za-z0-9]{2,18}',
                    pos_clean,
                )
            )
            has_color_value = bool(color_morpheme_re.search(pos_clean))
            pos_cites = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', pos_joined)}
            q_str = question or ''
            q_clauses_pre = [qc.strip() for qc in re.split(r'[，,]', q_str) if qc.strip()]
            q_situational_pre = ''
            q_situational_bgs: set[str] = set()
            q_queried_items: tuple[str, ...] = ()
            q_queried_items_covered = False
            if len(q_clauses_pre) >= 2 and not re.search(r'怎么|如何|哪|什么|啥|谁|几|多少|吗|否|呢', q_clauses_pre[0]):
                q_situational_pre = q_clauses_pre[0]
                q_sit_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', q_situational_pre))
                q_situational_bgs = {q_sit_cjk[i:i + 2] for i in range(max(0, len(q_sit_cjk) - 1))}
                m_pair_items = re.match(r'^([\u4e00-\u9fffA-Za-z0-9]{2,12}?)[和与及、]([\u4e00-\u9fffA-Za-z0-9]{2,12}?)(?:分别|各自)?(?:怎么|如何)', q_clauses_pre[1])
                if m_pair_items:
                    q_queried_items = (m_pair_items.group(1), m_pair_items.group(2))
                    if q_queried_items[0] in pos_clean and q_queried_items[1] in pos_clean:
                        q_queried_items_covered = True
            rebuilt_sents: list[str] = []
            pruned_neg = False
            for k in range(0, len(sent_tokens), 2):
                s_b = sent_tokens[k]
                s_sep = sent_tokens[k + 1] if k + 1 < len(sent_tokens) else ''
                s_b_clean = re.sub(r'\[\s*\d+\s*\]', '', s_b).strip()
                s_b_cites = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', s_b)}
                # Prune distractor-source commentary ("资料[2]未提及…不适用") when another source already answered
                if (
                    s_b.strip() not in pos_bodies
                    and pos_cites
                    and re.search(r'资料\s*\[\s*\d+\s*\][^。！？!?\n]{0,20}(?:未提及|不适用|无关)', s_b)
                    and (not s_b_cites or not (s_b_cites & pos_cites))
                ):
                    pruned_neg = True
                    continue
                # Prune situational-preamble "未提及/无法说明" note when all queried objects after the comma are already answered
                sb_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', s_b_clean))
                sb_bgs = {sb_cjk[i:i + 2] for i in range(max(0, len(sb_cjk) - 1))}
                if (
                    s_b.strip() not in pos_bodies
                    and q_situational_pre
                    and q_queried_items_covered
                    and (q_situational_pre in s_b_clean or len(q_situational_bgs & sb_bgs) >= 2)
                    and not any(it in s_b_clean for it in q_queried_items)
                    and re.search(r'未提及|未说明|未记载|无法说明', s_b_clean)
                ):
                    pruned_neg = True
                    continue
                m_neg = neg_marker_re.search(s_b_clean)
                if m_neg and s_b.strip() not in pos_bodies:
                    tail_txt = m_neg.group(1).strip(' ，,。；;：:')
                    sub_claims = [p.strip() for p in re.split(r'以及|或者|或|及|和|、', tail_txt) if p.strip()]
                    all_spurious = bool(sub_claims)
                    for sc in sub_claims:
                        # Require full item noun match in pos_clean so shared 2-char prefixes ("装订封套" vs "装订卡") keep valid missing notices
                        m_pref = re.match(r'^([\u4e00-\u9fffA-Za-z0-9]{2,10}?)的(.+)$', sc)
                        pref_ok = True
                        attr_part = sc
                        if m_pref:
                            pref_noun = re.sub(r'^(?:具体|相关|对应|该|此)', '', m_pref.group(1)).strip()
                            attr_part = m_pref.group(2).strip()
                            if len(pref_noun) >= 2 and pref_noun not in pos_clean:
                                pref_ok = False
                        contradicts_place = (
                            pref_ok
                            and has_placement_step
                            and bool(re.search(r'归还地点|放回地点|放回位置|存放地点|存放位置|放置地点|放置位置|收纳位置|收纳地点|交回地点|送交地点|放哪里|收哪里|归还位置', attr_part))
                        )
                        contradicts_color = (
                            pref_ok
                            and has_color_value
                            and bool(re.search(r'^(?:具体|详细|明确)?(?:的)?(?:颜色|底色|色号|配色)$', attr_part))
                        )
                        unasked_role_or_attr = (
                            (bool(re.search(r'责任人|负责人|经办人|审批人|保管人', sc)) and not bool(re.search(r'谁|哪位|责任人|负责人|经办|审批|保管', q_str)))
                            or (bool(re.search(r'联系方式|联系电话|手机号|分机', sc)) and not bool(re.search(r'联系|电话|手机|分机|号码', q_str)))
                            or (bool(re.search(r'罚款|押金|赔偿|预算', sc)) and not bool(re.search(r'罚|押金|赔|预算|钱|元|费|价|交多少|收多少', q_str)))
                        )
                        if not (contradicts_place or contradicts_color or unasked_role_or_attr):
                            all_spurious = False
                            break
                    if all_spurious:
                        pruned_neg = True
                        continue
                rebuilt_sents.append(s_b + s_sep)
            if pruned_neg:
                cand_pruned = ''.join(rebuilt_sents).strip()
                if cand_pruned and re.search(r'\[\s*\d+\s*\]', cand_pruned):
                    new_answer = cand_pruned
                    changed = True

    # 6. Procedural-vs-completed status guard: never convert a prescriptive procedure into an ungrounded "already done / ready for pickup" claim
    if sources and re.search(
        r'怎么(?:处理|操作|收|交|放|办|打包|归还|交付|送)|如何(?:处理|操作|收|交|放|办|打包|归还|交付|送)|步骤|流程',
        question or '',
    ):
        cited_nums_proc = {int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', new_answer)}
        cited_ev_proc = '\n'.join(
            str(s.get('evidence', '')) for s in sources
            if isinstance(s.get('index'), int) and (not cited_nums_proc or int(s['index']) in cited_nums_proc)
        )
        if (
            re.search(r'前[，,]?\s*先|先[^。；;\n]{1,22}再|一律|请先|请把|须先|应先', cited_ev_proc)
            and not re.search(r'已(?:经)?(?:打包|完成|放入|放进|放好|传到|上传|扫描|归还|送达|交回|就绪)|可直接取走', cited_ev_proc)
        ):
            proc_fixed = new_answer
            proc_fixed = re.sub(
                r'(?<![需应须要])已(?:经)?(?=(?:与|随|将|把)?[^，,。；;\n]{0,12}(?:一起)?(?:打包|扫描|传到|上传|放入|放进|归还|送至|交回))',
                '应先',
                proc_fixed,
            )
            proc_fixed = re.sub(r'[，,]?\s*因此[^，,。；;\n]{0,24}均在[^，,。；;\n]{0,12}(?:盘|夹|柜|架)中', '', proc_fixed)
            proc_fixed = re.sub(r'[，,]?\s*(?:客户|对方|船长)?可直接取走', '', proc_fixed)
            # Repair input-vs-product conflation & preserve main object in "主对象交付前，先把随附项一起打包/装入，再将产物放入…"
            for s_p in sources:
                p_idx = s_p.get('index')
                if not isinstance(p_idx, int) or (cited_nums_proc and int(p_idx) not in cited_nums_proc):
                    continue
                for sent_p in re.split(r'[。！？!?\r\n]+', str(s_p.get('evidence', ''))):
                    sent_p_s = sent_p.strip()
                    m_seq = re.match(
                        r'^\s*([^，,；;]{0,22}?[，,]?\s*先(?:把|将)([^，,；;]{2,20}?)一起(打包|装袋|装箱|封箱|压缩|(?:装入|封入|放入)[\u4e00-\u9fffA-Za-z0-9]{2,12})[，,]\s*再(?:将|把)([^，,；;]{2,14}?)(放入|放进|放至|存入|上传至|传到)([^。！？!?\n]+))$',
                        sent_p_s,
                    )
                    if not m_seq:
                        continue
                    full_seq, step1_obj, pack_v, step2_prod, put_v, dest_p = m_seq.groups()
                    prod_clean = step2_prod.strip()
                    sub_clean = re.sub(r'^(?:用到的|随附的|配套的|相关的)', '', step1_obj.strip()).strip()
                    m_main = re.match(r'^([\u4e00-\u9fffA-Za-z0-9]{2,14}?)(?:交给|交还|移交|提交|归还|发给|送交)', sent_p_s)
                    main_obj = m_main.group(1).strip() if m_main else ''
                    if prod_clean and prod_clean not in step1_obj:
                        conflated_step1 = bool(
                            re.search(
                                rf'{re.escape(prod_clean)}[^，,。；;：:\n]{{0,18}}(?:一起|需先|要先|应先|须先|先){re.escape(pack_v)}',
                                proc_fixed,
                            )
                        )
                        dropped_step2_prod = bool(
                            sub_clean
                            and sub_clean in proc_fixed
                            and dest_p.strip() in proc_fixed
                            and not re.search(rf'{re.escape(prod_clean)}[^，,。；;\n]{{0,12}}{re.escape(put_v)}', proc_fixed)
                        )
                        if conflated_step1 or dropped_step2_prod:
                            if main_obj and sub_clean:
                                proc_fixed = f'{main_obj}交付前，先把{step1_obj.strip()}随{main_obj}一起{pack_v}，再将{prod_clean}{put_v}{dest_p.strip()}[{p_idx}]。'
                            else:
                                proc_fixed = f'{full_seq.strip()}[{p_idx}]。'
                    if (
                        main_obj
                        and sub_clean
                        and sub_clean in proc_fixed
                        and f'一起{pack_v}' in proc_fixed
                        and not re.search(
                            rf'{re.escape(main_obj)}[^，,。；;\n]{{0,12}}一起{re.escape(pack_v)}|{re.escape(sub_clean)}[^，,。；;\n]{{0,8}}(?:随|与|和|同){re.escape(main_obj)}',
                            proc_fixed,
                        )
                    ):
                        proc_fixed = proc_fixed.replace(f'一起{pack_v}', f'随{main_obj}一起{pack_v}', 1)
                    break
            if proc_fixed != new_answer and re.search(r'\[\s*\d+\s*\]', proc_fixed):
                new_answer = proc_fixed
                changed = True

    # 7. Task-bound unit-rate completion when answer states missing workload + non-settlement on a money/subsidy question but omits the uniquely matched task unit rate
    if (
        sources
        and re.search(r'多少|几', question or '')
        and re.search(r'元|补贴|补助|津贴|劳务|报酬|报销|费用|工本费|计件', question or '')
        and re.search(r'未登记|未记录|未记载|未统计|缺少[^。；;\n]{0,12}(?:数|量)', new_answer)
        and re.search(r'暂不予|暂无法|无法(?:结清|结算|计算|核算|核发)', new_answer)
        and not re.search(r'\d+(?:\.\d+)?\s*(?:万元|元|块)', new_answer)
    ):
        q_task_bgs = _distinctive_query_ngrams(question or '')
        rate_candidates: list[tuple[int, str, int]] = []
        rate_phr_re = re.compile(
            r'每(?:人)?(?:每)?(?:个)?[\u4e00-\u9fff]{1,6}?\s*\d+(?:\.\d+)?\s*(?:万元|元|块)'
            r'|\d+(?:\.\d+)?\s*(?:万元|元|块)\s*/\s*[\u4e00-\u9fff]{1,6}'
        )
        for s_r in sources:
            s_idx = s_r.get('index')
            if not isinstance(s_idx, int):
                continue
            for sent_r in re.split(r'[。！？!?\r\n]+', str(s_r.get('evidence', ''))):
                sent_r = sent_r.strip()
                m_rp = rate_phr_re.search(sent_r)
                if not m_rp:
                    continue
                ov_r = sum(1 for bg in q_task_bgs if bg in sent_r)
                rate_candidates.append((ov_r, m_rp.group(0).strip(), int(s_idx)))
        if rate_candidates:
            rate_candidates.sort(key=lambda x: -x[0])
            top_ov, top_phr, top_idx = rate_candidates[0]
            second_ov = rate_candidates[1][0] if len(rate_candidates) > 1 else 0
            if top_ov >= 3 and top_ov >= second_ov + 2:
                new_answer = f'所问项目补贴标准为{top_phr}[{top_idx}]；' + new_answer
                changed = True

    if not changed:
        return response
    out = dict(response, answer=new_answer)
    if provided_list:
        from .citation_guard import apply_guard
        rebound = dict(out)
        rebound.setdefault('trace', {})
        for k in ('citation_validation', 'answer_status', 'retrieved_evidence'):
            rebound.pop(k, None)
        rebound['sources'] = []
        out = apply_guard(rebound, repair_callback=None)
    out['trace'] = dict(out.get('trace', {}), consistency_reconciled=True)
    return out
