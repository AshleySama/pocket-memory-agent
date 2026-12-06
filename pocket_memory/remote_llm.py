# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
"""Zero-dependency OpenAI-compatible & Ollama connector for Dual-Mode Intelligence.

Default mode remains 100% local GGUF ('local'). Only when the user explicitly
selects an enhanced provider ('ollama', 'intranet', 'deepseek', 'qwen_cloud',
'custom') does this client send the retrieved context snippet to that endpoint.
Implements the exact llama_cpp.Llama chat-completion & tokenizer interface used
by Pocket Memory's RAG, compilation, and office-tool pipelines.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

logger = logging.getLogger(__name__)

VALID_AI_PROVIDERS = (
    "local",
    "deepseek",
    "qwen_cloud",
    "volcengine",
    "moonshot",
    "zhipu",
    "siliconflow",
    "openai",
    "gemini",
    "openrouter",
    "ollama",
    "lmstudio",
    "intranet",
    "custom",
)

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "local": {
        "label": "本机私密模式（内置离线引擎）",
        "base_url": "",
        "default_model": "",
        "models": [],
        "requires_key": False,
        "is_local_only": True,
    },
    "deepseek": {
        "label": "DeepSeek 官方",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "requires_key": True,
        "is_local_only": False,
    },
    "qwen_cloud": {
        "label": "阿里云百炼 (通义千问)",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "default_model": "qwen-plus-latest",
        "models": ["qwen-max-latest", "qwen-plus-latest", "qwen3-235b-a22b", "qwen-turbo-latest"],
        "requires_key": True,
        "is_local_only": False,
    },
    "volcengine": {
        "label": "火山方舟 (豆包)",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "default_model": "doubao-seed-1-6-250615",
        "models": ["doubao-seed-1-6-250615", "doubao-1-5-pro-32k-250115", "deepseek-v3-250324"],
        "requires_key": True,
        "is_local_only": False,
    },
    "moonshot": {
        "label": "月之暗面 (Kimi)",
        "base_url": "https://api.moonshot.cn/v1",
        "default_model": "kimi-k2-0711-preview",
        "models": ["kimi-k2-0711-preview", "moonshot-v1-128k", "moonshot-v1-32k"],
        "requires_key": True,
        "is_local_only": False,
    },
    "zhipu": {
        "label": "智谱开放平台 (GLM)",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "default_model": "glm-4-plus",
        "models": ["glm-4.5", "glm-4-plus", "glm-4-air-250414", "glm-4-flash"],
        "requires_key": True,
        "is_local_only": False,
    },
    "siliconflow": {
        "label": "硅基流动 SiliconFlow",
        "base_url": "https://api.siliconflow.cn/v1",
        "default_model": "Qwen/Qwen3-32B",
        "models": ["Qwen/Qwen3-32B", "Pro/deepseek-ai/DeepSeek-V3", "Pro/deepseek-ai/DeepSeek-R1", "THUDM/GLM-4-32B-0414"],
        "requires_key": True,
        "is_local_only": False,
    },
    "openai": {
        "label": "OpenAI 官方",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1",
        "models": ["gpt-4.1", "gpt-4.1-mini", "gpt-4o", "o4-mini"],
        "requires_key": True,
        "is_local_only": False,
    },
    "gemini": {
        "label": "Google Gemini",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "models": ["gemini-2.5-flash", "gemini-2.5-pro"],
        "requires_key": True,
        "is_local_only": False,
    },
    "openrouter": {
        "label": "OpenRouter（Claude / GPT / Gemini 聚合）",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "anthropic/claude-sonnet-4",
        "models": ["anthropic/claude-sonnet-4", "anthropic/claude-opus-4", "openai/gpt-4.1", "google/gemini-2.5-pro"],
        "requires_key": True,
        "is_local_only": False,
    },
    "ollama": {
        "label": "本机 Ollama（免密直连）",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "qwen3:8b",
        "models": ["qwen3:8b", "qwen3:14b", "gemma3:12b", "deepseek-r1:8b"],
        "requires_key": False,
        "is_local_only": True,
    },
    "lmstudio": {
        "label": "本机 LM Studio（免密直连）",
        "base_url": "http://127.0.0.1:1234/v1",
        "default_model": "qwen3-8b-instruct",
        "models": ["qwen3-8b-instruct", "local-model"],
        "requires_key": False,
        "is_local_only": True,
    },
    "intranet": {
        "label": "公司内网大模型网关",
        "base_url": "",
        "default_model": "",
        "models": [],
        "requires_key": False,
        "is_local_only": False,
    },
    "custom": {
        "label": "自定义兼容接口（vLLM / OneAPI 等）",
        "base_url": "",
        "default_model": "",
        "models": [],
        "requires_key": False,
        "is_local_only": False,
    },
}


def normalize_ai_provider(provider: str | None) -> str:
    clean = str(provider or "local").strip().lower()
    return clean if clean in VALID_AI_PROVIDERS else "local"


def mask_api_key(key: str | None) -> str:
    raw = str(key or "").strip()
    if not raw:
        return ""
    if len(raw) <= 8:
        return "****"
    return f"{raw[:3]}****{raw[-4:]}"


def normalize_chat_completions_url(base_url: str) -> str:
    clean = str(base_url or "").strip().rstrip("/")
    if not clean:
        raise ValueError("请先填写模型服务地址（Base URL）")
    parsed = urlparse(clean)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("模型服务地址必须以 http:// 或 https:// 开头")
    if clean.endswith("/chat/completions"):
        return clean
    if re.search(r"/v\d+(?:beta)?(?:/openai)?$", clean):
        return f"{clean}/chat/completions"
    return f"{clean}/v1/chat/completions"


def strip_reasoning_tags(text: str) -> str:
    if not text:
        return ""
    cleaned = re.sub(r"<think>[\s\S]*?</think>", "", text)
    if "<think>" in cleaned and "</think>" not in cleaned:
        cleaned = cleaned.split("<think>", 1)[0]
    return cleaned.strip()


def probe_ollama_models(base_url: str = "http://127.0.0.1:11434", timeout: float = 2.0) -> list[dict[str, Any]]:
    """Probe local Ollama daemon for installed models without raising on failure."""
    parsed = urlparse(str(base_url or "http://127.0.0.1:11434").strip())
    origin = f"{parsed.scheme or 'http'}://{parsed.netloc or '127.0.0.1:11434'}"
    tags_url = f"{origin}/api/tags"
    try:
        req = Request(tags_url, headers={"Accept": "application/json", "User-Agent": "PocketMemory/1.2"})
        with urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        models = []
        for item in data.get("models") or []:
            name = str(item.get("name") or item.get("model") or "").strip()
            if not name:
                continue
            size_gb = round(int(item.get("size") or 0) / (1024 ** 3), 2)
            models.append({"name": name, "size_gb": size_gb})
        return models
    except Exception:
        return []


class RemoteOpenAICompatibleLLM:
    """Drop-in compatible adapter matching llama_cpp.Llama's completion & budget contract."""

    is_remote = True
    chat_handler = None
    chat_format = "chatml"

    def __init__(
        self,
        *,
        provider: str,
        base_url: str,
        model_name: str,
        api_key: str = "",
        context_length: int = 32768,
        timeout: float = 90.0,
    ) -> None:
        self.provider = normalize_ai_provider(provider)
        preset = PROVIDER_PRESETS[self.provider]
        self.base_url = str(base_url or preset["base_url"]).strip()
        self.model_name = str(model_name or preset["default_model"]).strip()
        self.api_key = str(api_key or "").strip()
        self._n_ctx = max(4096, int(context_length))
        self.timeout = timeout
        self.metadata: dict[str, Any] = {}

    def n_ctx(self) -> int:
        return self._n_ctx

    def tokenize(self, text_bytes: bytes, add_bos: bool = True, special: bool = False) -> list[int]:
        """Fast deterministic UTF-8 / CJK token estimator for context budgeting."""
        if not text_bytes:
            return [1] if add_bos else []
        text = text_bytes.decode("utf-8", errors="ignore")
        cjk_chars = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
        other_chars = max(0, len(text) - cjk_chars)
        estimated = cjk_chars + max(1, (other_chars + 2) // 3) + (1 if add_bos else 0)
        return [0] * estimated

    def _prepare_messages(self, messages: list[dict], response_format: Any = None) -> list[dict]:
        prepared = []
        schema_hint = ""
        if isinstance(response_format, dict) and response_format.get("type") == "json_object":
            schema_obj = response_format.get("schema")
            if schema_obj:
                schema_hint = (
                    "\n请严格只输出合法的 JSON 对象（不要包含 Markdown 代码块包裹），"
                    f"并符合此 JSON Schema 约束：{json.dumps(schema_obj, ensure_ascii=False)}"
                )
            else:
                schema_hint = "\n请严格只输出合法的 JSON 对象。"

        for idx, msg in enumerate(messages or []):
            role = str(msg.get("role") or "user")
            content = str(msg.get("content") or "")
            if content.startswith("/no_think\n"):
                content = content[len("/no_think\n"):]
            elif content.startswith("/no_think"):
                content = content[len("/no_think"):].lstrip()
            if idx == 0 and schema_hint and "json" not in content.lower():
                content = f"{content}{schema_hint}"
            prepared.append({"role": role, "content": content})
        if schema_hint and prepared and "json" not in prepared[0]["content"].lower():
            prepared[0]["content"] += schema_hint
        return prepared

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": "PocketMemory/1.2",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        elif self.provider == "ollama":
            headers["Authorization"] = "Bearer ollama"
        return headers

    def create_chat_completion(
        self,
        messages: list[dict],
        max_tokens: int = 512,
        temperature: float = 0.1,
        stream: bool = False,
        response_format: Any = None,
        **kwargs: Any,
    ) -> dict[str, Any] | Iterator[dict[str, Any]]:
        if not self.model_name:
            raise RuntimeError("请先在「设置 → 智能」中填写或选择要使用的模型名称")
        endpoint = normalize_chat_completions_url(self.base_url)
        clean_messages = self._prepare_messages(messages, response_format=response_format)
        payload: dict[str, Any] = {
            "model": self.model_name,
            "messages": clean_messages,
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
            "stream": bool(stream),
        }
        if isinstance(response_format, dict) and response_format.get("type") == "json_object":
            payload["response_format"] = {"type": "json_object"}

        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = Request(endpoint, data=body, headers=self._headers(), method="POST")
        if stream:
            return self._stream_request(req)
        return self._sync_request(req)

    def _sync_request(self, req: Request) -> dict[str, Any]:
        try:
            with urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:240]
            except Exception:
                pass
            raise RuntimeError(f"外部模型服务返回 HTTP {exc.code}：{detail or exc.reason}") from None
        except URLError as exc:
            raise RuntimeError(f"无法连接模型服务（{self.base_url}）：{exc.reason}") from None
        except TimeoutError:
            raise RuntimeError("外部模型服务响应超时，请检查网络或切换回本机私密模式") from None

        try:
            data = json.loads(raw)
        except ValueError:
            raise RuntimeError("外部模型服务返回了无法解析的非 JSON 响应") from None

        choices = data.get("choices") or []
        if choices:
            msg = choices[0].get("message") or {}
            if isinstance(msg.get("content"), str):
                msg["content"] = strip_reasoning_tags(msg["content"])
        return data

    def _stream_request(self, req: Request) -> Iterator[dict[str, Any]]:
        try:
            resp = urlopen(req, timeout=self.timeout)
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:240]
            except Exception:
                pass
            raise RuntimeError(f"外部模型服务返回 HTTP {exc.code}：{detail or exc.reason}") from None
        except URLError as exc:
            raise RuntimeError(f"无法连接模型服务（{self.base_url}）：{exc.reason}") from None

        try:
            in_think = False
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                payload_str = line[5:].strip()
                if payload_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload_str)
                except ValueError:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                piece = delta.get("content")
                if not isinstance(piece, str) or not piece:
                    continue
                if in_think:
                    if "</think>" in piece:
                        in_think = False
                        piece = piece.split("</think>", 1)[1]
                    else:
                        continue
                if "<think>" in piece:
                    piece = re.sub(r"<think>[\s\S]*?</think>", "", piece)
                    if "<think>" in piece:
                        in_think = True
                        piece = piece.split("<think>", 1)[0]
                if piece:
                    yield {"choices": [{"delta": {"content": piece}, "finish_reason": choices[0].get("finish_reason")}]}
        finally:
            resp.close()

    def test_connection(self) -> dict[str, Any]:
        """Lightweight 1-token handshake to verify URL, key, and model name."""
        result = self.create_chat_completion(
            messages=[{"role": "user", "content": "请仅回复OK"}],
            max_tokens=8,
            temperature=0.0,
            stream=False,
        )
        assert isinstance(result, dict)
        reply = ((result.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        return {"ok": True, "model": self.model_name, "reply": str(reply).strip()[:40]}
