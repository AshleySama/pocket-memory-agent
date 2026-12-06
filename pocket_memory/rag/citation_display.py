# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Presentation-only focus inside an already cited, verified original span.

Never selects model evidence, changes an answer/citation, or claims entailment.
Broad context stays on the payload. Uncertain prose has context, not a guessed
highlight; structured records and complete-range proofs remain indivisible.
"""
import difflib
import hashlib
import re
import unicodedata
from collections import Counter

from .numeric_fields import calendar_spans, conflicting_calendar_field, incompatible_amount_role
from .prose_boundaries import ranges as sentence_ranges


def normalized(text):
    return ''.join(re.findall(r'[\w\u3400-\u9fff]', text)).casefold()


# This parser is only for finding display anchors. It does not replace the
# answer/citation guard's claim parser, change citation numbers or rewrite text.
_CITATIONS = re.compile(r'(?:\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\]\s*)+')
_LIST_PREFIX = re.compile(
    r'^\s*(?:[-+*•·]\s+|(?:\d+|[一二三四五六七八九十]+)[、．]\s*|\d+\.(?!\d)\s*|[（(](?:\d+|[一二三四五六七八九十]+)[）)]\s*|[①②③④⑤⑥⑦⑧⑨⑩]\s*)'
)
_REFERENCE_LABELS = {
    '支持资料编号', '参考资料编号', '引用资料编号', '引用编号', '来源编号',
    '参考资料', '资料来源',
}
_PREFIX_ATTRIBUTION = re.compile(
    r'^(?P<lead>[^，,；;。！？!?]{0,24}?)(?:[（(]\s*)?(?:根据|依据|按照|按|参照|见|源自)'
    r'(?:参考|相关|上述|所给|表下)?(?:的)?(?:处置约定|约定|资料|规程|规则|细则|规定|台账|通知|条款|办法|记录|文件|原文|来源)?\s*[（(]?$'
)
_POST_CITE_INTRO = re.compile(
    r'^\s*[）)]?\s*(?:中|里|内)?(?:关于[^，,；;。！？!?]{1,16}的)?(?:明确|具体)?'
    r'(?:规定|条款|通告|通知|指出|载明|写明|显示|要求|说明|记载|记录|提到)\s*[：:，,]?\s*'
)
_PREFIX_LEAD_STRIP = re.compile(
    r'^\s*[）)]?\s*(?:中|里|内)?(?:关于[^，,；;。！？!?]{1,16}的)?(?:明确|具体)?(?:规定|条款|通告|通知|指出|载明|写明|显示|要求|说明|记载|记录|提到)?\s*[：:，,]?\s*'
)


def display_claims(answer):
    """Bind suffix citations to their preceding text, including after a period.

    Citation metadata and list decoration are not factual claims. A citation
    ends a local text run, so ``A[1]，B[2]`` never attributes A and B to both
    sources. Explicit prefix/mid-sentence attributions (e.g. ``依据[1]：……``,
    ``那天按[1]规定，应在指定时间前交指定点``) bind forward when unclaimed by a
    later suffix citation, and colon-headed attribution lines propagate to
    immediately following uncited bullet/blockquote lines.
    """
    claims = []
    inherited_ids = []
    for raw in str(answer).splitlines():
        line = raw.strip()
        if not line:
            continue
        is_block_child = line.startswith(('>', '-', '*', '•')) or bool(_LIST_PREFIX.match(line))
        line = line.lstrip('> ').strip()
        if line.startswith('|') and line.endswith('|'):
            continue
        label = _CITATIONS.sub('', line).strip(' \t*_`#：:。.;；，,、')
        head_label = line.split('：', 1)[0].split(':', 1)[0].strip(' \t*_`#')
        if (label in _REFERENCE_LABELS or head_label in _REFERENCE_LABELS) and _CITATIONS.search(line):
            inherited_ids = []
            continue
        offset = 0
        markers = list(_CITATIONS.finditer(line))
        if not markers:
            if inherited_ids and is_block_child:
                clean_child = _LIST_PREFIX.sub('', line).strip(' \t*_`“”‘’"「」')
                for s_a, s_b in sentence_ranges(clean_child, split_english=True):
                    seg = clean_child[s_a:s_b].strip(' \t*_`，,；;。！？!?“”‘’"「」')
                    if normalized(seg):
                        claims.append(dict(text=seg, citations=list(inherited_ids)))
            elif not is_block_child:
                inherited_ids = []
            continue
        # If this line ends with a colon and has citations (e.g. "根据资料[1]："), allow uncited child bullets/quotes below to inherit
        if line.rstrip().endswith(('：', ':')):
            inherited_ids = sorted({int(n) for m in markers for n in re.findall(r'\d+', m.group())})
        else:
            inherited_ids = []
        prev_marker_info = None
        for idx, marker in enumerate(markers):
            raw_run = line[offset:marker.start()]
            run = raw_run.strip(' \t*_`，,；;。！？!?')
            run = _LIST_PREFIX.sub('', run).strip(' \t*_`')
            ids = sorted({int(n) for n in re.findall(r'\d+', marker.group())})
            if prev_marker_info is not None:
                prev_raw_run, prev_run, prev_ids = prev_marker_info
                extra_ids = sorted(set(ids) - set(prev_ids))
                if (
                    extra_ids
                    and set(prev_ids).issubset(set(ids))
                    and not re.search(r'[。！？!?；;]', raw_run)
                    and not re.search(r'[。！？!?；;]', prev_raw_run)
                    and (
                        re.match(r'^(?:故|因此|所以|则|合计|共计|总计|由此|算得|得出)', run)
                        or re.search(r'\d+(?:\.\d+)?\s*[×*+−-]\s*\d+(?:\.\d+)?\s*[=＝]', run)
                    )
                ):
                    prev_clauses = [p.strip() for p in re.split(r'[，,]', prev_run) if normalized(p.strip())]
                    if len(prev_clauses) >= 2:
                        deferred_lead = '，'.join(prev_clauses[:-1])
                        if normalized(deferred_lead):
                            claims.append(dict(text=deferred_lead, citations=extra_ids))
            tail_parts = re.split(r'[，,；;。！？!?]', run)
            tail_attr = tail_parts[-1].strip(' \t*_`') if tail_parts else ''
            attr_m = _PREFIX_ATTRIBUTION.fullmatch(tail_attr) if tail_attr else None
            post_intro_ok = (
                tail_attr in ('', '且', '而', '并且', '以及', '另外', '同时', '但', '不过')
                and bool(_POST_CITE_INTRO.match(line[marker.end():]))
            )
            if attr_m or post_intro_ok:
                # Preserve any earlier complete clause in `run` before tail_attr if present
                prior_prefix = '，'.join(p.strip() for p in tail_parts[:-1] if normalized(p.strip()))
                lead_subj = ((attr_m.group('lead') or '') if attr_m else '').strip(' \t*_`（(')
                next_start = markers[idx + 1].start() if idx + 1 < len(markers) else len(line)
                between = line[marker.end():next_start]
                forward = ''
                advance_to = marker.end()
                if idx + 1 == len(markers):
                    sent_m = re.search(r'[。！？!?][”」）)]?', between)
                    forward = between[:sent_m.end()] if sent_m else between
                    advance_to = marker.end() + len(forward)
                else:
                    semi_parts = re.split(r'([；;。！？!?])', between, maxsplit=1)
                    if len(semi_parts) >= 2:
                        forward = semi_parts[0]
                        advance_to = marker.end() + len(semi_parts[0]) + len(semi_parts[1])
                    elif post_intro_ok:
                        forward = between
                        advance_to = marker.end()
                raw_forward = forward
                forward = _PREFIX_LEAD_STRIP.sub('', forward).strip(' \t*_`，,；;。！？!?“”‘’"「」（）()')
                combined_fwd = (lead_subj + forward).strip() if forward else ''
                if prior_prefix and normalized(prior_prefix):
                    claims.append(dict(text=prior_prefix, citations=ids))
                for q_inner in re.findall(r'“([^”]{6,80})”|「([^」]{6,80})」', raw_forward):
                    inner_txt = (q_inner[0] or q_inner[1]).strip()
                    if normalized(inner_txt):
                        claims.append(dict(text=inner_txt, citations=ids))
                if normalized(combined_fwd):
                    claims.append(dict(text=combined_fwd, citations=ids))
                offset = advance_to
                continue
            for start,end in sentence_ranges(run,split_english=True):
                text = run[start:end]
                text = text.strip(' \t*_`，,；;。！？!?')
                if normalized(text):
                    claims.append(dict(text=text, citations=ids))
            # If this is the last citation on the line and is immediately followed by an uncited
            # explanatory appositive ("，即…" / "：即…" / "，具体为…") in the same sentence, bind it to `ids` too
            if idx + 1 == len(markers):
                rem_after = line[marker.end():].strip()
                app_m = re.match(r'^[，,：:]\s*(?:即|也就是|具体为|具体是)\s*([^。！？!?\n]+)', rem_after)
                if app_m and normalized(app_m.group(1)):
                    claims.append(dict(text=app_m.group(1).strip(' \t*_`，,；;。！？!?'), citations=ids))
            prev_marker_info = (raw_run, run, ids)
            offset = marker.end()
    return claims


def _fallback_footer_claims(answer: str) -> list[str]:
    out = []
    for ln in str(answer or '').splitlines():
        s = ln.strip().lstrip('> ').strip()
        if not s or (s.startswith('|') and s.endswith('|')):
            continue
        if re.match(r'^\s*(?:支持资料编号|支持来源|参考资料编号|引用资料编号|来源编号|资料来源|参考资料)\s*[:：]', s):
            continue
        s = _LIST_PREFIX.sub('', re.sub(r'\[\s*\d+\s*\]', '', s)).strip(' \t*_`“”‘’"「」')
        for sa, sb in sentence_ranges(s, split_english=True):
            seg = s[sa:sb].strip(' \t*_`，,；;。！？!?“”‘’"「」')
            if len(seg) >= 4 and seg not in out:
                out.append(seg)
    return out


def verbatim_claims(answer):
    """Recover a citation on a physical continuation line for exact matching only."""
    lines = []
    for raw in str(answer).splitlines():
        marker = raw.strip()
        # A bare reference on its own Markdown paragraph can follow the final
        # answer paragraph. Bind only its immediately preceding nonempty line.
        if (re.fullmatch(r'\[\d+\]',marker) and len(lines)>=2 and not lines[-1].strip()
                and re.search(r'[。！？!?]\s*$',lines[-2]) and not _CITATIONS.search(lines[-2])
                and not lines[-2].lstrip().startswith('#')):
            lines.pop()
        if (_CITATIONS.fullmatch(marker) and lines and lines[-1].strip()
                and not _CITATIONS.search(lines[-1]) and not lines[-1].lstrip().startswith('#')
                and lines[-1].strip(' \t*_：:') not in _REFERENCE_LABELS):
            lines[-1] += ' ' + marker
        else:
            lines.append(raw)
    return display_claims('\n'.join(lines))


def _verbatim(text):
    text = unicodedata.normalize('NFKC',text).strip()
    # display_claims removes Markdown quote decoration. Match written prose
    # consistently while keeping numeric comparison operators significant.
    text = re.sub(r'^(?:>[ \t]+)+(?=[\u3400-\u9fffa-zA-Z])','',text)
    text = _LIST_PREFIX.sub('',text)
    text = re.sub(r'\*\*([^*\r\n]+)\*\*', r'\1', text).strip(' \t*_“”‘’"「」')
    return ''.join(text.split()).rstrip('。?！!?')


def exact_reading_ranges(claims, candidates, body):
    """Use a neighbouring copied sentence to disambiguate repeated text.

    Coordinates always come from the already verified source revision. A
    sequence cannot cross an omitted paragraph or a different source.
    """
    sentences = {(s['char_start'],s['char_end_exclusive']):s for s in candidates}
    sentences = [sentences[key] for key in sorted(sentences)]
    values = [_verbatim(s['quote']) for s in sentences]
    wanted = [_verbatim(c) for c in claims]
    matches = {}
    for pos,target in enumerate(wanted):
        if len(target)<4:
            continue
        starts = [j for j,v in enumerate(values) if v==target]
        if len(starts)==1:
            matches.setdefault(pos,set()).add(starts[0])
        if body is None or not starts:
            continue
        for length in range(2,min(4,len(wanted)-pos)+1):
            starts = [j for j in starts if j+length<=len(sentences)
                      and values[j+length-1]==wanted[pos+length-1]
                      and len(wanted[pos+length-1])>=4
                      and sentences[j+length-2]['char_end_exclusive']<=sentences[j+length-1]['char_start']
                      and re.fullmatch(r'(?:\s|<br\s*/?>|</?p>)*',
                          body[sentences[j+length-2]['char_end_exclusive']:sentences[j+length-1]['char_start']],re.I)]
            if not starts: break
            if len(starts)==1:
                for offset in range(length):
                    matches.setdefault(pos+offset,set()).add(starts[0]+offset)
    return {i:sentences[next(iter(hits))] for i,hits in matches.items() if len(hits)==1}


_SCOPE_MARK = re.compile(r'不得|不能|不予|禁止|严禁|不再|不可|无需|无须|尚未|尚无|并未|尚非|没有|并非|不是|'
                         r'仅当|仅在|仅限|只有|只限|除非|除外|否则|如果|假如|前提是|即使|但凡|'
                         r'不超过|不得超过|至少|至多|最多|低于|高于|超过|大于|小于|不含|不包括|[未不无若仅]|[<>≤≥]')
_DIGIT_TOKEN = re.compile(r'[+-]?\d+(?:[.,]\d+)*(?:%|‰)?')
_NUMBER = r'(?:\d+(?:\.\d+)?|[〇零一二两三四五六七八九十百千万亿]+)'
_LIMIT_PHRASE = re.compile(_NUMBER+r'\s*(?:到|至|[~～–—-])\s*'+_NUMBER+
                           r'|以上|以下|以内|之外|之前|之后|当天|次日|届满|截止|截至|期间|前|后')


def scope_preserved(claim, quote):
    """Prevent a copied substring from reversing a restriction outside it."""
    left, right = (unicodedata.normalize('NFKC',s) for s in (claim,quote))
    if Counter(_SCOPE_MARK.findall(left)) != Counter(_SCOPE_MARK.findall(right)):
        return False
    if Counter(_LIMIT_PHRASE.findall(left)) != Counter(_LIMIT_PHRASE.findall(right)):
        return False
    # Removing punctuation must not transform 1.0 into 10, or 10% into 10.
    return not (Counter(_DIGIT_TOKEN.findall(left))-Counter(_DIGIT_TOKEN.findall(right)))


def literal_focus(claim, quote):
    if incompatible_amount_role(claim,quote) or conflicting_calendar_field(claim,quote) or _has_rule_polarity_conflict(claim, quote):
        return False
    a, b = normalized(claim), normalized(quote)
    if not scope_preserved(claim,quote):
        return False
    if a == b and len(a)>=4:
        return True
    if len(a) < 6:
        return False
    if a in b:
        return True
    # Allow a small word-order paraphrase only with all answer characters,
    # a substantial contiguous anchor, and matching numbers/identifiers.
    # This is a reading aid, not a semantic-support validator.
    if re.search(r'没有|不是|并非|未|不|仅|除|比较|相同|不同|高于|低于', claim):
        return False
    if Counter(a) - Counter(b):
        return False
    markers = re.findall(r'[A-Za-z_][A-Za-z_\d.]*|\d+(?:\.\d+)?', claim)
    if any(marker.casefold() not in b for marker in markers):
        return False
    anchor = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match().size
    pairs = {a[i:i+2] for i in range(len(a)-1)}
    return anchor >= 6 and sum(pair in b for pair in pairs) >= len(pairs) * .5


# Display alignment is not entailment. Only admit small, distributed edits in
# otherwise closely aligned, multi-clause text. No synonym/domain dictionary,
# retrieval changes, re-citation or second model call is involved.
_OPERATORS = re.compile(
    r'除非|否则|如果|假如|只要|只有|即使|未经|无需|不得|不能|不必|不再|'
    r'尚未|尚不|没有|并非|不是|必须|应当|允许|禁止|至少|最多|超过|高于|低于|'
    r'全部|所有|仅|只|每|均|都|前|后')
_MARKERS = re.compile(r'[A-Za-z_][A-Za-z_\d.]*|\d+(?:\.\d+)?')
_HAN_QUANTITY = re.compile(r'[零〇一二三四五六七八九十百千万亿两]+(?:元|万|亿|年|月|日|天|小时|分钟|次|项|个|人|%|％)')
_HEADING = re.compile(r'^([^，,；;。！？!?\n：:]{1,16})[：:]')
_ASSIGNMENT = re.compile(r'(?:名为|称为|叫做|是|为|由)(.+)')


def _strip_list_and_bold(text: str) -> str:
    t = _LIST_PREFIX.sub('', str(text or '').strip())
    return re.sub(r'\*\*([^*\r\n]+)\*\*', r'\1', t).strip()


def _clause_text(text):
    # A physical heading is decoration, not part of a sentence's subject.
    # Return original quote/coordinates unchanged; this is matching text only.
    text = _HEADING.sub('', _strip_list_and_bold(text))
    return [normalized(x) for x in re.split(r'[，,；;]', text) if normalized(x)]


def _same_markers(a, b):
    if Counter(m.casefold() for m in _MARKERS.findall(a)) != Counter(m.casefold() for m in _MARKERS.findall(b)):
        return False
    if Counter(_HAN_QUANTITY.findall(a)) != Counter(_HAN_QUANTITY.findall(b)):
        return False
    # Keep the immediate numeric field as well as the digits: principal is not
    # interest merely because both contain the same number. Conservative by
    # design; changed numeric wording remains context-only.
    for left, right in zip(re.finditer(r'\d+(?:\.\d+)?', a), re.finditer(r'\d+(?:\.\d+)?', b)):
        if a[max(0,left.start()-6):left.start()] != b[max(0,right.start()-6):right.start()]:
            return False
        if a[left.end():left.end()+2] != b[right.end():right.end()+2]:
            return False
    return True


def aligned_focus(claim, quote):
    """Conservative reading-location fallback for lightly rewritten prose.

    Every clause must align to the same original sentence in order. Stable
    leading anchors protect subjects; operators and numeric roles must agree.
    Polarity is checked per clause, including Chinese difficulty expressions.
    This is deliberately not a general paraphrase or semantic-support judge.
    """
    if (incompatible_amount_role(claim,quote) or conflicting_calendar_field(claim,quote)
            or _has_rule_polarity_conflict(claim, quote)
            or not scope_preserved(claim,quote)):
        return False
    label_a = _HEADING.match(_strip_list_and_bold(claim))
    label_b = _HEADING.match(_strip_list_and_bold(quote))
    if label_a and (not label_b or normalized(label_a[1]) != normalized(label_b[1])):
        return False  # an explicit answer subject is not disposable decoration
    a, b = _clause_text(claim), _clause_text(quote)
    if not (2 <= len(a) == len(b) <= 6) or sum(map(len,a)) < 24:
        return False
    edits, total_common = 0, 0
    for i, (left, right) in enumerate(zip(a,b)):
        if min(len(left),len(right)) < 8 or not _same_markers(left,right):
            return False
        if _OPERATORS.findall(left) != _OPERATORS.findall(right):
            return False
        # Assignment tails carry names/field values. Do not infer that a
        # substituted value is synonymous because surrounding prose matches.
        value_a, value_b = _ASSIGNMENT.search(left), _ASSIGNMENT.search(right)
        if (bool(value_a) != bool(value_b)
                or (value_a and value_a.group() != value_b.group())):
            return False
        matcher = difflib.SequenceMatcher(None,left,right,autojunk=False)
        blocks = [x for x in matcher.get_matching_blocks() if x.size]
        neg_a, neg_b = list(re.finditer(r'不|未|无|难',left)), list(re.finditer(r'不|未|无|难',right))
        if len(neg_a) != len(neg_b):
            return False
        # A polarity word may be rephrased beside a short verb, but must not
        # move across an unchanged predicate/object anchor to negate something
        # else in the same clause.
        for na,nb in zip(neg_a,neg_b):
            prior_a=[k for k,x in enumerate(blocks) if x.size>=3 and x.a+x.size<=na.start()]
            prior_b=[k for k,x in enumerate(blocks) if x.size>=3 and x.b+x.size<=nb.start()]
            if prior_a != prior_b:
                return False
        # The first clause carries the primary subject. Later clauses still
        # require an unchanged leading anchor; a shared tail is insufficient.
        head_size = 6 if i==0 else (1 if left[0] in '会但却而并也' else 2)
        if not blocks or blocks[0].a != 0 or blocks[0].b != 0 or blocks[0].size < head_size:
            return False
        if max(x.size for x in blocks) < 4:
            return False
        common = sum(x.size for x in blocks)
        # A short predicate clause may contain several small connective edits;
        # require local anchors AND strong coverage of the entire statement.
        if common/max(len(left),len(right)) < .55:
            return False
        total_common += common
        for tag,a0,a1,b0,b1 in matcher.get_opcodes():
            if tag=='equal': continue
            if max(a1-a0,b1-b0) > 3:
                return False
            edits += 1
    # One tiny replacement can be a new person/role. This fallback targets
    # distributed prose rewrites, not isolated fact substitutions.
    return (edits >= 2 and total_common/sum(map(len,a)) >= .75
            and total_common/sum(map(len,b)) >= .70)


def focused_matches(claim, candidates, *, question='', full_answer=''):
    matches = {(s.get('source_id'),s.get('field'),s['char_start'],s['char_end_exclusive']):s
               for s in candidates if literal_focus(claim,s['quote'])}
    if matches:
        return (list(matches.values()), 'literal') if len(matches)==1 else ([], 'unresolved')
    # A leading deontic verb can differ while its complete predicate is
    # copied verbatim. This only highlights within the already cited block,
    # preserving the whole original sentence and its expressed scope.
    duty = re.fullmatch(r'(?:需要|必须|须)([^，,；;。！？!?]{8,})', claim.strip())
    if duty:
        ending = re.compile(r'(?:^|[，,])\s*(?:需要|必须|须)' + re.escape(duty[1]) + r'[。！]?\s*$')
        hits = {(s.get('source_id'), s.get('field'), s['char_start'], s['char_end_exclusive']): s
                for s in candidates if ending.search(s['quote'])
                and not re.search(r'除非|是否|不必|未必|如果|假如|据称|认为', s['quote'])}
        if len(hits) == 1:
            return list(hits.values()), 'aligned'
    # Equivalent registry members may repeat the same physical span. Dedup by
    # identity before ambiguity detection, never by quote across locations.
    hits = {(s.get('source_id'),s.get('field'),s['char_start'],s['char_end_exclusive']):s
            for s in candidates if aligned_focus(claim,s['quote'])}
    if len(hits)==1:
        return list(hits.values()), 'aligned'
    # If claim contains an adversative pivot ("虽/根据…，但/而<实际结论>"), evaluate the governing conclusion first
    adv_parts = re.split(r'[，,；;]\s*(?:但|而|不过|然而)', claim)
    if len(adv_parts) >= 2 and len(normalized(adv_parts[-1])) >= 6:
        adv_tail = adv_parts[-1].strip()
        adv_matches, adv_method = focused_matches(adv_tail, candidates, question=question, full_answer=full_answer)
        if adv_matches:
            return adv_matches, adv_method
    # Verbatim semicolon/colon branch in either direction (claim inside branch OR branch inside claim sub-clause)
    if len(normalized(claim)) >= 6 and not re.search(r'除非|否则|如果|假如', claim):
        from .ledger_semantics import normalize_numerals_in_text
        claim_norm = normalize_numerals_in_text(claim)
        claim_parts = [
            cp.strip() for cp in re.split(r'[，,；;。]', claim_norm)
            if len(normalized(cp)) >= 6
            and not (_TEMPORAL_PREAMBLE_END_RE.search(cp.strip()) and not re.search(r'\d', cp))
        ]
        branch_hits = {}
        for s in candidates:
            if (
                re.search(r'除非|否则', s['quote'])
                or incompatible_amount_role(claim, s['quote'])
                or conflicting_calendar_field(claim, s['quote'])
                or _has_rule_polarity_conflict(claim, s['quote'])
            ):
                continue
            q_norm = normalize_numerals_in_text(s['quote'])
            raw_branches = [br.strip() for br in re.split(r'[；;：:]', q_norm) if len(normalized(br)) >= 6]
            expanded_branches = list(raw_branches)
            for br in raw_branches:
                pos_head = re.split(r'[，,]不能用', br, maxsplit=1)[0].strip()
                if len(normalized(pos_head)) >= 7 and pos_head not in expanded_branches:
                    expanded_branches.append(pos_head)
            if any(
                literal_focus(claim_norm, br)
                or (len(normalized(br)) >= 7 and literal_focus(br, claim_norm))
                or any(
                    literal_focus(cp, br) or (len(normalized(br)) >= 7 and literal_focus(br, cp))
                    for cp in claim_parts
                )
                for br in expanded_branches
            ):
                branch_hits[(s.get('source_id'), s.get('field'), s['char_start'], s['char_end_exclusive'])] = s
        if len(branch_hits) == 1:
            return list(branch_hits.values()), 'literal'
    # Threshold + disposal action clause match inside short rule notes
    if 1 <= len(candidates) <= 12:
        from .ledger_semantics import normalize_numerals_in_text
        c_num = normalize_numerals_in_text(claim)
        c_plain = normalized(c_num)
        thresh_hits = {}
        for s in candidates:
            if re.search(r'除非|否则', s['quote']):
                continue
            q_num = normalize_numerals_in_text(s['quote'])
            for th_m in re.finditer(r'(达到|超过|不足|恰好|少于|低于|以内|等于或小于|小于或等于)[^，,；;。0-9]{0,6}(\d+(?:\.\d+)?)', q_num):
                comp_kw, th_val = th_m.groups()
                if comp_kw == '达到' and re.search(rf'(?:未|不|没)达到[^，,；;。0-9]{{0,4}}{re.escape(th_val)}|不足[^，,；;。0-9]{{0,4}}{re.escape(th_val)}', c_num):
                    continue
                head_q = normalized(q_num[:th_m.start()])
                tail_q = normalized(q_num[th_m.end():])
                if len(tail_q) < 2:
                    continue
                longest = difflib.SequenceMatcher(None, tail_q, c_plain, autojunk=False).find_longest_match()
                matched_phr = tail_q[longest.a:longest.a + longest.size]
                not_negated = not (longest.size >= 2 and re.search(rf'(?:不|未|勿|无需|不用|不需|免){re.escape(matched_phr[:min(3, longest.size)])}', c_plain))
                comp_in_claim = (
                    comp_kw in c_num
                    or (comp_kw == '达到' and bool(re.search(rf'达\s*{re.escape(th_val)}', c_num)))
                    or (comp_kw in ('等于或小于', '小于或等于') and ('等于' in c_num or '未超过' in c_num))
                )
                head_common = difflib.SequenceMatcher(None, head_q, c_plain, autojunk=False).find_longest_match().size if head_q else 0
                if (
                    (th_val in c_num and comp_in_claim and longest.size >= 2 and not_negated)
                    or (head_common >= 3 and th_val in c_num and longest.size >= 2 and not_negated)
                    or (longest.size >= 4 and not_negated)
                ):
                    thresh_hits[(s.get('source_id'), s.get('field'), s['char_start'], s['char_end_exclusive'])] = s
                    break
        if len(thresh_hits) == 1:
            return list(thresh_hits.values()), 'aligned'
    # Elliptical subject + time/destination rule match
    times_in_claim = re.findall(r'\d{1,2}:\d{2}', claim)
    places_in_claim = [
        m.group(1) for m in re.finditer(
            r'(?:交接到|交至|交到|送交|送至|送到|还至|放到|放在|改去|改在|一直交到|去|交|送|放|搁|在|至|到)\s*([\u4e00-\u9fff]{1,5}(?:柜|台|架|窗|室|匣|库|间|厅|站|处|房|区))',
            claim,
        )
    ]
    if places_in_claim and not re.search(r'^(?:未改|没有改|不适用|不能去|不去|并非|不是)', claim.strip()):
        ctx_text = (question or '') + '\n' + (full_answer or '') + '\n' + claim
        td_hits = {}
        for s in candidates:
            sq = s['quote']
            if '废止' in sq and '废止' not in claim:
                continue
            if times_in_claim and not all(tm in sq for tm in times_in_claim):
                continue
            if not all(pl in sq for pl in places_in_claim):
                continue
            if any(re.search(rf'(?:未改去|不能去|不去|不适用[^\n，,。]{{0,8}}){re.escape(pl)}', claim) for pl in places_in_claim):
                continue
            subj_m = re.search(r'(?:起[，,\s]*)?([\u4e00-\u9fffA-Za-z0-9]{2,14}?)(?:应在|须在|最晚|最迟|每日|每天|于|改在|改为|一直)', sq)
            if subj_m:
                subj_tok = subj_m.group(1)
                if subj_tok not in ctx_text:
                    continue
            td_hits[(s.get('source_id'), s.get('field'), s['char_start'], s['char_end_exclusive'])] = s
        if len(td_hits) == 1:
            return list(td_hits.values()), 'aligned'
    # Cutover effective-date reference ("早于新规生效日" or "处于新通告生效日前")
    eff_hits = {}
    for eff_m in re.finditer(r'((?:\d{4}年)?\d{1,2}月\d{1,2}日)', claim):
        dt_tok = eff_m.group(1)
        for s in candidates:
            if re.search(rf'(?:自\s*)?(?:\d{{4}}年)?{re.escape(dt_tok)}[^\n。]*(?:起|生效|施行)', s['quote']):
                eff_hits[(s.get('source_id'), s.get('field'), s['char_start'], s['char_end_exclusive'])] = s
    if not eff_hits and re.search(r'生效|新通告|新通知|新规定|尚未执行|未生效|签发', claim):
        for s in candidates:
            if re.search(r'(?:自\s*)?(?:\d{4}年)?\d{1,2}月\d{1,2}日[^\n。]*(?:起|生效|施行)', s['quote']):
                eff_hits[(s.get('source_id'), s.get('field'), s['char_start'], s['char_end_exclusive'])] = s
    if len(eff_hits) == 1:
        return list(eff_hits.values()), 'literal'
    # Unique quoted label / seal / statutory phrase match
    q_labels = [m[0] or m[1] for m in re.findall(r'“([^”\r\n]{2,14})”|「([^」\r\n]{2,14})」', claim)]
    if q_labels and not re.search(r'不是|并非|不印', claim):
        lbl_hits = {}
        ctx_norm = normalized((question or '') + ' ' + claim)
        for qv in q_labels:
            cand_for_qv = [
                s for s in candidates
                if (f'“{qv}”' in s['quote'] or f'「{qv}」' in s['quote'] or (len(qv) >= 4 and qv in s['quote']))
            ]
            if len(cand_for_qv) == 1:
                s0 = cand_for_qv[0]
                s0_outside = normalized(s0['quote'].replace(qv, ' '))
                ctx_outside = ctx_norm.replace(normalized(qv), '')
                if any(ctx_outside[k:k + 2] in s0_outside for k in range(max(0, len(ctx_outside) - 1))):
                    lbl_hits[(s0.get('source_id'), s0.get('field'), s0['char_start'], s0['char_end_exclusive'])] = s0
        if len(lbl_hits) == 1:
            return list(lbl_hits.values()), 'literal'
    # Strict source-grounded missing-workload or exact unit-rate sentence match (never widens fuzzy matching to peers)
    miss_matched = _match_missing_workload_sentence(question or '', claim, candidates)
    if miss_matched:
        return miss_matched, 'aligned'
    rate_matched = _match_unit_rate_sentence(claim, candidates)
    if rate_matched:
        return rate_matched, 'aligned'
    rec_matched = _match_recorded_workload_sentence(question or '', claim, candidates)
    if rec_matched:
        return rec_matched, 'aligned'
    list_matched = _match_list_item_candidates(claim, candidates)
    if list_matched:
        return list_matched, 'aligned'
    exc_matched = _match_conditional_exception_branch(claim, candidates)
    if exc_matched:
        return exc_matched, 'aligned'
    clk_matched = _match_clock_rule_clause(claim, candidates)
    if clk_matched:
        return clk_matched, 'aligned'
    return [], 'unresolved'


def _match_clock_rule_clause(claim: str, candidates: list[dict]) -> list[dict]:
    """Match a paraphrased clock-time rule/deadline claim uniquely to its active source clause."""
    c_clean = _strip_list_and_bold(claim)
    c_times = re.findall(r'\d{1,2}:\d{2}', c_clean)
    if not c_times:
        return []
    c_norm = normalized(c_clean)
    if len(c_norm) < 10:
        return []
    c_bgs = {c_norm[i:i + 2] for i in range(max(0, len(c_norm) - 1))}
    scored = []
    for s in candidates or ():
        sq_clean = _strip_list_and_bold(s.get('quote', ''))
        if not sq_clean or sq_clean.lstrip().startswith('#'):
            continue
        if ('废止' in sq_clean or '已取消' in sq_clean) and not ('废止' in c_clean or '已取消' in c_clean):
            continue
        if not all(tm in sq_clean for tm in c_times):
            continue
        if incompatible_amount_role(c_clean, sq_clean) or conflicting_calendar_field(c_clean, sq_clean) or _has_rule_polarity_conflict(c_clean, sq_clean):
            continue
        _neg_pol = re.compile(r'没有|不是|并非|未|不|严禁|禁止|免予|无需|不用|除外|除非|否则')
        if bool(_neg_pol.search(c_clean)) != bool(_neg_pol.search(sq_clean)):
            continue
        sq_norm = normalized(sq_clean)
        sq_bgs = {sq_norm[i:i + 2] for i in range(max(0, len(sq_norm) - 1))}
        ov = len(c_bgs & sq_bgs)
        if ov >= max(6, int(len(c_bgs) * 0.45)):
            scored.append((ov, s))
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    if len(scored) == 1 or scored[0][0] >= scored[1][0] + 3:
        return [scored[0][1]]
    return []


def _match_conditional_exception_branch(claim: str, candidates: list[dict]) -> list[dict]:
    """Match a conditional/exception deadline claim cleanly against semicolon-separated rule clauses."""
    c_clean = _strip_list_and_bold(claim)
    if not c_clean or not re.search(r'若|如遇|恰逢|顺延|例外|如果|假如', c_clean):
        return []
    c_norm = normalized(c_clean)
    if len(c_norm) < 10:
        return []
    c_times = re.findall(r'\d{1,2}:\d{2}', c_clean)
    c_nums = re.findall(r'\d+(?:\.\d+)?', c_clean)
    c_bgs = {c_norm[i:i + 2] for i in range(max(0, len(c_norm) - 1))}
    scored = []
    for s in candidates or ():
        sq_clean = _strip_list_and_bold(s.get('quote', ''))
        if not sq_clean or sq_clean.lstrip().startswith('#'):
            continue
        branches = [br.strip() for br in re.split(r'[；;]', sq_clean) if len(normalized(br)) >= 10]
        for br in branches:
            if not re.search(r'若|如遇|恰逢|顺延|例外|如果|假如', br):
                continue
            if incompatible_amount_role(c_clean, br) or conflicting_calendar_field(c_clean, br):
                continue
            if c_times and not all(tm in br for tm in c_times):
                continue
            if c_nums and not all(nm in br for nm in c_nums):
                continue
            br_norm = normalized(br)
            br_bgs = {br_norm[i:i + 2] for i in range(max(0, len(br_norm) - 1))}
            ov = len(c_bgs & br_bgs)
            if ov >= max(6, int(len(c_bgs) * 0.50)):
                scored.append((ov, s))
                break
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    if len(scored) == 1 or scored[0][0] >= scored[1][0] + 3:
        return [scored[0][1]]
    return []


_CANON_PRED_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ('DEDUCT', ('扣除', '核减', '扣减', '减去', '减除', '剔除', '刨去', '刨掉')),
    ('INCLUDE', ('计入', '算入', '纳入', '列入', '并入', '计进', '算进')),
    ('OPEN', ('开启', '打开', '接通', '通电', '开机', '开灯', '开阀', '解锁', '解封', '开箱', '开柜')),
    ('CLOSE', ('关闭', '关掉', '关上', '切断', '断电', '关机', '关灯', '关阀', '上锁', '锁闭', '锁入', '锁进', '封存', '闭合', '合上')),
    ('ENABLE', ('启用', '启动', '投用', '恢复使用')),
    ('DISABLE', ('停用', '禁用', '封停', '停机', '停止使用')),
    ('WEAR', ('佩戴', '佩带', '戴好', '穿戴')),
    ('CARRY_OUT', ('带出', '携出', '外带', '借出', '移出', '寄出', '发出', '发送', '外发', '排入', '倾倒', '传出', '外传', '外借', '转出', '调出', '迁出', '取出', '拿出')),
    ('REVIEW', ('复核', '核验', '签认', '审批', '报批', '备案', '登记')),
    ('SETTLE', ('结算', '结清', '核发', '发放', '报销', '计发', '支付')),
    ('USE', ('采用', '使用', '选用')),
)
_ANTONYM_CANON_PAIRS: tuple[tuple[str, str], ...] = (
    ('CANON:OPEN', 'CANON:CLOSE'),
    ('CANON:ENABLE', 'CANON:DISABLE'),
    ('CANON:DEDUCT', 'CANON:INCLUDE'),
)
_PRED_TO_CANON: dict[str, str] = {
    w: tag for tag, words in _CANON_PRED_GROUPS for w in words
}
_SINGLE_OPEN_RE = re.compile(
    r'(?<![不未勿禁分开离公展召])开(?=[\u4e00-\u9fffA-Za-z0-9]{0,8}?(?:开关|电源|电闸|总闸|阀门|气阀|水阀|柜门|仓门|房门|照明|灯|锁))'
)
_SINGLE_CLOSE_RE = re.compile(
    r'(?<![不未勿禁相有无关机闭掉上开])关(?=[\u4e00-\u9fffA-Za-z0-9]{0,8}?(?:开关|电源|电闸|总闸|阀门|气阀|水阀|柜门|仓门|房门|照明|灯|锁))'
)
_LEXICAL_NON_NEG_RE = re.compile(
    r'(?:(?<=其中)|(?<=包含)|(?<=含)|(?<=扣除)|(?<=核减)|(?<=扣减)|(?<=减去))\s*[“"「]?免计|'
    r'免计(?=(?:新课|专项|补贴|补助|额度|项目|部分))|'
    r'计入考核(?=(?:的)?净支出)|'
    r'不可回收|不可抗力|不锈钢|不干胶|不定期|无酸|无纺|无菌|无尘|无水|无线|无纸化|无故|无关|'
    r'(?:(?<=将)|(?<=把)|(?<=对))未[\u4e00-\u9fff]{1,4}'
)
_ATTR_NEG_MOD_RE = re.compile(
    r'(?:尚未|未经|未曾|不曾|未满|未达|未按|未在|没有|未|无|非)[^，,；;。！？!?\n的]{1,14}的'
)
_RULE_NEG_OP_RE = re.compile(
    r'严禁|禁止|不得|不准|不可|切勿|严防|杜绝|无需|无须|不必|不用|不需要|不要求|'
    r'免于|免予|免收|免交|免缴|不予|可以不|可不|暂不|不计入|不算入|不纳入|不扣除|不核减|不允许|不准许|'
    r'(?<![超足低少高多大小晚迟早同等满达])(?:不|未|勿|没(?:有)?)(?![超足低少高多大小晚迟早同等满达可])'
)
_RULE_POS_OP_RE = re.compile(
    r'(?<![不未勿无免])(?:必须|应当|须|应|需要|务须|务必|一律|可以|允许|准许|获准|可(?![以回收能用靠见惜达控逆]))'
)
_DIR_ADV_LEAD_RE = re.compile(r'^\s*(?:向外|向内|对外|对内|往外|往内|往里|朝外|朝内|向上|向下)\s*')
_COVERB_LEAD_RE = re.compile(
    r'^\s*(?:从|自|由|将|把|对|向|往|在|于|按|照|用|以|经)[^，,；;。]{1,14}?(?:中|内|里|上|下|处|前|后)\s*'
)
_COVERB_BEFORE_PRED_RE = re.compile(
    r'^\s*(?:从|自|由|将|把|对|向|往|按|照)\s*[\u4e00-\u9fffA-Za-z0-9]{1,12}?'
    r'(?=(?:扣除|核减|扣减|减去|减除|剔除|计入|算入|纳入|列入|并入|开启|打开|关闭|关掉|关上|切断|断电|锁闭|锁入|'
    r'启用|启动|停用|禁用|佩戴|穿戴|带出|携出|外带|借出|移出|移入|转入|转出|放入|放进|取出|拿出|调入|调出|迁入|迁出|'
    r'存入|归入|退回|送至|交到|寄出|发出|发送|外发|复核|核验|签认|审批|报批|备案|登记|结算|结清|核发|发放|报销|支付|提交|采用|使用))'
)
_WITHIN_BOUND_POL_RE = re.compile(r'(?:未|不)超(?:过|额|限|标|出)?|以内|之内')
_EXCEED_BOUND_POL_RE = re.compile(r'(?<![未不])(?:仍|已)?超(?:过|额|限|标|出)')
_TEMPORAL_PREAMBLE_END_RE = re.compile(r'(?:时|之前|之后|以前|以后|前|后|期间|过程中|情况下|状态下)$')


_MANNER_ADV_LEAD_RE = re.compile(
    r'^\s*(?:一次性|直接|立即|先行|优先|单独|一并|全部|统一|如实|及时|自行|擅自|私自|按时|当面|双人|单人|独自|徒手|空手|正式|事先|提前|随意|任意|继续|另行|仍|再)+\s*'
)
_TRANSFER_VERB_RE = (
    r'移入|移至|移到|移出|转入|转至|转到|转出|调入|调至|调出|迁入|迁至|迁出|'
    r'放入|放进|放至|放到|存入|存进|归入|送至|送到|送入|交到|交至|退回|退至|搬至|搬入|取出|拿出|带出|携出|领出|装入|装进|排入|归还至|归还到'
)
_TRANSFER_SRC_FROM_RE = re.compile(
    rf'(?:从|自|由)\s*([\u4e00-\u9fffA-Za-z0-9]{{2,12}}?)(?={_TRANSFER_VERB_RE}|[，,；;。\s])'
)
_TRANSFER_SRC_OUT_RE = re.compile(
    r'(?:移出|转出|调出|迁出|取出|拿出|撤出|领出)\s*([\u4e00-\u9fffA-Za-z0-9]{2,12}?)(?:内|中|里)?(?:[，,；;。\s]|$)'
)
_TRANSFER_DST_IN_RE = re.compile(
    r'(?:移入|移至|移到|转入|转至|转到|调入|调至|迁入|迁至|放入|放进|放至|放到|存入|存进|归入|送至|送到|送入|交到|交至|退回|退至|搬至|搬入|装入|装进|排入|归还至|归还到)\s*([\u4e00-\u9fffA-Za-z0-9]{2,12}?)(?:内|中|里)?(?:[，,；;。\s]|$)'
)
_CONTRAST_QUAL_GROUPS: tuple[tuple[set[str], set[str]], ...] = (
    ({'普通', '一般', '常规', '标准'}, {'贵宾', '特级', '特殊', '专用', '高管', 'VIP'}),
    ({'内部', '正式', '在编'}, {'外部', '外来', '临时', '试用'}),
    ({'早班', '白班', '日间'}, {'晚班', '夜班', '夜间'}),
    ({'线上', '电子'}, {'线下', '纸质'}),
)


def _clean_endpoint_name(raw_ep: str) -> str:
    ep = re.sub(r'^(?:该|本|原|新|各|每个|所有|指定)', '', str(raw_ep or '').strip())
    ep = re.sub(r'(?:内|中|里|上|下|处)$', '', ep)
    return ep.strip()


def _extract_transfer_roles(text: str) -> tuple[set[str], set[str]]:
    t = str(text or '')
    srcs = {_clean_endpoint_name(m.group(1)) for m in _TRANSFER_SRC_FROM_RE.finditer(t)}
    srcs |= {_clean_endpoint_name(m.group(1)) for m in _TRANSFER_SRC_OUT_RE.finditer(t)}
    dsts = {_clean_endpoint_name(m.group(1)) for m in _TRANSFER_DST_IN_RE.finditer(t)}
    srcs = {x for x in srcs if len(x) >= 2}
    dsts = {x for x in dsts if len(x) >= 2}
    return srcs, dsts


def _has_transfer_direction_conflict(claim_text: str, quote_text: str) -> bool:
    c_src, c_dst = _extract_transfer_roles(claim_text)
    q_src, q_dst = _extract_transfer_roles(quote_text)
    if ((c_src - q_src) & (q_dst - c_dst)) or ((c_dst - q_dst) & (q_src - c_src)):
        return True
    if c_src and q_src and c_dst and q_dst:
        if not any(a in b or b in a for a in c_dst for b in q_dst):
            return True
        if not any(a in b or b in a for a in c_src for b in q_src):
            return True
    return False


def _has_subject_or_premise_conflict(claim_text: str, quote_text: str, candidates: list[dict] | None = None) -> bool:
    c_txt, q_txt = str(claim_text or ''), str(quote_text or '')
    if not c_txt.strip() or not q_txt.strip():
        return False
    # 1. Explicit premise state negation flip (e.g. "未登记...的批次" vs "已登记", "尚未定稿的..." vs "已定稿")
    for m_un in re.finditer(r'(?:尚未|未经|未|没有)([\u4e00-\u9fff]{2})(?=[^，,；;。]{0,10}?(?:的|时))', q_txt):
        v2 = m_un.group(1)
        if re.search(rf'(?:已|已经|完成)\s*{re.escape(v2)}', c_txt) and not re.search(rf'(?:尚未|未经|未|没有)\s*{re.escape(v2)}', c_txt):
            return True
    for m_un_c in re.finditer(r'(?:尚未|未经|未|没有)([\u4e00-\u9fff]{2})(?=[^，,；;。]{0,10}?(?:的|时))', c_txt):
        v2 = m_un_c.group(1)
        if re.search(rf'(?:已|已经|完成)\s*{re.escape(v2)}', q_txt) and not re.search(rf'(?:尚未|未经|未|没有)\s*{re.escape(v2)}', q_txt):
            return True
    # 2. Contrastive subject/condition qualifiers modifying the same head noun
    for g_a, g_b in _CONTRAST_QUAL_GROUPS:
        for qa in g_a:
            for qb in g_b:
                for m_qa in re.finditer(rf'{re.escape(qa)}([\u4e00-\u9fff]{{2,4}})', c_txt):
                    noun = m_qa.group(1)
                    if f'{qb}{noun}' in q_txt and f'{qa}{noun}' not in q_txt:
                        return True
                for m_qb in re.finditer(rf'{re.escape(qb)}([\u4e00-\u9fff]{{2,4}})', c_txt):
                    noun = m_qb.group(1)
                    if f'{qa}{noun}' in q_txt and f'{qb}{noun}' not in q_txt:
                        return True
    # 3. Sibling-rule subject discrimination inside the same source chunk
    if candidates and len(candidates) >= 2 and '，' in q_txt:
        q_pre, q_post = q_txt.split('，', 1)
        q_pre_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', q_pre))
        q_pre_bgs = {q_pre_cjk[k:k + 2] for k in range(max(0, len(q_pre_cjk) - 1))}
        q_post_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', q_post))
        c_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', c_txt))
        c_bgs = {c_cjk[k:k + 2] for k in range(max(0, len(c_cjk) - 1))}
        for sib in candidates:
            sib_q = str(sib.get('quote') or '')
            if sib_q == q_txt or '，' not in sib_q:
                continue
            s_pre, s_post = sib_q.split('，', 1)
            s_post_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', s_post))
            tail_lcs = difflib.SequenceMatcher(None, q_post_cjk, s_post_cjk, autojunk=False).find_longest_match().size
            if tail_lcs < 4:
                continue
            s_pre_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', s_pre))
            s_pre_bgs = {s_pre_cjk[k:k + 2] for k in range(max(0, len(s_pre_cjk) - 1))}
            only_q = q_pre_bgs - s_pre_bgs
            only_s = s_pre_bgs - q_pre_bgs
            if only_q and only_s and (c_bgs & only_s) and not (c_bgs & only_q):
                return True
    return False


def _missing_conditional_consequent(full_claim: str, quote_text: str) -> bool:
    """Return True when quote is '[condition...的/时]，[deontic modal + action]' and full_claim has zero overlap with the consequent."""
    q_txt = str(quote_text or '').strip()
    m_cond = re.search(
        r'(?:的|时|后|前|期间)[，,]\s*(?:须|必须|应当|应|不得|严禁|禁止|无需|无须|暂不予)([^。！？!?\n；;]{3,})[。！？!?]?$',
        q_txt,
    )
    if not m_cond:
        return False
    conseq_body = m_cond.group(1).strip()
    conseq_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', conseq_body))
    if len(conseq_cjk) < 3:
        return False
    conseq_bgs = {conseq_cjk[k:k + 2] for k in range(len(conseq_cjk) - 1)}
    claim_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', str(full_claim or '')))
    claim_bgs = {claim_cjk[k:k + 2] for k in range(max(0, len(claim_cjk) - 1))}
    if conseq_bgs & claim_bgs:
        return False
    if _shares_canonical_rule_action(full_claim, m_cond.group(0)):
        return False
    return True


def _extract_governed_verb_tokens(tail_str: str) -> set[str]:
    s = _DIR_ADV_LEAD_RE.sub('', str(tail_str or '').strip())
    s = _COVERB_LEAD_RE.sub('', s)
    s = _COVERB_BEFORE_PRED_RE.sub('', s)
    s = _MANNER_ADV_LEAD_RE.sub('', s)
    s = _DIR_ADV_LEAD_RE.sub('', s)
    m_cjk = re.match(r'([\u4e00-\u9fff]{1,6})', s)
    if not m_cjk:
        return set()
    cjk = m_cjk.group(1)
    # Skip relative-clause noun modifiers like "未使用的结余额度" ("XX的")
    if len(cjk) >= 3 and cjk[2] == '的':
        return set()
    out: set[str] = set()
    if _SINGLE_OPEN_RE.match(s):
        out.add('CANON:OPEN')
    if _SINGLE_CLOSE_RE.match(s):
        out.add('CANON:CLOSE')
    if len(cjk) >= 2:
        v2 = cjk[:2]
        out.add(v2)
        if v2 in _PRED_TO_CANON:
            out.add('CANON:' + _PRED_TO_CANON[v2])
    if cjk.startswith('戴'):
        out.add('CANON:WEAR')
    for w, tag in _PRED_TO_CANON.items():
        if len(w) >= 2 and cjk.startswith(w):
            out.add('CANON:' + tag)
    return out


def _collect_rule_polarities(text: str) -> tuple[set[str], set[str], list[str]]:
    """Return (pos_modal_verbs, neg_modal_verbs, non_neg_clauses) across clauses of text."""
    cleaned = _LEXICAL_NON_NEG_RE.sub(' ', str(text or ''))
    pos_modal: set[str] = set()
    neg_modal: set[str] = set()
    non_neg_clauses: list[str] = []
    for raw_cl in re.split(r'[，,；;。！？!?\r\n]+', cleaned):
        cl_orig = raw_cl.strip()
        if not cl_orig:
            continue
        # Separate attributive noun modifiers (e.g. "尚未定稿的评审材料", "未登记实际完成数量的批次") from main verb polarity
        cl = _ATTR_NEG_MOD_RE.sub(' ', cl_orig).strip()
        if not cl:
            continue
        m_neg = _RULE_NEG_OP_RE.search(cl)
        if m_neg:
            op_tok = m_neg.group(0)
            if op_tok.startswith(('不', '免')) and len(op_tok) >= 3:
                neg_modal |= _extract_governed_verb_tokens(op_tok[1:])
            neg_modal |= _extract_governed_verb_tokens(cl[m_neg.end():])
            continue
        if _TEMPORAL_PREAMBLE_END_RE.search(cl) and not _RULE_POS_OP_RE.search(cl):
            continue
        non_neg_clauses.append(cl)
        m_pos = _RULE_POS_OP_RE.search(cl)
        if m_pos:
            pos_modal |= _extract_governed_verb_tokens(cl[m_pos.end():])
        else:
            if _SINGLE_OPEN_RE.search(cl):
                pos_modal.add('CANON:OPEN')
            if _SINGLE_CLOSE_RE.search(cl):
                pos_modal.add('CANON:CLOSE')
            for w, tag in _PRED_TO_CANON.items():
                if w in cl and f'{w}的' not in cl:
                    pos_modal.add('CANON:' + tag)
    return pos_modal, neg_modal, non_neg_clauses


def _shares_canonical_rule_action(claim_text: str, quote_text: str) -> bool:
    c_pos, c_neg, _ = _collect_rule_polarities(claim_text)
    q_pos, q_neg, _ = _collect_rule_polarities(quote_text)
    c_canon = {t for t in (c_pos | c_neg) if t.startswith('CANON:')}
    q_canon = {t for t in (q_pos | q_neg) if t.startswith('CANON:')}
    return bool(c_canon & q_canon)


def _has_deontic_verb_conflict(claim_text: str, quote_text: str) -> bool:
    """Return True when claim and quote reverse obligation, prohibition, waiver, or antonymous action."""
    c_txt, q_txt = str(claim_text or ''), str(quote_text or '')
    if not c_txt.strip() or not q_txt.strip():
        return False
    c_pos, c_neg, c_non_neg = _collect_rule_polarities(c_txt)
    q_pos, q_neg, q_non_neg = _collect_rule_polarities(q_txt)
    if c_neg & (q_pos - q_neg):
        return True
    if c_pos & (q_neg - q_pos):
        conflict_set = c_pos & (q_neg - q_pos)
        if conflict_set <= {'计入', '算入', 'CANON:INCLUDE'} and ('CANON:DEDUCT' in c_pos):
            return False
        return True
    # Antonymous action predicates under the same polarity (e.g. 打开 vs 关闭总开关, 扣除 vs 计入)
    for a_tag, b_tag in _ANTONYM_CANON_PAIRS:
        if (a_tag in (c_pos - q_pos) and b_tag in (q_pos - c_pos)) or (b_tag in (c_pos - q_pos) and a_tag in (q_pos - c_pos)):
            if {a_tag, b_tag} == {'CANON:DEDUCT', 'CANON:INCLUDE'} and '计入考核' in (c_txt + q_txt):
                continue
            return True
        if (a_tag in (c_neg - q_neg) and b_tag in (q_neg - c_neg)) or (b_tag in (c_neg - q_neg) and a_tag in (q_neg - c_neg)):
            return True
    for v in (c_neg - q_neg):
        if not v.startswith('CANON:') and len(v) == 2:
            if any(v in cl and f'{v}的' not in cl for cl in q_non_neg):
                return True
    for v in (q_neg - c_neg):
        if not v.startswith('CANON:') and len(v) == 2:
            if v in ('计入', '算入') and 'CANON:DEDUCT' in c_pos:
                continue
            if any(v in cl and f'{v}的' not in cl for cl in c_non_neg):
                return True
    return False


def _has_rule_polarity_conflict(claim_text: str, quote_text: str, *, candidates: list[dict] | None = None) -> bool:
    """Return True when claim and rule sentence/row conflict in polarity, action direction, or applicable subject/premise."""
    c_txt, q_txt = str(claim_text or ''), str(quote_text or '')
    if not c_txt.strip() or not q_txt.strip():
        return False
    c_within = bool(_WITHIN_BOUND_POL_RE.search(c_txt)) and not bool(_EXCEED_BOUND_POL_RE.search(c_txt))
    c_exceed = bool(_EXCEED_BOUND_POL_RE.search(c_txt)) and not bool(_WITHIN_BOUND_POL_RE.search(c_txt))
    q_within = bool(_WITHIN_BOUND_POL_RE.search(q_txt)) and not bool(_EXCEED_BOUND_POL_RE.search(q_txt))
    q_exceed = bool(_EXCEED_BOUND_POL_RE.search(q_txt)) and not bool(_WITHIN_BOUND_POL_RE.search(q_txt))
    if (c_within and q_exceed) or (c_exceed and q_within):
        return True
    if _has_transfer_direction_conflict(c_txt, q_txt):
        return True
    if _has_subject_or_premise_conflict(c_txt, q_txt, candidates=candidates):
        return True
    return _has_deontic_verb_conflict(c_txt, q_txt)


def _match_cocited_rule_sentence(claim: str, candidates: list[dict]) -> list[dict]:
    """Locate the unique governing rule sentence inside a co-cited prose document when numeric operands belong to another source."""
    if not candidates or len(candidates) < 2:
        return []
    # If claim directly contradicts an applicable rule sentence in this chunk (same subject & compatible premise),
    # do not fall back to an adjacent descriptive/header sentence.
    for c_other in candidates:
        oq = str(c_other.get('quote') or '')
        if re.search(r'废止|作废|旧规|试行版', oq):
            continue
        for oq_br in [b.strip() for b in re.split(r'[；;]', oq) if b.strip()]:
            if (
                _has_deontic_verb_conflict(claim, oq_br)
                and not _has_subject_or_premise_conflict(claim, oq_br, candidates=candidates)
            ):
                return []
    _RULE_SENT_RE = re.compile(
        r'免予|免计|扣除|核减|扣减|不计入|计入|算入|标准|规定|原则|规程|细则|须|应当|必须|严禁|禁止|不得|无需|无须|允许|准许|考核|定额|补贴|报销'
    )
    c_pos_m, c_neg_m, _ = _collect_rule_polarities(claim)
    claim_has_deontic = bool(c_pos_m or c_neg_m)
    stripped = re.sub(r'[+\-−×÷*/=＝]|\d+(?:\.\d+)?\s*(?:万元|元|块|片|件|天|次|个|幅|张|套|盘)?', ' ', str(claim or ''))
    c_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', stripped))
    _STOP = {'以及', '并且', '因此', '所以', '根据', '按照', '依据', '其中', '相关', '对应', '之后', '以后', '超过', '剩余', '多少'}
    c_bgs = {c_cjk[i:i + 2] for i in range(max(0, len(c_cjk) - 1)) if c_cjk[i:i + 2] not in _STOP}
    if len(c_bgs) < 3:
        return []
    scored = []
    for s in candidates:
        sq = str(s.get('quote') or '')
        if not _RULE_SENT_RE.search(sq):
            continue
        if _has_rule_polarity_conflict(claim, sq, candidates=candidates):
            continue
        if _missing_conditional_consequent(claim, sq):
            continue
        if claim_has_deontic:
            q_pos_m, q_neg_m, _ = _collect_rule_polarities(sq)
            if not (q_pos_m or q_neg_m) and not re.search(r'(?:未|不|仍|已)?超(?:过|额|限|标|出)|标准为|每[\u4e00-\u9fff]{1,6}\d+', sq):
                continue
        q_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', sq))
        q_bgs = {q_cjk[i:i + 2] for i in range(max(0, len(q_cjk) - 1)) if q_cjk[i:i + 2] not in _STOP}
        ov = len(c_bgs & q_bgs)
        if ov >= 4 or (ov >= 3 and _shares_canonical_rule_action(claim, sq)):
            scored.append((ov + (2 if _shares_canonical_rule_action(claim, sq) else 0), s))
    if not scored:
        return []
    scored.sort(key=lambda x: -x[0])
    if len(scored) == 1 or scored[0][0] >= scored[1][0] + 2:
        return [scored[0][1]]
    return []


def _match_list_item_candidates(claim: str, candidates: list[dict]) -> list[dict]:
    """Match multi-item or heading-anchored list claims strictly to numbered/bulleted candidates."""
    list_cands = [s for s in (candidates or ()) if _LIST_PREFIX.match(str(s.get('quote', '')))]
    if len(list_cands) < 2 or not (claim or '').strip():
        return []
    clean_claim = _strip_list_and_bold(claim)
    claim_norm = normalized(clean_claim)
    if len(claim_norm) < 3:
        return []
    heading_counts: Counter = Counter()
    cand_meta = []
    for s in list_cands:
        body_q = _strip_list_and_bold(s['quote'])
        m_h = _HEADING.match(body_q)
        h_norm = normalized(m_h.group(1)) if m_h else ''
        if len(h_norm) >= 3:
            heading_counts[h_norm] += 1
        cand_meta.append((s, body_q, h_norm))

    claim_h_m = _HEADING.match(clean_claim)
    claim_h_norm = normalized(claim_h_m.group(1)) if claim_h_m else ''
    heading_hits = []
    for s, body_q, h_norm in cand_meta:
        if len(h_norm) < 3 or heading_counts[h_norm] != 1:
            continue
        if h_norm not in claim_norm:
            continue
        if incompatible_amount_role(clean_claim, body_q) or conflicting_calendar_field(clean_claim, body_q):
            continue
        pos_h = claim_norm.find(h_norm)
        pre_h = claim_norm[max(0, pos_h - 4):pos_h]
        if re.search(r'(?:不是|并非|不含|不包括|除去|除了)$', pre_h) and not re.search(r'不是|并非|不含|不包括', body_q):
            continue
        heading_hits.append((s, body_q, h_norm))

    if len(heading_hits) >= 2:
        return [s for s, _, _ in sorted(heading_hits, key=lambda item: item[0]['char_start'])]
    if len(heading_hits) == 1:
        s0, body_q0, h_norm0 = heading_hits[0]
        body_norm0 = normalized(body_q0)
        bgs_c = {claim_norm[i:i + 2] for i in range(max(0, len(claim_norm) - 1))}
        bgs_q = {body_norm0[i:i + 2] for i in range(max(0, len(body_norm0) - 1))}
        shared_bgs = len(bgs_c & bgs_q)
        if (
            claim_h_norm == h_norm0
            and scope_preserved(clean_claim, body_q0)
            and shared_bgs >= max(3, int(len(bgs_c) * 0.45))
        ):
            return [s0]

    parts = [
        p.strip()
        for p in re.split(
            r'[；;]|(?<=[\u4e00-\u9fff。，,：:])\s*(?=(?:\d+(?:\.(?!\d)|[．、])|[（(]\d+[）)]|[①②③④⑤⑥⑦⑧⑨⑩]))',
            claim,
        )
        if len(normalized(p)) >= 4
    ]
    if len(parts) >= 2:
        inline_hits = {}
        for part in parts:
            part_clean = _strip_list_and_bold(part)
            part_matches = [
                s for s, body_q, _ in cand_meta
                if literal_focus(part_clean, body_q) or aligned_focus(part_clean, body_q)
            ]
            if len(part_matches) == 1:
                sm = part_matches[0]
                inline_hits[(
                    sm.get('source_id'),
                    sm.get('document_id'),
                    sm.get('chunk_id'),
                    sm.get('field'),
                    sm['char_start'],
                    sm['char_end_exclusive'],
                )] = sm
        if len(inline_hits) >= 2:
            return sorted(inline_hits.values(), key=lambda x: x['char_start'])
    return []


_MISSING_WORKLOAD_CLAIM_RE = re.compile(
    r'未登记|没有登记|未记录|没有记录|未记载|没有记载|没记|未记|未标记|未写明|未写|未统计|未注明|'
    r'未在[^，,。；;\n]{1,10}(?:标记|登记|记录|写明|注明|记载|填写)|'
    r'无[^，,。；;\n]{0,8}(?:记录|登记)(?:显示|记载|写明|说明)?|'
    r'缺少[^，,。；;\n]{0,14}(?:数|量|天数|幅数|段数|件数|盘数|只数|次数)'
)
_MISSING_WORKLOAD_QUOTE_RE = re.compile(
    r'未登记|没有登记|未记录|没有记录|未记载|没有记载|没记|未记|尚未登记|未标记|未写明|未统计|未注明|'
    r'只标了[^。；;\n]{0,12}没记|只写了[^。；;\n]{0,12}没记'
)
_UNIT_RATE_SLASH_RE = re.compile(r'(\d+(?:\.\d+)?)\s*(万元|元|块)\s*/\s*(?:每)?(?:个)?([\u4e00-\u9fff]{1,6})')
_UNIT_RATE_PER_RE = re.compile(r'每(?:人)?(?:每)?(?:个)?([\u4e00-\u9fff]{1,6}?)\s*(\d+(?:\.\d+)?)\s*(万元|元|块)')
_MISS_STOP_WORDS = {
    '本次', '这次', '这回', '这单', '这趟', '那趟', '实际', '走访', '摸校', '复检', '复核', '工作',
    '记录', '登记', '标记', '注明', '统计', '说明', '提供', '显示', '数量', '总额', '金额', '单价',
    '费率', '补贴', '补助', '津贴', '报酬', '费用', '工钱', '无法', '不能', '暂无法', '计算', '核算',
    '确定', '结清', '缺少', '资料', '原文', '其他', '交件', '交件袋', '检定', '检定袋', '成图', '照片',
}


def _extract_explicit_unit_rates(text: str) -> list[tuple[float, str, str]]:
    from .ledger_semantics import normalize_numerals_in_text
    t = normalize_numerals_in_text(str(text or ''))
    rates: list[tuple[float, str, str]] = []
    for m in _UNIT_RATE_SLASH_RE.finditer(t):
        u_clean = re.sub(r'[的，,。；;\s].*$', '', m.group(3)).strip()
        if u_clean:
            rates.append((float(m.group(1)), '元' if m.group(2) == '块' else m.group(2), u_clean))
    for m in _UNIT_RATE_PER_RE.finditer(t):
        u_clean = re.sub(r'^(?:个|一)', '', m.group(1)).strip()
        if u_clean:
            rates.append((float(m.group(2)), '元' if m.group(3) == '块' else m.group(3), u_clean))
    return rates


def _rate_units_match(u1: str, u2: str) -> bool:
    if not u1 or not u2:
        return False
    if u1 == u2 or u1.endswith(u2) or u2.endswith(u1):
        return True
    from .ledger_semantics import units_compatible
    return units_compatible(u1, u2)


def _match_unit_rate_sentence(claim: str, candidates: list[dict]) -> list[dict]:
    claim_rates = _extract_explicit_unit_rates(claim)
    if not claim_rates or not candidates:
        return []
    hits = {}
    for c_val, c_mon, c_u in claim_rates:
        for s in candidates:
            sq = s['quote']
            if incompatible_amount_role(claim, sq) or conflicting_calendar_field(claim, sq):
                continue
            q_rates = _extract_explicit_unit_rates(sq)
            if any(
                qv == c_val and qm == c_mon and _rate_units_match(qu, c_u)
                for qv, qm, qu in q_rates
            ):
                hits[(s.get('source_id'), s.get('document_id'), s.get('chunk_id'), s.get('field'), s['char_start'], s['char_end_exclusive'])] = s
    return list(hits.values()) if len(hits) == 1 else []


def _match_missing_workload_sentence(question: str, claim: str, candidates: list[dict]) -> list[dict]:
    if not candidates or not _MISSING_WORKLOAD_CLAIM_RE.search(claim or ''):
        return []
    miss_cands = [s for s in candidates if _MISSING_WORKLOAD_QUOTE_RE.search(s['quote'])]
    if not miss_cands:
        return []
    ctx = f'{question or ""} {claim or ""}'
    ctx_norm = normalized(ctx)
    # Extract subject/entity tokens from claim/question that uniquely identify ONE candidate sentence
    unique_hits = []
    for s in miss_cands:
        sq = s['quote'].strip()
        sq_norm = normalized(sq)
        others_joined = '\n'.join(o['quote'] for o in candidates if o is not s)
        # Match 2-4 char leading person/entity prefix present in question/claim & unique to this sentence
        subj_bound = False
        matched_lead = ''
        for plen in (4, 3, 2):
            pref = sq[:plen]
            if (
                len(pref) == plen
                and re.fullmatch(r'[\u4e00-\u9fff]+', pref)
                and pref not in _MISS_STOP_WORDS
                and pref in ctx
                and pref not in others_joined
            ):
                matched_lead = pref
                subj_bound = True
                break
        if not subj_bound:
            # Reject if sentence opens with a different person/entity subject not mentioned in question/claim
            m_other_subj = re.match(
                r'^([\u4e00-\u9fff]{2,3})(?:也|已|曾|送回|交回|接了|完成|走完|负责|参与|办理|报送|提交|去|来|在|这|本|的)',
                sq,
            )
            if m_other_subj:
                o_subj = m_other_subj.group(1)
                if o_subj not in _MISS_STOP_WORDS and o_subj not in ctx and o_subj[:2] not in ctx:
                    continue
            for run_cjk in re.findall(r'[\u4e00-\u9fff]+', sq):
                if subj_bound:
                    break
                for wlen in (4, 3, 2):
                    for k_pos in range(max(0, len(run_cjk) - wlen + 1)):
                        tok = run_cjk[k_pos:k_pos + wlen]
                        if tok in _MISS_STOP_WORDS:
                            continue
                        if tok in ctx and tok not in others_joined:
                            subj_bound = True
                            break
                    if subj_bound:
                        break
        if not subj_bound and len(candidates) > 1:
            continue
        # Require at least one substantive shared content bigram with question+claim (beyond generic stop words)
        c_bgs = {
            ctx_norm[i:i + 2]
            for i in range(max(0, len(ctx_norm) - 1))
            if re.fullmatch(r'[\u4e00-\u9fff]{2}', ctx_norm[i:i + 2]) and ctx_norm[i:i + 2] not in _MISS_STOP_WORDS
        }
        if matched_lead or any(bg in sq_norm for bg in c_bgs):
            unique_hits.append(s)
    return unique_hits if len(unique_hits) == 1 else []


_WORKLOAD_QTY_RE = re.compile(
    r'(?<![每/.\d])(\d+(?:\.\d+)?)\s*(?:个)?'
    r'(街段|段|盘|套|幅|片|件|份|本|组|批|次|点位|处|页|张|册|箱|盒|袋|瓶|支|只|栋|台|辆|场|单|出差日|天|日|小时|课时|学时|根|卷)'
)


def _extract_workload_quantities(text: str) -> list[tuple[float, str]]:
    from .ledger_semantics import normalize_numerals_in_text
    t = normalize_numerals_in_text(str(text or ''))
    # Mask explicit unit-rate spans so "每1个街段16元" never masquerades as recorded workload
    t = _UNIT_RATE_SLASH_RE.sub(' ', _UNIT_RATE_PER_RE.sub(' ', t))
    out: list[tuple[float, str]] = []
    for m in _WORKLOAD_QTY_RE.finditer(t):
        u = m.group(2).strip()
        if u in ('日', '天') and re.match(r'^\s*[期号前内后起]', t[m.end():m.end() + 2]):
            continue
        out.append((float(m.group(1)), u))
    return out


def _match_recorded_workload_sentence(question: str, claim: str, candidates: list[dict]) -> list[dict]:
    """Match a recorded person/entity workload claim uniquely to its source sentence without borrowing peers."""
    if not candidates or _MISSING_WORKLOAD_CLAIM_RE.search(claim or ''):
        return []
    c_qtys = _extract_workload_quantities(claim or '')
    if not c_qtys:
        return []
    ctx = f'{question or ""} {claim or ""}'
    ctx_norm = normalized(ctx)
    unique_hits = []
    for s in candidates:
        sq = str(s.get('quote') or '').strip()
        if (
            not sq
            or _MISSING_WORKLOAD_QUOTE_RE.search(sq)
            or _extract_explicit_unit_rates(sq)
            or re.search(r'仅当|只有|只限|除非|否则|如果|假如|每组|每人|每次|每批|一律|必须|应当|严禁|禁止|不得|可领|可借', sq)
            or incompatible_amount_role(claim, sq)
            or conflicting_calendar_field(claim, sq)
            or _has_rule_polarity_conflict(claim, sq, candidates=candidates)
        ):
            continue
        q_qtys = _extract_workload_quantities(sq)
        if not any(qv == cv and _rate_units_match(qu, cu) for cv, cu in c_qtys for qv, qu in q_qtys):
            continue
        others_joined = '\n'.join(str(o.get('quote') or '') for o in candidates if o is not s)
        subj_bound = False
        for run_cjk in re.findall(r'[\u4e00-\u9fff]+', sq):
            if subj_bound:
                break
            for wlen in (4, 3, 2):
                for k_pos in range(max(0, len(run_cjk) - wlen + 1)):
                    tok = run_cjk[k_pos:k_pos + wlen]
                    if tok in _MISS_STOP_WORDS:
                        continue
                    if tok in ctx and tok not in others_joined:
                        subj_bound = True
                        break
                if subj_bound:
                    break
        if not subj_bound and len(candidates) > 1:
            continue
        sq_norm = normalized(sq)
        c_bgs = {
            ctx_norm[i:i + 2]
            for i in range(max(0, len(ctx_norm) - 1))
            if re.fullmatch(r'[\u4e00-\u9fff]{2}', ctx_norm[i:i + 2]) and ctx_norm[i:i + 2] not in _MISS_STOP_WORDS
        }
        if subj_bound or len(c_bgs & {sq_norm[i:i + 2] for i in range(max(0, len(sq_norm) - 1))}) >= 2:
            unique_hits.append(s)
    return unique_hits if len(unique_hits) == 1 else []


def literal_clause_locations(claim, candidates):
    """Locate verbatim anchors when one descriptive claim combines several sentences.

    Return only the copied characters. These partial reading locations do not
    assign paraphrased clauses or substitute one number, condition or polarity.
    """
    protected = r'不|未|无|否|仅|若|但|假如|除|禁止|\d'
    if (re.search(protected, claim) or len(claim) > 300
            or any(op not in ('前','后') for op in _OPERATORS.findall(claim))):
        return []
    anchors = []
    shorter = []
    for clause in re.split(r'[，,；;]', claim):
        clause = clause.strip()
        if len(clause) < 7:
            continue
        matches, secondary = {}, {}
        for source in candidates:
            quote = source['quote']
            # A saved style wrapper can include numbers or a terminating tag.
            # Work only inside its literal text, with the original raw offset.
            prefix = re.match(r'^(?:</?[a-zA-Z][^<>]*>)+', quote)
            offset = prefix.end() if prefix else 0
            quote = re.sub(r'(?:</?[a-zA-Z][^<>]*>)+$', '', quote[offset:])
            if len(quote) > 400 or re.search(protected, quote) or not scope_preserved(clause,quote):
                continue
            hit = difflib.SequenceMatcher(None, clause, quote, autojunk=False).find_longest_match()
            if '<' in quote or hit.size < max(5, len(clause) * .30):
                continue
            phrase = clause[hit.a:hit.a+hit.size]
            if not re.fullmatch(r'[\u3400-\u9fff]+', phrase) or quote.count(phrase) != 1:
                continue
            # Spatial/temporal direction must be copied as part of the anchor;
            # a clause with a changed sign or a lost condition is ineligible.
            operators = _OPERATORS.findall(phrase)
            if operators != _OPERATORS.findall(clause) or operators != _OPERATORS.findall(quote):
                continue
            start = source['char_start'] + offset + hit.b
            long_match = hit.size >= max(7, len(clause) * .50)
            found = matches if long_match else secondary
            found[(source['char_start'], source['char_end_exclusive'])] = dict(
                source, char_start=start, char_end_exclusive=start + hit.size, quote=phrase)
        if len(matches) == 1 and not secondary:
            anchors.append(next(iter(matches.items())))
        elif not matches and len(secondary) == 1:
            shorter.append(next(iter(secondary.values())))
    # Multiple different original sentences in reading order. A lone shared
    # slogan, repeated phrase, or overlapping match cannot authorize a focus.
    if (len({sentence for sentence, span in anchors}) < 2
            or any(a[1]['char_end_exclusive'] > b[1]['char_start'] for a, b in zip(anchors, anchors[1:]))):
        return []
    found = [s for _, s in anchors]
    for s in shorter:
        if all(s['char_end_exclusive'] <= t['char_start'] or s['char_start'] >= t['char_end_exclusive'] for t in found):
            found.append(s)
    # A neighboring short clause needs no independent match if the *entire*
    # join, punctuation included, is identical in this claim and this sentence.
    result = []
    for span in sorted(found, key=lambda s: s['char_start']):
        sentence = next(s for s in candidates if s['char_start'] <= span['char_start']
                        and s['char_end_exclusive'] >= span['char_end_exclusive'])
        quote, phrase = sentence['quote'], span['quote']
        if claim.count(phrase) == 1:
            i = claim.index(phrase) + len(phrase)
            j = span['char_end_exclusive'] - sentence['char_start']
            begin = span['char_start'] - sentence['char_start']
            while i < len(claim) and j < len(quote) and claim[i] == quote[j] and quote[j] != '<':
                i += 1
                j += 1
            phrase = quote[begin:j].rstrip(' ，,；;。！？!?')
            span = dict(span, quote=phrase, char_end_exclusive=span['char_start'] + len(phrase))
        if not result or result[-1]['char_end_exclusive'] <= span['char_start']:
            result.append(span)
    return result


def document_presentation(source, answer, store, question=''):
    """Focus saved PDF/text sentences, never use the entire chunk as a highlight.

    Coordinates are local to a persisted chunk (not PDF byte/page coordinates).
    A partial literal match is only a reading aid; all supplied context remains.
    """
    base = dict(display_evidence='', display_spans=[], display_evidence_count=0,
                display_context=source.get('evidence', ''), display_evidence_kind='context_only',
                display_document_spans=[])
    if store is None:
        return base
    try:
        chunk = store.get_document_chunk(int(source['chunk_id']))
        if chunk.document_id != source.get('source_id'):
            return base
    except (KeyError, IndexError, TypeError, ValueError):
        base['diagnostic'] = 'missing_source_record'
        return base
    # Whitespace changes are permitted for matching PDF line wraps, but every
    # returned quote/offset is taken from the persisted original, never rebuilt.
    body = chunk.text
    positions = [i for i, char in enumerate(body) if not char.isspace()]
    compact_body = ''.join(body[i] for i in positions)
    evidence = ''.join(str(source.get('evidence', '')).split())
    at = compact_body.find(evidence) if evidence else -1
    if at < 0 or compact_body.find(evidence, at + 1) >= 0:
        base['diagnostic'] = 'revision_or_window_mismatch'
        return base
    a, b = positions[at], positions[at + len(evidence) - 1] + 1
    revision = hashlib.sha256(body.encode('utf-8')).hexdigest()
    candidates = []
    # PDF visual newlines are not sentence boundaries (e.g. 多线\n程),
    # while explicit Markdown heading / list-item line starts remain distinct items.
    doc_slice = body[a:b]
    _DOC_STRUCT_BREAK = re.compile(
        r'(?m)^#{1,6}[^\n]*\n|\n(?=[ \t]*(?:\d+(?:\.(?!\d)|[．、\)）])\s*|[（(]\d+[）)]\s*|[①②③④⑤⑥⑦⑧⑨⑩]\s*|[-*•·]\s+|#{1,6}\s+))'
    )
    seg_starts = [0] + [m.end() for m in _DOC_STRUCT_BREAK.finditer(doc_slice)] + [len(doc_slice)]
    for seg_a, seg_b in zip(seg_starts, seg_starts[1:]):
        for match in re.finditer(r'[^。！？!?]+[。！？!?]?', doc_slice[seg_a:seg_b]):
            quote = match.group().strip()
            start = a + seg_a + match.start() + len(match.group()) - len(match.group().lstrip())
            if quote:
                candidates.append(dict(field='document_text', chunk_id=chunk.id,
                    document_id=chunk.document_id, char_start=start,
                    char_end_exclusive=start+len(quote), quote=quote, source_revision=revision))
    dc_all = display_claims(answer)
    claims = [c['text'] for c in dc_all if source.get('index') in c['citations']]
    multi_cite_claims = {c['text'] for c in dc_all if source.get('index') in c['citations'] and len(c['citations']) >= 2}
    exact_claims = [c['text'] for c in verbatim_claims(answer) if source.get('index') in c['citations']]
    src_idx = source.get('index')
    if not exact_claims and src_idx and re.search(rf'支持资料编号[^\n]*\[\s*{int(src_idx)}\s*\]', str(answer or '')):
        claims = _fallback_footer_claims(answer)
        exact_claims = list(claims)
    exact = exact_reading_ranges(exact_claims,candidates,body)
    focused, matched = list(exact.values()), len(exact)
    from .ledger_semantics import normalize_numerals_in_text
    for i,claim in enumerate(exact_claims):
        if i in exact:
            continue
        dates = calendar_spans(claim,candidates)
        if dates:
            focused.extend(dates)
            matched += 1
            continue
        if claim not in claims:
            continue
        # Match explicit answer clauses per candidate using subject, premise, action, and direction.
        clauses = [claim] + [c.strip() for c in re.split(r'[，,；;]|(?:因此|所以|即)(?=[，,\s]|[\u4e00-\u9fff])', claim) if len(normalized(c)) >= 5]
        for base_c in list(clauses):
            stripped_paren = re.sub(r'[（(][^）)]*[）)]', '', base_c).strip()
            if len(normalized(stripped_paren)) >= 5 and stripped_paren not in clauses:
                clauses.append(stripped_paren)
                for sub_c in re.split(r'[，,；;]', stripped_paren):
                    sub_c = sub_c.strip()
                    if len(normalized(sub_c)) >= 5 and sub_c not in clauses:
                        clauses.append(sub_c)
        for extra_eq in list(clauses):
            if '=' in extra_eq or '＝' in extra_eq or re.search(r'\d+\s*[-−+×÷]\s*\d+', extra_eq):
                lhs = re.sub(r'(?:[=＝:：为是]\s*)?[A-Za-z\u4e00-\u9fff]*\s*(?:[-−+×÷]\s*[A-Za-z\u4e00-\u9fff]+\s*)?[=＝]?\s*\d+(?:\s*[-+*/−×÷]\s*\d+)*(?:\s*[=＝]\s*\d+\S*)?$', '', extra_eq).strip()
                lhs = re.sub(r'^(?:根据|按照|依据|按)?(?:资料|原文|规程|规定)?[，,：:\s]*', '', lhs).strip()
                if len(normalized(lhs)) >= 5 and lhs not in clauses:
                    clauses.append(lhs)
        _NEG_MOD = re.compile(r'没有|不是|并非|未|不|严禁|禁止|无需|无须|免于|免予|切勿|勿')
        _PROHIBIT_SYN = re.compile(r'严禁|禁止|不得|不准|切勿')
        _WAIVE_SYN = re.compile(r'无需|无须|不必|不用|不需要|免于|免予')
        def _scope_equiv(a_txt, b_txt):
            if scope_preserved(a_txt, b_txt):
                return True
            a_s = _WAIVE_SYN.sub('无需', _PROHIBIT_SYN.sub('不得', a_txt))
            b_s = _WAIVE_SYN.sub('无需', _PROHIBIT_SYN.sub('不得', b_txt))
            return scope_preserved(a_s, b_s)
        def literal_anchor(clause, quote):
            if (
                _has_rule_polarity_conflict(claim, quote, candidates=candidates)
                or _has_rule_polarity_conflict(clause, quote, candidates=candidates)
            ):
                return False
            if clause.strip() != claim.strip():
                if _TEMPORAL_PREAMBLE_END_RE.search(clause.strip()) and not re.search(r'\d', clause):
                    return False
                if _missing_conditional_consequent(claim, quote):
                    return False
            norm_clause_num = normalize_numerals_in_text(clause)
            norm_quote_num = normalize_numerals_in_text(quote)
            if (incompatible_amount_role(clause,quote) or conflicting_calendar_field(clause,quote)):
                return False
            if not (_scope_equiv(clause, quote) or _scope_equiv(norm_clause_num, norm_quote_num)):
                # Also permit matching against one semicolon/comma branch of a compound rule sentence
                branches = [br.strip() for br in re.split(r'[；;，,]', norm_quote_num) if len(normalized(br)) >= 5]
                if not (len(branches) >= 2 and not re.search(r'除非|否则', quote)
                        and any(_scope_equiv(norm_clause_num, br) for br in branches)):
                    return False
            if literal_focus(clause, quote) or literal_focus(norm_clause_num, norm_quote_num):
                return True
            if re.search(r'比较|相同|不同|高于|低于', clause):
                return False
            if bool(_NEG_MOD.search(clause)) != bool(_NEG_MOD.search(quote)):
                q_branches = [br.strip() for br in re.split(r'[；;，,]', quote) if len(normalized(br)) >= 5]
                if not any(bool(_NEG_MOD.search(clause)) == bool(_NEG_MOD.search(br)) for br in q_branches):
                    return False
            left, right = normalized(norm_clause_num), normalized(norm_quote_num)
            markers = re.findall(r'[A-Za-z_][A-Za-z_\d.]*|\d+(?:\.\d+)?', norm_clause_num)
            def _marker_in_quote(m: str) -> bool:
                nm = normalized(m)
                if nm in right:
                    return True
                if nm == '0' and '零' in quote:
                    return True
                return False
            if any(not _marker_in_quote(m) for m in markers):
                return False
            match = difflib.SequenceMatcher(None, left, right, autojunk=False).find_longest_match()
            if match.size >= 12 and match.size >= len(left) * .5:
                return True
            if len(left) >= 4:
                c_pairs = {left[k:k+2] for k in range(len(left) - 1)}
                shared_pairs = sum(p in right for p in c_pairs)
                if markers and match.size >= 2 and shared_pairs >= max(2, len(c_pairs) * .45):
                    return True
                if ('=' in clause or '＝' in clause) and match.size >= 5 and shared_pairs >= max(5, len(c_pairs) * .5):
                    return True
                if not markers and len(left) >= 5 and match.size >= 4 and shared_pairs >= max(3, len(c_pairs) * .5):
                    return True
            return False
        hits = []
        for clause in clauses:
            matches = [s for s in candidates if literal_anchor(clause,s['quote'])]
            if len(matches)==1:
                hits.append(matches[0])
            elif not matches:
                rate_hits = _match_unit_rate_sentence(clause, candidates)
                if rate_hits:
                    hits.extend(rate_hits)
                else:
                    miss_hits = _match_missing_workload_sentence(question, clause, candidates)
                    if miss_hits:
                        hits.extend(miss_hits)
                    else:
                        rec_hits = _match_recorded_workload_sentence(question, clause, candidates)
                        if rec_hits:
                            hits.extend(rec_hits)
        if not hits:
            rate_hits = _match_unit_rate_sentence(claim, candidates)
            if rate_hits:
                hits.extend(rate_hits)
            else:
                miss_hits = _match_missing_workload_sentence(question, claim, candidates)
                if miss_hits:
                    hits.extend(miss_hits)
                else:
                    rec_hits = _match_recorded_workload_sentence(question, claim, candidates)
                    if rec_hits:
                        hits.extend(rec_hits)
                    else:
                        list_hits = _match_list_item_candidates(claim, candidates)
                    if list_hits:
                        hits.extend(list_hits)
                    elif claim in multi_cite_claims:
                        rule_hits = _match_cocited_rule_sentence(claim, candidates)
                        if rule_hits:
                            hits.extend(rule_hits)
                    elif len(candidates) == 1:
                        sole_q = candidates[0]['quote']
                        if (
                            sole_q.rstrip().endswith(('：', ':'))
                            and not re.search(r'\d', claim)
                            and not re.search(r'\d', sole_q)
                            and not incompatible_amount_role(claim, sole_q)
                            and not conflicting_calendar_field(claim, sole_q)
                            and bool(_NEG_MOD.search(claim)) == bool(_NEG_MOD.search(sole_q))
                        ):
                            c_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', claim))
                            q_cjk = ''.join(re.findall(r'[\u4e00-\u9fff]+', sole_q))
                            c_bg = {c_cjk[k:k + 2] for k in range(max(0, len(c_cjk) - 1))}
                            q_bg = {q_cjk[k:k + 2] for k in range(max(0, len(q_cjk) - 1))}
                            if len(c_bg & q_bg) >= 5:
                                hits.append(candidates[0])
        matched += bool(hits)
        focused.extend(hits)
    unique = {(s['char_start'], s['char_end_exclusive']): s for s in focused}
    spans = [unique[k] for k in sorted(unique)]
    if spans:
        base.update(display_evidence='\n'.join(s['quote'] for s in spans),
                    display_spans=spans, display_document_spans=spans,
                    display_evidence_count=len(spans),
                    display_evidence_kind='literal_sentence_focus',
                    display_partial_focus=matched < len(exact_claims))
    return base


def _verified_metric_and_cutover_candidates(question, answer, body, candidates, all_sources=None):
    """Select verified premise sentences inside `candidates` for dual-metric tables and schedule cutover notices."""
    if not body or not candidates:
        return [], False
    from .markdown_table_spans import parse_markdown_tables, _norm_plain, _strip_formula_suffix
    from .ledger_semantics import parse_column_sign_conventions
    from .retained.reading_contract import extract_cutover_notice, find_old_schedule_detailed, parse_any_month_day

    q_str = str(question or '')
    ans_str = str(answer or '')
    q_plain = _norm_plain(q_str)
    ctx_plain = _norm_plain(q_str + '\n' + ans_str)

    # 1. Schedule cutover notice exact scope provenance (prevents over-highlighting "其余对象照原章" on modified object,
    #    and ensures "只调整<subj>..." + effective date + "其余对象照原章" all light when answering for an unchanged peer!)
    cut = extract_cutover_notice(body)
    if cut is not None:
        eff_re = re.compile(
            r'(?:\d{1,2}月\d{1,2}日|[一二三四五六七八九十]+月[一二三四五六七八九十]+日)[^。；;\n]{0,14}?(?:签发|起?生效|起施行)|^(?:本(?:通告|通知)?\s*)?自\s*(?:\d{4}年)?\d{1,2}月\d{1,2}日'
        )
        peer_re = re.compile(r'^(?:其余|其他|未列明)[^。；;\n]{0,18}(?:照原章|照原约|不变|仍按原|沿用原)')
        chg_sents = set(cut.get('change_sentences') or ([cut['change_sentence']] if cut.get('change_sentence') else []))
        q_dt = parse_any_month_day(q_str)
        peer_also_asked = bool(re.search(r'其余|其他', q_str))
        if not peer_also_asked:
            for s_other in (all_sources or ()):
                for r_old in find_old_schedule_detailed(str(s_other.get('evidence') or '')):
                    if r_old['subj'] != cut['subj'] and r_old['subj'] in q_str:
                        peer_also_asked = True
                        break

        if cut['subj'] in q_str or (
            cut['subj'] in ans_str
            and not peer_also_asked
            and not re.search(r'照原章|照原约|未改|未换|未调整|没有改|没有换', ans_str)
        ):
            is_before = bool(
                q_dt
                and (not q_dt[0] or not cut['ny_s'] or int(q_dt[0]) == int(cut['ny_s']))
                and (q_dt[1], q_dt[2]) < (cut['nm'], cut['nd'])
            )
            chosen = []
            for c in candidates:
                cq = c['quote'].strip()
                if peer_re.search(cq):
                    if peer_also_asked:
                        chosen.append(c)
                    continue
                if eff_re.search(cq):
                    chosen.append(c)
                elif not is_before and (cq in chg_sents or (cut['new_tm'] in cq and cut['new_pl'] in cq)):
                    chosen.append(c)
            if chosen:
                return chosen, True
        else:
            if peer_also_asked or re.search(r'照原章|照原约|未改|未换|未调整|没有改|没有换', ans_str):
                chosen = []
                for c in candidates:
                    cq = c['quote'].strip()
                    if eff_re.search(cq) or peer_re.search(cq) or (cq in chg_sents and cut['subj'] in cq):
                        chosen.append(c)
                if chosen:
                    return chosen, True

    # 2. Baseline schedule exact single-subject row provenance
    old_sched = find_old_schedule_detailed(body)
    if len(old_sched) >= 2:
        queried_old = [r for r in old_sched if r['subj'] in q_str]
        if len(queried_old) == 1:
            target_r = queried_old[0]
            chosen_old = [
                c for c in candidates
                if target_r['subj'] in c['quote'] and target_r['time'] in c['quote'] and target_r['place'] in c['quote']
            ]
            if chosen_old:
                return chosen_old, True

    # 3. Signed multi-column metric table: carry verified sign-legend, zero-meaning, threshold, and explicit-no-rule spans
    tables = parse_markdown_tables(body)
    metric_chosen = []
    for tbl in tables:
        headers = tbl['headers']
        if len(headers) < 2:
            continue
        col_convs = parse_column_sign_conventions(body, headers)
        if not col_convs:
            continue
        from .ledger_semantics import _distinctive_entity_prefixes
        queried_rows = [
            r for r in tbl['rows']
            if r['cells'] and any(cand in ctx_plain for cand in _distinctive_entity_prefixes(_strip_formula_suffix(r['cells'][0])))
        ]
        if not queried_rows:
            continue

        def _col_tokens(raw_h: str) -> set[str]:
            hc = _norm_plain(re.sub(r'[（(][^）)]*[）)]', '', raw_h))
            toks = {hc} if len(hc) >= 2 else set()
            stem = re.sub(r'(?:偏移|偏差|差值|时差|漂移|读数|差)$', '', hc)
            if len(stem) >= 2:
                toks.add(stem)
            for k in range(len(hc) - 1):
                bg = hc[k:k + 2]
                if bg not in {'偏移', '偏差', '差值', '读数', '数值', '记录', '时差', '漂移'}:
                    toks.add(bg)
            return toks

        col_tok_map = {c_i: _col_tokens(headers[c_i]) for c_i in range(1, len(headers))}
        for c_i, conv_info in col_convs.items():
            if c_i in col_tok_map:
                for dw in (conv_info.get('pos', ''), conv_info.get('neg', '')):
                    dw_c = _norm_plain(dw)
                    if len(dw_c) >= 2:
                        col_tok_map[c_i].add(dw_c)
                        if dw_c[0] in '更偏朝向往' and len(dw_c[1:]) >= 1:
                            col_tok_map[c_i].add('变' + dw_c[1:])
        asks_both_cols = bool(re.search(r'两项|两栏|两列|各项|各栏|各列|两个指标|两道线|两个标记', q_str))
        explicitly_named_cols = {
            c_i for c_i, toks in col_tok_map.items()
            if any(t in q_plain for t in toks)
        }
        queried_cols = set(col_tok_map.keys()) if (asks_both_cols or not explicitly_named_cols) else explicitly_named_cols

        direction_only = bool(re.search(
            r'只看方向|只要方向|只问方向|只答方向|只核对方向|只帮我核对方向|别给做法|不给做法|别写处置|不写处置|别给处置|不给处置|不要处置|不谈处置|只问[\u4e00-\u9fff]{1,6}[。？?]?$|只对照|仅对照|只对比|仅对比',
            q_str.strip(),
        ))
        clean_ans = re.sub(r'\[\d+\]', '', ans_str)
        from .ledger_semantics import normalize_numerals_in_text
        cand_th_actions = {
            m_act.group(1).strip()
            for c_item in candidates
            for m_act in re.finditer(
                r'(?:达到|超过|大于|小于|不足|不少于|不低于)\s*\d+(?:\.\d+)?\s*[\u4e00-\u9fffA-Za-z%]{0,4}?\s*(?:就|才|即|须|应|要)([\u4e00-\u9fff]{2,8})',
                normalize_numerals_in_text(str(c_item.get('quote', ''))),
            )
        }
        asks_or_states_disposal = (not direction_only) and (
            bool(re.search(
                r'处理|处置|咋弄|怎么弄|怎么办|咋办|做什么|做啥|干什么|干啥|要做|要不要|需不需要|是否需要|算不算|标准|规程|'
                r'尚未制定|未规定|没有制定|未制定|未设定|无需|不用|免除|压边|压线|踩线|踩在|门槛|过了吧|都不用|行不行|能不能|该不该|用停吗',
                q_str + '\n' + clean_ans,
            ))
            or any(act in q_str or act in clean_ans for act in cand_th_actions)
        )

        has_nonzero_in_queried = False
        has_zero_in_queried = False
        for r in queried_rows:
            for c_i in queried_cols:
                if c_i < len(r['cells']):
                    cs = r['cells'][c_i].strip().replace('−', '-')
                    if re.fullmatch(r'[+-]?\d+(?:\.\d+)?', cs):
                        if float(cs) == 0:
                            has_zero_in_queried = True
                        else:
                            has_nonzero_in_queried = True

        for cand in candidates:
            cq = cand['quote'].strip()
            cq_plain = _norm_plain(cq)
            # Sign legend sentence (and zero-value definition when co-stated or separate)
            if (has_nonzero_in_queried or has_zero_in_queried) and re.search(r'正数|负数|正号|负号|加号|减号|正值|负值|为正|为负', cq):
                matched_sign_cols = {c_i for c_i, toks in col_tok_map.items() if any(t in cq_plain for t in toks)}
                if not matched_sign_cols or (matched_sign_cols & queried_cols):
                    if has_nonzero_in_queried or re.search(r'(?:0|零)\s*(?:表示|代表|指|为)', cq):
                        metric_chosen.append(cand)
                        continue
            # Standalone zero-value definition sentence
            if has_zero_in_queried and re.search(r'(?:0|零)[^\n。]{0,14}(?:无偏|表示|代表|指|为)', cq):
                matched_zero_cols = {c_i for c_i, toks in col_tok_map.items() if any(t in cq_plain for t in toks)}
                if not matched_zero_cols or (matched_zero_cols & queried_cols):
                    metric_chosen.append(cand)
                    continue
            # Threshold / exemption / explicit missing-rule sentence for EVERY queried metric column
            if asks_or_states_disposal:
                is_thresh = bool(re.search(r'达到|超过|不足|等于|小于|大于|以内|恰好', cq))
                is_absent_rule = bool(re.search(r'尚未制定|没有制定|未制定|未设定|未规定|暂无[^\n。]{0,10}(?:处置|规则|动作|标准)|只收集读数|只登记读数|仅列原始读数|仅作[^\n。]{0,10}记录', cq))
                if (is_thresh or is_absent_rule) and not re.search(r'正值表示|负值表示|正数为|负数为|为正表示|为负表示', cq):
                    matched_rule_cols = {c_i for c_i, toks in col_tok_map.items() if any(t in cq_plain for t in toks)}
                    if (matched_rule_cols and (matched_rule_cols & queried_cols)) or (not matched_rule_cols and len(col_tok_map) == 1):
                        metric_chosen.append(cand)

    return metric_chosen, False


def presentation(source, answer, *, direct=False, store=None, question='', all_sources=None):
    """Return additional display fields; leave the supplied source untouched."""
    if source.get('source_type') == 'document' and source.get('kind') == 'document' and not direct:
        # Keep tables and complete-range proofs indivisible.
        if not (source.get('coverage_complete') or source.get('table_headers')
                or source.get('structured_rows') or re.search(r'<(?:table|tr)\b|\|[^\n]+\|', source.get('evidence', ''), re.I)):
            return document_presentation(source, answer, store, question=question)
    if (direct or source.get('kind') != 'content' or source.get('coverage_complete')
            or source.get('table_headers') or source.get('structured_rows')
            or re.search(r'<(?:table|tr)\b', source.get('evidence', ''), re.I)):
        return {}  # preserve table headers, rows, OCR structure and range proofs
    base = dict(display_evidence='', display_spans=[], display_evidence_count=0,
                display_context=source.get('evidence', ''), display_evidence_kind='context_only')
    dc_all = display_claims(answer)
    claims = [c['text'] for c in dc_all if source.get('index') in c['citations']]
    multi_cite_claims = {c['text'] for c in dc_all if source.get('index') in c['citations'] and len(c['citations']) >= 2}
    exact_claims = [c['text'] for c in verbatim_claims(answer) if source.get('index') in c['citations']]
    src_idx = source.get('index')
    if not exact_claims and src_idx and re.search(rf'支持资料编号[^\n]*\[\s*{int(src_idx)}\s*\]', str(answer or '')):
        claims = _fallback_footer_claims(answer)
        exact_claims = list(claims)
    if not exact_claims and not (all_sources and source.get('index') in {s.get('index') for s in all_sources}):
        return base
    candidates = []
    # The registry describes the captured revision. Check the saved revision
    # again before emitting positions for an interactive note viewer.
    note = None
    body = None
    if store is not None:
        try:
            note = store.get_note(int(source['source_id']))
            body = note.content
            if note.id != source.get('source_id') or not isinstance(body, str):
                return base
        except (AttributeError, KeyError, IndexError, TypeError, ValueError):
            base['diagnostic'] = 'missing_source_record'
            return base
        revision = hashlib.sha256(body.encode('utf-8')).hexdigest()
    for member in source.get('citation_members', []):
        if member.get('verification') != 'exact_saved_original':
            continue
        if source.get('source_id') != member.get('source_id', source.get('source_id')):
            continue
        if note is not None and any(
                key in member and member[key] != getattr(note, key, None)
                for key in ('parent_note_id', 'tab_name')):
            continue
        for span in member.get('spans', []):
            if span.get('field') != 'content':
                continue  # never guess OCR row/sentence boundaries
            a, b, quote = span.get('char_start'), span.get('char_end_exclusive'), span.get('quote')
            if not (isinstance(a, int) and isinstance(b, int) and isinstance(quote, str)
                    and isinstance(span.get('source_revision'), str)
                    and 0 <= a < b and b - a == len(quote)):
                continue
            if body is not None and (span.get('source_revision') != revision
                                     or body[a:b] != quote):
                continue
            from .markdown_table_spans import non_table_prose_ranges
            prose_slices = non_table_prose_ranges(body, a, b) if body is not None else [(a, b)]
            for sub_a, sub_b in prose_slices:
                sub_quote = body[sub_a:sub_b] if body is not None else quote[sub_a - a:sub_b - a]
                for match in re.finditer(r'[^。！？!?\n]+[。！？!?]?', sub_quote):
                    text = match.group().strip()
                    if not text or '|' in text:
                        continue
                    start = sub_a + match.start() + len(match.group()) - len(match.group().lstrip())
                    candidates.append(dict(field='content', source_id=source.get('source_id'),
                        parent_note_id=member.get('parent_note_id'), tab_name=member.get('tab_name'),
                        char_start=start,
                        char_end_exclusive=start+len(text), quote=text,
                        source_revision=span['source_revision']))
    non_heading_candidates = [c for c in candidates if not re.match(r'^#{1,6}\s+', str(c.get('quote') or ''))]
    if non_heading_candidates:
        candidates = non_heading_candidates
    focused, matched, methods = [], 0, Counter()
    # A complete-list request has an original, numbered evidence group. Its
    # navigation range is structural, not a guess about paraphrased wording.
    # Validate every member against the live revision AND the cited registry;
    # never upgrade unrelated retrieval hits or OCR into answer support.
    field_rules = source.get('original_field_rule_spans') or []
    requested = source.get('requested_list_spans') or field_rules
    if body is not None and (len(requested) >= 2 or field_rules):
        verified = [span for member in source.get('citation_members', [])
                    if member.get('verification') == 'exact_saved_original'
                    and member.get('source_id') == source.get('source_id')
                    for span in member.get('spans', []) if span.get('field') == 'content']
        def current_member(span):
            a,b = span.get('char_start'),span.get('char_end_exclusive')
            return (span.get('field') == 'content' and span.get('source_id') == note.id
                    and span.get('parent_note_id') == note.parent_note_id
                    and span.get('tab_name') == note.tab_name
                    and span.get('source_revision') == revision
                    and isinstance(a,int) and isinstance(b,int) and 0<=a<b<=len(body)
                    and body[a:b] == span.get('quote')
                    and any(s.get('source_revision')==revision and
                            s['char_start']<=a<b<=s['char_end_exclusive']
                            and body[s['char_start']:s['char_end_exclusive']]==s.get('quote')
                            for s in verified))
        if all(current_member(s) for s in requested):
            filtered_req = list(requested)
            if len(filtered_req) >= 2 and not re.search(r'哪些|分别|各自|所有|全部|清单', str(question or '')):
                claims_blob = ' '.join(claims)
                narrowed = [
                    sp for sp in filtered_req
                    if any(tm in claims_blob for tm in re.findall(r'\d{1,2}:\d{2}', sp.get('quote', '')))
                    or any(
                        len(tok) >= 2 and tok in claims_blob
                        for tok in re.findall(r'[\u4e00-\u9fff]{2,8}(?:间|柜|窗|台|室|处)', sp.get('quote', ''))
                    )
                ]
                if 1 <= len(narrowed) < len(filtered_req):
                    filtered_req = narrowed
            ordered = sorted(filtered_req,key=lambda s:s['char_start'])
            base.update(display_evidence='\n'.join(s['quote'] for s in ordered),
                        display_spans=ordered,display_evidence_count=len(ordered),
                        display_evidence_kind='requested_list_evidence',
                        display_alignment_semantics='requested_original_group_not_semantic_entailment')
            return base
    verified_premise_spans, authoritative_cutover = _verified_metric_and_cutover_candidates(
        question, answer, body, candidates, all_sources=all_sources
    )
    if authoritative_cutover and verified_premise_spans:
        unique = {(s['field'], s['char_start'], s['char_end_exclusive']): s for s in verified_premise_spans}
        spans = [unique[key] for key in sorted(unique)]
        base.update(
            display_evidence='\n'.join(s['quote'] for s in spans),
            display_spans=spans,
            display_evidence_count=len(spans),
            display_evidence_kind='aligned_sentence_focus',
            display_partial_focus=False,
            display_focus_methods={'verified_premise': len(spans)},
            display_alignment_semantics='reading_location_only',
        )
        return base

    exact = exact_reading_ranges(exact_claims,candidates,body)
    focused.extend(exact.values())
    matched += len(exact)
    if exact:
        methods['verbatim'] = len(exact)
    for i,claim in enumerate(exact_claims):
        if i in exact:
            continue
        dates = calendar_spans(claim,candidates)
        if dates:
            focused.extend(dates)
            matched += 1
            methods['calendar_field'] += 1
            continue
        if claim not in claims:
            continue
        matches, method = focused_matches(claim, candidates, question=question, full_answer=answer)
        if not matches and str(source.get('node_id','')).startswith('closed-list:'):
            from .retained.closed_list_context import same_field_list
            hits = {(s['char_start'],s['char_end_exclusive']):s for s in candidates
                    if same_field_list(claim,s['quote'])}
            if len(hits)==1:
                matches, method = list(hits.values()), 'aligned'
        if not matches and len(candidates) >= 2 and re.search(r'[，,；;]', claim):
            # Compound sentence combining multiple source sentences under a single citation tag (e.g. qualification + downgrade rule)
            claim_n = normalized(claim)
            sub_parts = [sp.strip() for sp in re.split(r'[，,；;]', claim) if len(sp.strip()) >= 5]
            comp_hits = {}
            for cand in candidates:
                cn = normalized(cand['quote'])
                if len(cn) >= 8 and cn in claim_n:
                    comp_hits[(cand['char_start'], cand['char_end_exclusive'])] = cand
            for idx_sp in range(len(sub_parts)):
                for span_w in (1, 2, 3):
                    if idx_sp + span_w <= len(sub_parts):
                        joined_sp = '，'.join(sub_parts[idx_sp:idx_sp + span_w])
                        sub_m, _ = focused_matches(joined_sp, candidates, question=question, full_answer=answer)
                        for sm in sub_m:
                            comp_hits[(sm['char_start'], sm['char_end_exclusive'])] = sm
            if comp_hits:
                matches = [comp_hits[k] for k in sorted(comp_hits)]
                method = 'aligned'
        if not matches:
            matches = literal_clause_locations(claim, candidates)
            method = 'partial_literal'
        if matches:
            methods[method] += 1
        matched += bool(matches)
        focused.extend(matches)

    if verified_premise_spans:
        focused.extend(verified_premise_spans)
        methods['verified_premise'] += len(verified_premise_spans)
        matched = max(matched, len(exact_claims))

    # Multi-clause compound sentence completion
    if focused and len(candidates) >= 2:
        def _cjk_bg(txt: str) -> set[str]:
            c = ''.join(re.findall(r'[\u4e00-\u9fff]+', txt))
            return {c[k:k + 2] for k in range(len(c) - 1)}
        focused_keys = {(s['char_start'], s['char_end_exclusive']) for s in focused}
        covered_bg = set().union(*(_cjk_bg(s['quote']) for s in focused))
        for claim in exact_claims:
            claim_norm_full = normalized(claim)
            claim_bg_full = _cjk_bg(claim)
            for cand in candidates:
                ckey = (cand['char_start'], cand['char_end_exclusive'])
                if ckey in focused_keys or cand['quote'].lstrip().startswith('#'):
                    continue
                cand_norm = normalized(cand['quote'])
                c_bg = _cjk_bg(cand['quote'])
                lcs_sz = difflib.SequenceMatcher(None, cand_norm, claim_norm_full, autojunk=False).find_longest_match().size if cand_norm else 0
                if (len(cand_norm) >= 8 and cand_norm in claim_norm_full) or (
                    len(cand_norm) >= 10 and lcs_sz >= max(8, int(len(cand_norm) * 0.75)) and scope_preserved(claim, cand['quote'])
                ) or (
                    scope_preserved(claim, cand['quote'])
                    and len((claim_bg_full - covered_bg) & c_bg) >= 4
                    and len(claim_bg_full & c_bg) >= max(5, int(len(c_bg) * 0.55))
                ):
                    focused.append(cand)
                    focused_keys.add(ckey)
                    covered_bg.update(c_bg)
            subclauses = [sc.strip() for sc in re.split(r'[，,；;]', claim) if len(sc.strip()) >= 6]
            if len(subclauses) < 2:
                continue
            for sc in subclauses:
                sc_bg = _cjk_bg(sc)
                uncovered = sc_bg - covered_bg
                if len(uncovered) < 4:
                    continue
                scored_rest = []
                for cand in candidates:
                    ckey = (cand['char_start'], cand['char_end_exclusive'])
                    if ckey in focused_keys or cand['quote'].lstrip().startswith('#') or not scope_preserved(sc, cand['quote']):
                        continue
                    c_bg = _cjk_bg(cand['quote'])
                    ov = len(sc_bg & c_bg)
                    if ov >= max(4, int(len(sc_bg) * 0.40)) and len(uncovered & c_bg) >= 3:
                        scored_rest.append((ov, cand))
                if scored_rest:
                    scored_rest.sort(key=lambda x: -x[0])
                    if len(scored_rest) == 1 or scored_rest[0][0] > scored_rest[1][0]:
                        best_cand = scored_rest[0][1]
                        focused.append(best_cand)
                        focused_keys.add((best_cand['char_start'], best_cand['char_end_exclusive']))
                        covered_bg.update(_cjk_bg(best_cand['quote']))

    # Co-highlight qualification gate & conditional downgrade-trigger sentences when answering both eligibility and downgrade on a short rule tab
    if candidates and len(candidates) <= 6 and focused:
        ans_clean_q = re.sub(r'\[\d+\]', '', str(answer or ''))
        dg_nouns = [
            m_dn.group(1)
            for c_dn in candidates
            for m_dn in [re.search(r'(?:降为|降级为|只能记作|改作)([\u4e00-\u9fff]{2,8})', c_dn['quote'])]
            if m_dn
        ]
        if re.search(r'降为|降级|降成|变成|变为|只能记作|改作', ans_clean_q) or any(dn in ans_clean_q for dn in dg_nouns):
            if re.search(r'参与|参加|身份|资格|必须|须由|谁能|谁才|不能|不可|签', str(question or '') + '\n' + ans_clean_q):
                for qc in candidates:
                    if re.search(r'(?:必须|须|应|仅限|只能)(?:是|由)?从未参与', qc['quote']):
                        focused.append(qc)
                        matched = max(matched, len(exact_claims))
            for dc in candidates:
                if re.search(r'(?:参与过|参加过|不符|违规|签了|核签|复签|签发)[^。\n]*?(?:降为|降级为|只能记作|改作)', dc['quote']):
                    focused.append(dc)
                    matched = max(matched, len(exact_claims))
            if re.search(r'不得|不让|禁止|不能|提醒', ans_clean_q):
                for pc in candidates:
                    if re.search(r'不得|严禁|禁止', pc['quote']) and re.search(r'可以|允许', pc['quote']):
                        focused.append(pc)
                        matched = max(matched, len(exact_claims))

    # Filter out unasked threshold-disposal rules when user explicitly restricts question to direction/magnitude only
    if focused and re.search(
        r'只看方向|只要方向|只问方向|只答方向|只核对方向|只帮我核对方向|别给做法|不给做法|别写处置|不写处置|别给处置|不给处置|不要处置|不谈处置|只问[\u4e00-\u9fff]{1,6}[。？?]?$|只对照|仅对照|只对比|仅对比',
        str(question or '').strip(),
    ):
        filtered_dir = [
            s for s in focused
            if not re.search(r'达到.*(?:就|时)|超过.*才|尚未制定处置标准', s.get('quote', ''))
        ]
        if filtered_dir:
            focused = filtered_dir

    # Co-highlight effective-date sentence when citing an amendment notice outside structured cutover handling
    if candidates and not authoritative_cutover and (focused or re.search(r'生效|起|新通告|新通知|变更|改在|改为', str(answer or ''))):
        eff_cands = [
            s for s in candidates
            if re.search(r'(?:\d{1,2}月\d{1,2}日|[一二三四五六七八九十]+月[一二三四五六七八九十]+日)[^。；;\n]{0,12}?(?:起?生效|起施行)|^自\s*(?:\d{4}年)?\d{1,2}月\d{1,2}日', s['quote'].strip())
        ]
        if len(eff_cands) == 1 and focused:
            focused.append(eff_cands[0])
            matched = max(matched, len(exact_claims))
    unique = {(s['field'], s['char_start'], s['char_end_exclusive']): s for s in focused}
    spans = [unique[key] for key in sorted(unique)]
    if spans:
        base.update(display_evidence='\n'.join(s['quote'] for s in spans), display_spans=spans,
                    display_evidence_count=len(spans),
                    display_evidence_kind='aligned_sentence_focus' if (methods['aligned'] or methods['verified_premise']) else 'literal_sentence_focus',
                    display_partial_focus=(matched < len(exact_claims) or bool(methods['partial_literal'])) and not bool(methods['verified_premise']),
                    display_focus_methods=dict(methods),
                    display_alignment_semantics='reading_location_only')
    return base
