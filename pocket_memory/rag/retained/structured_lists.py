# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Reconstruct bounded collections from an explicitly selected saved original."""
import re

from .citation_guard import apply_guard
from .labeled_passages import make_source
from .source_scope import TITLE, norm


RANK = re.compile(r'排行榜|榜单|排名榜')
INTRO = re.compile(r'(?:以下|下面|下列|如下)[^。？！!?\n]{2,110}?(?:排行榜|榜单|排名榜)[^。？！!?\n]{0,25}[！!。:：]')
ARTICLE = re.compile(r'(?m)^(?:文章\s*\d+\s*\n标题[：:][ \t]*|[ \t]{0,3}#{1,6}[ \t]+)(?P<title>[^\r\n]+)')
NEXT = re.compile(r'(?:看过.{2,65}的人还看了|上一篇\s*[:：]|下一篇\s*[:：]|相关阅读\s*[:：])')
PERIOD = r'上午|下午|早上|晚上'
CLOCK = r'(?<!\d)\d{1,2}(?:\s*[:：]\s*\d{2}|[点时](?:\d{1,2}分)?)'
CLOCKS = re.compile(r'(?P<period>'+PERIOD+r')\s*(?P<count>[一二三四五六七八九十\d]+场[：:]\s*)?'
                    r'(?P<times>'+CLOCK+r'(?:[、,，]\s*'+CLOCK+r')*)')
COUNT_QUERY = re.compile(r'(?:多少|几(?:个)?)(?:个)?场(?:次)?|几次')
OUTLINE_QUERY = re.compile(r'哪(?:几个|些|几)方面|哪些(?:方面|板块)|主要(?:方面|板块)')
HEADING = re.compile(r'(?m)^[ \t　]*(?:——|—\s|#{2,4}\s+)(?P<text>[^。？！!?\r\n，,；;]{3,36})(?:。|[ \t]*\r?$)')
COLLECTION = re.compile(r'(.{2,20}?)(?:的)(?:著名|主要|知名|常见|代表性)?([\u3400-\u9fff]{2,8}?)(?:都)?有(?:哪(?:一些|些)|什么)')
UNSUPPORTED = re.compile(r'只(?:要|列|看)|不包括|排除|分别比较|按.{1,5}排序|为什么|多少钱|前几|前\d|第[一二三四五六七八九十\d]+名')


def query_text(question):
    q = TITLE.sub('', question)
    return re.sub(r'^(?:请)?(?:根据|依据|结合|参考)?(?:回答|说明|列出|列举)?[：:，,\s]*', '', q).strip('？?。 ')


def selected_note(notes, scope, ocr):
    if not scope.explicit or scope.strict or scope.unresolved or len(scope.pairs) != 1:
        return None
    sid, fields = next(iter(scope.pairs.items()))
    note = notes[sid]
    if fields == {'content'} and not (ocr.get(sid) or '').strip() and 0 < len(note.get('content') or '') <= 60000:
        return note


def direct(note, paragraphs):
    sources, output = [], []
    for summary, ranges in paragraphs:
        index = len(sources) + 1
        sources.append(make_source(note, ranges, index))
        output.append(summary + f' [{index}]')
    reply = apply_guard(dict(answer='\n'.join(output), provided_sources=sources, sources=[],
                             trace=dict(messages=[], generation_calls=0, rendering='scoped_collection')))
    return dict(mode='single_free_text', sources=sources, direct_record_response=reply)


def canonical_clocks(entry):
    clocks = []
    for item in re.finditer(CLOCK, entry['times']):
        digits = [int(x) for x in re.findall(r'\d+', item[0])]
        hour, minute = digits[0], digits[1] if len(digits) > 1 else 0
        if hour > 23 or minute > 59 or (entry['period'] in ('上午','早上') and hour > 12):
            return None
        if entry['period'] in ('下午','晚上') and hour < 12:
            hour += 12
        clocks.append(hour * 60 + minute)
    if entry['count']:
        count = re.match(r'[一二三四五六七八九十\d]+', entry['count'])[0]
        number = int(count) if count.isdigit() else '一二三四五六七八九十'.find(count) + 1
        if number != len(clocks):
            return None
    return clocks


