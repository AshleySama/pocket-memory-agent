# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Sentence boundaries for reading locations in the original, unmodified string."""
import re


_TITLE = re.compile(r'《[^《》\n]{1,100}》|〈[^〈〉\n]{1,100}〉')
_STOP = re.compile(r'[。！？!?]+[”’」]?|\n|(?<=\.)[ \t]+')
_INITIAL = re.compile(r'(?<![A-Za-z])(?:[A-Za-z]\.)+$')


def ranges(text, split_english=False):
    titles=[m.span() for m in _TITLE.finditer(text)]
    start=0
    for match in _STOP.finditer(text):
        if any(a <= match.start() < b for a,b in titles):
            continue
        if match[0][0] in ' \t' and (not split_english or _INITIAL.search(text[:match.start()])):
            continue
        end=match.end()
        if text[start:end].strip():
            yield start,end
        start=end
    if text[start:].strip():
        yield start,len(text)
