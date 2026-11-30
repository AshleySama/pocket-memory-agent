# 构建 Windows 离线包

1.1.0 使用 Windows x64、Python 3.11 和 PyInstaller 6.22.3。先安装 `requirements-dev.txt` 中的依赖，并按[模型配置说明](MODELS.md)准备完整模型目录。模型、许可证和应用运行库在完整包中分别保留。

## 构建桌面程序

在仓库根目录运行以下命令。此步骤构建程序，可在生成完整包时加入模型。

```powershell
$env:POCKET_MEMORY_NO_MODELS = '1'
.venv\Scripts\python.exe -m PyInstaller --noconfirm PocketMemory.spec
```

将 `scripts/PACKAGE_README.txt` 复制为 `dist/PocketMemory/README.txt`，把根目录下的 `LICENSE`、`NOTICE` 和整个 `licenses/` 放入 `dist/PocketMemory/`。这些文件记录源码、依赖和模型的许可及署名。

## 生成完整离线包

以下示例使用仓库下的 `models/` 作为模型来源，交付目录须为新目录。

```powershell
.venv\Scripts\python.exe scripts/prepare_offline_delivery.py --built-app dist/PocketMemory --model-source models --destination release/PocketMemory-1.1.0 --version 1.1.0 --mode full --executor main-exe-v1 --schema-id legacy-unversioned
.venv\Scripts\python.exe scripts/check_update_component.py release/PocketMemory-1.1.0
.venv\Scripts\python.exe scripts/create_zip64.py release/PocketMemory-1.1.0 release/PocketMemory-1.1.0-Full.zip
```

完整 ZIP 以版本目录为根，模型位于 EXE 同级的 `models/`。解压后可在独立资料库中启动程序，检查笔记、文档导入、模型加载与备份。

## 生成程序更新包

使用 `--mode update` 和单独的新输出目录生成程序更新布局。它包含 `update-manifest.json` 与 `payload/`，不包含模型。打包时保持这两个条目位于 ZIP 根部。更新说明可写入根部的 UTF-8 文件 `更新说明.txt`，与清单中的 `notes` 一致。发布清单中的 `size` 和 `sha256` 应取自最终程序更新 ZIP。

1.1.0 使用清单格式 2 和主程序内置更新器 `main-exe-v1`。`legacy-unversioned` 表示兼容既有资料库结构。制作面向 1.0.13 或 1.0.14 的旧格式更新包时，请使用 `--mode update --executor legacy-bridge`，并提供与实际可执行文件匹配的 `--bridge-worker-receipt`。旧版兼容参数和文件要求可通过 `scripts/prepare_offline_delivery.py --help` 查看。

[安装与更新说明](INSTALL_WINDOWS.md#software-updates)
