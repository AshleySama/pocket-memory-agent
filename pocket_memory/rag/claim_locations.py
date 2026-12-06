# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Bind an existing answer to already cited originals without changing any claim."""
import hashlib
import json
import re
import unicodedata

from .citation_display import normalized, presentation, scope_preserved, verbatim_claims
from .numeric_fields import incompatible_amount_role, conflicting_calendar_field
from .performance import completion
from .prose_boundaries import ranges as sentence_ranges


_PROTECTED=re.compile(r'\d+(?:[.,]\d+)*(?:[%‰])?|[A-Za-z][\w.-]*|'
                      r'[零〇两一二三四五六七八九十百千万亿]+(?:年|月|日|天|次|份|项|元|人|级)')
_NO_BASIS=re.compile(r'无法(?:确定|判断|核实|回答)|依据不足|资料不足|没有(?:说明|提供)|未提及|未提供|未涉及|无法据此')
_ASSIGN=re.compile(r'^([^，,；;。:：]{2,28}?)(?:是|为|[：:])([^，,；;。:：]{2,24})$')
_STOP=re.compile(r'根据资料|参考资料|该资料|资料中|根据原文|原文中|因此|这个|的是|可以|可能|应该|主要|包括|是指|没有找到')
_LIMIT=re.compile(r'^\s*(?:但|除非|不过|另有|例外|否则|然而)')


def _text(s):
    return ''.join(unicodedata.normalize('NFKC',s).casefold().split()).strip('。！？!?“”"')


def _parts(s):
    m=_ASSIGN.fullmatch(_text(s))
    return m.groups() if m else ()


def _pairs(s):
    out=set()
    for w in re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+',_STOP.sub(' ',_text(s))):
        if w.isascii():out.add(w)
        else:out.update(w[i:i+2] for i in range(len(w)-1))
    return out


def full_note_prose(source):
    # A full-note coverage proof and a narrower reading location describe
    # different things. Keep the proof intact and only derive a reading aid.
    key=source.get('source_id')
    raw=source.get('raw_evidence') or []
    return (source.get('source_type')=='note' and isinstance(key,int)
            and source.get('node_id')==f'note:{key}:complete' and source.get('coverage_complete') is True
            and not source.get('truncated') and not source.get('table_headers') and not source.get('structured_rows')
            and len(raw)==1 and raw[0].get('field')=='content' and raw[0].get('char_start')==0
            and raw[0].get('quote')==source.get('evidence')
            and not re.search(r'[|<>\t]',source.get('evidence','')))


def full_note_mixed_prose(source):
    """Allow non-table prose sentences inside a full-note source that also has a Markdown pipe table."""
    key=source.get('source_id')
    raw=source.get('raw_evidence') or []
    return (source.get('source_type')=='note' and isinstance(key,int)
            and source.get('node_id')==f'note:{key}:complete' and source.get('coverage_complete') is True
            and not source.get('truncated') and not source.get('table_headers') and not source.get('structured_rows')
            and len(raw)==1 and raw[0].get('field')=='content' and raw[0].get('char_start')==0
            and raw[0].get('quote')==source.get('evidence')
            and not re.search(r'[<>\t]',source.get('evidence','')))


