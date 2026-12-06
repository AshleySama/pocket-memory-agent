# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Render a scoped decision from complete, already cited, checked original sentences."""
import json
import re
import hashlib
import unicodedata

from . import answer_anchor, claim_locations
from .citation_display import normalized, presentation
from .performance import completion
from .prose_boundaries import ranges


_CITATION=re.compile(r'\[(\d+)\]')
_FOOTER=re.compile(r'^\s*(?:支持资料编号|参考资料编号|资料来源|来源编号)\s*[:：]')
_CHOICE=re.compile(r'还是|抑或')
_YESNO=re.compile(r'能否|是否|可否|可以.{0,24}吗|能.{0,24}吗')
_BRANCH=re.compile(r'[；;]|否则|反之|相反|而当|而若')
_GIVEN=re.compile(r'如果|假如|若是|已(?:经|经查|经由)|尚未|还没|没有|无法|看不|不能辨|缺少|未能|超过|低于|达到')


def _literal(value):
    return ''.join(c for c in unicodedata.normalize('NFKC',value)
                   if not c.isspace() and c not in '，,。；;“”‘’「」')


def _attributed_clause(answer, pairs):
    # A reference footer can omit the inline marker on a copied clause. Only
    # restore an already supplied reference when the complete clause can be
    # identified uniquely; retain decimals, qualifiers, the actor, and units.
    local={int(k) for line in answer.splitlines() if not _FOOTER.match(line) for k in _CITATION.findall(line)}
    footer={int(k) for line in answer.splitlines() if _FOOTER.match(line) for k in _CITATION.findall(line)}
    pending={n:t for n,t in pairs if n not in local and n in footer}
    found={}
    for match in re.finditer(r'(?m)(?:^|(?<=[。；;，,]))([^；;，,。\n\[\]]{7,210})(?=[，,；;。]|$)',answer):
        part=match[1].strip()
        normalized_clause=_literal(part)
        hits=[n for n,quote in pairs if answer_anchor.numbers(part)==answer_anchor.numbers(quote) and
              (normalized_clause==_literal(quote) or
               normalized_clause==re.sub(r'^(?:另有|还有|另列|其中有)(?:一[份项条种])?', '',_literal(quote)))]
        if len(hits)==1 and hits[0] in pending:
            found.setdefault(hits[0],[]).append(match.end(1))
    edits=[(positions[0],key) for key,positions in found.items() if len(positions)==1]
    for end,key in sorted(edits,reverse=True):
        answer=answer[:end]+f'[{key}]'+answer[end:]
    return answer if edits else None


def _local_quotes(source,answer,question,store,allow_linked=False):
    if source.get('source_type')!='note' or source.get('table_headers') or source.get('structured_rows'):
        return []
    positions=presentation(source,answer,store=store).get('display_spans')
    if not positions and source.get('claim_focus_records'):
        positions=claim_locations.presentation_fields(source,answer,store).get('display_spans')
    if not positions:
        positions=answer_anchor.presentation(question,answer,source,store).get('display_spans')
    groups=claim_locations._coordinates(source,store)
    valid={(s['char_start'],s['char_end_exclusive']): s for group in groups if len(group)==1 for s in group}
    if positions:
        result=[]
        for p in positions:
            v=valid.get((p['char_start'],p['char_end_exclusive']))
            if not v or v['quote']!=p['quote']:
                return []
            result.append(v['quote'])
        return result
    # The model may already have cited just one entire sentence from this
    # source; the verified membership must match precisely, even without a UI mark.
    text=source.get('evidence','').strip()
    if len(valid)==1 and next(iter(valid.values()))['quote']==text:
        return [text]
    if not allow_linked:
        return []
    # A qualified clause can already be the exact original member of one
    # of several citations. Its prefix must remain visible along with the
    # other verified originals when the decision is checked.
    members=source.get('citation_members') or []
    if len(members)!=1 or members[0].get('verification')!='exact_saved_original':
        return []
    spans=members[0].get('spans') or []
    if len(spans)!=1 or spans[0].get('field')!='content' or spans[0].get('quote')!=text:
        return []
    note=store.get_note(source['source_id'])
    m=members[0]; pos=spans[0]
    if (m.get('source_id')!=note.id or m.get('parent_note_id')!=note.parent_note_id
            or m.get('tab_name')!=note.tab_name or pos.get('source_revision')!=hashlib.sha256(note.content.encode()).hexdigest()):
        return []
    a,b=pos['char_start'],pos['char_end_exclusive']
    if (not isinstance(a,int) or not isinstance(b,int) or not 0<=a<b<=len(note.content)
            or note.content[a:b]!=text or len(list(ranges(text)))!=1
            or (a and note.content[:a].rstrip()[-1:] not in '。！？!?')
            or not re.search(r'[。！？!?][”」]?$',text)):
        return []
    return [text]


