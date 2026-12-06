# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations
from pocket_memory.rag.performance import request_profile, measured_lock, snapshot as performance_snapshot, started_at as performance_started_at

import base64
import binascii
import hashlib
import inspect
import json
import logging
import mimetypes
import os
import re
import shutil
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import parse_qs, quote, unquote, urlparse
from urllib.request import urlopen
from urllib.error import URLError

from pocket_memory.version import APP_VERSION, UPDATE_CHECK_URL

from pocket_memory.config import AppConfig
from pocket_memory.daemon import is_loopback_host
from pocket_memory.documents import DocumentImportService
from pocket_memory.embedding import EmbeddingService
from pocket_memory.intelligence import IntelligenceService, resolve_model_path, writable_models_path
from pocket_memory.model_download import ModelDownloadService
from pocket_memory.ocr import OcrService
from pocket_memory.rag import IntentRouter, QueryResolver, RagPipeline
from pocket_memory.rag.development import DeferredModelUnavailable, LiveRagPipeline
from pocket_memory.rag.ask_scope import resolve_ask_scope, source_catalog, conflicting_source_title, unique_title_subject
from pocket_memory.reporting import ReportService
from pocket_memory.storage import NoteStore, NoteContentConflict
from pocket_memory.tools import ToolRegistry
from pocket_memory.request_cancel import (
    CancellationRegistry, RequestCancelled, cancellable_lock,
    check_cancelled, final_response, request_scope,
)
from contextlib import nullcontext

logger = logging.getLogger(__name__)
MAX_JSON_BODY = 16 * 1024 * 1024  # 16MB 上限，防止异常大 body 吃满内存


class _SilentAbort(Exception):
    """_read_json 已自行响应，调用方应静默中止。"""


class PocketMemoryServer(ThreadingHTTPServer):
    # A stalled browser request must never prevent the local daemon from exiting.
    # A cold WebView loads styles, scripts and icons while the launcher polls.
    request_queue_size = 64
    daemon_threads = True
    block_on_close = False

    def __init__(
        self,
        server_address: tuple[str, int],
        store: NoteStore,
        config: AppConfig,
        choose_directory: Callable[[Path | None], Path | None],
        ocr_service: OcrService | None = None,
        embedding_service: EmbeddingService | None = None,
        intelligence_service: IntelligenceService | None = None,
        model_download_service: ModelDownloadService | None = None,
        *, warm_after_ui: bool = False,
    ):
        if not is_loopback_host(server_address[0]):
            raise ValueError("Pocket Memory 仅允许监听本机回环地址")
        self.store = store
        self.preview_epoch = secrets.token_hex(16)
        self.operation_lock = threading.RLock()
        self.ask_cancellations = CancellationRegistry()
        self._closing = False
        self.config = config
        self.choose_directory = choose_directory
        self.embedding_service = embedding_service or EmbeddingService(store)
        if intelligence_service is None:
            from pocket_memory.intelligence import LlamaCppTextEngine
            engine = LlamaCppTextEngine(
                model_path=resolve_model_path(config.llm_model_path),
                performance_mode=getattr(config, "performance_mode", "auto"),
                ai_provider=getattr(config, "ai_provider", "local"),
                remote_base_url=getattr(config, "remote_base_url", ""),
                remote_model_name=getattr(config, "remote_model_name", ""),
                remote_api_key=getattr(config, "remote_api_key", ""),
            )
            intelligence_service = IntelligenceService(
                store, engine=engine, on_complete=self._after_ai, auto_apply=config.ai_auto_apply
            )
        self.intelligence_service = intelligence_service
        self.ocr_service = ocr_service or OcrService(store, on_complete=self._after_ocr)
        self.model_download_service = model_download_service or ModelDownloadService(
            writable_models_path(),
            bundled_model_path=resolve_model_path(config.llm_model_path),
            on_installed=lambda: self.intelligence_service.retry_model(),
        )
        self.document_service = DocumentImportService(store, self.embedding_service, self.ocr_service.engine)
        self.rag_pipeline = RagPipeline(store, self.embedding_service)
        self.report_service = ReportService(store, self.intelligence_service.engine)
        from pocket_memory.report_workspace import ReportWorkspace
        self.report_workspace = ReportWorkspace(store, self.intelligence_service.engine, self.operation_lock)
        # Custom text-engine integrations retain their existing protocol.
        from pocket_memory.intelligence import LlamaCppTextEngine
        if config.rag_backend == "retained" and isinstance(self.intelligence_service.engine, LlamaCppTextEngine):
            from pocket_memory.rag.development import LiveCandidateEngine
            native = self.intelligence_service.engine
            self.rag_pipeline = LiveRagPipeline(self.rag_pipeline, native,
                                                before_refresh=self._wait_for_extraction)
            self.intelligence_service.engine = LiveCandidateEngine(native, self.rag_pipeline)
        self.tool_registry = ToolRegistry(store.data_dir)
        from pocket_memory.office_tools import OfficeTools
        self.office_tools = OfficeTools(self.intelligence_service.engine)
        self._shutdown_requested = False  # 标记是否收到 shutdown 请求
        super().__init__(server_address, PocketMemoryHandler)
        from pocket_memory.app_updates import AppUpdateService
        self._update_startup_proof = None
        if os.environ.get('PM_UPDATE_HEALTH_TOKEN') or os.environ.get('PM_UPDATE_DESKTOP_TOKEN'):
            from pocket_memory.startup_health import StartupHealthProof
            self._update_startup_proof = StartupHealthProof()
        integrity_started = time.perf_counter()
        self.app_updates = AppUpdateService(config, store.data_dir,
            server_port=self.server_port, exit_callback=self._exit_for_update,
            background_startup_integrity=warm_after_ui and self._update_startup_proof is None)
        logger.info('startup_phase=update_service_ready elapsed_ms=%d',
                    (time.perf_counter() - integrity_started) * 1000)
        if self._update_startup_proof is not None:
            self._update_startup_proof.seal(self.app_updates.status().get(
                'installation_integrity', {'status': 'not_applicable'}))
        self._update_health_ready = False
        # 写入 lock 文件，供守护进程探测
        from pocket_memory.daemon import write_lock
        write_lock(store.data_dir, os.getpid(), server_address[0], self.server_port)
        logger.info("server 已启动，lock 写入 %s", store.data_dir / ".pocket-memory.lock")
        self._ai_waiting_for_ui = warm_after_ui and not os.environ.get('PM_UPDATE_HEALTH_TOKEN')
        if not os.environ.get('PM_UPDATE_HEALTH_TOKEN'):
            self.document_service.recover()
            self.embedding_service.rebuild()
            if not self._ai_waiting_for_ui:
                self._start_ai_tasks()
            # Version metadata only; source previews check on an explicit click.
            if getattr(__import__('sys'), 'frozen', False):
                self.app_updates.check_after_startup()
        self._update_health_ready = True

    def _start_ai_tasks(self) -> None:
        if self.config.ai_warmup_on_start:
            self.intelligence_service.warm_up()
        self.intelligence_service.recover()

    def first_page_ready(self) -> None:
        # POST handlers hold operation_lock, including concurrent windows and shutdown.
        if self._ai_waiting_for_ui:
            self._ai_waiting_for_ui = False
            logger.info('startup_phase=page_ready scheduling_ai=true')
            self._start_ai_tasks()

    def _exit_for_update(self):
        # Give every launcher time to see restarting and close its own window.
        # In-flight user work completes under the existing mutation lock first.
        time.sleep(5)
        with self.operation_lock:
            self._prepare_library_change()
            self._closing = True
            self._shutdown_requested = True
        self.shutdown()

    def _after_ocr(self, note_id: int) -> None:
        self.embedding_service.enqueue(note_id)
        if self.config.ai_auto_apply:
            self.intelligence_service.enqueue(note_id)

    def _after_ai(self, note_id: int) -> None:
        # AI 整理改变了 category/tags，向量文本包含这些字段，需要重新计算 embedding
        self.embedding_service.enqueue(note_id)

    def migrate_data_dir(self, new_data_dir: Path) -> Path:
        """Move all server-owned state to a new data directory as one operation."""
        self._prepare_library_change()
        old_data_dir = self.store.data_dir
        try:
            migrated = self.store.migrate_data_dir(new_data_dir)
        except Exception:
            self._recover_ai_after_cancelled_library_change()
            raise
        if migrated == old_data_dir:
            self.intelligence_service.recover()
            return migrated
        self.tool_registry.close()
        self.tool_registry = ToolRegistry(migrated)
        from pocket_memory.daemon import clear_lock, write_lock

        clear_lock(old_data_dir)
        write_lock(migrated, os.getpid(), self.server_address[0], self.server_port)
        logger.info("数据目录已迁移: %s -> %s", old_data_dir, migrated)
        self.document_service.recover()
        self.embedding_service.rebuild()
        self.intelligence_service.recover()
        return migrated

    def switch_data_dir(self, new_data_dir: Path) -> Path:
        """Switch active storage without copying the current user's data."""
        self._prepare_library_change()
        old_data_dir = self.store.data_dir
        try:
            selected = self.store.switch_data_dir(new_data_dir)
        except Exception:
            self._recover_ai_after_cancelled_library_change()
            raise
        if selected == old_data_dir:
            self.intelligence_service.recover()
            return selected
        self.tool_registry.close()
        self.tool_registry = ToolRegistry(selected)
        welcome_image = Path(__file__).resolve().parent.parent / "frontend" / "PocketMemory_welcome.jpg"
        if welcome_image.is_file():
            self.store.ensure_welcome_note(welcome_image)
        from pocket_memory.daemon import clear_lock, write_lock

        clear_lock(old_data_dir)
        write_lock(selected, os.getpid(), self.server_address[0], self.server_port)
        logger.info("数据目录已切换: %s -> %s", old_data_dir, selected)
        self.document_service.recover()
        self.embedding_service.rebuild()
        self.intelligence_service.recover()
        return selected

    def _prepare_library_change(self):
        reports=getattr(self,'report_workspace',None)
        if reports and reports.worker and reports.worker.is_alive():
            raise ValueError('资料汇编正在使用当前资料的快照，请完成后再切换资料库。')
        if self.office_tools.busy:
            raise ValueError('文字工具仍在处理当前资料，请完成后再切换资料库。')
        self.intelligence_service.cancel_pending_autosaves()
        # HTTP mutations are serialized. Drain producers before their downstream
        # consumers, so a task cannot commit an old library's IDs into the new one.
        for service in (self.document_service, self.ocr_service, self.intelligence_service,
                        self.embedding_service):
            executor = getattr(service, 'executor', None)
            if executor is not None:
                try:
                    executor.submit(lambda: None).result(timeout=30)
                except TimeoutError as exc:
                    self._recover_ai_after_cancelled_library_change()
                    raise ValueError('后台任务仍在处理当前资料库，请稍后再切换。') from exc
        invalidate = getattr(self.rag_pipeline, 'invalidate', None)
        if callable(invalidate):
            invalidate()

    def _recover_ai_after_cancelled_library_change(self):
        # A failed directory change must not strand the old library's saved
        # notes after its delayed organization jobs have been cancelled.
        try:
            self.intelligence_service.recover()
        except Exception:
            logger.exception('资料目录未切换，待整理任务将于下次启动恢复')

    def update_blocks_writes(self):
        service = getattr(self, 'app_updates', None)
        return service is not None and service.status().get('state') in {
            'downloading', 'verifying', 'restarting'}

    def _wait_for_extraction(self):
        for service in (self.document_service, self.ocr_service):
            executor = getattr(service, 'executor', None)
            if executor is not None:
                try:
                    executor.submit(lambda: None).result(timeout=30)
                except TimeoutError as exc:
                    raise ValueError('资料仍在提取文字，请稍后再提问。') from exc

    def server_close(self) -> None:
        with self.operation_lock:
            self._closing = True
            close = getattr(self.rag_pipeline, 'close', None)
            if callable(close):
                close()
        self.ocr_service.shutdown()
        self.document_service.shutdown()
        self.embedding_service.shutdown()
        self.office_tools.close()
        self.intelligence_service.shutdown()
        self.tool_registry.close()
        # 清理 lock 文件
        from pocket_memory.daemon import clear_lock
        clear_lock(self.store.data_dir)
        logger.info("server 已关闭，lock 已清理")
        super().server_close()


