# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Select a narrower answer format only when the requested evidence permits it."""
import re


_SOURCE_NUMBER = re.compile(r'(?<![\w\]])\[(\d{1,3}(?:[-–,，]\d{1,3})?)\](?=\s)')


def render_context(question, packed, system):
    """Disambiguate existing inline numbers from app citations in the prompt only."""
    blocks = [s['prompt_block'] for s in packed]
    if (not packed or len({s.get('source_id') for s in packed}) != 1
            or any(s.get('kind') != 'content' or s.get('source_type') != 'note'
                   or not s.get('evidence') or not block.endswith(s['evidence'])
                   for s, block in zip(packed, blocks))
            or re.search(r'脚注|脚标|编号|参考文献|\[\d|原文标注', question)):
        return '\n\n'.join(blocks), system
    labels = {m[1] for s in packed for m in _SOURCE_NUMBER.finditer(s['evidence'])}
    if len(labels) < 2:
        return '\n\n'.join(blocks), system
    for i, source in enumerate(packed):
        evidence = source['evidence']
        header = blocks[i][:-len(evidence)]
        blocks[i] = header + _SOURCE_NUMBER.sub(lambda m: '〔原文编号'+m[1]+'〕', evidence)
    return '\n\n'.join(blocks), system + '文中的“原文编号”属于作者；回答句末引用该段资料标题前的方括号编号。'