def _coordinates(source,store):
    """Only live coordinates lying inside the actual cited evidence are eligible."""
    from .markdown_table_spans import non_table_prose_ranges
    kind,sid=source.get('source_type'),source.get('source_id')
    is_full = full_note_prose(source) or full_note_mixed_prose(source)
    if kind=='note' and (source.get('kind')=='content' or is_full):
        note=store.get_note(sid)
        if note.id!=sid or any(k in source and source[k]!=getattr(note,k,None) for k in ('parent_note_id','tab_name')):
            return []
        body=note.content
        if is_full and body!=source['evidence']:
            return []
        fingerprint=hashlib.sha256(body.encode()).hexdigest()
        segments=[]
        for member in source.get('citation_members',()):
            if member.get('verification')!='exact_saved_original' or member.get('source_id')!=sid:continue
            if any(member.get(k)!=getattr(note,k,None) for k in ('parent_note_id','tab_name')):continue
            for s in member.get('spans',()):
                a,b=s.get('char_start'),s.get('char_end_exclusive')
                if (s.get('field')=='content' and s.get('source_revision')==fingerprint and isinstance(a,int)
                        and isinstance(b,int) and 0<=a<b<=len(body) and body[a:b]==s.get('quote')):
                    segments.extend(non_table_prose_ranges(body, a, b))
        base=dict(source_id=sid,field='content',parent_note_id=note.parent_note_id,tab_name=note.tab_name)
    elif kind=='document' and source.get('kind')=='document' and source.get('chunk_id') is not None:
        chunk=store.get_document_chunk(source['chunk_id'])
        if chunk.document_id!=sid:return []
        body=chunk.text
        quote=source.get('evidence','')
        if not quote or body.count(quote)!=1:return []
        a=body.index(quote)
        segments=[(a,a+len(quote))]
        fingerprint=hashlib.sha256(body.encode()).hexdigest()
        base=dict(field='document_text',document_id=sid,chunk_id=chunk.id)
    else:return []
    result={}
    for a,b in segments:
        for left,right in sentence_ranges(body[a:b]):
            raw=body[a+left:a+right]
            quote=raw.strip()
            if quote and not re.search(r'[。！？!?；;][”’」]?$',quote):
                continue
            if not 4<=len(quote)<=300 or re.search(r'[<>|\t]',quote) or body.count(quote)!=1:continue
            start=a+left+len(raw)-len(raw.lstrip())
            # A cut-off prefix could remove a subject, negation or condition.
            if start and not re.search(r'(?:^|[。！？!?；;\n][”’」]?|<br\s*/?>|</?p>)\s*$',body[max(0,start-32):start],re.I):
                continue
            result[start]=dict(base,char_start=start,char_end_exclusive=start+len(quote),quote=quote,source_revision=fingerprint)
    groups=[]
    ordered=[s for _,s in sorted(result.items())]
    for i,s in enumerate(ordered):
        window=[]
        for j, following in enumerate(ordered[i:i+3], start=i):
            if window and body[window[-1]['char_end_exclusive']:following['char_start']].strip():
                break
            window.append(following)
            if sum(len(v['quote']) for v in window)>360:break
            has_attached_qualifier_in_segment = (
                j + 1 < len(ordered)
                and not body[following['char_end_exclusive']:ordered[j + 1]['char_start']].strip()
                and bool(_LIMIT.match(ordered[j + 1]['quote']))
            )
            if ((i == 0 or not _LIMIT.match(s['quote']))
                    and not has_attached_qualifier_in_segment):
                groups.append(window.copy())
    return groups


def _anchored(question,claim,excerpt):
    if not scope_preserved(claim,excerpt):return False
    c,e,q=_text(claim),_text(excerpt),_text(question)
    allowed_protected=set(_PROTECTED.findall(e))|set(_PROTECTED.findall(q))
    if any(v not in allowed_protected for v in _PROTECTED.findall(c)):return False
    new=_pairs(claim)-_pairs(question)
    witnessed=new&_pairs(excerpt)
    if not witnessed or len(witnessed)<.40*len(new):return False
    # A common two-character topic alone cannot verify a rewritten assertion,
    # EXCEPT when the novel token is an explicit quoted label/seal
    # copied verbatim from the sentence alongside shared context bigrams.
    value=_parts(claim)
    quoted_vals = [m[1] or m[2] for m in re.finditer(r'“([^”\r\n]{2,20})”|「([^」\r\n]{2,20})」', claim)]
    quoted_ok = any(_text(qv) in e and _text(qv) not in q and f'“{qv}”' in excerpt for qv in quoted_vals) and len(_pairs(claim)&_pairs(excerpt))>=3
    if len(witnessed)<2 and not quoted_ok and not (value and value[1] in e and value[1] not in _text(question)):
        return False
    if value:
        items=[x for x in re.split(r'、|以及|和',value[1]) if 2<=len(x)<=16]
        if len(items)>1 and any(i not in e for i in items):return False
    return True