class PocketMemoryHandler(BaseHTTPRequestHandler):
    server: PocketMemoryServer
    static_dir = Path(__file__).resolve().parent.parent / "frontend"

    def do_GET(self) -> None:
        try:
            if urlparse(self.path).path.startswith('/api/documents'):
                # A second window can change the active library between reads.
                # Validate the receipt's library and read its snapshot atomically.
                with self.server.operation_lock:
                    if self._validate_note_library_write(urlparse(self.path).path):
                        self._handle_get()
            else:
                self._handle_get()
        except _SilentAbort:
            pass
        except KeyError:
            self._safe_error(HTTPStatus.NOT_FOUND, "资源不存在")
        except ValueError as exc:
            self._safe_error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception:
            logger.exception("Unhandled error in GET %s", self.path)
            self._safe_error(HTTPStatus.INTERNAL_SERVER_ERROR, "服务器内部错误")

    @request_profile
    def do_POST(self) -> None:
        ticket = None
        try:
            path = urlparse(self.path).path
            if path == '/api/settings/browse-data-dir':
                self._handle_browse_data_dir()
                return
            if path == '/api/settings/choose-data-dir':
                self._handle_choose_data_dir()
                return
            if path == '/api/ask/cancel':
                self._validate_local_cancellation()
                body = self._read_json()
                self._json(self.server.ask_cancellations.cancel(body.get('request_id')))
                return
            request_id = self.headers.get('X-PocketMemory-Request-ID') if path == '/api/ask' else None
            if request_id:
                self._validate_local_cancellation()
                ticket = self.server.ask_cancellations.begin(request_id)
            with request_scope(ticket):
                lock = (cancellable_lock(self.server.operation_lock) if ticket is not None
                        else measured_lock(self.server.operation_lock, "request.lock_wait"))
                with lock:
                    if self.server._closing:
                        self._safe_error(HTTPStatus.SERVICE_UNAVAILABLE, '应用正在关闭')
                        return
                    if self.server.update_blocks_writes() and path not in {
                            '/api/app-update/check', '/api/app-update/start', '/api/shutdown'}:
                        self._safe_error(HTTPStatus.CONFLICT, '正在更新程序，请重启完成后再操作；未提交内容保留在本机草稿中')
                        return
                    check_cancelled()
                    self._handle_post()
        except RequestCancelled:
            self.close_connection = True
            if not getattr(self, '_ask_headers_sent', False):
                self._safe_error(HTTPStatus.CONFLICT, '本次问答已取消')
        except _SilentAbort:
            pass
        except KeyError:
            self._safe_error(HTTPStatus.NOT_FOUND, "资源不存在")
        except ValueError as exc:
            self._safe_error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception:
            logger.exception("Unhandled error in POST %s", self.path)
            self._safe_error(HTTPStatus.INTERNAL_SERVER_ERROR, "服务器内部错误")
        finally:
            self.server.ask_cancellations.finish(ticket)

    def _handle_browse_data_dir(self) -> None:
        # A read-only browser avoids a native dialog hidden behind a daemon's
        # desktop. Directory listing does not hold up note autosave.
        self._validate_local_cancellation()
        body = self._read_json()
        with measured_lock(self.server.operation_lock, "request.lock_wait"):
            if self.server._closing:
                self._safe_error(HTTPStatus.SERVICE_UNAVAILABLE, '应用正在关闭')
                return
            if self.server.update_blocks_writes():
                self._safe_error(HTTPStatus.CONFLICT, '正在更新程序，请重启完成后再操作；未提交内容保留在本机草稿中')
                return
            initial_dir = self.server.store.data_dir
        from pocket_memory.directory_browser import browse_directory, DirectoryBrowseError
        try:
            result = browse_directory(body.get('path'), initial_dir)
        except DirectoryBrowseError as exc:
            self._json({'error': str(exc)}, HTTPStatus(exc.status))
        else:
            self._json(result)

    def _handle_choose_data_dir(self) -> None:
        # Choosing only returns a path. Never hold the application write lock
        # while the user is looking at a native dialog: autosave must continue.
        self._validate_local_cancellation()
        self._read_json()
        with measured_lock(self.server.operation_lock, "request.lock_wait"):
            if self.server._closing:
                self._safe_error(HTTPStatus.SERVICE_UNAVAILABLE, '应用正在关闭')
                return
            if self.server.update_blocks_writes():
                self._safe_error(HTTPStatus.CONFLICT, '正在更新程序，请重启完成后再操作；未提交内容保留在本机草稿中')
                return
            initial_dir = self.server.store.data_dir
            choose_directory = self.server.choose_directory
        try:
            selected = choose_directory(initial_dir)
        except Exception:
            logger.exception("系统目录选择器不可用")
            self._json({"error": "无法打开目录选择窗口。请重试，或在目录输入框中粘贴完整路径。"},
                       HTTPStatus.SERVICE_UNAVAILABLE)
        else:
            self._json({"data_dir": str(selected) if selected else None})

    def _validate_local_cancellation(self):
        # This application is a loopback-only service without remote auth.
        # Custom request headers and exact Origin checks exclude cross-site POSTs.
        if not is_loopback_host(self.client_address[0]):
            raise ValueError('取消问答仅允许本机请求')
        host = self.headers.get('Host', '')
        parsed_host = urlparse('http://' + host)
        if not is_loopback_host(parsed_host.hostname or ''):
            raise ValueError('无效的本机请求地址')
        origin = self.headers.get('Origin')
        if origin is not None:
            parsed_origin = urlparse(origin)
            if (parsed_origin.scheme != 'http' or parsed_origin.netloc != host
                    or parsed_origin.path not in ('', '/')):
                raise ValueError('取消问答仅允许同源请求')
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            raise ValueError('取消问答仅允许同源请求')

    def do_PUT(self) -> None:
        try:
            with self.server.operation_lock:
                if self.server.update_blocks_writes():
                    self._safe_error(HTTPStatus.CONFLICT, '正在更新程序，草稿将保留，请稍后保存')
                    return
                if self.server._closing:
                    self._safe_error(HTTPStatus.SERVICE_UNAVAILABLE, '应用正在关闭')
                    return
                self._handle_put()
        except _SilentAbort:
            pass
        except KeyError:
            self._safe_error(HTTPStatus.NOT_FOUND, "资源不存在")
        except ValueError as exc:
            self._safe_error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception:
            logger.exception("Unhandled error in PUT %s", self.path)
            self._safe_error(HTTPStatus.INTERNAL_SERVER_ERROR, "服务器内部错误")

    def do_DELETE(self) -> None:
        try:
            with self.server.operation_lock:
                if self.server.update_blocks_writes():
                    self._safe_error(HTTPStatus.CONFLICT, '正在更新程序，请稍后操作')
                    return
                if self.server._closing:
                    self._safe_error(HTTPStatus.SERVICE_UNAVAILABLE, '应用正在关闭')
                    return
                self._handle_delete()
        except _SilentAbort:
            pass
        except KeyError:
            self._safe_error(HTTPStatus.NOT_FOUND, "资源不存在")
        except ValueError as exc:
            self._safe_error(HTTPStatus.BAD_REQUEST, str(exc))
        except Exception:
            logger.exception("Unhandled error in DELETE %s", self.path)
            self._safe_error(HTTPStatus.INTERNAL_SERVER_ERROR, "服务器内部错误")

    def _handle_get(self) -> None:
        from pocket_memory.report_exports import handle_report_export_api
        if handle_report_export_api(self, 'GET'):
            return
        from pocket_memory.office_api import handle_office_api
        if handle_office_api(self, 'GET'):
            return
        parsed = urlparse(self.path)
        if self._retired_table_analysis(parsed.path):
            return
        if parsed.path == '/analysis.html':
            self._file(self.static_dir / 'analysis.html', root=self.static_dir, status=HTTPStatus.GONE)
            return
        if parsed.path == '/api/drafts':
            self._handle_drafts('GET')
            return
        if parsed.path.startswith('/api/report-workspace'):
            from pocket_memory.report_workspace import TEMPLATES, render_report, export_html
            workspace = self.server.report_workspace
            parts = parsed.path.strip('/').split('/')
            if len(parts) == 2:
                self._json({'reports': workspace.list_reports(), 'templates': [{'id':k,'label':v[0],'description':v[1]} for k,v in TEMPLATES.items()]})
            elif len(parts)==3 and parts[2]=='sources':
                query=parse_qs(parsed.query)
                self._json(workspace.discover_sources(query.get('q',[''])[0],query.get('kind',['all'])[0],
                                                     query.get('page',[1])[0],query.get('page_size',[30])[0]))
            elif len(parts) == 4 and parts[2] == 'jobs':
                self._json(workspace.job(parts[3]))
            elif len(parts) == 5 and parts[3] == 'sources':
                self._json(workspace.source(parts[2], int(parts[4])))
            elif len(parts) in (3,4):
                report = workspace.read(parts[2])
                if len(parts) == 4 and parts[3] == 'export':
                    payload = export_html(report).encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type','text/html; charset=utf-8')
                    self.send_header('Content-Disposition', "attachment; filename=PocketMemory_Compilation.html; filename*=UTF-8''"+quote(report['title']+'.html'))
                    self.send_header('Content-Length',str(len(payload)))
                    self.end_headers(); self.wfile.write(payload)
                elif len(parts) == 3:
                    self._json({'report':report,'html':render_report(report,appendix=True),'active_job':workspace.active_job(report['id'])})
                else: raise KeyError('report route')
            else: raise KeyError('report route')
            return
        if parsed.path == '/api/qa-feedback/export':
            self._validate_local_cancellation()
            if self.headers.get('X-PocketMemory-Feedback') != 'local':
                raise ValueError('请从本机反馈入口导出')
            from pocket_memory.qa_feedback import export
            self._json(export(self.server.store.data_dir))
        elif parsed.path == "/api/app-update":
            self._validate_local_cancellation()
            self._json(self.server.app_updates.status())
        elif parsed.path == "/api/update-health":
            self._validate_local_cancellation()
            expected = (os.environ.get('PM_UPDATE_HEALTH_TOKEN')
                        or os.environ.get('PM_UPDATE_DESKTOP_TOKEN', ''))
            actual = self.headers.get('X-Pocket-Update-Token', '')
            if not expected or not secrets.compare_digest(expected, actual):
                self._json({'error': '无效的启动检查'}, HTTPStatus.FORBIDDEN)
                return
            proof = getattr(self.server, '_update_startup_proof', None)
            integrity = proof.status() if proof is not None else self.server.app_updates.refresh_installation_integrity()
            self._json({'ok': self.server._update_health_ready and integrity['status'] in {'ok', 'not_applicable'},
                        'installation_integrity': integrity,
                        'token': expected, 'app_version': APP_VERSION, 'pid': os.getpid(),
                        'data_dir': str(self.server.store.data_dir.resolve()),
                        'config_path': str(self.server.config.path.resolve())})
        elif parsed.path == "/api/status":
            # 健康检查端点：守护进程探测用，返回最小化状态
            # Keep liveness separate: a missing updater must not cause daemon
            # restart loops or prevent saving/backing up notes.
            integrity = self.server.app_updates.status().get('installation_integrity', {'status': 'not_applicable'})
            self._json({"ok": True, "pid": os.getpid(), "app_version": APP_VERSION,
                        "installation_integrity": {'status': integrity['status']},
                        "update_ready": integrity['status'] == 'ok'})
        elif parsed.path == "/api/ask/source-revision":
            from pocket_memory.rag.source_preview import revision_token
            self._json({"revision": revision_token(self.server)})
        elif parsed.path == "/api/ask/sources":
            self._json(source_catalog(self.server.store))
        elif parsed.path == "/api/notes":
            filters = self._filters(parsed.query)
            notes = self.server.store.list_notes(
                **filters, include_welcome=not filters
            )
            self._json([self._note_with_tabs(note) for note in notes])
        elif parsed.path == "/api/documents":
            self._json([document.as_dict() for document in self.server.store.list_documents()])
        elif parsed.path == "/api/reports/templates":
            self._json(self.server.report_service.templates())
        elif parsed.path == "/api/documents/status":
            self._json(self.server.document_service.status())
        elif parsed.path.startswith("/api/documents/") and parsed.path.endswith("/chunks"):
            document_id = int(parsed.path[len("/api/documents/"):-len("/chunks")])
            document = self.server.store.get_document(document_id)
            self._json({
                "document": document.as_dict(),
                "chunks": [{**chunk.as_dict(), "text_revision": hashlib.sha256(chunk.text.encode('utf-8')).hexdigest()}
                           for chunk in self.server.store.list_document_chunks(document_id)],
                "adjustment_count": self.server.store.document_chunk_adjustment_count(document_id),
            })
        elif parsed.path.startswith("/api/documents/") and parsed.path.endswith("/file"):
            document_id = int(parsed.path[len("/api/documents/"):-len("/file")])
            document = self.server.store.get_document(document_id)
            path = self.server.store.data_dir / document.stored_path
            if parse_qs(parsed.query).get("download", [""])[0] == "1":
                self._send_download_file(path, Path(document.original_name).name, "application/octet-stream")
            else:
                self._file(path, root=self.server.store.data_dir)
        elif parsed.path == "/api/search":
            parameters = parse_qs(parsed.query)
            query = parameters.get("q", [""])[0]
            mode = parameters.get("mode", ["hybrid"])[0]
            filters = self._filters(parsed.query)
            if mode in {"semantic", "hybrid"}:
                # 语义检索直接用 _matches_filters 过滤，需在此展开 folder_id 为子孙集合，
                # 与 list_notes/hybrid_search 行为一致（点击大分类覆盖所有小分类笔记）。
                if filters.get("folder_id") is not None and "folder_ids" not in filters:
                    filters["folder_ids"] = set(self.server.store.get_descendant_folder_ids(filters.pop("folder_id")))
                search_topics = RagPipeline.search_anchor_terms(query)
                results = [
                    chunk
                    for chunk in self.server.rag_pipeline.retrieve(
                        query,
                        limit=20,
                        semantic_min_score=(
                            self.server.embedding_service.semantic_mode_threshold
                            if mode == "semantic"
                            else self.server.embedding_service.hybrid_score_threshold
                        ),
                        strict_topic_match=bool(search_topics),
                        required_topic_terms=search_topics,
                    )
                    if self.server.embedding_service._matches_filters(chunk["note"], filters)
                ]
                payload = [self.server.rag_pipeline.chunk_payload(chunk, mode) for chunk in results]
                # Keep the long-standing short-keyword search experience.  A
                # two-character query can be matched by SQLite FTS even when it
                # is too short to form a meaningful evidence chunk; this is a
                # list-search fallback only, never an AI answer source.
                compact_query = re.sub(r"\s+", "", query)
                if mode == "hybrid" and not payload and len(compact_query) <= 2:
                    notes = self.server.store.search_notes(query, **filters)
                    self._json([self._note_with_tabs(note) for note in notes])
                else:
                    self._json(payload)
                return
            elif mode == "keyword":
                notes = self.server.store.search_notes(query, **filters)
            self._json([self._note_with_tabs(note) for note in notes])
        elif parsed.path == "/api/taxonomy":
            self._json(self.server.store.get_taxonomy())
        elif parsed.path == "/api/tags/governance":
            self._json(self.server.store.tag_governance())
        elif parsed.path == "/api/folders":
            self._json(self.server.store.get_folders_tree())
        elif parsed.path == "/api/graph":
            self._graph()
        elif parsed.path.startswith("/api/notes/") and not "/" in parsed.path[len("/api/notes/"):]:
            # GET /api/notes/{id} - 获取单条笔记
            note_id = int(parsed.path[len("/api/notes/"):])
            self._json(self._note_with_tabs(self.server.store.get_note(note_id)))
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/tabs"):
            note_id = int(parsed.path[len("/api/notes/"):-len("/tabs")])
            self._json(self.server.store.get_note_tabs(note_id))
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/versions"):
            # GET /api/notes/{id}/versions - 历史版本列表
            note_id = int(parsed.path[len("/api/notes/"):-len("/versions")])
            self._json(self.server.store.list_versions(note_id))
        elif parsed.path.startswith("/api/versions/"):
            # GET /api/versions/{id} - 单个历史版本详情
            version_id = int(parsed.path[len("/api/versions/"):])
            self._json(self.server.store.get_version(version_id))
        elif parsed.path == "/api/ocr/status":
            self._json(self.server.ocr_service.status())
        elif parsed.path == "/api/embedding/status":
            self._json(self.server.embedding_service.status())
        elif parsed.path == "/api/intelligence/status":
            self._json(self.server.intelligence_service.status())
        elif parsed.path == "/api/intelligence/models":
            self._json({"models": self.server.intelligence_service.list_models(),
                        "current": self.server.config.llm_model_path})
        elif parsed.path == "/api/intelligence/ollama-models":
            from pocket_memory.remote_llm import probe_ollama_models
            query_url = parse_qs(parsed.query).get("base_url", [""])[0].strip() or "http://127.0.0.1:11434"
            self._json({"models": probe_ollama_models(query_url)})
        elif parsed.path == "/api/models/default-download":
            self._json(self.server.model_download_service.status())
        elif parsed.path == "/api/onboarding/status":
            # 检查 data_dir 下 .onboarded 标记文件是否存在
            marker = self.server.store.data_dir / ".onboarded"
            self._json({"onboarded": marker.exists()})
        elif parsed.path == "/api/tools/timers":
            self._json(self.server.tool_registry.list_active())
        elif parsed.path == "/api/tools/schedules":
            self._json(self.server.tool_registry.list_schedules())
        elif parsed.path == "/api/settings":
            from pocket_memory.remote_llm import PROVIDER_PRESETS, mask_api_key
            intel_status = self.server.intelligence_service.status()
            if getattr(sys, "frozen", False):
                mcp_cmd = str(Path(sys.executable).resolve())
                mcp_args = ["--mcp", "--data-dir", str(self.server.store.data_dir)]
            else:
                mcp_cmd = str(Path(sys.executable).resolve())
                mcp_args = [str((Path(__file__).resolve().parent.parent / "app.py").resolve()), "--mcp", "--data-dir", str(self.server.store.data_dir)]
            mcp_snippet = {
                "mcpServers": {
                    "pocket-memory": {
                        "command": mcp_cmd,
                        "args": mcp_args,
                    }
                }
            }
            self._json({
                "data_dir": str(self.server.store.data_dir),
                "theme": self.server.config.theme,
                "ai_auto_apply": self.server.config.ai_auto_apply,
                "ai_warmup_on_start": self.server.config.ai_warmup_on_start,
                "performance_mode": getattr(self.server.config, "performance_mode", "auto"),
                "hardware_profile": intel_status.get("hardware_profile", {}),
                "ai_provider": getattr(self.server.config, "ai_provider", "local"),
                "remote_base_url": getattr(self.server.config, "remote_base_url", ""),
                "remote_model_name": getattr(self.server.config, "remote_model_name", ""),
                "has_remote_api_key": bool(getattr(self.server.config, "remote_api_key", "")),
                "masked_remote_api_key": mask_api_key(getattr(self.server.config, "remote_api_key", "")),
                "provider_presets": PROVIDER_PRESETS,
                "default_model_download": self.server.model_download_service.status(),
                "mcp_config": mcp_snippet,
                "background": self._custom_asset_url("background-custom"),
            })
        elif parsed.path == "/api/update/check":
            self._handle_update_check()
        elif parsed.path == "/api/export":
            self._export_json()
        elif parsed.path == "/api/export/backup":
            self._export_backup()
        elif parsed.path == "/api/links/broken":
            self._json({"links": self.server.store.get_broken_links()})
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/backlinks"):
            note_id = int(parsed.path.split("/")[3])
            self._json({"backlinks": self.server.store.get_backlinks(note_id)})
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/outlinks"):
            note_id = int(parsed.path.split("/")[3])
            self._json({"outlinks": self.server.store.get_outlinks(note_id)})
        elif parsed.path.startswith("/data/"):
            self._file(
                self.server.store.data_dir / unquote(parsed.path.removeprefix("/data/")),
                root=self.server.store.data_dir,
            )
        else:
            relative = parsed.path.lstrip("/") or "index.html"
            self._file(self.static_dir / relative, root=self.static_dir)

    def _handle_post(self) -> None:
        from pocket_memory.report_exports import handle_report_export_api
        if handle_report_export_api(self, 'POST'):
            return
        from pocket_memory.office_api import handle_office_api
        if handle_office_api(self, 'POST'):
            return
        parsed = urlparse(self.path)
        if self._retired_table_analysis(parsed.path):
            return
        if not self._validate_note_library_write(parsed.path):
            return
        if parsed.path == '/api/startup/ui-ready':
            self._validate_local_cancellation()
            self._read_json()
            self.server.first_page_ready()
            self._json({'ok': True})
            return
        if parsed.path == '/api/drafts':
            self._handle_drafts('POST')
            return
        if parsed.path.startswith('/api/report-workspace'):
            from pocket_memory.report_workspace import render_report
            self._validate_local_cancellation()
            parts = parsed.path.strip('/').split('/')
            if parsed.path == '/api/report-workspace/jobs':
                self._json(self.server.report_workspace.create_job(self._read_json()), HTTPStatus.ACCEPTED)
            elif parsed.path == '/api/report-workspace/restore':
                report=self.server.report_workspace.restore(self._read_json().get('undo_token'))
                self._json({'report':report,'html':render_report(report,appendix=True)})
            elif parsed.path == '/api/report-workspace/delete-batch':
                body = self._read_json()
                if not isinstance(body, dict) or set(body) != {'reports', 'all_reports'}:
                    raise ValueError('无效的批量删除请求')
                self._json(self.server.report_workspace.delete_many(body['reports'], body['all_reports']))
            elif parsed.path == '/api/report-workspace/restore-batch':
                body = self._read_json()
                if not isinstance(body, dict) or set(body) != {'undo_token'}:
                    raise ValueError('无效的批量撤销请求')
                self._json(self.server.report_workspace.restore_many(body['undo_token']))
            elif len(parts) == 4 and parts[3] == 'save':
                report=self.server.report_workspace.save_edit(parts[2],self._read_json())
                self._json({'report':report,'html':render_report(report,appendix=True)})
            elif len(parts)==4 and parts[3]=='outline':
                report=self.server.report_workspace.save_outline(parts[2],self._read_json())
                self._json({'report':report,'html':render_report(report,appendix=True)})
            elif len(parts)==4 and parts[3]=='compose':
                self._json(self.server.report_workspace.compose(parts[2],self._read_json()),HTTPStatus.ACCEPTED)
            elif len(parts)==4 and parts[3]=='resume-reading':
                self._json(self.server.report_workspace.resume_reading(parts[2],self._read_json()),HTTPStatus.ACCEPTED)
            else: raise KeyError('report route')
            return
        if parsed.path == '/api/qa-feedback':
            self._validate_local_cancellation()
            from pocket_memory.qa_feedback import save, scope_key
            body = self._read_json()
            if body.get('feedback_scope') != scope_key(self.server.store.data_dir, self.server.preview_epoch):
                raise ValueError('资料库已切换或服务已重启，请重新提问后反馈')
            self._json(save(self.server.store.data_dir, body), HTTPStatus.CREATED)
        elif parsed.path == "/api/notes":
            body = self._read_json()
            note = self.server.store.create_note(
                body.get("title", ""),
                body.get("content", ""),
                body.get("image_data_url"),
                body.get("image_name"),
                body.get("category", "未分类"),
                body.get("subcategory", ""),
                body.get("tags", []),
                body.get("folder_id"),
                ai_status="pending" if self.server.config.ai_auto_apply else "not_requested",
            )
            if note.attachment_path:
                self.server.ocr_service.enqueue(note.id)
                note = self.server.store.get_note(note.id)
            self.server.embedding_service.enqueue(note.id)
            if self.server.config.ai_auto_apply:
                self.server.intelligence_service.enqueue(note.id)
            self._json(note.as_dict(), HTTPStatus.CREATED)
        elif parsed.path == "/api/documents":
            body = self._read_json()
            document, reused = self.server.store.import_document_from_data_url(
                body.get("name", ""), body.get("data_url", ""), body.get("chunk_profile", "standard")
            )
            if document.status in {"pending", "failed"}:
                self.server.document_service.enqueue(document.id)
            payload = self.server.store.get_document(document.id).as_dict()
            payload["reused"] = reused
            self._json(payload, HTTPStatus.OK if reused else HTTPStatus.CREATED)
        elif parsed.path.startswith("/api/documents/") and parsed.path.endswith("/chunk-profile"):
            document_id = int(parsed.path[len("/api/documents/"):-len("/chunk-profile")])
            body = self._read_json()
            document = self.server.store.set_document_chunk_profile(document_id, body.get("profile", "standard"))
            self.server.document_service.reindex(document.id)
            self._json(self.server.store.get_document(document.id).as_dict(), HTTPStatus.ACCEPTED)
        elif parsed.path.startswith("/api/documents/") and parsed.path.endswith("/chunk-adjustments"):
            document_id = int(parsed.path[len("/api/documents/"):-len("/chunk-adjustments")])
            body = self._read_json()
            action = str(body.get("action", "")).strip()
            if action == "merge":
                self.server.store.add_document_chunk_merge(
                    document_id, int(body.get("start_order")), int(body.get("end_order"))
                )
            elif action == "reset":
                self.server.store.clear_document_chunk_adjustments(document_id)
            else:
                raise ValueError("不支持的切片调整操作")
            self.server.document_service.reindex(document_id)
            self._json({"document": self.server.store.get_document(document_id).as_dict()}, HTTPStatus.ACCEPTED)
        elif parsed.path.startswith("/api/documents/") and parsed.path.endswith("/reindex"):
            document_id = int(parsed.path[len("/api/documents/"):-len("/reindex")])
            self._read_json()
            self.server.document_service.reindex(document_id)
            self._json(self.server.store.get_document(document_id).as_dict(), HTTPStatus.ACCEPTED)
        elif parsed.path == "/api/folders":
            body = self._read_json()
            name = str(body.get("name", "")).strip()
            if not name:
                self._json({"error": "名称不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            parent_id = body.get("parent_id")
            folder = self.server.store.create_folder(parent_id, name)
            self._json(folder, HTTPStatus.CREATED)
        elif parsed.path == "/api/welcome/restore":
            welcome_image = self.static_dir / "PocketMemory_welcome.jpg"
            note = self.server.store.restore_welcome_note(welcome_image)
            self._json(self._note_with_tabs(note), HTTPStatus.CREATED)
        elif parsed.path == "/api/moc/generate":
            self._generate_moc()
        elif parsed.path == "/api/reports/draft":
            body = self._read_json()
            report = self.server.report_service.create_draft(
                body.get("title", ""), body.get("template", "project"), body.get("sources", [])
            )
            self._json(report, HTTPStatus.CREATED)
        elif parsed.path == "/api/embedding/rebuild":
            self.server.embedding_service.rebuild()
            self._json(self.server.embedding_service.status(), HTTPStatus.ACCEPTED)
        elif parsed.path == "/api/ask":
            request_started = performance_started_at()
            self._current_ask_scope_payload = None
            body = self._read_json()
            question = str(body.get("question", "")).strip()
            if not question:
                self._json({"error": "问题不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                if 'scope' in body and body['scope'] is None:
                    raise ValueError('问答范围不能为空，请重新选择资料。')
                ask_scope = resolve_ask_scope(self.server.store, body.get('scope'))
            except ValueError as exc:
                self._json({'error': str(exc), 'code': 'invalid_ask_scope'}, HTTPStatus.BAD_REQUEST)
                return
            self._current_ask_scope_payload = ask_scope.payload()
            diagnostics_requested = body.get("diagnostics") is True
            # History without a scope identity cannot supply a subject after a
            # selection change. Explicit selections resolve this turn locally.
            understanding = QueryResolver.resolve(question, None if ask_scope.restricted else body.get("history"))
            # History is used only by the deterministic subject resolver. The
            # model never receives a prior answer as factual evidence.
            history: list[dict] = []
            conversation = understanding.conversation_payload()
            needs_action_target_clarification = self._needs_action_target_clarification(question)
            # Explicit notebook statistics are deterministic database queries.
            # Run them before checking local model runtimes: users should still
            # be able to count their own notes while a model is downloading or
            # temporarily unavailable.
            current_intent = IntentRouter.detect(question, store=self.server.store)
            scope_message = None
            if ask_scope.restricted and current_intent.type in {'stats', 'taxonomy'}:
                scope_message = '当前所选范围暂不支持笔记统计或分类汇总，请切换到全部资料后再查询。'
            elif conflicting_source_title(self.server.store, question, ask_scope):
                scope_message = '问题中指定的资料不在本次问答范围内，请调整所选资料后重新提问。'
            elif ask_scope.restricted and not isinstance(self.server.rag_pipeline, LiveRagPipeline):
                scope_message = '当前问答引擎暂不支持所选资料范围，请启用当前问答引擎后重试。'
            if scope_message:
                timing = self._ask_timing(request_started, retrieval_seconds=0.0)
                if body.get('stream'):
                    self._send_simple_stream(scope_message, 'clarification', {}, timing=timing, conversation=conversation)
                else:
                    self._json(dict(answer=scope_message, sources=[], kind='clarification', data={},
                                    expanded_terms=[], timing=timing, conversation=conversation))
                return
            if current_intent.type == "stats":
                result = self.server.rag_pipeline.route(question, intent=current_intent)
                timing = self._ask_timing(request_started, retrieval_seconds=0.0)
                if body.get("stream"):
                    self._send_simple_stream(result.answer, result.kind, result.data, timing=timing,
                                             conversation=conversation,
                                             diagnostics=result.diagnostics if diagnostics_requested else None)
                else:
                    payload = {"answer": result.answer, "sources": [], "kind": result.kind,
                               "data": result.data, "expanded_terms": [], "timing": timing,
                               "conversation": conversation}
                    if diagnostics_requested:
                        payload["diagnostics"] = result.diagnostics
                    self._json(payload)
                return
            # Clarification is deterministic and must stay available while the
            # embedding or LLM runtime is missing, warming up or unloaded. It
            # also avoids paying model-startup cost for a question that cannot
            # be retrieved safely until the user names its subject.
            clarification_question = understanding.evidence_question
            # A single saved notebook resolves a notebook/project referent; it
            # does not identify one Agent/contract/record inside a table.
            scoped_reference = ask_scope.single_note_family and bool(re.search(
                r'(?:这个|那个|该|此|这份|那份|这项|那项)(?:项目|笔记|报告|资料|文档|文件)', clarification_question))
            # Entity-class words can start a named entity or a library-wide
            # topic search. They do not prove that a referent is missing.
            # Keep the existing explicit-entity/deictic check; field/record
            # ambiguity is resolved against evidence inside the normal route.
            is_ambiguous_multi_subject_followup = (understanding.reason == "ambiguous_history_subjects")
            is_cold_unbound_pronoun = (
                not scoped_reference
                and understanding.reason == "followup_without_history"
                and (QueryResolver.is_unbound_pronoun_query(question) or QueryResolver.is_subjectless_field_ellipsis(question))
            )
            if (needs_action_target_clarification or
                    is_ambiguous_multi_subject_followup or
                    is_cold_unbound_pronoun or
                    (not scoped_reference and self.server.rag_pipeline.requires_clarification(
                        clarification_question, title_match=lambda subject: unique_title_subject(self.server.store, subject, ask_scope)))):
                if needs_action_target_clarification:
                    answer = self._action_target_clarification_answer(question)
                elif is_ambiguous_multi_subject_followup:
                    cands = list(getattr(understanding, "ambiguous_candidates", ()) or ())
                    if len(cands) >= 2:
                        answer = f"上文同时提到了{'和'.join(cands[:2]) if len(cands) == 2 else '、'.join(cands)}，请明确您具体要询问的是其中哪一个对象？"
                    else:
                        answer = "上文提到了多个并列对象，指代不唯一；请明确您具体要询问的对象名称后再提问。"
                else:
                    answer = "请明确要咨询的对象名称，或选择当前笔记／指定资料范围后再提问。例如具体的 Agent、合同或项目名称。"
                timing = self._ask_timing(request_started, retrieval_seconds=0.0)
                if body.get("stream"):
                    self._send_simple_stream(answer, "clarification", {}, timing=timing,
                                             conversation=conversation,
                                             diagnostics={
                                                 "schema_version": 1,
                                                 "intent": {"type": "clarification", "source": "rule"},
                                                 "route_total_ms": 0.0,
                                             } if diagnostics_requested else None)
                else:
                    payload = {"answer": answer, "sources": [], "kind": "clarification",
                               "expanded_terms": [], "data": {}, "timing": timing,
                               "conversation": conversation}
                    if diagnostics_requested:
                        payload["diagnostics"] = {
                            "schema_version": 1,
                            "intent": {"type": "clarification", "source": "rule"},
                            "route_total_ms": 0.0,
                        }
                    self._json(payload)
                return
            if not self.server.embedding_service.engine.available:
                self._json({"error": self.server.embedding_service.engine.unavailable_reason,
                            "code": "embedding_required"}, HTTPStatus.SERVICE_UNAVAILABLE)
                return
            engine = self.server.intelligence_service.engine
            if not isinstance(self.server.rag_pipeline, LiveRagPipeline) and not engine.available:
                self._send_model_unavailable(engine)
                return
            # 意图路由：规则优先 + LLM 兜底分类，覆盖时间/列表/统计/元数据/分类/摘要/比较/实体/关联/通用问答
            retrieval_question = understanding.retrieval_query
            # Keep the pipeline bound to the live service. This also makes a
            # controlled engine reload immediately visible to retrieval.
            self.server.rag_pipeline.embedding_service = self.server.embedding_service
            retrieval_started = time.perf_counter()
            # Intent is a property of the current turn.  The expanded question
            # is only for retrieval: classifying it would let a previous
            # statistics request hijack an unrelated short follow-up.
            try:
                result = self.server.rag_pipeline.route(
                    retrieval_question,
                    engine,
                    extra_terms=list(understanding.aliases),
                    intent=current_intent,
                    evidence_question=understanding.evidence_question,
                    **({'ask_scope': ask_scope} if isinstance(self.server.rag_pipeline, LiveRagPipeline) else {}),
                )
            except DeferredModelUnavailable as exc:
                self._send_model_unavailable(engine, reason=str(exc))
                return
            retrieval_seconds = time.perf_counter() - retrieval_started
            if isinstance(self.server.rag_pipeline, LiveRagPipeline):
                self._current_ask_scope_payload = self.server.rag_pipeline.ask_scope.payload()
            timing = self._ask_timing(request_started, retrieval_seconds=retrieval_seconds)
            expanded_terms = result.expanded_terms
            diagnostics = result.diagnostics if diagnostics_requested else None
            if diagnostics is not None:
                diagnostics["query_understanding"] = understanding.diagnostics()
            # stats/taxonomy：答案已预生成，无需调用 LLM
            if result.kind in ("stats", "taxonomy"):
                if body.get("stream"):
                    self._send_simple_stream(result.answer, result.kind, result.data, timing=timing,
                                             conversation=conversation, diagnostics=diagnostics)
                else:
                    payload = {"answer": result.answer, "sources": [], "kind": result.kind,
                               "data": result.data, "expanded_terms": [], "timing": timing,
                               "conversation": conversation}
                    if diagnostics is not None:
                        payload["diagnostics"] = diagnostics
                    self._json(payload)
                return
            # 列表型意图（time/metadata/list/entity/related）：生成笔记清单，不调 LLM 流式复述
            # 用户只想知道"有哪些笔记符合"，下方有笔记链接可点击查看内容
            if result.kind in ("time", "metadata", "list", "entity", "related") and result.chunks:
                sources = self.server.rag_pipeline.source_payloads(understanding.evidence_question, result.chunks)
                answer = self._build_list_answer(result.kind, sources)
                if body.get("stream"):
                    self._send_simple_stream(answer, result.kind, result.data, sources=sources, timing=timing,
                                             conversation=conversation, diagnostics=diagnostics)
                else:
                    payload = {"answer": answer, "sources": sources, "kind": result.kind,
                               "expanded_terms": [], "data": result.data, "timing": timing,
                               "conversation": conversation}
                    if diagnostics is not None:
                        payload["diagnostics"] = diagnostics
                    self._json(payload)
                return
            sources = self.server.rag_pipeline.source_payloads(understanding.evidence_question, result.chunks)
            contexts = self.server.rag_pipeline.contexts(result.chunks, sources=sources)
            if not contexts:
                empty_answer = result.empty_answer or "没有找到足够相似的笔记，暂时无法基于笔记回答。"
                if body.get("stream"):
                    self._send_simple_stream(empty_answer, result.kind, result.data, timing=timing,
                                             conversation=conversation, diagnostics=diagnostics)
                else:
                    payload = {"answer": empty_answer, "sources": [], "kind": result.kind,
                               "expanded_terms": expanded_terms, "data": result.data, "timing": timing,
                               "conversation": conversation}
                    if diagnostics is not None:
                        payload["diagnostics"] = diagnostics
                    self._json(payload)
                return
            gen_question = result.prompt_override or understanding.evidence_question
            if diagnostics is not None:
                pack_diagnostics = getattr(engine, "context_pack_diagnostics", None)
                if callable(pack_diagnostics):
                    diagnostics["context"] = pack_diagnostics(gen_question, contexts)
            if body.get("stream"):
                self._ask_stream(gen_question, contexts, sources, history=history,
                                 expanded_terms=expanded_terms, kind=result.kind,
                                 data=result.data, display_question=understanding.contract_question,
                                 request_started=request_started, retrieval_seconds=retrieval_seconds,
                                 conversation=conversation, diagnostics=diagnostics)
            else:
                answer, answer_sources = self._answer_with_history(
                    engine,
                    gen_question,
                    contexts,
                    history,
                    sources,
                    contract_question=understanding.contract_question,
                    diagnostics=diagnostics,
                )
                payload = {"answer": answer, "sources": answer_sources, "kind": result.kind,
                           "expanded_terms": expanded_terms, "data": result.data,
                           "timing": self._ask_timing(request_started, retrieval_seconds=retrieval_seconds),
                           "conversation": conversation}
                clarification_sources = self._clarification_source_payloads()
                if clarification_sources:
                    payload["clarification_sources"] = clarification_sources
                context_passages = self._context_passage_payloads()
                if context_passages:
                    payload["context_passages"] = context_passages
                if diagnostics is not None:
                    payload["diagnostics"] = diagnostics
                self._json(payload)
        elif parsed.path == "/api/ask/llama-index":
            body = self._read_json()
            if 'scope' in body:
                self._json({'error': '实验问答入口不支持资料范围，请使用 /api/ask。',
                            'code': 'unsupported_ask_scope'}, HTTPStatus.BAD_REQUEST)
                return
            question = str(body.get("question", "")).strip()
            if not question:
                self._json({"error": "问题不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                self._json(self._llama_index_answer(question))
            except Exception as exc:
                self._json({"error": f"LlamaIndex 实验问答失败: {exc}"}, HTTPStatus.SERVICE_UNAVAILABLE)
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/tags/remove"):
            note_id = int(parsed.path[len("/api/notes/"):-len("/tags/remove")])
            body = self._read_json()
            try:
                note = self.server.store.remove_group_tag(note_id, str(body.get("tag", "")))
            except (KeyError, ValueError) as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._json(note.as_dict())
        elif parsed.path == "/api/notes/reorder":
            body = self._read_json()
            try:
                self.server.store.move_note(
                    int(body.get("note_id")), int(body.get("target_note_id")), bool(body.get("after"))
                )
            except (KeyError, TypeError, ValueError) as exc:
                self._json({"error": str(exc) or "无法调整该笔记的位置"}, HTTPStatus.BAD_REQUEST)
                return
            self._json({"ok": True})
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/intelligence"):
            note_id = int(parsed.path.split("/")[-2])
            self.server.intelligence_service.enqueue(note_id, apply=True)
            self._json(self.server.store.get_note(note_id).as_dict(), HTTPStatus.ACCEPTED)
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/ocr"):
            note_id = int(parsed.path.split("/")[-2])
            note = self.server.store.get_note(note_id)
            if not note.attachment_path:
                self._json({"error": "这条笔记没有图片"}, HTTPStatus.BAD_REQUEST)
                return
            self.server.ocr_service.enqueue(note_id)
            self._json(self.server.store.get_note(note_id).as_dict(), HTTPStatus.ACCEPTED)
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/tabs"):
            # 为笔记新建页签
            parent_note_id = int(parsed.path.split("/")[-2])
            body = self._read_json()
            tab_name = str(body.get("tab_name", "")).strip()
            try:
                note = self.server.store.create_note(
                    title=tab_name or "新页签",
                    content=body.get("content", ""),
                    parent_note_id=parent_note_id,
                    tab_name=tab_name,
                    ai_status="pending" if self.server.config.ai_auto_apply else "not_requested",
                )
            except ValueError as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self.server.embedding_service.enqueue(note.id)
            if self.server.config.ai_auto_apply:
                self.server.intelligence_service.enqueue(note.id)
            self._json(note.as_dict(), HTTPStatus.CREATED)
        elif parsed.path.startswith("/api/versions/") and parsed.path.endswith("/restore"):
            # POST /api/versions/{id}/restore - 恢复到指定历史版本
            version_id = int(parsed.path[len("/api/versions/"):-len("/restore")])
            self._read_json()  # 消费空 body
            try:
                note = self.server.store.restore_version(version_id)
                self.server.embedding_service.enqueue(note.id)
                self._json(note.as_dict())
            except KeyError as exc:
                self._json({"error": str(exc)}, HTTPStatus.NOT_FOUND)
        elif parsed.path in ('/api/app-update/check', '/api/app-update/start'):
            self._validate_local_cancellation()
            if self.headers.get('X-PocketMemory-Update') != '1':
                raise ValueError('请从应用内软件更新入口操作')
            body = self._read_json()
            if body != {}:
                raise ValueError('软件更新不接受自选目录或下载地址')
            if parsed.path.endswith('/check'):
                self._json(self.server.app_updates.check_async())
            else:
                self.server.app_updates.data_dir = self.server.store.data_dir.resolve()
                self.server.app_updates.config = self.server.config
                from pocket_memory.safe_update import UpdateError
                try:
                    self._json(self.server.app_updates.start_update())
                except UpdateError as exc:
                    self._json({'error': str(exc)}, HTTPStatus.CONFLICT)
        elif parsed.path == "/api/settings/migrate":
            body = self._read_json()
            target_value = str(body.get("data_dir", "")).strip()
            if not target_value:
                self._json({"error": "data_dir 不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            target = Path(target_value).expanduser()
            migrated = self.server.migrate_data_dir(target)
            self.server.config.set_data_dir(migrated)
            self._json({"data_dir": str(migrated)})
        elif parsed.path == "/api/settings/switch-data-dir":
            body = self._read_json()
            target_value = str(body.get("data_dir", "")).strip()
            if not target_value:
                self._json({"error": "data_dir 不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            selected = self.server.switch_data_dir(Path(target_value).expanduser())
            self.server.config.set_data_dir(selected)
            self._json({"data_dir": str(selected)})
        elif parsed.path == "/api/settings/theme":
            body = self._read_json()
            theme = str(body.get("theme", "")).strip()
            if not theme:
                self._json({"error": "theme 不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            self.server.config.set_theme(theme)
            self._json({"theme": theme})
        elif parsed.path == "/api/settings/background":
            body = self._read_json()
            data_url = str(body.get("image_data_url", "")).strip()
            if not data_url:
                self._json({"error": "image_data_url 不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            url = self._save_custom_asset("background-custom", data_url)
            self._json({"url": url})
        elif parsed.path == "/api/settings/ai-mode":
            body = self._read_json()
            enabled = bool(body.get("auto_apply", True))
            self.server.config.set_ai_auto_apply(enabled)
            self.server.intelligence_service.auto_apply = enabled
            self._json({"ai_auto_apply": enabled})
        elif parsed.path == "/api/settings/ai-warmup":
            body = self._read_json()
            enabled = bool(body.get("enabled", True))
            self.server.config.set_ai_warmup_on_start(enabled)
            if enabled:
                self.server.intelligence_service.warm_up()
            self._json({
                "ai_warmup_on_start": enabled,
                "warming": self.server.intelligence_service.warming_up,
            })
        elif parsed.path == "/api/settings/performance-mode":
            body = self._read_json()
            raw_mode = str(body.get("mode", "auto")).strip().lower()
            from pocket_memory.hardware_profile import VALID_PERFORMANCE_MODES
            if raw_mode not in VALID_PERFORMANCE_MODES:
                self._json({"error": f"不支持的性能档位: {raw_mode}"}, HTTPStatus.BAD_REQUEST)
                return
            saved_mode = self.server.config.set_performance_mode(raw_mode)
            profile = self.server.intelligence_service.set_performance_mode(saved_mode)
            self._json({
                "performance_mode": saved_mode,
                "hardware_profile": profile,
            })
        elif parsed.path == "/api/settings/ai-provider":
            body = self._read_json()
            from pocket_memory.remote_llm import PROVIDER_PRESETS, VALID_AI_PROVIDERS
            raw_provider = str(body.get("provider", "local")).strip().lower()
            if raw_provider not in VALID_AI_PROVIDERS:
                self._json({"error": f"不支持的引擎模式: {raw_provider}"}, HTTPStatus.BAD_REQUEST)
                return
            preset = PROVIDER_PRESETS[raw_provider]
            base_url = str(body.get("base_url") or preset["base_url"]).strip()
            model_name = str(body.get("model_name") or preset["default_model"]).strip()
            api_key_in = body.get("api_key")
            api_key_to_save = None if api_key_in is None else str(api_key_in).strip()
            effective_key = (
                self.server.config.remote_api_key
                if api_key_to_save is None
                else api_key_to_save
            )
            if raw_provider != "local":
                if not base_url or not model_name:
                    self._json({"error": "请填写完整的服务地址与模型名称"}, HTTPStatus.BAD_REQUEST)
                    return
                if preset.get("requires_key") and not effective_key:
                    self._json({"error": f"请填写 {preset['label']} 的 API 密钥"}, HTTPStatus.BAD_REQUEST)
                    return
            saved = self.server.config.set_ai_provider(
                provider=raw_provider,
                base_url=base_url,
                model_name=model_name,
                api_key=api_key_to_save,
            )
            status = self.server.intelligence_service.configure_provider(
                provider=raw_provider,
                base_url=saved["remote_base_url"],
                model_name=saved["remote_model_name"],
                api_key=effective_key,
            )
            invalidate = getattr(self.server.rag_pipeline, "invalidate", None)
            if callable(invalidate):
                invalidate("provider_switch")
            self._json({**saved, "status": status})
        elif parsed.path == "/api/settings/ai-provider/test":
            body = self._read_json()
            from pocket_memory.remote_llm import PROVIDER_PRESETS, RemoteOpenAICompatibleLLM, normalize_ai_provider
            prov = normalize_ai_provider(body.get("provider", "custom"))
            if prov == "local":
                self._json({"ok": True, "model": "local-gguf", "reply": "本机私密模式无需联网测试"})
                return
            preset = PROVIDER_PRESETS[prov]
            base_url = str(body.get("base_url") or preset["base_url"]).strip()
            model_name = str(body.get("model_name") or preset["default_model"]).strip()
            raw_key = body.get("api_key")
            effective_key = self.server.config.remote_api_key if raw_key is None else str(raw_key).strip()
            try:
                probe_llm = RemoteOpenAICompatibleLLM(
                    provider=prov,
                    base_url=base_url,
                    model_name=model_name,
                    api_key=effective_key,
                    timeout=15.0,
                )
                self._json(probe_llm.test_connection())
            except Exception as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        elif parsed.path == "/api/tags/merge":
            body = self._read_json()
            try:
                affected = self.server.store.merge_tags(str(body.get("from", "")), str(body.get("to", "")))
            except (KeyError, ValueError) as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            self._json({"affected_notes": affected})
        elif parsed.path == "/api/tools":
            body = self._read_json()
            user_input = str(body.get("input", "")).strip()
            if not user_input:
                self._json({"error": "输入不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            intent = self.server.intelligence_service.engine.parse_tool_intent(user_input)
            tool_name = intent.get("tool", "none")
            if tool_name == "none":
                self._json(intent)
                return
            args = intent.get("args", {}) or {}
            result = self.server.tool_registry.execute(tool_name, args)
            self._json({"tool": tool_name, "args": args, "result": result})
        elif parsed.path == "/api/tools/timers/cancel":
            body = self._read_json()
            timer_id = str(body.get("timer_id", ""))
            ok = self.server.tool_registry.cancel_timer(timer_id)
            self._json({"ok": ok})
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/pin"):
            note_id = int(parsed.path[len("/api/notes/"):-len("/pin")])
            new_value = self.server.store.toggle_pin(note_id)
            self._json({"id": note_id, "pinned": new_value})
        elif parsed.path.startswith("/api/notes/") and parsed.path.endswith("/favorite"):
            note_id = int(parsed.path[len("/api/notes/"):-len("/favorite")])
            new_value = self.server.store.toggle_favorite(note_id)
            self._json({"id": note_id, "favorite": new_value})
        elif parsed.path == "/api/shutdown":
            # 优雅退出：仅接受本机请求，先响应再异步关闭
            self._json({"ok": True, "message": "shutting down"})
            threading.Thread(target=self._async_shutdown, name="pocket-memory-shutdown", daemon=True).start()
        elif parsed.path == "/api/intelligence/retry":
            self._read_json()
            started = self.server.intelligence_service.retry_model()
            self._json({"ok": True, "started": started,
                        "warming": self.server.intelligence_service.warming_up}, HTTPStatus.ACCEPTED)
        elif parsed.path == "/api/intelligence/unload":
            # 手动卸载 LLM 模型，释放内存（不影响 server 运行）
            self.server.intelligence_service.unload_model()
            self._json({"ok": True, "message": "model unloaded"})
        elif parsed.path == "/api/intelligence/models":
            # 切换 LLM 模型：先卸载当前模型，更新配置，下次调用自动加载新模型
            body = self._read_json()
            model_rel = str(body.get("model_path", "")).strip()
            if not model_rel:
                self._json({"error": "model_path 不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                self.server.intelligence_service.switch_model(model_rel)
                self.server.config.set_llm_model_path(model_rel)
                self._json({"ok": True, "message": "模型已切换，下次调用时自动加载"})
            except FileNotFoundError as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        elif parsed.path == "/api/models/default-download":
            self._read_json()
            self._json(self.server.model_download_service.start(), HTTPStatus.ACCEPTED)
        elif parsed.path == "/api/models/default-download/cancel":
            self._read_json()
            self._json(self.server.model_download_service.cancel(), HTTPStatus.ACCEPTED)
        elif parsed.path == "/api/onboarding/complete":
            # 标记已完成引导（写入 .onboarded 文件，持久化到磁盘）
            marker = self.server.store.data_dir / ".onboarded"
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.write_text("1", encoding="utf-8")
            self._json({"ok": True})
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _async_shutdown(self) -> None:
        """异步关闭 server：等待响应发送完成后退出。"""
        import time
        time.sleep(0.3)  # 等待 HTTP 响应发送完毕
        logger.info("收到 shutdown 请求，开始关闭 server")
        self.server._shutdown_requested = True
        # shutdown() 必须在非 serve_forever 线程调用，当前已在 handler 线程
        self.server.shutdown()

    def _handle_put(self) -> None:
        parsed = urlparse(self.path)
        if self._retired_table_analysis(parsed.path):
            return
        if not self._validate_note_library_write(parsed.path):
            return
        if parsed.path.startswith("/api/documents/") and parsed.path.endswith("/file"):
            document_id = int(parsed.path[len("/api/documents/"):-len("/file")])
            body = self._read_json()
            previous = self.server.store.get_document(document_id)
            document = self.server.store.replace_document_from_data_url(
                document_id, body.get("name", ""), body.get("data_url", "")
            )
            if document.status in {"pending", "failed"}:
                self.server.document_service.enqueue(document.id)
            payload = self.server.store.get_document(document.id).as_dict()
            payload["reused"] = previous.sha256 == document.sha256 and previous.file_type == document.file_type
            self._json(payload, HTTPStatus.ACCEPTED)
        elif parsed.path.startswith("/api/notes/"):
            note_id = int(parsed.path.rsplit("/", 1)[1])
            body = self._read_json()
            # 部分更新：只有 body 中出现的字段才更新，其余保持原值
            kwargs = {}
            if "title" in body:
                kwargs["title"] = body["title"]
            if "content" in body:
                kwargs["content"] = body["content"]
            if "category" in body:
                kwargs["category"] = body["category"]
            if "subcategory" in body:
                kwargs["subcategory"] = body["subcategory"]
            if "tags" in body:
                kwargs["tags"] = body["tags"]
            if "folder_id" in body:
                kwargs["folder_id"] = body["folder_id"]
            if "tab_name" in body:
                kwargs["tab_name"] = body["tab_name"]
            autosave = body.get("autosave", False)
            if not isinstance(autosave, bool):
                self._json({"error": "自动保存参数无效"}, HTTPStatus.BAD_REQUEST)
                return
            if "expected_content" in body:
                kwargs["expected_content"] = body["expected_content"]
            if autosave:
                if "expected_content" not in body or "content" not in body:
                    self._json({"error": "自动保存缺少正文或保存基线"}, HTTPStatus.BAD_REQUEST)
                    return
                kwargs["autosave"] = True
            previous = self.server.store.get_note(note_id)
            try:
                note = self.server.store.update_note(note_id, **kwargs)
            except NoteContentConflict as exc:
                self._json({"error": str(exc), "code": "content_conflict"}, HTTPStatus.CONFLICT)
                return
            except ValueError as exc:
                self._json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return
            if not autosave or previous.content != note.content:
                # Make current text searchable; coalesce expensive 4B work.
                self.server.embedding_service.enqueue(note.id)
                if self.server.config.ai_auto_apply:
                    if autosave:
                        self.server.intelligence_service.enqueue(note.id, delay=15)
                    else:
                        self.server.intelligence_service.enqueue(note.id)
            self._json(self._note_with_tabs(note))
        elif parsed.path.startswith("/api/folders/"):
            folder_id = int(parsed.path.rsplit("/", 1)[1])
            body = self._read_json()
            name = str(body.get("name", "")).strip()
            if not name:
                self._json({"error": "名称不能为空"}, HTTPStatus.BAD_REQUEST)
                return
            folder = self.server.store.update_folder(folder_id, name)
            self._json(folder)
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _handle_delete(self) -> None:
        parsed = urlparse(self.path)
        if self._retired_table_analysis(parsed.path):
            return
        if not self._validate_note_library_write(parsed.path):
            return
        if parsed.path.startswith('/api/drafts/'):
            self._handle_drafts('DELETE', parsed.path[len('/api/drafts/'):])
            return
        if parsed.path.startswith('/api/report-workspace'):
            self._validate_local_cancellation()
            parts = parsed.path.strip('/').split('/')
            if len(parts) != 3 or parts[:2] != ['api', 'report-workspace']:
                raise KeyError('report route')
            self._json(self.server.report_workspace.delete(parts[2], self._read_json().get('version')))
            return
        if parsed.path.startswith("/api/notes/"):
            note_id = int(parsed.path.rsplit("/", 1)[1])
            self.server.store.delete_note(note_id)
            self._json({"deleted": note_id})
        elif parsed.path.startswith("/api/documents/"):
            document_id = int(parsed.path[len("/api/documents/"):])
            self.server.store.delete_document(document_id)
            self._json({"deleted": document_id})
        elif parsed.path.startswith("/api/folders/"):
            folder_id = int(parsed.path.rsplit("/", 1)[1])
            self.server.store.delete_folder(folder_id)
            self._json({"deleted": folder_id})
        elif parsed.path == "/api/settings/background":
            self._delete_custom_asset("background-custom")
            self._json({"ok": True})
        else:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def _retired_table_analysis(self, path: str) -> bool:
        if path != '/api/table-analysis' and not path.startswith('/api/table-analysis/'):
            return False
        # Keep historical files intact; even stale pages cannot create or save analyses.
        self._json({
            'error': '独立 Excel 分析功能已下线。可返回资料汇编，或在笔记中继续导入 Excel 资料。',
            'code': 'table_analysis_retired',
            'return_url': '/reports.html',
        }, HTTPStatus.GONE)
        return True

    def _custom_asset_url(self, prefix: str) -> str | None:
        data_dir = self.server.store.data_dir
        for ext in ("png", "jpg", "jpeg", "webp", "gif", "bmp"):
            target = data_dir / f"{prefix}.{ext}"
            if target.is_file():
                return f"/data/{prefix}.{ext}"
        return None

    def _save_custom_asset(self, prefix: str, data_url: str) -> str:
        match = re.fullmatch(r"data:image/([a-zA-Z0-9.+-]+);base64,(.+)", data_url, re.DOTALL)
        if not match:
            self._json({"error": "无效的图片数据"}, HTTPStatus.BAD_REQUEST)
            raise _SilentAbort()
        ext = {"jpeg": "jpg", "svg+xml": "svg"}.get(match.group(1).lower(), match.group(1).lower())
        if ext not in {"png", "jpg", "webp", "gif", "bmp"}:
            self._json({"error": "暂不支持这种图片格式"}, HTTPStatus.BAD_REQUEST)
            raise _SilentAbort()
        data_dir = self.server.store.data_dir
        # 清除同 prefix 的旧文件
        for old_ext in ("png", "jpg", "jpeg", "webp", "gif", "bmp"):
            (data_dir / f"{prefix}.{old_ext}").unlink(missing_ok=True)
        try:
            image_bytes = base64.b64decode(match.group(2), validate=True)
        except binascii.Error:
            self._json({"error": "无效的图片数据"}, HTTPStatus.BAD_REQUEST)
            raise _SilentAbort()
        target = data_dir / f"{prefix}.{ext}"
        target.write_bytes(image_bytes)
        return f"/data/{prefix}.{ext}"

    def _delete_custom_asset(self, prefix: str) -> None:
        data_dir = self.server.store.data_dir
        for ext in ("png", "jpg", "jpeg", "webp", "gif", "bmp"):
            (data_dir / f"{prefix}.{ext}").unlink(missing_ok=True)

    def _validate_note_library_write(self, path: str) -> bool:
        # All three write handlers run under operation_lock. An editor opened
        # before another window switched libraries must not write matching IDs
        # into the newly active library. Older clients omit this optional header.
        if not any(path == prefix or path.startswith(prefix + '/') for prefix in ('/api/notes', '/api/documents')):
            return True
        expected = self.headers.get('X-PocketMemory-Library')
        if expected is None and path.startswith('/api/documents') and self.command == 'GET':
            expected = parse_qs(urlparse(self.path).query).get('library', [None])[0]
        if expected is None:
            return True
        from pocket_memory.drafts import library_identity
        if expected != library_identity(self.server.store.data_dir):
            message = ('资料库已经切换，本次导入或修改未写入其他资料库，请切回原资料库后重试'
                       if path.startswith('/api/documents') else
                       '资料库已经切换，本次修改未写入其他资料库，请保留草稿后重新打开笔记')
            self._json({'error': message,
                        'code': 'library_mismatch'}, HTTPStatus.CONFLICT)
            return False
        return True

    def _handle_drafts(self, method: str, draft_id: str | None = None) -> None:
        from pocket_memory.drafts import DraftStore, DraftConflict, DraftStorageError
        self._validate_local_cancellation()
        body = self._read_json() if method != 'GET' else {}
        try:
            # Resolve the active library under the same lock as switching it.
            # Draft writes deliberately do not enqueue indexing or AI work.
            with self.server.operation_lock:
                if self.server._closing:
                    self._safe_error(HTTPStatus.SERVICE_UNAVAILABLE, '应用正在关闭，草稿尚未确认保存')
                    return
                store = DraftStore(self.server.store.data_dir)
                if method == 'GET':
                    result = store.list()
                elif method == 'POST':
                    result = store.save(body)
                else:
                    result = store.close(draft_id, body.get('library_id'))
            self._json(result)
        except DraftConflict as exc:
            payload = {'error': str(exc), 'code': exc.code}
            if exc.current is not None:
                payload['draft'] = exc.current
            self._json(payload, HTTPStatus.CONFLICT)
        except DraftStorageError as exc:
            self._json({'error': str(exc), 'code': 'draft_storage_error'}, HTTPStatus.SERVICE_UNAVAILABLE)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json({"error": "无效的 Content-Length"}, HTTPStatus.BAD_REQUEST)
            raise _SilentAbort()
        if length < 0 or length > MAX_JSON_BODY:
            self._json({"error": "请求体过大"}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            raise _SilentAbort()
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._json({"error": "无效的 JSON"}, HTTPStatus.BAD_REQUEST)
            raise _SilentAbort()
        if not isinstance(payload, dict):
            self._json({"error": "JSON 请求体必须是对象"}, HTTPStatus.BAD_REQUEST)
            raise _SilentAbort()
        return payload

    def _note_with_tabs(self, note) -> dict:
        """返回 note dict 并附带 tab_count（子页签数量）和 backlink_count（反链数）。"""
        payload = note.as_dict()
        payload["tab_count"] = self.server.store.tab_count(note.id)
        payload["backlink_count"] = self.server.store.backlink_count(note.id)
        return payload

    @staticmethod
    def _filters(query: str) -> dict:
        parameters = parse_qs(query)
        result = {
            key: parameters[key][0]
            for key in ("category", "subcategory", "tag", "since")
            if parameters.get(key, [""])[0]
        }
        if parameters.get("favorite", [""])[0].lower() in {"1", "true", "yes"}:
            result["favorite"] = True
        if parameters.get("folder_id", [""])[0]:
            try:
                result["folder_id"] = int(parameters["folder_id"][0])
            except ValueError:
                pass
        return result

    def _json(self, payload: object, status: HTTPStatus = HTTPStatus.OK) -> None:
        if isinstance(payload, dict) and urlparse(self.path).path == '/api/ask':
            scope_payload = getattr(self, '_current_ask_scope_payload', None)
            if scope_payload is not None:
                payload = dict(payload, data=dict(payload.get('data') or {}, ask_scope=scope_payload))
        if isinstance(payload, dict) and isinstance(payload.get('answer'), str) and 'sources' in payload:
            from pocket_memory.qa_feedback import scope_key
            payload = dict(payload, feedback_scope=scope_key(self.server.store.data_dir, self.server.preview_epoch))
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        with final_response():
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def _handle_update_check(self) -> None:
        """从服务器获取 version.json，与当前版本比较，返回是否有更新。"""
        if not UPDATE_CHECK_URL:
            self._json({"has_update": False, "current_version": APP_VERSION, "enabled": False})
            return
        try:
            with urlopen(UPDATE_CHECK_URL, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except (URLError, json.JSONDecodeError, OSError) as exc:
            logger.debug("版本检查失败: %s", exc)
            self._json({"has_update": False, "current_version": APP_VERSION})
            return

        latest = str(data.get("version", "0.0.0"))

        def _parse(ver: str) -> tuple[int, ...]:
            parts = []
            for p in ver.split("."):
                try:
                    parts.append(int(p))
                except ValueError:
                    parts.append(0)
            return tuple(parts)

        has_update = _parse(latest) > _parse(APP_VERSION)
        self._json({
            "has_update": has_update,
            "current_version": APP_VERSION,
            "latest_version": latest,
            "download_url": data.get("download_url", ""),
            "release_notes": data.get("release_notes", ""),
        })

    def _export_json(self) -> None:
        """导出全部笔记为 JSON 文件，由浏览器负责保存。"""
        from datetime import datetime
        notes = self.server.store.export_all_notes()
        payload = {
            "exported_at": datetime.now().isoformat(timespec="seconds"),
            "data_dir": str(self.server.store.data_dir),
            "count": len(notes),
            "notes": notes,
        }
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        filename = f"pocket-memory-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"

        self._send_download(body, filename, "application/json; charset=utf-8")

    def _export_backup(self) -> None:
        """导出完整 ZIP，并交由浏览器保存，避免写入用户下载目录。"""
        from datetime import datetime

        filename = f"pocket-memory-backup-{datetime.now().strftime('%Y%m%d-%H%M%S')}.zip"
        with tempfile.NamedTemporaryFile(prefix="pocket-memory-backup-", suffix=".zip", delete=False) as temp_file:
            backup_path = Path(temp_file.name)
        try:
            self.server.store.create_backup(backup_path)
            self._send_download_file(backup_path, filename, "application/zip")
        finally:
            backup_path.unlink(missing_ok=True)

    def _graph(self) -> None:
        """生成知识图谱数据：节点=笔记+标签，边=标签归属+[[双链]]。

        优化：
        - 标签节点仅保留出现在 3 篇及以上笔记中的，减少噪声
        - 每个节点附带 degree（连接数），前端据此过滤孤立节点
        - 孤立笔记节点（无标签、无双链）仍返回，前端默认折叠
        """
        # 欢迎页是产品引导，不是用户知识资产；不把它混入关系图。
        notes = [note for note in self.server.store.export_notes() if note.get("source_type") != "welcome"]
        all_nodes: list[dict] = []
        edges: list[dict] = []
        tag_counts: dict[str, int] = {}

        for note in notes:
            for tag in note.get("tags") or []:
                name = str(tag).strip()
                if name:
                    tag_counts[name] = tag_counts.get(name, 0) + 1

        # 标签阈值提高到 3，减少噪声
        keep_tags = {name for name, count in tag_counts.items() if count >= 3}

        for note in notes:
            all_nodes.append({
                "id": f"note:{note['id']}",
                "label": note.get("title") or "无标题",
                "type": "note",
                "category": note.get("category") or "其他",
                "noteId": note["id"],
                "pinned": bool(note.get("pinned")),
            })
            for tag in note.get("tags") or []:
                name = str(tag).strip()
                if name in keep_tags:
                    edges.append({"source": f"note:{note['id']}", "target": f"tag:{name}", "type": "tag"})

        for name, count in tag_counts.items():
            if name in keep_tags:
                all_nodes.append({"id": f"tag:{name}", "label": name, "type": "tag", "count": count})

        # 双链边：直接读 note_links 持久化表（仅有效链接）
        link_rows = self.server.store.connection.execute(
            "SELECT source_id, target_id FROM note_links WHERE target_id IS NOT NULL"
        ).fetchall()
        for row in link_rows:
            if row["source_id"] != row["target_id"]:
                edges.append({
                    "source": f"note:{row['source_id']}",
                    "target": f"note:{row['target_id']}",
                    "type": "link",
                })

        # 失效链接：target_id 为 NULL 的出链。
        # 目标笔记不存在，用虚拟节点表示（红色空心），前端用 showBroken 开关控制显示。
        # 同一个失效标题被多篇笔记引用时，虚拟节点去重。
        broken_links = self.server.store.get_broken_links()
        broken_nodes_map: dict[str, dict] = {}
        for bl in broken_links:
            bid = f"broken:{bl['target_title']}"
            if bid not in broken_nodes_map:
                broken_nodes_map[bid] = {
                    "id": bid,
                    "label": bl["target_title"],
                    "type": "broken",
                }
            edges.append({
                "source": f"note:{bl['source_id']}",
                "target": bid,
                "type": "broken",
            })
        all_nodes.extend(broken_nodes_map.values())

        # 去重边
        seen: set[tuple] = set()
        unique_edges: list[dict] = []
        for edge in edges:
            key = (tuple(sorted([edge["source"], edge["target"]])), edge["type"])
            if key not in seen:
                seen.add(key)
                unique_edges.append(edge)

        # 计算每个节点的连接数（degree），前端据此过滤孤立节点
        degree: dict[str, int] = {}
        for edge in unique_edges:
            degree[edge["source"]] = degree.get(edge["source"], 0) + 1
            degree[edge["target"]] = degree.get(edge["target"], 0) + 1
        for node in all_nodes:
            node["degree"] = degree.get(node["id"], 0)

        self._json({"nodes": all_nodes, "edges": unique_edges})

    def _generate_moc(self) -> None:
        """为指定文件夹生成 MOC（Map of Content）笔记。

        流程：收集 folder 下笔记 → LLM 生成 MOC 内容 → 创建笔记（含 [[双链]]）→ 仅入向量队列。
        """
        body = self._read_json()
        folder_id = body.get("folder_id")
        category = body.get("category")  # 可选：按分类而非文件夹生成
        if folder_id is None and not category:
            self._json({"error": "需要指定 folder_id 或 category"}, HTTPStatus.BAD_REQUEST)
            return

        store = self.server.store
        if folder_id is not None:
            notes = store.list_notes(limit=100000, folder_id=folder_id)
            folder = store.get_folder(folder_id) if hasattr(store, "get_folder") else None
            scope_name = folder.get("name", "未分类") if folder else "未分类"
        else:
            notes = store.list_notes(limit=100000, category=category)
            scope_name = category

        if not notes:
            self._json({"error": f"「{scope_name}」下没有笔记，无法生成 MOC"}, HTTPStatus.BAD_REQUEST)
            return

        # 过滤掉已有 MOC 笔记：避免把上一次的 MOC 内容当作"笔记"再喂给 LLM，
        # 否则会 MOC 套 MOC，内容滚雪球累积，且 LLM 会照搬旧 MOC 里的占位符。
        moc_prefix = "🗺️ MOC:"
        notes_for_moc = [n for n in notes if not n.title.startswith(moc_prefix)]
        if not notes_for_moc:
            self._json({"error": f"「{scope_name}」下没有普通笔记（已排除已有 MOC），无法生成 MOC"}, HTTPStatus.BAD_REQUEST)
            return

        # 构造笔记摘要供 LLM 使用
        notes_summary = [
            {
                "title": n.title,
                "excerpt": (n.content or "")[:200],
                "tags": n.tags or [],
                "category": n.category,
            }
            for n in notes_for_moc
        ]

        # 调用 LLM 生成 MOC 内容（含 [[双链]]）
        engine = self.server.intelligence_service.engine
        try:
            moc_content = engine.generate_moc(scope_name, notes_summary)
        except Exception as exc:
            self._json({"error": f"MOC 生成失败: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            return

        # 已有同名 MOC 则更新内容（保留 note id，维持双链 target_id 有效），
        # 否则新建。避免重复生成导致 MOC 笔记堆积。
        moc_title = f"🗺️ MOC: {scope_name}"
        existing_moc = next((n for n in notes if n.title == moc_title), None)
        if existing_moc:
            moc_note = store.update_note(existing_moc.id, title=moc_title, content=moc_content)
        else:
            moc_note = store.create_note(
                title=moc_title,
                content=moc_content,
                category=category or scope_name,
                subcategory="",
                tags=["MOC"],
                folder_id=folder_id,
            )
        # 仅入向量队列（可搜索），不触发 AI 整理（MOC 不需要被分类）
        self.server.embedding_service.enqueue(moc_note.id)
        payload = self._note_with_tabs(moc_note)
        payload["updated"] = bool(existing_moc)
        self._json(payload, HTTPStatus.CREATED if not existing_moc else HTTPStatus.OK)

    @staticmethod
    def _ask_timing(request_started: float, *, retrieval_seconds: float,
                    first_token_seconds: float | None = None,
                    generation_seconds: float | None = None,
                    model_warm: bool | None = None) -> dict:
        """Build user-visible timing telemetry without retaining question content."""
        timing = {
            "retrieval_seconds": round(max(retrieval_seconds, 0.0), 3),
            "total_seconds": round(max(time.perf_counter() - request_started, 0.0), 3),
        }
        if first_token_seconds is not None:
            timing["first_token_seconds"] = round(max(first_token_seconds, 0.0), 3)
            # Retained QA emits verified answer text after generation, not the
            # first native token. Keep the old key for compatibility only.
            timing["first_answer_event_seconds"] = timing["first_token_seconds"]
        if generation_seconds is not None:
            timing["generation_seconds"] = round(max(generation_seconds, 0.0), 3)
        if model_warm is not None:
            timing["model_warm"] = model_warm
        details = performance_snapshot()
        if details is not None:
            timing["performance"] = details
            # Include queue wait in the headline total. This is server time,
            # starting at do_POST; it does not include network/browser delays.
            timing["queue_seconds"] = round(details.get('stages', {}).get(
                'request.lock_wait', {}).get('inclusive_seconds', 0.0), 3)
            timing["processing_seconds"] = round(max(
                timing["total_seconds"] - timing["queue_seconds"], 0.0), 3)
            timing["total_semantics"] = "server request including operation queue"
        return timing

    def _send_simple_stream(self, answer: str, kind: str, data: dict | None = None,
                            sources: list[dict] | None = None, timing: dict | None = None,
                            conversation: dict | None = None,
                            diagnostics: dict | None = None) -> None:
        """发送不含 token 流的 SSE：仅 sources + done，用于预生成答案（stats/taxonomy/列表型/空结果）。"""
        scope_payload = getattr(self, '_current_ask_scope_payload', None)
        if scope_payload is not None:
            data = dict(data or {}, ask_scope=scope_payload)
        check_cancelled()
        self._ask_headers_sent = True
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def write_event(payload: dict) -> None:
            with final_response() if payload.get('type') == 'done' else nullcontext():
                check_cancelled()
                self.wfile.write(f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()

        src = sources or []
        sources_event = {"type": "sources", "sources": src, "expanded_terms": [], "kind": kind,
                         "data": data or {}, "timing": timing or {}, "conversation": conversation or {}}
        done_event = {"type": "done", "answer": answer, "sources": src, "kind": kind,
                      "data": data or {}, "timing": timing or {}, "conversation": conversation or {}}
        from pocket_memory.qa_feedback import scope_key
        done_event['feedback_scope'] = scope_key(self.server.store.data_dir, self.server.preview_epoch)
        if diagnostics is not None:
            sources_event["diagnostics"] = diagnostics
            done_event["diagnostics"] = diagnostics
        write_event(sources_event)
        write_event(done_event)

    # 列表型意图的答案模板：用简短清单代替 LLM 流式复述笔记内容
    _LIST_ANSWER_TEMPLATES = {
        "time": "找到 {n} 条笔记：\n{list}",
        "metadata": "找到 {n} 条符合条件的笔记：\n{list}",
        "list": "找到 {n} 条相关笔记：\n{list}",
        "entity": "找到 {n} 条相关笔记：\n{list}",
        "related": "找到 {n} 条语义相关笔记：\n{list}",
    }

    def _build_list_answer(self, kind: str, sources: list[dict]) -> str:
        """生成列表型意图的简短答案：笔记标题清单，不复述笔记内容。"""
        if not sources:
            return "没有找到相关笔记。"
        template = self._LIST_ANSWER_TEMPLATES.get(kind, "找到 {n} 条笔记：\n{list}")
        lines = []
        for i, src in enumerate(sources, 1):
            title = src.get("title", "未命名笔记")
            reason = src.get("reason", "")
            # 时间意图带上创建时间；其他意图只显示标题
            if kind == "time" and reason:
                lines.append(f"{i}. {title}（{reason}）")
            else:
                lines.append(f"{i}. {title}")
        return template.format(n=len(sources), list="\n".join(lines))

    def _ask_stream(self, question: str, contexts: list[dict], sources: list[dict], history: list[dict] | None = None, expanded_terms: list[str] | None = None, kind: str = "qa", data: dict | None = None, display_question: str | None = None, request_started: float | None = None, retrieval_seconds: float = 0.0, conversation: dict | None = None, diagnostics: dict | None = None) -> None:
        """SSE 流式问答：先发 sources，再逐 token 发答案，最后发 done。"""
        scope_payload = getattr(self, '_current_ask_scope_payload', None)
        if scope_payload is not None:
            data = dict(data or {}, ask_scope=scope_payload)
        check_cancelled()
        self._ask_headers_sent = True
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()

        def write_event(data: dict) -> None:
            payload = json.dumps(data, ensure_ascii=False)
            try:
                with final_response() if data.get('type') == 'done' else nullcontext():
                    check_cancelled()
                    self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                # The browser stopped waiting. Do not send a second error to a
                # closed socket or log expected cancellation as a server fault.
                raise _SilentAbort() from None

        request_started = request_started if request_started is not None else time.perf_counter()
        engine = self.server.intelligence_service.engine
        model_warm = bool(getattr(engine, "model_loaded", False))
        sources_event = {"type": "sources", "sources": sources, "expanded_terms": expanded_terms or [],
                         "kind": kind, "data": data or {},
                         "timing": self._ask_timing(request_started, retrieval_seconds=retrieval_seconds,
                                                    model_warm=model_warm),
                         "conversation": conversation or {}}
        if diagnostics is not None:
            sources_event["diagnostics"] = diagnostics
        from pocket_memory.rag.source_preview import source_preview
        preview = source_preview(self.server, sources)
        if preview is not None:
            sources_event["source_preview"] = preview
        write_event(sources_event)

        full_answer = ""
        generation_started = time.perf_counter()
        first_token_at: float | None = None
        answer_stream = self._answer_stream_with_history(engine, question, contexts, history)
        try:
            for delta in answer_stream:
                check_cancelled()
                if first_token_at is None and delta:
                    first_token_at = time.perf_counter()
                full_answer += delta
                write_event({"type": "token", "text": delta})
        except _SilentAbort:
            raise
        except Exception as exc:
            write_event({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
            return
        finally:
            close = getattr(answer_stream, 'close', None)
            if callable(close):
                close()

        check_cancelled()
        model_finished = time.perf_counter()
        clean_answer = getattr(self.server.intelligence_service.engine, "_clean_answer", None)
        cleaned = clean_answer(full_answer) if callable(clean_answer) else full_answer.strip()
        answer_before_contract = cleaned
        verification_started = time.perf_counter()
        cleaned, answer_sources = self.server.rag_pipeline.enforce_answer_contract(
            display_question or question, cleaned, sources
        )
        if diagnostics is not None:
            claim_summary = self._claim_verification_summary(
                display_question or question,
                cleaned,
                answer_sources,
            )
            diagnostics["generation"] = {
                "model_ms": round((model_finished - generation_started) * 1000, 3),
                "first_token_ms": round((first_token_at - generation_started) * 1000, 3)
                if first_token_at else None,
            }
            diagnostics["verification"] = {
                "contract_ms": round((time.perf_counter() - verification_started) * 1000, 3),
                "source_count_before": len(sources),
                "source_count_after": len(answer_sources),
                "answer_changed": cleaned != answer_before_contract,
                **claim_summary,
            }
        timing = self._ask_timing(
            request_started,
            retrieval_seconds=retrieval_seconds,
            first_token_seconds=(first_token_at - request_started) if first_token_at else None,
            generation_seconds=time.perf_counter() - generation_started,
            model_warm=model_warm,
        )
        done_event = {"type": "done", "answer": cleaned, "sources": answer_sources,
                      "kind": kind, "data": data or {}, "timing": timing,
                      "conversation": conversation or {}}
        from pocket_memory.qa_feedback import scope_key
        done_event['feedback_scope'] = scope_key(self.server.store.data_dir, self.server.preview_epoch)
        clarification_sources = self._clarification_source_payloads()
        if clarification_sources:
            done_event["clarification_sources"] = clarification_sources
        context_passages = self._context_passage_payloads()
        if context_passages:
            done_event["context_passages"] = context_passages
        if diagnostics is not None:
            done_event["diagnostics"] = diagnostics
        write_event(done_event)

    def _clarification_source_payloads(self) -> list[dict]:
        method = getattr(self.server.rag_pipeline, "clarification_source_payloads", None)
        return method() if callable(method) else []

    def _context_passage_payloads(self) -> list[dict]:
        method = getattr(self.server.rag_pipeline, "context_passage_payloads", None)
        return method() if callable(method) else []

    @staticmethod
    def _accepts_history(method: Callable) -> bool:
        """Keep the engine adapter compatible with simple third-party engines."""
        try:
            parameters = inspect.signature(method).parameters.values()
        except (TypeError, ValueError):
            return True
        return any(
            parameter.name == "history" or parameter.kind is inspect.Parameter.VAR_KEYWORD
            for parameter in parameters
        )

    @staticmethod
    def _needs_action_target_clarification(question: str) -> bool:
        """单轮问答中，缺少对象的界面操作问题应先要求用户说清对象。"""
        compact = re.sub(r"\s+", "", str(question or ""))
        match = re.fullmatch(
            r"(?:为什么|为何|怎么)(?:会)?(?:不能|无法|不可以|没法)"
            r"(回退|删除|移除|清空|保存|上传|下载|导出|合并|还原|打开)[？?。！!]*",
            compact,
        )
        return bool(match)

    @staticmethod
    def _action_target_clarification_answer(question: str) -> str:
        action = re.search(r"(?:不能|无法|不可以|没法)(回退|删除|移除|清空|保存|上传|下载|导出|合并|还原|打开)", question)
        examples = {
            "回退": "为什么不能还原自动切片？",
            "还原": "为什么不能还原自动切片？",
            "删除": "为什么不能删除这条笔记？",
            "移除": "为什么不能删除这个标签？",
            "清空": "为什么不能清空笔记？",
            "保存": "为什么不能保存当前笔记？",
            "上传": "为什么不能上传这个文件？",
            "下载": "为什么不能下载模型？",
            "导出": "为什么不能导出完整备份？",
            "合并": "为什么不能合并这两个切片？",
            "打开": "为什么不能打开这个文档？",
        }
        target = action.group(1) if action else "操作"
        return f"请明确要{target}的对象或功能，例如“{examples.get(target, '当前操作为什么失败？')}”。"

    def _send_model_unavailable(self, engine, reason=None):
        model_path = getattr(engine, "model_path", None)
        model_missing = isinstance(model_path, Path) and not model_path.is_file()
        self._json({"error": engine.unavailable_reason if reason is None else reason,
                    "code": "model_missing" if model_missing else "model_runtime_unavailable",
                    "model_download": self.server.model_download_service.status()}, HTTPStatus.SERVICE_UNAVAILABLE)

    def _answer_with_history(
        self,
        engine,
        question: str,
        contexts: list[dict],
        history: list[dict],
        sources: list[dict],
        *,
        contract_question: str | None = None,
        diagnostics: dict | None = None,
    ) -> tuple[str, list[dict]]:
        method = engine.answer
        generation_started = time.perf_counter()
        if self._accepts_history(method):
            # Conversation history resolves retrieval only. It is not source
            # evidence and a small local model may otherwise repeat an earlier
            # unsupported answer as if it were a fact in the current response.
            answer = method(question, contexts, history=[])
        else:
            answer = method(question, contexts)
        model_finished = time.perf_counter()
        verification_started = time.perf_counter()
        contracted_answer, answer_sources = self.server.rag_pipeline.enforce_answer_contract(
            contract_question or question,
            answer,
            sources,
        )
        if diagnostics is not None:
            claim_summary = self._claim_verification_summary(
                contract_question or question,
                contracted_answer,
                answer_sources,
            )
            diagnostics["generation"] = {
                "model_ms": round((model_finished - generation_started) * 1000, 3),
            }
            diagnostics["verification"] = {
                "contract_ms": round((time.perf_counter() - verification_started) * 1000, 3),
                "source_count_before": len(sources),
                "source_count_after": len(answer_sources),
                "answer_changed": contracted_answer != str(answer or "").strip(),
                **claim_summary,
            }
        return contracted_answer, answer_sources

    def _claim_verification_summary(self, question: str, answer: str, sources: list[dict]) -> dict:
        """Return content-free claim verification counters for diagnostics."""
        mapping = self.server.rag_pipeline.answer_evidence_mapping(question, answer, sources)
        supported = sum(1 for item in mapping if item.get("status") == "supported")
        return {
            "claim_count": len(mapping),
            "supported_claim_count": supported,
            "unsupported_claim_count": len(mapping) - supported,
        }

    @classmethod
    def _answer_stream_with_history(cls, engine, question: str, contexts: list[dict], history: list[dict]):
        method = engine.answer_stream
        if cls._accepts_history(method):
            return method(question, contexts, history=[])
        return method(question, contexts)

    def _llama_index_answer(self, question: str) -> dict:
        root = Path(__file__).resolve().parent.parent
        python = root / ".venv-rag-frameworks" / "Scripts" / "python.exe"
        script = root / "scripts" / "llamaindex_query.py"
        if not python.is_file():
            raise RuntimeError("没有找到 .venv-rag-frameworks，请先安装 LlamaIndex 实验依赖")
        if not script.is_file():
            raise RuntimeError("没有找到 scripts/llamaindex_query.py")
        env = dict(os.environ)
        env.setdefault("HAYSTACK_TELEMETRY_ENABLED", "False")
        env.setdefault("HAYSTACK_HOME", str(root / ".haystack-test"))
        env.setdefault("PYTHONIOENCODING", "utf-8")
        completed = subprocess.run(
            [
                str(python),
                str(script),
                "--data-dir",
                str(self.server.store.data_dir),
                "--question",
                question,
            ],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=90,
            check=False,
        )
        if completed.returncode:
            raise RuntimeError(completed.stderr.strip() or completed.stdout.strip() or f"exit {completed.returncode}")
        lines = [line for line in completed.stdout.splitlines() if line.strip().startswith("{")]
        if not lines:
            raise RuntimeError(completed.stdout.strip() or "LlamaIndex 没有返回 JSON")
        return json.loads(lines[-1])

    def _file(self, path: Path, root: Path | None = None, status: HTTPStatus = HTTPStatus.OK) -> None:
        try:
            resolved = path.resolve()
            if root and not resolved.is_relative_to(root.resolve()):
                raise FileNotFoundError
            if not resolved.is_file():
                raise FileNotFoundError
            body = resolved.read_bytes()
        except FileNotFoundError:
            self._json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        content_type = mimetypes.guess_type(resolved.name)[0] or "application/octet-stream"
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if root == self.static_dir:
            self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_report_preview(self, body: bytes) -> None:
        # A saved report is a standalone document. Keep its HTML isolated from
        # the application's origin even if a future renderer permits rich text.
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Disposition", "inline")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "sandbox allow-scripts; default-src 'none'; "
                         "script-src 'unsafe-inline'; connect-src 'none'; "
                         "style-src 'unsafe-inline'; img-src data:; base-uri 'none'; "
                         "form-action 'none'; frame-ancestors 'self'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_download(self, body: bytes, filename: str, content_type: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", self._download_content_disposition(filename))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_download_file(self, path: Path, filename: str, content_type: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", self._download_content_disposition(filename))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(path.stat().st_size))
        self.end_headers()
        try:
            with path.open("rb") as source:
                shutil.copyfileobj(source, self.wfile, length=1024 * 1024)
        except (BrokenPipeError, ConnectionResetError):
            logger.info("备份下载在传输完成前被客户端取消")

    @staticmethod
    def _download_content_disposition(filename: str) -> str:
        """Build an HTTP-safe download header while retaining Chinese filenames."""
        name = Path(str(filename or "download")).name
        fallback = name.encode("ascii", "ignore").decode("ascii").replace('"', "_").replace("\\", "_") or "download"
        return f"attachment; filename=\"{fallback}\"; filename*=UTF-8''{quote(name, safe='')}"

    def log_message(self, format: str, *args: object) -> None:
        logger.info("%s - %s", self.address_string(), format % args)

    def _safe_error(self, status: HTTPStatus, message: str) -> None:
        """在异常处理路径中安全地返回错误 JSON。"""
        try:
            self._json({"error": message}, status)
        except Exception:
            pass  # 连接已断开等，无法写回响应