def schedule(note, q):
    body = note['content']
    if not COUNT_QUERY.search(q) or not re.search(r'每天|每日|一天', q):
        return None
    # Only count enumerated start times scoped to the requested site/activity.
    # Duration, intervals, prices and day-of-week exceptions need the full reader.
    if re.search(r'周[一二三四五六日末]|节假|票价|多久|时长|几点结束|到哪|是否|或者|和.{1,6}分别|以及', q):
        return None
    candidates = []
    for sent in re.finditer(r'[^。！!?？\r\n]+', body):
        loc = re.search(r'(?P<site>[\u3400-\u9fff]{2,24})\s*(?:每天|每日|一天)(?P<activity>[^，,。；;]{2,36})[，,：:]', sent[0])
        if not loc:
            continue
        site = loc['site']
        activities = re.findall(r'[\u3400-\u9fff]{2,}', re.sub(
            r'都|有|固定|场次|共|安排|举行|举办|开设|提供|如下', ' ', loc['activity']))
        if site not in q or not any(s in q for s in activities):
            continue
        owner = re.sub(r'^(?:请问|文中|资料中|按文中|按资料|根据文中|在)*', '',q.split(site,1)[0])
        if owner and norm(owner) not in norm(body[max(0,sent.start()-450):sent.start()+loc.end()]):
            continue
        residual = q[q.index(site)+len(site):]
        for activity in activities:
            residual = residual.replace(activity,'')
        residual = re.sub(r'固定|时间表|时刻表|表演|演出|安排|举办|举行|一共|总共|合计|每天|每日|一天|'
                          r'有|的|一共|几个|多少|几|个|场次|场|次|算起来|[，,:：、\s]', '',residual)
        if residual:
            continue
        entries = list(CLOCKS.finditer(sent[0], loc.end()))
        if not entries:
            continue
        core = sent[0][loc.end():entries[-1].end()]
        residue = CLOCKS.sub('', core).strip('，, ；;：:')
        if residue not in ('', '分别为','时间为','分别是','时间分别为'):
            return None
        trailing = sent[0][entries[-1].end():]
        if re.search(CLOCK+r'|(?:临时|另外|增加|加场|取消|除外|调整|可能|例外|仅限|周末|假[日期]|不含|每逢|视情况)', sent[0][:entries[0].start()]+trailing):
            return None
        next_sentence = re.match(r'[。！？!?？\r\n\s]*([^。！？!?？\r\n]{1,180})', body[sent.end():])
        if next_sentence and re.search(
                r'节假日|休息日|(?:周|星期|礼拜)[一二三四五六日天末]|若遇|如遇|以.{1,10}为准|'
                r'临时|加场|停办|停演|停课|暂停|取消|不适用|例外|调整|另行|除外|顺延',
                next_sentence[1]):
            return None
        periods = [entry['period'] for entry in entries]
        counts = [canonical_clocks(entry) for entry in entries]
        if len(set(periods)) != len(periods) or None in counts:
            return None
        all_times = [t for group in counts for t in group]
        if len(set(all_times)) != len(all_times):
            return None
        text = f'文中{site}的每日时间表列出{len(all_times)}场：'+'；'.join(entry[0] for entry in entries)+'。'
        candidates.append((text, [(sent.start()+loc.start(),sent.start()+entries[-1].end())]))
    return direct(note, candidates) if len(candidates) == 1 else None


def headings(note, q):
    if not OUTLINE_QUERY.search(q) or not re.search(r'报告|文章|资料|本文|文中',q):
        return None
    residual = re.sub(r'请|这篇|这份|这次|文章|文中|本文|报告|主要|是从|从|讲了|讲|介绍了?|'
                      r'哪几个方面|哪些方面|哪些板块|哪几方面|主要方面|主要板块|对|的情况|进行了|进行|工作|涵盖了?|有|哪些|什么', '',q)
    # A named subject should be explicitly introduced in the report's masthead.
    if residual and norm(residual) not in norm(note['content'][:250]):
        return None
    matches = list(HEADING.finditer(note['content']))
    if not 3 <= len(matches) <= 12:
        return None
    matches = [m for m in matches if not re.match(r'\d{4}年',m['text'])]
    if len(matches)<3 or len({m['text'] for m in matches}) != len(matches):
        return None
    # Reject a mixture of peer and subordinate section levels, or an incomplete
    # set of parallel bullet headings. Masthead datelines are not section titles.
    prefix = [m[0].strip().split(m['text'])[0].strip() for m in matches]
    styles = re.findall(r'(?m)^[ \t　]*(——|—\s|#{2,4}\s+)(?!\s*\d{4}年)',note['content'])
    if len(set(prefix)) != 1 or len(styles) != len(matches) or any(re.search(r'[:：]|\d{2,}',m['text']) for m in matches):
        return None
    return direct(note, [(m['text']+'。',[m.span('text')]) for m in matches])


