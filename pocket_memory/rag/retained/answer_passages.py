# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Give a general reader sentence-level citations without discarding source material."""
import re
import unicodedata
import json

from ..citation_display import verbatim_claims, normalized
from ..numeric_fields import incompatible_amount_role, conflicting_calendar_field
from ..performance import completion
from .fact_passages import single_fact
from .labeled_passages import make_source
from .registry import identity
from .reading_contract import needs_calculation, unwitnessed_waiver


SENTENCE = re.compile(r'[^。！？!?\r\n]+(?:[。！？!?]+[”’」]?|(?=\r?\n|$))')


def native_question(value):
    return unicodedata.normalize('NFKC',value).strip()


def prepare(question, previous, owner):
    is_conflict_compare = bool(re.search(r'相互?矛盾|不一致|说法不一|意见不同|说法不同|相互?冲突|出现分歧', question or ''))
    if (not is_conflict_compare or single_fact(question) or needs_calculation(question)
            or previous.get('paired_reasons') or previous.get('bulletin_conditions')):
        return None
    if previous.get('mode')=='single_free_text' and 'baseline_route' in previous:
        parents, original = previous['sources'], previous['messages']
    elif previous.get('ordinary_prepared') is not None:
        parents, original, _ = previous['ordinary_prepared']
    else:
        return None
    if not parents or len(original)!=2 or len(parents)>12:
        return None
    from ..markdown_table_spans import has_markdown_table, parse_document_kv_tables
    from ..ledger_semantics import bind_cross_source_ledger
    if bind_cross_source_ledger(question, parents) is not None:
        return None
    for p in parents:
        ev_t = str(p.get('evidence') or '')
        if (p.get('table_headers') or p.get('structured_rows')
                or has_markdown_table(ev_t) or parse_document_kv_tables(ev_t)
                or re.search(r'正数|负数|记减号|记加号|自.{1,20}起.{0,24}(?:改在|改为|废止)|照原章', ev_t)):
            return None
    prefix, delimiter, tail = original[1]['content'].rpartition('\n\n问题：')
    tail_q = tail.split('\n（', 1)[0] if delimiter else ''
    if not delimiter or not prefix.startswith('参考资料：\n') or native_question(question)!=native_question(tail_q):
        return None
    blocks = prefix[len('参考资料：\n'):].split('\n\n[')
    if len(blocks)!=len(parents):
        return None
    annotated, sources = [], []
    expanded=False
    for i,(parent,block) in enumerate(zip(parents,blocks)):
        if i:
            block='['+block
        header=f'[{parent["index"]}] '
        if not block.startswith(header) or parent.get('coverage_complete') or not parent.get('evidence'):
            return None
        note=owner.notes.get(parent.get('source_id')) if parent.get('source_type')=='note' and parent.get('kind')=='content' else None
        body=note.get('content','').strip() if note else ''
        # Whole stored prose notes only. Layout, multi-part excerpts and tables
        # remain eligible as complete context with their ordinary source ID.
        splittable=(body and 40<=len(body)<=1300 and block.endswith(body) and
                    not re.search(r'[\[\]【】|<>\t]|https?://',body))
        fragments=list(SENTENCE.finditer(body)) if splittable else []
        if not 2<=len(fragments)<=32 or ''.join(''.join(m[0].split()) for m in fragments)!=''.join(body.split()):
            serial=len(sources)+1
            sources.append(dict(parent,index=serial))
            annotated.append(f'[{serial}] '+block[len(header):])
            continue
        expanded=True
        offset=note['content'].index(body)
        parts=[block[len(header):-len(body)]]
        cursor=0
        for match in fragments:
            serial=len(sources)+1
            parts.extend((body[cursor:match.start()],f'[{serial}] ',match[0]))
            cursor=match.end()
            sources.append(make_source(note,[(offset+match.start(),offset+match.end())],serial))
        parts.append(body[cursor:])
        annotated.append(''.join(parts))
    if not expanded or len(sources)>64:
        return None
    prompt=re.sub(r'本题允许的引用编号只有：[\[\]0-9、，, ]+。','',original[0]['content'])
    prompt+=(f'原文编号为[1]到[{len(sources)}]。一个编号只支持它后面的那一句或那一段表格。'
             '按问题的每种情况、每个问项逐项回答。每一项先摘出足以作答的原句，并紧跟该句编号，再给简短结论。'
             '两句话或表格记录与规则条款共同支持的事实须同时引对应编号。规则与实际发生的事件需分别取证。'
             '涉及期初与已核销次数求剩余时用减法，未扣项不加不减；原文要求记正负号（+、-）的保留符号。')
    if re.search(r'相互?矛盾|不一致|说法不一|意见不同|说法不同|相互?冲突|出现分歧',question):
        prompt+=('读者在对比互相冲突的要求。回答分三项：第一种说法的原文与出处；'
                 '第二种说法的原文与出处；资料如何说明哪种有执行依据。未写采用哪份时就在第三项说明。')
    messages=[dict(role='system',content=prompt),dict(role='user',content='参考资料：\n'+'\n\n'.join(annotated)+delimiter+tail)]
    count=owner.stable.contract.count(messages)
    if count+512+128>min(3072,owner.engine._llm.n_ctx()):
        return None
    return dict(mode='single_free_text',sources=sources,messages=messages,input_tokens=count,
                assembly=[],evidence_bridge={'selection':'whole_note_sentence_citations'},
                original_for_support_check=previous,
                baseline_route=previous.get('baseline_route','retained'),context_fits=True)


