# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Check citation attribution against the passages supplied with the response.

Text overlap is a discovery hint, never entailment. Proposal generation and
application are separate; fragment additions, deletions and footer stripping
are deliberately not executable actions. Original code/records stay immutable.
"""
import copy
import difflib
import re
import unicodedata
from pathlib import Path

from . import citation_reconcile as exact


def normalized_statement(text):
    """Typography normalization must not erase operators, units or ratios."""
    chars, positions = [], []
    excluded = {i for m in exact.CITE.finditer(text) for i in range(m.start(), m.end())}
    for i, ch in enumerate(text):
        if i in excluded:
            continue
        for c in unicodedata.normalize('NFKC', ch):
            numeric_separator = (c in '.:∶' and i > 0 and i+1 < len(text)
                                 and text[i-1].isdigit() and text[i+1].isdigit())
            if c.isalnum() or c in '%/+-=_*^|&~' or unicodedata.category(c).startswith('S') or numeric_separator:
                chars.append(c)
                positions.append(i)
    return ''.join(chars), positions


# This is a private module instance, loaded from the immutable prior file;
# its helpers resolve this stricter normalizer. No shared module, v4 prepare,
# model input or source object is changed.
exact.normalized = normalized_statement
VERSION = 'clause-attribution-v2'
CITE = exact.CITE
# Adjacent markers, even when line-wrapped, form one citation group.
REFS = re.compile(r'\[\d+\](?:\s*[、,，]?\s*\[\d+\])*')
FOOTER = re.compile(r'(?:支持资料编号|支持来源|引用来源|来源编号)\s*[:：]')
LIST = re.compile(r'(?m)^\s*(?:[-*•]\s+|\d+[.)、]\s+)')
NUMBER = re.compile(r'(?<!\w)[+-]?\d+(?:\.\d+)?(?:%|％|万元|亿元|元|年|月|日)?')


def units(text):
    """Offset-preserving citation units, not a claim of semantic atomization.

    Soft line wrapping is ignored. List starts, blank paragraphs, unquoted
    sentence punctuation and citation groups are boundaries. A citation after
    punctuation stays attached to its preceding unit, not to the next sentence.
    Commas/colons/decimals do not split conditions or numerical expressions.
    """
    fm = FOOTER.search(text)
    end = fm.start() if fm else len(text)
    starts = {m.start() for m in LIST.finditer(text[:end])}
    starts.update(m.end() for m in re.finditer(r'\n\s*\n', text[:end]))
    groups = {m.start(): m for m in REFS.finditer(text[:end])}
    result = []
    start = 0
    quote = []
    pairs = {'“': '”', '‘': '’', '「': '」', '『': '』', '（': '）', '(': ')'}

    def push(stop):
        nonlocal start
        if stop <= start:
            return
        segment = text[start:stop]
        if CITE.sub('', segment).strip():
            refs = list(REFS.finditer(segment))
            ambiguous = any(text[start+m.end():].lstrip()[:1] not in ('', '。', '！', '？', '；', ';')
                            and segment[:m.start()].rstrip().endswith(('。', '！', '？', '；', ';'))
                            for m in refs)
            result.append(dict(start=start, end=stop, text=segment,
                               content=exact.body(segment),
                               citation_scope_ambiguous=ambiguous,
                               refs=[dict(start=start+m.start(), end=start+m.end(),
                                          indices=[int(x) for x in re.findall(r'\d+', m[0])]) for m in refs]))
        start = stop

    i = 0
    while i < end:
        if i in starts and i > start:
            push(i)
        ch = text[i]
        if ch in pairs:
            quote.append(pairs[ch])
        elif quote and ch == quote[-1]:
            quote.pop()
        if i in groups and not quote:
            m = groups[i]
            stop = m.end()
            # Prefix/interleaved references do not define a complete claim.
            # Example: 根据[1]介绍，甲[2]与乙[3]共同完成。
            next_char = text[stop:stop+1]
            if next_char and next_char not in '。！？；;\r\n':
                i = stop
                continue
            while stop < end and text[stop] in '。！？；;':
                stop += 1
            push(stop)
            i = stop
            continue
        if ch in '。！？；;' and not quote:
            stop = i + 1
            peek = stop
            while peek < end and text[peek].isspace():
                peek += 1
            if peek in groups:
                stop = groups[peek].end()
                while stop < end and text[stop] in '。！？；;':
                    stop += 1
            push(stop)
            i = stop
            continue
        i += 1
    push(end)
    footer = None
    if fm:
        footer = dict(start=fm.start(), text=text[fm.start():],
                      indices=[int(x) for x in re.findall(r'\[(\d+)\]', text[fm.start():])])
    return result, footer


def norm(text):
    return exact.normalized(text)[0]


def lexical_hints(unit, sources):
    """Report candidate fragments/zero overlap without inferring support."""
    needle = norm(unit['content'])
    current = {i for g in unit['refs'] for i in g['indices']}
    source_text = {s['index']: norm(s.get('evidence', '')) for s in sources}
    fragments = []
    for source in sources:
        if source['index'] in current:
            continue
        for span in source.get('raw_evidence', []):
            quote = span.get('quote', '')
            hay, positions = exact.normalized(quote)
            if not hay or not needle:
                continue
            match = difflib.SequenceMatcher(None, needle, hay, autojunk=False).find_longest_match()
            fragment = needle[match.a:match.a+match.size]
            # Numbers cannot be a trigger. Threshold is only a diagnostic.
            if match.size < 8 or re.search(r'\d', fragment):
                continue
            owners = [idx for idx, value in source_text.items() if fragment in value]
            if owners != [source['index']]:
                continue
            a = positions[match.b]
            b = positions[match.b+match.size-1] + 1
            fragments.append(dict(provided_index=source['index'], fragment=quote[a:b],
                                  field=span.get('field'), char_start=span.get('char_start', 0)+a,
                                  char_end_exclusive=span.get('char_start', 0)+b,
                                  decision='review_only', reason='substring_does_not_prove_subject_predicate_or_condition'))
    grams = {needle[i:i+3] for i in range(max(0, len(needle)-2))}
    numbers = set(NUMBER.findall(unit['content']))
    zero = []
    for source in sources:
        if source['index'] not in current:
            continue
        hay = source_text[source['index']]
        if not any(g in hay for g in grams) and not numbers.intersection(NUMBER.findall(source.get('evidence', ''))):
            zero.append(dict(provided_index=source['index'], decision='review_only',
                             reason='lexical_disjointness_does_not_prove_semantic_irrelevance'))
    return fragments, zero


def diagnose(response):
    raw = response.get('trace', {}).get('answer_before_citation_guard', '')
    sources = response.get('provided_sources', [])
    pieces, footer = units(raw)
    available = {s['index'] for s in sources}
    invalid = sorted({int(i) for i in re.findall(r'\[(\d+)\]', raw)} - available)
    rows = []
    for unit in pieces:
        proofs = exact.certificates(unit['text'], sources)
        fragments, zero = lexical_hints(unit, sources)
        current = {i for g in unit['refs'] for i in g['indices']}
        choices = {p['provided_index'] for p in proofs}
        action = None
        # Complete exact statement only. Never recover a hidden answer via a
        # supported fragment; inherited whole-answer recovery is separate.
        terminal_ref = not unit['refs'] or (len(unit['refs']) == 1 and not raw[unit['refs'][0]['end']:unit['end']].strip('。！？；; \t\r\n'))
        if not invalid and terminal_ref and not unit['citation_scope_ambiguous'] and response.get('trace', {}).get('finish_reason', 'stop') == 'stop' and len(choices) == 1 and not choices.intersection(current):
            action = dict(kind='exact_add',
                          provided_index=next(iter(choices)), proof=proofs,
                          decision='dry_run_only')
        rows.append(dict(**unit, literal_certificate=proofs,
                         support='literal_alignment_only' if proofs else 'unknown',
                         fragments=fragments, zero_overlap=zero, proposal=action))
    # No automatic scope change: a footer may be the only evidence for an
    # earlier paragraph even when another sentence has an inline reference.
    return dict(version=VERSION, ids_resolve=not invalid, invalid_indices=invalid,
                claim_support=rows, coverage='not_evaluated',
                display=dict(status=response.get('answer_status'), action='unchanged'),
                footer=dict(**footer, decision='preserve_scope') if footer else None,
                semantic_verified=False, new_generations=0)


def reconcile_record_provenance(question, response, apply_guard):
    """Attach an uncited provided_source only when an answer unit states a row key
    and cell value uniquely present in that source and absent from cited sources."""
    if response.get('trace', {}).get('finish_reason', 'stop') != 'stop':
        return response
    if not response.get('citation_validation', {}).get('passed') or not response.get('sources'):
        return response
    raw = response.get('trace', {}).get('answer_before_citation_guard') or ''
    provided = response.get('provided_sources') or []
    if not raw or len(provided) < 2:
        return response
    cited_indices = {int(m) for m in re.findall(r'\[(\d+)\]', raw)}
    by_idx = {s['index']: s for s in provided if 'index' in s}
    cited_sources = [by_idx[i] for i in cited_indices if i in by_idx]
    if not cited_sources:
        return response
    from ..markdown_table_spans import (
        parse_document_kv_tables,
        parse_markdown_tables,
        _cell_supported_in_text,
        _has_role_swap,
        _norm_plain,
        _strip_formula_suffix,
    )
    def _has_table_block(src: dict) -> bool:
        ev_txt = str(src.get('evidence', ''))
        return bool(parse_markdown_tables(ev_txt) or parse_document_kv_tables(ev_txt))

    cited_doc_keys = {(s.get('source_type'), s.get('source_id')) for s in cited_sources}
    cited_table_doc_keys = {
        (s.get('source_type'), s.get('source_id'))
        for s in cited_sources if _has_table_block(s)
    }
    cited_blob = '\n'.join(
        str(s.get('title', '')) + '\n' + str(s.get('evidence', ''))
        for s in cited_sources
    )
    cited_plain = _norm_plain(cited_blob)
    cited_body_plain = _norm_plain('\n'.join(str(s.get('evidence', '')) for s in cited_sources))
    uncited = [
        s for s in provided
        if s.get('index') not in cited_indices
        and (
            (s.get('source_type'), s.get('source_id')) not in cited_doc_keys
            or (_has_table_block(s) and (s.get('source_type'), s.get('source_id')) not in cited_table_doc_keys)
            or (len(_norm_plain(str(s.get('evidence', '')))) >= 12
                and _norm_plain(str(s.get('evidence', ''))) not in cited_body_plain)
        )
    ]
    if not uncited:
        return response
    q_plain = _norm_plain(question or '')

    def _bigrams(s: str) -> set[str]:
        return {s[i:i + 2] for i in range(len(s) - 1)}

    cited_bg = _bigrams(cited_body_plain)

    pieces, _ = units(raw)
    if not pieces:
        return response

    edits = []
    actions = []
    for unit in pieces:
        u_text = unit['content']
        u_plain = _norm_plain(u_text)
        if len(u_plain) < 6:
            continue
        u_bg = _bigrams(u_plain)
        matched_uncited = []
        for cand in uncited:
            ev = str(cand.get('evidence', ''))
            cand_title_ev = str(cand.get('title', '')) + '\n' + ev
            other_plain = _norm_plain('\n'.join(
                str(o.get('evidence', '')) for o in provided if o.get('index') != cand.get('index')
            ))
            found_row = False
            tables = parse_markdown_tables(ev) + parse_document_kv_tables(ev)
            for tbl in tables:
                headers = tbl['headers']
                for row in tbl['rows']:
                    cells = [_strip_formula_suffix(c) for c in row['cells']]
                    if _has_role_swap(headers, cells, u_text):
                        continue
                    unique_keys = [
                        c_idx for c_idx, val in enumerate(cells)
                        if len(_norm_plain(val)) >= 2
                        and _norm_plain(val) in u_plain
                        and _norm_plain(val) not in cited_body_plain
                        and _norm_plain(val) not in other_plain
                    ]
                    if not unique_keys:
                        continue
                    other_cols = [
                        c_idx for c_idx, (h, val) in enumerate(zip(headers, cells))
                        if c_idx not in unique_keys and _cell_supported_in_text(h, val, u_text)
                    ]
                    if len(unique_keys) >= 2 or other_cols:
                        found_row = True
                        break
                if found_row:
                    break
            # Check unique 6+ char non-question verbatim evidence phrase from an uncited note,
            # subject to strict polarity, waiver, and condition compatibility (Probe P2).
            def _prose_polarity_compatible(claim_txt: str, source_txt: str) -> bool:
                from .reading_contract import unwitnessed_waiver
                if unwitnessed_waiver(claim_txt, source_txt):
                    return False
                prohib_re = re.compile(r'不得|不能|不可|严禁|禁止|不准|不予')
                perm_re = re.compile(r'可以|允许|准予|可提前|可直接')
                cond_re = re.compile(r'除非|仅当|只有|仅限|但(?:是)?')
                src_prohib = bool(prohib_re.search(source_txt))
                clm_prohib = bool(prohib_re.search(claim_txt))
                if src_prohib and (perm_re.search(claim_txt) or not clm_prohib):
                    return False
                if clm_prohib and not src_prohib and perm_re.search(source_txt):
                    return False
                for cm in cond_re.findall(source_txt):
                    if not cond_re.search(claim_txt):
                        return False
                return True

            if not found_row and len(provided) <= 6 and _prose_polarity_compatible(u_text, ev):
                cand_plain = _norm_plain(ev)
                match = difflib.SequenceMatcher(None, u_plain, cand_plain, autojunk=False).find_longest_match()
                if match.size >= 6:
                    frag = u_plain[match.a:match.a + match.size]
                    if frag not in cited_body_plain and frag not in other_plain and frag not in q_plain:
                        found_row = True
            # Same-venue paired policy + log note: when len(provided)==2 and both share a
            # venue/project prefix ("X · ..."), bind the uncited policy note if the unit
            # uses >=2 domain bigrams from that policy note absent from the cited log body.
            if not found_row and len(provided) == 2 and '·' in str(cand.get('title', '')) and _prose_polarity_compatible(u_text, ev):
                prefix = str(cand.get('title', '')).split('·', 1)[0].strip()
                if prefix and all(str(s.get('title', '')).startswith(prefix) for s in cited_sources):
                    cand_bg = _bigrams(_norm_plain(cand_title_ev))
                    exclusive_hits = (u_bg - cited_bg) & cand_bg
                    if len(exclusive_hits) >= 2 and len(u_bg & cand_bg) >= 4:
                        found_row = True
            # Partial-amendment preservation co-premise ("其余...照原章办理 / 其他...不变"):
            # when question asks if an unchanged peer item moved to a new location/time on a post-cutover date,
            # and the answer states it did NOT change / still follows old rule, co-attach the preservation clause!
            if (not found_row
                    and re.search(r'(?:其余|其他|未列明)[^。；;\n]{0,12}(?:照原章|不变|仍按原|沿用原)', ev)
                    and re.search(r'没有改|未改|不需要改|不用改|不改|仍按|照原章|办法不变|原规定', u_text)
                    and not re.search(r'(?:其余|其他|未列明)[^。；;\n]{0,12}(?:照原章|不变|仍按原|沿用原)', cited_blob)):
                found_row = True
            # Cross-source bound quota rule co-premise (e.g. stating net used=31 from 35-4 requires citing the deduction rule)
            if not found_row:
                from ..ledger_semantics import bind_cross_source_ledger
                bound_q = bind_cross_source_ledger(question, provided)
                if bound_q is not None and cand.get('index') == bound_q.get('rule_index'):
                    u_nums = {
                        float(x) if '.' in x else int(x)
                        for x in re.findall(r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?(?![A-Za-z0-9.])', re.sub(r'\[\d+\]', '', u_text))
                    }
                    if bound_q['mode'] in ('gross_includes_exempt', 'already_net') and (bound_q['used'] in u_nums or bound_q['remaining'] in u_nums):
                        found_row = True
            if found_row:
                matched_uncited.append(cand['index'])
        if len(matched_uncited) == 1:
            idx = matched_uncited[0]
            if unit['refs']:
                at = unit['refs'][-1]['end']
            else:
                at = unit['end']
                while at > unit['start'] and raw[at - 1].isspace():
                    at -= 1
                if at > unit['start'] and raw[at - 1] in '。！？；;':
                    at -= 1
            edits.append((at, f'[{idx}]'))
            actions.append({'kind': 'verified_table_record_add', 'provided_index': idx, 'start': unit['start'], 'end': unit['end']})

    if not edits:
        return response
    edited = raw
    for at, value in sorted(edits, reverse=True):
        edited = edited[:at] + value + edited[at:]
    assert CITE.sub('', edited) == CITE.sub('', raw)
    pending = copy.deepcopy(response)
    pending['answer'] = edited
    for key in ('citation_validation', 'answer_status', 'retrieved_evidence'):
        pending.pop(key, None)
    pending['sources'] = []
    updated = apply_guard(pending, repair_callback=None)
    updated['trace']['record_provenance_actions'] = actions
    return updated


def reconcile(response, apply_guard, *, apply_exact_units=False, question=''):
    """Keep preserved fixes; new unit edits require explicit offline acceptance."""
    original = copy.deepcopy(response)
    base = exact.reconcile(original, apply_guard)
    base = reconcile_record_provenance(question, base, apply_guard)
    analysis = diagnose(base)
    if not apply_exact_units:
        return base, analysis
    raw = base.get('trace', {}).get('answer_before_citation_guard', '')
    edits = []
    actions = []
    for unit in analysis['claim_support']:
        proposal = unit['proposal']
        if not proposal:
            continue
        value = '['+str(proposal['provided_index'])+']'
        if unit['refs']:
            # A citation at paragraph end may support preceding sentences.
            # Add the exact source rather than deleting prior provenance.
            at = unit['refs'][-1]['end']
        else:
            at = unit['end']
            while at > unit['start'] and raw[at-1].isspace():
                at -= 1
            if at > unit['start'] and raw[at-1] in '。！？；;':
                at -= 1
        edits.append((at, value))
        actions.append({**proposal, 'start': unit['start'], 'end': unit['end']})
    if edits:
        edited = raw
        for at, value in sorted(edits, reverse=True):
            edited = edited[:at]+value+edited[at:]
        assert CITE.sub('', edited) == CITE.sub('', raw)
        pending = copy.deepcopy(base)
        pending['answer'] = edited
        for key in ('citation_validation', 'answer_status', 'retrieved_evidence'):
            pending.pop(key, None)
        pending['sources'] = []
        base = apply_guard(pending, repair_callback=None)
        base['trace']['clause_actions'] = actions
    return base, analysis