def _options(question,claim,groups):
    # Each sentence added to the reading range must contribute distinctive
    # text from the answer. Adjacency alone cannot justify a highlight.
    options=[]
    question_terms=_pairs(question)
    claim_terms=_pairs(claim)
    clauses=[t for t in re.split(r'[，,；;](?!即|也就是|换句话说)',claim) if len(t)>=6]
    for group in groups:
        excerpt=''.join(s['quote'] for s in group)
        if incompatible_amount_role(claim,excerpt) or conflicting_calendar_field(claim,excerpt):
            continue
        exact=bool((normalized(claim)==normalized(excerpt) and scope_preserved(claim,excerpt))
                   or (_parts(claim) and _parts(claim)==_parts(excerpt)))
        if exact:
            options.append((group,True,claim_terms))
            continue
        if not _anchored(question,claim,excerpt):
            # Admit a 1-2 sentence group that shares a >=10-char novel verbatim predicate
            # phrase and preserves polarity/protected numbers (e.g. combined contrast answers).
            import difflib
            from collections import Counter
            c_txt, e_txt = _text(claim), _text(excerpt)
            q_txt = _text(question)
            matcher_opt = difflib.SequenceMatcher(None, c_txt, e_txt, autojunk=False)
            blk = matcher_opt.find_longest_match()
            copied = c_txt[blk.a:blk.a + blk.size]
            multi_block_sum = sum(b.size for b in matcher_opt.get_matching_blocks() if b.size >= 4 and c_txt[b.a:b.a + b.size] not in q_txt)
            digit_re = re.compile(r'[+-]?\d+(?:[.,]\d+)*(?:%|‰)?')
            neg_re = re.compile(r'不(?!足|需处理|用处理)|未|无|否|非|禁止|严禁')
            cond_re = re.compile(r'但|仅限|除非|否则|前提是|只有|只限')
            from .ledger_semantics import normalize_numerals_in_text
            allowed_digits = set(digit_re.findall(normalize_numerals_in_text(excerpt))) | set(digit_re.findall(normalize_numerals_in_text(question)))
            claim_norm_num = normalize_numerals_in_text(claim)
            allowed_prot = set(_PROTECTED.findall(normalize_numerals_in_text(e_txt))) | set(_PROTECTED.findall(normalize_numerals_in_text(question)))
            if cond_re.search(excerpt) and Counter(cond_re.findall(claim)) != Counter(cond_re.findall(excerpt)):
                continue
            # Check polarity against either the full excerpt or the specific semicolon branch containing `copied`
            ex_branches = [excerpt] + [eb.strip() for eb in re.split(r'[；;]', excerpt) if copied in _text(eb)]
            cl_branches = [claim] + [cb.strip() for cb in re.split(r'[；;，,]', claim) if copied in _text(cb)]
            polarity_match = any(
                Counter(neg_re.findall(cb)) == Counter(neg_re.findall(eb))
                for cb in cl_branches for eb in ex_branches
            )
            if not (polarity_match and len(group) == 1 and ((blk.size >= 8 and copied not in q_txt) or multi_block_sum >= 8)
                    and not any(d not in allowed_digits for d in digit_re.findall(claim_norm_num))
                    and not any(v not in allowed_prot for v in _PROTECTED.findall(_text(claim_norm_num)))):
                continue
            terms=[_pairs(s['quote']) for s in group]
            covered=set.union(*terms)
            options.append((group, blk.size >= 9 or multi_block_sum >= 8, covered&claim_terms))
            continue
        terms=[_pairs(s['quote']) for s in group]
        if len(terms)>1 and any(not ((part&claim_terms)-set.union(*(terms[:i]+terms[i+1:])))
                                for i,part in enumerate(terms)):continue
        covered=set.union(*terms)
        facets=[_pairs(c)-question_terms for c in clauses]
        if len(facets)>1:
            distinct=[part-set.union(*(facets[:i]+facets[i+1:])) for i,part in enumerate(facets)]
            if any(len(terms)>=2 and len(terms&covered)<.42*len(terms) for terms in distinct):continue
        options.append((group,False,covered&claim_terms))
    exact=[(g,True) for g,yes,_ in options if yes]
    if exact:return exact
    kept=[]
    for group,_,terms in options:
        positions={s['char_start'] for s in group}
        if any(terms<other and positions<={s['char_start'] for s in g} for g,_,other in options):continue
        kept.append((group,False))
    return kept


