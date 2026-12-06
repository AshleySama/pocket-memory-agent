# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Offline upstream FlashRank; a scorer, never another answer generator."""
import hashlib
import json
import logging
import os
import sqlite3
import threading
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import BertWordPieceTokenizer, Tokenizer
from flashrank import Ranker, RerankRequest

from ..performance import metric, span, timed

MODEL = 'ms-marco-MultiBERT-L-12'
TOKENIZER_PROTOCOL = 'original-vocab-bert-wordpiece-v1'
DYNAMIC_BATCH_SIZE = 8


class _LocalRanker(Ranker):
    """Initialize only the attributes used by FlashRank 0.2.10's rerank.

    Uses sequential Rust tokenization (avoiding Rayon 20-thread pool spin) and
    tight per-batch padding without spinning extra ORT graph-rewriter threads.
    """

    def __init__(self, model_dir, tokenizer):
        self.logger = logging.getLogger(__name__)
        self.model_dir = Path(model_dir)
        self.cache_dir = self.model_dir.parent
        self.llm_model = None
        self.tokenizer = tokenizer
        self._dynamic_tokenizer = Tokenizer.from_str(tokenizer.to_str())
        self._dynamic_tokenizer.no_padding()
        model = self.model_dir / 'flashrank-MultiBERT-L12_Q.onnx'
        assert model.is_file(), 'Local reranker absent; no inference-time downloads'
        options = ort.SessionOptions()
        from pocket_memory.hardware_profile import resolve_hardware_profile
        hw = resolve_hardware_profile()
        options.intra_op_num_threads = hw.rerank_threads
        options.inter_op_num_threads = 1
        try:
            self.session = ort.InferenceSession(
                str(model), sess_options=options, providers=list(hw.ort_providers))
        except Exception:
            self.session = ort.InferenceSession(
                str(model), sess_options=options, providers=['CPUExecutionProvider'])
        self._input_names = {item.name for item in self.session.get_inputs()}
        metric('rerank.session_creations')

    def score_texts(self, query, texts, batch_size=DYNAMIC_BATCH_SIZE):
        if not texts:
            return []
        encoded = [self._dynamic_tokenizer.encode(query, text) for text in texts]
        scores = [0.0] * len(texts)
        need_type_ids = 'token_type_ids' in self._input_names
        for start in range(0, len(texts), batch_size):
            idxs = list(range(start, min(len(texts), start + batch_size)))
            max_len = max(len(encoded[i].ids) for i in idxs)
            bsz = len(idxs)
            input_ids = np.zeros((bsz, max_len), dtype=np.int64)
            attention_mask = np.zeros((bsz, max_len), dtype=np.int64)
            token_type_ids = np.zeros((bsz, max_len), dtype=np.int64) if need_type_ids else None
            has_nonzero_type = False
            for row_idx, item_idx in enumerate(idxs):
                enc = encoded[item_idx]
                length = len(enc.ids)
                input_ids[row_idx, :length] = enc.ids
                attention_mask[row_idx, :length] = enc.attention_mask
                if need_type_ids:
                    token_type_ids[row_idx, :length] = enc.type_ids
                    if not has_nonzero_type and any(enc.type_ids):
                        has_nonzero_type = True
            feeds = {'input_ids': input_ids, 'attention_mask': attention_mask}
            if need_type_ids and has_nonzero_type:
                feeds['token_type_ids'] = token_type_ids
            logits = self.session.run(None, feeds)[0]
            if logits.shape[1] == 1:
                batch_scores = 1.0 / (1.0 + np.exp(-logits.flatten()))
            else:
                shifted = logits - np.max(logits, axis=1, keepdims=True)
                exp_logits = np.exp(shifted)
                batch_scores = exp_logits[:, 1] / np.sum(exp_logits, axis=1)
            for item_idx, val in zip(idxs, batch_scores):
                scores[item_idx] = float(val)
        return scores


