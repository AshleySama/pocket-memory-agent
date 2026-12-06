# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Find the asserted value in an already cited original, retaining its grammatical context."""
import re
import unicodedata
from difflib import SequenceMatcher

from .citation_display import scope_preserved, verbatim_claims
from .claim_locations import _coordinates, full_note_mixed_prose, full_note_prose
from .numeric_fields import conflicting_calendar_field, incompatible_amount_role
from .prose_boundaries import ranges as sentence_ranges


def clean(text):
    return ''.join(re.findall(r'[\w\u3400-\u9fff]+', unicodedata.normalize('NFKC', text).casefold()))


def pairs(value):
    return {value[i:i + 2] for i in range(len(value) - 1)}


def numbers(text):
    return re.findall(r'[a-z]+|\d+(?:[.,]\d+)*(?:[%‰])?', unicodedata.normalize('NFKC', text).casefold())


_NEG = re.compile(r'禁止|不得|不允许|不能|不予|并非|不是|不表示|尚未|没有|未经|仅当|只限|除非|否则|一律')
_WRAP = re.compile(r'^(?:答(?:案)?[：:]|根据(?:所给)?资料[，,：:]|资料(?:中)?(?:显示|指出|记载)[，,：:])')
_CITE = re.compile(r'\[\s*(\d+)\s*\]')
_QUOTED = re.compile(r'“([^”\r\n]{8,240})”|「([^」\r\n]{8,240})」')
_REPORTED = re.compile(r'并非|不是|误以为|误认为|传言|谣言|草案|提案|作废|废止|撤销|否认|尚待|假定|假设|有人建议')


def literal_reference(question, claim, spans, title=''):
    """Locate a verbatim result clause or an attributed quotation in an existing citation."""
    q, a = clean(question), clean(claim)
    if not 8 <= len(a) <= 210:
        return None
    quoted = [m[1] or m[2] for m in _QUOTED.finditer(claim)]
    matches = []
    for span in spans:
        raw = span['quote']
        if _REPORTED.search(raw) or incompatible_amount_role(claim, raw):
            continue
        s = clean(raw)
        if len(s) > 260 or len(pairs(q) & pairs(s)) < 2:
            continue
        if (len(quoted) == 1 and quoted[0] in raw and clean(quoted[0]) not in q
                and len(pairs(clean(quoted[0])) - pairs(q)) >= 4):
            # Require an actual quotation with attribution or context outside
            # the quoted text. Merely mentioning the same title isn't enough.
            remaining = clean(claim.replace(quoted[0], ''))
            context = clean(raw.replace(quoted[0], ''))
            speaker = re.match(r'^(.{2,28}?)(?:因为|由于|认为|表示|称|上表|说|写道|解释)', claim)
            if speaker and clean(speaker[1]) not in context:
                if not (clean(speaker[1]) == clean(title) and re.search(r'[他她]因为', context)):
                    continue
            overlap = pairs(remaining) & pairs(context)
            if (len(overlap) >= 3 and (scope_preserved(claim, raw) or
                    (len(overlap) >= .55 * len(pairs(remaining)) and not _NEG.search(context)))):
                matches.append(span)
            continue
        if '“' in raw or '「' in raw or not scope_preserved(claim, raw):
            continue
        block = SequenceMatcher(None, a, s, autojunk=False).find_longest_match()
        if block.size < 12:
            continue
        copied = a[block.a:block.a + block.size]
        if len(pairs(copied) - pairs(q)) < 6:
            continue
        outside = (a[:block.a], a[block.a + block.size:])
        outside = [re.sub(r'^(?:答案是|是因为|在于)|(?:因为|之所以|原因是|是|为|在于)$', '', part)
                   for part in outside]
        if any(part and part not in q for part in outside):
            continue
        known_context = pairs(s[:block.b] + ' ' + s[block.b + block.size:])
        if not any(len(part)>=2 and (part in s or
                   (len(pairs(part) & known_context)>=2 and len(pairs(part) & known_context)>=.66*len(pairs(part)))) for part in outside):
            continue
        matches.append(span)
    return matches[0] if len(matches) == 1 else None


def sourced_claims(answer, source_index):
    existing = [c for c in verbatim_claims(answer) if source_index in c['citations']]
    cited_set = {int(n) for n in _CITE.findall(answer)}
    if cited_set != {source_index}:
        return existing
    # When the entire answer cites only this single source, include trailing or
    # post-marker explanatory sentences that were split after an inline [1].
    seen_norm = {clean(c['text']) for c in existing if clean(c['text'])}
    result = list(existing)
    for raw in answer.splitlines():
        if re.match(r'^\s*(?:支持资料编号|引用资料编号|来源编号|参考资料编号)\s*[:：]', raw):
            continue
        for part in re.split(r'[。！？!?]+(?:[”」])?', raw):
            part = _CITE.sub('',part).strip(' \t，,；;。')
            c_part = clean(part)
            if 6 <= len(part) <= 200 and c_part and not any(c_part in s or s in c_part for s in seen_norm):
                result.append(dict(text=part,citations=[source_index]))
                seen_norm.add(c_part)
    return result if 1 <= len(result) <= 6 else existing