def supported(question,response,engine):
    """A narrow citation cannot borrow a fact that only its wider parent supports."""
    if response.get('answer_status') not in ('answer','answered','answer_citations_rebound'):
        return False
    sources={s['index']:s.get('evidence','') for s in response.get('sources',[])}
    claims=verbatim_claims(response['answer'])
    if not claims:
        return False
    # If every cited source is already a multi-line or structured parent block
    # (not a narrow single-sentence split), falling back to ordinary context
    # passes the same block and only duplicates LLM calls.
    all_parent_blocks = all(
        '\n' in str(s.get('evidence', '')).strip() or '|' in str(s.get('evidence', ''))
        for s in response.get('sources', [])
    )
    uncertain=False
    digits=r'\d+(?:[.,]\d+)*(?:%|‰)?'
    q_digits=set(re.findall(digits, question or ''))
    for claim in claims:
        statement=claim['text']
        inline_ids=[int(k) for k in re.findall(r'\[(\d+)\]', statement) if int(k) in sources]
        cited_ids=list(dict.fromkeys(list(claim['citations']) + inline_ids))
        original='\n'.join(sources.get(i,'') for i in cited_ids)
        if not original:
            return False
        if ((set(re.findall(digits,statement)) - set(re.findall(digits,original)) - q_digits)
                or incompatible_amount_role(statement,original) or conflicting_calendar_field(statement,original)
                or unwitnessed_waiver(statement,original)):
            return False
        uncertain |= normalized(statement) not in normalized(original)
    if all_parent_blocks:
        return True
    if not uncertain and len(claims)>1 and all('[' in line for line in response['answer'].splitlines() if line.strip()):
        return True
    evidence='\n'.join(f'[{i}] {t}' for i,t in sources.items())
    request=question+'\n答复：'+response['answer']+'\n答复引用的原句：\n'+evidence
    if len(request)>1550:
        return False
    schema={'type':'object','properties':{'supported':{'type':'boolean'}},'required':['supported'],'additionalProperties':False}
    messages=[dict(role='system',content='逐项核对答复和引用。答复要覆盖问题的各个问项；每条事实、适用条件和动作必须得到它所指编号的原句支持。若答复单方面肯定又称无法判断、混淆两种做法、错引或漏掉问题要求的分支，返回false。不要使用常识。'),dict(role='user',content=request)]
    trace=response.setdefault('trace',{})
    trace['generation_calls']=trace.get('generation_calls',0)+1
    result=completion(engine._llm,messages=messages,temperature=0,max_tokens=16,response_format=dict(type='json_object',schema=schema))
    choice=result['choices'][0]
    try:
        decision=json.loads(choice['message']['content'])
    except (TypeError,ValueError):
        return False
    if (choice['finish_reason']!='stop' or not isinstance(decision,dict)
            or set(decision)!={'supported'} or decision['supported'] is not True):
        return False
    # The verifier saw exactly these numbered originals alongside this complete
    # answer. A later reader can reuse that judgment for a single-sentence
    # location only while both the claim and source are still identical.
    response['_checked_passages'] = {
        'question':question, 'answer':response['answer'],
        'identities':{s['index']:identity(s) for s in response['sources']}}
    return True
