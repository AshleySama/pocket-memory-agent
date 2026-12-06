# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Locate the original operands of an explicitly displayed addition in a single cited sentence."""
from decimal import Decimal
import re
import unicodedata


_NUM = r'(?<![\d.,+\-])\d+(?:\.\d+)?(?![\d.])'
_UNIT = r'(?:千瓦时|平方米|立方米|公里|千米|公斤|千克|小时|分钟|万元|亿元|元|件|台|个|杯|册|本|份|人|名|张|箱|米)'
_PERIOD = re.compile(r'第[一二三四五六七八九十\d]+(?:个?小时|批|季度|天|次)|上午|下午|早班|晚班')
_LIMITED = re.compile(r'预算|估计|预计|计划|据称|拟|约|退回|扣减|其中|不含|不计|而非|而不是|减去|尚未|最多|至少|上限|不超过|草案|“|「')


def evidence_for_sum(question, answer, spans):
    if not re.search(r'一共|合计|总共|共计|加起来|总计', question):
        return None
    text = unicodedata.normalize('NFKC', answer)
    if text.count('=') != 1 or not 1 <= text.count('+') <= 5:
        return None
    left, right = text.split('=')
    result = re.match(r'\s*(' + _NUM + r')\s*(' + _UNIT + r')(?=\s|\[|[。.,，;；]|$)', right)
    if not result or not re.fullmatch(r'[\s\[\]\d。.,，;；]*', right[result.end():]):
        return None
    unit = result[2]
    operands = []
    operand_labels = []
    narrative = None
    narrative_actions = []
    # Readers often restate the source quantities before writing the equation.
    # Count those only when the full restatement matches the actual operands.
    repeated = re.fullmatch(r'(.+[,，;；。])([^,，;；。+]{0,36}?(?:合计|总计|共计|加起来|加在一起)(?:是|为|等于)?\s*)([^,，;；。]+)', left)
    if repeated:
        narrative = repeated[1]
        left = repeated[3]
    for term in left.split('+'):
        amounts = list(re.finditer(_NUM, term.strip()))
        if len(amounts) != 1:
            return None
        t = term.strip()
        amount = amounts[0]
        if t[amount.end():].strip() not in ('', unit):
            return None
        operands.append(Decimal(amount[0]))
        labels = _PERIOD.findall(t[:amount.start()])
        operand_labels.append(labels[-1] if labels else '')
    if sum(operands) != Decimal(result[1]):
        return None
    if narrative:
        tokens = list(re.finditer(r'('+_NUM+r')\s*'+unit+r'(?![\d.])', narrative))
        if [Decimal(t[1]) for t in tokens] != operands or _LIMITED.search(narrative):
            return None
        labels = []
        for part in re.split(r'[,，;；。]', narrative):
            numeric = re.search(_NUM,part)
            if not numeric:
                continue
            label = _PERIOD.findall(part)
            if len(label) != 1:
                return None
            labels.append(label[0])
            action = re.search(r'[\u3400-\u9fff]{2}$', part[:numeric.start()].rstrip())
            if not action:
                return None
            narrative_actions.append(action[0])
        if len(labels) != len(operand_labels) or any(a and a!=b for a,b in zip(operand_labels,labels)):
            return None
        operand_labels = labels
    matches = []
    for span in spans:
        quote = unicodedata.normalize('NFKC', span['quote'])
        if _LIMITED.search(quote):
            continue
        clauses = re.split(r'[,，;；。]', quote)
        fields = []
        for clause in clauses:
            amounts = list(re.finditer('(' + _NUM + r')\s*' + unit + r'(?![\d.])', clause))
            if len(amounts) > 1:
                break
            if amounts:
                amount = amounts[0]
                fields.append((Decimal(amount[1]), clause[:amount.start()]))
        else:
            if [value for value, _ in fields] != operands:
                continue
            # All operands must describe the same measured action. Matching a
            # pair of numbers cannot turn deliveries plus returns into a total.
            prefixes = [prefix.rstrip() for _, prefix in fields]
            actions = [re.search(r'[\u3400-\u9fff]{2}$', _PERIOD.sub(' ', prefix).strip()) for prefix in prefixes]
            if not all(actions) or len({m[0] for m in actions}) != 1:
                continue
            if narrative_actions and narrative_actions != [m[0] for m in actions]:
                continue
            # Time labels can distinguish shifts of one activity. They cannot
            # establish that different teams' deliveries belong to the same owner.
            periods = [_PERIOD.search(prefix) for prefix in prefixes]
            if not all(periods):
                continue
            actors = {prefix[:p.start()].strip() for prefix, p in zip(prefixes, periods)}
            actions_in_context = {prefix[p.end():].strip() for prefix, p in zip(prefixes, periods)}
            if len(actors - {''}) > 1 or len(actions_in_context) != 1:
                continue
            labeled = all(label and label in prefix for label, prefix in zip(operand_labels, prefixes))
            if labeled or actions[0][0] in question:
                matches.append(span)
    return matches[0] if len(matches) == 1 else None
