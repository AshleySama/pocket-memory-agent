# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Answer a question using its prepared retrieval result and source registry."""
from pocket_memory.rag.performance import completion
from . import public_candidate as pinned
from . import context_contract as contract_module
import time
normalize=pinned.normalize
public=pinned.public
prompt_text=pinned.prompt_text
paragraphs=pinned.paragraphs
table=pinned.table
decomposed_answer=pinned.decomposed_answer
apply_guard=pinned.apply_guard

class PreparedContract(contract_module.Contract):
    def finish_prepared(self,prepared):
        packed,messages,trace=prepared
        start=time.perf_counter()
        result=completion(self.owner.engine._llm,messages=messages,max_tokens=contract_module.OUTPUT,temperature=0)
        choice=result['choices'][0];usage=result.get('usage',{})
        if usage.get('prompt_tokens') is not None:
            assert usage['prompt_tokens']==trace['budget']['prompt_tokens'],'Native chat token accounting mismatch'
        trace=dict(trace,generation_calls=1,usage=usage,finish_reason=choice['finish_reason'],seconds=time.perf_counter()-start)
        sources=[{k:v for k,v in s.items() if k not in ('prompt_block','parents','span')} for s in packed]
        return apply_guard(dict(answer=choice['message']['content'] or '',sources=[],provided_sources=sources,trace=trace),repair_callback=None)

class PreparedStable(pinned.Candidate):
    def __init__(self, context):
        super().__init__(context)
        self.contract=PreparedContract(self)
    def execute_prepared(self,question,p,ordinary=None):
        began=time.perf_counter()
        if p['route']=='retained':
            if p.get('ordinary_context_contract'):
                return self.contract.finish_prepared(ordinary) if ordinary is not None else self.contract.ask(question if p.get('preserve_raw_question') else normalize(question),p['retrieved'])
            self.legacy._retrieval_once=(p['retrieved'],p['scope'])
            r=self.legacy.ask(question if p.get('preserve_raw_question') else normalize(question));r['trace']['standard_route']='retained';return r
        if p['route']=='exact_table_projection':
            r=p['response'];r['trace']=dict(standard_route=p['route'],scope=p['scope'],generation_calls=0,seconds=time.perf_counter()-began)
            return r
        if p['route']=='standard_retrieval':
            packed=p['sources'];calls=[]
            try:
                if any(s.get('kind')!='table_row' and len(s['evidence'])>=50 for s in packed):
                    answer,bindings,plan,calls,packed=decomposed_answer.joint(question,packed,prompt_text,self.engine._llm,calls)
                else:
                    answer,bindings,plan,calls=decomposed_answer.ask(question,packed,paragraphs,table,prompt_text,self.engine._llm,calls)
                errors=[]
            except (ValueError,KeyError,TypeError) as exc:
                plan=None;bindings=[];errors=[str(exc)]
                answer='本次证据选择未完成核对，暂不生成事实结论。请查看参考资料后缩小问题范围。'
            r=dict(answer=answer,sources=[],provided_sources=[public(s) for s in packed],trace=dict(
                standard_route=p['route'],scope=p['scope'],retrieved=p['retrieved'],omitted=p['omitted'],
                evidence_chars=sum(len(s['prompt_block']) for s in packed),selection_calls=calls,
                components=p['components'],queries=p['queries'],bound_plan=plan,bindings=bindings,binding_errors=errors,
                generation_calls=len(calls),finish_reason='error' if errors else ('stop' if all(c['finish_reason']=='stop' for c in calls) else 'length'),seconds=time.perf_counter()-began))
            return apply_guard(r,repair_callback=None)
        from .answer_instructions import (
            UNIFIED_RAG_SYSTEM_PROMPT,
            _annotate_cross_source_ledger_for_prompt,
            _annotate_signed_pipe_table_for_prompt,
            _annotate_threshold_numerals_for_prompt,
            build_rag_user_suffix,
        )
        packed=p['sources']
        ledger_notes = _annotate_cross_source_ledger_for_prompt(question, packed)
        ctx_blocks = []
        for s in packed:
            blk = _annotate_signed_pipe_table_for_prompt(s['prompt_block'])
            blk = _annotate_threshold_numerals_for_prompt(blk)
            if s.get('index') in ledger_notes:
                blk = blk + '\n' + ledger_notes[s['index']]
            ctx_blocks.append(blk)
        context='\n\n'.join(ctx_blocks)
        suffix = build_rag_user_suffix(question, packed, has_ledger_notes=bool(ledger_notes))
        system = UNIFIED_RAG_SYSTEM_PROMPT
        messages=[dict(role='system',content=system),dict(role='user',content=f'参考资料：\n{context}\n\n问题：{question}{suffix}')]
        used=sum(len(self.engine._llm.tokenize(m['content'].encode(),add_bos=False)) for m in messages)
        output=min(512,max(128,3072-used-128))
        generated=completion(self.engine._llm,messages=messages,max_tokens=output,temperature=0)
        choice=generated['choices'][0];answer=choice['message']['content'] or ''
        r=dict(answer=answer,sources=[],provided_sources=[public(s) for s in packed],trace=dict(
            standard_route=p['route'],scope=p['scope'],retrieved=p.get('retrieved',[]),omitted=p.get('omitted',[]),
            evidence_chars=len(context),messages=messages,components=p.get('components',[]),queries=p.get('queries',[]),
            generation_calls=1,usage=generated.get('usage'),finish_reason=choice['finish_reason'],seconds=time.perf_counter()-began))
        return apply_guard(r,repair_callback=None)
