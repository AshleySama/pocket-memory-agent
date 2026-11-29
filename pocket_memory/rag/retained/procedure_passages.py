# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Read ordered instructions from the named original, preserving its boundaries."""
from difflib import SequenceMatcher
from os.path import commonprefix
import re

from .citation_guard import apply_guard
from .labeled_passages import make_source
from .source_scope import TITLE


PROCESS = r'(?:流程|步骤|程序|环节|顺序)'
ARTICLE = re.compile(r'(?m)^文章\s*\d+\s*\n标题[：:]\s*([^\n]+)')
CHAPTER = re.compile(r'(?<!\S)(\d{1,2})\.(\d{1,2})\s+([\u3400-\u9fff]{2,22})(?=\s)')
HEADING = re.compile(r'(?m)(?:([一二三四五六七八九十]+)、[ \t]*|^[ \t]*(?:#{1,6} )?)([\u3400-\u9fff]{2,24})[ \t]*(?:[:：]|$)')
ITEM = re.compile(r'(?<!\w)(\d{1,2})[、．.]\s*(?!\d)')
MANUAL_ITEM = re.compile(r'(?<!\S)(\d{1,2})\s+(?!(?:页|章|节)(?:\s|[）)]))(?=[\u3400-\u9fff])')
ADVICE = re.compile(r'(?<!\S)(注意|提示|警告)(?:\s+|[:：]\s*)')
QUALIFICATION = re.compile(r'注意(?:事项)?|提示|警告|补充(?:说明|规定)?|例外(?:情况)?|限制(?:条件)?|适用条件')
REVISION = re.compile(r'(?:流程|步骤)(?:已)?(?:另行|临时)?(?:变更|调整|修订|废止)|'
                      r'(?:追加|变更|调整|废止)(?:了)?(?:上述|原)?(?:流程|步骤)')


def render_text(text):
    # Layout spaces inserted between Chinese characters are not word breaks.
    return re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])','',text.strip())


def trim(body,a,b):
    while a<b and body[a].isspace(): a+=1
    while b>a and body[b-1].isspace(): b-=1
    return a,b


def request(question):
    q=TITLE.sub('',question)
    q=re.sub(r'^(?:请)?(?:根据|依据|参考)?(?:回答|说明|列出|请问)?\s*[:：,，]?\s*','',q).strip(' ?？。')
    if not q or len(q)>72 or re.search(r'为何|为什么|如果|仅限|仅在|只看|只要|之后只|除了|与|以及|并且|具体到|[,，；;、]',q):
        return None
    if not re.search(PROCESS+r'|如何|怎样|怎么',q):
        return None
    # A sole operation is required. Keep subject qualifiers so they must
    # match the source as well. Do not turn a compound or comparison into it.
    if re.search(r'对比|区别|正确吗|哪一步|第\S{1,3}步|注意事项|和(?:条件|风险|时间|原因|成本|要求)',q):
        return None
    q=re.sub(r'(?:一般)?按什么顺序进行|(?:都)?(?:要|需要)?(?:经历|经过)哪些环节|'
             r'(?:的)?(?:操作|具体|主要|完整)?'+PROCESS+r'(?:是什么|有哪些|是怎样的|如何安排)?$', '',q)
    return re.sub(r'(?:应当|应该|需要|要)?(?:如何|怎样|怎么)(?:进行|操作)?|请问|参加|(?:的)?一般$', '',q).strip('的 ')


def whole_steps(markers):
    return len(markers)<=16 and [int(m[1]) for m in markers]==list(range(1,len(markers)+1))


def emit(note, parts):
    # Exact ranges for each claim let the UI focus a short step or caution,
    # independent of any sorting/merge policy on the final source cards.
    sources=[];answer=[]
    for text,ranges in parts:
        source=make_source(note,ranges,len(sources)+1)
        sources.append(source)
        answer.append(text+f' [{len(sources)}]')
    result=apply_guard(dict(answer='\n'.join(answer),sources=[],provided_sources=sources,
                            trace=dict(generation_calls=0,messages=[],rendering='ordered_procedure')))
    return dict(mode='single_free_text',sources=sources,direct_record_response=result)


def matches_title(topic,title,head_subject):
    if not head_subject or head_subject not in topic or head_subject not in title:
        return False
    if topic in title:return True
    # Exhaustively cover the subject with contiguous source words of >=2
    # characters. This permits reordered modifiers but never drops an
    # unmatched role, product variant, year or restrictive qualifier.
    subject=topic.replace(head_subject,'',1)
    reached={0}
    for i in range(len(subject)):
        if i in reached:
            reached.update(j for j in range(i+2,len(subject)+1) if subject[i:j] in title)
    return len(subject) in reached


