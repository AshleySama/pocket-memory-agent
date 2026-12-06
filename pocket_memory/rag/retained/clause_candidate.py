# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Bind list items, individual sentences and ratios to source passages.
Record the clause attribution analysis in the response trace."""
from . import coverage_candidate as v4
from .clause_attribution import reconcile
from .citation_guard import apply_guard
from .literal_list_binding import reconcile as bind_literal_list
from .sentence_binding import bind_single_sentence
from .ratio_evidence import reconcile_ratio
from .table_arithmetic import reconcile_remainder_arithmetic
pilot = v4.pilot
VERSION = 'rag-clause-citation-v2-shadow'


class Candidate(v4.Candidate):
    def ask(self, question):
        response = bind_literal_list(question, super().ask(question), self.notes)
        response = bind_single_sentence(question, response, self.notes)
        response = reconcile_ratio(question, response, self.notes)
        response = reconcile_remainder_arithmetic(question, response)
        result, analysis = reconcile(response, apply_guard, question=question)
        result['trace']['clause_attribution'] = analysis
        return result
