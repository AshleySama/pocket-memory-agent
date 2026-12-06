# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from pocket_memory.chunking import split_note_text
from pocket_memory.storage import Document, NoteStore


class DocumentExtractor:
    """Extract locally-readable content while retaining source locations."""

    # Most business-document paragraphs are short. Buffer them into a useful
    # retrieval unit instead of treating every visual paragraph as one chunk.
    target_size = 720
    max_chunk_size = 920
    min_chunk_size = 260
    overlap = 100
    PROFILES = {
        "precise": {"target_size": 500, "max_chunk_size": 700, "min_chunk_size": 180, "overlap": 80},
        "standard": {"target_size": 720, "max_chunk_size": 920, "min_chunk_size": 260, "overlap": 100},
        "context": {"target_size": 900, "max_chunk_size": 1200, "min_chunk_size": 360, "overlap": 120},
    }

    @classmethod
    def profile_settings(cls, profile: str | None) -> dict[str, int]:
        """Return a bounded profile; the standard profile remains the default."""
        return dict(cls.PROFILES.get(str(profile or "").lower(), cls.PROFILES["standard"]))

    @classmethod
    def extract(
        cls,
        document: Document,
        path: Path,
        ocr: Callable[[Path], str] | None = None,
        profile: str | None = None,
    ) -> list[dict]:
        handlers = {
            "txt": cls._extract_txt,
            "docx": cls._extract_docx,
            "xlsx": cls._extract_xlsx,
            "pdf": cls._extract_pdf,
        }
        handler = handlers.get(document.file_type.lower())
        if handler is None:
            raise ValueError(f"不支持的文件类型：{document.file_type}")
        settings = cls.profile_settings(profile or getattr(document, "chunk_profile", "standard"))
        return cls._bound_chunks(handler(document, path, ocr, settings), settings)

    @classmethod
    def _extract_txt(cls, document: Document, path: Path, _ocr=None, settings=None) -> list[dict]:
        data = path.read_bytes()
        for encoding in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
            try:
                text = data.decode(encoding)
                break
            except UnicodeDecodeError:
                text = ""
        if not text.strip():
            raise ValueError("TXT 文件没有可读取的文字")
        return cls._text_chunks(document.title, text, "正文", settings=settings)

    @classmethod
    def _extract_docx(cls, document: Document, path: Path, _ocr=None, settings=None) -> list[dict]:
        from docx import Document as WordDocument

        word = WordDocument(path)
        chunks: list[dict] = []
        section = ""
        paragraphs: list[str] = []

        def flush_paragraphs() -> None:
            nonlocal paragraphs
            if paragraphs:
                location = f"章节：{section}" if section else "正文"
                chunks.extend(cls._text_chunks(document.title, "\n\n".join(paragraphs), location, section=section, settings=settings))
                paragraphs = []

        for paragraph in word.paragraphs:
            text = paragraph.text.strip()
            if not text:
                continue
            style = str(getattr(paragraph.style, "name", ""))
            if style.lower().startswith("heading") or style.startswith("标题"):
                flush_paragraphs()
                section = text
            else:
                paragraphs.append(text)
        flush_paragraphs()

        for table_index, table in enumerate(word.tables, 1):
            rows = [[cell.text.strip().replace("\n", " ") for cell in row.cells] for row in table.rows]
            rows = [row for row in rows if any(row)]
            if not rows:
                continue
            headers = rows[0]
            batch: list[str] = []
            start_row = 2
            for row_index, row in enumerate(rows[1:] or rows, 2 if len(rows) > 1 else 1):
                values = [f"{headers[i] if i < len(headers) else f'列{i + 1}'}：{value}" for i, value in enumerate(row) if value]
                line = "；".join(values)
                if batch and len("\n".join(batch + [line])) > settings["target_size"]:
                    end_row = row_index - 1
                    chunks.append(cls._table_chunk(document.title, headers, batch, table_index, start_row, end_row, section))
                    batch = []
                    start_row = row_index
                if line:
                    batch.append(line)
            if batch:
                chunks.append(cls._table_chunk(document.title, headers, batch, table_index, start_row, start_row + len(batch) - 1, section))
        if not chunks:
            raise ValueError("Word 文档没有可提取的正文或表格")
        return chunks

    @classmethod
    def _table_chunk(cls, title, headers, rows, table_index, start_row, end_row, section) -> dict:
        section_label = f"章节：{section}，" if section else ""
        return {
            "title": title,
            "text": "表头：" + " | ".join(headers) + "\n" + "\n".join(rows),
            "location": f"{section_label}表格 {table_index}，第 {start_row}-{end_row} 行",
            "section": section,
            "cell_range": f"表格{table_index}:第{start_row}-{end_row}行",
        }

    @classmethod
    def _extract_xlsx(cls, document: Document, path: Path, _ocr=None, settings=None) -> list[dict]:
        from openpyxl import load_workbook

        workbook = load_workbook(path, read_only=True, data_only=False)
        displayed_workbook = load_workbook(path, read_only=True, data_only=True)
        chunks: list[dict] = []
        try:
            for sheet in workbook.worksheets:
                displayed_sheet = displayed_workbook[sheet.title]
                raw_grid: dict[tuple[int, int], object] = {}
                for r_idx, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    disp_row = [cell.value for cell in displayed_sheet[r_idx]]
                    for c_idx, val in enumerate(row, 1):
                        d_val = disp_row[c_idx - 1] if c_idx - 1 < len(disp_row) else None
                        raw_grid[(r_idx, c_idx)] = d_val if (isinstance(val, str) and val.strip().startswith("=") and d_val not in (None, "")) else val
                rows = []
                for row_number, row in enumerate(sheet.iter_rows(values_only=True), 1):
                    displayed = [cell.value for cell in displayed_sheet[row_number]]
                    values = [
                        cls._cell_text(
                            value,
                            displayed[index] if index < len(displayed) else None,
                            grid=raw_grid,
                        )
                        for index, value in enumerate(row)
                    ]
                    if any(values):
                        rows.append((row_number, values))
                if not rows:
                    continue
                header_index = cls._header_row_index(rows)
                header_row, headers = rows[header_index]
                headers = [value or f"列{index + 1}" for index, value in enumerate(headers)]
                batch: list[str] = []
                start_row = None
                end_row = None
                data_rows = rows[header_index + 1:] or rows[header_index:]
                for row_number, values in data_rows:
                    line = "；".join(
                        f"{headers[index] if index < len(headers) else f'列{index + 1}'}：{value}"
                        for index, value in enumerate(values) if value
                    )
                    if not line:
                        continue
                    proposed = "\n".join(batch + [line])
                    if batch and len(proposed) > settings["target_size"]:
                        chunks.append(cls._sheet_chunk(document.title, sheet.title, headers, batch, start_row, end_row))
                        batch = []
                        start_row = None
                    if start_row is None:
                        start_row = row_number
                    batch.append(line)
                    end_row = row_number
                if batch:
                    chunks.append(cls._sheet_chunk(document.title, sheet.title, headers, batch, start_row, end_row))
        finally:
            workbook.close()
            displayed_workbook.close()
        if not chunks:
            raise ValueError("Excel 文件没有可提取的单元格内容")
        return chunks

    @classmethod
    def _eval_simple_xlsx_formula(cls, expr: str, grid: dict[tuple[int, int], object], depth: int = 0) -> float | int | None:
        if depth > 6 or not expr.startswith("="):
            return None
        body = expr[1:].strip()
        if not body:
            return None

        def col_to_idx(letters: str) -> int:
            out = 0
            for ch in letters.upper():
                out = out * 26 + (ord(ch) - ord("A") + 1)
            return out

        def cell_num(col_s: str, row_s: str) -> float | None:
            raw = grid.get((int(row_s), col_to_idx(col_s)))
            if isinstance(raw, (int, float)) and not isinstance(raw, bool):
                return float(raw)
            if isinstance(raw, str):
                s = raw.strip()
                if s.startswith("="):
                    val = cls._eval_simple_xlsx_formula(s, grid, depth + 1)
                    return float(val) if val is not None else None
                try:
                    return float(s)
                except ValueError:
                    return None
            return None

        m_fn = re.fullmatch(r"(SUM|AVERAGE|MIN|MAX)\(\s*([A-Za-z]{1,3})(\d+)\s*:\s*([A-Za-z]{1,3})(\d+)\s*\)", body, re.I)
        if m_fn:
            fn, c1, r1, c2, r2 = m_fn.group(1).upper(), m_fn.group(2), int(m_fn.group(3)), m_fn.group(4), int(m_fn.group(5))
            ci1, ci2 = sorted((col_to_idx(c1), col_to_idx(c2)))
            ri1, ri2 = sorted((r1, r2))
            if (ci2 - ci1 + 1) * (ri2 - ri1 + 1) > 500:
                return None
            nums = []
            for rr in range(ri1, ri2 + 1):
                for cc in range(ci1, ci2 + 1):
                    v = cell_num(cls._column_label(cc), str(rr))
                    if v is not None:
                        nums.append(v)
            if not nums:
                return None
            res = (
                sum(nums) if fn == "SUM"
                else sum(nums) / len(nums) if fn == "AVERAGE"
                else min(nums) if fn == "MIN"
                else max(nums)
            )
            return int(res) if float(res).is_integer() else round(res, 4)

        # Safe arithmetic over cell refs & numeric literals (+, -, *, /, parentheses)
        failed = False

        def repl_ref(m: re.Match) -> str:
            nonlocal failed
            v = cell_num(m.group(1), m.group(2))
            if v is None:
                failed = True
                return "0"
            return repr(v)

        substituted = re.sub(r"\$?([A-Za-z]{1,3})\$?(\d+)", repl_ref, body)
        if failed or not re.fullmatch(r"[0-9.+\-*/() \t]+", substituted):
            return None
        try:
            import ast
            import operator

            ops = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

            def eval_node(node) -> float:
                if isinstance(node, ast.Expression):
                    return eval_node(node.body)
                if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                    return float(node.value)
                if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                    v = eval_node(node.operand)
                    return v if isinstance(node.op, ast.UAdd) else -v
                if isinstance(node, ast.BinOp) and type(node.op) in ops:
                    return ops[type(node.op)](eval_node(node.left), eval_node(node.right))
                raise ValueError("unsupported")

            val = eval_node(ast.parse(substituted, mode="eval"))
            return int(val) if float(val).is_integer() else round(val, 4)
        except Exception:
            return None

    @classmethod
    def _cell_text(cls, value, displayed_value=None, grid: dict[tuple[int, int], object] | None = None) -> str:
        if value is None:
            return ""
        text = str(value).strip().replace("\n", " ")
        if text.startswith("="):
            if displayed_value not in (None, ""):
                displayed = str(displayed_value).strip().replace("\n", " ")
                if displayed and displayed != text:
                    return f"{displayed}（公式：{text}）"
            if grid is not None:
                computed = cls._eval_simple_xlsx_formula(text, grid)
                if computed is not None:
                    return f"{computed}（公式：{text}）"
        return text

    @staticmethod
    def _header_row_index(rows: list[tuple[int, list[str]]]) -> int:
        """Skip single-cell sheet titles and choose the first plausible header."""
        for index, (_, values) in enumerate(rows[:10]):
            populated = [value for value in values if value]
            text_cells = [value for value in populated if not re.fullmatch(r"[-+]?\d+(?:\.\d+)?", value)]
            if len(populated) >= 2 and len(text_cells) >= 2:
                return index
        return 0

    @classmethod
    def _sheet_chunk(cls, title, sheet, headers, rows, start_row, end_row) -> dict:
        last_column = max((index + 1 for index, header in enumerate(headers) if header), default=1)
        column_label = cls._column_label(last_column)
        return {
            "title": title,
            "text": f"工作表：{sheet}\n表头：" + " | ".join(headers) + "\n" + "\n".join(rows),
            "location": f"工作表：{sheet}，第 {start_row}-{end_row} 行",
            "sheet": sheet,
            "cell_range": f"A{start_row}:{column_label}{end_row}",
        }

    @staticmethod
    def _column_label(number: int) -> str:
        label = ""
        while number:
            number, remainder = divmod(number - 1, 26)
            label = chr(65 + remainder) + label
        return label or "A"

    @classmethod
    def _bound_chunks(cls, chunks: list[dict], settings: dict[str, int] | None = None) -> list[dict]:
        """Enforce the documented hard ceiling for table rows and long cells."""
        settings = settings or cls.profile_settings("standard")
        bounded: list[dict] = []
        for chunk in chunks:
            text = str(chunk.get("text", ""))
            if len(text) <= settings["max_chunk_size"]:
                bounded.append(chunk)
                continue
            lines = [line.strip() for line in text.splitlines() if line.strip()]
            context_lines: list[str] = []
            while lines and (lines[0].startswith("工作表：") or lines[0].startswith("表头：")):
                context_lines.append(lines.pop(0))

            # Repeat worksheet/header context in every derived chunk.  XLSX
            # content starts with ``工作表`` and then ``表头``; preserving only
            # the first line made later fragments lose both column meaning and
            # row identity after a long cell was split.
            max_context = max(0, settings["max_chunk_size"] - 121)
            context = "\n".join(context_lines)
            if len(context) > max_context:
                context = context[:max_context].rstrip(" |；;")
            limit = max(1, settings["max_chunk_size"] - len(context) - (1 if context else 0))

            pieces: list[str] = []
            for line in lines or [""]:
                pieces.extend(cls._split_bounded_table_row(line, limit))
            pieces = [piece for piece in pieces if piece] or [""]
            for index, piece in enumerate(pieces, 1):
                item = dict(chunk)
                item["text"] = f"{context}\n{piece}".strip() if context else piece
                item["location"] = f"{chunk.get('location', '正文')}，片段 {index}/{len(pieces)}"
                bounded.append(item)
        return bounded

    @classmethod
    def _split_bounded_table_row(cls, line: str, limit: int) -> list[str]:
        """Split one oversized table row while repeating its identity field.

        A fragment containing only the tail of ``风险说明`` is ambiguous in
        retrieval.  Repeating ``合同编号：...`` or the first compact field in
        every fragment keeps parent-row identity without inventing data or
        merging neighbouring rows.
        """
        clean = str(line or "").strip()
        if not clean:
            return []
        if len(clean) <= limit:
            return [clean]

        fields = [part.strip() for part in re.split(r"[；;]", clean) if part.strip()]
        labelled = [field for field in fields if re.match(r"[^：:\n]{1,40}[：:]", field)]
        if len(labelled) < 2:
            return [clean[index:index + limit] for index in range(0, len(clean), limit)]

        identity_pattern = re.compile(
            r"^(?:序号|编号|合同编号|项目编号|订单编号|工单编号|申请编号|"
            r"ID|名称|项目|合同|订单|工单|Agent名称)\s*[：:]",
            flags=re.IGNORECASE,
        )
        identity = next((field for field in fields if identity_pattern.match(field)), fields[0])
        if len(identity) >= limit:
            return [clean[index:index + limit] for index in range(0, len(clean), limit)]

        payload = [field for field in fields if field != identity]
        pieces: list[str] = []
        current = identity

        def flush() -> None:
            nonlocal current
            if current and current != identity:
                pieces.append(current)
            current = identity

        for field in payload:
            candidate = f"{current}；{field}"
            if len(candidate) <= limit:
                current = candidate
                continue
            flush()
            candidate = f"{identity}；{field}"
            if len(candidate) <= limit:
                current = candidate
                continue

            match = re.match(r"(?P<label>[^：:\n]{1,40}[：:])(?P<value>.*)", field)
            label = match.group("label") if match else ""
            value = match.group("value") if match else field
            prefix = f"{identity}；{label}"
            if len(prefix) >= limit:
                # Repeating an oversized identity/label would consume the
                # entire fragment and silently drop every value character.
                # Preserve the complete row once using bounded raw slices.
                return [clean[index:index + limit] for index in range(0, len(clean), limit)]
            capacity = limit - len(prefix)
            for start in range(0, len(value), capacity):
                pieces.append((prefix + value[start:start + capacity])[:limit])
        flush()
        return pieces or [clean[:limit]]

    @classmethod
    def _extract_pdf(cls, document: Document, path: Path, ocr=None, settings=None) -> list[dict]:
        import pymupdf

        pdf = pymupdf.open(path)
        chunks: list[dict] = []
        try:
            with tempfile.TemporaryDirectory(prefix="pocket-memory-pdf-") as temporary:
                temporary_dir = Path(temporary)
                for page_number, page in enumerate(pdf, 1):
                    text = page.get_text("text").strip()
                    location = f"第 {page_number} 页"
                    if not text and ocr is not None:
                        image_path = temporary_dir / f"page-{page_number}.png"
                        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
                        pixmap.save(image_path)
                        text = str(ocr(image_path) or "").strip()
                        location += "（OCR）"
                    if text:
                        chunks.extend(cls._text_chunks(document.title, text, location, page=page_number, settings=settings))
        finally:
            pdf.close()
        if not chunks:
            raise ValueError("PDF 没有可提取文字；扫描件需要安装并启用 OCR 模型")
        return chunks

    @classmethod
    def _text_chunks(cls, title: str, text: str, location: str, settings: dict[str, int] | None = None, **metadata) -> list[dict]:
        settings = settings or cls.profile_settings("standard")
        text = re.sub(r"\r\n?", "\n", str(text or "").strip())
        text = re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", text)
        if not text:
            return []
        result: list[dict] = []
        current: list[str] = []
        current_heading = ""
        last_chunk_heading = ""

        def current_text(parts: list[str]) -> str:
            prefix = f"{current_heading}\n" if current_heading else ""
            return (prefix + "\n\n".join(parts)).strip()

        def flush() -> None:
            nonlocal current, last_chunk_heading
            if not current:
                return
            chunk_text = current_text(current)
            if result and current_heading == last_chunk_heading and len(chunk_text) < settings["min_chunk_size"]:
                merged = f"{result[-1]['text']}\n\n{chunk_text}".strip()
                if len(merged) <= settings["max_chunk_size"]:
                    result[-1]["text"] = merged
                    current = []
                    return
            result.append({"title": title, "text": chunk_text, "location": location, **metadata})
            last_chunk_heading = current_heading
            current = []

        def split_long_paragraph(paragraph: str, limit: int) -> list[str]:
            sentences = [item.strip() for item in re.split(r"(?<=[。！？；;.!?])\s*|\n+", paragraph) if item.strip()]
            if not sentences:
                sentences = [paragraph]
            pieces: list[str] = []
            piece = ""
            for sentence in sentences:
                while len(sentence) > limit:
                    if piece:
                        pieces.append(piece)
                        piece = ""
                    pieces.append(sentence[:limit])
                    sentence = sentence[limit - settings["overlap"]:]
                candidate = f"{piece}\n{sentence}".strip() if piece else sentence
                if piece and len(candidate) > limit:
                    pieces.append(piece)
                    piece = sentence
                else:
                    piece = candidate
            if piece:
                pieces.append(piece)
            return pieces

        parts = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
        for part in parts:
            if re.fullmatch(r"#{1,6}\s+.+", part):
                flush()
                current_heading = part
                continue
            # Keep room for a Markdown heading when it is repeated with its
            # content, so the absolute chunk limit remains meaningful.
            unit_limit = max(settings["min_chunk_size"], settings["max_chunk_size"] - len(current_heading) - 1)
            for unit in split_long_paragraph(part, unit_limit):
                candidate = current_text(current + [unit])
                if current and len(candidate) > settings["target_size"]:
                    # A short near-target chunk is more useful than a tiny one;
                    # never exceed the hard limit merely to avoid a split.
                    if len(current_text(current)) < settings["min_chunk_size"] and len(candidate) <= settings["max_chunk_size"]:
                        current.append(unit)
                    else:
                        flush()
                        current.append(unit)
                else:
                    current.append(unit)
        flush()
        return result


