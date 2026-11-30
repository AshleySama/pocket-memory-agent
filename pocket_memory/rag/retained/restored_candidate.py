# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Generate one answer from ranked passages and validate its citations."""
from . import pilot
from .citation_guard import apply_guard


class Candidate(pilot.Candidate):
    def __init__(self, context):
        super().__init__(context, round_number=2)

    def ask(self, question):
        return apply_guard(super().ask(question), repair_callback=None)
