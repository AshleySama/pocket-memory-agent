# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Live application boundary for the retained RAG protocol.

Evidence snapshots are disposable; user data and model ownership stay with the
normal application. No evaluation corpus, history directory or answer cache is
used here.
"""
from pocket_memory.rag.performance import timed, span, metric, snapshot as performance_snapshot
import copy
import logging
import threading
import time
from collections import OrderedDict
from contextlib import nullcontext

from .clarification import clarification_sources
from .intent import IntentResult
from .ask_scope import AskScope, resolve_ask_scope

logger = logging.getLogger(__name__)


class DeferredModelUnavailable(RuntimeError):
    """A retained request needs generation but its host model is unavailable."""


def public_source(source, store):
    out = copy.deepcopy(source)
    out.pop('prompt_block', None)
    kind, ident = out.get('source_type', 'note'), out.get('source_id')
    if kind == 'note' and isinstance(ident, int):
        note = store.get_note(ident)
        out.update(id=ident, source_id=ident, source_type='note',
                   parent_note_id=note.parent_note_id, note_id=ident,
                   url=f'/api/notes/{ident}', tab_name=note.tab_name)
    elif kind == 'document':
        chunk = out.get('chunk_id')
        suffix = f'?chunk_id={chunk}' if isinstance(chunk, int) else ''
        out.update(id=ident, url=f'/api/documents/{ident}/file{suffix}', source_type='document')
    out.setdefault('excerpt', out.get('evidence', ''))
    out.setdefault('reason', '本地原文证据')
    out.setdefault('location', '原文')
    out.setdefault('matched_terms', [])
    out.setdefault('evidence_locations', [out['location']])
    out.setdefault('evidence_count', 1)
    return out


class LiveRagPipeline:
    def __init__(self, formal, engine, candidate_factory=None, before_refresh=None):
        self.formal, self.store, self.native = formal, formal.store, engine
        self.embedding_service = formal.embedding_service
        self.local = threading.local()
        self._candidate = None
        self._candidates = OrderedDict()
        self._resource_context = None
        self.ask_scope = AskScope()
        self._revision = None
        self._model_identity = None
        self._factory = candidate_factory
        self.before_refresh = before_refresh
        self.last = None

    def __getattr__(self, key):
        return getattr(self.formal, key)

    def invalidate(self, reason='explicit'):
        metric('snapshot.invalidate.' + reason)
        for candidate in self._candidates.values():
            candidate.close()
        if self._candidate is not None and self._candidate not in self._candidates.values():
            self._candidate.close()
        self._candidates.clear()
        self._candidate = None
        self._revision = None
        self._model_identity = None

    def close(self):
        self.invalidate('close')
        if self._resource_context is not None:
            self._resource_context.close()
            self._resource_context = None

    @timed('snapshot.refresh')
    def _refresh(self, ask_scope=None):
        if self.before_refresh is not None:
            with span("snapshot.extraction_wait"):
                self.before_refresh()
        drain = getattr(self.embedding_service, 'drain', None)
        with span("snapshot.embedding_wait"):
            drained = drain(timeout=30) if callable(drain) else True
        if not drained:
            raise ValueError('资料索引仍在更新，请稍后再提问。')
        errors = getattr(self.embedding_service, 'index_errors', None)
        if callable(errors) and errors():
            raise ValueError('部分资料索引未完成，请重试整理或重新启动后再提问，避免引用旧内容。')
        with span("snapshot.revision_sql"):
            revision = self.store.source_revision()
        # Refresh family membership after pending extraction/indexing writes.
        # A deleted selection fails closed rather than turning into all-data QA.
        requested = ask_scope or AskScope()
        self.ask_scope = resolve_ask_scope(self.store, dict(mode=requested.mode,
            note_ids=list(requested.note_ids), document_ids=list(requested.document_ids)))
        scope_key = self.ask_scope.key
        model_identity = (str(getattr(self.native, 'model_path', '')),
                          getattr(self.native, 'n_ctx', None),
                          str(getattr(self.native, 'active_engine_identity', 'local')))
        if revision != self._revision or model_identity != self._model_identity:
            reason = ('empty' if self._revision is None else
                      'revision' if revision != self._revision else 'model')
            metric('snapshot.rebuild.' + reason)
            if self._revision is not None:
                for position, label in enumerate(('library_epoch', 'connection_writes', 'external_commit')):
                    if revision[position] != self._revision[position]:
                        metric('snapshot.revision_changed.' + label)
            old_model_identity = self._model_identity
            self.invalidate(reason)
            if (self._resource_context is not None and
                    (self._resource_context.cache_dir.parent != self.store.data_dir.resolve()
                     or model_identity != old_model_identity)):
                self._resource_context.close()
                self._resource_context = None
            self._revision = revision
            self._model_identity = model_identity
        if scope_key not in self._candidates:
            if self._factory is None:
                from .retained.context import RuntimeContext
                from .retained.candidate import Candidate
                factory = Candidate
                if self._resource_context is None:
                    self._resource_context = RuntimeContext(self.store, self.embedding_service, self.native)
                cache_dir = self._resource_context.cache_dir
                if self.ask_scope.restricted:
                    cache_dir = cache_dir / 'scopes' / scope_key
                context = RuntimeContext(self.store, self.embedding_service, self.native,
                    cache_dir=cache_dir, ask_scope=self.ask_scope,
                    reranker_owner=self._resource_context.reranker)
            else:
                factory, context = self._factory, self
            # Background OCR/AI may still write while the snapshot is built.
            # Reject that request instead of combining different revisions.
            self._candidate = factory(context)
            if revision != self.store.source_revision():
                self.invalidate('changed_during_build')
                raise ValueError('资料刚刚更新，请重新提问以使用最新内容。')
            self._candidates[scope_key] = self._candidate
            # At most three immutable snapshots. Candidate eviction releases
            # local caches; the shared 4B engine and reranker model stay loaded.
            while len(self._candidates) > 3:
                _, expired = self._candidates.popitem(last=False)
                expired.close()
        else:
            self._candidate = self._candidates[scope_key]
            self._candidates.move_to_end(scope_key)
            metric('snapshot.reused')
        return self._candidate

    @timed('evidence.route')
    def route(self, question, engine=None, **kwargs):
        self.local.response = None
        intent = kwargs.get('intent')
        ask_scope = kwargs.get('ask_scope') or AskScope()
        if intent and intent.type == 'stats':
            if ask_scope.restricted:
                return IntentResult(kind='clarification', empty_answer='当前所选范围暂不支持统计，请切换到全部资料后再统计。')
            kwargs.pop('ask_scope', None)
            return self.formal.route(question, engine, **kwargs)
        question = kwargs.get('evidence_question') or question
        refresh_started = time.perf_counter()
        candidate = self._refresh(ask_scope)
        refresh_seconds = time.perf_counter() - refresh_started
        if hasattr(candidate, 'nodes') and not candidate.nodes:
            return IntentResult(kind='qa', empty_answer='当前资料库没有可检索的文字，请添加笔记或导入资料后再提问。',
                                diagnostics={'schema_version': 1, 'integration': 'retained-development',
                                             'candidate': {'prepared_mode': 'empty_library'}})
        started = time.perf_counter()
        prepare_direct = getattr(candidate, 'prepare_direct', None)
        prepared = prepare_direct(question) if callable(prepare_direct) else None
        if prepared is None and callable(prepare_direct) and hasattr(candidate, 'bridge'):
            from .retained.title_reading import whole_title
            prepared = whole_title(question, candidate)
            if prepared is None:
                from .retained.deadline_binding import literal_deadline_pair
                prepared = literal_deadline_pair(question, candidate)
            if prepared is not None:
                candidate.bound_prepared = (question, prepared)
        if prepared is None:
            # Deterministic records do not need GGUF weights. Keep the existing
            # availability error and session ownership for model-backed work.
            if not self.native.available:
                raise DeferredModelUnavailable(self.native.unavailable_reason)
            session = getattr(self.native, 'session', None)
            with session() if callable(session) else nullcontext():
                prepared = candidate.stage(question)
                from .retained.deadline_binding import guide_ambiguous_action
                guide_ambiguous_action(question, prepared, candidate)
        sources = candidate.evidence_registry.stage(prepared)
        self._check_scope_sources(sources)
        self.local.question, self.local.prepared = question, prepared
        self.local.sources, self.local.revision = sources, self._revision
        self.last = dict(question=question, prepared_mode=prepared['mode'],
                         preparation_seconds=time.perf_counter() - started,
                         snapshot_seconds=refresh_seconds)
        # Retain timings only; never log private questions or source text here.
        self.local.performance = {k: v for k, v in self.last.items() if k != 'question'}
        logger.info('retained preparation: %s', self.local.performance)
        return IntentResult(kind='qa', chunks=[{'candidate': True}], prompt_override=question,
                            diagnostics={'schema_version': 1, 'integration': 'retained-development',
                                         'candidate': self.last})

    def _check_scope_sources(self, sources):
        """Defense in depth; retrieval and original units are already scoped."""
        if self.ask_scope.restricted and any(not self.ask_scope.permits(
                source.get('source_type', 'note'), source.get('source_id')) for source in sources):
            raise RuntimeError('Evidence escaped the selected request scope')

    def source_payloads(self, question, chunks):
        if not chunks or not chunks[0].get('candidate'):
            return self.formal.source_payloads(question, chunks)
        return [public_source(s, self.store) for s in self.local.sources]

    def contexts(self, chunks, sources=None):
        if chunks and chunks[0].get('candidate'):
            return [{'title': 'retained prepared context', 'text': '', 'candidate_prepared': True}]
        return self.formal.contexts(chunks, sources)

    @timed('answer.total')
    def answer(self, question):
        if question != self.local.question:
            raise RuntimeError('Prepared evidence belongs to another request')
        started = time.perf_counter()
        if self.local.prepared.get('direct_record_response') is not None:
            response = self._candidate.ask(question)
        else:
            session = getattr(self.native, 'session', None)
            with session() if callable(session) else nullcontext():
                if 'deadline_selection' in self.local.prepared:
                    from .retained.deadline_binding import selected_answer
                    prepared = self._candidate.prepare(question)
                    response = self._candidate.evidence_registry.finish(selected_answer(prepared, self.native))
                else:
                    response = self._candidate.ask(question)
                from .retained.deadline_binding import restore, missing_prerequisite
                response = restore(question, response, getattr(self._candidate, 'notes', {}))
                response = missing_prerequisite(question, response, getattr(self._candidate, 'notes', {}))
                from .retained.reading_contract import consistent_decision, reconcile_answer_consistency
                response['answer'] = consistent_decision(question, response['answer'])
                response = reconcile_answer_consistency(question, response)
                if response.get('trace', {}).get('consistency_reconciled') and response.get('provided_sources'):
                    response = self._candidate.evidence_registry.finish(response)
                from .claim_locations import attach
                with span('citation.claim_location_check'):
                    attach(question, response, self.store, self.native)
                from .decision_receipts import apply as check_decision
                with span('answer.check_decision_reading'):
                    check_decision(question,response,self.store,self.native)
        if self.local.revision != self.store.source_revision():
            response = {'answer': '资料在回答期间发生了更新，请重新提问以使用最新内容。', 'sources': []}
            self.invalidate('changed_during_answer')
        response['clarification_sources'] = clarification_sources(question, response)
        self._check_scope_sources(response.get('sources', []))
        self._check_scope_sources(response.get('clarification_sources', []))
        performance = dict(getattr(self.local, 'performance', {}),
                           answer_seconds=time.perf_counter() - started)
        performance['detail'] = performance_snapshot()
        response.setdefault('trace', {})['performance'] = performance
        logger.info('retained answer timing: %s', performance)
        self.local.response = response
        return response['answer']

    def clarification_source_payloads(self):
        response = getattr(self.local, 'response', None) or {}
        references = []
        for source in response.get('clarification_sources', []):
            public = public_source(source, self.store)
            if public.get('source_type') == 'note' and public.get('parent_note_id') is not None:
                public['url'] = f'/api/notes/{public["parent_note_id"]}?tab_id={public["source_id"]}'
            references.append(public)
        return references

    def context_passage_payloads(self):
        response = getattr(self.local, 'response', None) or {}
        return copy.deepcopy(response.get('context_passages', []))

    def enforce_answer_contract(self, question, answer, sources):
        response = getattr(self.local, 'response', None)
        if response is None:
            return self.formal.enforce_answer_contract(question, answer, sources)
        if answer != response['answer']:
            raise RuntimeError('The retained answer was modified outside its contract')
        from .citation_display import presentation
        # Both routes already carry validated literal ranges for navigation.
        direct = (self.local.prepared.get('direct_record_response') is not None
                  or 'paired_catalog' in self.local.prepared or 'register_catalog' in self.local.prepared)
        output = []
        all_final_sources = response.get('sources', [])
        for source in all_final_sources:
            public = public_source(source, self.store)
            public.update(presentation(source, answer, direct=direct, store=self.store, question=question, all_sources=all_final_sources))
            if not direct and (not public.get('display_spans') or public.get('display_partial_focus')) and source.get('claim_focus_records'):
                from .claim_locations import presentation_fields
                extra_fields = presentation_fields(source, answer, self.store)
                if extra_fields.get('display_spans'):
                    merged = {(s.get('field'), s['char_start'], s['char_end_exclusive']): s
                              for s in [*(public.get('display_spans') or ()), *extra_fields['display_spans']]}
                    ordered = [merged[k] for k in sorted(merged)]
                    public.update(extra_fields, display_spans=ordered,
                                  display_evidence='\n'.join(s['quote'] for s in ordered),
                                  display_evidence_count=len(ordered))
            if not direct and (not public.get('display_spans') or public.get('display_partial_focus')):
                from .answer_anchor import presentation as answer_anchor
                extra_anchor = answer_anchor(question, answer, source, self.store)
                if extra_anchor.get('display_spans'):
                    merged = {(s.get('field'), s['char_start'], s['char_end_exclusive']): s
                              for s in [*(public.get('display_spans') or ()), *extra_anchor['display_spans']]}
                    ordered = [merged[k] for k in sorted(merged)]
                    public.update(extra_anchor, display_spans=ordered,
                                  display_evidence='\n'.join(s['quote'] for s in ordered),
                                  display_evidence_count=len(ordered))
            elif not direct and ('“' in answer or '「' in answer):
                from .answer_anchor import fill_quoted_location
                public.update(fill_quoted_location(question, answer, source, public, self.store))
            if not direct:
                from .markdown_table_spans import (
                    locate_document_table_spans,
                    locate_markdown_table_spans,
                    parse_document_kv_tables,
                )
                from .ledger_semantics import (
                    locate_cross_table_inventory_spans,
                    locate_document_quota_rule_spans,
                )
                inv_span_fields = locate_cross_table_inventory_spans(
                    question, answer, source, all_final_sources, self.store
                )
                if inv_span_fields is not None:
                    public.update(inv_span_fields)
                elif public.get('source_type') == 'document':
                    if parse_document_kv_tables(source.get('evidence', '')) or not public.get('display_spans'):
                        tbl_doc_fields = locate_document_table_spans(question, answer, source, self.store)
                        if tbl_doc_fields.get('display_spans') or not public.get('display_spans'):
                            public.update(tbl_doc_fields)
                    rule_fields = locate_document_quota_rule_spans(
                        question, answer, source, response.get('sources', []), self.store
                    )
                    if rule_fields.get('display_spans'):
                        ordered = sorted(rule_fields['display_spans'], key=lambda s: s['char_start'])
                        public.update(
                            display_spans=ordered,
                            display_document_spans=ordered,
                            display_evidence='\n'.join(s['quote'] for s in ordered),
                            display_evidence_count=len(ordered),
                            display_evidence_kind='verified_quota_rule_focus',
                            display_partial_focus=False,
                        )
                elif public.get('source_type') == 'note':
                    tbl_fields = locate_markdown_table_spans(question, answer, source, self.store)
                    if tbl_fields.get('display_spans'):
                        if public.get('display_spans'):
                            merged = {
                                (s.get('field'), s['char_start'], s['char_end_exclusive']): s
                                for s in [*public['display_spans'], *tbl_fields['display_spans']]
                            }
                            ordered = [merged[k] for k in sorted(merged)]
                            public.update(
                                display_spans=ordered,
                                display_evidence='\n'.join(s['quote'] for s in ordered),
                                display_evidence_count=len(ordered),
                                display_partial_focus=False,
                            )
                        else:
                            public.update(tbl_fields)
            public.pop('claim_focus_records', None)
            output.append(public)
        return answer, output


class LiveCandidateEngine:
    def __init__(self, native, pipeline):
        self.native, self.pipeline = native, pipeline

    def __getattr__(self, key):
        return getattr(self.native, key)

    def context_pack_diagnostics(self, question, contexts):
        if contexts and contexts[0].get('candidate_prepared'):
            return {'protocol': 'retained exact staged messages; no repacking'}
        return self.native.context_pack_diagnostics(question, contexts)

    def answer(self, question, contexts, history=None):
        if contexts and contexts[0].get('candidate_prepared'):
            return self.pipeline.answer(question)
        return self.native.answer(question, contexts, history=history)

    def answer_stream(self, question, contexts, history=None):
        if contexts and contexts[0].get('candidate_prepared'):
            yield self.pipeline.answer(question)
        else:
            yield from self.native.answer_stream(question, contexts, history=history)

    def _clean_answer(self, text):
        response = getattr(self.pipeline.local, 'response', None)
        return text if response is not None else self.native._clean_answer(text)