class DocumentImportService:
    """Asynchronously extract files, then hand their small chunks to embedding."""

    def __init__(self, store: NoteStore, embedding_service, ocr_engine=None) -> None:
        self.store = store
        self.embedding_service = embedding_service
        self.ocr_engine = ocr_engine
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pocket-memory-document")
        self._queue_lock = threading.RLock()
        self._pending: set[tuple] = set()

    def _version(self, document: Document) -> tuple:
        # Called under the store lock. A new file/profile/manual merge is new
        # work, while repeated retry clicks for the same work are coalesced.
        adjustments = self.store.connection.execute(
            "SELECT start_order, end_order FROM document_chunk_adjustments "
            "WHERE document_id = ? AND document_sha256 = ? AND profile = ? "
            "ORDER BY start_order, end_order",
            (document.id, document.sha256, document.chunk_profile),
        ).fetchall()
        return (self.store.source_revision()[0], document.id, document.sha256,
                document.stored_path, document.file_type, document.chunk_profile,
                tuple(tuple(row) for row in adjustments))

    def enqueue(self, document_id: int) -> bool:
        with self._queue_lock, self.store._lock:
            document = self.store.get_document(document_id)
            version = self._version(document)
            if version in self._pending or (document.status == "indexing" and self.store.list_document_chunks(document_id)):
                return False
            self._pending.add(version)
            try:
                self.store.set_document_status(document_id, "extracting", expected_sha256=document.sha256)
                self.executor.submit(self._process, document_id, version)
            except Exception as exc:
                self._pending.discard(version)
                self.store.set_document_status(
                    document_id, "failed", f"原文件已保存，未能启动处理，请重试。{type(exc).__name__}: {exc}",
                    expected_sha256=document.sha256,
                )
                return False
            return True

    def reindex(self, document_id: int) -> bool:
        return self.enqueue(document_id)

    def recover(self) -> None:
        """Expose interrupted extraction for retry without claiming it is ready."""
        with self.store._lock:
            for document in self.store.list_documents(limit=100000):
                unfinished = document.status in {"pending", "extracting"}
                empty_result = (document.status in {"indexing", "ready"}
                                and not self.store.list_document_chunks(document.id))
                if unfinished or empty_result:
                    message = ("上次导入未完成，原文件已保存，请重试解析。"
                               if (self.store.data_dir / document.stored_path).is_file()
                               else "导入原文件暂不可用，请重新选择同一文件以恢复。")
                    self.store.set_document_status(
                        document.id, "failed", message,
                        expected_sha256=document.sha256,
                    )

    def status(self) -> dict:
        documents = self.store.list_documents()
        return {
            "total": len(documents),
            "ready": sum(document.status == "ready" for document in documents),
            "processing": sum(document.status in {"pending", "extracting", "indexing"} for document in documents),
            "failed": sum(document.status == "failed" for document in documents),
        }

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)

    def _process(self, document_id: int, version: tuple | None = None) -> None:
        document = None
        try:
            with self.store._lock:
                document = self.store.get_document(document_id)
                current = self._version(document)
                if version is not None and current != version:
                    return
                version = current
                path = self.store.data_dir / document.stored_path
            ocr = self._recognize if self.ocr_engine is not None and self.ocr_engine.available else None
            chunks = DocumentExtractor.extract(document, path, ocr, profile=document.chunk_profile)
            if not chunks:
                raise ValueError("没有可索引的文本")
            with self.store._lock:
                if self._version(self.store.get_document(document_id)) != version:
                    return
                chunks = self.store.apply_document_chunk_adjustments(document, chunks)
                replaced = self.store.replace_document_chunks(document_id, chunks, expected_sha256=document.sha256)
                if replaced is not None:
                    self.embedding_service.enqueue_document(document_id)
        except KeyError:
            return
        except Exception as exc:
            if document is not None:
                with self.store._lock:
                    try:
                        if self._version(self.store.get_document(document_id)) == version:
                            self.store.set_document_status(
                                document_id, "failed", f"{type(exc).__name__}: {exc}",
                                expected_sha256=document.sha256,
                            )
                    except KeyError:
                        pass
        finally:
            with self._queue_lock:
                self._pending.discard(version)

    def _recognize(self, path: Path) -> str:
        return self.ocr_engine.recognize(path)
