# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Read-only saved-original preview. Never changes model inputs or citations."""
import hashlib
import json
import re


_OVERVIEW = re.compile(
    r'^(?:请问|请介绍一下|我想知道)?(?P<topic>[\w· -]{2,40}?)'
    r'(?:好在哪里|哪里|哪儿|怎么样|有什么|有哪些|有何|的特点|的特色|的优势|的优点)'
    r'[^，,。！？?；;、：:]{0,16}[？?。！!]*$'
)
_MULTIPART = re.compile(r'[、与和及或跟比]|分别|同时|各自|除了|相比|两份|两篇|各有|例外|除外')
_CROSS_REFERENCE = re.compile(r'\[\[|《|另见|详见|参见')
_QUALIFIER = re.compile(r'另有规定|例外|但书|如遇|若该|若遇|前述|上述|未尽事宜')
_DEPENDENT_TITLE = re.compile(r'附录|附件|补充|例外|附则|勘误|更正|修订')


def _overview_note_ids(local, sources):
    """Hide distant ranking noise only for a single explicitly grounded topic."""
    prepared = getattr(local, 'prepared', None) or {}
    ordinary = prepared.get('ordinary_prepared')
    if not ordinary or len(ordinary) != 3:
        return None
    trace = ordinary[2]
    if (trace.get('standard_route') not in ('reranked_source_contract', 'ranked_original_sentence_coverage')
            or trace.get('rerank_model') != 'FlashRank/ms-marco-MultiBERT-L-12'):
        return None
    question = (getattr(local, 'question', '') or '').strip()
    match = _OVERVIEW.fullmatch(question)
    if not match or _MULTIPART.search(question):
        return None
    topic = match['topic'].strip().casefold()
    if len(topic) < 2:
        return None

    # All candidate families compete, including documents that cannot yet be
    # shown by the note-only preview. A missing/foreign score keeps the full view.
    families = {}
    for source in sources:
        score = source.get('score')
        if not isinstance(score, (int, float)) or not 0 <= score <= 1:
            return None
        key = (source.get('source_type'), source.get('parent_note_id') or source.get('source_id'))
        families.setdefault(key, []).append(source)
    if len(families) < 2:
        return None
    peak = max(s['score'] for group in families.values() for s in group)
    if peak < 0.5:
        return None
    leaders = [s for group in families.values() for s in group if s['score'] == peak
               and (topic in (s.get('title') or '').casefold()
                    or topic in (s.get('evidence') or '').casefold())]
    if not leaders:
        return None
    leader_titles = {s['title'] for s in leaders if s.get('title')}
    allowed = set()
    for key, group in families.items():
        score = max(s['score'] for s in group)
        for source in group:
            title = source.get('title') or ''
            evidence = source.get('evidence') or ''
            mentions_topic = topic in title.casefold() or topic in evidence.casefold()
            if mentions_topic and _CROSS_REFERENCE.search(evidence):
                return None
            if (mentions_topic or score >= peak / 10 or _DEPENDENT_TITLE.search(title)
                    or _QUALIFIER.search(evidence)
                    or any(f'《{t}》' in evidence or f'[[{t}' in evidence for t in leader_titles)):
                allowed.add(key)
    return allowed


def revision_token(server, revision=None):
    revision = server.store.source_revision() if revision is None else revision
    return hashlib.sha256(json.dumps([server.preview_epoch, revision]).encode()).hexdigest()