def plan(question,response,store):
    from .answer_anchor import select, verification_choices, sourced_claims
    from .retained.registry import identity
    prior=response.get('_checked_passages') or {}
    # Reuse answer_passages verification when claims cite individual numbered passages
    # (whether across distinct notes or non-overlapping sentence passages of one note).
    reuse=(prior.get('question')==question and prior.get('answer')==response.get('answer')
           and len({s.get('citation_source_id') or (s.get('source_type'),s.get('source_id'),s.get('index')) for s in response.get('sources',())})>1)
    tasks=[]
    for source in response.get('sources',()):
        if ((source.get('coverage_complete') and not (full_note_prose(source) or full_note_mixed_prose(source)))
                or source.get('structured_rows') or source.get('table_headers')
                or not source.get('index')):continue
        try:
            pres=presentation(source,response['answer'],store=store,question=question)
            if not reuse and pres.get('display_spans') and not pres.get('display_partial_focus'):continue
            from .ledger_semantics import locate_cross_table_inventory_spans
            if locate_cross_table_inventory_spans(question, response['answer'], source, response.get('sources', ()), store) is not None:
                continue
            if source.get('source_type') == 'document':
                from .markdown_table_spans import locate_document_table_spans
                from .ledger_semantics import locate_document_quota_rule_spans
                if (locate_document_table_spans(question, response['answer'], source, store).get('display_spans')
                        or locate_document_quota_rule_spans(question, response['answer'], source, response.get('sources', ()), store).get('display_spans')):
                    continue
            groups=_coordinates(source,store)
        except (KeyError,TypeError,ValueError,AttributeError):continue
        already_quotes={s['quote'] for s in (pres.get('display_spans') or ())}
        claim_items = sourced_claims(response['answer'], source['index'])
        if not claim_items and re.search(rf'支持资料编号[^\n]*\[\s*{int(source["index"])}\s*\]', str(response.get('answer', ''))):
            all_refs = sorted({int(n) for n in re.findall(r'\[\s*(\d+)\s*\]', str(response.get('answer', '')))})
            for raw_ln in str(response.get('answer', '')).splitlines():
                clean_ln = re.sub(r'\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\]', '', raw_ln).strip()
                if len(clean_ln) >= 6 and not re.match(r'^\s*(?:支持资料编号|支持来源|参考资料编号|引用资料编号|来源编号|资料来源)\s*[:：]', clean_ln):
                    claim_items.append({'text': clean_ln, 'citations': all_refs})
        for item in claim_items:
            claim=item['text']
            if source['index'] not in item['citations'] or not 4<=len(claim)<=180:continue
            if _NO_BASIS.search(claim):
                nov_check = _pairs(claim) - _pairs(question)
                if not any(len(nov_check & _pairs(''.join(s['quote'] for s in g))) >= 3 for g in groups):
                    continue
            if not reuse and already_quotes and any(normalized(claim) in normalized(q) or normalized(q) in normalized(claim) for q in already_quotes):
                continue
            full_groups = [g for g in groups if ''.join(x['quote'] for x in g) == str(source.get('evidence', '')).strip()]
            if (reuse and item['citations']==[source['index']]
                    and prior['identities'].get(source['index'])==identity(source)
                    and len(full_groups)==1):
                original=''.join(x['quote'] for x in full_groups[0])
                if (_reviewed_scope(question,claim,original)
                        or (len(_pairs(claim)&_pairs(original))>=2 and not re.search(r'除非|仅限|仅当',original))) and not incompatible_amount_role(claim,original) and not conflicting_calendar_field(claim,original):
                    tasks.append(dict(source=source,claim=claim,options=[(full_groups[0],True)],exact=True,
                                      question_check=False,proof='checked_numbered_passage'))
                    continue
            options=_options(question,claim,groups)
            question_check=False
            if not 1<=len(options)<=3 and item['citations']==[source['index']]:
                verbatim=select(question,claim,groups)
                if verbatim:
                    options=[([verbatim],True)]
                else:
                    options=verification_choices(question,claim,groups)
                    question_check=bool(options)
            elif not options and len(item['citations']) >= 2:
                # Multi-source combined sentence: allow each cited source to match the specific sub-clause(s) it supports.
                sub_spans = []
                for sub_c in [sc.strip() for sc in re.split(r'[，,；;]', claim) if 3 <= len(sc.strip()) <= 90]:
                    sub_opt = _options(question, sub_c, groups)
                    if not sub_opt:
                        v_sub = select(question, sub_c, groups)
                        if v_sub:
                            sub_opt = [([v_sub], True)]
                    if len(sub_opt) == 1:
                        for sp in sub_opt[0][0]:
                            if sp not in sub_spans:
                                sub_spans.append(sp)
                if sub_spans:
                    options = [(sub_spans, True)]
                elif len(full_groups) == 1:
                    import difflib
                    single_quote = ''.join(x['quote'] for x in full_groups[0])
                    blk_fg = difflib.SequenceMatcher(None, _text(claim), _text(single_quote), autojunk=False).find_longest_match()
                    copied_fg = _text(claim)[blk_fg.a:blk_fg.a + blk_fg.size]
                    nov_multi = (_pairs(claim) - _pairs(question)) & _pairs(single_quote)
                    if (len(nov_multi) >= 2 and blk_fg.size >= 5 and copied_fg not in _text(question)
                            and not incompatible_amount_role(claim, single_quote)
                            and not conflicting_calendar_field(claim, single_quote)):
                        tasks.append(dict(source=source, claim=claim, options=[(full_groups[0], True)], exact=True,
                                          question_check=False, proof='checked_numbered_passage'))
                        continue
            if not options and re.search(r'没有改|未改|未被[^\n。]{0,8}(?:修改|替代)|未涉及|仍按|照原章|办法不变|一直交到', str(response.get('answer', ''))):
                pres_groups = [
                    g for g in groups
                    if len(g) == 1 and re.search(r'^(?:其余|其他|未列明)[^。；;\n]{0,16}(?:照原章|不变|仍按原|沿用原)', g[0]['quote'].strip())
                ]
                if len(pres_groups) == 1:
                    options = [(pres_groups[0], True)]
                    question_check = False
            if not options:
                ans_full = str(response.get('answer', ''))
                eff_dt_m = re.search(r'((?:\d{4}年)?\d{1,2}月\d{1,2}日)[^\n。]{0,10}(?:之前|以前|之后|以后|未达生效日)', ans_full)
                if eff_dt_m:
                    dt_tok = eff_dt_m.group(1)
                    eff_groups = [
                        g for g in groups
                        if len(g) == 1 and re.search(rf'自\s*(?:\d{{4}}年)?{re.escape(dt_tok)}[^\n。]*起', g[0]['quote'])
                    ]
                    if len(eff_groups) == 1:
                        options = [(eff_groups[0], True)]
                        question_check = False
            if 1<=len(options)<=(12 if question_check else 3):
                is_exact=(len(options)==1 and options[0][1])
                if not is_exact and len(options)==1 and not question_check:
                    cand_text=''.join(s['quote'] for s in options[0][0])
                    c_terms=_pairs(claim)
                    e_terms=_pairs(cand_text)
                    nov=c_terms-_pairs(question)
                    if (c_terms and nov and len(nov&e_terms)>=max(2, int(.45*len(nov)))
                            and not incompatible_amount_role(claim, cand_text)
                            and not conflicting_calendar_field(claim, cand_text)):
                        is_exact=True
                tasks.append(dict(source=source,claim=claim,options=options,
                                  exact=is_exact,question_check=question_check))
    return tasks