def plan(question,response,store):
    answer=response.get('answer','')
    sources=response.get('sources') or []
    if not 1<=len(sources)<=3 or len({s.get('source_id') for s in sources})!=1:
        return None
    pairs=[]
    if _CHOICE.search(question):
        if len(sources)!=1:
            return None
        quotes=_local_quotes(sources[0],answer,question,store)
        if len(quotes)!=1 or not _BRANCH.search(quotes[0]) or normalized(quotes[0]) in normalized(answer):
            return None
        clauses=[normalized(s) for s in _BRANCH.split(quotes[0]) if normalized(s)]
        if len(clauses)!=2 or not all(5<=len(c)<=90 for c in clauses):
            return None
        stem=_CHOICE.split(question,maxsplit=1)[0]
        # A concrete case may already have received the appropriate branch
        # verbatim. Do not turn it back into a general menu of possibilities.
        explicit=normalized(_CITATION.sub('',answer))
        head=re.split(r'[。！？!?\n]',answer.strip(),maxsplit=1)[0]
        if (_GIVEN.search(stem) or any(explicit==c for c in clauses)
                or not 2<=len(head)<=24 or re.search(r'若|如果|当.{1,12}时|视情况|取决于',head)
                or not re.search(r'若|如果|仅当|当.{1,25}时|只有',answer[len(head):])):
            return None
        pairs=[(sources[0]['index'],quotes[0])]
        kind='conditional'
    elif _YESNO.search(question):
        if len(sources)<2 or not re.match(r'^\s*(?:不能|不可以|不行|可以|是的|不能确定|无法确定)[。，,\s]',answer):
            return None
        local={int(k) for line in answer.splitlines() if not _FOOTER.match(line) for k in _CITATION.findall(line)}
        if all(s['index'] in local for s in sources):
            return None
        for src in sources:
            quotes=_local_quotes(src,answer,question,store,allow_linked=True)
            if len(quotes)!=1:
                return None
            pairs.append((src['index'],quotes[0]))
        kind='decision'
    else:
        return None
    if (len({t for _,t in pairs})!=len(pairs) or
            any(len(t)>210 or re.search(r'[<>|\t]|\[\d+\]',t) for _,t in pairs)):
        return None
    return kind,pairs


def apply(question,response,store,engine):
    if (not (_CHOICE.search(question) or _YESNO.search(question)) or
            response.get('answer_status') not in ('answer','answered','answer_citations_rebound')):
        return
    try:
        prepared=plan(question,response,store)
    except (KeyError,AttributeError,TypeError,ValueError):
        return
    if not prepared:
        return
    kind,pairs=prepared
    if kind=='decision':
        repaired=_attributed_clause(response['answer'],pairs)
        if repaired:
            response['answer']=repaired
            response.setdefault('trace',{})['decision_clause_reference']='unique_verbatim_in_previously_cited_original'
            return
    allowed=['keep','conditional'] if kind=='conditional' else ['keep','yes','no']
    system=('按原文回答用户提问，仅判断所列原句是否足以完整回答所有问项、对象与条件。'
            '如果仍需要别的资料、有冲突、需要推断或任一原句无关，选keep。')
    if kind=='conditional':
        system+=('只有原句明确说明问题中两种做法各自适用什么情况，并且用户没有给出决定性的条件，'
                 '以至于两种情况都必须告知，才选conditional。用户已指明情况则选keep。')
    else:
        system+='只有所有原句合在一起明确支持肯定结论才选yes，明确支持否定结论才选no。混合或没有确定结论选keep。'
    messages=[dict(role='system',content=system),dict(role='user',content=question+'\n'+
              '\n'.join(f'[{n}] {quote}' for n,quote in pairs))]
    schema=dict(type='object',properties=dict(result=dict(type='string',enum=allowed)),
                required=['result'],additionalProperties=False)
    trace=response.setdefault('trace',{})
    trace['generation_calls']=trace.get('generation_calls',0)+1
    try:
        call=completion(engine._llm,messages=messages,temperature=0,max_tokens=16,
                        response_format=dict(type='json_object',schema=schema))
        ch=call['choices'][0]
        decision=json.loads(ch['message']['content']) if ch['finish_reason']=='stop' else {}
    except (KeyError,TypeError,ValueError,RuntimeError,OSError,IndexError):
        return
    value=decision.get('result') if isinstance(decision,dict) else None
    if value not in allowed or value=='keep':
        return
    old=response['answer'].strip()
    if value=='yes' and not old.startswith(('可以','是的')):
        return
    if value=='no' and not old.startswith(('不能。','不能，','不可以','不行')):
        return
    intro={'conditional':'要分情况处理。','yes':'可以。','no':'不能。'}[value]
    response['answer']=intro+'\n'+'\n'.join(f'{t} [{n}]' for n,t in pairs)
    trace['checked_decision_reading']=dict(result=value,scope='same_previously_cited_original')
