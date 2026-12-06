# Copyright 2026 AshleySama
# SPDX-License-Identifier: Apache-2.0
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import tempfile
import threading
import unittest

from pocket_memory.config import AppConfig
from pocket_memory.intelligence import LlamaCppTextEngine
from pocket_memory.mcp_server import PocketMemoryMcpHandler
from pocket_memory.model_download import ModelDownloadService
from pocket_memory.remote_llm import RemoteOpenAICompatibleLLM, mask_api_key, normalize_chat_completions_url
from pocket_memory.storage import NoteStore


class _MockOpenAIHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        auth = self.headers.get("Authorization", "")
        if self.path != "/v1/chat/completions" or auth != "Bearer sk-test-secret-9999":
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b'{"error":"unauthorized"}')
            return
        messages = body.get("messages") or []
        # Verify /no_think control token was stripped before sending to external endpoint
        assert not any(str(m.get("content", "")).startswith("/no_think") for m in messages)
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.end_headers()
            chunks = [
                {"choices": [{"delta": {"content": "<think>内部推理不外露</think>"}}]},
                {"choices": [{"delta": {"content": "根据资料，风险一是导入资料主题过杂[1]。"}, "finish_reason": "stop"}]},
            ]
            for c in chunks:
                self.wfile.write(f"data: {json.dumps(c, ensure_ascii=False)}\n\n".encode("utf-8"))
            self.wfile.write(b"data: [DONE]\n\n")
            return
        reply = {
            "id": "chatcmpl-mock",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "<think>隐藏推理</think>OK，连接验证通过[1]。"},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30},
        }
        raw = json.dumps(reply, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Phase2DualModeMcpAndLiteTests(unittest.TestCase):
    def test_remote_openai_compatible_adapter_sync_stream_and_budget(self):
        srv = HTTPServer(("127.0.0.1", 0), _MockOpenAIHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base_url = f"http://127.0.0.1:{srv.server_port}/v1"
            self.assertEqual(normalize_chat_completions_url(base_url), f"{base_url}/chat/completions")
            self.assertEqual(mask_api_key("sk-test-secret-9999"), "sk-****9999")

            client = RemoteOpenAICompatibleLLM(
                provider="deepseek",
                base_url=base_url,
                model_name="deepseek-chat",
                api_key="sk-test-secret-9999",
            )
            self.assertEqual(client.n_ctx(), 32768)
            self.assertGreater(len(client.tokenize("中文测试 token 估算".encode("utf-8"))), 4)

            # Sync completion strips <think> tags cleanly
            probe = client.test_connection()
            self.assertTrue(probe["ok"])
            self.assertNotIn("<think>", probe["reply"])
            self.assertIn("OK", probe["reply"])

            # Streaming completion strips <think> tags cleanly
            streamed = "".join(
                ch["choices"][0]["delta"]["content"]
                for ch in client.create_chat_completion(
                    messages=[{"role": "system", "content": "/no_think\n系统提示"}, {"role": "user", "content": "风险？"}],
                    stream=True,
                )
            )
            self.assertEqual(streamed, "根据资料，风险一是导入资料主题过杂[1]。")

            # Engine dynamic switching between local and remote
            with tempfile.TemporaryDirectory() as tmp:
                cfg = AppConfig(path=Path(tmp) / "config.json")
                saved = cfg.set_ai_provider(
                    provider="deepseek",
                    base_url=base_url,
                    model_name="deepseek-chat",
                    api_key="sk-test-secret-9999",
                )
                self.assertTrue(saved["has_remote_api_key"])
                self.assertEqual(saved["masked_remote_api_key"], "sk-****9999")
                reloaded = AppConfig.load(cfg.path)
                self.assertEqual(reloaded.ai_provider, "deepseek")
                self.assertEqual(reloaded.remote_api_key, "sk-test-secret-9999")

                eng = LlamaCppTextEngine(model_path=Path(tmp) / "missing.gguf")
                self.assertFalse(eng.runtime_status()["available"])
                st = eng.configure_provider(
                    provider="deepseek",
                    base_url=base_url,
                    model_name="deepseek-chat",
                    api_key="sk-test-secret-9999",
                )
                self.assertTrue(st["available"])
                self.assertTrue(st["is_remote"])
                with eng.session():
                    res = eng._llm.create_chat_completion(messages=[{"role": "user", "content": "测试"}])
                    self.assertIn("OK", res["choices"][0]["message"]["content"])
                # Switch back to local private mode
                back = eng.configure_provider(provider="local")
                self.assertFalse(back["is_remote"])
                self.assertEqual(back["ai_provider"], "local")
        finally:
            srv.shutdown()
            srv.server_close()

    def test_mcp_stdio_handler_search_read_and_save_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = NoteStore(Path(tmp) / "lib")
            try:
                n = store.create_note(
                    title="差旅报销标准",
                    content="住宿费一线城市上限为每晚 650 元，凭增值税专用发票实报实销。",
                    category="工作",
                    subcategory="财务制度",
                    ai_status="done",
                )
                mcp = PocketMemoryMcpHandler(store)
                init_resp = mcp.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
                self.assertEqual(init_resp["result"]["serverInfo"]["name"], "pocket-memory")

                tools_resp = mcp.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
                tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
                self.assertEqual(tool_names, {"search_pocket_memory", "read_pocket_memory_source", "save_pocket_memory_note"})

                search_resp = mcp.handle_message({
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": "search_pocket_memory", "arguments": {"query": "住宿费"}},
                })
                search_txt = search_resp["result"]["content"][0]["text"]
                self.assertIn(f"[note:{n.id}]", search_txt)
                self.assertIn("650 元", search_txt)

                read_resp = mcp.handle_message({
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {"name": "read_pocket_memory_source", "arguments": {"source_type": "note", "source_id": n.id}},
                })
                self.assertIn("增值税专用发票", read_resp["result"]["content"][0]["text"])

                save_resp = mcp.handle_message({
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {"name": "save_pocket_memory_note", "arguments": {"title": "MCP新增纪要", "content": "周五评审通过。"}},
                })
                self.assertIn("已保存到本地 Pocket Memory", save_resp["result"]["content"][0]["text"])
            finally:
                store.close()

    def test_bundled_gguf_is_detected_as_installed_while_lite_reports_uninstalled(self):
        with tempfile.TemporaryDirectory() as tmp:
            models_dir = Path(tmp) / "models"
            dl = ModelDownloadService(models_dir)
            self.assertFalse(dl.status()["installed"])

            # Simulate a Full Package bundled GGUF (>10MB) placed directly at models/Qwen3-4B/...
            gguf_path = models_dir / dl.spec.destination_relative_path
            gguf_path.parent.mkdir(parents=True, exist_ok=True)
            with gguf_path.open("wb") as f:
                f.seek(11 * 1024 * 1024)
                f.write(b"0")
            st = dl.status()
            self.assertTrue(st["installed"])
            self.assertEqual(st["installation_source"], "bundled")

    def test_lite_and_full_share_single_program_update_package(self):
        from pocket_memory.embedded_update import CAPABILITY_PATH
        from pocket_memory.safe_update import SafeUpdater
        from scripts.prepare_offline_delivery import prepare

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            built = root / "built"
            (built / "_internal").mkdir(parents=True)
            dos = bytearray(64)
            dos[:2] = b"MZ"
            dos[0x3C:0x40] = (64).to_bytes(4, "little")
            coff = bytearray(24)
            coff[:4] = b"PE\x00\x00"
            coff[4:6] = (0x8664).to_bytes(2, "little")
            coff[20:22] = (240).to_bytes(2, "little")
            opt = bytearray(240)
            opt[:2] = b"\x0b\x02"
            exe_bytes = bytes(dos + coff + opt + b"\x00" * 512)
            (built / "PocketMemory.exe").write_bytes(exe_bytes)
            dll_bytes = b"python311-dll"
            (built / "_internal" / "python311.dll").write_bytes(dll_bytes)
            (built / "_internal" / "base_library.zip").write_bytes(b"PK-base")
            (built / CAPABILITY_PATH).write_text(
                json.dumps({
                    "schema_version": 2,
                    "executor": "main-exe-v1",
                    "python_dll": "python311.dll",
                    "manifest_schemas": [1, 2],
                }),
                encoding="utf-8",
            )

            model_src = root / "models-src"
            (model_src / "bge-small-zh-v1.5").mkdir(parents=True)
            (model_src / "bge-small-zh-v1.5" / "tokenizer.json").write_bytes(b"{}")
            (model_src / "Qwen3-4B").mkdir(parents=True)
            (model_src / "Qwen3-4B" / "Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf").write_bytes(b"G" * 1024)

            full_dir = root / "out-full"
            lite_dir = root / "out-lite"
            upd_dir = root / "out-update"

            res_full = prepare(built, model_src, full_dir, version="1.2.0", mode="full", schema_id="notes-v1")
            res_lite = prepare(built, model_src, lite_dir, version="1.2.0", mode="lite", schema_id="notes-v1")
            res_upd = prepare(built, model_src, upd_dir, version="1.2.1", mode="update", schema_id="notes-v1")

            self.assertTrue((full_dir / "models" / "Qwen3-4B" / "Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf").is_file())
            self.assertFalse((lite_dir / "models" / "Qwen3-4B" / "Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf").exists())
            self.assertTrue((lite_dir / "models" / "bge-small-zh-v1.5" / "tokenizer.json").is_file())
            self.assertEqual(res_lite["model_bytes_omitted"], 1024)
            self.assertEqual(res_upd["mode"], "update")

            # Verify BOTH Full install and Lite install pass preflight check against the SINGLE update package!
            full_check = SafeUpdater(full_dir).check(upd_dir, read_only=True)
            lite_check = SafeUpdater(lite_dir).check(upd_dir, read_only=True)
            self.assertEqual(full_check["state"], "checked")
            self.assertEqual(lite_check["state"], "checked")

    def test_settings_and_ai_provider_http_endpoints(self):
        from urllib.request import Request, urlopen
        from pocket_memory.config import AppConfig
        from pocket_memory.server import PocketMemoryServer
        from pocket_memory.storage import NoteStore

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = AppConfig(path=root / "config.json")
            cfg.set_data_dir(root / "data")
            cfg.set_ai_warmup_on_start(False)
            store = NoteStore(root / "data")
            srv = None
            t = None
            try:
                srv = PocketMemoryServer(("127.0.0.1", 0), store, cfg, lambda: None)
                port = srv.server_address[1]
                t = threading.Thread(target=srv.serve_forever, daemon=True)
                t.start()
                with urlopen(f"http://127.0.0.1:{port}/api/settings", timeout=5) as r:
                    data = json.loads(r.read().decode("utf-8"))
                self.assertEqual(data["ai_provider"], "local")
                self.assertIn("mcp_config", data)
                self.assertIn("pocket-memory", data["mcp_config"]["mcpServers"])

                with urlopen(f"http://127.0.0.1:{port}/api/intelligence/ollama-models?base_url=http%3A%2F%2F127.0.0.1%3A9", timeout=5) as r_ol:
                    ol = json.loads(r_ol.read().decode("utf-8"))
                self.assertEqual(ol["models"], [])

                req = Request(
                    f"http://127.0.0.1:{port}/api/settings/ai-provider",
                    data=json.dumps({
                        "provider": "intranet",
                        "base_url": "http://127.0.0.1:11434/v1",
                        "model_name": "qwen3-32b-internal",
                        "api_key": "",
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{port}"},
                    method="POST",
                )
                with urlopen(req, timeout=5) as r2:
                    saved = json.loads(r2.read().decode("utf-8"))
                self.assertEqual(saved["ai_provider"], "intranet")
                self.assertEqual(saved["status"]["ai_provider"], "intranet")
            finally:
                if srv is not None:
                    srv.shutdown()
                    srv.server_close()
                if t is not None:
                    t.join(timeout=2)
                store.close()


if __name__ == "__main__":
    unittest.main()