def _reviewed_scope(question,claim,original):
    if scope_preserved(claim,original):
        return True
    from .query import QueryResolver
    if QueryResolver._requested_fields(question)!=('owner',) or re.search(r'前|后',claim):
        return False
    # When only the responsible person was asked for, a validated source may
    # additionally say when the task occurs. Keep that entire sentence visible.
    # A single incidental before/after phrase is allowed. Multiple time
    # branches or other restrictions still need normal scope preservation.
    markers=list(re.finditer(r'前|后',original))
    if len(markers)!=1 or re.search(r'如|则|另由|改由|改为|分别|而由',original):
        return False
    i=markers[0].start()
    return scope_preserved(claim,original[:i]+original[i+1:])


def _bind(task,i,how):
    source=task['source']
    source.setdefault('claim_focus_records',[]).append(dict(claim=task['claim'],how=how,
        source_index=source['index'],spans=task['options'][i][0]))


def attach(question,response,store,engine):
    if (not response.get('sources') or response.get('answer_status') not in (None,'answer','answered','answer_citations_rebound')
            or not response.get('trace',{}).get('generation_calls')):return
    tasks=plan(question,response,store)
    for task in tasks:
        if task['exact']:_bind(task,0,task.get('proof','stated_field_value'))
    pending=[task for task in tasks if not task['exact']]
    if not 1<=len(pending)<=4:return
    schema={}; lines=[]
    for i,t in enumerate(pending,1):
        options=t['options']
        lines.append(f'{i} 待核对：{t["claim"]}\n已引来源《{t["source"]["title"]}》')
        for j,(spans,_) in enumerate(options,1):lines.append(f'{j}. '+''.join(s['quote'] for s in spans))
        schema[str(i)]=dict(type='integer',enum=list(range(len(options)+1)))
    user='\n'.join(lines)
    instructions=('逐项核对待核对句与其已引来源。只有原句完整支持事实、主体、动作、条件和数量口径才选其编号。'
                  '同一文件或同一人物负责不同工作、原句只支持部分、仍有不确定，一律选0。只依据原句。')
    if any(t.get('question_check') for t in pending):
        user='问题：'+question+'\n'+user
        instructions+='只核对实际问到的关系。同名、同值、条件不同、指代不清、只支持部分，都选0，提问本身不能当成原文依据。'
    if len(user)>850:return
    messages=[dict(role='system',content=instructions),
              dict(role='user',content=user)]
    fmt=dict(type='json_object',schema=dict(type='object',properties=schema,required=list(schema),additionalProperties=False))
    tr=response.setdefault('trace',{})
    tr['generation_calls']=tr.get('generation_calls',0)+1
    try:
        generated=completion(engine._llm,messages=messages,response_format=fmt,temperature=0,max_tokens=55)
        choice=generated['choices'][0]
        tr['citation_location_check']=dict(usage=generated.get('usage'),finish_reason=choice['finish_reason'])
        result=json.loads(choice['message']['content'])
    except (ValueError,TypeError,AttributeError,KeyError,IndexError,RuntimeError,OSError) as exc:
        tr['citation_location_check']=dict(error=type(exc).__name__)
        return
    if choice['finish_reason']!='stop' or not isinstance(result,dict) or result.keys()!=schema.keys():return
    for i,t in enumerate(pending,1):
        v=result[str(i)]
        if type(v)!=int or not 1<=v<=len(t['options']):
            continue
        from .answer_anchor import numbers
        original=''.join(s['quote'] for s in t['options'][v-1][0])
        if (incompatible_amount_role(t['claim'],original) or conflicting_calendar_field(t['claim'],original)):
            continue
        if t.get('question_check') and (set(numbers(t['claim']))-set(numbers(original))):
            continue
        norm_claim = unicodedata.normalize('NFKC', t['claim']).replace('−', '-')
        norm_orig = unicodedata.normalize('NFKC', original).replace('−', '-')
        signed_in_claim = re.findall(r'(?<![A-Za-z0-9])([+-])(\d+(?:\.\d+)?)', norm_claim)
        if signed_in_claim:
            def _sign_ok(sign_ch, digits):
                if f'{sign_ch}{digits}' in norm_orig:
                    return True
                if sign_ch == '-' and digits in norm_orig and re.search(r'负|提前|慢|少|减|低', norm_orig) and not re.search(r'超过\s*' + re.escape(digits), norm_orig):
                    return True
                if sign_ch == '+' and digits in norm_orig and re.search(r'正|落后|快|多|增|高', norm_orig) and not re.search(r'超过\s*' + re.escape(digits), norm_orig):
                    return True
                return False
            if not all(_sign_ok(sgn, dgt) for sgn, dgt in signed_in_claim):
                continue
        nov=_pairs(t['claim'])-_pairs(question)
        if nov and not (nov&_pairs(original)):
            continue
        _bind(t,v-1,'checked_original_sentence')


