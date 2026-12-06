# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Collect original passages for questions with multiple clauses."""
from pocket_memory.rag.performance import timed, span, metric
from pocket_memory.rag.performance import span as performance_span
import copy
import hashlib
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from lxml import html as lxml_html
from llama_index.core.schema import TextNode,NodeWithScore
from llama_index.core import VectorStoreIndex
from llama_index.core.retrievers import QueryFusionRetriever
from llama_index.core.indices.vector_store.retrievers import VectorIndexRetriever
from llama_index.retrievers.bm25 import BM25Retriever
from .context_contract import Original, compact
from .weak_tail_filter import filter_weak_tails, VERSION as TAIL_FILTER_VERSION, STRONG_SCORE, TAIL_SCORE, TAIL_RATIO

def display(text):
    if not re.search(r'</?(?:p|div|span|strong|em|b|i|br)\b',text,re.I):return text
    try:return lxml_html.fragment_fromstring(text,create_parent='div').text_content()
    except (ValueError,lxml_html.etree.ParserError):return text

def facets(question):
    # Syntax only: no domain lexicon, case IDs or known answers. Keep inner words of 《...》 when used as item/course titles.
    text=re.sub(r'[《》【】]',' ',question)
    parts=[p.strip() for p in re.split(r'[。？?；;，,：:]',text) if len(p.strip())>=6]
    extra=[]
    for part in parts:
        pieces=re.split(r'以及|和|与|、',part)
        if len(pieces)>1 and all(len(x.strip())>=4 for x in pieces):extra.extend(x.strip() for x in pieces)
    return list(dict.fromkeys(p for p in extra+parts if not re.match(r'不要|不采用|不使用|排除|别把|勿把|不看|别看',p)))[:6]

def span(field,body,a,b):return dict(field=field,char_start=a,char_end_exclusive=b,quote=body[a:b])

def html_tables(body):
    """lxml parses cells; only simple unmerged tables have exact row mapping."""
    out=[]
    for t in re.finditer(r'<table\b[^>]*>[\s\S]*?</table\s*>',body,re.I):
        try:root=lxml_html.fromstring(t.group())
        except (ValueError,lxml_html.etree.ParserError):continue
        if root.xpath('.//table') or root.xpath('.//*[@rowspan and @rowspan!="1"]|.//*[@colspan and @colspan!="1"]'):continue
        matches=list(re.finditer(r'<tr\b[^>]*>[\s\S]*?</tr\s*>',t.group(),re.I))
        rows=root.xpath('.//tr')
        if len(matches)!=len(rows) or len(rows)<2:continue
        cells=[[''.join(c.itertext()).strip() for c in r.xpath('./th|./td')] for r in rows]
        headers=cells[0]
        if len(headers)<2 or any(not h for h in headers) or len(set(headers))!=len(headers):continue
        if any(len(x)!=len(headers) for x in cells[1:]):continue
        hs=span('content',body,t.start()+matches[0].start(),t.start()+matches[0].end())
        for vals,m in zip(cells[1:],matches[1:]):
            rs=span('content',body,t.start()+m.start(),t.start()+m.end())
            out.append(dict(headers=headers,values=vals,raw_evidence=[hs,rs],table_range=(t.start(),t.end())))
    return out

def _table_entities_set(ev_txt: str) -> set[str]:
    if '|' not in ev_txt and '表头：' not in ev_txt:
        return set()
    from ..markdown_table_spans import parse_document_kv_tables, parse_markdown_tables, _strip_formula_suffix
    from ..ledger_semantics import _identify_table_key_roles
    out = set()
    skip_vals = re.compile(r'^(?:合计|总计|小计|汇总|进行中|已完成|未开始|待定|正常|暂停|\d+(?:[.,]\d+)?%?|\d{1,2}月\d{1,2}[日号])$')
    skip_attr_hdr = re.compile(
        r'地点|位置|领取点|存放|货架|仓格|库位|货位|储位|去向|用途|备注|说明|状态|结论|固定设备|阶段|卡点|原因|意见|签字'
    )
    for tbl in parse_markdown_tables(ev_txt) + parse_document_kv_tables(ev_txt):
        hdrs = tbl['headers']
        for r in tbl['rows']:
            cells = [_strip_formula_suffix(c) for c in r['cells']]
            if not cells or len(cells) != len(hdrs):
                continue
            roles = _identify_table_key_roles(hdrs, cells)
            cand_cols = [roles['entity_idx']] if roles['entity_idx'] is not None else []
            for ci in range(len(cells)):
                if ci not in cand_cols and (ci == 0 or not skip_attr_hdr.search(str(hdrs[ci]))):
                    cand_cols.append(ci)
            for ci in cand_cols:
                if ci is None or ci >= len(cells):
                    continue
                pk = compact(cells[ci]).casefold()
                if 2 <= len(pk) <= 24 and not skip_vals.match(pk) and re.search(r'[\u4e00-\u9fff]{2,}|[a-z]{1,6}[-_]?\d+', pk):
                    out.add(pk)
    return out