def source_preview(server, sources):
    local = getattr(server.rag_pipeline, 'local', None)
    revision = getattr(local, 'revision', None)
    if revision is None or revision != server.store.source_revision():
        return None
    items, seen = [], set()
    allowed = _overview_note_ids(local, sources)
    scores = [s.get('score') for s in sources if isinstance(s.get('score'), (int, float)) and 0 <= s.get('score') <= 1]
    peak_score = max(scores) if len(scores) == len(sources) and len(scores) >= 2 else None
    question = (getattr(local, 'question', '') or '').strip()
    q_clean = re.sub(
        r'请问|请核对|帮我查|翻下|查下|看下|多少|什么|怎么|咋样|咋算|怎么说|哪些|哪个|哪位|是否|能否|不能|不得|不可|要是|如果|会变|变啥|哪两|两样|需要|可以|还有|现在|今天|当天|最后|应该|实际|可交|实发|实装|实交|册数|份数|规定|规程|两列|两栏|两项|同一|同一个|门槛|读数|方向|行不行|对不对|是不是|按|照|里|的|在|了|吗|呗',
        ' ',
        question,
    )
    q_cjk_runs = re.findall(r'[\u4e00-\u9fff]{2,}', q_clean)
    q_bigrams = {run[k:k+2] for run in q_cjk_runs for k in range(len(run) - 1)}
    q_codes = {m.casefold() for m in re.findall(r'[A-Za-z]{1,8}[-_]?\d+', question)}
    # Only allow quota/exemption/fee companion rules through code/sheet filters when the question itself asks about quota/settlement/fees!
    _quota_rule_hint = re.compile(r'免计|核减|不计|额度|定额|配额|扣除|剔除|费率|单价|账外')
    q_asks_quota = bool(re.search(r'免计|核减|不计|额度|定额|配额|扣除|剔除|费率|单价|账外|寄存|托管|代存|代看|备查|实占|还余|余几|还剩|超额|超余|怎么结|咋结', question))

    def _sheet_name(src):
        for txt in (src.get('location') or '', src.get('evidence') or ''):
            m_ws = re.search(r'工作表[:：]\s*([^\s·/|，,；;\n]+)', str(txt))
            if m_ws:
                return m_ws.group(1).strip()
        return None

    def _is_code_keyed_table(src) -> bool:
        ev = str(src.get('evidence') or '')
        if '表头：' not in ev:
            return False
        return bool(re.search(r'：[A-Za-z]{1,8}[-_]\d+；', ev))

    def _table_row_entities(src) -> set[str]:
        ev = str(src.get('evidence') or '')
        if src.get('source_type') == 'note' and isinstance(src.get('source_id'), int) and getattr(server, 'store', None) is not None:
            try:
                n_obj = server.store.get_note(int(src['source_id']))
                if n_obj is not None and getattr(n_obj, 'content', ''):
                    ev = str(n_obj.content)
            except Exception:
                pass
        has_html_tbl = '<table' in ev.lower()
        if '表头：' not in ev and '|' not in ev and not has_html_tbl:
            return set()
        from .markdown_table_spans import parse_document_kv_tables, parse_markdown_tables, _strip_formula_suffix, _norm_plain
        ents = set()
        for tbl in parse_markdown_tables(ev) + parse_document_kv_tables(ev):
            for r in tbl['rows']:
                if r['cells']:
                    e0 = _norm_plain(_strip_formula_suffix(r['cells'][0]))
                    if len(e0) >= 2 and not re.search(r'合计|总计|小计|汇总', e0):
                        ents.add(e0)
        if has_html_tbl:
            for tr_idx, m_tr in enumerate(re.finditer(r'<tr\b[^>]*>([\s\S]*?)</tr\s*>', ev, flags=re.I)):
                if tr_idx == 0 and '<th' in m_tr.group(1).lower():
                    continue
                m_c0 = re.search(r'<td\b[^>]*>([\s\S]*?)</td\s*>', m_tr.group(1), flags=re.I)
                if m_c0:
                    c0_txt = _norm_plain(re.sub(r'<[^>]+>', '', m_c0.group(1)))
                    if 2 <= len(c0_txt) <= 14 and not re.search(r'合计|总计|小计|汇总|工位|点位|池名|班组', c0_txt):
                        ents.add(c0_txt)
        return ents

    all_sheets = {ws for ws in (_sheet_name(s) for s in sources) if ws}
    neg_sheets = {
        ws for ws in all_sheets
        if re.search(rf'(?:不看|不含|排除|不要|不用|不查|而非|不是|不统计|别看|别把|勿把|不混|别混|不计)[^，,。；;\n]{{0,6}}{re.escape(ws)}', question)
    }
    named_sheets = {ws for ws in all_sheets if ws in question and ws not in neg_sheets}

    def _hay(src):
        return ((src.get('title') or '') + '\n' + (src.get('location') or '') + '\n' + (src.get('evidence') or '')).casefold()

    def _content_hay(src):
        return ((src.get('tab_name') or '') + '\n' + (src.get('location') or '') + '\n' + (src.get('evidence') or '')).casefold()

    # Track which multi-chunk document_ids and multi-tab parent_note_ids already have a unit matching on content/tab (not just shared title)
    doc_content_matched_ids = {
        s.get('source_id')
        for s in sources
        if s.get('source_type') == 'document'
        and (
            (q_codes and any(c in _content_hay(s) for c in q_codes))
            or (q_bigrams and any(bg in _content_hay(s) for bg in q_bigrams))
        )
    }
    note_content_matched_parents = {
        s.get('parent_note_id')
        for s in sources
        if s.get('source_type') == 'note' and s.get('parent_note_id') is not None
        and (
            (q_codes and any(c in _content_hay(s) for c in q_codes))
            or (q_bigrams and any(bg in _content_hay(s) for bg in q_bigrams))
        )
    }
    all_bg_counts: dict[int, int] = {}
    for idx_s, s in enumerate(sources):
        chay = _content_hay(s)
        all_bg_counts[idx_s] = sum(1 for bg in q_bigrams if bg in chay)
    max_all_bg = max(all_bg_counts.values(), default=0)

    q_norm_plain = re.sub(r'\s+', '', question).casefold()
    any_table_entity_matched = any(
        any(ent.casefold() in q_norm_plain for ent in _table_row_entities(s))
        for s in sources
    )

    def _matches_query(src):
        use_content_only = (
            (src.get('source_type') == 'document' and src.get('source_id') in doc_content_matched_ids)
            or (src.get('source_type') == 'note' and src.get('parent_note_id') in note_content_matched_parents)
        )
        hay = _content_hay(src) if use_content_only else _hay(src)
        if q_codes and any(c in hay for c in q_codes):
            return True
        if q_bigrams and any(bg in hay for bg in q_bigrams):
            return True
        return False

    code_grounded = bool(q_codes) and any(any(c in _hay(s) for s in sources for c in q_codes) for _ in (1,))
    prose_grounded_no_codes = (not q_codes) and any(not _sheet_name(s) and _matches_query(s) for s in sources)
    any_grounded = any(_matches_query(s) for s in sources) if (q_bigrams or q_codes) else False

    # Post-cutover supersession: when query asks a date >= effective date ONLY for the modified subject,
    # omit superseded undated old-charter notes that carry old times/rooms and unasked sibling peers.
    superseded_old_indices: set[int] = set()
    from .retained.reading_contract import extract_cutover_notice, find_old_schedule, parse_any_month_day
    q_dt = parse_any_month_day(question)
    if q_dt and not re.search(r'原章|原规定|旧规|原本|以前|之前', question):
        qy_s, qm, qd, _ = q_dt
        active_cutovers = []
        for s in sources:
            cut = extract_cutover_notice(str(s.get('evidence') or ''))
            if cut and cut['subj'] in question:
                if (not qy_s or not cut['ny_s'] or int(qy_s) == int(cut['ny_s'])) and (qm, qd) >= (cut['nm'], cut['nd']):
                    active_cutovers.append(cut['subj'])
        if active_cutovers:
            for idx_s, s in enumerate(sources):
                ev_s = str(s.get('evidence') or '')
                if extract_cutover_notice(ev_s):
                    continue
                old_rows = find_old_schedule(ev_s)
                if not old_rows:
                    continue
                old_subjs = {r[0] for r in old_rows}
                # Only supersede if NO other peer subject from this old charter is asked in the question
                if any(ac in old_subjs for ac in active_cutovers) and not any(
                    osubj not in active_cutovers and osubj in question for osubj in old_subjs
                ):
                    superseded_old_indices.add(idx_s)

    # No re-ranking, truncation, guessing offsets, or generated excerpt fallback.
    for src_idx, source in enumerate(sources):
        if src_idx in superseded_old_indices:
            continue
        if allowed is not None:
            key = (source.get('source_type'), source.get('parent_note_id') or source.get('source_id'))
            if key not in allowed:
                continue
        ws_src = _sheet_name(source)
        if ws_src and ws_src in neg_sheets:
            continue
        if named_sheets:
            if ws_src and ws_src not in named_sheets:
                continue
            if not ws_src and not any(ws.casefold() in _hay(source) for ws in named_sheets) and not (q_asks_quota and _quota_rule_hint.search(_hay(source))):
                continue
        # Drop secondary noise sources that share <=1 generic bigram when another source has strong (>=4 bigrams) specific overlap and no schedule date or cross-source quota is asked
        if (
            max_all_bg >= 4
            and not q_dt
            and not q_asks_quota
            and not code_grounded
            and all_bg_counts.get(src_idx, 0) <= 1
        ):
            continue
        # Drop unrelated sibling table chunks whose row entities are completely disjoint from the explicitly queried table entity!
        src_ents = _table_row_entities(source)
        if any_table_entity_matched and len(src_ents) >= 2 and not any(ent.casefold() in q_norm_plain for ent in src_ents):
            if not (ws_src and ws_src in named_sheets):
                continue
        if prose_grounded_no_codes and _is_code_keyed_table(source) and (not ws_src or ws_src not in question):
            continue
        if peak_score is not None and peak_score >= 0.70:
            sc = source.get('score', 1.0)
            if sc < max(0.05, peak_score * 0.08) and not _DEPENDENT_TITLE.search(source.get('title') or ''):
                continue
        if code_grounded and not any(c in _hay(source) for c in q_codes) and not (q_asks_quota and _quota_rule_hint.search(_hay(source))) and not _DEPENDENT_TITLE.search(source.get('title') or ''):
            continue
        if any_grounded and not _matches_query(source) and not _DEPENDENT_TITLE.search(source.get('title') or ''):
            continue
        if source.get('source_type') == 'document' and isinstance(source.get('source_id'), int) and isinstance(source.get('chunk_id'), int):
            doc_id, chunk_id = int(source['source_id']), int(source['chunk_id'])
            ident = f'doc:{doc_id}:{chunk_id}'
            if ident not in seen:
                try:
                    chunk = server.store.get_document_chunk(chunk_id)
                except (KeyError, TypeError, ValueError):
                    chunk = None
                ev = str(source.get('evidence') or '').strip()
                if chunk is not None and chunk.document_id == doc_id and ev and ev in chunk.text:
                    seen.add(ident)
                    at = chunk.text.find(ev)
                    rev = hashlib.sha256(chunk.text.encode('utf-8')).hexdigest()
                    sp = dict(field='document_text', document_id=doc_id, chunk_id=chunk_id,
                              char_start=at, char_end_exclusive=at + len(ev), quote=ev, source_revision=rev)
                    items.append(dict(
                        id=ident,
                        title=source.get('title') or '未命名文档',
                        source_type='document',
                        source_id=doc_id,
                        chunk_id=chunk_id,
                        url=f'/api/documents/{doc_id}/file?chunk_id={chunk_id}',
                        tab_name='',
                        display_spans=[sp],
                        display_document_spans=[sp],
                        display_evidence=ev,
                        location=getattr(chunk, 'location', '') or source.get('location') or '参考文档',
                        quotes=[ev],
                    ))
            continue
        for member in source.get('citation_members', []):
            if member.get('verification') != 'exact_saved_original':
                continue
            spans = member.get('spans', [])
            if not spans or not all(isinstance(s.get('quote'), str) and s['quote']
                                    and s.get('source_revision') for s in spans):
                continue
            ident = member.get('id')
            if not ident or ident in seen:
                continue
            seen.add(ident)
            sid = member.get('source_id')
            if member.get('source_type') != 'note' or not isinstance(sid, int):
                continue
            parent = member.get('parent_note_id')
            url = f'/api/notes/{parent}?tab_id={sid}' if parent is not None else f'/api/notes/{sid}'
            items.append(dict(id=ident, title=source.get('title') or '未命名资料',
                              source_type='note', source_id=sid, parent_note_id=parent,
                              url=url, tab_name=member.get('tab_name') or '',
                              display_spans=[dict(span) for span in spans],
                              display_evidence='\n'.join(s['quote'] for s in spans),
                              location='图片识别文字（请核对原图）' if any(
                                  s.get('field') == 'ocr_text' for s in spans) else '正文',
                              quotes=[s['quote'] for s in spans]))
    return dict(revision=revision_token(server, revision), items=items,
                label='相关原文，尚未整理为回答')
