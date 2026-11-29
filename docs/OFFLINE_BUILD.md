# 1.1.0 构建说明

当前完整包和新版程序包默认使用 `--executor main-exe-v1`（schema 2），不需要独立worker；源码中的旧单步打包入口已停止，以spec和prepare_offline_delivery.py为准。

面向原版13/14的程序更新包必须单独使用 `--mode update --executor legacy-bridge`，传入实际构建的双协议worker和 `--bridge-worker-receipt`。凭据绑定主EXE/worker SHA256及真实 `--describe-capabilities` 探针结果；不允许仅修改schema或跳过探针。旧通道不能指向无worker的schema 2 ZIP。

已知升级限制见[安装与更新说明](INSTALL_WINDOWS.md#software-updates)。

---

# 构建完整离线包和小程序更新包

使用 Windows x64 和 Python 3.11，安装 `requirements-dev.txt` 中的依赖。本版使用 PyInstaller 6.22.3。单独准备已核验的模型目录，包括 4B GGUF、BGE、OCR、MultiBERT 和 NLTK 数据。

```powershell
$env:POCKET_MEMORY_NO_MODELS = '1'
.venv\Scripts\python.exe -m PyInstaller --noconfirm PocketMemory.spec
```

将 `scripts/PACKAGE_README.txt` 以 `README.txt` 为名放入 `dist/PocketMemory/`。将仓库根目录的 `LICENSE`、`NOTICE` 复制到该目录，再将整个 `licenses/` 复制为 `dist/PocketMemory/licenses/`。第三方声明、重排模型署名和源码分发说明均随该目录交付。然后生成完整离线布局。

```powershell
.venv\Scripts\python.exe scripts/prepare_offline_delivery.py --built-app dist/PocketMemory --model-source D:/verified-models --destination release/PocketMemory-1.1.0 --version 1.1.0 --mode full --executor main-exe-v1 --schema-id legacy-unversioned
```

在独立配置和临时资料库下启动完整布局中的 EXE，检查 OCR、文件解析、问答、资料汇编和备份。交付 ZIP 应取自干净的构建输出。

将 `--mode full` 改为 `--mode update` 并选择新输出目录，可生成仅含程序及校验清单的更新布局。把本版的四条更新标题按完整包 `README.txt` 中的顺序写入该目录根部的 `更新说明.txt`，并在发布清单的 `notes` 中使用相同文字。沿用原资料库结构的版本使用上述 `schema-id`。

完整 ZIP 以版本目录为根；程序更新 ZIP 必须直接包含 `update-manifest.json` 和 `payload/`，不能额外套一层目录。更新清单的 URL 指向版本化程序包，`size` 与 `sha256` 取最终 ZIP 的实值；不指向包含模型的 `latest` 完整包。

`scripts/release_policy.py` 与 spec、交付脚本共同执行排除规则。保留 OCR、推理和文档解析依赖，以及它们需要的运行时元数据。

模型应位于EXE同级models目录，仅完整首次包带模型。校验模型文件逐项SHA256与既有模型清单一致。最终ZIP以版本化目录为根，检查CRC、文件白名单及版本后生成SHA256。保留旧包；不自动覆盖 `latest` 或上传云端。应用更新须在可信发布通道实际验证后上线。