def _fact_overlap(question, claim, sentence):
    """Require evidence of the claim beyond paraphrased words from the question."""
    q, a, s = map(clean, (question, claim, sentence))
    extra = pairs(a) - pairs(q)
    return len(extra & pairs(s)), len(extra)


def ordered_quote_options(claim, groups):
    """When an answer quotes a sequence literally, verify it in its actual context."""
    sequence = re.fullmatch(
        r'(?:(?:顺序|次序|流程|步骤|操作流程)(?:是|为|如下)?[：:]?\s*)?'
        r'(先[^\r\n。！？]{3,100}?[，,；;]\s*(?:然后|随后|再)[^\r\n。！？]{3,100})[。.]?',
        unicodedata.normalize('NFKC', claim).strip(),
    )
    if not sequence:
        return []
    literal = _sequence_text(sequence[1])
    candidates = [group for group in groups if any(literal in _sequence_text(s['quote']) for s in group)]
    if not candidates:
        return []
    shortest = min(map(len, candidates))
    windows = [group for group in candidates if len(group) == shortest]
    return [(windows[0], False)] if len(windows) == 1 else []


def _sequence_text(value):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', value))


def verification_choices(question, claim, groups):
    """Nominate plausible windows for explicit model verification; nomination alone proves nothing."""
    literal = ordered_quote_options(claim, groups)
    if literal:
        return literal
    q, a = clean(question), clean(claim)
    novelty = pairs(a) - pairs(q)
    if not novelty:
        return []
    scored = []
    for group in groups:
        if not 1 <= len(group) <= 2:
            continue
        original = ''.join(x['quote'] for x in group)
        s = clean(original)
        if (len(s) < 5 or len(s) > 320 or (set(numbers(claim)) - set(numbers(original)) - set(numbers(question)))
                or incompatible_amount_role(claim, original) or conflicting_calendar_field(claim, original)):
            continue
        terms = pairs(s)
        distinct = len(novelty & terms)
        shared = len(terms & pairs(q))
        if distinct < 2 or (distinct < 5 and shared < 2) or distinct / len(novelty) < .28:
            continue
        scored.append((distinct / len(novelty) + min(.4, .04 * shared), group))
    scored.sort(key=lambda v: -v[0])
    if not scored or (len(scored) > 3 and scored[3][0] >= .85 * scored[0][0]):
        # A short, already cited original can be read whole. Surface complete
        # windows that share at least one novel term with the claim so unrelated
        # leading sentences cannot distract model verification.
        minimal = []
        end = -1
        for group in sorted(groups, key=lambda g: (g[0]['char_start'], len(g))):
            if group[0]['char_start'] >= end:
                cand_text = ''.join(s['quote'] for s in group)
                if pairs(clean(cand_text)) & novelty:
                    minimal.append(group)
                end = group[-1]['char_end_exclusive']
        total = sum(len(s['quote']) for g in minimal for s in g)
        if 1 <= len(minimal) <= 12 and total <= 600:
            return [(g,False) for g in minimal]
        return []
    return [(g, False) for score, g in scored[:3] if score >= .5 * scored[0][0]]


def select(question, claim, groups):
    """Return one unambiguous original sentence, or preserve the broader citation."""
    q, a = map(clean, (question, claim))
    if not (4 <= len(a) <= 200):
        return None
    options = []
    for group in groups:
        if len(group) != 1:
            continue
        span = group[0]
        original = span['quote']
        s = clean(original)
        if (len(s) < 6 or len(s) > 260 or not s or
                conflicting_calendar_field(claim, original) or incompatible_amount_role(claim, original)):
            continue
        distinct, total = _fact_overlap(question, claim, original)
        if total < 2 or not distinct:
            continue
        if set(numbers(claim)) - set(numbers(original)):
            continue
        if _NEG.findall(a) != _NEG.findall(s):
            continue
        # A frequently occurring pattern is a restatement of the user's question,
        # followed by a complete verbatim sentence. All substantive text outside
        # that sentence must be accounted for by the question.
        if s in a and len(s) >= 8:
            left, right = a.split(s, 1)
            frame = re.sub(r'的|如下|[为是]$', '', left)
            premise = re.sub(r'的|什么|怎么|如何|按|[为是]$', '', q)
            if (not right and (not frame or frame in premise) and distinct >= 3):
                options.append((span, 2))
                continue
        # For copied values within a longer sentence, preserve all claim words
        # outside the question and corroborate the requested relation separately.
        if (a in s and len(a) >= 7 and distinct >= 3 and len(pairs(q) & pairs(s)) >= 3
                and scope_preserved(claim,original)
                and not re.search(r'[“「]|误(?:以为|认为)|曾(?:经|拟)|草案|传言|谣言|作废|撤销|实则|实际上',original)):
            options.append((span, 1))
    if len(options) != 1:
        return None
    return options[0][0]


