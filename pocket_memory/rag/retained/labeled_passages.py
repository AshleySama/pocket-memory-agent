# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Read bounded author-labelled passages from one explicitly selected original."""
import re
import unicodedata

from .citation_guard import apply_guard
from .enumerated_list import original_span, source_record
from .source_scope import TITLE, norm


YEAR = re.compile(r'(?<!\d)(?:19|20)\d{2}年')
PREFIX = re.compile(r'^(?:请)?(?:根据|依据|参考)?(?:回答|说明|列举|列出|请问)?[:：，,\s]*')
WHICH = r'(?:有)?哪(?:些|几(?:种|项|个|类|条|款))'
QUESTION = re.compile(WHICH + r'|是什么|有什么|什么|分别是|列出|列举')
COMPOUND = re.compile(r'为什么|原因|比较|区别|为何|不包括|仅限|分别从|除外|及其|同时|(?:和|以及|并|且)(?:说明|介绍|给出|列出)|[；;，,、]')
SECTION = re.compile(r'^[#\s]*(?:[一二三四五六七八九十\d]+[、.．]\s*)?((?:19|20)\d{2}年)'
                     r'(?:(?:度)?[:：]|(?:度)?(?:主要|工作|业务|经营|发展|计划|重点|目标|总结))')
NUMBERED = re.compile(r'(?<![\w.])(\d{1,2})[.．](?!\d)\s*')
ORDINAL = re.compile(r'(?:^|[。；;])\s*([一二三四五六七八九十]+)、')
NEXT_HEADING = re.compile(r'^(?:#{1,6}\s|第[一二三四五六七八九十\d]+[章节]|'
                          r'[一二三四五六七八九十\d]+[、.．\u3000\ue000-\uf8ff])')
FORWARD_POINTER = re.compile(
    r'(?<=。)\s*(?:为了?|为便于)(?:实现|落实|完成|执行|达到)'
    r'(?:上述|以上|前述)(?P<previous>[\u3400-\u9fff]{2,6})[，,]\s*'
    r'(?:(?:我们|本单位|本部门|项目组|各方))?(?:将|要)?(?:切实|进一步)?'
    r'(?:抓好|做好|开展|采取|介绍|说明|列出)(?:以下|下列|如下)'
    r'(?:有关|各项|几项)?(?P<next>工作|措施|步骤|安排|事项|内容)[。.]$')
LABEL = re.compile(r'^([\w\s]{2,40}?)(?:为|是)?[:：]')
ITEM = re.compile(r'(?:^|(?<=[。！？]))\s*([A-Za-z\d\u3400-\u9fff][A-Za-z\d\u3400-\u9fff ]{0,13})[:：]')
PARTY = r'[\u3400-\u9fff]{2,12}?'
FILING = re.compile(r'(?P<author>'+PARTY+r')(?P<action>起诉|申请|申报|申诉|投诉)后,\s*'
                    r'请(?P<recipient>'+PARTY+r')(?:支持|核准|受理|批准)'
                    +WHICH+r'(?P<field>'+PARTY+r')')
FILED_LABEL = re.compile(r'(?P<author>'+PARTY+r')向(?P<recipient>'+PARTY+r')'
                         r'(?:提出|提交|递交)(?P<field>'+PARTY+r')')


def filing_matches(query,label):
    """Bind a request to its filer and recipient, before any decision."""
    source=FILED_LABEL.fullmatch(label)
    if not source or source['author']!=query['author']:
        return False
    def recipient(name):
        return '法院' if name=='本院' else name
    field='诉讼请求' if query['field']=='诉请' else query['field']
    # A filing qualifier such as “申诉后” must refer to this same
    # procedure, even when the requester and the recipient coincide.
    stage='诉讼请求' if query['action']=='起诉' else query['action']
    return (recipient(source['recipient'])==recipient(query['recipient'])
            and field==source['field'] and stage in field)


def core_request(question):
    query = unicodedata.normalize('NFKC', PREFIX.sub('', TITLE.sub('',question))).strip(' ？?。')
    if len(query)>88 or not QUESTION.search(query) or (COMPOUND.search(query) and not FILING.fullmatch(query)):
        return ''
    return query


