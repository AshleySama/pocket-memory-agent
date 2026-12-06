# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import logging
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Sequence

from pocket_memory.storage import NoteStore

logger = logging.getLogger(__name__)
_NUMERIC_CELL_RE = re.compile(r"^[\d.,%‰¥￥+\-/:年月日时分秒\s]{1,12}$")


def _order_ocr_lines(boxes: Sequence | None, texts: Sequence[str] | None) -> list[str]:
    """Preserve multi-column reading order when OCR boxes form clear side-by-side text columns.

    Single-column documents and numeric/short-cell tables keep the recognizer's original order.
    """
    raw_texts = list(texts or ())
    if not raw_texts:
        return []
    if boxes is None or len(boxes) != len(raw_texts):
        return [str(t).strip() for t in raw_texts if t and str(t).strip()]

    items: list[dict] = []
    for idx, (box, txt) in enumerate(zip(boxes, raw_texts)):
        clean = str(txt or "").strip()
        if not clean:
            continue
        try:
            xs = [float(pt[0]) for pt in box]
            ys = [float(pt[1]) for pt in box]
        except (TypeError, ValueError, IndexError):
            return [str(t).strip() for t in raw_texts if t and str(t).strip()]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        items.append({
            "x0": x0,
            "x1": x1,
            "y0": y0,
            "y1": y1,
            "cx": (x0 + x1) * 0.5,
            "cy": (y0 + y1) * 0.5,
            "w": max(0.0, x1 - x0),
            "h": max(1.0, y1 - y0),
            "text": clean,
            "orig_idx": idx,
        })

    if len(items) < 4:
        return [it["text"] for it in items]

    min_x = min(it["x0"] for it in items)
    max_x = max(it["x1"] for it in items)
    total_w = max_x - min_x
    heights = sorted(it["h"] for it in items)
    med_h = heights[len(heights) // 2]
    if total_w <= 0 or med_h <= 0:
        return [it["text"] for it in items]

    gutter_min = max(med_h * 1.1, total_w * 0.025)

    def _find_columns(subset: list[dict]) -> list[dict]:
        narrow = [it for it in subset if it["w"] < total_w * 0.48]
        if len(narrow) < 4:
            return []
        by_x = sorted(narrow, key=lambda it: (it["x0"], it["x1"]))
        clusters: list[dict] = []
        for it in by_x:
            if not clusters or it["x0"] > clusters[-1]["x1"] + gutter_min:
                clusters.append({"x0": it["x0"], "x1": it["x1"], "items": [it]})
            else:
                clusters[-1]["x1"] = max(clusters[-1]["x1"], it["x1"])
                clusters[-1]["items"].append(it)
        valid = [c for c in clusters if len(c["items"]) >= 2]
        if len(valid) < 2:
            return []
        # Require at least two columns to sit side-by-side vertically
        has_parallel = False
        for i in range(len(valid)):
            y0_a = min(it["y0"] for it in valid[i]["items"])
            y1_a = max(it["y1"] for it in valid[i]["items"])
            for j in range(i + 1, len(valid)):
                y0_b = min(it["y0"] for it in valid[j]["items"])
                y1_b = max(it["y1"] for it in valid[j]["items"])
                if min(y1_a, y1_b) - max(y0_a, y0_b) >= med_h * 1.5:
                    has_parallel = True
                    break
            if has_parallel:
                break
        if not has_parallel:
            return []
        # Protect numeric/short-cell data tables from column-major flattening
        col_lens = sorted(len(it["text"]) for c in valid for it in c["items"])
        if col_lens[len(col_lens) // 2] < 6:
            return []
        for c in valid:
            num_ratio = sum(1 for it in c["items"] if _NUMERIC_CELL_RE.fullmatch(it["text"])) / len(c["items"])
            if num_ratio >= 0.5:
                return []
        return valid

    page_cols = _find_columns(items)
    if len(page_cols) < 2:
        return [it["text"] for it in items]

    def _overlapped_cols(it: dict, cols: list[dict]) -> int:
        return sum(1 for c in cols if min(it["x1"], c["x1"]) > max(it["x0"], c["x0"]))

    banners = sorted(
        [it for it in items if it["w"] >= total_w * 0.50 or _overlapped_cols(it, page_cols) >= 2],
        key=lambda it: (it["y0"], it["x0"], it["orig_idx"]),
    )
    banner_ids = {it["orig_idx"] for it in banners}
    body_items = [it for it in items if it["orig_idx"] not in banner_ids]

    def _emit_band(band: list[dict]) -> list[str]:
        if not band:
            return []
        cols = _find_columns(band)
        if len(cols) < 2:
            return [it["text"] for it in sorted(band, key=lambda x: x["orig_idx"])]
        buckets: list[list[dict]] = [[] for _ in cols]
        for it in band:
            best_ci = 0
            best_score = -1e18
            for ci, c in enumerate(cols):
                ov = min(it["x1"], c["x1"]) - max(it["x0"], c["x0"])
                if ov > 0:
                    score = ov
                else:
                    ccx = (c["x0"] + c["x1"]) * 0.5
                    score = -abs(it["cx"] - ccx) - 1e6
                if score > best_score:
                    best_score = score
                    best_ci = ci
            buckets[best_ci].append(it)
        ordered: list[str] = []
        for bkt in buckets:
            bkt.sort(key=lambda it: (round(it["y0"] / max(med_h * 0.5, 1.0)), it["y0"], it["x0"], it["orig_idx"]))
            ordered.extend(it["text"] for it in bkt)
        return ordered

    output: list[str] = []
    remaining = list(body_items)
    for b in banners:
        above = [it for it in remaining if it["cy"] < b["y0"]]
        remaining = [it for it in remaining if it["cy"] >= b["y0"]]
        output.extend(_emit_band(above))
        output.append(b["text"])
    output.extend(_emit_band(remaining))
    return output


def resource_path(relative_path: str) -> Path:
    if hasattr(sys, "_MEIPASS"):
        external = Path(sys.executable).resolve().parent / relative_path
        # Optional external LLM downloads must not hide bundled OCR assets.
        if external.exists():
            return external
        return Path(sys._MEIPASS) / relative_path
    return Path(__file__).resolve().parent.parent / relative_path


class RapidOcrEngine:
    def __init__(self, model_dir: Path | None = None) -> None:
        self._engine = None
        self._error: str | None = None
        self.model_dir = (model_dir or resource_path("models/rapidocr")).resolve()

    @property
    def available(self) -> bool:
        self._load()
        return self._engine is not None

    @property
    def unavailable_reason(self) -> str:
        self._load()
        return self._error or ""

    def recognize(self, image_path: Path) -> str:
        self._load()
        if self._engine is None:
            raise RuntimeError(self._error or "RapidOCR 未安装")
        result = self._engine(str(image_path))
        boxes = getattr(result, "boxes", None)
        texts = getattr(result, "txts", None)
        if texts is None and isinstance(result, tuple):
            rows = result[0] or []
            boxes = [line[0] for line in rows]
            texts = [line[1] for line in rows]
        ordered = _order_ocr_lines(boxes, texts)
        return "\n".join(ordered)

    def _load(self) -> None:
        if self._engine is not None or self._error is not None:
            return
        try:
            from rapidocr import RapidOCR

            files = {
                "Det.model_path": self.model_dir / "ch_PP-OCRv4_det_mobile.onnx",
                "Cls.model_path": self.model_dir / "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
                "Rec.model_path": self.model_dir / "ch_PP-OCRv4_rec_mobile.onnx",
                "Rec.rec_keys_path": self.model_dir / "ppocr_keys_v1.txt",
            }
            missing = [str(path) for path in files.values() if not path.is_file()]
            if missing:
                raise FileNotFoundError("OCR 模型文件缺失: " + ", ".join(missing))
            self._engine = RapidOCR(params={key: str(path) for key, path in files.items()})
        except Exception as exc:
            self._error = f"{type(exc).__name__}: {exc}"
            logger.info("RapidOCR unavailable: %s", self._error)


class OcrService:
    def __init__(
        self,
        store: NoteStore,
        engine: RapidOcrEngine | None = None,
        on_complete: Callable[[int], None] | None = None,
    ) -> None:
        self.store = store
        self.engine = engine or RapidOcrEngine()
        self.on_complete = on_complete
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pocket-memory-ocr")

    def status(self) -> dict:
        return {
            "available": self.engine.available,
            "reason": self.engine.unavailable_reason,
        }

    def enqueue(self, note_id: int) -> None:
        if not self.engine.available:
            self.store.update_ocr(note_id, "unavailable", "", self.engine.unavailable_reason)
            return
        self.store.update_ocr(note_id, "pending", "", "")
        self.executor.submit(self._process, note_id)

    def shutdown(self) -> None:
        self.executor.shutdown(wait=False, cancel_futures=True)

    def _process(self, note_id: int) -> None:
        try:
            note = self.store.get_note(note_id)
            if not note.attachment_path:
                return
            self.store.update_ocr(note_id, "processing", "", "")
            text = self.engine.recognize(self.store.data_dir / note.attachment_path)
            self.store.update_ocr(note_id, "done", text, "")
            if self.on_complete:
                self.on_complete(note_id)
        except KeyError:
            return
        except Exception as exc:
            logger.exception("OCR failed for note %s", note_id)
            self.store.update_ocr(note_id, "failed", "", f"{type(exc).__name__}: {exc}")