def presentation(question, answer, source, store):
    if (not source.get('index') or source.get('structured_rows') or source.get('table_headers')
            or (source.get('coverage_complete') and not (full_note_prose(source) or full_note_mixed_prose(source)))):
        return {}
    try:
        groups = _coordinates(source, store)
    except (KeyError, AttributeError, ValueError, TypeError):
        return {}
    singles = [g[0] for g in groups if len(g) == 1]
    if not singles:
        return {}
    quotes = {}
    available = {sp['char_start']: sp for group in groups for sp in group}
    if {int(m) for m in _CITE.findall(answer)} == {source['index']} and '+' in answer:
        from .sum_location import evidence_for_sum
        operands = evidence_for_sum(question, _CITE.sub('', answer), singles)
        if operands:
            quotes[operands['char_start']] = operands
    items = [c for c in sourced_claims(answer, source['index']) if c['citations'] == [source['index']]]
    for c in items:
        span = select(question, _WRAP.sub('', c['text']), groups)
        if span:
            quotes[span['char_start']] = span
        else:
            literal = literal_reference(question, c['text'], list(available.values()), source.get('title', ''))
            if literal:
                windows = sorted((group for group in groups if literal in group), key=len)
                if windows and (len(windows) == 1 or len(windows[0]) < len(windows[1])):
                    for member in windows[0]:
                        quotes[member['char_start']] = member
    # An explicit full-sentence quotation attributed unambiguously to this
    # single source remains useful even when the terminal citation is on its
    # own “支持资料编号” line. Do not attribute unattributed multi-source text.
    if {int(m) for m in _CITE.findall(answer)} == {source['index']}:
        for match in _QUOTED.finditer(answer):
            q = (match[1] or match[2]).strip()
            if len(q) < 8:
                continue
            exact = [sp for sp in singles if sp['quote'].strip().rstrip('。！？!?') == q.rstrip('。！？!?')]
            if len(exact) == 1 and len(pairs(clean(q)) - pairs(clean(question))) >= 3:
                quotes[exact[0]['char_start']] = exact[0]
                continue
            sub_sents = [q[a:b].strip() for a, b in sentence_ranges(q) if len(q[a:b].strip()) >= 6]
            if len(sub_sents) >= 2:
                sub_hits = []
                for sub_q in sub_sents:
                    m_sp = [sp for sp in singles if sp['quote'].strip().rstrip('。！？!?') == sub_q.rstrip('。！？!?')]
                    if len(m_sp) == 1:
                        sub_hits.append(m_sp[0])
                if len(sub_hits) == len(sub_sents):
                    for sp in sub_hits:
                        quotes[sp['char_start']] = sp
    if not quotes:
        return {}
    spans = [quotes[k] for k in sorted(quotes)]
    result = dict(display_spans=spans, display_evidence='\n'.join(s['quote'] for s in spans),
                  display_evidence_kind='quoted_answer_sentence', display_evidence_count=len(spans),
                  display_partial_focus=True, display_alignment_semantics='location_in_already_cited_source')
    if source.get('source_type') == 'document':
        result['display_document_spans'] = spans
    return result


def fill_quoted_location(question, answer, source, public, store):
    """Keep proven context and include a uniquely located quotation omitted by an existing mark."""
    if len(sourced_claims(answer, source['index'])) != 1 or {int(i) for i in _CITE.findall(answer)} != {source['index']}:
        return {}
    quoted = [m[1] or m[2] for m in _QUOTED.finditer(answer)]
    old = public.get('display_spans') or []
    if len(quoted) != 1 or not old or any(quoted[0] in sp.get('quote', '') for sp in old):
        return {}
    supplement = presentation(question, answer, source, store)
    new = supplement.get('display_spans', [])
    if not any(quoted[0] in sp['quote'] for sp in new):
        return {}
    if any(sp.get('field') != new[0].get('field') or sp.get('source_revision') != new[0].get('source_revision') for sp in old):
        return {}
    union = {(sp['char_start'], sp['char_end_exclusive']): sp for sp in [*old, *new]}
    spans = [union[key] for key in sorted(union)]
    supplement.update(display_spans=spans, display_evidence_count=len(spans),
                      display_evidence='\n'.join(sp['quote'] for sp in spans))
    if source.get('source_type') == 'document':
        supplement['display_document_spans'] = spans
    return supplement
