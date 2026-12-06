"""Receipt-verified built-in executor, with explicit v2 worker-free delivery.

The downloaded update supplies no executable hooks. Only the currently installed
program is copied and executed; normal update transaction guards remain in force.
"""
from __future__ import annotations
# Copyright 2026 AshleySama | SPDX-License-Identifier: Apache-2.0
import os
from pathlib import Path
import re
import shutil
import sys

CAPABILITY_PATH = '_internal/update-runtime.json'
EMBEDDED_FLAG = '--internal-update-worker'


def validate_capability(root: Path, manifest):
    from .safe_update import _read_json, validate_manifest, UpdateError
    root = Path(root)
    manifest = validate_manifest(manifest)
    entries = {e['path']: e for e in manifest['files']}
    if CAPABILITY_PATH not in entries:
        raise UpdateError('当前安装没有内置更新能力声明')
    capability = _read_json(root / CAPABILITY_PATH, entry=entries[CAPABILITY_PATH])
    capability_schema = capability.get('schema_version')
    fields = {'schema_version', 'executor', 'python_dll'}
    if capability_schema == 2:
        fields.add('manifest_schemas')
    if (set(capability) != fields
            or type(capability_schema) is not int or capability_schema not in (1, 2)
            or capability['executor'] != 'main-exe-v1'
            or not isinstance(capability['python_dll'], str)
            or not re.fullmatch(r'python3\d{1,2}\.dll', capability['python_dll'])):
        raise UpdateError('内置更新能力声明无效')
    if capability_schema == 2 and (capability['manifest_schemas'] != [1, 2]
                                   or any(type(v) is not int for v in capability['manifest_schemas'])):
        raise UpdateError('内置更新清单协议能力声明无效')
    if manifest['schema_version'] == 2 and capability_schema != 2:
        raise UpdateError('主程序尚未声明支持新版内置更新协议；不能把旧程序重编清单后作为新版交付')
    required = {'PocketMemory.exe', '_internal/base_library.zip',
                '_internal/' + capability['python_dll']}
    if not required.issubset(entries):
        raise UpdateError('内置更新缺少完整主程序运行库清单')
    return manifest


def verify_runtime(root: Path, manifest=None):
    from .safe_update import _no_links, _read_json, _verify, UpdateError, UpdateValidationError
    from .update_component import WORKER_RELATIVE_PATH, inspect_worker
    root = Path(root)
    _no_links(root)
    if manifest is None:
        receipt = root / '.pocket-memory-update/installed.json'
        _no_links(receipt)
        envelope = _read_json(receipt)
        manifest = envelope['manifest']
        if not isinstance(manifest, dict):
            raise UpdateError('内置更新安装清单必须是对象')
        if (type(envelope.get('schema_version')) is not int or envelope['schema_version'] != 1
                or envelope.get('app_id') != 'pocket-memory'
                or envelope.get('version') != manifest.get('version')
                or envelope.get('data_schema_id') != manifest.get('data_compat', {}).get('target_schema_id')):
            raise UpdateError('内置更新安装记录不完整或身份不一致')
    manifest = validate_capability(root, manifest)
    entries = {e['path']: e for e in manifest['files']}
    worker = inspect_worker(root / WORKER_RELATIVE_PATH)
    if worker['status'] not in {'missing', 'ok'}:
        raise UpdateError('独立更新组件损坏或不可读，不能忽略异常继续更新')
    if worker['status'] == 'ok':
        if manifest['schema_version'] != 1 or WORKER_RELATIVE_PATH not in entries:
            raise UpdateError('内置更新安装中出现未声明的独立更新组件')
    # The PE inspector already hashes the same open file it checks. Compare its
    # digest to the manifest and hash the remaining entries once.
    main = inspect_worker(root / 'PocketMemory.exe')
    if main['status'] != 'ok':
        raise UpdateError('主程序不是完整的 Windows 可执行文件')
    inspected = {'PocketMemory.exe': main, WORKER_RELATIVE_PATH: worker}
    for relative, entry in entries.items():
        if relative == CAPABILITY_PATH:  # validate_capability checked these bytes.
            continue
        if relative not in inspected:
            _verify(root / relative, entry)
        elif inspected[relative]['status'] == 'ok':
            observed = inspected[relative]
            if (observed['size'], observed['sha256']) != (entry['size'], entry['sha256']):
                raise UpdateValidationError('可执行文件与安装清单不一致。', 'integrity_mismatch')
    # Refuse undeclared code/libraries; user data/models outside _internal are not read.
    internal = root / '_internal'
    def enumeration_error(error):
        raise error
    for folder, dirs, files in os.walk(internal, followlinks=False, onerror=enumeration_error):
        for name in [*dirs, *files]:
            path = Path(folder) / name
            _no_links(path)
            if path.is_file() and path.relative_to(root).as_posix() not in entries:
                raise UpdateError('运行库包含安装清单以外的文件')
    return manifest