def eligible_note(scope, notes, ocr):
    if not scope.explicit or scope.unresolved or scope.strict or len(scope.pairs)!=1:
        return None
    sid, fields = next(iter(scope.pairs.items()))
    if fields!={'content'} or (ocr.get(sid) or '').strip():
        return None
    note=notes[sid]
    body=note.get('content') or ''
    if (not body or len(body)>100000 or re.search(r'(?im)^\s*(?:文章\s*\d+\s*$|Title:|标题[:：])',body)
            or re.search(r'\[(?:\d{1,3})\](?!\()', body)):
        return None
    return note


def lines(body):
    # Split HTML paragraphs without ever converting offsets in the saved text.
    for match in re.finditer(r'(?:<[^>]*>)|([^<>\r\n]+)',body):
        if match[1] and match[1].strip():
            s=match[1].strip()
            start=match.start()+len(match[1])-len(match[1].lstrip())
            yield start,start+len(s),s


def period_headings(parts):
    heads=[]
    for i,(_,_,line) in enumerate(parts):
        value=unicodedata.normalize('NFKC',line)
        if len(line)<=44 and not re.search(r'[。！?？!；;，,]',line) and (m:=SECTION.match(value)):
            heads.append((i,m[1]))
    return heads


def signature(text):
    value=QUESTION.sub('',text)
    value=re.sub(r'向(?:本院|法院)提出了?|提出了?|^请(?:说明|列出)|^(?:请问|请)|的', '',value)
    return norm(value)


def matches_label(query,label,period,identity,catalogue=False):
    """All remaining query text must be the label or a verified document owner."""
    if filing:=FILING.fullmatch(query):
        return not period and not catalogue and filing_matches(filing,label)
    target=signature(label)
    if period:
        # "为某年制定了哪些要求" and "某年的要求有哪些" point to the
        # same dated field. Consume the reporting verb only beside that year
        # and an actual open enumeration. Approval, revisions, conditions and
        # unknown qualifiers remain visible to the exact-subject check.
        annual_list=r'(?:为|在)?'+re.escape(period)+r'(?:所)?(?:定下|制定|订立|设定|确定|列明)了?(?='+WHICH+r')'
        clean=YEAR.sub('',re.sub(annual_list,'',query))
    else:
        clean=query
    if catalogue and re.search(WHICH,clean):
        clean=re.sub(r'(?:可供?(?:使用|选用|选择)|可用|可选)$','',clean)
    clean=signature(clean)
    if not target or len(target)<2:
        return False
    if clean==target:
        return True
    if not clean.endswith(target):
        return False
    owner=clean[:-len(target)].removesuffix('支持').removesuffix('在')
    return len(owner)>=2 and owner in norm(identity)


def make_source(note,ranges,index=1):
    raws=[original_span(note['content'],a,b,note) for a,b in ranges]
    src=source_record(note,index,raws[-1],raws)
    src.update(display_spans=raws,display_evidence=src['evidence'],display_evidence_count=len(raws),
               prompt_block=f'[{index}] {note["title"]}\n'+src['evidence'])
    return src


def direct(note,ranges,text):
    src=make_source(note,ranges)
    reply=apply_guard(dict(answer=text+' [1]',sources=[],provided_sources=[src],
                           trace=dict(generation_calls=0,messages=[],rendering='author_labelled_passage')))
    return dict(mode='single_free_text',sources=[src],direct_record_response=reply)


def bounded_value(line):
    label=LABEL.match(line)
    if not label:
        return None
    value=line[label.end():]
    ordinals=list(ORDINAL.finditer(value))
    if ordinals:
        expected='一二三四五六七八九十'
        if not 2<=len(ordinals)<=10 or ordinals[0].start()!=0 or any(m[1]!=expected[i] for i,m in enumerate(ordinals)):
            return None
        # A new independently labelled sentence ends the numbered record.
        end=re.search(r'(?<=。)\s*[\w]{2,12}[:：]',value[ordinals[-1].end():])
        length=ordinals[-1].end()+end.start() if end else len(value)
    else:
        length=len(value)
        if re.search(r'[。；;]\s*\w{2,16}[:：]',value):
            return None
    text=value[:length].strip()
    if not 4<=len(text)<=900 or text[-1] not in '。！？!?':
        return None
    # Make fullwidth figures readable without changing names or Chinese
    # punctuation in the quoted passage.
    digits='０１２３４５６７８９ＡＢＣＤＥＦＧＨＩＪＫＬＭＮＯＰＱＲＳＴＵＶＷＸＹＺ．％'
    return label[1],label.end()+length,text.translate(str.maketrans(digits,unicodedata.normalize('NFKC',digits)))


