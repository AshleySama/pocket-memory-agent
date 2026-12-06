# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Lightweight Model Context Protocol (MCP) stdio server for Pocket Memory.

Allows external AI coding/writing assistants (Claude Desktop, Cursor, Windsurf,
etc.) to search and read verified local notes and document chunks with exact
page/worksheet/tab provenance, without exposing any network port.

Usage:
  PocketMemory.exe --mcp
  python app.py --mcp --data-dir <path>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

MCP_PROTOCOL_VERSION = "2024-11-05"


def _tools_manifest() -> list[dict[str, Any]]:
    return [
        {
            "name": "search_pocket_memory",
            "description": (
                "Search the user's local Pocket Memory knowledge base (notes, multi-tab notes, "
                "PDFs, Word, Excel spreadsheets, and OCR images) and return matching excerpts "
                "with exact source IDs and page/sheet/tab provenance."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Keywords or natural-language question to search."},
                    "limit": {"type": "integer", "description": "Maximum results per type (1-15).", "default": 6},
                },
                "required": ["query"],
            },
        },
        {
            "name": "read_pocket_memory_source",
            "description": "Read the full saved text and provenance metadata of a specific note (including its tabs) or imported document.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "source_type": {"type": "string", "enum": ["note", "document"], "description": "Type of source to read."},
                    "source_id": {"type": "integer", "description": "Numeric ID returned by search_pocket_memory."},
                },
                "required": ["source_type", "source_id"],
            },
        },
        {
            "name": "save_pocket_memory_note",
            "description": "Create and save a new Markdown note into the user's local Pocket Memory library.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Title of the note."},
                    "content": {"type": "string", "description": "Markdown body content."},
                    "category": {"type": "string", "description": "Top-level category name (e.g., 工作, 技术, 学习).", "default": "工作"},
                },
                "required": ["title", "content"],
            },
        },
    ]