def _inspect_executor(root: Path):
    from .update_component import inspect_installed_worker
    from .safe_update import UpdateError, _read_json, _no_links
    diagnostic = inspect_installed_worker(root)
    # A declared embedded runtime is authoritative. Do not fall back to a
    # standalone binary if that runtime/receipt fails verification.
    marked = os.path.lexists(Path(root) / CAPABILITY_PATH)
    receipt = Path(root) / '.pocket-memory-update/installed.json'
    if diagnostic['status'] == 'ok' and not marked and os.path.lexists(receipt):
        try:
            _no_links(receipt)
            marked = any(e['path'] == CAPABILITY_PATH for e in _read_json(receipt)['manifest']['files'])
        except (OSError, ValueError, KeyError, TypeError, UpdateError) as exc:
            return dict(diagnostic, status='invalid_receipt', fallback_error=str(exc)), None
    if diagnostic['status'] == 'ok' and not marked:
        return dict(diagnostic, executor='standalone'), None
    if diagnostic['status'] not in {'missing', 'ok'}:
        return diagnostic, None
    try:
        manifest = verify_runtime(root)
    except (OSError, ValueError, KeyError, TypeError, UpdateError) as exc:
        return dict(diagnostic, status='integrity_mismatch' if diagnostic['status'] == 'ok' else diagnostic['status'],
                    fallback_error=str(exc)), None
    declared = manifest['schema_version'] == 2
    return dict(status='ok', executor='embedded', verification='installed_manifest_full_runtime',
                path=str(Path(root) / 'PocketMemory.exe'),
                legacy_component_status='not_required' if declared else diagnostic['status'],
                verified_files=len(manifest['files']) - (1 if not declared and diagnostic['status'] == 'missing' else 0),
                message='已完整核验安装，使用主程序内置更新方式。'), manifest


def inspect_executor(root: Path) -> dict:
    diagnostic, _ = _inspect_executor(root)
    return diagnostic


def stage_executor(root: Path, work: Path):
    """Return (command prefix, executable), revalidating at handoff time."""
    from .safe_update import _no_links, _overlap, _atomic_json, _read_json, _hash, UpdateError
    from .update_component import WORKER_RELATIVE_PATH
    root, work = Path(root), Path(work)
    _no_links(root); _no_links(work)
    if _overlap(root, work):
        raise UpdateError('更新执行副本不能位于安装目录内')
    diagnostic, manifest = _inspect_executor(root)
    if diagnostic['status'] != 'ok':
        raise UpdateError('更新执行器校验失败：' + diagnostic['status'])
    if diagnostic['executor'] == 'standalone':
        source = root / WORKER_RELATIVE_PATH
        target = work / 'PocketMemoryUpdateWorker.exe'
        _no_links(target)
        if target.exists():
            raise UpdateError('更新执行副本已存在')
        shutil.copy2(source, target)
        if _hash(target) != diagnostic['sha256']:
            raise UpdateError('自动更新组件复制校验失败')
        return [str(target)], target
    entries = [e for e in manifest['files'] if e['path'] != WORKER_RELATIVE_PATH]
    required_bytes = sum(e['size'] for e in entries)
    if shutil.disk_usage(work).free < required_bytes + 64 * 1024 * 1024:
        raise UpdateError('临时磁盘空间不足，无法准备完整更新执行副本；原程序未替换')
    snapshot = work / 'installed-runtime'
    _no_links(snapshot)
    snapshot.mkdir(exist_ok=False)
    for entry in entries:
        target = snapshot / entry['path']
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / entry['path'], target)
    verify_runtime(snapshot, manifest)
    receipt = {'schema_version': 1, 'app_id': 'pocket-memory', 'version': manifest['version'],
               'data_schema_id': manifest['data_compat']['target_schema_id'], 'manifest': manifest}
    (snapshot / '.pocket-memory-update').mkdir()
    receipt_path = snapshot / '.pocket-memory-update/installed.json'
    _atomic_json(receipt_path, receipt)
    if _read_json(receipt_path) != receipt:
        raise UpdateError('更新执行副本与已核验的安装清单不一致')
    target = snapshot / 'PocketMemory.exe'
    return [str(target), EMBEDDED_FLAG], target


def clean_worker_environment():
    env = dict(os.environ)
    for key in tuple(env):
        if key.startswith('_PYI_') or key in {'_MEIPASS2', 'PM_UPDATE_HEALTH_TOKEN', 'PM_UPDATE_PROBE'}:
            env.pop(key, None)
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    return env


def main(argv=None):
    """Early entry, before product/server/desktop imports. Frozen runtime only."""
    from .safe_update import _absolute, _overlap, UpdateError
    from scripts.update_worker import load_request, main as worker_main
    args = list(sys.argv[2:] if argv is None else argv)
    if not getattr(sys, 'frozen', False) or len(args) != 2 or args[0] != '--request':
        raise UpdateError('内置更新入口仅接受已安装程序的内部请求')
    request_path = _absolute(args[1])
    request = load_request(request_path)
    snapshot = _absolute(sys.executable).parent
    if (snapshot != request_path.parent / 'installed-runtime'
            or _absolute(getattr(sys, '_MEIPASS', '')) != snapshot / '_internal'
            or _overlap(snapshot, Path(request['install_dir']))
            or _overlap(snapshot, Path(request['data_dir']))):
        raise UpdateError('内置更新必须使用安装目录外的独立运行副本')
    manifest = verify_runtime(Path(request['install_dir']))
    if verify_runtime(snapshot) != manifest:
        raise UpdateError('更新执行副本与已核验的安装清单不一致')
    return worker_main(args)
