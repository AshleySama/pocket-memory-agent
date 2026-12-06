"""Local stage receipts, not claims about why an external file disappeared."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import time
from .safe_update import _no_links
# Copyright 2026 AshleySama | SPDX-License-Identifier: Apache-2.0
STAGES = frozenset({'download', 'extract', 'preflight', 'executor_stage', 'worker_launch',
                    'handoff_verify', 'worker_ready', 'go', 'waiting_exit',
                    'apply', 'health_check', 'desktop_check', 'commit', 'rollback'})


_hash_io = ContextVar('update_hash_io', default=None)


def file_hashed(byte_count):
    """Count completed file digests within this stage; no extra filesystem access."""
    counts = _hash_io.get()
    if counts is not None:
        counts['hashed_files'] += 1
        counts['hashed_bytes'] += byte_count


def record(work, actor, stage, state, **details):
    if actor not in {'host', 'worker'} or stage not in STAGES or state not in {'started', 'completed', 'failed'}:
        raise ValueError('Unknown update trace event')
    value = dict(time_utc=datetime.now(timezone.utc).isoformat(), stage=stage, state=state)
    # No paths, user content, tokens, or arbitrary exception strings.
    for key in ('failure_code', 'elapsed_ms', 'hashed_files', 'hashed_bytes'):
        if key in details:
            value[key] = details[key]
    try:
        path = work / ('update-stages-' + actor + '.jsonl')
        _no_links(path)
        with path.open('a', encoding='utf8') as handle:
            handle.write(json.dumps(value, ensure_ascii=False) + '\n')
            handle.flush()
    except Exception:
        # Preserve the original validation error; a missing trace is not success.
        logging.getLogger(__name__).warning('Could not record update stage', exc_info=True)


@contextmanager
def stage(work, actor, name):
    record(work, actor, name, 'started')
    started = time.monotonic()
    counts = {'hashed_files': 0, 'hashed_bytes': 0}
    token = _hash_io.set(counts)
    try:
        yield
    except Exception as exc:
        from .update_failure import from_exception
        record(work, actor, name, 'failed', failure_code=from_exception(exc, 'verify')['code'],
               elapsed_ms=round((time.monotonic() - started) * 1000), **counts)
        raise
    else:
        record(work, actor, name, 'completed', elapsed_ms=round((time.monotonic() - started) * 1000), **counts)
    finally:
        _hash_io.reset(token)
