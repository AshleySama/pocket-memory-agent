# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Join requested subjects to a parallel prose passage and a separate saved table.

Use the existing retrieval scope and the original note text. The prose cannot
be replaced by a plausible table description. The table contributes exactly
one row per requested subject; uncertain semantic joins go to the local 4B.
"""
import json
import re
from difflib import SequenceMatcher
from html import unescape

from pocket_memory.rag.performance import completion
from .citation_guard import apply_guard
from .enumerated_list import original_span, source_record
from .field_projection import evidence, resolve_scope
from .question_plan import number, paragraphs
from .source_scope import TITLE
from .table_contract import norm, one_edit


COUNT = re.compile(r'([一二三四五六七八九十两\d]+)\s*(?:项|个|种|条|点|件)')
SELECTION_TOKENS = 24
BREAK = re.compile(r'[，,。？！?!；;：:\n]')
PAIR = re.compile(r'以及|还有|和|与|、')
LIMIT = re.compile(r'仅限|只限|限于|(?:^|[。；;\n])\s*限|只适用|仅适用|只在|仅在|仅[\u3400-\u9fff]{1,8}班|除外|除非|例外|不适用|不得|须经|另须|另需|另行|前提是|但(?:须|需|仅|只|不得|必须)|只有.+才')
RESTRICTED = re.compile(r'页签|标签页|OCR|除外|排除|不含|不包括|假如|如果|仅限|只用|只读|只看|只按|限定在', re.I)
# Request language describes *roles*, never the identities of particular rows.
ROLES = (
    (r'输入|用什么|用哪些|用到哪些|读取|所需资料|吃什么', r'输入|所需(?:资料|材料)|依赖数据'),
    (r'输出|交付|产出',r'输出|交付|产出'),
    (r'由?谁(?:来)?负责|责任角色|负责人|负责岗位|责任人|由谁|责任岗位',r'负责人|责任角色|经办人|负责岗位|责任人|责任岗位|牵头岗位'),
    (r'通过标准|验收标准|怎样算通过|如何验收',r'通过标准|验收标准|判定标准'),
    (r'核心功能|什么功能|能做什么|最贴近|最接近|最适合|对应的|相匹配',r'功能|职责描述|用途'),
    (r'状态|验证了|已验证|通过验证|启用|在用|是否都|是不是都|已经',r'状态|阶段|进度'),
)


def overlap(left, right):
    blocks = SequenceMatcher(None, norm(left), norm(right), autojunk=False).get_matching_blocks()
    sizes = [b.size for b in blocks if b.size >= 2]
    return max(sizes, default=0), sum(sizes)


def visible(text):
    return unescape(re.sub(r'<[^>]*>|[*_]', '', text))


def corroborated_rows(ocr,table,indices):
    """Saved OCR must independently have the same bounded original rows."""
    if not ocr:return True
    body=norm(ocr); header=''.join(map(norm,table['headers']))
    if not body.startswith(header) or LIMIT.search(ocr):
        return False
    starts=[]
    for r in table['rows']:
        key=''.join(map(norm,r['values'][:table['key']+1]))
        if not key or body.count(key)!=1:return False
        starts.append(body.index(key))
    if starts!=sorted(starts) or starts[0]!=len(header):
        return False
    ends=starts[1:]+[len(body)]
    offsets={}; cursor=0
    for line in ocr.splitlines():
        text=norm(line)
        if text:offsets[cursor]=text
        cursor+=len(text)
    for i,(a,b) in enumerate(zip(starts,ends)):
        cells=list(map(norm,table['rows'][i]['values']))
        if body[a:b]==''.join(cells):continue
        if i in indices or a not in offsets or not body[a:b].endswith(cells[-1]):
            return False
        # Other rows may have wrapped/reordered cell fragments. Every piece
        # of language must come from that same row. A single OCR substitution
        # is eligible only *inside* an existing unrequested cell value, bounded
        # by its exact prefix and the next complete cell. This cannot cover a new
        # record, a trailing footnote or a free-standing qualification.
        lines=[v for pos,v in offsets.items() if a<=pos<b]
        remaining=''.join(cells)
        for j in sorted(range(len(lines)),key=lambda j:-len(lines[j])):
            token=lines[j]; pos=remaining.find(token)
            if pos>=0:
                remaining=remaining[:pos]+' '*(len(token))+remaining[pos+len(token):]
            elif not (len(token)==1 and 0<j<len(lines)-1 and
                      any(len(lines[j-1])>=2 and v.startswith(lines[j-1]) and len(v)==len(lines[j-1])+1
                          and one_edit(v,lines[j-1]+token)
                          and cells[k+1]==lines[j+1] for k,v in enumerate(cells[:-1]))):
                return False
    return True


def coordinates(text):
    for clause in BREAK.split(TITLE.sub('', text)):
        pair = [v.strip() for v in PAIR.split(clause)]
        if len(pair) != 2 or any(not 2 <= len(v) <= 38 for v in pair):
            continue
        # Navigation and prompts naming fields can also contain conjunctions.
        # They will not qualify without two independently anchored prose items.
        yield pair


def field_plan(q, table):
    headers, key = table['headers'], table['key']
    selected = set()
    for i, h in enumerate(headers):
        if i != key and norm(h) in norm(q):
            selected.add(i)
    for request, schema in ROLES:
        if not re.search(request, q):
            continue
        hits = [i for i,h in enumerate(headers) if i != key and re.search(schema,h)]
        if len(hits) == 1:
            selected.add(hits[0])
    if len(selected)<2:
        return None
    # An equality question uses one actual categorical column and an actual
    # cell value. Never infer implementation success from a project objective.
    target = None
    all_test = re.search(r'(?:全都|全是|都|均)(.{1,15}?)(?:吗|了[吗？?]|过[？?]|[？?])',q)
    if all_test:
        phrase = re.sub(r'已经|通过|处于|现在|目前|[是否为是过了吗]', '', all_test[1])
        matches=[]
        for i in selected:
            for v in set(r['values'][i] for r in table['rows']):
                word = re.sub(r'^已(?:经)?','',norm(v))
                if len(word)>=2 and word in norm(phrase):
                    matches.append((i,v))
        if len(matches)!=1:
            return None
        target=matches[0]
    return sorted(selected), target


def sections(note):
    body = note['content']
    if len(body)>12000 or re.search(r'<[^>]+>|\[\d+\]',body):
        return
    for a,b,p in paragraphs(body):
        # Parallel original clauses represent sibling concepts. No sentences
        # may be assembled from the document title, a summary or OCR.
        for match in re.finditer(r'[^。！？!?\r\n]+[。！？!?]?', p):
            sentence=match[0]
            if not re.search(r'[；;]',sentence):
                continue
            spans=[]
            prefix = re.match(r'[^；;:：]{1,55}[:：]',sentence)
            begin = prefix.end() if prefix else 0
            for member in re.finditer(r'[^；;]+',sentence[begin:]):
                text = member[0].strip()
                if len(text)<5:
                    break
                lo = a+match.start()+begin+member.start()+len(member[0])-len(member[0].lstrip())
                spans.append((lo,lo+len(text),text))
            else:
                if 2<=len(spans)<=12:
                    yield dict(note=note,start=a+match.start(),end=a+match.end(),members=spans,
                               section=(a,b), intro=prefix[0] if prefix else '')


def match_members(pair, group, question):
    chosen=[]; strength=0
    for subject in pair:
        ranked=[]
        for i,(_,_,line) in enumerate(group['members']):
            longest, shared=overlap(subject,line)
            query_matches=sum(1 for s in set(re.findall(r'(?=([\u3400-\u9fff]{2}))',line))
                              if s in question and s not in subject)
            ranked.append(((longest,shared,query_matches),i))
        ranked.sort(reverse=True)
        score, i=ranked[0]
        if score[0]<2 or score==ranked[1][0] or i in chosen:
            return None
        if score[0]==2 and score[1]<4:
            # One shared two-character noun is not sufficient evidence that a
            # passage describes this subject. Require a second, separately
            # asked action which occurs in this member and no competing one.
            verbs=re.findall(r'([\u3400-\u9fff]{2})(?=什么|哪些|何物|何种|哪类)',question)
            if not any(v not in subject and v in group['members'][i][2] and
                       sum(v in s for _,_,s in group['members'])==1 for v in verbs):
                return None
        chosen.append(i)
        strength+=score[0]*4+min(6,score[1])+min(4,score[2])
    return chosen,strength


def supports_field_request(chunk,table,fields,target):
    rest=norm(chunk)
    key=norm(table['headers'][table['key']])
    # In “对应的工具各用什么资料” the subject is named by the saved key
    # column (“工具名称”). Consume it only as a referring subject immediately
    # ahead of a projected question, keeping unknown qualifiers inspectable.
    named_type=re.fullmatch(r'(.{2,16}?)(?:名称|名字|编号|标识|名)',key)
    if named_type:
        rest=re.sub(r'(?:对应的|上述|这两[项个种])'+re.escape(named_type[1])+
                    r'(?=各|分别|所需|需要|使用|用什么|的输入|的输出)',' ',rest)
    for i in sorted(fields,key=lambda i:-len(table['headers'][i])):
        rest=rest.replace(norm(table['headers'][i]),' ')
    for pat,col in ROLES:
        if any(re.search(col,table['headers'][i]) for i in fields):
            rest=re.sub(pat,' ',rest)
    if target:
        value=norm(target[1])
        rest=rest.replace(value,' ').replace(re.sub(r'^已(?:经)?','',value),' ')
    # Leave substantive qualifiers / unknown requested columns untouched.
    # E.g. “各用什么资料和审批权限” leaves “审批权限” regardless of conjunction.
    rest=re.sub(r'[a-z0-9_]+',lambda m:' ' if m[0] in key else m[0],rest)
    scaffolding=(r'有没有|给出了|给出|给了|分别|逐项|各自|它们|这两项|这两个|两个|两项|哪个|哪些|'
                 r'什么|如何|说明|说清|写出|列出|分别是|属于|对应的|对应|现在|目前|需用|需要|使用|'
                 r'资料|材料|结果|成果|产物|数据|信息|检查单|清单|表格|表中|验证|通过|已经|是不是|'
                 r'以上|另外|以及|还有|并且|都|均|是否|已|能|想|再|由|来|为|和|及|与|或|个|的|'
                 r'谁|是|吗|呢|了|各|要|中|表|里|在|请|把|并|及|做')
    return not re.sub(r'[\W_]+','',re.sub(scaffolding,'',rest))


def supported_clauses(question, pair, group, table, fields, target, table_title):
    """Every independent request clause must have a projected source role."""
    field_language = [pat for pat,col in ROLES if any(re.search(col,table['headers'][i]) for i in fields)]
    header_terms = [table['headers'][i] for i in fields]
    prose=' '.join(m[2] for m in group['members'])
    for chunk in re.split(r'[，,。？！?!；;：:、\n]',TITLE.sub('',question)):
        chunk=chunk.strip()
        if not chunk or not re.search(r'[\w]',chunk):
            continue
        if chunk in pair or all(v in chunk for v in pair):
            continue
        if re.fullmatch(r'[请先按依据据照结合参阅对照和与及的再从看\s]+',chunk):
            continue
        if (any(s in chunk for s in header_terms) or any(re.search(p,chunk) for p in field_language)):
            if supports_field_request(chunk,table,fields,target):continue
            # Matching a row by function is a separate request, not a
            # substantive column. Only allow a bounded matching expression.
            if not re.fullmatch(r'(?:'+re.escape(table_title)+r'|清单|名录|表格|表)(?:里|中|上)(?:哪些|哪两[个项])'
                                r'[\w ]{0,12}?(?:最贴近|最接近|最相关|最符合|最适合)'
                                r'(?:这两个|两项|这些|上述|这两项)?(?:需求|要求|目标|事项)',chunk,re.I):
                return False
            continue
        if target and re.search(r'都|均',chunk):
            continue
        if COUNT.search(chunk) and re.search(r'清单|条件|原则|要求|要点|事项|标准|步骤',chunk):
            continue
        if re.search(r'贴近|接近|匹配|适合|对应|最相关',chunk):
            continue
        if overlap(chunk,prose)[0]>=2 and re.search(r'什么|哪些|分别|目标|设想|希望',chunk):
            continue
        if re.search(r'试点|项目|方案|文档|资料',chunk) and not re.search(r'要|谁|哪|什么|如何|怎么|能否',chunk):
            continue
        return False
    return True


def prepare(question, notes, tables, ocr):
    q=norm(question)
    if (len(q)>240 or RESTRICTED.search(q) or not re.search(r'各|分别|其中|对应|展开|对照',q)
            or not re.search(r'表|清单|检查单|清册|名录|agent|对照',q)):
        return None
    scope=resolve_scope(question, notes)
    if scope.unresolved or scope.constrained:
        return None
    # Use explicit source identities or a literal title anchor for each side
    # of the join. A large unrelated library does not need neural reranking
    # for a pair that the stored structure already disambiguates.
    ids = [i for i in scope.pairs if i in notes and scope.permits(i,'content')
           and (scope.explicit or overlap(q,notes[i]['title'])[0]>=2)]
    if not 2<=len(ids)<=48:
        return None
    requests=list(coordinates(question))
    if not requests:
        return None
    options = []
    for tid in ids:
        if len(tables.get(tid,[])) != 1: continue
        table=tables[tid][0]
        if not 2<=len(table['rows'])<=30: continue
        fp=field_plan(q,table)
        if fp is None: continue
        fields,target=fp
        for pid in ids:
            if pid==tid or tables.get(pid): continue
            for group in sections(notes[pid]):
                for pair in requests:
                    result=match_members(pair,group,q)
                    if not result:continue
                    chosen,score=result
                    wanted=[number(m[1]) for m in COUNT.finditer(q)
                            if re.match(r'[^，,。？?；;、与和的]{0,5}(?:条件|原则|要求|要点|步骤|标准)',q[m.end():])]
                    stated=[number(m[1]) for m in COUNT.finditer(group['intro'])]
                    if wanted and (wanted!=stated or wanted!=[len(group['members'])]): continue
                    if not supported_clauses(question,pair,group,table,fields,target,notes[tid]['title']): continue
                    options.append((score,tid,table,fields,target,group,pair,chosen,bool(wanted)))
    options.sort(key=lambda r:r[0],reverse=True)
    if not options or (len(options)>1 and options[0][0]==options[1][0]):
        return None
    _,tid,table,fields,target,group,pair,chosen,all_members=options[0]
    pid=group['note']['id']; selected={pid,tid}
    if scope.explicit and any(i not in selected for i in ids if not notes[i].get('parent_note_id')):
        return None
    # Outside restrictions may override a row or an otherwise complete quote.
    # Use the full saved texts and related tabs, rather than only top-k hits.
    a,b=group['section']
    for i,n in notes.items():
        family=n.get('parent_note_id') or i
        if i not in selected and family not in selected:
            if i not in scope.pairs:continue
            for paragraph in (n['content'],ocr.get(i,'')):
                if paragraph and LIMIT.search(paragraph):
                    for sentence in re.split(r'[。\n]',visible(paragraph)):
                        if LIMIT.search(sentence) and any(overlap(s,sentence)[0]>=4 for s in pair):
                            return None
            continue
        if i!=tid and ocr.get(i):return None
        text=n['content']
        if i==pid:
            text=text[:a]+text[b:]+text[a:group['start']]+text[group['end']:b]
            if any(overlap(term,visible(text))[0]>=4 and
                   any(overlap(term,seg)[0]>=4 and re.search(r'例外|适用|旧版|曾经|另行|例示|仅为示例',seg)
                       for seg in re.split(r'[。\n]',visible(text))) for term in pair):
                return None
        if i==tid:
            text=text[:table['header_start']]+text[table['rows'][-1]['end']:]
        if LIMIT.search(visible(text)):
            return None
    scoped=[]
    for sid in chosen:
        lo,hi,_=group['members'][sid]
        scoped.append((lo,hi))
    if all_members:scoped=[(group['start'],group['end'])]
    elif LIMIT.search(group['note']['content'][group['start']:group['end']]):
        return None
    source=[]
    for lo,hi in scoped:
        note=group['note']; span=original_span(note['content'],lo,hi,note)
        source.append(source_record(note,len(source)+1,span,[span]))
    # A long distinctive row identifier can be proven lexically. Otherwise
    # ask the model to align one source statement with one *whole* table row.
    fixed=[]
    for term in pair:
        rank=sorted([(overlap(term,r['values'][table['key']]),i) for i,r in enumerate(table['rows'])],reverse=True)
        score=rank[0][0][0]
        fixed.append(rank[0][1] if score>=4 and score>=rank[1][0][0]+2 else None)
    if fixed[0] is not None and fixed[0]==fixed[1]:return None
    # A table row that explicitly names a *different* sibling in the prose
    # cannot be borrowed for the selected subject merely because the row also
    # mentions a person, an amount or a source in one of its value columns.
    heads=[re.split(r'是否|应当|应该|需要|可以|要|须|[，,:：]',member[2],maxsplit=1)[0] for member in group['members']]
    conflicts=[set() for _ in chosen]
    for k,row in enumerate(table['rows']):
        scores=[overlap(h,row['values'][table['key']])[0] for h in heads]
        strongest=max(scores)
        if strongest>=2 and scores.count(strongest)==1:
            owner=scores.index(strongest)
            for j,i in enumerate(chosen):
                if i!=owner:
                    conflicts[j].add(k)
                elif fixed[j] is None:
                    # A shared heading token alone cannot prove a match.
                    # Independently check a distinctive part of its predicate
                    # against non-key values (e.g. a demanded outcome).
                    rest=group['members'][i][2][len(heads[i]):]
                    # A source may describe the shared action in a column the
                    # reader did not ask us to print. Check each cell on its
                    # own so evidence cannot be manufactured across columns.
                    def confirms_predicate(record):
                        return any(overlap(rest,value)[0]>=4 for col,value in enumerate(record['values'])
                                   if col!=table['key'])
                    if confirms_predicate(row) and sum(map(confirms_predicate,table['rows']))==1:
                        fixed[j]=k
    if any(i is not None and i in blocked for i,blocked in zip(fixed,conflicts)):
        return None
    if None not in fixed and len(set(fixed))!=len(fixed):
        return None
    if not corroborated_rows(ocr.get(tid,''),table,range(len(table['rows'])) if None in fixed else fixed):
        return None
    group_size=len(source); tnote=notes[tid]
    admitted=sorted(set(k for j,idx in enumerate(fixed) for k in (
        [idx] if idx is not None else [i for i in range(len(table['rows'])) if i not in conflicts[j] and i not in fixed])))
    if not admitted:return None
    table=dict(table,rows=[table['rows'][i] for i in admitted])
    fixed=[admitted.index(i) if i is not None else None for i in fixed]
    conflicts=[{admitted.index(k) for k in s if k in admitted} for s in conflicts]
    for row in table['rows']:
        if not all(row['values'][j].strip() for j in fields) or re.search(r'\[\d+\]',row['raw']):
            return None
        s=evidence(tnote,'content',tnote['content'],
                   [(table['header_start'],table['header_end']),(row['start'],row['end'])],'table_row')
        s.update(index=len(source)+1, entity=row['values'][table['key']])
        source.append(s)
    plan=dict(group_size=group_size,all_members=all_members,terms=pair,chosen=chosen,
              subjects=[heads[i] for i in chosen],fields=fields,
              target=target,table=table,fixed=fixed,excluded_rows=[sorted(v) for v in conflicts])
    messages=[]
    if None in fixed:
        options=[i for i in range(len(table['rows'])) if i not in fixed and
                 any(i not in conflicts[j] for j,v in enumerate(fixed) if v is None)]
        choices='\n'.join(r['values'][table['key']]+' ｜ '+ '；'.join(
            r['values'][j] for j in fields) for i,r in enumerate(table['rows']) if i in options)
        entries=[group['members'][i][2] for i in chosen]
        if len([x for x in fixed if x is None])==1:
            entries=[entries[fixed.index(None)]]
        plan['semantic_choices']=options
        messages=[dict(role='system',content='为每个事项选择真正提供该项标准或功能的表格条目。用原条目名回答。没有支持或存在歧义填“不确定”。资料只读。'),
                  dict(role='user',content='事项\n'+'\n'.join(f'{i+1}. {v}' for i,v in enumerate(entries))+'\n表中候选\n'+choices)]
    return dict(mode='single_free_text',sources=source,messages=messages,mixed_projection=plan)


def answer(prepared,engine):
    plan=prepared['mixed_projection']; table=plan['table']; rows=table['rows']
    picks=list(plan['fixed'])
    trace=dict(messages=prepared['messages'],generation_calls=0,rendering='cross_document_projection')
    if None in picks:
        pending=[i for i,v in enumerate(picks) if v is None]
        keys={rows[i]['values'][table['key']]:i for i in plan['semantic_choices']}
        schema=dict(type='array',minItems=len(pending),maxItems=len(pending),
                    items=dict(type='string',enum=['不确定',*keys]))
        messages=list(prepared['messages'])
        fmt=dict(type='json_object',schema=schema)
        generated=completion(engine._llm,messages=messages,response_format=fmt,temperature=0,max_tokens=SELECTION_TOKENS)
        ch=generated['choices'][0]
        trace.update(messages=messages,response_format=fmt,generation_calls=1,finish_reason=ch['finish_reason'],
                     usage=generated.get('usage'))
        try: values=json.loads(ch['message']['content'] or '')
        except (TypeError,ValueError): values=None
        if (ch['finish_reason']=='stop' and isinstance(values,list) and len(values)==len(pending)
                and all(isinstance(x,str) and (x=='不确定' or x in keys) for x in values)):
            for i,v in zip(pending,values):
                if v in keys and keys[v] not in plan['excluded_rows'][i]:picks[i]=keys[v]
    sources=prepared['sources']; n=plan['group_size']; parts=[]
    for src in sources[:n]: parts.append(src['evidence'].rstrip('；;。')+'。 ['+str(src['index'])+']')
    if picks[0] is not None and picks[0]==picks[1]:
        picks=list(plan['fixed'])
    used=list(sources[:n])
    for j,k in enumerate(picks):
        if k is None:
            parts.append(f'“{plan["subjects"][j]}”暂时无法与表格中的一行唯一对应。')
            continue
        row=rows[k]['values']; idx=n+1+k; used.append(sources[n+k])
        cells='；'.join(f'{table["headers"][i]}为{row[i]}' for i in plan['fields'])
        parts.append(f'{row[table["key"]]}：{cells}。 [{idx}]')
    if plan['target'] and None not in picks:
        field,value=plan['target']; same=all(rows[k]['values'][field]==value for k in picks)
        parts.append(('两项均为' if same else '两项并非均为')+value+'。 '+''.join(f'[{n+1+k}]' for k in picks))
    return apply_guard(dict(answer='\n\n'.join(parts),provided_sources=used,sources=[],trace=trace))