class Reranker:
    """Runtime-owned scorer and writable cache; no cross-store mutable handles."""

    def __init__(self, model_dir, manifest, cache_dir, model_owner=None):
        self.model_dir = Path(model_dir)
        self.manifest = Path(manifest)
        self.cache_dir = Path(cache_dir)
        self._ranker = None
        self._tokenizer = None
        self._cache = None
        self._manifest_cache = None
        self._mem_scores = {}
        self._lock = threading.RLock()
        self._model_owner = model_owner

    def get_tokenizer(self):
        """Allow evidence token counting without loading the ONNX scorer."""
        if self._model_owner is not None:
            return self._model_owner.get_tokenizer()
        with self._lock:
            if self._tokenizer is None:
                with span('rerank.tokenizer_load'):
                    # tokenizer.json contains an unrelated 30,522-word English
                    # tokenizer. Rebuild from the original 105,879-word vocab.
                    # Preserve physical LF lines: two vocabulary entries contain
                    # Unicode line separators, which str.splitlines would split.
                    config = json.loads((self.model_dir / 'config.json').read_text('utf-8'))
                    tc = json.loads((self.model_dir / 'tokenizer_config.json').read_text('utf-8'))
                    with (self.model_dir / 'vocab.txt').open(encoding='utf-8') as f:
                        vocab = {token.rstrip('\n'): i for i, token in enumerate(f)}
                    assert len(vocab) == config['vocab_size'] and max(vocab.values()) + 1 == len(vocab)
                    tokenizer = BertWordPieceTokenizer(
                        vocab, lowercase=tc['do_lower_case'],
                        strip_accents=tc.get('strip_accents'),
                        handle_chinese_chars=tc['tokenize_chinese_chars'])._tokenizer
                    assert tokenizer.get_vocab() == vocab, 'Tokenizer/model vocabulary mismatch'
                    tokenizer.enable_truncation(max_length=min(512, tc['model_max_length']))
                    tokenizer.enable_padding(pad_id=config['pad_token_id'], pad_token=tc['pad_token'])
                    self._tokenizer = tokenizer
            return self._tokenizer

    def get_ranker(self):
        if self._model_owner is not None:
            return self._model_owner.get_ranker()
        with self._lock:
            if self._ranker is None:
                with span('rerank.model_load'):
                    self._ranker = _LocalRanker(self.model_dir, self.get_tokenizer())
            return self._ranker

    def _read_manifest(self):
        st = self.manifest.stat()
        stamp = (st.st_mtime_ns, st.st_size)
        if self._manifest_cache is None or self._manifest_cache[0] != stamp:
            self._manifest_cache = (stamp, self.manifest.read_text('utf-8'))
        return self._manifest_cache[1]

    def _get_cache(self):
        if self._cache is None:
            with span('rerank.cache_open'):
                cache = sqlite3.connect(self.cache_dir / 'reranker-cache.sqlite', check_same_thread=False)
                try:
                    cache.execute('PRAGMA journal_mode = WAL')
                    cache.execute('PRAGMA synchronous = NORMAL')
                    cache.execute('PRAGMA temp_store = MEMORY')
                    cache.execute('CREATE TABLE IF NOT EXISTS scores (key TEXT PRIMARY KEY, score REAL NOT NULL)')
                except Exception:
                    cache.close()
                    raise
                self._cache = cache
        return self._cache

    @timed('rerank.total')
    def rerank(self, question, passages):
        with self._lock:
            metric('rerank.calls')
            metric('rerank.passages', len(passages))
            if not passages:
                return []
            cache = self._get_cache()
            manifest = self._read_manifest()
            pending_by_key = {}
            pending_order = []
            scores = {}
            keys = {}
            hits = misses = 0
            with span('rerank.sql'):
                for passage in passages:
                    norm_text = passage['text'].strip()
                    key = hashlib.sha256((TOKENIZER_PROTOCOL + '\n' + manifest + '\n' + question + '\n' + norm_text).encode()).hexdigest()
                    keys[passage['id']] = key
                    cached_val = self._mem_scores.get(key)
                    if cached_val is None:
                        row = cache.execute('SELECT score FROM scores WHERE key=?', (key,)).fetchone()
                        if row is not None:
                            cached_val = float(row[0])
                            self._mem_scores[key] = cached_val
                    if cached_val is not None:
                        scores[passage['id']] = cached_val
                        hits += 1
                    else:
                        misses += 1
                        if key not in pending_by_key:
                            pending_by_key[key] = {'text': norm_text, 'ids': [passage['id']]}
                            pending_order.append(key)
                        else:
                            pending_by_key[key]['ids'].append(passage['id'])
            metric('rerank.cache_hits', hits)
            metric('rerank.cache_misses', misses)
            if pending_order:
                ranker = self.get_ranker()
                if isinstance(ranker, _LocalRanker):
                    texts = [pending_by_key[k]['text'] for k in pending_order]
                    metric('rerank.inferred_pairs', len(texts))
                    with span('rerank.inference'):
                        computed = ranker.score_texts(question, texts)
                    with span('rerank.sql'):
                        rows_to_insert = []
                        for key, value in zip(pending_order, computed):
                            self._mem_scores[key] = value
                            rows_to_insert.append((key, value))
                            for pid in pending_by_key[key]['ids']:
                                scores[pid] = value
                        cache.executemany('INSERT OR REPLACE INTO scores VALUES (?,?)', rows_to_insert)
                        cache.commit()
                else:
                    flat_pending = [
                        {'id': key, 'text': pending_by_key[key]['text']}
                        for key in pending_order
                    ]
                    for start in range(0, len(flat_pending), 8):
                        batch = flat_pending[start:start + 8]
                        metric('rerank.inferred_pairs', len(batch))
                        with span('rerank.inference'):
                            result = ranker.rerank(RerankRequest(query=question, passages=batch))
                        with span('rerank.sql'):
                            for item in result:
                                key = item['id']
                                value = float(item['score'])
                                self._mem_scores[key] = value
                                for pid in pending_by_key[key]['ids']:
                                    scores[pid] = value
                                cache.execute('INSERT OR REPLACE INTO scores VALUES (?,?)', (key, value))
                            cache.commit()
            # Sorting the original sequence retains input order for equal scores.
            return sorted([dict(passage, score=scores[passage['id']]) for passage in passages],
                          key=lambda passage: passage['score'], reverse=True)

    def close(self):
        with self._lock:
            if self._cache is not None:
                self._cache.close()
                self._cache = None
            self._ranker = None
            self._tokenizer = None