def section_steps(body,a,b):
    matches=list(ITEM.finditer(body,a,b))
    if not matches or body[a:matches[0].start()].strip() or not whole_steps(matches):
        return []
    result=[]
    for j,m in enumerate(matches):
        lo,hi=trim(body,m.end(),matches[j+1].start() if j+1<len(matches) else b)
        if (not 4<=hi-lo<=600 or re.search(r'未完|下页继续|接下页|省略|……|\.\.\.|[：:]\s*$',body[lo:hi])):
            return []
        result.append((lo,hi))
    return result


def show_numbered(body,steps):
    displayed=[]
    for i,(a,b) in enumerate(steps,1):
        value=render_text(body[a:b])
        if value.endswith((';','；')):value=value[:-1].rstrip()+'。'
        displayed.append((f'{i}. '+value,[(a,b)]))
    return displayed


def records(body,title):
    articles=list(ARTICLE.finditer(body))
    if not articles:
        yield title,[],0,len(body),False
        return
    for i,article in enumerate(articles):
        stop=articles[i+1].start() if i+1<len(articles) else len(body)
        yield article[1],[article.span(1)],article.end(),stop,True


def heading_procedure(note,topic):
    body=note['content']
    candidates=[]
    matched_sections=0
    for title,title_ranges,start,stop,excerpt in records(body,note['title']):
        sections=list(HEADING.finditer(body,start,stop))
        for j,h in enumerate(sections):
            head=re.fullmatch(r'(.*?)(?:具体|操作|办理)?'+PROCESS,h[2])
            caption=title+' '+body[start:min(sections[0].start(),start+180)]
            if not head:continue
            subject=head[1]
            if subject:
                if not matches_title(topic,caption+' '+h[2],subject):continue
            elif excerpt or len(topic)<2 or topic not in caption:continue
            matched_sections+=1
            end=sections[j+1].start() if j+1<len(sections) else stop
            if REVISION.search(body,start,stop):return None
            steps=section_steps(body,h.end(),end)
            if not steps:continue
            parts=[]
            after=j+1
            conditions=[]
            while after<len(sections) and QUALIFICATION.fullmatch(sections[after][2]):
                nxt=sections[after]
                limit=sections[after+1].start() if after+1<len(sections) else stop
                a,b=trim(body,nxt.end(),limit)
                if not 2<=b-a<=600:return None
                conditions.append((nxt[2]+'：'+render_text(body[a:b]),[nxt.span(2),(a,b)]))
                after+=1
            name=title.split('_')[0].strip()
            if len(steps)==1:
                # A one-item list at the boundary of an article excerpt is
                # not a complete procedure. Only state what it actually
                # contains, with any labelled adjacent preparatory section.
                if not excerpt or j==0 or not re.search(r'前准备|准备工作|准备事项',sections[j-1][2]):continue
                prep=sections[j-1]
                before=section_steps(body,prep.end(),h.start())
                if not before:continue
                parts.append(('《'+name+'》的'+prep[2]+'：',title_ranges+[prep.span(2)]))
                records_after=[]
                for n,(lower,upper) in enumerate(before,1):
                    raw=body[lower:upper]
                    observed=re.search(r'[,，；;]\s*(?:记录|登记|核对)内容(?:主要)?(?:包括|包含|为)[：:]?\s*',raw)
                    if observed:
                        records_after.append(('记录要求还列有'+render_text(raw[observed.end():]),[(lower,upper)]))
                        parts.append((f'{n}. '+render_text(raw[:observed.start()])+'。',[(lower,upper)]))
                    else:
                        value=render_text(raw)
                        parts.append((f'{n}. '+value.rstrip(' ;；')+('。' if value.endswith((';','；')) else ''),[(lower,upper)]))
                a,b=steps[0]
                # A warning attached to the step may itself be a mandatory
                # condition. Keep its text even when the main sentence is
                # enough to identify the action.
                parts.append((h[2]+'的第 1 步：'+render_text(body[a:b]),[h.span(2),(a,b)]))
                # A form or log can independently attest to further
                # activities even if the dedicated procedure was cut short.
                parts.extend(records_after)
                parts.append(('所选摘录的这份具体流程只编号到第 1 步，后续安排未完整列出。',[h.span(2),steps[0]]))
            else:
                if after==len(sections):
                    last=body[slice(*steps[-1])]
                    if not re.search(r'(?:完成|归档|存档|结束|完毕|办结|关闭工单|签收)[^。！？\n]{0,12}[。！？]\s*$',last):
                        continue
                parts.append(('《'+name+'》的'+h[2]+'：',title_ranges+[h.span(2)]))
                parts.extend(show_numbered(body,steps))
            parts.extend(conditions)
            candidates.append(parts)
    return candidates[0] if matched_sections==len(candidates)==1 else None


