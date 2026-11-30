# Architecture

Pocket Memory is a single-user Windows desktop application. The desktop WebView and browser interface both connect to a local HTTP service bound to a loopback address.

## Documents and storage

Notes and attachments are stored locally. SQLite holds note metadata, full-text indexes and retrieval records. Imported documents keep their original file alongside the extracted text. Extracted segments record their page, worksheet, row range or note tab when the parser can identify it.

## Answering a question

1. The server resolves the question and the user's selected scope against the active library.
2. The default retrieval backend combines BM25 and local BGE vector results. FlashRank reranks candidate evidence. Source boundaries and table fields help select the text relevant to the question.
3. When the selected source directly provides a supported answer, the application can quote it. Other questions go to the local GGUF model with the selected evidence.
4. The response identifies the supporting sources and available original-text spans. The interface groups citations from the same source and uses those spans to highlight the evidence when the reference opens.

The default backend is `retained`; its implementation is under `pocket_memory/rag/retained/`. The `rag_backend` setting also supports the legacy backend. The service refreshes retrieval state when the library changes. Different hardware, source lengths and model load states affect response time.

## Reading, editing and compiling

The note editor saves each tab independently and reports the result. Draft recovery uses browser storage and a library-specific draft store. In the compilation workspace, users select notes or documents, specify a content scope, edit the resulting document and export it as HTML. The selected material retains its source references.

## Local operation

`app.py` starts the desktop application. Its HTTP service is intended for access from the same computer. See [Windows installation](INSTALL_WINDOWS.md), [model setup](MODELS.md) and [privacy](PRIVACY.md).
