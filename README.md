# Pocket Memory

Pocket Memory 是一款 Windows 本地个人知识库工具。你可以把笔记和文件放在一起，直接向资料提问，点开引用核对原文，也可以选取几份资料整理成文稿。

当前版本为 **1.1.1**。[查看产品介绍](https://ashleysama.github.io/pocket-memory-agent/) · [观看实机演示](https://download-files-1312623621.cos.ap-beijing.myqcloud.com/pocket-memory-demo.mp4) · [版本记录](CHANGELOG.md)

![Pocket Memory 笔记工作台，左侧是分类，中间是笔记列表，右侧是多页签编辑区](site/static/img/workbench-20261116.png)

## 实机演示

[![点击观看 Pocket Memory 桌面端实机演示](site/static/img/readme-demo-preview.jpg)](https://download-files-1312623621.cos.ap-beijing.myqcloud.com/pocket-memory-demo.mp4)

点击上方画面直接播放[实机演示视频 (MP4)](https://download-files-1312623621.cos.ap-beijing.myqcloud.com/pocket-memory-demo.mp4)，也可前往[产品宣传页](https://ashleysama.github.io/pocket-memory-agent/#demo)在线倍速观看，连贯展示免安装启动、资料溯源提问、离线截图 OCR、知识图谱与资料汇编导出。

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

完整包内置本地 4B 模型。轻量包保留检索和 OCR，可在设置中按需下载 4B 模型。任选一包，解压到新的可写文件夹后，双击 `PocketMemory.exe` 即可启动。[下载完整包](https://download-files-1312623621.cos.ap-beijing.myqcloud.com/PocketMemory-latest.zip) · [下载 1.1.1 轻量包](https://download-files-1312623621.cos.ap-beijing.myqcloud.com/PocketMemory-1.1.1-Lite.zip)

默认使用本机 Qwen3-4B-Instruct-2507 Q4_K_M，资料检索和模型推理都在本机运行。在设置中也可选择外部模型服务。办公笔记本上的首问时间会随硬件、资料长度和模型加载状态变化。涉及金额、期限或例外条件时，可点开引用逐项核对。

## 从源码运行

在 **Windows 10/11 x64** 上安装 **64 位 Python 3.11**，安装时勾选 **Add python.exe to PATH**。在 GitHub 点击 **Code → Download ZIP** 并完整解压，或运行 `git clone https://github.com/AshleySama/pocket-memory-agent.git`。在含有 `app.py` 的文件夹打开 PowerShell，选下面一种方式启动。

### 在浏览器里体验笔记和搜索

首次运行这三条命令。以后只需运行最后一条，就能打开同一份笔记。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "numpy>=1.26,<3.0" "markdown-it-py==4.0.0"
.\.venv\Scripts\python.exe app.py --browser --data-dir .\dev-data --port 8765
```

### 运行完整桌面工作台

桌面窗口需要 Microsoft Edge WebView2 Runtime。首次运行 `.\setup_venv.bat` 并保持联网。看到 `all imports OK` 后按任意键返回，再运行 `.\run_dev.bat`。以后只需运行启动脚本。两种方式默认都把笔记保存在项目的 `dev-data` 文件夹。[启动与退出说明](docs/INSTALL_WINDOWS.md#source-mode)

GitHub 源码包不含模型权重。要启用完整的本地智能问答，还需准备 4B 模型、语义检索和重排等资源。图片文字识别另需 OCR 模型。[模型文件及放置位置](docs/MODELS.md)

## 构建与测试

本地开发可参考[程序结构](docs/ARCHITECTURE.md)和[离线构建说明](docs/OFFLINE_BUILD.md)。从仓库根目录运行以下测试，可以检查笔记保存、文档导入、问答引用、汇编导出和升级交接。

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
node tests/frontend/test_note_citation_spans.cjs
```

## 许可

项目源码采用 Apache-2.0。模型与第三方依赖分别遵循其发布方的许可。[源码许可证](LICENSE) · [署名通知](NOTICE) · [第三方声明](licenses/THIRD_PARTY_NOTICES.md) · [源码分发说明](licenses/SOURCE_DISTRIBUTION.md)