def manual_procedure(note,topic):
    body=note['content'];heads=list(CHAPTER.finditer(body))
    found=[]
    for i,first in enumerate(heads[:-2]):
        second,end=heads[i+1:i+3]
        if (first[1]!=second[1] or int(second[2])!=int(first[2])+1
                or body[first.end():second.start()].strip() or end.start()-first.start()>5500):
            continue
        target=first[3]
        operation=commonprefix((target,second[3]));entity=target[len(operation):]
        if len(operation)<2 or len(entity)<2 or topic not in (target,entity+operation):
            continue
        markers=list(MANUAL_ITEM.finditer(body,second.end(),end.start()))
        splits=[i for i,m in enumerate(markers) if m[1]=='1']
        if len(splits)!=2 or splits[0]!=0:continue
        lead,other=markers[:splits[1]],markers[splits[1]:]
        if min(len(lead),len(other))<2 or not whole_steps(lead) or not whole_steps(other):
            continue
        pre=body[second.end():lead[0].start()]
        # Both headings precede both columns in the extracted document. A
        # numbered run alone cannot identify its column: the source must
        # explicitly name the requested operation's component, and that
        # component must occur in this run's action but not the sibling run.
        components=re.findall(re.escape(target)+r'的([\u3400-\u9fff]{2,16})[。；;]',pre)
        if not components:continue
        def action(m,stop):
            raw=body[m.end():stop]
            # Cross references lead into diagram captions. Notes are
            # handled independently, using their own original spans.
            suffix=re.search(r'[（(]\s*请参阅|(?<!\S)(?:注意|提示|警告)(?=[:：\s])',raw)
            return trim(body,m.end(),m.end()+(suffix.start() if suffix else len(raw)))
        runs=[]
        for group,stop in [(lead,other[0].start()),(other,end.start())]:
            runs.append([action(m,group[j+1].start() if j+1<len(group) else stop) for j,m in enumerate(group)])
        actions,adjacent=runs
        left=''.join(render_text(body[a:b]) for a,b in actions)
        right=''.join(render_text(body[a:b]) for a,b in adjacent)
        if not any(c in left and c not in right for c in components):continue
        if any(not re.search(r'[。！!?？]$',body[a:b]) or b-a>280 for a,b in actions):continue
        notes=list(ADVICE.finditer(body,second.end(),other[0].start()))
        if not notes:continue
        context={};failed=False
        for j,m in enumerate(notes):
            boundaries=[other[0].start()]+[n.start() for n in lead if n.start()>m.start()]
            if j+1<len(notes):boundaries.append(notes[j+1].start())
            a,b=trim(body,m.end(),min(boundaries))
            value=render_text(body[a:b])
            if not 2<=len(value)<=320:failed=True;break
            if m.start()>lead[-1].end():
                # After the last step, two columns' warnings may meet.
                # Assign only when the object's name is explicit or the
                # text distinctly echoes actions from one of the runs.
                scores=[SequenceMatcher(None,value,r,autojunk=False).find_longest_match().size for r in (left,right)]
                names_subject=re.search(re.escape(entity)+r'(?:时|后|前|的|[。，,；;])',value)
                if scores[1]>=5 and scores[1]>scores[0] and not names_subject:continue
                if scores[0]<=scores[1] and not names_subject:
                    failed=True;break
            context.setdefault(sum(n.start()<m.start() for n in lead),[]).append((value,[(a,b)]))
        if failed:continue
        parts=[(target+'：',[first.span(3)])]
        # Preamble warnings must be tied to this operation, not merely
        # adjacent on a two-column page.
        if not any(target in value or any(c in value for c in components) for value,_ in context.get(0,[])):continue
        parts.extend(context.get(0,[]))
        for n,(a,b) in enumerate(actions,1):
            parts.append((f'{n}. '+render_text(body[a:b]),[(a,b)]))
            parts.extend(context.get(n,[]))
        found.append(parts)
    return found[0] if len(found)==1 else None


def prepare(question,notes,scope,ocr):
    if not scope.explicit or scope.strict or scope.unresolved or len(scope.pairs)!=1:return None
    sid,fields=next(iter(scope.pairs.items()))
    topic=request(question)
    if not topic or fields!={'content'} or (ocr.get(sid) or '').strip():return None
    note=notes[sid];body=note.get('content') or ''
    if len(body)>100000:return None
    parts=heading_procedure(note,topic)
    if not parts and not ARTICLE.search(body):
        parts=manual_procedure(note,topic)
    return emit(note,parts) if parts else None
