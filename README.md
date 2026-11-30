# Pocket Memory

Pocket Memory 是一款 Windows 本地个人知识库工具。你可以把笔记和文件放在一起，直接向资料提问，点开引用核对原文，也可以选取几份资料整理成文稿。

当前版本为 **1.1.0**。[查看更新说明](CHANGELOG.md) · [查看产品介绍](https://ashleysama.github.io/pocket-memory-agent/)

## 功能

- **记录与整理**　用页签管理长笔记，用分类、标签和双向链接组织资料。编辑已有笔记时自动保存，草稿箱可用于恢复未提交的内容。
- **导入文件**　支持 TXT、DOCX、XLSX、PDF 和图片，保留原件。搜索可定位到文档的页码、工作表或相应的笔记页签。
- **基于资料提问**　通过全文、关键词和语义检索找到相关段落，在本机生成带引用的回答。点击引用即可回到来源，核对答案所依据的文字。
- **发现关联**　知识图谱展示笔记、标签和双向链接之间的关系。
- **生成资料汇编**　按需选择笔记和文件，限定内容范围，生成可编辑、可导出的 HTML 文稿。
- **处理待办**　从笔记或粘贴的内容中提取行动项，修改并确认后保存。

![Pocket Memory 工作台，包含笔记列表和多页签编辑区](site/static/img/workspace-tabs-supplied-20261118.png)

![智能问答界面，回答、引用和原文高亮可同时核对](site/static/img/rag-supplied-20261118.png)

## 在 Windows 上使用

完整离线包包含本地 4B 模型。将整个压缩包解压到新的可写文件夹，双击 `PocketMemory.exe`。升级前可在“设置 → 数据”导出完整备份，并在新版本中确认笔记和附件均可打开。[安装与更新说明](docs/INSTALL_WINDOWS.md#software-updates)

默认模型是 Qwen3-4B-Instruct-2507 Q4_K_M，资料检索和模型推理都在本机运行。办公笔记本上的首问时间会随硬件、资料长度和模型加载状态变化。涉及金额、期限或例外条件时，可点开引用逐项核对。

## 从源码运行

在 Windows 10/11 x64 上安装 Python 3.11，并为桌面窗口准备 Microsoft Edge WebView2。在 PowerShell 中运行以下命令。

```powershell
git clone https://github.com/AshleySama/pocket-memory-agent.git
cd pocket-memory-agent
.\setup_venv.bat
.\run_dev.bat
```

模型文件需单独准备。基础笔记管理和关键词检索可以直接使用。[模型配置说明](docs/MODELS.md)

## 构建与测试

本地开发可参考[程序结构](docs/ARCHITECTURE.md)和[离线构建说明](docs/OFFLINE_BUILD.md)。从仓库根目录运行以下测试，可以检查笔记保存、文档导入、问答引用、汇编导出和升级交接。

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/frontend/test_note_citation_spans.cjs
```

## 许可

项目源码采用 Apache-2.0。模型与第三方依赖分别遵循其发布方的许可。[源码许可证](LICENSE) · [署名通知](NOTICE) · [第三方声明](licenses/THIRD_PARTY_NOTICES.md) · [源码分发说明](licenses/SOURCE_DISTRIBUTION.md)