def presentation_fields(source,answer,store):
    records=source.get('claim_focus_records')
    if not records:return {}
    from .answer_anchor import sourced_claims
    valid={c['text'] for c in sourced_claims(answer,source['index'])}
    if not valid and re.search(rf'支持资料编号[^\n]*\[\s*{int(source["index"])}\s*\]', str(answer or '')):
        for raw_ln in str(answer or '').splitlines():
            clean_ln = re.sub(r'\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\]', '', raw_ln).strip()
            if len(clean_ln) >= 6 and not re.match(r'^\s*(?:支持资料编号|支持来源|参考资料编号|引用资料编号|来源编号|资料来源)\s*[:：]', clean_ln):
                valid.add(clean_ln)
    try: live=_coordinates(source,store)
    except (KeyError,TypeError,ValueError,AttributeError):return {}
    spans={}
    for record in records:
        if (record['source_index']==source['index']
                and (record['claim'] in valid or any(record['claim'] in v for v in valid))
                and (record['spans'] in live or all([s] in live for s in record['spans']))):
            for s in record['spans']:spans[s['char_start']]=s
    if not spans:return {}
    values=[v for _,v in sorted(spans.items())]
    result=dict(display_spans=values,display_evidence='\n'.join(v['quote'] for v in values),
                display_evidence_kind='checked_claim_original',display_evidence_count=len(values),
                display_partial_focus=(len({r['claim'] for r in records})<len(valid)),
                display_alignment_semantics='location_in_already_cited_source')
    if source.get('source_type')=='document':result['display_document_spans']=values
    return result
