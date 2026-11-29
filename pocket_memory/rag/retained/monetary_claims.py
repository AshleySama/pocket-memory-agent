# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Project amounts from intact, attributed statements in a selected note.

An amount belongs to a particular speaker, accounting basis, and measure.
The mere occurrence of a currency value, even in a cited paragraph, is not
enough. Unconsumed questions remain with the normal evidence pipeline.
"""
from dataclasses import dataclass
import re

from .citation_guard import apply_guard
from .enumerated_list import original_span, source_record
from .source_scope import TITLE


REQUEST = r'诉讼请求|起诉请求|诉请|索赔|索要|请求|主张|申报|申请|报批|要求'
APPROVAL = r'核准|核定|审定|认定|批复|批准|审批通过|获批'
PAYMENT = r'实际支付|实付|已支付|已付|实际拨付|实拨|已拨付'
STAGES = {'请求': REQUEST, '核定': APPROVAL, '实付': PAYMENT}
MONEY = re.compile(r'(?<![\d.,，])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[ \t]*(?:亿|万)?元')
SENTENCE = re.compile(r'[^。！？!?；;\r\n]+[。！？!?；;]?')
ROLES = re.compile(r'被上诉人|上诉人|反诉原告|反诉被告|原告|被告|申请人|申报人')
UNSAFE = re.compile(r'未(?:曾|予|向|获|经|予以)?(?:申报|申请|主张|提出|批准|认定|核定|支付)|'
                    r'不(?:再|予|得|超过|少于|低于|高于|满)|至多|至少|上限|下限|不少于|最高|最低|'
                    r'若|假如|如有|如果|可能|预计|估算|大约|约为|拟申请|拟申报|拟核定|或为|暂估|暂定|据称|辩称|转述')
AMENDED = re.compile(r'(?:变更|更正|修订|撤回|撤销|追加|增加|减少|调减|调增|调整)(?:了|其|原|后的|后)?'
                     r'(?:诉讼请求|诉请|申请|申报|索赔|主张|请求|金额)|(?:申请|申报|请求|诉请|金额)'
                     r'.{0,4}(?:改为|更正为|调整为|变更为|调增|调减|撤回)|(?:后|其后|随后)(?:改为|变更为|调增至|调减至)\s*[\d万亿]')
TOTAL = re.compile(r'各项(?:经济)?损失|总(?:金额|数额|额|价)|总计|合计|共计|一共|总共')
QUERY_MEASURE = re.compile(r'金额|总额|数额|多少钱|多少元|赔偿|索赔|损失|报销|.费|预算')
# Only simple scalar questions may be answered directly. Unconsumed nouns must
# identify an actor in the actual attribution, not another requested field.
QUERY_WORDS = sorted(set((
    '请告诉我 请问 请说明 想知道 根据 依据 按照 这份 该份 这篇 文章 材料 资料 文书 判决书 '
    '案例 本案 这起案件 该案件 案件 这个案子 该案 中 里 回答 起诉时 诉讼中 在起诉时 提出 提交 申领 '
    '要求赔偿 损失赔偿 赔偿损失 赔偿款 赔款 赔偿 赔付 支付 给付 报销 经费 款项 损失 '
    '原本 到底 究竟 分别 实际 一共 总共 总计 合计 总的 全部 各项 总金额 总额 总数 数额 金额 '
    '总价 费用 总 总计为 共 具体 多少 钱 元 是 为 有 了 的 的是 得 到 向 在 共计 '
    '要 请 关于 他 她 和 与 分别 各自 对方 加起来 合起来 数字 人民币 判令 法院 本院 起诉 时 依法 什么 多少块钱 一下'
).split()), key=len, reverse=True)
NOISE = re.compile('|'.join(map(re.escape, QUERY_WORDS)) + r'|[\s，,：:。？！?!“”「」]+')


@dataclass(frozen=True)
class Fact:
    stage: str
    value: str
    start: int
    end: int
    owner: str


def basis(text):
    return [name for name, pattern in STAGES.items() if re.search(pattern, text)]


def query_item(question, body):
    """Match the longest requested expense label that can actually prefix a value."""
    found = set()
    tokens=[m[0] for m in re.finditer(r'[\u3400-\u9fff]{1,16}(?:费|款|预算)', question)]
    # The monetary measure can also be an arbitrary source label followed by
    # "总额/总金额", e.g. an allowance, grant or deposit.
    tokens.extend(m[1] for m in re.finditer(r'([\u3400-\u9fff]{2,16}?)(?=总金额|总额|合计)',question)
                  if not m[1].endswith(('损失','赔偿','实付','报销')))
    for token in tokens:
        token = re.split('|'.join(STAGES.values()) + r'|的|[，、：]',token)[-1]
        for i in range(max(0,len(token)-10), len(token)-1):
            label = token[i:]
            if label not in {'费用','赔偿款','赔款'} and re.search(
                    re.escape(label) + r'(?:共计|合计|总额|总金额|金额|为|是|人民币| )*' + MONEY.pattern, body):
                found.add(label)
                break
    return next(iter(found)) if len(found)==1 else ''


def parse_request(question, body):
    core = TITLE.sub('', question)
    if (not QUERY_MEASURE.search(core) or not re.search(r'多少|几元|金额[是为]什么',core)
            or re.search(r'相比|差额|多出|相差|其中|除外|之外|扣除|不含|不要|仅|为何|为什么|是否|依据是什么|最初|最新|变更|撤回|比例|百分|利率|汇率|单价|增长|[；;]',core)):
        return None
    stages = basis(core)
    label = query_item(core,body)
    if (len(stages)>2 or (len(stages)==2 and not re.search(r'分别|各自|各为',core))
            or (len(stages)<=1 and re.search(r'分别|各自',core)) or not (stages or label)):
        return None
    roles = list(dict.fromkeys(ROLES.findall(core)))
    if len(roles)>1:
        return None
    remaining = core.replace(label,' ') if label else core
    for pattern in STAGES.values():
        remaining = re.sub(pattern,' ',remaining)
    remaining = ROLES.sub(' ', remaining)
    names = [s for s in NOISE.split(remaining) if s]
    if any(len(s)<2 or len(s)>28 or s not in body for s in names) or len(names)>1:
        return None
    if not (names or roles) or (not label and not stages):
        return None
    return set(stages),label,roles[0] if roles else None,names[0] if names else None


def attributed_stage(prefix):
    # A request to have an amount approved/awarded is not itself an approval.
    prefix = re.sub(r'(请求|要求|申请)(?:法院|本院|公司)?(?:依法)?(?:予以)?(?:认定|核定|批准|判令)',r'\1',prefix)
    stages=basis(prefix)
    return stages[0] if len(stages)==1 else None


def acting_party(text, role, name):
    """Accept an actor adjoining the verb, not somebody quoted by that actor."""
    actor = re.sub(r'(?:向(?:[一二]审)?(?:法院|本院|公司|财务部)|依法|正式|已|提出|提交|起诉)+$', '', text.strip())
    actor = re.sub(r'^(?:本案中?[，,]?|[一二三四五六七八九十\d]+[、.])','',actor)
    if name:
        return name if actor in (name, (role or '')+name) else None
    return role if role and actor == role else None


def total_owner(prefix, role, body):
    """Resolve the recipient in a total line immediately following a ruling."""
    if not role:
        return None
    match = re.fullmatch(re.escape(role) + r'(?P<name>[\u3400-\u9fff]{0,16}?)(?:各项|全部)'
                         r'(?:经济)?损失(?:共计|合计|总计|总额)?(?:为|人民币|\s)*', prefix)
    if not match:
        return None
    full_name = role + match['name']
    if match['name'] and not re.search(re.escape(full_name) + r'(?:与被告|向法院|向本院|[，,（(])', body):
        return None
    return full_name


def facts(body, label, role, name, wanted):
    # An explicit link "角色 + 姓名 + 的 + 费用" can disambiguate a
    # component in long statements using only the person's name later.
    binds = list(re.finditer(re.escape(role)+r'([\u3400-\u9fff]{2,8}?)的'+re.escape(label),body)) if role and label else []
    aliases = {m[1] for m in binds}
    if len(aliases)>1 or (name and aliases and name not in aliases):
        return [], None
    alias = name or next(iter(aliases),None)
    output = []
    prev = None
    for s in SENTENCE.finditer(body):
        earlier,prev=prev,s
        line = s[0]
        if not (matches := list(MONEY.finditer(line))):
            continue
        for amount in matches:
            prefix = line[:amount.start()]
            head = prefix.rsplit('，',1)[-1]
            if label:
                if not re.search(re.escape(label)+r'(?:共计|合计|总额|总金额|金额|为|是|人民币| )*$',prefix):
                    continue
            elif not re.search(r'(?:各项(?:经济)?损失|合计|共计|总计|总额|总金额|赔偿款|申报金额|申请金额|报销金额|报销款|索赔额|申报|申请|索赔|实付|核定|批复)(?:为|是|人民币|[:：]| )*$',head):
                continue
            elif (len(matches)>1 and not TOTAL.search(head)) or re.search(r'每[项日月人]|\d+[%％]|(?:上述|其中).{0,8}(?:费|款)',head):
                continue
            # The stage and actor must govern this amount. An amount in a
            # bracketed breakdown may inherit the preceding explicit request.
            attribution = head
            stage = attributed_stage(attribution)
            start=s.start()
            preceding = earlier and len(body[earlier.end():s.start()])<=2
            if (not stage and preceding and line.startswith(('据此，','因此，'))
                    and alias and alias in prefix and alias in earlier[0]
                    and re.search(r'本院|法院|审批部门',earlier[0]) and re.search(r'予以调整|予以确认|认定|核定',earlier[0])):
                attribution=earlier[0]+' '+prefix
                stage='核定'
                start=earlier.start()
            elif (not stage and preceding and not label and role and total_owner(head, role, body)
                  and role in earlier[0]
                  and re.search(r'(?:本院|法院)(?:依法)?(?:予以|予以了)(?:保护|认定|确认|核定)[。；]?$',earlier[0])):
                stage='核定'
                start=earlier.start()
            if not stage or (wanted and stage not in wanted):
                continue
            marker=re.search(STAGES[stage],attribution)
            actor_text=attribution[:marker.start()] if marker else attribution
            owner=acting_party(actor_text,role,alias)
            if (not owner and start < s.start() and stage=='核定' and alias and binds
                    and re.search(re.escape(alias)+r'(?:自行|的|案涉)',prefix)):
                owner=alias
            if not owner and stage=='核定' and not alias and start < s.start():
                owner=total_owner(head,role,body)
            if not owner:
                continue
            if UNSAFE.search(line):
                return [],None
            output.append(Fact(stage,amount[0],start,s.end(),owner))
    return output, (binds[0] if binds and alias else None)


def prepare(question, notes, scope, ocr):
    if not QUERY_MEASURE.search(question) or not scope.explicit or scope.unresolved or scope.strict or len(scope.pairs)!=1:
        return None
    sid,fields=next(iter(scope.pairs.items()))
    if fields!={'content'} or (ocr.get(sid) or '').strip():
        return None
    note=notes[sid]
    body=note.get('content') or ''
    if not body or len(body)>80000:
        return None
    request=parse_request(question,body)
    if not request or AMENDED.search(body):
        return None
    stage,label,role,name=request
    found,identity=facts(body,label,role,name,stage)
    if not found:
        return None
    if any(len({f.owner for f in found if f.stage==key})>1 for key in {f.stage for f in found}):
        return None
    by_stage={}
    for fact in found:
        same=by_stage.setdefault(fact.stage,{})
        if fact.value not in same or fact.end-fact.start < same[fact.value].end-same[fact.value].start:
            same[fact.value]=fact
    if (any(len(values)>1 for values in by_stage.values()) or (not stage and len(by_stage)<2)
            or not stage.issubset(by_stage)):
        return None
    sources=[]; lines=[]
    for key,values in by_stage.items():
        fact=next(iter(values.values()))
        focus=original_span(body,fact.start,fact.end,note)
        spans=[focus]
        if identity and not (fact.start<=identity.start() and identity.end()<=fact.end):
            spans.append(original_span(body,*identity.span(),note))
        src=source_record(note,len(sources)+1,focus,spans)
        src.update(display_spans=spans, display_evidence='\n'.join(x['quote'] for x in spans),
                   display_evidence_count=len(spans))
        sources.append(src)
        owner=name or (identity[1] if identity else role)
        measure=label or ('损失总额' if '损失' in question else '赔偿金额' if re.search(r'赔偿|索赔',question) else '金额')
        if key=='请求':
            verb='主张' if re.search(r'诉|赔|原告|被告',question) else '申报'
            lines.append(f'{owner}{verb}的{measure}为{fact.value}。 [{src["index"]}]')
        else:
            lines.append(f'{owner}的{measure}按{key}口径为{fact.value}。 [{src["index"]}]')
    response=apply_guard(dict(answer='\n'.join(lines),sources=[],provided_sources=sources,
                              trace=dict(generation_calls=0,messages=[],rendering='original_attributed_amount')))
    return dict(mode='single_free_text',sources=sources,direct_record_response=response)
