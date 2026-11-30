# Windows installation

Pocket Memory runs on Windows 10 or 11 (x64). The desktop interface uses Microsoft Edge WebView2.

## Complete offline package

1. Extract the entire ZIP into a new writable folder.
2. Leave `PocketMemory.exe`, `_internal`, `models`, `licenses`, and the installation record together. Run `PocketMemory.exe`.
3. Use **Settings → Data** to check the location of your library. A complete backup includes notes and attachments.

## Software updates

Open **Settings → Software Update** to check for a newer version. The program update reuses the models on your computer. Before updating, save your edits and export a complete backup in **Settings → Data**.

If an update fails, read the message in the update panel. Security software can quarantine an update component. On a managed computer, follow your organization's policy if you see a security alert. If you are permitted to use the official complete package, exit Pocket Memory from the notification area, extract the whole package into a new folder, and start it there. Choose the original library in **Settings → Data**. Keep your previous installation and backup until your notes and attachments open correctly.

## Source mode

1. Install Python 3.11 (x64) and enable **Add python.exe to PATH**. Clone the [source repository](https://github.com/AshleySama/pocket-memory-agent) or choose **Code → Download ZIP** and extract it fully. Open PowerShell in the folder containing `app.py`.
2. Run `setup_venv.bat` in the repository root to install Python dependencies. For OCR, semantic search and model-backed answers, prepare the corresponding [model assets](MODELS.md).
3. Once the installer reports `all imports OK`, run `.\run_dev.bat` to open the desktop window. The default source-mode library is `dev-data` in the project folder. The browser command below uses the same library.

## Browser quick start

For notes and keyword search, open PowerShell in the extracted source folder and run these commands. The first two commands are needed only for the initial setup.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "numpy>=1.26,<3.0" "markdown-it-py==4.0.0"
.\.venv\Scripts\python.exe app.py --browser --data-dir .\dev-data --port 8765
```

The workspace opens in your system browser, usually at `http://127.0.0.1:8765/`. If that port is busy, use the local address printed by the launcher. To stop the background service, run `.\.venv\Scripts\python.exe app.py --quit --data-dir .\dev-data` in a second PowerShell window in the same folder.

To add the desktop interface, file importers, OCR or model-backed answers, run `.\setup_venv.bat` in the same folder and follow the [model setup guide](MODELS.md) for the features you need.

## Data and drafts

**Settings → Data** can switch to a different library or migrate the active library to a new folder. Switching opens the selected folder. Migration copies the active library. Use complete backup and restore to keep notes, attachments and indexes together.

Existing notes autosave after a short pause. New notes need an initial save. If a save fails, check the save status and use **Retry** or the draft box to recover the edit.