class Bridge:
    def __init__(self,owner,database):
        self.owner=owner;self.cache={};self.retrievers={}
        from ..ask_scope import AskScope
        condition, params = (getattr(owner.context, 'ask_scope', None) or AskScope()).sql('note')
        with closing(sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True)) as con:
            self.ocr={i:t or '' for i,t in con.execute('SELECT id,ocr_text FROM notes WHERE ' + condition, params)}

    @timed('units.bridge')
    def units(self,key):
        if key in self.cache:return self.cache[key]
        units=[copy.deepcopy(n) for n in self.owner.units(key)]
        if not key.startswith('note:'):
            # Existing document fragments keep chunk provenance, never invent
            # whole-file or note offsets for them.
            for n in units:n.metadata['source_verification']='saved_document_chunk'
            self.cache[key]=units;return units
        sid=int(key.split(':')[1]);note=self.owner.notes[sid];body=note['content'];ocr=self.ocr.get(sid,'');orig=Original(body)
        tables=html_tables(body)
        table_ranges={tuple(t['table_range']) for t in tables}
        units=[n for n in units if not any(a<=n.metadata.get('raw_evidence',[{}])[0].get('char_start',-1)<b for a,b in table_ranges)]
        for t in tables:
            def cell(v):return v.replace('|','\\|').replace('\n',' ')
            text='；'.join(f'{h}：{v}' for h,v in zip(t['headers'],t['values']))
            evidence='| '+' | '.join(map(cell,t['headers']))+' |\n| '+' | '.join(map(cell,t['values']))+' |'
            node=self.owner.node(key,note,text,evidence,t['raw_evidence'],'table_row',t['raw_evidence'][-1]['char_start'])
            node.metadata.update(parsed_cells=dict(zip(t['headers'],t['values'])),source_format='html_table')
            units.append(node)
        has_table=any(n.metadata.get('kind')=='table_row' for n in units)
        for n in units:
            m=n.metadata;m['source_field']='content';m['source_verification']='saved_original_spans'
            parent_text=''
            # Attach immediately preceding short legend/sign-definition paragraph to pipe table_row units
            if (m.get('kind') == 'table_row' and m.get('source_format') != 'html_table'
                    and m.get('raw_evidence') and isinstance(m['raw_evidence'][0].get('char_start'), int)):
                hdr_a = m['raw_evidence'][0]['char_start']
                if hdr_a > 0:
                    pre_end = len(body[:hdr_a].rstrip())
                    if pre_end > 0 and not body[pre_end:hdr_a].strip():
                        para_sep = body.rfind('\n\n', 0, pre_end)
                        p_a = 0 if para_sep < 0 else para_sep + 2
                        while p_a < pre_end and body[p_a].isspace():
                            p_a += 1
                        pre_para = body[p_a:pre_end]
                        if 0 < len(pre_para) <= 180 and not pre_para.lstrip().startswith(('#', '|')):
                            m['raw_evidence'] = [span('content', body, p_a, pre_end)] + list(m['raw_evidence'])
                            m['window'] = pre_para + '\n\n' + str(m.get('window') or '')
            # Prefer the complete matching paragraph, even in a short note.
            # Expanding every anchor to the whole note erased its relevance and
            # mixed independent background, targets and conditions together.
            if m.get('kind')=='content' and m.get('paragraph_range'):
                a,b=m['paragraph_range']
                if a > 0 and body[a:b].lstrip().startswith('|'):
                    pre_end = len(body[:a].rstrip())
                    if pre_end > 0 and not body[pre_end:a].strip():
                        para_sep = body.rfind('\n\n', 0, pre_end)
                        p_a = 0 if para_sep < 0 else para_sep + 2
                        while p_a < pre_end and body[p_a].isspace():
                            p_a += 1
                        pre_para = body[p_a:pre_end]
                        if 0 < len(pre_para) <= 180 and not pre_para.lstrip().startswith(('#', '|')):
                            a = p_a
                parents = [(pa, pb) for pa, pb in orig.parents(a) if pb <= a] if not body[a:b].lstrip().startswith('#') else []
                parent_text = '\n'.join(body[pa:pb] for pa, pb in parents)
                if parents and len(display(parent_text + '\n\n' + body[a:b])) <= 600:
                    m['window'] = parent_text + '\n\n' + body[a:b]
                    m['raw_evidence'] = [span('content', body, pa, pb) for pa, pb in parents] + [span('content', body, a, b)]
                elif len(display(body[a:b]))<=600:
                    m['window']=body[a:b];m['raw_evidence']=[span('content',body,a,b)]
            elif m.get('kind')=='content' and not has_table and len(body)<=600:
                m['window']=body;m['raw_evidence']=[span('content',body,0,len(body))]
            # Display only removes HTML presentation markup. Original bytes and
            # offsets remain separately attached, never rewritten in the source.
            if m.get('kind')=='content':m['window']=display(m['window'])
            m['parent_note_id']=note.get('parent_note_id');m['tab_name']=note.get('tab_name')
            if m.get('kind') in ('content', 'table_row'):
                tab_hdr = m.get('title') or '' if ' / ' in (m.get('title') or '') else ''
                enrich_parts = [p for p in (tab_hdr, parent_text) if p and p not in n.text]
                if enrich_parts:
                    n.text = '\n'.join(enrich_parts) + '\n' + n.text
        # OCR is a separate original field. Keep it available, never call it
        # equivalent to saved prose merely because both come from one note.
        for old in self.owner.nodes:
            m=old.metadata
            if m['source_key']!=key or m.get('kind')!='ocr':continue
            needle=compact(old.text);clean=compact(ocr);a=clean.find(needle)
            if not needle or a<0 or clean.find(needle,a+1)>=0:continue
            pos=[i for i,c in enumerate(ocr) if not c.isspace()];start,end=pos[a],pos[a+len(needle)-1]+1
            # Exact duplicate only; source modality preference is not equivalence.
            if needle in compact(body):continue
            node=copy.deepcopy(old)
            node.metadata.update(window=ocr[start:end],raw_evidence=[span('ocr_text',ocr,start,end)],source_field='ocr_text',
                source_verification='saved_original_spans',parent_note_id=note.get('parent_note_id'),tab_name=note.get('tab_name'),
                supplement_only=has_table)
            units.append(node)
        self.cache[key]=units;return units

    @timed('retrieve.bridge')
    def retrieve(self,keys,query,kind=None):
        sig=(tuple(sorted(keys)),kind)
        if sig not in self.retrievers:
            nodes=[n for k in sig[0] for n in self.units(k) if kind is None or n.metadata.get('kind')==kind]
            if not nodes:return []
            index=VectorStoreIndex(nodes,embed_model=self.owner.embed,show_progress=False)
            dense=VectorIndexRetriever(index=index,similarity_top_k=min(18,len(nodes)))
            sparse=BM25Retriever(nodes=nodes,similarity_top_k=min(18,len(nodes)),token_pattern=r'[a-zA-Z0-9_]+|[\u4e00-\u9fff]',skip_stemming=True,verbose=False)
            self.retrievers[sig]=QueryFusionRetriever([dense,sparse],llm=self.owner.llm,mode='reciprocal_rerank',similarity_top_k=min(18,len(nodes)),num_queries=1,use_async=False)
        return self.retrievers[sig].retrieve(query)

    def block(self,node):
        m=copy.deepcopy(node.metadata);raw=m.get('raw_evidence',[]);text=m.pop('window',node.text)
        for s in raw:
            body=self.owner.notes[m['source_id']]['content'] if s['field']=='content' else self.ocr[m['source_id']]
            assert body[s['char_start']:s['char_end_exclusive']]==s['quote'],'Unverified original span'
        kind=m.get('kind');identity=(m['source_key'],m.get('source_field'),[(s['field'],s['char_start'],s['char_end_exclusive']) for s in raw],node.node_id if not raw else None)
        eid='bridge:'+hashlib.sha256(repr(identity).encode()).hexdigest()[:24]
        if raw:
            for k in ('chunk_id','chunk_order'):m.pop(k,None)
        location=(('OCR原字段' if m.get('source_field')=='ocr_text' else '保存正文')+' · '+
            ','.join(str(s['char_start'])+'–'+str(s['char_end_exclusive']) for s in raw)) if raw else m.get('location','保存文档切片')
        m.update(evidence=text,excerpt=text,evidence_id=eid,node_id=eid,coverage_complete=False,truncated=False,
            location=location,
            original_retrieval_node=node.node_id)
        return m

    @timed('evidence.bridge')
    def prepare(self,question,prior):
        from .reading_contract import needs_calculation
        allowed,scope=self.owner.scope(question);allowed_ids={n.node_id for n in allowed};keys={n.metadata['source_key'] for n in allowed}
        if not allowed:return prior
        is_calc=needs_calculation(question or '')
        queries=list(dict.fromkeys([question]+facets(question)))
        scoped={k for s in scope for k in s.get('matched_sources',[])}
        # Reuse the existing first-stage index for every clause, then canonical
        # units from its candidate sources. No answer-aware source selection.
        key_pool=set(scoped);first_stage=[];first_stage_hits=[]
        for q in queries:
            hits,_=self.owner.legacy.retrieve(q)
            hits=[h for h in hits if h.node.node_id in allowed_ids]
            key_pool.update(h.node.metadata['source_key'] for h in hits[:10]);first_stage.extend(h.node.node_id for h in hits[:10])
            first_stage_hits.extend(hits[:6])
        # Expand key_pool to sibling tabs of already-retrieved multi-tab notebooks so split trip/project tabs are never orphaned
        retrieved_note_fams={
            self.owner.notes.get(int(k.split(':')[1]),{}).get('parent_note_id') or int(k.split(':')[1])
            for k in list(key_pool) if k.startswith('note:') and k.split(':')[1].isdigit() and int(k.split(':')[1]) in self.owner.notes
        }
        if retrieved_note_fams:
            for nid,nmeta in self.owner.notes.items():
                nfam=nmeta.get('parent_note_id') or nid
                if nfam in retrieved_note_fams and f'note:{nid}' in keys:
                    key_pool.add(f'note:{nid}')
        # For calculation questions where the meeting/event note names the room/item indirectly, bridge 1-hop entity mentions into key_pool
        if is_calc and first_stage_hits:
            top_fs_text=compact('\n'.join(h.node.get_content() for h in first_stage_hits[:4])).casefold()
            for rem_k in sorted(keys - key_pool):
                for u_rem in self.units(rem_k):
                    u_ev=u_rem.metadata.get('window') or u_rem.text or ''
                    if '|' in u_ev or '表头：' in u_ev:
                        if any(len(tok)>=2 and tok.casefold() in top_fs_text for tok in re.findall(r'[\u4e00-\u9fff]{2,10}(?:会议室|会谈间|室|厅|馆|店|市集|项目)', u_ev)):
                            key_pool.add(rem_k);break
        keys=keys.intersection(key_pool)
        groups=[];rankings=[];pool={}
        for q in queries:
            hits=self.retrieve(keys,q)
            # Retrieve rows in their own channel before any mixed-granularity
            # cutoff. Otherwise a retrieved OCR table could survive while all
            # verified rows from that same table disappear behind long prose.
            row_hits=self.retrieve(keys,q,'table_row')
            ids={h.node.node_id for h in hits}
            hits=hits+[h for h in row_hits if h.node.node_id not in ids]
            rankings.append(dict(query=q,hits=[dict(node_id=h.node.node_id,source_key=h.node.metadata['source_key'],kind=h.node.metadata.get('kind'),score=h.score) for h in hits]))
            primary=[h for h in hits if not h.node.metadata.get('supplement_only')]
            secondary=[h for h in hits if h.node.metadata.get('supplement_only')]
            # Reserve both prose and row evidence when each is retrieved in the
            # leading candidates; do not let OCR duplicates take their slots.
            reserve=[]
            for kind in ('content','table_row','ocr','document'):
                hit=next((h for h in primary[:6] if h.node.metadata.get('kind')==kind),None)
                if hit:reserve.append(hit)
            order=reserve+[h for h in primary if h not in reserve]+secondary
            groups.append(order)
            for h in hits:
                block=self.block(h.node)
                pool.setdefault(block['evidence_id'],(h,block))
        # All clauses broaden recall, but generic fragments cannot independently
        # force unrelated documents into the answer. Rank complete canonical
        # units against the full question, then preserve explicit source scope.
        scores=self.owner.context.reranker.rerank(question,[dict(id=k,text=v[1]['title']+'\n'+v[1]['evidence']) for k,v in pool.items()])
        ranked=[pool[s['id']][0] for s in scores if not pool[s['id']][0].node.metadata.get('supplement_only')]
        supplemental=[pool[s['id']][0] for s in scores if pool[s['id']][0].node.metadata.get('supplement_only')]
        # A paragraph-trained cross encoder can rank every short table row below
        # verbose prose. Keep a separate row channel, fused across clauses, rather
        # than placing unlike granularities behind one global top-k cutoff.
        row_votes={};row_nodes={}
        old_rows=[]
        for source in prior.get('sources',[]):
            if source.get('kind')!='table_row':continue
            for node in self.units(source['source_key']):
                if node.metadata.get('kind')!='table_row':continue
                raw=node.metadata.get('raw_evidence',[])
                if raw and all(s in source.get('raw_evidence',[]) for s in raw):
                    old_rows.append(NodeWithScore(node=node,score=source.get('score')));break
        # Include the exact rows already selected for this question.
        # New retrieval may supplement them but may not silently replace them.
        main_rows=[h for h in groups[0] if h.node.metadata.get('kind')=='table_row'] if groups else []
        table_keys={h.node.metadata['source_key'] for h in main_rows[:2]+old_rows}|scoped
        for group in groups:
            table_hits=[h for h in group if h.node.metadata.get('kind')=='table_row' and h.node.metadata['source_key'] in table_keys]
            for rank,h in enumerate(table_hits[:2]):
                key=self.block(h.node)['evidence_id'];row_nodes[key]=h
                row_votes[key]=row_votes.get(key,0)+1/(60+rank)
        row_order=list(old_rows)
        # Do not pad an already resolved row set with unrelated records merely
        # to fill a top-k quota. New row retrieval is for unresolved table scope.
        if not row_order:
            for k in sorted(row_votes,key=lambda k:-row_votes[k]):row_order.append(row_nodes[k])
            row_order=row_order[:4]
        def _is_substantive_prose(blk: dict) -> bool:
            ev_s = (blk.get('evidence') or '').strip()
            if len(ev_s) >= 40:
                return True
            if len(ev_s) >= 12 and not ev_s.startswith('#') and (
                blk.get('source_type') == 'note'
                or bool(re.search(r'[。！？!?；;：:\d]', ev_s))
            ):
                return True
            return False

        prose=[h for h in ranked if h.node.metadata.get('kind')!='table_row'
            and (_is_substantive_prose(self.block(h.node)) or h.node.metadata['source_key'] in table_keys)]
        reserve=[]
        for key in sorted(scoped):
            choices=[h for h in row_order+prose if h.node.metadata['source_key']==key]
            if choices:reserve.append(choices[0])
        prose_order=[];prose_seen=set();tail_roles={}
        def mark_role(hit,role):
            tail_roles.setdefault(self.block(hit.node)['evidence_id'],set()).add(role)
        old_row_ids={self.block(h.node)['evidence_id'] for h in old_rows}
        for h in row_order:
            mark_role(h,'old_row' if self.block(h.node)['evidence_id'] in old_row_ids else 'independent_row')
        score_by_eid={item['id']:float(item.get('score',0.0)) for item in scores}
        max_rerank_sc=max(score_by_eid.values(),default=0.0)
        rrf_rank_by_eid={}
        if groups:
            for r_i,g_h in enumerate(groups[0]):
                rrf_rank_by_eid.setdefault(self.block(g_h.node)['evidence_id'],r_i)
        q_codes={m.casefold() for m in re.findall(r'[A-Za-z]{1,6}[-_]?\d{1,6}',question or '')}
        q_compact=compact(question or '').casefold()
        # Extract per-clause content CJK ngrams for multi-clause scene disambiguation and dual-question coverage
        _CLAUSE_STOP = re.compile(
            r'请问|帮我(?:查下|算下|看看|瞅一眼)?|照|按照|算上|要是|如果|假如|的话|一共|总共|共计|'
            r'多少|几个|几张|几页|几天|几点|几号|几盒|几份|哪两样|哪两个|哪些|哪个|哪趟|哪班|哪位|'
            r'谁是|是谁|什么|啥|怎么|如何|哪里|哪儿|给我|咱们|我们|那边|这边|这家店|这家|那家|这趟|那趟'
        )
        def _clause_ngrams(cl_txt: str) -> set[str]:
            cleaned_cl = _CLAUSE_STOP.sub(' ', cl_txt)
            grams: set[str] = set()
            for run in re.findall(r'[\u4e00-\u9fff]+', cleaned_cl):
                run_s = re.sub(r'[的了呢吗啊吧把给要我去在是和与及就都还再那这有到完走能可会用先做开住约]+', ' ', run)
                for seg in run_s.split():
                    if len(seg) == 1:
                        continue
                    for sz in (2, 3):
                        for idx_g in range(len(seg) - sz + 1):
                            grams.add(seg[idx_g:idx_g + sz].casefold())
                # Keep 2-char verb-object / scene pairs like 住酒/酒店/离店/白板/笔槽 from original run too
                for idx_r in range(len(run) - 1):
                    bg = run[idx_r:idx_r + 2]
                    if not re.search(r'[的了呢吗啊吧把给我去在是和与及就都那这]', bg):
                        grams.add(bg.casefold())
            return grams

        raw_q_clauses = [
            c.strip()
            for c in re.split(r'[，,；;。？?!！]', re.sub(r'[《》【】]', ' ', question or ''))
            if len(c.strip()) >= 3
        ]
        clause_ngram_list = [ng for c in raw_q_clauses for ng in [_clause_ngrams(c)] if ng]

        # For indirect calculation queries (where the meeting/event note names the room/item), allow 1-hop entity link from top prose hit
        bridged_calc_text = ''
        if is_calc and prose:
            top_non_tbl = [
                self.block(x.node).get('evidence', '')
                for x in prose[:2]
                if '|' not in self.block(x.node).get('evidence', '') and '表头：' not in self.block(x.node).get('evidence', '')
            ]
            if top_non_tbl:
                bridged_calc_text = compact(top_non_tbl[0]).casefold()

        def _pk_in_q(pk: str, known_set: set[str] | None = None, *, allow_bridge: bool = False) -> bool:
            from ..ledger_semantics import _distinctive_entity_prefixes
            cands = _distinctive_entity_prefixes(pk)
            if not cands:
                return False
            target_space = q_compact + (' ' + bridged_calc_text if (allow_bridge and bridged_calc_text) else '')
            if cands[0].casefold() in target_space:
                return True
            for stem in cands[1:]:
                sc = stem.casefold()
                if sc in target_space:
                    if not known_set or sum(1 for e in known_set if e.startswith(sc)) <= 1:
                        return True
            return False

        def _has_queried_table_entity(ev_txt: str) -> bool:
            ents = _table_entities_set(ev_txt)
            if any(_pk_in_q(pk, ents, allow_bridge=False) for pk in ents):
                return True
            if is_calc and bridged_calc_text and any(_pk_in_q(pk, ents, allow_bridge=True) for pk in ents):
                return True
            return False

        def _table_headers_overlap_q(ev_txt: str) -> bool:
            if '|' not in ev_txt and '表头：' not in ev_txt:
                return False
            from ..markdown_table_spans import parse_document_kv_tables, parse_markdown_tables
            for tbl in parse_markdown_tables(ev_txt) + parse_document_kv_tables(ev_txt):
                for h_raw in tbl['headers']:
                    h_clean = compact(re.sub(r'[（(][^）)]*[）)]', '', h_raw)).casefold()
                    if len(h_clean) >= 2 and (h_clean in q_compact or any(h_clean[i:i + 2] in q_compact for i in range(len(h_clean) - 1) if h_clean[i:i + 2] not in ('数量', '日期', '时间', '名称', '编号', '状态', '备注'))):
                        return True
            return False

        any_queried_tbl_prose = any(_has_queried_table_entity(self.block(x.node).get('evidence', '')) for x in prose)
        filtered_prose = []
        for x in prose:
            x_blk = self.block(x.node)
            x_ev = x_blk.get('evidence', '')
            x_ents = _table_entities_set(x_ev)
            x_tab = (x_blk.get('tab_name') or '').strip()
            x_skey = x.node.metadata.get('source_key')
            if len(x_ents) >= 2 and x_skey not in scoped:
                has_ent_x = any(_pk_in_q(pk, x_ents, allow_bridge=is_calc) for pk in x_ents)
                if any_queried_tbl_prose and not has_ent_x and (not x_tab or x_tab not in (question or '')):
                    continue
                if not any_queried_tbl_prose and '工作表：' in x_ev and not has_ent_x and not _table_headers_overlap_q(x_ev):
                    continue
            filtered_prose.append(x)
        if filtered_prose:
            prose = filtered_prose

        # Prioritize any unit containing an explicitly queried table row entity or specific prose subject
        q_subj_tokens = [
            compact(m.group(1)).casefold()
            for m in re.finditer(
                r'(?:号|日|，|,|\s|^)([\u4e00-\u9fff]{3,10}?)(?:是不是|换没换|改没改|也改|也挪|该几点|几点|交哪|去哪|送哪|的)',
                question or '',
            )
            if len(compact(m.group(1))) >= 3 and not re.match(r'^(?:四月|十月|八月|七月|六月|三月|二月|一月)', compact(m.group(1)))
        ]
        direction_only_q = bool(
            re.search(r'只问[\u4e00-\u9fff]{1,6}[。？?]?$|只对照|仅对照', (question or '').strip())
            and not re.search(r'处理|处置|怎么办|要不要|调整|调位|暂停|复校|重做|继续|标准|规程', question or '')
        )
        def _companion_role(txt_a: str, txt_b: str) -> str:
            a_tbl = ('|' in txt_a or '表头：' in txt_a)
            b_tbl = ('|' in txt_b or '表头：' in txt_b)
            rule_re = re.compile(r'达到|超过|不足|等于|小于|大于|以内|以上|以下|阈值|复调|停用|复检|重校|卸荷|重配|免|观察|定额|额度|配额|扣除|剔除|账外|未制定|没有制定|未设定|尚未制定')
            if a_tbl and not b_tbl and rule_re.search(txt_b):
                return '' if direction_only_q else 'table_rule'
            if b_tbl and not a_tbl and _has_queried_table_entity(txt_b) and rule_re.search(txt_a):
                return 'table_rule'
            if (not a_tbl and b_tbl and txt_a.rstrip().endswith(('：', ':'))) or (
                a_tbl and not b_tbl and txt_b.rstrip().endswith(('：', ':'))
            ):
                return 'intro_table_pair'
            # Primary quota ledger sheet + off-ledger custody/deposit sheet, workbook rule sheet, or opening + outbound inventory pair
            if a_tbl and b_tbl:
                prim_re = re.compile(r'主列|在册|免计')
                cust_re = re.compile(r'寄存|寄[\u4e00-\u9fff]|托管|代存|备查|账外')
                if (prim_re.search(txt_a) and cust_re.search(txt_b) and _has_queried_table_entity(txt_b)) or (
                    cust_re.search(txt_a) and prim_re.search(txt_b) and _has_queried_table_entity(txt_b)
                ):
                    return 'off_ledger_sheet'
                def _is_rule_only_sheet(txt_s: str) -> bool:
                    head = '\n'.join(txt_s.splitlines()[:2])
                    return bool(re.search(r'口径|规则说明|条款项|考核口径|计算规则|核减.*说明', head)) and not bool(
                        re.search(r'部门名称|人员|姓名|品名|物料|材质|定额|总支出|实耗|单价', head)
                    )
                a_is_rule = _is_rule_only_sheet(txt_a)
                b_is_rule = _is_rule_only_sheet(txt_b)
                if (b_is_rule and not a_is_rule and _has_queried_table_entity(txt_a)) or (
                    a_is_rule and not b_is_rule and _has_queried_table_entity(txt_b)
                ):
                    return 'workbook_rule_sheet'
                open_re = re.compile(r'开班|期初|盘点|启封|备料|领用前|发出前|出库前|实存|库存|台账')
                out_re = re.compile(r'领用|领出|发出|出库|消耗|支取|发料')
                if is_calc and (
                    (open_re.search(txt_a) and out_re.search(txt_b))
                    or (out_re.search(txt_a) and open_re.search(txt_b))
                ):
                    if _table_entities_set(txt_a) & _table_entities_set(txt_b):
                        return 'inventory_pair'
            # Prose sections in the same rule document: quota rules + companion off-ledger/code rules + companion fee-rate rules
            if not a_tbl and not b_tbl:
                quota_re = re.compile(r'(?:定额|额度|配额)[^\n\d。；;]{0,10}\d+|已扣除|已经扣除|净数|净额')
                cust_code_re = re.compile(r'账外|另表|不增减|不加不减|既不加也不减|寄存|寄[\u4e00-\u9fff]|托管|备查|代存|只用于定位|编码|格位|不算[\u4e00-\u9fff]{0,4}|不是[\u4e00-\u9fff]{0,4}数')
                fee_re = re.compile(r'超额单价|费率|收费标准|待核定|未核定|售价|工本费|每[\u4e00-\u9fff]\d+元|元/')
                if quota_re.search(txt_a):
                    if cust_code_re.search(txt_b) and not fee_re.search(txt_b):
                        return 'custody_or_code'
                    if fee_re.search(txt_b):
                        return 'fee_rate'
                elif quota_re.search(txt_b) and (cust_code_re.search(txt_a) or fee_re.search(txt_a)):
                    return 'quota_anchor'
            return ''

        def _is_companion_rule_pair(txt_a: str, txt_b: str) -> bool:
            return bool(_companion_role(txt_a, txt_b))

        def _clauses_covered(blk: dict) -> int:
            if not clause_ngram_list:
                return 0
            hay = compact((blk.get('title') or '') + ' ' + (blk.get('tab_name') or '') + ' ' + (blk.get('evidence') or '')).casefold()
            return sum(1 for ng_set in clause_ngram_list if any(g in hay for g in ng_set))

        def _prose_priority(item):
            blk = self.block(item.node)
            ev_t = blk.get('evidence', '')
            has_ent = _has_queried_table_entity(ev_t)
            if max_rerank_sc < 0.08 and len(clause_ngram_list) >= 2:
                eid_i = blk['evidence_id']
                return (0 if has_ent else 1, -_clauses_covered(blk), rrf_rank_by_eid.get(eid_i, 999), -score_by_eid.get(eid_i, 0.0))
            if has_ent:
                if (
                    len(_table_entities_set(ev_t)) < 2
                    or _table_headers_overlap_q(ev_t)
                    or score_by_eid.get(blk['evidence_id'], 0.0) >= 0.03
                    or any(w in ev_t for w in ('可坐', '容纳', '席位', '座', '计划', '现存', '每盒', '评审', '复审', '复核', '对稿'))
                ):
                    return (0,)
            ev_c = compact(ev_t).casefold()
            if q_subj_tokens and any(st in ev_c for st in q_subj_tokens):
                return (0,)
            return (1,)

        prioritized_prose = sorted(prose, key=_prose_priority)
        interrogative_clause_count = sum(
            1 for c_q in re.split(r'[，,；;。？?!！、]', re.sub(r'[《》【】]', ' ', question or ''))
            if len(c_q.strip()) >= 3 and re.search(r'谁|哪|什么|啥|几|多少|怎么|如何|何时|是否|能不能|要不要|行不行|吗$', c_q.strip())
        )
        max_prose_families = max(3 if (is_calc or interrogative_clause_count >= 2) else 2, len(scoped))
        prose_fams_seen: set[str] = set()
        fam_tab_counts: dict[str, int] = {}

        def _source_family_key(key: str) -> str:
            if key.startswith('note:') and key.split(':')[1].isdigit():
                nid = int(key.split(':')[1])
                pid = self.owner.notes.get(nid, {}).get('parent_note_id') or nid
                return f'note_fam:{pid}'
            return key

        def _add_prose_source(h) -> None:
            key = h.node.metadata['source_key']
            same_key_units = [NodeWithScore(node=n, score=0.4) for n in self.units(key)
                if n.metadata.get('kind') == h.node.metadata.get('kind') and not n.metadata.get('supplement_only')]
            h_ev_init = self.block(h.node).get('evidence', '')
            h_has_ent = _has_queried_table_entity(h_ev_init)
            h_sc = score_by_eid.get(self.block(h.node)['evidence_id'], 0.0)
            anchor = next((a for a in groups[0] if a.node.metadata['source_key'] == key
                and a.node.metadata.get('kind') == h.node.metadata.get('kind')
                and _is_substantive_prose(self.block(a.node))
                and (not h_has_ent or _has_queried_table_entity(self.block(a.node).get('evidence', '')))
                and ('工作表：' not in h_ev_init or score_by_eid.get(self.block(a.node)['evidence_id'], 0.0) >= h_sc * 0.85)), h)
            anc_ev_init = self.block(anchor.node).get('evidence', '')
            if '工作表：' in anc_ev_init and not re.search(r'主列|在册|实收|实装', anc_ev_init):
                prim_sheets = [
                    u for u in same_key_units
                    if re.search(r'主列|在册', self.block(u.node).get('evidence', ''))
                    and _has_queried_table_entity(self.block(u.node).get('evidence', ''))
                ]
                if prim_sheets:
                    anchor = prim_sheets[0]
            elif '|' not in anc_ev_init and '表头：' not in anc_ev_init and not re.search(r'(?:定额|额度|配额)[^\n\d。；;]{0,10}\d+', anc_ev_init):
                quota_units = [
                    u for u in same_key_units
                    if re.search(r'(?:定额|额度|配额)[^\n\d。；;]{0,10}\d+', self.block(u.node).get('evidence', ''))
                    and any(
                        _pk_in_q(ent_cand)
                        for ent_cand in re.findall(r'[\u4e00-\u9fff]{2,6}[班组台队室站库间车船]', self.block(u.node).get('evidence', ''))
                    )
                ]
                if quota_units:
                    anchor = quota_units[0]
            prose_order.append(anchor); prose_seen.add(key); mark_role(anchor, 'primary_prose')
            fkey = _source_family_key(key)
            prose_fams_seen.add(fkey)
            fam_tab_counts[fkey] = fam_tab_counts.get(fkey, 0) + 1
            anc_blk = self.block(anchor.node)
            anc_ev = anc_blk.get('evidence', '')
            anc_comp = compact(anc_ev)
            anc_has_tbl_ent = _has_queried_table_entity(anc_ev)
            anc_hdr_match = _table_headers_overlap_q(anc_ev)
            eid = anc_blk['evidence_id']
            h_eid = self.block(h.node)['evidence_id']
            anchor_sc = score_by_eid.get(eid, 0.0)
            cand_alts = [a for a in [h] + prose + groups[0] + same_key_units
                if a.node.metadata['source_key'] == key
                and a.node.metadata.get('kind') == h.node.metadata.get('kind')
                and self.block(a.node)['evidence_id'] != eid
                and len(self.block(a.node)['evidence']) >= 12
                and compact(self.block(a.node).get('evidence', '')) not in anc_comp]
            cand_alts.sort(key=lambda a: (0 if _is_companion_rule_pair(anc_ev, self.block(a.node).get('evidence', '')) else 1, -score_by_eid.get(self.block(a.node)['evidence_id'], 0.0)))
            chosen_alt_roles = set()
            chosen_alt_eids = set()
            for alternate in cand_alts:
                alt_blk = self.block(alternate.node)
                alt_eid = alt_blk['evidence_id']
                if alt_eid in chosen_alt_eids:
                    continue
                alt_ev = alt_blk.get('evidence', '')
                if direction_only_q and '|' not in alt_ev and re.search(r'达到.*(?:就|时)|超过.*才', alt_ev):
                    continue
                alt_sc = score_by_eid.get(alt_eid, 0.0)
                alt_has_code = bool(q_codes and any(c in alt_ev.casefold() for c in q_codes))
                alt_is_multi_tbl = len(_table_entities_set(alt_ev)) >= 2
                alt_has_tbl_ent = _has_queried_table_entity(alt_ev)
                comp_role = _companion_role(anc_ev, alt_ev)
                alt_is_comp = bool(comp_role)
                # Never stuff an unrelated 2nd worksheet that lacks queried entities/codes/companion role,
                # or a redundant sibling sheet with 0 header relevance when anchor sheet already matched entity + asked header!
                if alt_is_multi_tbl and key not in scoped and not alt_is_comp and not alt_has_code:
                    if not alt_has_tbl_ent:
                        continue
                    if anc_has_tbl_ent and anc_hdr_match and not _table_headers_overlap_q(alt_ev) and interrogative_clause_count < 2:
                        continue
                if not chosen_alt_eids:
                    if alt_eid == h_eid or alt_has_code or alt_has_tbl_ent or alt_is_comp or alt_sc >= max(0.12, anchor_sc * 0.25) or key in scoped:
                        prose_order.append(alternate); mark_role(alternate, 'primary_prose' if alt_is_comp else 'alternate_prose')
                        chosen_alt_eids.add(alt_eid)
                        if comp_role:
                            chosen_alt_roles.add(comp_role)
                elif comp_role and comp_role not in chosen_alt_roles and len(chosen_alt_eids) < 2:
                    prose_order.append(alternate); mark_role(alternate, 'primary_prose')
                    chosen_alt_eids.add(alt_eid)
                    chosen_alt_roles.add(comp_role)

        for h in prioritized_prose:
            key = h.node.metadata['source_key']
            if key in prose_seen:
                continue
            fkey = _source_family_key(key)
            if fkey in prose_fams_seen:
                if fam_tab_counts.get(fkey, 0) >= 2:
                    continue
                if key not in scoped and interrogative_clause_count < 2 and score_by_eid.get(self.block(h.node)['evidence_id'], 0.0) < 0.05:
                    continue
            if fkey not in prose_fams_seen:
                if len(prose_fams_seen) >= max_prose_families:
                    break
                h_ev_cand = self.block(h.node).get('evidence', '')
                if (
                    len(prose_fams_seen) >= 2
                    and key not in scoped
                    and interrogative_clause_count < 2
                    and len(_table_entities_set(h_ev_cand)) >= 2
                    and not _table_headers_overlap_q(h_ev_cand)
                    and score_by_eid.get(self.block(h.node)['evidence_id'], 0.0) < 0.015
                    and any(x.node.metadata.get('source_type') == 'note' for x in prose_order)
                    and any(x.node.metadata.get('source_type') == 'document' for x in prose_order)
                    and not any(w in h_ev_cand for w in ('可坐', '容纳', '席位', '座', '定额', '配额', '额度', '单价', '标准', '补助'))
                ):
                    continue
            _add_prose_source(h)
        # Referential charter backfill: if a selected unit delegates untouched peers via "其余…照原章/原约/按原规定",
        # ensure the referenced original charter unit in the same notebook family or candidate pool is included
        # unless this is a post-cutover single-object query asking ONLY about the modified object!
        from .reading_contract import extract_cutover_notice, find_old_schedule, parse_any_month_day
        q_dt_bridge = parse_any_month_day(question or '')
        allowed_skeys = {x.metadata['source_key'] for x in allowed}
        selected_fams = {
            (self.owner.notes.get(x.node.metadata.get('source_id'), {}).get('parent_note_id') or x.node.metadata.get('source_id'))
            for x in prose_order if x.node.metadata.get('source_type') == 'note'
        }
        # Same-notebook calculation operand backfill: if a rate/per-unit rule and one tab of a multi-tab notebook are selected,
        # check sibling tabs of that notebook when the selected tab lacks the rate's numeric unit (excluding single calendar dates)
        if selected_fams and prose_order:
            joined_sel_ev = '\n'.join(self.block(x.node).get('evidence', '') for x in prose_order)
            rate_unit_m = re.search(
                r'每(?:人)?(?:每)?(?:个)?[\u4e00-\u9fff]{0,4}?(天|日|小时|课时|次|场|页|张|份|件|台|盒|段|街段|单|批|趟|册|套|块|箱)[^。；;\n]{0,10}?\d+(?:\.\d+)?\s*元'
                r'|\d+(?:\.\d+)?\s*元\s*/\s*(天|日|小时|课时|次|场|页|张|份|件|台|盒|段|街段|单|批|趟|册|套|块|箱)',
                joined_sel_ev,
            )
            req_unit = (rate_unit_m.group(1) or rate_unit_m.group(2)) if rate_unit_m else ''
            from .reading_contract import is_unit_rate_question

            def _has_operand_unit_count(txt_u: str) -> bool:
                if not req_unit:
                    return False
                if req_unit in ('天', '日'):
                    stripped_cal = re.sub(
                        r'(?:\d{4}\s*年)?\s*(?:\d{1,2}|[一二三四五六七八九十]{1,2})\s*月\s*(?:\d{1,2}|[一二三四五六七八九十]{1,3})\s*[日号]',
                        ' ',
                        txt_u,
                    )
                    return bool(
                        re.search(r'(?:\d+|[一二两三四五六七八九十]+)\s*(?:个)?[\u4e00-\u9fff]{0,3}?(?:天|日)(?![期号])', stripped_cal)
                        or len(list(dict.fromkeys(re.findall(r'\d{1,2}\s*月\s*\d{1,2}\s*[日号]', txt_u)))) >= 2
                    )
                u_pat = r'(?:街段|段)' if req_unit in ('段', '街段') else re.escape(req_unit)
                return bool(re.search(rf'(?:\d+|[一二两三四五六七八九十]+)\s*(?:个)?[\u4e00-\u9fff]{{0,3}}?{u_pat}', txt_u))

            if req_unit and (is_calc or not is_unit_rate_question(question or '')):
                has_unit_count_in_note = any(
                    x.node.metadata.get('source_type') == 'note' and _has_operand_unit_count(self.block(x.node).get('evidence', ''))
                    for x in prose_order
                )
                if not has_unit_count_in_note:
                    sel_note_txt = '\n'.join(
                        self.block(x.node).get('evidence', '') for x in prose_order if x.node.metadata.get('source_type') == 'note'
                    )
                    anchor_ref = compact((question or '') + ' ' + sel_note_txt)
                    ref_grams = {
                        anchor_ref[i:i + 2]
                        for i in range(len(anchor_ref) - 1)
                        if re.fullmatch(r'[\u4e00-\u9fff]{2}', anchor_ref[i:i + 2])
                        and anchor_ref[i:i + 2] not in {'多少', '一共', '这趟', '那趟', '这次', '怎么', '每人', '每天', '每个', '日期', '登记'}
                    }
                    sibling_cands: list[tuple[tuple[int, int, float, int], str, object]] = []
                    for k_n in sorted(self.owner.notes):
                        ckey_op = f'note:{k_n}'
                        if ckey_op not in allowed_skeys or ckey_op in prose_seen:
                            continue
                        fam_op = self.owner.notes[k_n].get('parent_note_id') or k_n
                        if fam_op not in selected_fams:
                            continue
                        for n_u in self.units(ckey_op):
                            if n_u.metadata.get('supplement_only'):
                                continue
                            u_ev = self.block(n_u).get('evidence', '')
                            if _has_operand_unit_count(u_ev):
                                u_comp = compact(u_ev)
                                irrel_pen = 0 if re.search(r'无关|不计入|作废', u_ev) else 1
                                gram_hits = sum(1 for g in ref_grams if g in u_comp)
                                r_sc = score_by_eid.get(self.block(n_u)['evidence_id'], 0.0)
                                sibling_cands.append(((irrel_pen, gram_hits, r_sc, -k_n), ckey_op, n_u))
                                break
                    if sibling_cands:
                        sibling_cands.sort(key=lambda item: item[0], reverse=True)
                        best_score, best_ckey, best_nu = sibling_cands[0]
                        if best_score[0] > 0 or len(sibling_cands) == 1:
                            cand_op = NodeWithScore(node=best_nu, score=0.52)
                            prose_order.append(cand_op)
                            prose_seen.add(best_ckey)
                            mark_role(cand_op, 'primary_prose')
        family_charter_peers: set[str] = set()
        for k_n in sorted(self.owner.notes):
            if f'note:{k_n}' not in allowed_skeys:
                continue
            fam_n = self.owner.notes[k_n].get('parent_note_id') or k_n
            if fam_n not in selected_fams:
                continue
            for n_u in self.units(f'note:{k_n}'):
                u_ev = self.block(n_u).get('evidence', '')
                if not extract_cutover_notice(u_ev):
                    for os_subj, _, _ in find_old_schedule(u_ev):
                        family_charter_peers.add(os_subj)

        post_cutover_modified_only = False
        if q_dt_bridge and not re.search(r'原章|原约|原规定|旧规|旧班|原本|以前|之前|其余|其他', question or ''):
            qy_b, qm_b, qd_b, _ = q_dt_bridge
            for x in prose_order:
                cut_b = extract_cutover_notice(self.block(x.node).get('evidence', ''))
                if cut_b and cut_b['subj'] in (question or ''):
                    untouched_peer_in_q = any(
                        p_s != cut_b['subj'] and p_s in (question or '')
                        for p_s in family_charter_peers
                    )
                    if not untouched_peer_in_q and (not qy_b or not cut_b['ny_s'] or int(qy_b) == int(cut_b['ny_s'])) and (qm_b, qd_b) >= (cut_b['nm'], cut_b['nd']):
                        post_cutover_modified_only = True
                        break
        if post_cutover_modified_only:
            # Drop superseded old-schedule cards when asking strictly about the modified object on/after cutover date
            active_subjs = {
                cut_b['subj']
                for x in prose_order
                for cut_b in [extract_cutover_notice(self.block(x.node).get('evidence', ''))]
                if cut_b and cut_b['subj'] in (question or '')
            }
            def _is_superseded_charter_hit(hit_item) -> bool:
                ev_h = self.block(hit_item.node).get('evidence', '')
                if extract_cutover_notice(ev_h):
                    return False
                old_r = find_old_schedule(ev_h)
                if not old_r:
                    return False
                old_s = {r[0] for r in old_r}
                return any(asubj in old_s for asubj in active_subjs) and not any(
                    osubj not in active_subjs and osubj in (question or '') for osubj in old_s
                )
            prose_order = [x for x in prose_order if not _is_superseded_charter_hit(x)]
            reserve = [x for x in reserve if not _is_superseded_charter_hit(x)]
        elif any(
            extract_cutover_notice(self.block(x.node).get('evidence', '')) is not None
            or re.search(r'其余[^。\n]{0,10}(?:照原章|照原约|按原|不变)|照原章办理', self.block(x.node).get('evidence', ''))
            for x in prose_order
        ):
            for cand in prioritized_prose + [NodeWithScore(node=n, score=0.5) for k in sorted(self.owner.notes) if f'note:{k}' in allowed_skeys for n in self.units(f'note:{k}')]:
                ckey = cand.node.metadata.get('source_key')
                if not ckey or ckey in prose_seen:
                    continue
                c_sid = cand.node.metadata.get('source_id')
                c_fam = (self.owner.notes.get(c_sid, {}).get('parent_note_id') or c_sid) if c_sid else None
                c_blk = self.block(cand.node)
                c_ev = c_blk.get('evidence', '')
                is_old_sched_unit = bool(find_old_schedule(c_ev)) and not extract_cutover_notice(c_ev)
                if (c_fam and c_fam in selected_fams and (is_old_sched_unit or re.search(r'原章|原约|原规|原安排|旧班', (c_blk.get('tab_name') or '') + (c_blk.get('title') or '') + c_ev))) or (
                    q_subj_tokens and any(st in compact(c_ev).casefold() for st in q_subj_tokens) and (is_old_sched_unit or re.search(r'原章|原约|原规定|\d{1,2}:\d{2}', c_ev))
                ):
                    prose_order.append(cand)
                    prose_seen.add(ckey)
                    mark_role(cand, 'primary_prose')
                    break
        # Conversely, if the selected note is an old-schedule unit for a queried peer/subject and its sibling cutover notice in the same family wasn't selected yet, backfill the cutover notice when a date is asked!
        if q_dt_bridge and any(bool(find_old_schedule(self.block(x.node).get('evidence', ''))) for x in prose_order) and not any(extract_cutover_notice(self.block(x.node).get('evidence', '')) for x in prose_order):
            for k_n in sorted(self.owner.notes):
                ckey = f'note:{k_n}'
                if ckey not in allowed_skeys or ckey in prose_seen:
                    continue
                fam_n = self.owner.notes[k_n].get('parent_note_id') or k_n
                if fam_n not in selected_fams:
                    continue
                for n_u in self.units(ckey):
                    u_ev = self.block(n_u).get('evidence', '')
                    if extract_cutover_notice(u_ev):
                        cand_cut = NodeWithScore(node=n_u, score=0.55)
                        prose_order.insert(0, cand_cut)
                        prose_seen.add(ckey)
                        mark_role(cand_cut, 'primary_prose')
                        break
        # When the query explicitly targets handover/schedule objects and matches NO table entities/codes, drop unrelated multi-row tables!
        has_matched_schedule_subj = any(
            (cut_x := extract_cutover_notice(self.block(x.node).get('evidence', ''))) and cut_x['subj'] in (question or '')
            or any(os_s in (question or '') for os_s, _, _ in find_old_schedule(self.block(x.node).get('evidence', '')))
            for x in prose_order
        )
        if has_matched_schedule_subj and not any_queried_tbl_prose and not q_codes and not scoped:
            prose_order = [
                x for x in prose_order
                if len(_table_entities_set(self.block(x.node).get('evidence', ''))) < 2
            ]
            row_order = []
        # Scope reservation must use the same parent selection, not reintroduce
        # the rejected introductory paragraph as a second source fragment.
        reserve=[next((h for h in prose_order if h.node.metadata['source_key']==r.node.metadata['source_key']),r)
            if r.node.metadata.get('kind')!='table_row' else r for r in reserve]
        ordered=reserve+prose_order+row_order
        # Unmapped OCR remains eligible via its own channel; do not mix an OCR
        # table fragment with selected verified rows of that same source.
        row_sources={h.node.metadata['source_key'] for h in row_order}
        ordered += [h for h in supplemental if h.node.metadata['source_key'] not in row_sources][:1]
        # Only optional channel padding is eligible. Keep current ranking,
        # anchor selection and all existing provenance/budget assembly intact.
        _,tail_audit=filter_weak_tails(question,[self.block(h.node) for h in ordered],
            scores={item['id']:item['score'] for item in scores},roles=tail_roles,
            explicit_sources=scoped,notes=self.owner.notes)
        dropped_tails={item['evidence_id'] for item in tail_audit if item['action']=='drop'}
        packed=[];seen=set();omitted=[]
        for h in ordered:
            s=self.block(h.node)
            if s['evidence_id'] in seen:continue
            seen.add(s['evidence_id'])
            if s['evidence_id'] in dropped_tails:
                omitted.append(dict(evidence_id=s['evidence_id'],source_key=s['source_key'],
                    reason='verified_optional_extreme_tail',filter_version=TAIL_FILTER_VERSION))
                continue
            if any(s['source_key']==old['source_key'] and s.get('source_field')==old.get('source_field') and compact(s['evidence']) in compact(old['evidence']) for old in packed):continue
            s['index']=len(packed)+1;s['prompt_block']=f'[{s["index"]}] {s["title"]} · {s["location"]}\n'+s['evidence']
            used=self.owner.contract.count(self.owner.contract.messages(question,packed+[s]))
            # Both retained answer protocols get adequate output space; entire
            # canonical units are omitted explicitly, never sliced mid-row.
            if used+768+128>3072:
                omitted.append(dict(evidence_id=s['evidence_id'],source_key=s['source_key'],reason='whole_unit_token_budget'));continue
            packed.append(s)
        with performance_span('embedding.cache_commit'):
            self.owner.cache.commit()
        stage_identities=dict(
            first_stage_keys=list(dict.fromkeys(h.node.metadata['source_key'] for h in first_stage_hits)),
            candidate_pool=[
                dict(evidence_id=eid_p,source_key=blk_p['source_key'],title=blk_p.get('title'),tab_name=blk_p.get('tab_name'),location=blk_p.get('location'))
                for eid_p,(_,blk_p) in pool.items()
            ],
            reranked=[
                dict(evidence_id=sc_i['id'],source_key=pool[sc_i['id']][1]['source_key'],tab_name=pool[sc_i['id']][1].get('tab_name'),
                     location=pool[sc_i['id']][1].get('location'),score=round(float(sc_i.get('score',0.0)),6))
                for sc_i in scores if sc_i['id'] in pool
            ],
            packed_context=[
                dict(index=s['index'],evidence_id=s['evidence_id'],source_key=s['source_key'],title=s.get('title'),tab_name=s.get('tab_name'),location=s.get('location'))
                for s in packed
            ],
        )
        trace=dict(version='canonical-prose-row-ocr-v2',queries=queries,first_stage_nodes=list(dict.fromkeys(first_stage)),
            rankings=rankings,source_keys=sorted(keys),selected=[dict(evidence_id=s['evidence_id'],source_key=s['source_key'],kind=s.get('kind'),field=s.get('source_field'),raw_evidence=s.get('raw_evidence',[])) for s in packed],
            stage_identities=stage_identities,
            omitted=omitted,coverage_claim='retrieval allocation only, not semantic completeness',
            canonical_reranking=scores,
            weak_tail_filter=dict(version=TAIL_FILTER_VERSION,
                score_semantics='FlashRank ranking values, not factual accuracy probabilities',
                thresholds=dict(primary_min=STRONG_SCORE,tail_max=TAIL_SCORE,relative_max=TAIL_RATIO),
                decisions=tail_audit,removed=len(dropped_tails)),
            channel_allocation=dict(table_row_ids=[h.node.node_id for h in row_order],prose_ids=[h.node.node_id for h in prose_order],
                retained_prior_row_ids=[h.node.node_id for h in old_rows]),
            components=['LlamaIndex QueryFusionRetriever RRF','VectorIndexRetriever','BM25Retriever','FlashRank','original-span parent retrieval','lxml HTML table parser'])
        result=dict(prior,sources=packed,evidence_bridge=trace,scope=scope)
        if prior['route']=='standard_retrieval':result.update(retrieved=rankings,omitted=omitted,queries=queries,components=trace['components'])
        return result
