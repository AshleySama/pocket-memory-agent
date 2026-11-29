# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Answer simple status requests using the dated record, not later hearsay."""
import re

from .citation_guard import apply_guard
from .enumerated_list import original_span, source_record


CURRENT = re.compile(r'(?P<subject>[\w·]{2,32}?)(?:的)?(?:现状|近况|最新进展|'
                     r'(?:现在|目前|最近|近期|当前)(?:的|过得|进展|情况|状态)?'
                     r'(?:如何|怎么样|怎样|是什么))(?:如何|怎么样|是什么)?(?:了|呢)?')
SECONDHAND = re.compile(r'网[友曝传帖]|匿名|传闻|传言|据说|猜测|爆料|曝料|听说|似乎|不好确定|尚未核实|未经核实|论坛')
DOUBT = re.compile(r'不好确定|不能确定|无法核实|未经核实|没有看到验收单|意见不一|说法不一')
PRIVATE = re.compile(r'住址|住在|居住在|车牌|门牌|嫁给|月收入|身份证|死是活|不雅')
HEADER = re.compile(r'^(?:标题[：:]\s*|#{1,3}\s+)([^\r\n]+)',re.M)
DATE = r'(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|\d{4}-\d{2}-\d{2}'
OFFICIAL = re.compile(r'(?:办公室|项目组|工作组|秘书处|委员会|主管部门)(?:正式)?(?:签发|发布|确认|通报)|'
                      r'正式(?:公告|通报|记录)写明|本人(?:声明|证实)|书面确认|发布公告|公告显示|'
                      r'正式公布|正式确认|记者核实|最新公告|正式声明')
CONTRARY = re.compile(r'更正|撤回|作废|推翻|变更公告|修订|截至今日|今天已')
SENTENCE = re.compile(r'[^。！？!?\r\n]+[。！？!?]?')


def compose(note, records, conclusion):
    sources=[]; lines=[]
    for text, positions in records:
        spans=[original_span(note['content'],a,b,note) for a,b in positions]
        i=len(sources)+1
        s=source_record(note,i,spans[-1],spans)
        s.update(display_spans=spans,display_evidence='\n'.join(v['quote'] for v in spans),display_evidence_count=len(spans))
        sources.append(s)
        lines.append(f'{text} [{i}]')
    if conclusion:
        lines.append(conclusion)
    result=apply_guard(dict(answer='\n'.join(lines),sources=[],provided_sources=sources,
                            trace=dict(generation_calls=0,messages=[],rendering='dated_status_evidence')))
    return dict(mode='single_free_text',sources=sources,direct_record_response=result)


def project(question, notes, scope, ocr):
    if not scope.explicit or scope.unresolved or scope.strict or len(scope.pairs)!=1:
        return None
    sid,fields=next(iter(scope.pairs.items())); note=notes[sid]
    if fields!={'content'} or (ocr.get(sid) or '').strip():return None
    core=re.sub(r'^(?:请)?(?:根据|依据|参考)[《【]'+re.escape(note['title'])+r'[》】](?:回答)?[：:,，\s]*','',question.strip())
    found=CURRENT.fullmatch(core.strip('？? 。'))
    if not found:return None
    subject=found['subject']
    body=note['content'] or ''
    if subject not in body or len(body)>50000 or not SECONDHAND.search(body) or CONTRARY.search(body):
        return None
    headers=list(HEADER.finditer(body))
    if not headers:
        # A small single-topic status log can contain both an informal message
        # and a dated signed record. Keep the complete signed statement.
        if len(body)>1800:
            return None
        sentences=list(SENTENCE.finditer(body))
        formal=[s for s in sentences if OFFICIAL.search(s[0])]
        if len(formal)==1:
            s=formal[0]
            if subject not in s[0] or not re.search(DATE,s[0]) or SECONDHAND.search(s[0]) or PRIVATE.search(s[0]):return None
            # A later substantive statement might supersede the signed line.
            tail=body[s.end():].strip()
            if tail and not re.fullmatch(r'(?:此后|之后|后续)(?:没有|无)(?:新增|更新)(?:记录|消息)[。.]?',tail):
                return None
            return compose(note,[(s[0],[s.span()])],'以上为该记录日期的进展。')
        if formal:return None
        # Require an explicit statement that confirmation is missing. This
        # does not infer absence from a failed search of arbitrarily long text.
        for idx,s in enumerate(sentences):
            if not DOUBT.search(s[0]) or PRIVATE.search(s[0]): continue
            prev=sentences[max(0,idx-1)]
            if subject not in s[0] and (subject not in prev[0] or not SECONDHAND.search(prev[0]) or PRIVATE.search(prev[0])):continue
            if idx!=len(sentences)-1:continue
            lo=s.start() if subject in s[0] else prev.start()
            return compose(note,[(f'这份讨论记录无法确认{subject}的实际状态。',[(lo,s.end())])],'')
        return None
    relevant=[]
    for i,h in enumerate(headers):
        if subject in h[1]:
            end=headers[i+1].start() if i+1<len(headers) else len(body)
            relevant.append((h,body[h.end():end]))
    if len(relevant)<2 or any(OFFICIAL.search(article) for _,article in relevant):return None
    dated=[]
    for h,article in relevant:
        years=set(re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)',h[1]))
        if len(years)!=1:continue
        # The text must explicitly identify whose status it describes. A
        # year mentioned elsewhere in an article does not date this claim.
        for match in re.finditer(re.escape(subject)+r'(?:的)?(?:现状|近况)(?:是|为)([^。！？\n]{2,140})',article):
            quote=match[0]
            if SECONDHAND.search(quote) or PRIVATE.search(quote):continue
            positions=[h.span(1),(h.end()+match.start(),h.end()+match.end())]
            dated.append((f'标注为{next(iter(years))}年的报道写道：“{quote}”。',positions))
    if len(dated)==1:
        statements=[]
        for h,article in relevant:
            statement=re.compile(r'(?:^|[，,。])([\u3400-\u9fff]{2,6}(?:还)?(?:说起|谈及|介绍|谈到)'
                                 +re.escape(subject)+r'(?:的)?(?:近况|现状)[，,:：][^。！？\n]{3,100})')
            for match in statement.finditer(article):
                if not PRIVATE.search(match[1]) and not SECONDHAND.search(match[1]):
                    positions=[(h.end()+match.start(1),h.end()+match.end(1))]
                    statements.append(('资料中还记有采访时的说法：“'+match[1]+'”。',positions))
        return compose(note, dated+(statements if len(statements)==1 else []),
                       '以上是当时的记录，无法据此确认今天的状态。')
    if dated:return None
    # If explicit doubt and a sensitive, unverified detail coexist, cite a
    # short uncertainty clause. Do not reproduce the alleged personal detail.
    if not any(PRIVATE.search(article) for _,article in relevant):return None
    for h,article in relevant:
        for match in DOUBT.finditer(article):
            left=re.search(r'[^，,；;。！？!?…\r\n]{0,32}$',article[:match.start()])[0]
            end=re.match(r'(?:[，,][^。!?！？…；;\r\n]{1,20})?',article[match.end():])[0]
            quote=left+match[0]+end
            if PRIVATE.search(quote):continue
            lo=h.end()+match.start()-len(left)
            return compose(note,[(f'资料中的说法未经证实，无法据此确认{subject}的近况。',
                                  [h.span(1),(lo,lo+len(quote))])],'')
    return None