def numbered_catalogue(query,note):
    body=note['content']
    numbers=list(NUMBERED.finditer(body))
    candidates=[]
    for head,end in zip(numbers,numbers[1:]):
        if int(end[1])!=int(head[1])+1 or not 20<=end.start()-head.end()<=2200:
            continue
        chunk=body[head.end():end.start()].strip()
        first=re.match(r'([^。!?！？]{2,55})[。!?！？]',chunk)
        if not first:
            continue
        # Headings in PDF text can be glued to their introductory sentence.
        # Require the same noun at both the start and end of that sentence.
        labels=[first[1][:n] for n in range(2,min(23,len(first[1])//2+1))
                if first[1].endswith(first[1][:n])]
        # Only a repeated product-manual heading or the saved title identifies
        # an external subject. Its mere occurrence in a description does not.
        manuals=re.findall(r'([A-Za-z][A-Za-z0-9 ._-]{2,40})\s*(?:用户手册|操作手册|使用说明)',chunk)
        ident=note['title']+' '+' '.join(manuals)
        if not any(matches_label(query,h,None,ident,catalogue=True) for h in labels):
            continue
        text=chunk[first.end():].strip()
        members=list(ITEM.finditer(text))
        if not 2<=len(members)<=16 or members[0].start()!=0 or len(set(m[1] for m in members))!=len(members):
            continue
        # All colon labels must be accounted for; nested or wrapped headers
        # cannot be flattened by guessing. Qualifiers stay with their labels.
        if text.count('：')+text.count(':')!=len(members) or text[-1] not in '。！？!?':
            continue
        names=[]
        for i,m in enumerate(members):
            definition=text[m.end():members[i+1].start() if i+1<len(members) else len(text)]
            if re.search(r'仅|除非|不支持|禁用|不得|除外|条件|需满足|未启用|停用|下线|不可用|'
                         r'未(?:开放|上线|支持)|暂停|规划中|尚未|只(?:有|能|适用|支持)',definition):
                break
            caveats=[c for c in re.findall(r'[（(]([^（）()]{1,60})[）)]',definition)
                     if re.search(r'支持|适用|限制|版本|型号',c)]
            names.append(m[1].strip()+''.join('（'+c+'）' for c in caveats))
        else:
            candidates.append(([(head.start(),head.end()+len(chunk))],'、'.join(names)+'。'))
    return candidates


def prepare(question, notes, scope, ocr):
    query=core_request(question)
    note=eligible_note(scope,notes,ocr) if query else None
    if note is None:
        return None
    body=note['content']
    years=YEAR.findall(query)
    if len(years)>1:
        return None
    parts=list(lines(body))
    heads=period_headings(parts)
    matching=[i for i,y in heads if y in years]
    if years and len(matching)!=1:
        return None
    year=years[0] if years else None
    # A value amended elsewhere must go to full reading even when only the
    # original wording has a label.
    if re.search(r'(?:变更|撤回|修改|修订|调整|更正|追加)(?:了|后|后的)?(?:诉讼请求|诉请|申请|金额|目标|计划|清单|要求|内容)',body):
        return None
    candidates=[]
    identity=' '.join(re.findall(r'<h[12][^>]*>([^<>]+)</h[12]>',body[:500],re.I))+' '+note['title']
    for i,(a,b,line) in enumerate(parts):
        possible=LABEL.match(line)
        if not possible or not matches_label(query,possible[1],year,identity):
            continue
        refs=[]
        if year:
            if matching[0]>=i or any(matching[0]<other<=i for other,_ in heads):
                continue
            refs.append(parts[matching[0]][:2])
        elif heads:
            continue
        record=bounded_value(line)
        if not record:
            return None
        _,length,answer=record
        pointer=None
        if i+1<len(parts) and length==len(line) and NEXT_HEADING.match(parts[i+1][2]):
            pointer=FORWARD_POINTER.search(answer)
            # This sentence points *back* to our explicitly named field, and
            # forward to a differently named numbered section. Any concrete
            # duty, figure or qualification invalidates the grammar. The full
            # saved paragraph is still available in the citation.
            if pointer and possible[1].endswith(pointer['previous']) and not possible[1].endswith(pointer['next']):
                answer=answer[:pointer.start()]
            else:
                pointer=None
        # Independent unlabeled statements outside the saved paragraph must not
        # be mistaken for continued list items.
        if i+1<len(parts) and length==len(line):
            following=parts[i+1][2]
            if re.match(r'另(?:须|需|有|外)|除此|此外|除外|例外|但(?:须|需|应)|补充|接上',following):
                return None
            # A line break alone cannot close the answer. Require another
            # labelled paragraph, section or chapter; a continued numbered
            # item or arbitrary text is deliberately ambiguous.
            sibling=(pointer or LABEL.match(following) or SECTION.match(unicodedata.normalize('NFKC',following)) or
                     re.match(r'#{1,6}\s|第[一二三四五六七八九十\d]+[章节]|[一二三四五六七八九十]+[\u3000\ue000-\uf8ff]+',following))
            if not sibling:
                return None
        refs.append((a,a+length))
        candidates.append((refs,answer))
    if not year:
        candidates.extend(numbered_catalogue(query,note))
    elif not candidates:
        overview=overview_source(query,note)
        if overview:
            refs,phrase=overview
            candidates.append((refs,year+'小节的工作重点是'+phrase+'。'))
    return direct(note,*candidates[0]) if len(candidates)==1 else None


def overview_source(question,note):
    """Project a priority list only when the annual introduction declares it."""
    query=core_request(question)
    years=YEAR.findall(query)
    if len(years)!=1:
        return None
    lookup=signature(YEAR.sub('',query))
    field=re.fullmatch(r'(?P<owner>.*?)(?:主要|重点|核心)(?:工作|任务|安排|成果|目标|举措)',lookup)
    if not field:
        return None
    parts=list(lines(note['content']))
    heads=period_headings(parts)
    requested=[i for i,year in heads if year==years[0]]
    if len(requested)!=1 or len(heads)<2:
        return None
    i=requested[0]
    # A heading must be followed by an actual introductory paragraph that
    # explicitly states parallel priorities, not a contents page or a table.
    if i+1>=len(parts) or len(parts[i+1][2])>650:
        return None
    intro=parts[i+1][2]
    # Distinguish a clear list of priorities in the lead from ordinary
    # accomplishments, comparisons, conditional measures or nested lists.
    emphasis=r'(?:重点(?:推进|抓好|开展|落实)|狠抓|着力(?:推进|实施)|聚焦|优先(?:推进|开展))'
    item=r'[“”\w\-]{2,30}'
    declared=re.compile(r'(?:^|[，,。；;])\s*(?:(?:本年|本年度|今年|我们|我市|本单位|将))*'
                        r'('+emphasis+item+r'(?:、'+item+r')*(?:以及|和|及)'+item+r')(?=[，,。；;]|$)')
    declarations=list(declared.finditer(intro))
    if len(declarations)!=1 or re.search(r'对比|相比|除非|如果|仅当|原计划|初步|尚未|暂定|待批|调整为|更正为',intro):
        return None
    next_head=next((parts[j][0] for j,_ in heads if j>i),len(note['content']))
    section=note['content'][parts[i][0]:next_head]
    if re.search(r'(?:新增|追加|调整|替换|更正|取消|补充)(?:了|原有|年度)?(?:工作)?(?:重点|优先项)|'
                 r'(?:重点|优先项)(?:工作|任务)?(?:另有|还包括|还包含|调整|变更|更正)',section):
        return None
    refs=[parts[i][:2],parts[i+1][:2]]
    owner=field['owner'].removesuffix('在')
    if owner and owner not in norm(note['title']+' '+parts[i][2]):
        # Some reports speak as the government ("我代表市人民政府") without a
        # byline. Retain the attributed paragraph naming the locality too;
        # mere mention of a city in several project descriptions is inadequate.
        place=re.fullmatch(r'([\u3400-\u9fff]{2,10})(?:市|省|县|区)',owner)
        if not place or section.count(place[1])<2:
            return None
        attribution=[(a,b) for a,b,t in parts if parts[i][0]<a<next_head and
                     re.search(r'(?:我代表|本届)(?:[\u3400-\u9fff]{0,12})政府',t) and
                     re.search(r'(?:支持|推动|促进)'+re.escape(place[1])+r'(?:的)?发展',t)]
        if len(attribution)!=1:
            return None
        refs.insert(0,attribution[0])
    return refs,declarations[0][1]