def entry_heading(description):
    # Flattened exports often repeat a heading as the subject of the first
    # sentence. Accept only a verifiable word-for-word recurrence near the start.
    for size in range(min(18, len(description)//2), 1, -1):
        name = description[:size]
        if re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9]+',name):
            again = re.search(re.escape(name),description[size:size+20+size])
            if again and not re.search(r'[。！？；，,、]',description[size:size+again.start()]):
                return name


def catalogue(note, q):
    task = COLLECTION.fullmatch(q)
    if not task or norm(task[1]) != norm(note['content'].splitlines()[0]):
        return None
    body = note['content']
    # Adjacent entries sharing a bibliography marker can delimit a single
    # flattened section. Neither a marker nor a heading alone proves a member.
    starts = list(re.finditer(r'(?<!\S)(?:[\u3400-\u9fff]{0,3})'+re.escape(task[2])+r'[ \t]+(?=\S)',body))
    if len(starts)!=1:
        return None
    begin = starts[0].end()
    markers = list(re.finditer(r'\s*\[(\d+)\]\s*',body[begin:]))
    if not markers:
        return None
    rows = []
    pos = begin
    for marker in markers:
        end = begin + marker.start()
        if marker[1]!=markers[0][1]:
            break
        chunk = body[pos:end]
        label = entry_heading(chunk)
        if not label:
            return None
        first = re.search(r'[。；;！?？\r\n]',chunk)
        if not first or first.end()>150:
            return None
        rows.append((label,[(pos,pos+first.end())]))
        pos = begin + marker.end()
    if not 3<=len(rows)<=20 or len({r[0] for r in rows})!=len(rows):
        return None
    # The remainder must have visibly switched sections. Never call an
    # incomplete prefix a complete list because the citation number changed.
    remainder = body[pos:pos+90]
    if remainder.strip() and (entry_heading(remainder) or not re.match(r'[\u3400-\u9fff]{2,8}\s',remainder)):
        return None
    return direct(note, rows)


def prepare(question, notes, scope, ocr):
    q = query_text(question)
    if len(q)>110 or UNSUPPORTED.search(q):
        return None
    if not (COUNT_QUERY.search(q) or OUTLINE_QUERY.search(q) or COLLECTION.fullmatch(q) or RANK.search(q)):
        return None
    note = selected_note(notes,scope,ocr)
    if note:
        return schedule(note,q) or headings(note,q) or catalogue(note,q) or ranked_article(note,q)
    return None


def ranking_subject(q):
    if re.search(r'品牌|商号|店名|企业名称|第.{1,4}(?:名|位)', q):
        return ''
    match = re.fullmatch(r'(?:请|想了解|查一下|看看|有哪些)?(.{2,40}?)(?:的)?(?:排行榜|榜单|排名榜)'
                         r'(?:里|中|上)?(?:都)?(?:提到|列出|介绍|包含|列|有)?(?:了|的)?'
                         r'(?:哪些(?:具体)?(?:项目|条目|类别|内容|品类)?)?',q)
    if not match:
        return ''
    return re.sub(r'(?<=\d)年|的|\s','',match[1])


EXAMPLES = re.compile(r'(?:[“「『][^”」』。]{1,15}[”」』][、,， ]*){2,}等(?P<group>[\u3400-\u9fff]{2,12}?)(?=在|的|正|是|可)')
DIRECTION = re.compile(r'以[\u3400-\u9fff]{2,10}(?:[、和与][\u3400-\u9fff]{2,10})+?为'
                       r'(?:经营方向|主营业务|服务方向|主要产品)的[\u3400-\u9fff]{2,12}?(?=越来越|[，,。；;])')
SUPPLEMENT = re.compile(r'(?:若配以|若搭配|可搭配|可以搭配|可配套|如配合)[^。！？!?\n]{4,110}[。！？!?]')
ORDINAL = re.compile(r'(?:第[\d一二三四五六七八九十]+(?:名|位)|排名\s*[:：]?\s*\d|'
                     r'(?m:^\s*\d+[、.]\s*\D)|(?:排行(?:榜)?|榜单)\s*\d+\s*[:：])')
CONTINUATION = re.compile(r'^(?:(?:入行门槛|设备成本|处理费用|投资预算|操作费用|办理地点)[:：]|'
                          r'在[^。！？!?]{4,55}等(?:摆摊|设点|集中)?(?:经营|办理|操作)[，,])')
INTRODUCES_ITEM = re.compile(r'(?:是|为|具备|主要|用于|适用|特点|常见|包含|的|设备|质地|颜色|可用|可闻|提供)')


def shares_subject(first_sentence, continuation):
    """Check that a logistics-only follow-up mentions the preceding subject."""
    runs = re.findall(r'[\u3400-\u9fffA-Za-z]{3,}', first_sentence)
    return any(run[i:i+3] in continuation for run in runs for i in range(len(run)-2))


def ranked_passages(body, begin, end):
    """Each original paragraph must have an identifiable topic or continuation."""
    if ORDINAL.search(body[begin:end]):
        return None
    content = body[begin:end]
    # Notes normally have real paragraph breaks. A flattened, single-line
    # article is supported only when every separated paragraph passes below.
    pattern = r'(?m)^[ \t]*(\S[^\r\n]*?)[ \t]*\r?$' if len(content.strip().splitlines())>1 else r'(\S+)'
    blocks = list(re.finditer(pattern,content))
    if not 3 <= len(blocks) <= 16 or sum(len(m[1]) for m in blocks)>3200:
        return None
    result = []
    previous_theme = ''
    for block in blocks:
        raw = block[1]
        first = re.match(r'[^。！？!?\r\n]{8,180}[。！？!?]',raw)
        if not first or len(raw)>800:
            return None
        if CONTINUATION.match(raw):
            if not previous_theme or not shares_subject(previous_theme,raw):
                return None
            continue
        if not INTRODUCES_ITEM.search(first[0]):
            return None
        origin = begin + block.start(1)
        ranges = [(origin,origin+first.end())]
        examples = EXAMPLES.search(first[0])
        purpose = DIRECTION.search(raw)
        # Source grammar distinguishes a class from examples, and core
        # activities from optional add-ons. Otherwise keep the topic sentence.
        if purpose:
            label = purpose[0]
            ranges = [(origin+purpose.start(),origin+purpose.end())]
        elif examples:
            label = examples['group']
        else:
            label = first[0]
        for extra in SUPPLEMENT.finditer(raw, first.end()):
            label += ' 原文另提到搭配：'+extra[0]
            ranges.append((origin+extra.start(),origin+extra.end()))
        previous_theme = first[0]
        result.append((label,ranges))
    return result if len(result)>=3 else None


def normalized_subject(text):
    return re.sub(r'(?<=\d)年|的|\s','',text)


def ranked_article(note, q):
    subject = ranking_subject(q)
    if not subject:
        return None
    body = note['content']
    heads = list(ARTICLE.finditer(body))
    candidates = []
    for i, head in enumerate(heads):
        end = heads[i+1].start() if i+1<len(heads) else len(body)
        if subject not in normalized_subject(head['title']):
            continue
        stop = NEXT.search(body,head.end(),end)
        end = stop.start() if stop else end
        intro = [m for m in INTRO.finditer(body,head.end(),end) if subject in normalized_subject(m[0])]
        if len(intro)!=1:
            continue
        passages = ranked_passages(body,intro[0].end(),end)
        if passages:
            label = '《'+head['title']+'》介绍了以下项目，所引正文没有逐项标明名次。'
            candidates.append([(label,[head.span('title'),intro[0].span()]),*passages])
        elif body[intro[0].end():end].strip():
            # Another plausible but unparsed list could disagree.
            return None
    return direct(note,candidates[0]) if len(candidates)==1 else None
