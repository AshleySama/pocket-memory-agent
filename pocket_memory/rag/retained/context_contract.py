# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Prepare ordinary RAG requests using passages from the original sources.

Existing vectors and upstream BM25/RRF rank the same original anchors. Verified
source headings enrich lexical retrieval, then original sentence spans replace
anchors. PromptHelper and the actual GGUF chat formatter bound the final input.
"""
from pocket_memory.rag.performance import completion
from pocket_memory.rag.performance import timed, span, metric
import bisect
import copy
import hashlib
import re
import time

from llama_index.core import PromptTemplate
from llama_index.core.indices.prompt_helper import PromptHelper
from llama_index.core.postprocessor import MetadataReplacementPostProcessor
from llama_index.core.retrievers import BaseRetriever, QueryFusionRetriever
from llama_index.core.indices.vector_store.retrievers import VectorIndexRetriever
from llama_index.core.schema import NodeWithScore
from llama_index.retrievers.bm25 import BM25Retriever
from llama_cpp import llama_chat_format
from .citation_guard import apply_guard
from .answer_instructions import render_context

CONTEXT = 3072
OUTPUT = 512
MARGIN = 128

def compact(text):
    return ''.join(c for c in text if not c.isspace())


class Original:
    @timed('units.parse_original')
    def __init__(self, body):
        self.body = body
        self.positions = [i for i, c in enumerate(body) if not c.isspace()]
        self.clean = ''.join(body[i] for i in self.positions)
        self.ends = [0] + [m.end() for m in re.finditer(
            r'[。！？!?；;]+[”’\"\']*|(?<!\d)\.(?!\d)(?=\s|$)|\n', body)] + [len(body)]
        self.headers = []
        self.articles = [m.start() for m in re.finditer(r'(?m)^[ \t]*文章[ \t]*\d+[ \t]*\r?$',body)]
        if not self.articles:
            self.articles=[m.start() for m in re.finditer(r'(?m)^[ \t]*(?:Title|标题)[:：]',body)]
        self.metadata = []
        self.metadata_limit = len(body)
        title_lines = list(re.finditer(r'(?m)^[ \t]*(?:Title|标题)[:：]',body))
        if len(title_lines)>1:
            self.metadata_limit=title_lines[1].start()
        opening_end = re.search(r'\r?\n\s*\r?\n',body)
        metadata_end = min(800, opening_end.start() if opening_end else 800)
        lines = list(re.finditer(r'[^\r\n]+', body))
        for m in lines:
            text = m.group().strip()
            if not text:
                continue
            if m.start() < metadata_end and re.match(r'^(?:Title|Publisher|Published at|Author):', text):
                self.metadata.append((m.start(), m.end()))
                continue
            level = None
            if re.match(r'^文章\s*\d+\s*$', text):
                level = 0
            elif re.match(r'^(?:标题|Title)[:：]', text) and len(text) <= 250:
                level = 1
            elif re.match(r'^#{1,6}\s', text):
                level = len(re.match(r'^#+', text).group())
            elif len(text) <= 90 and not re.search(r'[。！？!?；;]', text):
                if re.match(r'^\d{4}年\S{1,25}$', text):
                    level = 0
                elif re.match(r'^[一二三四五六七八九十]+[、．.]', text):
                    level = 1
                elif re.match(r'^[（(][一二三四五六七八九十]+[)）]', text):
                    level = 2
                elif re.match(r'^第[一二三四五六七八九十百0-9]+[章节部篇]',text):
                    level = 2
                # Unmarked short lines are not reliable section boundaries.
                # A sports caption or broken sentence must not become a parent.
            if level is not None:
                self.headers.append((m.start(), m.end(), level))

    def locate(self, text):
        needle = compact(text)
        if not needle:
            return None
        pos = self.clean.find(needle)
        if pos < 0 or self.clean.find(needle, pos + 1) >= 0:
            return None
        return self.positions[pos], self.positions[pos + len(needle) - 1] + 1

    def parents(self, start):
        stack = []
        for a, b, level in self.headers:
            if a >= start:
                break
            while stack and stack[-1][2] >= level:
                stack.pop()
            stack.append((a, b, level))
        metadata=self.metadata if start<self.metadata_limit else []
        return list(dict.fromkeys(metadata + [(a, b) for a, b, _ in stack]))

    def restore(self, text):
        span = self.locate(text)
        if span is None:
            return None
        a, b = span
        lo = self.ends[max(0, bisect.bisect_right(self.ends, a) - 1)]
        hi = self.ends[min(len(self.ends)-1, bisect.bisect_left(self.ends, b))]
        # If this restored block starts a Markdown pipe table, keep any short
        # immediately-preceding legend/unit/sign-definition paragraph attached.
        if lo > 0 and self.body[lo:hi].lstrip().startswith('|'):
            pre_end = len(self.body[:lo].rstrip())
            if pre_end > 0 and not self.body[pre_end:lo].strip():
                para_sep = self.body.rfind('\n\n', 0, pre_end)
                p_a = 0 if para_sep < 0 else para_sep + 2
                while p_a < pre_end and self.body[p_a].isspace():
                    p_a += 1
                pre_para = self.body[p_a:pre_end]
                if (0 < len(pre_para) <= 180
                        and not pre_para.lstrip().startswith(('#', '|'))
                        and hi - p_a <= 1400):
                    lo = p_a
        complete = hi - lo <= 1400
        if not complete:
            lo, hi = a, b
        # A single retrieval anchor can straddle a real section boundary. Its
        # own text stays intact; never add a heading that starts after its start.
        parents = [(x, y) for x, y in self.parents(lo) if y <= lo]
        return dict(start=lo, end=hi, parents=parents, complete_sentence=complete)

    def raw(self, a, b):
        return dict(field='content', char_start=a, char_end_exclusive=b, quote=self.body[a:b])

    def article(self, start):
        i=bisect.bisect_right(self.articles,start)-1
        return self.articles[i] if i>=0 else 0


class CanonicalRetriever(BaseRetriever):
    """Lexical decoration must not create a second RRF identity for an anchor."""
    def __init__(self, inner, originals):
        super().__init__()
        self.inner, self.originals = inner, originals

    def _retrieve(self, query_bundle):
        return [NodeWithScore(node=self.originals[h.node.node_id], score=h.score)
                for h in self.inner.retrieve(query_bundle)]


class Contract:
    def __init__(self, owner):
        self.owner = owner
        self.originals = {}
        self.lexical = {}
        self.formatter = None
        self.expand = MetadataReplacementPostProcessor(target_metadata_key='verified_window')

    def original(self, node):
        m = node.metadata
        if m.get('source_type') != 'note' or m.get('kind') != 'content':
            return None
        key = m['source_id']
        if key not in self.originals:
            self.originals[key] = Original(self.owner.notes[key]['content'])
        return self.originals[key]

    @timed('retrieve.contract')
    def retrieve(self, question, prior_hits):
        allowed, scope = self.owner.scope(question)
        if not allowed:
            return [], scope
        signature = tuple(n.node_id for n in allowed)
        if signature not in self.lexical:
            decorated = []
            for node in allowed:
                n = copy.copy(node)
                source = self.original(node)
                restored = source.restore(node.text) if source else None
                parents = restored['parents'] if restored else []
                header = '\n'.join(source.body[a:b] for a, b in parents)
                n = node.model_copy(update={'text': (header+'\n' if header else '') + node.text})
                decorated.append(n)
            bm25 = BM25Retriever(nodes=decorated, similarity_top_k=min(20, len(decorated)),
                token_pattern=r'[a-zA-Z0-9_]+|[\u4e00-\u9fff]', skip_stemming=True, verbose=False)
            self.lexical[signature] = CanonicalRetriever(bm25, self.owner.by_id)
        vector = VectorIndexRetriever(index=self.owner.index, similarity_top_k=min(20, len(allowed)), node_ids=list(signature))
        fused = QueryFusionRetriever([CanonicalRetriever(vector, self.owner.by_id), self.lexical[signature]],
            llm=self.owner.llm, mode='reciprocal_rerank', similarity_top_k=min(32, len(allowed)),
            num_queries=1, use_async=False)
        enriched = fused.retrieve(question)
        # Metadata enrichment supplements the established retrieval. Retain all
        # original anchors in their original order before adding new candidates;
        # replacing top-k outright lost previously found complementary sources.
        hits=list(prior_hits)
        seen={h.node.node_id for h in hits}
        primary_sources={h.node.metadata.get('source_key') for h in prior_hits[:4]}
        for h in enriched:
            if h.node.node_id not in seen:
                if len(hits) < 14 or h.node.metadata.get('source_key') in primary_sources:
                    hits.append(h);seen.add(h.node.node_id)
        assert len({h.node.node_id for h in hits}) == len(hits)
        assert all(h.node.node_id in signature for h in hits)
        passages=[]
        for h in hits:
            # Rank the same original sentence and verified headings that will be
            # offered as evidence; broken extracted decimals and missing years
            # must not create a different retrieval meaning from generation.
            original=self.original(h.node)
            restored=original.restore(h.node.text) if original else None
            text=h.node.text
            if restored:
                parent_text='\n'.join(original.body[a:b] for a,b in restored['parents'])
                text=(parent_text+'\n' if parent_text else '')+original.body[restored['start']:restored['end']]
            passages.append(dict(id=h.node.node_id,text=text))
        scores=self.owner.context.reranker.rerank(question,passages)
        by_id={h.node.node_id:h for h in hits}
        self.rank_trace=[dict(node_id=p['id'],score=p['score'],selected=i<12) for i,p in enumerate(scores)]
        return [NodeWithScore(node=by_id[p['id']].node,score=p['score']) for p in scores],scope

    def units(self, hits):
        units = []
        for h in hits:
            node = h.node
            source = self.original(node)
            restored = source.restore(node.text) if source else None
            if restored:
                a, b = restored['start'], restored['end']
                parents = restored['parents']
                merged = False
                for prior in units:
                    if prior['source_key'] != node.metadata['source_key'] or prior.get('parents') != parents:
                        continue
                    if prior.get('span') and a <= prior['span'][1] and b >= prior['span'][0]:
                        lo, hi = min(a, prior['span'][0]), max(b, prior['span'][1])
                        if hi-lo <= 1400:
                            prior.update(span=[lo, hi], raw_evidence=[source.raw(x,y) for x,y in parents]+[source.raw(lo,hi)])
                            prior['evidence'] = '\n'.join(s['quote'] for s in prior['raw_evidence'])
                            prior['anchors'].append(node.node_id)
                            if node.metadata.get('chunk_id') is not None:prior['chunk_ids'].append(node.metadata['chunk_id'])
                            merged = True
                            break
                if merged:
                    continue
                spans = [source.raw(x,y) for x,y in parents]+[source.raw(a,b)]
                content = '\n'.join(s['quote'] for s in spans)
                fresh = copy.deepcopy(node)
                fresh.metadata['verified_window'] = content
                expanded = self.expand.postprocess_nodes([NodeWithScore(node=fresh,score=h.score)])[0]
                assert expanded.node.text == content
                unit = dict(**node.metadata, node_id=node.node_id, evidence=content, raw_evidence=spans,
                    parents=parents, span=[a,b], anchors=[node.node_id], complete_sentence=restored['complete_sentence'],
                    source_verification='unique_original_span')
            else:
                content = self.owner.legacy.evidence_text(node)
                unit = dict(**node.metadata, node_id=node.node_id, evidence=content, anchors=[node.node_id],
                    source_verification='legacy_fragment_unmapped', complete_sentence=False)
            unit.update(score=h.score, truncated=False, coverage_complete=False,
                chunk_ids=[node.metadata['chunk_id']] if node.metadata.get('chunk_id') is not None else [])
            units.append(unit)
        return units

    def bundles(self, units):
        """Bind selected spans before generation, without merging source identities.

        Explicit embedded article boundaries split long benchmark/user notes.
        Tabs remain distinct saved source IDs. Unmapped OCR/file fragments stay
        separate; their content is never promoted to a verified content span.
        """
        groups={}
        for unit in units:
            if unit['source_verification']!='unique_original_span':
                groups[(unit['source_key'],unit.get('kind'),unit['node_id'])]=dict(unit)
                continue
            original=self.originals[unit['source_id']]
            a,b=unit['span']
            boundaries=[a]+[x for x in original.articles if a<x<b]+[b]
            for start,end in zip(boundaries,boundaries[1:]):
                article=original.article(start)
                key=(unit['source_key'],unit.get('kind'),article)
                # Parent text must belong to the same explicit article. It is
                # already a verified span from the source.
                spans=[s for s in unit['raw_evidence'][:-1] if original.article(s['char_start'])==article and s['char_end_exclusive']<=start]
                spans.append(original.raw(start,end))
                if key not in groups:
                    groups[key]=dict(unit,raw_evidence=[],anchors=[],chunk_ids=[],original_locations=[],citation_granularity='selected_spans_of_same_source_article',article_start=article)
                g=groups[key];g['raw_evidence'].extend(spans);g['anchors'].extend(unit['anchors'])
                if unit.get('requested_list_spans'):
                    g.setdefault('requested_list_spans',[])
                    for member in unit['requested_list_spans']:
                        if member not in g['requested_list_spans']:
                            g['requested_list_spans'].append(member)
                g['chunk_ids'].extend(unit.get('chunk_ids',[]))
                g['original_locations'].append(unit['location'])
        out=[]
        for group in groups.values():
            if group['source_verification']=='unique_original_span':
                original=self.originals[group['source_id']]
                ranges=[]
                for span in sorted(group['raw_evidence'],key=lambda s:s['char_start']):
                    a,b=span['char_start'],span['char_end_exclusive']
                    if ranges and a<=ranges[-1][1]:ranges[-1][1]=max(ranges[-1][1],b)
                    else:ranges.append([a,b])
                if (ranges and not original.articles and len(original.body)<=600
                        and '|' in '\n'.join(original.body[a:b] for a,b in ranges)):
                    tail_after=original.body[ranges[-1][1]:]
                    if tail_after.strip() and re.search(r'达到|超过|不足|等于|小于|大于|以内|以上|以下|阈值|免', tail_after):
                        ranges[-1][1]=len(original.body)
                group['raw_evidence']=[original.raw(a,b) for a,b in ranges]
                group['evidence']='\n\n'.join(s['quote'] for s in group['raw_evidence'])
                group['anchors']=list(dict.fromkeys(group['anchors']))
                group['chunk_ids']=list(dict.fromkeys(group['chunk_ids']))
                group.pop('chunk_id',None)
                identity=(group['source_key'],group.get('kind'),group['article_start'],ranges)
                group['evidence_id']='bundle:'+hashlib.sha256(repr(identity).encode()).hexdigest()[:24]
                group['node_id']=group['evidence_id']
                group['original_locations']=list(dict.fromkeys(group['original_locations']))
                group['location']='原文证据组 · '+str(len(ranges))+'处已选片段'
            index=len(out)+1
            group=dict(group,index=index,excerpt=group['evidence'])
            group['prompt_block']=f'[{index}] {group["title"]} · {group["location"]}\n'+group['evidence']
            out.append(group)
        return out

    def render_chat(self, messages):
        llm = self.owner.engine._llm
        if self.formatter is None:
            if llm.chat_handler is not None:
                raise ValueError('Unsupported custom chat handler; refuse estimated budget')
            if llm.chat_format == 'chat_template.default':
                self.formatter = llama_chat_format.Jinja2ChatFormatter(
                    template=llm.metadata['tokenizer.chat_template'],
                    eos_token=llm._model.token_get_text(llm.token_eos()) if llm.token_eos()!=-1 else '',
                    bos_token=llm._model.token_get_text(llm.token_bos()) if llm.token_bos()!=-1 else '',
                    stop_token_ids=[llm.token_eos()])
            elif llm.chat_format == 'chatml':
                self.formatter = llama_chat_format.format_chatml
            else:
                raise ValueError('Unsupported chat format for verified budget: '+str(llm.chat_format))
        return self.formatter(messages=messages)

    @timed('pack.token_count')
    def count(self, messages):
        rendered = self.render_chat(messages)
        return len(self.owner.engine._llm.tokenize(rendered.prompt.encode(), add_bos=not rendered.added_special, special=True))

    def messages(self, question, packed):
        from .answer_instructions import render_context_with_suffix
        context, system, suffix = render_context_with_suffix(question, packed)
        return [
            dict(role='system', content=system),
            dict(role='user', content=f'参考资料：\n{context or "（未匹配到指定资料）"}\n\n问题：{question}{suffix}'),
        ]

    @timed('pack.contract')
    def prepare(self, question, prior_hits):
        hits, scope = self.retrieve(question,prior_hits)
        helper = PromptHelper(context_window=CONTEXT, num_output=OUTPUT,
            tokenizer=lambda s:self.owner.engine._llm.tokenize(s.encode(),add_bos=False,special=True))
        rendered = self.render_chat(self.messages(question, []))
        capacity = helper.get_text_splitter_given_prompt(
            PromptTemplate('{original_prompt}').partial_format(original_prompt=rendered.prompt),
            num_chunks=1,padding=MARGIN).chunk_size
        selected, packed, omitted = [], [], []
        from .numbered_evidence import complete_list_units
        raw_units = self.units(hits[:12])
        # Prune low-confidence unrelated tail noise so CPU prefill doesn't chew through
        # 1,200+ irrelevant tokens when top evidence is already sharply separated.
        top_score = float(raw_units[0].get('score', 0.0)) if raw_units else 0.0
        q_codes = {m.lower() for m in re.findall(r'[A-Za-z]{1,6}[-_]?\d{1,6}|\d{4}年', question or '')}
        q_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', re.sub(r'请问|多少|什么|怎么|哪些|是否|能否|需要|可以|还有|现在', '', question or '')))
        q_bg = {q_cjk[i:i+2] for i in range(len(q_cjk) - 1)}
        primary_keys = {u.get('source_key') for u in raw_units[:2]}
        filtered_units = []
        for idx_u, u in enumerate(raw_units):
            sc = float(u.get('score', 0.0))
            ev_low = str(u.get('evidence', '')).lower()
            title_ev = str(u.get('title', '')) + '\n' + str(u.get('evidence', ''))
            has_q_code = bool(q_codes and any(code in ev_low for code in q_codes))
            has_lex = bool(q_bg and any(bg in title_ev for bg in q_bg))
            if top_score >= 0.25:
                keep = (
                    idx_u < 3
                    or sc >= max(0.02, top_score * 0.05)
                    or (u.get('source_key') in primary_keys and sc >= max(0.008, top_score * 0.02))
                    or has_q_code
                )
            else:
                # Low/RRF score regime (e.g. unanswerable fee query): keep top 4 + lexically grounded units, drop pure noise tail
                keep = (idx_u < 4 or has_q_code or (has_lex and sc >= top_score * 0.45))
            if keep:
                filtered_units.append(u)
            else:
                omitted.append(dict(node_id=u['node_id'], reason='low_rerank_score_noise_tail', score=sc))
        # If a staged document paragraph ends with a colon introducing an immediately following
        # table chunk in the same document/section, bring that companion table chunk along.
        present_doc_cids = {
            (u.get('source_id'), u.get('chunk_id'))
            for u in filtered_units
            if u.get('source_type') == 'document' and u.get('chunk_id') is not None
        }
        expanded_filtered = []
        for u in filtered_units:
            expanded_filtered.append(u)
            if (
                u.get('source_type') == 'document'
                and u.get('chunk_id') is not None
                and str(u.get('evidence', '')).rstrip().endswith(('：', ':'))
            ):
                next_key = (u.get('source_id'), int(u['chunk_id']) + 1)
                if next_key not in present_doc_cids:
                    u_loc = str(u.get('location') or '').strip()
                    next_node = next(
                        (
                            n for n in self.owner.nodes
                            if n.metadata.get('source_type') == 'document'
                            and n.metadata.get('source_id') == next_key[0]
                            and n.metadata.get('chunk_id') == next_key[1]
                            and (
                                str(n.text or '').lstrip().startswith(('表头：', '工作表：'))
                                or (u_loc and str(n.metadata.get('location') or '').startswith(u_loc))
                            )
                        ),
                        None,
                    )
                    if next_node is not None:
                        comp_units = self.units([NodeWithScore(node=next_node, score=float(u.get('score', 0.0)))])
                        if comp_units:
                            expanded_filtered.append(comp_units[0])
                            present_doc_cids.add(next_key)
        filtered_units = expanded_filtered
        units = complete_list_units(question,
            {i:unit for i,unit in enumerate(filtered_units)}, self.owner.notes)
        for unit in units.values():
            proposed = self.bundles(selected+[unit])
            used = self.count(self.messages(question,proposed))
            if used+OUTPUT+MARGIN > CONTEXT:
                omitted.append(dict(node_id=unit['node_id'],reason='whole_original_unit_token_budget',tokens=used))
                continue
            selected.append(unit);packed=proposed
        messages = self.messages(question,packed)
        used = self.count(messages)
        assert used+OUTPUT+MARGIN <= CONTEXT
        return packed,messages,dict(scope=scope,retrieved=[dict(node_id=h.node.node_id,score=h.score,**h.node.metadata,text=h.node.text) for h in hits],
            omitted=omitted, messages=messages, evidence_chars=sum(len(p['prompt_block']) for p in packed),
            budget=dict(context=CONTEXT,reserved_output=OUTPUT,margin=MARGIN,prompt_tokens=used,prompt_helper_capacity=capacity),
            reranking=self.rank_trace,rerank_model='FlashRank/ms-marco-MultiBERT-L-12',
            standard_route='reranked_source_contract',components=['BM25Retriever','QueryFusionRetriever','FlashRank','MetadataReplacementPostProcessor','PromptHelper'],
            scope_resolution=getattr(self.owner,'scope_resolution',[]))

    def ask(self, question, prior_hits):
        start = time.perf_counter()
        packed,messages,trace = self.prepare(question,prior_hits)
        result = completion(self.owner.engine._llm,messages=messages,max_tokens=OUTPUT,temperature=0)
        choice = result['choices'][0]
        usage = result.get('usage',{})
        if usage.get('prompt_tokens') is not None:
            assert usage['prompt_tokens'] == trace['budget']['prompt_tokens'], 'Native chat token accounting mismatch'
        trace.update(generation_calls=1,usage=usage,finish_reason=choice['finish_reason'],seconds=time.perf_counter()-start)
        public = [{k:v for k,v in p.items() if k not in ('prompt_block','parents','span')} for p in packed]
        return apply_guard(dict(answer=choice['message']['content'] or '',sources=[],provided_sources=public,trace=trace),repair_callback=None)
