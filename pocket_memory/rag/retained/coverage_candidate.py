# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Assemble source evidence and pass the prepared request to the answer generator."""
from pocket_memory.rag.performance import completion
import time
from . import pilot
from .prepared_pipeline import PreparedStable
from .preserved_units import OriginalUnits,MIN_NOTE_CHARS
from .coverage_contract import CoverageContract
from .evidence_contract import assemble, guard, locations
from .closed_list_context import FACET, OPERATIONS, question_spec, select_context
from .field_reading import field_messages, field_reading
from . import register_policy, paired_reasons
from . import evidence_bridge as canonical
VERSION='rag-sentence-coverage-v4'

class Candidate:
    def __init__(self, context):
        self.context=context
        self.stable=PreparedStable(context)
        self.bridge=canonical.Bridge(self.stable,context.store.db_path)
        self.original_units=OriginalUnits(self.stable)
        self.coverage=CoverageContract(self.stable)
        self._last_list_context = (None, None)

    def list_context(self, question):
        # A Candidate belongs to a single immutable revision and allowed scope.
        # Both the early lookup and the model route read these source records.
        if self._last_list_context[0] != question:
            sources = select_context(question, self.stable, self.bridge.ocr)
            self._last_list_context = (question, sources)
        return self._last_list_context[1]
    def __getattr__(self,name):return getattr(self.stable,name)
    @property
    def engine(self):return self.stable.engine
    @engine.setter
    def engine(self,value):self.stable.engine=value
    @property
    def llm(self):return self.stable.llm
    @llm.setter
    def llm(self,value):self.stable.llm=value
    def prepare(self,question):
        paired = paired_reasons.prepare(question,self.stable,self.bridge.ocr)
        if paired is not None:
            return paired
        return self._prepare_ordinary(question)

    def _prepare_ordinary(self,question):
        p=self.stable.prepare(question)
        families={self.stable.notes.get(h.node.metadata.get('source_id'),{}).get('parent_note_id') or h.node.metadata['source_key']
            for h in p.get('retrieved',[]) if hasattr(h,'node')}
        from .reading_contract import needs_calculation
        ordinary=p.get('ordinary_context_contract',False)
        affected=p['route']=='standard_retrieval' or (ordinary and len(families)>1 and (len(canonical.facets(question))>1 or needs_calculation(question)))
        if ordinary or p['route']=='standard_retrieval':
            focused=self.list_context(question)
            if focused is not None:
                rules = register_policy.bulletin_conditions(question,self.stable.notes,focused)
                sources,audit=assemble(focused if rules else field_reading(question, focused, self.stable.notes))
                spec = question_spec(question)
                if spec and spec[0] is OPERATIONS[0] and not FACET.search(question):
                    for source in sources[1:]:
                        spans = register_policy.linked_field_spans(sources[0],source,self.stable.notes)
                        if spans:
                            source['original_field_rule_spans'] = spans
                    messages = field_messages(question,sources)
                else:
                    messages = self.stable.contract.messages(question,sources)
                tokens=self.stable.contract.count(messages)
                if tokens+512+128<=3072:
                    return dict(mode='single_free_text',sources=sources,messages=messages,
                        baseline_route=p['route'],evidence_bridge=dict(selection='unique_closed_original_list'),
                        assembly=audit,input_tokens=tokens,context_fits=True,bulletin_conditions=rules)
        # On the bridge route only OriginalUnits could consume this preparation.
        # Skip its full retrieval/reranking only when every possible note is
        # known to fail that adapter's shared minimum-length requirement.
        skip_ordinary=ordinary and affected and not self.original_units.may_apply_to_current_notes()
        ordinary_prepared=None
        if ordinary and not skip_ordinary:
            ordinary_prepared=self.stable.contract.prepare(question,p['retrieved'])
            revised=self.original_units.prepare(question,p['retrieved'],ordinary_prepared)
            if revised is not None:
                sources,messages,trace=revised
                tokens=self.stable.contract.count(messages)
                return dict(mode='single_free_text',sources=sources,messages=messages,baseline_route=p['route'],
                    evidence_bridge=trace,assembly=[],input_tokens=tokens,context_fits=tokens+512+128<=3072)
        if not affected and ordinary:
            replacement=self.coverage.prepare(question,ordinary_prepared)
            if replacement is not None:
                ordinary_prepared=replacement
        if not affected:
            p['sources']=locations(p['sources'],self.notes,self.bridge.ocr)
            return dict(mode='preserved_v19',baseline_preparation=p,ordinary_prepared=ordinary_prepared if ordinary else None)
        bridged=self.bridge.prepare(question,p)
        raw_bridged = list(bridged['sources'])
        # Preserve top-to-bottom reading order among chunks belonging to the same note/source_key
        key_order = []
        by_skey = {}
        for item in raw_bridged:
            sk = item.get('source_key') or id(item)
            if sk not in by_skey:
                key_order.append(sk)
                by_skey[sk] = []
            by_skey[sk].append(item)
        ordered_bridged = []
        for sk in key_order:
            grp = by_skey[sk]
            if len(grp) > 1 and all((x.get('raw_evidence') and isinstance(x['raw_evidence'][0].get('char_start'), int)) for x in grp):
                grp = sorted(grp, key=lambda x: x['raw_evidence'][0]['char_start'])
            ordered_bridged.extend(grp)
        sources,audit=assemble(ordered_bridged)
        messages=self.stable.contract.messages(question,sources)
        tokens=self.stable.contract.count(messages)
        bridge_trace=bridged.get('evidence_bridge')
        if skip_ordinary:
            bridge_trace=dict(bridge_trace or {})
            bridge_trace['ordinary_preparation']=dict(skipped=True,
                reason='affected_bridge_route_and_no_eligible_long_note',
                consumer='OriginalUnits.prepare',minimum_note_chars=MIN_NOTE_CHARS)
        return dict(mode='single_free_text',sources=sources,messages=messages,
            baseline_route=p['route'],evidence_bridge=bridge_trace,
            assembly=audit,input_tokens=tokens,context_fits=tokens+512+128<=3072)
    def ask(self,question):
        start=time.perf_counter();p=self.prepare(question)
        if p.get('paired_reasons'):
            response = paired_reasons.answer(p,self.engine)
            if response is not None:
                return response
            # Keep the actual fallback cost visible in diagnostics, including
            # cases in which the ordinary route makes no new model call.
            fallback = self._ask_prepared(question,self._prepare_ordinary(question),start)
            trace = fallback['trace']
            trace['generation_calls'] = trace.get('generation_calls',0) + 1
            trace['reason_selection_fallback'] = dict(input_tokens=p['input_tokens'], causes='insufficient_or_ambiguous_selection')
            return fallback
        return self._ask_prepared(question,p,start)

    def _ask_prepared(self,question,p,start):
        if p['mode']=='preserved_v19':
            # No runtime monkeypatch of scope, retrieval or the old prepare.
            response=guard(self.stable.execute_prepared(question,p['baseline_preparation'],p.get('ordinary_prepared')))
            for key in ('provided_sources','sources'):
                response[key]=locations(response.get(key,[]),self.notes,self.bridge.ocr)
            response['trace']['closeout']=dict(mode='preserved_v19',version=VERSION,seconds=time.perf_counter()-start)
            return response
        if not p['context_fits']:
            return dict(answer='本次相关原文超出可完整处理的范围，请缩小资料范围后再问。',sources=[],provided_sources=p['sources'],
                answer_status='incomplete',citation_validation=dict(passed=True,errors=[]),trace=dict(closeout=dict(mode='blocked_budget',version=VERSION),generation_calls=0))
        generated=completion(self.engine._llm,messages=p['messages'],max_tokens=512,temperature=0)
        ch=generated['choices'][0]
        answer_text, sources = ch['message']['content'] or '', p['sources']
        if p.get('bulletin_conditions'):
            answer_text,sources = register_policy.bind_bulletin_conditions(answer_text,sources,p['bulletin_conditions'])
        response=guard(dict(answer=answer_text,provided_sources=sources,sources=[],
            trace=dict(messages=p['messages'],closeout=dict(mode='single_free_text',version=VERSION),
                assembly=p['assembly'],evidence_bridge=p['evidence_bridge'],baseline_route=p['baseline_route'],
                budget=dict(context=3072,input_tokens=p['input_tokens'],output=512,margin=128),
                generation_calls=1,finish_reason=ch['finish_reason'],usage=generated.get('usage'),seconds=time.perf_counter()-start)))
        if ch['finish_reason']!='stop':response['answer_status']='incomplete'
        return response