class PocketMemoryMcpHandler:
    """Stateless JSON-RPC 2.0 dispatcher bound to a local NoteStore."""

    def __init__(self, store: Any, embedding_service: Any = None) -> None:
        self.store = store
        self.embedding_service = embedding_service

    def handle_message(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        msg_id = message.get("id")
        params = message.get("params") or {}

        # Notifications have no id and expect no response.
        if msg_id is None:
            return None

        try:
            if method == "initialize":
                return self._result(msg_id, {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "pocket-memory", "version": "1.2.0"},
                })
            if method == "ping":
                return self._result(msg_id, {})
            if method == "tools/list":
                return self._result(msg_id, {"tools": _tools_manifest()})
            if method == "tools/call":
                return self._result(msg_id, self._call_tool(params.get("name", ""), params.get("arguments") or {}))
            return self._error(msg_id, -32601, f"Unsupported MCP method: {method}")
        except Exception as exc:
            return self._error(msg_id, -32000, str(exc))

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "search_pocket_memory":
            query = str(args.get("query") or "").strip()
            limit = max(1, min(15, int(args.get("limit") or 6)))
            if not query:
                return self._text_content("查询词不能为空。", is_error=True)

            note_hits = self.store.search_notes(query)[:limit]
            doc_hits = self.store.search_document_chunks(query, limit=limit)
            if self.embedding_service is not None:
                try:
                    sem_notes = self.embedding_service.semantic_search(query, limit=limit)
                    seen_n = {n.id for n in note_hits}
                    for item in sem_notes:
                        if item.id not in seen_n and len(note_hits) < limit:
                            note_hits.append(item)
                            seen_n.add(item.id)
                except Exception:
                    pass

            lines = [f"检索词：{query}"]
            if note_hits:
                lines.append("\n【匹配的本地笔记】")
                for n in note_hits:
                    loc = f"页签：{n.tab_name}" if getattr(n, "tab_name", "") else (n.category or "未分类")
                    snippet = (getattr(n, "matched_excerpt", None) or n.content or n.ocr_text or "")[:260].replace("\n", " ")
                    root_id = n.parent_note_id or n.id
                    lines.append(f"- [note:{root_id}] 《{n.title}》（{loc}）：{snippet}")
            if doc_hits:
                lines.append("\n【匹配的导入文档切片】")
                for d in doc_hits:
                    doc_id = d.get("document_id") or d.get("id")
                    title = d.get("original_name") or d.get("title") or "导入文档"
                    loc = d.get("source_location") or "文档切片"
                    snippet = str(d.get("matched_excerpt") or d.get("content") or "")[:260].replace("\n", " ")
                    lines.append(f"- [document:{doc_id}] 《{title}》（{loc}）：{snippet}")
            if not note_hits and not doc_hits:
                lines.append("未找到匹配的本地笔记或文档切片。")
            return self._text_content("\n".join(lines))

        if name == "read_pocket_memory_source":
            source_type = str(args.get("source_type") or "note").strip()
            source_id = int(args.get("source_id") or 0)
            if source_type == "note":
                group = self.store.get_note_group(source_id)
                parts = []
                for idx, tab in enumerate(group, 1):
                    tab_label = tab.tab_name or f"页签{idx}"
                    parts.append(f"## [{tab_label}] {tab.title}\n分类：{tab.category} / {tab.subcategory or '-'}\n\n{tab.content}")
                    if tab.ocr_text:
                        parts.append(f"\n[图片 OCR 识别文字]\n{tab.ocr_text}")
                return self._text_content("\n\n---\n\n".join(parts))
            if source_type == "document":
                doc = self.store.get_document(source_id)
                chunks = self.store.get_document_chunks(source_id)
                header = f"# 文档：《{doc.original_name}》（类型：{doc.file_type}，共 {len(chunks)} 个切片）"
                body = "\n\n".join(
                    f"### [{c.source_location or f'切片 {c.chunk_order + 1}'}]\n{c.content}"
                    for c in chunks[:30]
                )
                return self._text_content(f"{header}\n\n{body}")
            return self._text_content(f"不支持的 source_type: {source_type}", is_error=True)

        if name == "save_pocket_memory_note":
            title = str(args.get("title") or "").strip()
            content = str(args.get("content") or "").strip()
            category = str(args.get("category") or "工作").strip() or "工作"
            if not title or not content:
                return self._text_content("标题与正文均不能为空。", is_error=True)
            note = self.store.create_note(title=title, content=content, category=category, ai_status="not_requested")
            return self._text_content(f"已保存到本地 Pocket Memory：笔记 ID={note.id}，《{note.title}》（分类：{note.category}）")

        return self._text_content(f"未知工具：{name}", is_error=True)

    @staticmethod
    def _text_content(text: str, *, is_error: bool = False) -> dict[str, Any]:
        res: dict[str, Any] = {"content": [{"type": "text", "text": text}]}
        if is_error:
            res["isError"] = True
        return res

    @staticmethod
    def _result(msg_id: Any, payload: dict[str, Any]) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "result": payload}

    @staticmethod
    def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def run_mcp_stdio(data_dir: Path | None = None) -> int:
    from pocket_memory.config import AppConfig
    from pocket_memory.embedding import EmbeddingService
    from pocket_memory.storage import NoteStore

    cfg = AppConfig.load()
    resolved_dir = (data_dir or cfg.data_dir or (Path.home() / "AppData" / "Local" / "PocketMemory" / "data")).resolve()
    store = NoteStore(resolved_dir)
    emb = EmbeddingService(store)
    handler = PocketMemoryMcpHandler(store, emb)

    stdin = sys.stdin.buffer
    stdout = sys.stdout.buffer
    try:
        for raw_line in stdin:
            line = raw_line.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            reply = handler.handle_message(msg)
            if reply is not None:
                out = (json.dumps(reply, ensure_ascii=False) + "\n").encode("utf-8")
                stdout.write(out)
                stdout.flush()
    finally:
        store.close()
    return 0
