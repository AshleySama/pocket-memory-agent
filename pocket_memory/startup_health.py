"""Bounded startup attestation for released updaters with a 2-second HTTP timeout.

Full hashes are verified before serving. A fast change detector protects the
short handshake; it is NOT a fresh hash verification. SafeUpdater.commit still
verifies every program hash after desktop readiness, before accepting an update.
"""
from pathlib import Path
import os
import stat
import sys
import time
from threading import Lock
# Copyright 2026 AshleySama | SPDX-License-Identifier: Apache-2.0

def runtime_stamp(root):
    from .safe_update import _no_links
    root = Path(root)
    _no_links(root)
    result = []

    def record(path):
        info = path.lstat()
        if (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400
                or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1)):
            raise ValueError('Unsafe startup runtime path')
        if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
            raise ValueError('Unexpected startup runtime file type')
        result.append((path.relative_to(root).as_posix(), info.st_mode, info.st_dev,
                       info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns))
        return stat.S_ISDIR(info.st_mode)

    record(root / 'PocketMemory.exe')
    receipt = root / '.pocket-memory-update' / 'installed.json'
    _no_links(receipt.parent)
    if receipt.exists():
        record(receipt)
    else:
        result.append(('.pocket-memory-update/installed.json', 'missing'))
    pending = [root / '_internal']
    while pending:
        folder = pending.pop()
        if not record(folder):
            raise ValueError('Runtime directory changed type')
        with os.scandir(folder) as entries:
            for entry in entries:
                path = Path(entry.path)
                if entry.is_dir(follow_symlinks=False):
                    # record() rejects junctions before they can be traversed.
                    pending.append(path)
                else:
                    record(path)
    return tuple(sorted(result))


class StartupHealthProof:
    """One launch, fixed baseline, no self-refresh after any observed change."""
    def __init__(self, root=None, *, lifetime=180.0):
        self.root = Path(root) if root is not None else (
            Path(sys.executable).parent if getattr(sys, 'frozen', False) else None)
        self.deadline = time.monotonic() + lifetime
        self._lock = Lock()
        self.invalid = False
        self.diagnostic = None
        self.before = runtime_stamp(self.root) if self.root is not None else None

    def seal(self, diagnostic):
        with self._lock:
            self.diagnostic = dict(diagnostic)
            if self.root is not None and runtime_stamp(self.root) != self.before:
                self.invalid = True
        return self

    def status(self):
        with self._lock:
            return self._status_locked()

    def _status_locked(self):
        from .safe_update import UpdateError
        try:
            self.invalid = (self.invalid or self.diagnostic is None
                            or time.monotonic() > self.deadline
                            or (self.root is not None and runtime_stamp(self.root) != self.before))
        except (OSError, ValueError, UpdateError):
            self.invalid = True
        if self.invalid:
            return {'status': 'integrity_changed', 'verification': 'startup_attestation_invalid',
                    'message': '启动验收期间安装状态改变、不可读或证明已过期；本次更新不能确认成功。'}
        return dict(self.diagnostic, verification='startup_hashes_then_unchanged_metadata')
