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

1. Install Python 3.11 (x64) and clone the [source repository](https://github.com/AshleySama/pocket-memory-agent).
2. Run `setup_venv.bat` in the repository root to install Python dependencies. For OCR, semantic search and model-backed answers, prepare the corresponding [model assets](MODELS.md).
3. Run `run_dev.bat`. To open the local interface explicitly in a browser, pass `--browser` to `app.py` when using the project's virtual environment.

## Data and drafts

**Settings → Data** can switch to a different library or migrate the active library to a new folder. Switching opens the selected folder. Migration copies the active library. Use complete backup and restore to keep notes, attachments and indexes together.

Existing notes autosave after a short pause. New notes need an initial save. If a save fails, check the save status and use **Retry** or the draft box to recover the edit.
