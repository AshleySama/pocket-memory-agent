# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

"""Application-owned update checks and downloads. No user-selected URLs or paths.

Only the verified installed executor is used. Downloaded code is never used as an update
hook. The HTTPS feed is a trusted publisher boundary, not a signed-feed scheme.
Source checkouts can preview availability but cannot install or exit the app.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

from pocket_memory.safe_update import (MANIFEST_NAME, SafeUpdater, UpdateError,
    _absolute, _atomic_json, _hash, _no_links, _overlap, _read_json, _relative, _verify,
    is_program_path, validate_manifest, verify_program_source)
from pocket_memory.version import APP_VERSION
from pocket_memory import update_failure
from pocket_memory.update_trace import stage as trace_stage
from pocket_memory.safe_update import UpdateValidationError
from pocket_memory.update_component import (WORKER_RELATIVE_PATH, inspect_installed_worker,
                                            recovery_guidance, component_error)


TRUSTED_HOST = "download-files-1312623621.cos.ap-beijing.myqcloud.com"
# Old 1.0.13/1.0.14 clients cannot consume worker-free v2 manifests. Keep their
# feed intact; a future v2 full installation subscribes to this separate channel.
FEED_URL = f"https://{TRUSTED_HOST}/PocketMemory-update-v2.json"
MAX_FEED_BYTES = 64 * 1024
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_EXPANDED_BYTES = 3 * 1024 * 1024 * 1024
MAX_ARCHIVE_FILES = 40000
_HASH_PATTERN = re.compile(r"^[0-9a-f]{64}$")
logger = logging.getLogger(__name__)


class UpdateFeedUnavailable(UpdateError):
    """A transient feed-access failure, distinct from metadata/install validation."""


def version_key(value: str) -> tuple:
    if not isinstance(value, str) or len(value) > 100:
        raise UpdateError("更新版本号无效。")
    match = re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-([0-9A-Za-z.-]+))?(?:\+([0-9A-Za-z.-]+))?", value)
    if not match:
        raise UpdateError("更新版本号必须为有效的 SemVer。")
    identifiers = []
    for part in (match[4] or "").split(".") if match[4] else []:
        if not part or (part.isdigit() and len(part) > 1 and part.startswith("0")):
            raise UpdateError("更新预发布版本号无效。")
        identifiers.append((0, int(part)) if part.isdigit() else (1, part))
    if match[5] and any(not part for part in match[5].split(".")):
        raise UpdateError("更新构建版本号无效。")
    return (*map(int, match.group(1, 2, 3)), 1 if not match[4] else 0, tuple(identifiers))


def trusted_url(url: str, *, package=False) -> str:
    if not isinstance(url, str) or len(url) > 2048:
        raise UpdateError("更新地址无效。")
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != TRUSTED_HOST
            or parsed.username or parsed.password or parsed.query or parsed.fragment):
        raise UpdateError("更新地址必须使用官方发布域名和 HTTPS。")
    decoded = urllib.parse.unquote(parsed.path)
    _relative(decoded.lstrip("/"))
    if not parsed.path.startswith("/") or parsed.path.startswith("//") or "%" in decoded:
        raise UpdateError("更新地址路径无效。")
    if package and (not decoded.startswith("/PocketMemory-") or not decoded.endswith(".zip")):
        raise UpdateError("更新包必须使用 PocketMemory- 开头的 ZIP 发布路径。")
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise UpdateError("发布地址发生重定向，已停止更新以保护下载来源。")


def _open_https(url):
    trusted_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "PocketMemory-Updater/1", "Accept-Encoding": "identity"})
    return urllib.request.build_opener(_NoRedirect()).open(request, timeout=30)


def _json_bytes(raw: bytes) -> dict:
    def pairs(items):
        value = {}
        for key, item in items:
            if key in value:
                raise UpdateError("更新元数据包含重复字段。")
            value[key] = item
        return value
    try:
        value = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs)
    except (ValueError, UnicodeError) as exc:
        raise UpdateError("更新元数据不是有效 JSON。") from exc
    if not isinstance(value, dict):
        raise UpdateError("更新元数据根节点必须为对象。")
    return value


def validate_feed(value: dict) -> dict:
    base = {"schema_version", "app_id", "published"}
    if (value.get("schema_version") != 1 or type(value.get("schema_version")) is not int
            or value.get("app_id") != "pocket-memory" or type(value.get("published")) is not bool):
        raise UpdateError("发布清单不属于受支持的 Pocket Memory 更新。")
    if not value["published"]:
        if set(value) != base:
            raise UpdateError("未发布清单不能声明可下载版本。")
        return value
    if set(value) != base | {"version", "package", "notes"}:
        raise UpdateError("发布清单字段不完整或包含不支持的操作。")
    version_key(value["version"])
    package = value["package"]
    if not isinstance(package, dict) or set(package) != {"url", "size", "sha256"}:
        raise UpdateError("发布清单缺少完整的程序包校验信息。")
    trusted_url(package["url"], package=True)
    if type(package["size"]) is not int or not 0 < package["size"] <= MAX_ARCHIVE_BYTES:
        raise UpdateError("程序更新包大小超出允许范围。")
    if not isinstance(package["sha256"], str) or not _HASH_PATTERN.fullmatch(package["sha256"]):
        raise UpdateError("程序更新包 SHA-256 无效。")
    if not isinstance(value["notes"], str) or len(value["notes"]) > 12000:
        raise UpdateError("更新说明无效。")
    return value


def fetch_feed() -> dict:
    try:
        with _open_https(FEED_URL) as response:
            raw = response.read(MAX_FEED_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"schema_version": 1, "app_id": "pocket-memory", "published": False}
        raise UpdateFeedUnavailable("暂时无法连接发布服务器。") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ssl.SSLError):
            raise UpdateValidationError("无法验证更新服务器的安全连接。", 'tls_validation_failed') from exc
        raise UpdateFeedUnavailable("暂时无法连接发布服务器。") from exc
    except ssl.SSLError as exc:
        raise UpdateValidationError("无法验证更新服务器的安全连接。", 'tls_validation_failed') from exc
    except (TimeoutError, ConnectionError, OSError) as exc:
        raise UpdateFeedUnavailable("暂时无法连接发布服务器。") from exc
    if len(raw) > MAX_FEED_BYTES:
        raise UpdateError("发布清单过大。")
    return validate_feed(_json_bytes(raw))


def download_package(package: dict, destination: Path, progress=lambda done, total: None) -> None:
    trusted_url(package["url"], package=True)
    _no_links(destination)
    if destination.exists():
        raise UpdateError("更新下载目标已存在。")
    digest, count = hashlib.sha256(), 0
    with _open_https(package["url"]) as response, destination.open("xb") as writer:
        while True:
            block = response.read(min(1024 * 1024, package["size"] - count + 1))
            if not block:
                break
            count += len(block)
            if count > package["size"] or count > MAX_ARCHIVE_BYTES:
                raise UpdateError("下载内容超过发布声明大小，已停止。")
            writer.write(block)
            digest.update(block)
            progress(count, package["size"])
        writer.flush()
        os.fsync(writer.fileno())
    if count != package["size"] or digest.hexdigest() != package["sha256"]:
        raise UpdateValidationError("程序包下载不完整或校验失败，原程序未改动。", 'integrity_mismatch')


def extract_update_archive(archive: Path, destination: Path, expected_version: str) -> dict:
    """Validate the whole ZIP directory and manifest before extracting any file."""
    _no_links(archive)
    _no_links(destination)
    if destination.exists():
        raise UpdateError("更新解压目录必须为全新目录。")
    with zipfile.ZipFile(archive) as bundle:
        infos = bundle.infolist()
        if not infos or len(infos) > MAX_ARCHIVE_FILES:
            raise UpdateError("更新包文件数量超出允许范围。")
        paths, total, seen, spellings, files_seen = {}, 0, set(), {}, set()
        for info in infos:
            if info.orig_filename != info.filename:
                raise UpdateError("更新包包含被截断的路径。")
            rel = _relative(info.filename.rstrip("/"))
            mode = (info.external_attr >> 16) & 0xFFFF
            kind = stat.S_IFMT(mode)
            if (kind not in (0, stat.S_IFREG, stat.S_IFDIR)
                    or info.flag_bits & 1
                    or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)):
                raise UpdateError("更新包包含链接、加密文件或不支持的压缩类型。")
            if rel.casefold() in seen:
                raise UpdateError("更新包包含重复或大小写冲突路径。")
            seen.add(rel.casefold())
            parts = rel.split("/")
            for length in range(1, len(parts) + 1):
                prefix = "/".join(parts[:length])
                previous = spellings.setdefault(prefix.casefold(), prefix)
                if previous != prefix or (length < len(parts) and prefix.casefold() in files_seen):
                    raise UpdateError("更新包包含父目录拼写或文件/目录冲突。")
            if not info.is_dir():
                if any(key.startswith(rel.casefold() + "/") for key in spellings):
                    raise UpdateError("更新包文件与目录发生冲突。")
                files_seen.add(rel.casefold())
            if info.file_size > MAX_EXPANDED_BYTES or (info.file_size > 1024 * 1024 and info.file_size > max(1, info.compress_size) * 300):
                raise UpdateError("更新包压缩比或文件大小异常。")
            total += info.file_size
            if total > MAX_EXPANDED_BYTES:
                raise UpdateError("更新包展开大小超出允许范围。")
            if not info.is_dir():
                paths[rel] = info
        manifests = [path for path in paths if path == MANIFEST_NAME or path.count("/") == 1 and path.endswith("/" + MANIFEST_NAME)]
        if len(manifests) != 1:
            raise UpdateError("更新包必须含唯一程序更新清单。")
        manifest_path = manifests[0]
        prefix = manifest_path[:-len(MANIFEST_NAME)]
        if prefix and any(not path.startswith(prefix) for path in paths):
            raise UpdateError("更新包含混杂的顶层目录。")
        relative = {path[len(prefix):]: info for path, info in paths.items()}
        manifest_info = relative[MANIFEST_NAME]
        if manifest_info.file_size > 2 * 1024 * 1024:
            raise UpdateError("程序文件清单过大。")
        manifest = validate_manifest(_json_bytes(bundle.read(manifest_info)))
        if manifest["version"] != expected_version:
            raise UpdateError("程序包版本与发布清单不一致。")
        expected = {"payload/" + item["path"]: item for item in manifest["files"]}
        # Backward-compatible documentation/manual helper is ignored, never run.
        ignored = {"PocketMemoryUpdate.exe", "更新说明.txt", "README.txt"}
        if set(relative) - {MANIFEST_NAME} - ignored != set(expected):
            raise UpdateValidationError("程序包文件与允许的更新清单不一致。", 'inventory_mismatch')
        for path, item in expected.items():
            if not is_program_path(item["path"]) or item["path"].lower().endswith(".gguf"):
                raise UpdateError("应用内更新只接收程序文件，不能安装模型包。")
            if relative[path].file_size != item["size"]:
                raise UpdateError("程序包文件大小与清单不一致。")
        if shutil.disk_usage(destination.parent).free < total + archive.stat().st_size + 1024 * 1024:
            raise UpdateError("临时磁盘空间不足。")
        destination.mkdir()
        _atomic_json(destination / MANIFEST_NAME, manifest)
        for path, item in expected.items():
            target = destination / path
            target.parent.mkdir(parents=True, exist_ok=True)
            count = 0
            with bundle.open(relative[path]) as reader, target.open("xb") as writer:
                while True:
                    block = reader.read(min(1024 * 1024, item["size"] - count + 1))
                    if not block:
                        break
                    count += len(block)
                    if count > item["size"]:
                        raise UpdateError("解压内容超过文件声明大小。")
                    writer.write(block)
            _verify(target, item)
    return manifest


def worker_identity_matches(pid: int, launched_pid: int, executable: Path) -> bool:
    """Account for a onefile bootloader parent, without trusting JSON ancestry."""
    if type(pid) is not int or pid <= 0:
        return False
    if pid == launched_pid:
        return True  # The still-running process returned by our own Popen.
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
                    ("pid", wintypes.DWORD), ("heap", ctypes.c_size_t), ("module", wintypes.DWORD),
                    ("threads", wintypes.DWORD), ("parent", wintypes.DWORD), ("priority", wintypes.LONG),
                    ("flags", wintypes.DWORD), ("name", wintypes.WCHAR * 260)]
    kernel.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(Entry)]
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        return False
    parent_matches = False
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(entry)
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            if entry.pid == pid:
                parent_matches = entry.parent == launched_pid
                break
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    if not parent_matches:
        return False
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        size = wintypes.DWORD(32768)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return False
        try:
            return _absolute(buffer.value) == _absolute(executable)
        except (OSError, UpdateError):
            return False
    finally:
        kernel.CloseHandle(handle)


def wait_for_worker_ready(worker, ready: Path, token: str, executable: Path, *, timeout=15.0):
    """Read the atomic receipt without treating a transient Windows lock as failure.

    Only receipt visibility/read access is retried. Invalid data, tokens and
    process identities never authorize go.json or application shutdown.
    The deadline must remain below the installed worker's 20-second go wait.
    """
    deadline = time.monotonic() + timeout
    last_access_error = None
    while time.monotonic() < deadline:
        if worker.poll() is not None:
            raise UpdateError("自动更新组件未能启动；原程序仍保留。")
        try:
            _no_links(ready)
            with ready.open("rb") as handle:
                raw = handle.read(4097)
        except FileNotFoundError:
            # The atomic writer has not published the receipt yet.
            pass
        except PermissionError as exc:
            # Windows rename/scanner handles may deny reads briefly even
            # after the final name is visible. Do not relax file permissions.
            last_access_error = exc
        else:
            last_access_error = None
            if len(raw) > 4096:
                raise UpdateError("自动更新组件的准备信息过大；原程序未替换。")
            payload = _json_bytes(raw)
            if (payload.get("token") == token
                    and worker_identity_matches(payload.get("pid"), worker.pid, executable)):
                return
        time.sleep(0.1)
    if last_access_error is not None:
        logger.warning("Update readiness receipt remained unreadable: %s", ready,
                       exc_info=(type(last_access_error), last_access_error, last_access_error.__traceback__))
        raise UpdateValidationError("更新准备文件持续无法读取，可能被占用或受权限限制；已停止，请保留诊断记录。", 'unreadable') from last_access_error
    raise UpdateError("自动更新组件准备超时；原程序未替换。")


class AppUpdateService:
    def __init__(self, config, data_dir: Path, *, server_port: int, exit_callback, current_version: str = APP_VERSION,
                 background_startup_integrity: bool = False):
        self.config = config
        self.data_dir = _absolute(data_dir)
        self.port = int(server_port)
        self.exit_callback = exit_callback
        version_key(current_version)
        self.current_version = current_version
        self.preview = not getattr(sys, "frozen", False)
        self.executable = os.path.abspath(sys.executable)
        self.install = _absolute(Path(sys.executable).parent) if not self.preview else None
        self._lock = threading.RLock()
        self._offer = None
        self._busy = False
        self._startup_integrity_pending = False
        self._check_after_integrity = False
        self._desktop_transaction = None
        self._desktop_started_at = None
        self._settled_desktop_transaction = None
        self._phase = 'startup'
        self._failure = None
        self._hold_path = None
        self._state = {"state": "preview" if self.preview else "idle", "current_version": current_version,
                       "preview": self.preview, "can_update": False, "has_update": False,
                       "message": "" if self.preview else "尚未检查更新。"}
        if self.install is not None:
            # Keep the first failure across restarts for this installation/version.
            identity = hashlib.sha256((str(self.install).casefold() + '\n' + current_version).encode()).hexdigest()
            self._hold_path = Path(self.config.path).parent / 'update-failures' / (identity + '.json')
            try:
                _no_links(self._hold_path)
                with self._hold_path.open('rb') as stream:
                    saved = _json_bytes(stream.read(4097))
                record = saved['failure']
                if (saved.get('schema_version') != 1 or not isinstance(record, dict)
                        or record.get('code') not in update_failure.REASONS
                        or record.get('stage') not in update_failure.STAGES):
                    raise ValueError('invalid failure receipt')
                self._failure = update_failure.failure(record['code'], record['stage'])
                for key in ('errno', 'winerror'):
                    if type(record.get(key)) is int: self._failure[key] = record[key]
                self._state['failure_record_saved'] = True
            except FileNotFoundError:
                pass
            except (OSError, ValueError, KeyError, TypeError, UpdateError):
                self._failure = update_failure.failure('invalid_hold', 'startup')
                self._state['failure_record_saved'] = False
            result_path = self.install / ".pocket-memory-update/auto-update-result.json"
            if result_path.is_file():
                try:
                    _no_links(result_path)
                    result = _json_bytes(result_path.read_bytes()[:64 * 1024])
                    if result.get("state") in {"complete", "rolled_back", "not_updated", "error", "recovery_required"}:
                        self._state["last_result"] = result
                except (OSError, ValueError, UpdateError):
                    pass
            last_state = (self._state.get('last_result') or {}).get('state')
            if (background_startup_integrity and not self._failure and last_state in {None, 'complete'}
                    and not any(os.environ.get(key) for key in ('PM_UPDATE_HEALTH_TOKEN', 'PM_UPDATE_DESKTOP_TOKEN',
                                'PM_UPDATE_DESKTOP_RECEIPT', 'PM_UPDATE_DESKTOP_DATA_DIR'))
                    and self._refresh_transaction()['state'] in {'no_transaction', 'committed'}):
                self._startup_integrity_pending = True
                threading.Thread(target=self._verify_startup_integrity, name='pocket-memory-startup-integrity',
                                 daemon=True).start()
                return
            self._check_startup_files()
            self._refresh_transaction()
            result = self._state.get('last_result') or {}
            if result.get('state') in {'rolled_back', 'not_updated', 'error', 'recovery_required'}:
                try:
                    relevant = version_key(result.get('target_version')) >= version_key(current_version)
                except (TypeError, ValueError, UpdateError):
                    relevant = True
                if relevant:
                    self._pause_failure(update_failure.failure('previous_attempt_failed', 'startup'))
            self._apply_failure()

    def _check_startup_files(self) -> None:
        try:
            integrity = self.refresh_installation_integrity()
            if integrity['status'] != 'ok':
                self._pause_failure(update_failure.failure(integrity['status'], 'startup'))
        except Exception as exc:
            logger.exception('启动时读取安装清单失败')
            self._set(installation_integrity={'status': 'unreadable'})
            self._pause_failure(update_failure.failure('unreadable', 'startup', exc))

    def _verify_startup_integrity(self) -> None:
        started = time.perf_counter()
        self._check_startup_files()
        verified_at = time.monotonic()
        with self._lock:
            self._startup_integrity_pending = False
            check = self._check_after_integrity and not self._failure
        logger.info('startup_phase=installation_integrity_finished elapsed_ms=%d',
                    (time.perf_counter() - started) * 1000)
        if check:
            self._check_release(startup_verified_at=verified_at)

    def check_after_startup(self) -> None:
        with self._lock:
            if self._startup_integrity_pending:
                self._check_after_integrity = True
                return
            if self._failure:
                return
        self.check_async()

    def status(self) -> dict:
        with self._lock:
            if self._startup_integrity_pending:
                return dict(state='installation_check', current_version=self.current_version,
                            preview=False, can_update=False, has_update=False,
                            installation_integrity={'status': 'checking'},
                            message='正在核验本机安装文件。笔记和草稿可正常使用。')
            if self.install is not None and not self._busy and not self._state.get('shutdown_requested'):
                self._refresh_transaction()
            self._apply_failure()
            result = dict(self._state)
            result['diagnostic'] = update_failure.diagnostic(result)
            return result

    def _apply_failure(self):
        if self._failure:
            guide = update_failure.guidance(self._failure)
            self._offer = None
            self._state.pop('last_result', None)
            self._state.update(state='error', can_update=False, retry_blocked=True,
                               update_failure=dict(self._failure), recovery=guide, message=guide['message'])

    def _pause_failure(self, record):
        with self._lock:
            if self._failure is None:
                self._failure = record
                if self._hold_path:
                    try:
                        _no_links(self._hold_path)
                        self._hold_path.parent.mkdir(parents=True, exist_ok=True)
                        _atomic_json(self._hold_path, {'schema_version': 1, 'failure': record})
                        self._state['failure_record_saved'] = True
                    except (OSError, UpdateError):
                        self._state['failure_record_saved'] = False
            self._apply_failure()

    def _require_not_paused(self):
        if self._failure:
            raise UpdateError(update_failure.guidance(self._failure)['message'])

    def _desktop_finalization(self, updater, status, journal):
        """Inspect the running desktop's own handoff; never mutate the transaction here."""
        token = os.environ.get('PM_UPDATE_DESKTOP_TOKEN', '')
        name = os.environ.get('PM_UPDATE_DESKTOP_RECEIPT', '')
        if (self._settled_desktop_transaction == status.get('transaction')
                or not re.fullmatch(r'[0-9a-f]{64}', token) or not name
                or status.get('version') != self.current_version
                or status['state'] not in {'pending_health', 'committed'}):
            return None
        from scripts.update_worker import load_request
        from .legacy_update_handoff import process_identity
        try:
            path = _absolute(name)
            if path.name != 'desktop-ready.json':
                return None
            work = path.parent
            request = load_request(work / 'request.json')
            if (request['health_token'] != token or request['target_version'] != self.current_version
                    or Path(request['install_dir']) != self.install or Path(request['data_dir']) != self.data_dir
                    or Path(request['config_path']) != self.config.path):
                return None
            ready = _read_json(work / 'ready.json')
            if ready.get('token') != token or _read_json(work / 'go.json').get('token') != token:
                return None
            current = _read_json(work / 'worker-state.json')
            tx = status['transaction']
            if (current.get('target_version') != self.current_version
                    or current.get('transaction', tx) != tx
                    or self._desktop_transaction not in {None, tx}):
                return None
            if current.get('state') == 'complete' and status['state'] == 'committed':
                if journal.get('health_verification') != 'live_desktop_attestation':
                    return None
                if 'transaction' not in current:
                    # Released workers did not stamp their result with the transaction.
                    # Their authenticated desktop proof identifies this exact daemon.
                    verified = _read_json(work / 'desktop-verification.json')
                    if (verified.get('token') != token or verified.get('server_pid') != os.getpid()
                            or verified.get('app_version') != self.current_version
                            or verified.get('shown') is not True or verified.get('page_ready') is not True):
                        return None
                try:
                    persisted = _read_json(updater.state / 'auto-update-result.json')
                except FileNotFoundError:
                    persisted = {}
                if persisted == current:
                    return dict(state='complete', transaction=tx, result=dict(current, transaction=tx))
            if current.get('state') not in {'desktop_check', 'complete'}:
                return None
            pid = ready.get('pid')
            if (work / 'handoff-ready.json').exists():
                ticket = _read_json(work / 'handoff-ready.json')
                if ticket.get('token') != token or ticket.get('transaction') != tx:
                    return None
                pid = ticket.get('pid')
                executables = {work / 'desktop-supervisor/PocketMemoryUpdateWorker.exe'}
            else:
                executables = {work / 'PocketMemoryUpdateWorker.exe', work / 'installed-runtime/PocketMemory.exe'}
            identity = process_identity(pid)
            if not identity or Path(identity['path']) not in executables:
                return None
            if self._desktop_started_at is None:
                self._desktop_started_at = time.monotonic()
            if time.monotonic() - self._desktop_started_at > 240:
                return None
            self._desktop_transaction = tx
            return dict(state='finalizing', transaction=tx)
        except (OSError, TypeError, ValueError, KeyError, UpdateError):
            return None

    def _refresh_transaction(self) -> dict:
        """Read the current journal without recovering or mutating live files."""
        if self.install is None:
            return {'state': 'no_transaction'}
        updater = SafeUpdater(self.install, protected_data_dirs=[self.data_dir],
                              config_paths=[self.config.path])
        with self._lock:
            observed = self._state.get('transaction_recovery')
        journal = None
        try:
            _no_links(updater.journal_path)
            journal = updater._journal()
            status = updater._status(journal)
            # Validate fields consumed by the status UI even if no recovery runs.
            if journal and (not isinstance(journal.get('version'), str) or not journal['version']):
                raise UpdateError('更新事务版本记录无效')
        except (OSError, ValueError, KeyError, TypeError, UpdateError) as exc:
            status = {'state': 'invalid', 'detail': str(exc)}
        if observed and (status['state'] == 'no_transaction' or
                         (observed.get('transaction') and status.get('transaction') != observed['transaction'])):
            status = {'state': 'invalid', 'detail': '此前待完成事务记录消失或身份改变，不能确认已恢复。',
                      'transaction': observed.get('transaction')}
        previous = self._state.get('last_result', {})
        if previous.get('state') == 'complete' and not (
                status['state'] == 'committed' and status['version'] == self.current_version
                and previous.get('target_version') == self.current_version
                and previous.get('transaction') == status['transaction']):
            # An older result can share the same target version. Only the active
            # desktop's authenticated session below can correlate an unstamped receipt.
            self._state.pop('last_result', None)
        final = self._desktop_finalization(updater, status, journal)
        if final and not self._failure:
            with self._lock:
                self._state.pop('transaction_recovery', None)
                if final['state'] == 'finalizing':
                    self._offer = None
                    self._state.pop('last_result', None)
                    self._state.update(state='finalizing', has_update=False, can_update=False,
                                       transaction=final['transaction'], latest_version=self.current_version,
                                       message='新版已启动，正在完成最后检查。')
                else:
                    self._desktop_transaction = self._settled_desktop_transaction = final['transaction']
                    self._state.update(state='current', has_update=False, can_update=False,
                                       transaction=final['transaction'], latest_version=self.current_version,
                                       last_result=final['result'], message='更新已完成，当前版本已就绪。')
            return status
        if self._state.get('state') == 'finalizing' and status['state'] == 'committed':
            status = dict(status, state='invalid', detail='缺少与本次提交一致的桌面完成回执。')
        # A restored desktop starts before the worker finishes certifying rollback.
        # A result stored by another attempt is not evidence for this transaction.
        if status['state'] == 'rolled_back' and not self._failure:
            try:
                rollback = _read_json(updater.state / 'auto-update-result.json')
                if (rollback.get('state') == 'rolled_back' and rollback.get('transaction') == status['transaction']
                        and rollback.get('target_version') == status['version']):
                    self._state['last_result'] = rollback
                    self._pause_failure(update_failure.failure('previous_attempt_failed', 'startup'))
            except (OSError, TypeError, ValueError, UpdateError):
                pass
        pending = status['state'] in {'prepared', 'applying', 'pending_health', 'rolling_back', 'invalid'}
        if pending:
            message = ('上次更新尚未完成或仍在收尾，已暂停新的更新。请保留原安装、资料、模型和更新备份；'
                       '等待更新结束，若更新进程已退出，请使用经审核的恢复方式。')
            if status['state'] == 'invalid':
                message = '更新事务记录无法核验，已暂停新的更新；请保留原安装和备份，不要覆盖或清理。'
            with self._lock:
                self._offer = None
                self._state.pop('last_result', None)
                self._state.update(state='error', can_update=False, message=message,
                                   transaction_recovery=dict(status, backups_untouched=True,
                                       recovery_completed=False, journal_path=str(updater.journal_path)))
        else:
            with self._lock:
                was_pending = self._state.pop('transaction_recovery', None)
                if was_pending or self._state.get('state') == 'finalizing':
                    self._state.update(state='idle', can_update=False,
                                       message='上次更新事务已结束，请重新检查当前版本。')
        return status

    def _require_settled_transaction(self):
        status = self._refresh_transaction()
        if status['state'] in {'prepared', 'applying', 'pending_health', 'rolling_back', 'invalid'}:
            raise UpdateError(self._state['message'])

    def _set(self, **values):
        with self._lock:
            self._state.update(values)

    def refresh_installation_integrity(self) -> dict:
        if self.install is None:
            return {'status': 'not_applicable', 'verification': 'source_checkout'}
        from .embedded_update import inspect_executor
        diagnostic = inspect_executor(self.install)
        diagnostic.update(install_dir=str(self.install), executable=self.executable,
                          server_pid=os.getpid(), current_version=self.current_version)
        recovery = recovery_guidance(diagnostic) if diagnostic['status'] != 'ok' else None
        self._set(update_component=diagnostic, installation_integrity=diagnostic, recovery=recovery)
        if diagnostic['status'] == 'ok':
            logger.debug('Installed update component: %s', json.dumps(diagnostic, ensure_ascii=False))
        else:
            logger.error('Installed update component unavailable: %s', diagnostic['status'])
            self._set(can_update=False)
        return diagnostic

    def _require_update_component(self) -> Path:
        diagnostic = self.refresh_installation_integrity()
        if diagnostic['status'] != 'ok':
            self._pause_failure(update_failure.failure(diagnostic['status'], self._phase))
            raise UpdateError(component_error(diagnostic))
        return Path(diagnostic['path'])

    def _begin(self, target, initial=None):
        with self._lock:
            if self._busy:
                return self.status()
            self._busy = True
            if initial:
                self._state.update(initial)
        def work():
            try:
                target()
            except Exception as exc:
                with self._lock:
                    self._state.pop('last_result', None)
                if self._state.get('transaction_recovery'):
                    self._set(state='error', can_update=False)
                elif isinstance(exc, UpdateFeedUnavailable):
                    self._set(state='unavailable', can_update=False, message='暂时无法连接发布服务器，尚未完成检查。')
                else:
                    self._pause_failure(update_failure.from_exception(exc, self._phase))
                logger.error('Update stopped: %s', json.dumps(update_failure.diagnostic(self._state), ensure_ascii=False))
            finally:
                with self._lock:
                    self._busy = False
        threading.Thread(target=work, name="pocket-memory-update", daemon=True).start()
        return self.status()

    def check_async(self) -> dict:
        return self._check_release()

    def _check_release(self, *, startup_verified_at: float | None = None) -> dict:
        with self._lock:
            if self._startup_integrity_pending or self._state.get('state') == 'finalizing':
                return self.status()
        if self._failure:
            self.refresh_installation_integrity()  # Read-only: no retry of blocked work.
            return self.status()
        def check():
            self._phase = 'check'
            self._set(state="checking", can_update=False, message="正在检查官方发布信息…")
            # Local integrity is independent of network/version availability.
            if not self.preview:
                self._require_settled_transaction()
                # Only the just-completed startup verifier can pass this timestamp.
                # Reading version metadata grants no permission to offer or install code.
                with self._lock:
                    fresh_startup = (startup_verified_at is not None
                                     and time.monotonic() - startup_verified_at <= 2
                                     and not self._failure
                                     and self._state.get('installation_integrity', {}).get('status') == 'ok')
                if not fresh_startup:
                    self._require_update_component()
            try:
                feed = fetch_feed()
            except UpdateFeedUnavailable:
                # A failed check must not retain an older installable offer or
                # claim that the installed version was successfully verified.
                logger.warning("Update feed unavailable; no update offered", exc_info=True)
                with self._lock:
                    self._offer = None
                    self._state.update(state="unavailable", has_update=False, can_update=False,
                                       latest_version=None, notes="", package_bytes=None,
                                       message="暂时无法连接发布服务器，尚未完成检查。")
                return
            self._offer = feed if feed["published"] else None
            if not feed["published"]:
                self._set(state="unpublished", has_update=False, latest_version=None,
                          message="尚未发布可安装的程序更新。")
                return
            newer = version_key(feed["version"]) > version_key(self.current_version)
            self._set(has_update=newer,
                      latest_version=feed["version"], notes=feed["notes"], package_bytes=feed["package"]["size"],
                      can_update=False)
            if newer and not self.preview:
                self._require_update_component()
            self._set(state="available" if newer else "current", can_update=newer and not self.preview,
                      message=("发现新版本。" if self.preview and newer else
                               "发现新版本，可以更新程序。" if newer else "当前版本无需更新。"))
        return self._begin(check, dict(state='checking', can_update=False,
                                     message='正在检查官方发布信息…'))

    def start_update(self) -> dict:
        with self._lock:
            if self._startup_integrity_pending:
                raise UpdateError('正在核验本机安装文件，请等待检查结束。')
            self._require_not_paused()
            if self.preview:
                raise UpdateError("当前运行环境不支持安装更新。")
            if self._busy:
                return self.status()
            if not self._offer or not self._state.get("can_update"):
                raise UpdateError("请先检查并确认存在已发布的新版本。")
            offered = self._offer
            context = (self.data_dir, self.config.path, getattr(self.config, "data_dir", None))
            return self._begin(lambda: self._download_and_handoff(offered, context),
                               dict(state='downloading', can_update=False, progress=0,
                                    message='正在确认发布信息并准备程序更新…'))

    def _download_and_handoff(self, offered, context):
        self._require_not_paused()
        self._phase = 'check'
        active_data, config_path, configured_data = context
        self._require_settled_transaction()
        # Recheck even after a successful check: files can move/disappear meanwhile.
        helper = self._require_update_component()
        feed = fetch_feed()
        if feed != offered or not feed["published"] or version_key(feed["version"]) <= version_key(self.current_version):
            raise UpdateError("发布信息已变化，请重新检查更新。")
        work = _absolute(tempfile.mkdtemp(prefix="PocketMemory-update-"))
        if _overlap(work, self.install) or _overlap(work, active_data):
            raise UpdateError("自动更新临时目录与安装或资料目录重叠，已停止。")
        self._set(state="downloading", can_update=False, progress=0, message="正在下载程序更新；本机模型无需重复下载。")
        def progress(done, total):
            self._set(downloaded_bytes=done, package_bytes=total, progress=int(done * 100 / total))
        archive = work / "program-update.zip"
        self._phase = 'download'
        try:
            with trace_stage(work, 'host', 'download'):
                download_package(feed["package"], archive, progress)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            if isinstance(getattr(exc, 'reason', exc), ssl.SSLError):
                raise UpdateValidationError('无法验证下载服务器的安全连接。', 'tls_validation_failed') from exc
            raise UpdateFeedUnavailable('无法连接下载服务器。') from exc
        self._phase = 'verify'
        self._set(state="verifying", message="正在校验程序包和本机模型…")
        source = work / "source"
        self._phase = 'extract'
        with trace_stage(work, 'host', 'extract'):
            accepted_manifest = extract_update_archive(archive, source, feed["version"])
        self._phase = 'preflight'
        with trace_stage(work, 'host', 'preflight'):
            prepared = SafeUpdater(self.install, protected_data_dirs=[active_data],
                                   config_paths=[config_path]).check(source, read_only=True)
        if prepared["previous_transaction"] == "pending_health":
            raise UpdateError("上次程序更新尚未完成健康确认，已停止本次更新。")
        from .embedded_update import stage_executor, clean_worker_environment
        self._phase = 'prepare'
        self._set(state="verifying", message="正在准备并校验更新执行环境…")
        with trace_stage(work, 'host', 'executor_stage'):
            worker_command, staged_helper = stage_executor(self.install, work)
        # Preparing an installed runtime may take seconds. Its success says
        # nothing about the downloaded payload still being complete.
        self._phase = 'handoff_verify'
        with trace_stage(work, 'host', 'handoff_verify'):
            verify_program_source(source, expected_manifest=accepted_manifest)
        token = secrets.token_hex(32)
        if (self.data_dir != active_data or self.config.path != config_path
                or getattr(self.config, "data_dir", None) != configured_data):
            raise UpdateError("资料库或配置在下载期间发生变化，已停止更新；请重新检查。")
        request = {"schema_version": 1, "install_dir": str(self.install), "data_dir": str(active_data),
                   "config_path": str(_absolute(config_path)), "source_dir": str(source),
                   "target_version": feed["version"], "parent_pid": os.getpid(),
                   "launcher_pid": os.getppid(), "port": self.port, "health_token": token,
                   "local_app_data": os.environ.get("LOCALAPPDATA"), "debug": "--debug" in sys.argv}
        request_path = work / "request.json"
        self._phase = 'worker_launch'
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        with trace_stage(work, 'host', 'worker_launch'):
            _atomic_json(request_path, request)
            with (work / "worker.log").open("ab") as log:
                worker = subprocess.Popen([*worker_command, "--request", str(request_path)],
                                          cwd=str(staged_helper.parent), stdout=log, stderr=subprocess.STDOUT,
                                          env=clean_worker_environment(),
                                          creationflags=creationflags, close_fds=True)
        try:
            self._phase = 'handshake'
            with trace_stage(work, 'host', 'worker_ready'):
                wait_for_worker_ready(worker, work / "ready.json", token, staged_helper)
            with trace_stage(work, 'host', 'go'):
                _atomic_json(work / "go.json", {"token": token})
        except Exception:
            # No shutdown has been requested. Stop only the process we started;
            # a onefile child also has its own bounded, no-go cancellation.
            try:
                if worker.poll() is None:
                    worker.terminate()
            except OSError:
                logger.warning("Could not stop unconfirmed update worker", exc_info=True)
            raise
        self._set(state="restarting", shutdown_requested=True,
                  message="程序包已准备好，正在退出、更新并自动重新打开…")
        # Give the launcher watcher/frontend one polling interval to notice.
        time.sleep(1.5)
        self.exit_callback()
