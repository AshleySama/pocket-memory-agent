/* Copyright 2026 AshleySama
 * SPDX-License-Identifier: Apache-2.0
 */

const state = {
  notes: [],
  taxonomy: { total: 0, categories: [], tags: [] },
  folders: [],
  selectedFolderId: null,
  expandedFolders: new Set(),
  embeddingStatus: null,
  intelligenceStatus: null,
  editingId: null,
  imageDataUrl: null,
  imageName: null,
  selectedDirectory: null,
  filter: {},
  ocrPollTimer: null,
  activeTimers: [],
  pendingScrollId: null,
  selectedNoteId: null,
  resultScope: "note",
  pendingContentSaves: new Map(),
  noteEditorSessions: new Map(),
  editorActiveTabs: new Map(),
  editorSelection: null,
  allNotes: [],
  documents: [],
  searchDocuments: [],
  documentStatus: null,
  documentPollTimer: null,
  documentReplacementId: null,
  documentReplacing: false,
  reportSelectionMode: false,
  reportSelection: new Map(),
  reportDraft: null,
  newNoteDraft: null,
  newNoteSaving: false,
  resultSortDirection: "manual",
  askHistory: [],
  askHistoryScopeKey: null,
  askScope: { mode: 'all', note_ids: [], document_ids: [], label: '全部资料' },
  askCurrentNote: null,
  askEditorNote: null,
  askSources: null,
  askSourcePicker: null,
  refreshRevision: 0,
  draftNoteSources: new Map(),
  renameSaving: 0,
  updatePendingWrites: 0,
  pendingAttachmentReads: 0,
};

/* ---- 风格定义 ----
   每个风格包含 id（对应 CSS 的 data-theme）和名称。
   新增风格时：1) 在此数组添加条目  2) 在 styles.css 添加 html[data-theme="id"] 变量覆盖
*/
const THEMES = [
  { id: "aqua-memory", name: "泠川" },
  { id: "paper-warm", name: "素笺" },
  { id: "ink-scholar", name: "墨客" },
  { id: "nordic-mint", name: "北野" },
  { id: "midnight-focus", name: "星阑" },
];

/* iOS 风格页签调色板 */
const TAB_COLORS = ["#007AFF", "#34C759", "#FF9500", "#AF52DE", "#FF2D55", "#5AC8FA", "#FFCC00", "#5856D6"];

function tabColor(name) {
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = (hash * 31 + name.charCodeAt(i)) | 0;
  return TAB_COLORS[Math.abs(hash) % TAB_COLORS.length];
}

const TABLER_ICON_PATHS = {
  pinned: '<path d="M9 4v6l-2 4v2h10v-2l-2-4v-6"/><path d="M12 16v5"/><path d="M8 4h8"/>',
  "pinned-off": '<path d="M3 3l18 18"/><path d="M15 4.5l-3.249 3.249m-2.57 1.433l-2.181 .818l-1.5 1.5l7 7l1.5-1.5l.82-2.186m1.43-2.563l3.25-3.251"/><path d="M9 15l-4.5 4.5"/><path d="M14.5 4l5.5 5.5"/>',
  trash: '<path d="M4 7h16"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M5 7l1 12a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2l1-12"/><path d="M9 7v-3a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3"/>',
  heart: '<path d="M19.5 12.6L12 20l-7.5-7.4a5 5 0 1 1 7.5-6.5 5 5 0 1 1 7.5 6.5"/>',
  edit: '<path d="M8 20H4v-4L16 4a2.8 2.8 0 0 1 4 4L8 20z"/><path d="m14 6 4 4"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  more: '<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
  history: '<path d="M3 11a9 9 0 1 1 2.6 7.4"/><path d="M3 4v7h7"/><path d="M12 7v5l3 2"/>',
  sparkles: '<path d="m12 3 2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z"/>',
  "arrow-up": '<path d="M12 19V5m-6 6 6-6 6 6"/>',
  refresh: '<path d="M20 7v5h-5M4 17v-5h5"/><path d="M6 7a7 7 0 0 1 12-1l2 3M4 15l2 3a7 7 0 0 0 12-1"/>',
  save: '<path d="M6 3h11l4 4v13H3V3h3z"/><path d="M7 3v6h9V3M7 20v-7h10v7"/>',
  x: '<path d="m6 6 12 12M6 18 18 6"/>',
  bold: '<path d="M7 4h6a4 4 0 0 1 0 8H7zm0 8h7a4 4 0 0 1 0 8H7z"/>',
  italic: '<path d="M11 4h6M7 20h6M14 4 10 20"/>',
  underline: '<path d="M6 4v6a6 6 0 0 0 12 0V4M4 20h16"/>',
  list: '<path d="M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01"/>',
  "list-numbers": '<path d="M10 6h10M10 12h10M10 18h10M3 4h1v5M3 13a2 2 0 0 1 3 1c0 2-3 2-3 5h3"/>',
  quote: '<path d="M4 6h6v6H6c0 3-1 4-3 5M14 6h6v6h-4c0 3-1 4-3 5"/>',
};

function tablerIcon(name, className) {
  return `<svg class="${className}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.35" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${TABLER_ICON_PATHS[name]}</svg>`;
}

function applyTheme(themeId) {
  document.documentElement.dataset.theme = themeId;
  try { localStorage.setItem("pocket-memory-theme", themeId); } catch (e) { /* ignore */ }
}

function savedTheme() {
  try {
    const saved = localStorage.getItem("pocket-memory-theme") || "aqua-memory";
    // 已删除的主题回退到默认，避免样式失效
    const valid = THEMES.some((t) => t.id === saved);
    return valid ? saved : "aqua-memory";
  } catch (e) { return "aqua-memory"; }
}

const $ = (selector) => document.querySelector(selector);
const draftVault = new PocketDraftVault({api:request, storage:(() => { try { return window.localStorage; } catch (_) { return null; } })(), changed:paintDraftProtection});
const importQueue = new PocketImportQueue({api:request, read:readFileAsDataUrl, library:() => draftVault.library,
  cache:new PocketImportCache(),
  changed:renderImportQueue, hash:async data => {
    const bytes = Uint8Array.from(atob(data.slice(data.indexOf(',') + 1)), ch => ch.charCodeAt(0));
    const digest = await crypto.subtle.digest('SHA-256', bytes);
    return Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2,'0')).join('');
  }, storage:(() => { try { return window.localStorage; } catch (_) { return null; } })()});

function switchPane(paneId) {
  document.querySelectorAll(".detail-tab[data-pane]").forEach((tab) => {
    tab.classList.toggle("active", tab.dataset.pane === paneId);
  });
  document.querySelectorAll(".detail-pane").forEach((pane) => {
    pane.classList.toggle("active", pane.id === paneId);
  });
}

document.querySelectorAll(".detail-tab[data-pane]").forEach((tab) => {
  tab.addEventListener("click", () => switchPane(tab.dataset.pane));
});

async function request(url, options = {}) {
  if (state.activeAsk && /^(POST|PUT|DELETE|PATCH)$/i.test(options.method || "GET")
      && /^\/api\/(notes|documents|settings|data|backup|restore)(?:\/|$)/.test(url)) {
    stopAskWaiting("资料正在修改，已停止本次等待。修改完成后可重新提问。");
  }
  const headers = { "Content-Type": "application/json", ...options.headers };
  if ((/^\/api\/documents(?:\/|\?|$)/.test(url) || (/^(POST|PUT|DELETE|PATCH)$/i.test(options.method || 'GET') && /^\/api\/notes(?:\/|$)/.test(url))) && draftVault.library && !headers['X-PocketMemory-Library']) {
    headers['X-PocketMemory-Library'] = draftVault.library;
  }
  const trackedWrite = /^(POST|PUT|DELETE|PATCH)$/i.test(options.method || 'GET') && !/^\/api\/drafts(?:\/|$)/.test(url);
  if (trackedWrite) state.updatePendingWrites += 1;
  // Bound initial read waits only. Saves, imports and model calls keep their existing contract.
  const startupRead = window.PocketStartup?.pending && (options.method || 'GET').toUpperCase() === 'GET'
    && /^\/api\/(notes|drafts|settings|documents(?:\/status)?|taxonomy|folders|embedding\/status|intelligence\/status)(?:\?|$)/.test(url);
  const controller = startupRead ? new AbortController() : null;
  let timedOut = false;
  const forwardAbort = () => controller.abort();
  if (controller && options.signal) {
    if (options.signal.aborted) controller.abort();
    else options.signal.addEventListener('abort', forwardAbort, {once:true});
  }
  const readTimer = controller ? setTimeout(() => { timedOut = true; controller.abort(); }, 20000) : null;
  try {
    const response = await fetch(url, { ...options, headers, ...(controller ? {signal:controller.signal} : {}) });
    const payload = await response.json();
    if (!response.ok) {
      const error = new Error(payload.error || "操作失败");
      error.status = response.status;
      error.payload = payload;
      throw error;
    }
    return payload;
  } catch (error) {
    if (timedOut) throw new Error('初次读取资料超时，请确认服务正常后重新加载页面');
    throw error;
  } finally {
    clearTimeout(readTimer);
    if (controller && options.signal) options.signal.removeEventListener('abort', forwardAbort);
    if (trackedWrite) state.updatePendingWrites = Math.max(0, state.updatePendingWrites - 1);
  }
}

function syncCachedNote(noteId, patch) {
  const seen = new Set();
  for (const collection of [state.notes, state.allNotes]) {
    for (const note of collection || []) {
      if (note.id !== noteId || seen.has(note)) continue;
      Object.assign(note, patch);
      seen.add(note);
    }
  }
}

async function flushPendingContentSaves({ allowFailedDraft = false } = {}) {
  const content = currentNoteEditor();
  let session = null, saved = true;
  if (content?.getAttribute("contenteditable") === "true") {
    session = captureEditorDraft(content);
    saved = await saveEditorContent(content, { retryFailed: false });
  }
  const pending = [...state.pendingContentSaves.values()];
  const results = pending.length ? await Promise.all(pending) : [];
  if (!results.every(Boolean)) return false;
  if (saved) return true;
  return allowFailedDraft && await preserveFailedEditorForNavigation(content, session);
}

async function preserveFailedEditorForNavigation(content, session) {
  const noteId = Number(content?.dataset.noteId), library = draftVault.library, epoch = draftVault.epoch;
  const isCurrent = () => library && library === draftVault.library && epoch === draftVault.epoch
    && currentNoteEditor() === content && state.noteEditorSessions.get(noteId) === session
    && session.status === "error" && !session.conflict && !session.composing && !state.pendingContentSaves.has(noteId);
  if (!session || !isCurrent()) return false;
  captureEditorDraft(content);
  const entry = draftVault.active.get(draftKey(noteId));
  if (!entry || !await draftVault.flush(entry)) {
    showToast("草稿尚未保存到本机", "请重试草稿保存，成功后即可切换笔记。");
    return false;
  }
  if (!isCurrent()) return false;
  captureEditorDraft(content);
  if (draftVault.active.get(draftKey(noteId)) !== entry || entry.closed || entry.dirty
      || entry.record.library_id !== library || entry.record.content !== session.draft) return false;
  // Keep the failed session and its journal alive. Only this persisted version
  // may leave the editor; later typing or another save revokes the permission.
  clearEditorAutosave(session);
  session.navigationDraft = session.draft;
  return true;
}

function currentNoteEditor() {
  return $("#editor-dock-content .note-content[data-note-id]");
}

function noteEditorSession(content) {
  const noteId = Number(content?.dataset.noteId);
  if (!noteId) return null;
  if (!state.noteEditorSessions.has(noteId)) {
    const text = content.querySelector(".note-empty-body") ? "" : editableContentToMarkdown(content);
    const note = state.draftNoteSources.get(noteId) || state.allNotes.find(n => Number(n.id) === noteId);
    state.noteEditorSessions.set(noteId, { saved: text, draft: text, baseContent: note?.content ?? text, editing: false, status: "saved", error: "" });
  }
  const session = state.noteEditorSessions.get(noteId);
  content.dataset.saved = session.saved;
  return session;
}

function captureEditorDraft(content = currentNoteEditor()) {
  if (!content || content.getAttribute("contenteditable") !== "true") return null;
  const session = noteEditorSession(content);
  if (!session) return null;
  const draft = editableContentToMarkdown(content);
  if (draft !== session.draft) delete session.navigationDraft;
  session.draft = draft;
  if (session.status !== "saving" && session.status !== "error") {
    session.status = session.draft === session.saved ? "saved" : "dirty";
  }
  capturePersistentEditor(content, session);
  return session;
}

function paintEditorState(content) {
  const session = noteEditorSession(content);
  const note = content?.closest(".note");
  if (!session || !note) return;
  note.classList.toggle("is-editing", session.editing);
  content.classList.toggle("editable", session.editing);
  const editable = session.editing ? "true" : "false";
  if (content.getAttribute("contenteditable") !== editable) content.setAttribute("contenteditable", editable);
  const toolbar = note.querySelector(".editor-toolbar");
  if (toolbar) toolbar.hidden = !session.editing;
  const toggle = note.querySelector('[data-action="toggle-note-edit"]');
  // Saving can repaint between pointerdown and click. Keep the button's child
  // nodes stable until its mode changes so a blur-save cannot swallow click.
  if (toggle && toggle.dataset.editorMode !== editable) {
    toggle.innerHTML = `${tablerIcon(session.editing ? "check" : "edit", "editor-control-icon")}<span>${session.editing ? "阅读" : "编辑"}</span>`;
    toggle.setAttribute("aria-label", session.editing ? "结束编辑，返回阅读" : "编辑当前页签");
    toggle.dataset.editorMode = editable;
  }
  const status = note.querySelector(".note-save-status");
  if (status) {
    status.dataset.state = session.status;
    status.textContent = session.conflict ? "原笔记已更新，草稿已保留" : { dirty: "等待自动保存", saving: "保存中…", error: "保存失败，草稿已保留", saved: "已保存" }[session.status];
    status.title = session.error || (session.updatedAt ? `最后保存：${session.updatedAt}` : "");
  }
  const retry = note.querySelector('[data-action="retry-note-save"]');
  if (retry) retry.hidden = session.status !== "error";
  for (const action of note.querySelectorAll('[data-current-tab-action]')) action.dataset.id = content.dataset.noteId;
}

function refreshEditorSaveState(noteId) {
  const content = currentNoteEditor();
  if (Number(content?.dataset.noteId) === noteId) paintEditorState(content);
}

function clearEditorAutosave(session) {
  if (!session) return;
  clearTimeout(session.autosaveTimer);
  session.autosaveTimer = null;
}

function scheduleEditorAutosave(content, session = noteEditorSession(content)) {
  if (!session || content?.dataset.draft === "1") return;
  clearEditorAutosave(session);
  if (session.composing || session.conflict || session.failedDraft === session.draft || (session.draft === session.saved && !session.writeUncertain)) return;
  const noteId = Number(content.dataset.noteId), library = draftVault.library;
  session.autosaveTimer = setTimeout(() => {
    session.autosaveTimer = null;
    if (state.noteEditorSessions.get(noteId) !== session || library !== draftVault.library || session.composing) return;
    const visible = currentNoteEditor();
    const target = Number(visible?.dataset.noteId) === noteId ? visible : content;
    if (target.isConnected) void saveEditorContent(target, { automatic: true });
  }, 1500);
}

function saveEditorContent(content = currentNoteEditor(), { automatic = false, retryFailed = !automatic } = {}) {
  const session = captureEditorDraft(content) || (content ? noteEditorSession(content) : null);
  if (!session) return Promise.resolve(true);
  const noteId = Number(content.dataset.noteId);
  clearEditorAutosave(session);
  if (!automatic) session.flushRequested = true;
  if (session.composing) {
    if (!state.pendingContentSaves.has(noteId)) session.flushRequested = false;
    return Promise.resolve(false);
  }
  if (state.pendingContentSaves.has(noteId)) return state.pendingContentSaves.get(noteId);
  if (!retryFailed && (session.conflict || session.failedDraft === session.draft)) {
    session.flushRequested = false;
    return Promise.resolve(false);
  }
  delete session.navigationDraft;
  if (session.draft === session.saved && !session.writeUncertain && !session.conflict) {
    session.status = "saved";
    session.error = "";
    delete session.failedDraft;
    session.flushRequested = false;
    refreshEditorSaveState(noteId);
    return Promise.resolve(true);
  }
  // A single queue per real note/tab ID prevents an earlier response from
  // overwriting newer typing. The saved baseline advances only after success.
  const library = draftVault.library;
  const isCurrent = () => state.noteEditorSessions.get(noteId) === session && library === draftVault.library;
  const acceptSaved = (updated, submitted) => {
    session.saved = submitted;
    session.writeUncertain = false;
    session.uncertainContent = null;
    session.baseContent = updated.content ?? submitted;
    session.conflict = false;
    delete session.failedDraft;
    state.draftNoteSources.set(noteId, {...state.draftNoteSources.get(noteId), ...updated});
    session.updatedAt = updated.updated_at || "";
    syncCachedNote(noteId, { content: updated.content ?? submitted, updated_at: updated.updated_at });
    if (session.draft !== session.saved) capturePersistentEditor(content, session);
  };
  const save = (async () => {
    while (session.draft !== session.saved || session.writeUncertain || session.conflict) {
      if (session.composing || (!session.flushRequested && session.autosaveTimer != null)) break;
      let submitted = session.draft;
      session.status = "saving";
      session.error = "";
      refreshEditorSaveState(noteId);
      try {
        if (session.writeUncertain) {
          // A lost response can follow a successful write. Reconcile that
          // snapshot without adopting unrelated edits made by another window.
          const current = await request(`/api/notes/${noteId}`, { headers: { "X-PocketMemory-Library": library } });
          if (!isCurrent()) return false;
          if (current.content === session.uncertainContent) acceptSaved(current, session.uncertainContent);
          else if (current.content !== session.baseContent) {
            const conflict = new Error("原笔记已被其他窗口更新，请从草稿箱另存一份，保留两份内容。");
            conflict.status = 409;
            throw conflict;
          } else {
            session.writeUncertain = false;
            session.uncertainContent = null;
          }
          if (session.draft === session.saved) continue;
          if (session.composing || (!session.flushRequested && session.autosaveTimer != null)) break;
          submitted = session.draft;
        }
        session.uncertainContent = submitted;
        const updated = await request(`/api/notes/${noteId}`, { method: "PUT", body: JSON.stringify({ content: submitted, expected_content: session.baseContent, autosave: true }) });
        if (!isCurrent()) return false;
        acceptSaved(updated, submitted);
      } catch (error) {
        if (!isCurrent()) return false;
        session.conflict = error.status === 409;
        session.writeUncertain = !session.conflict;
        clearEditorAutosave(session);
        session.status = "error";
        session.error = error.message;
        session.failedDraft = submitted;
        capturePersistentEditor(content, session);
        refreshEditorSaveState(noteId);
        showToast(session.conflict ? "原笔记已更新，草稿已保留" : "保存失败，草稿已保留", session.conflict ? "可从草稿箱另存一份，保留两份内容。" : `${error.message}；可点击重试或按 Ctrl+S。`);
        if (session.draft !== submitted) scheduleEditorAutosave(content, session);
        return false;
      }
    }
    if (session.composing || session.draft !== session.saved || session.writeUncertain || session.conflict) {
      session.status = "dirty";
      refreshEditorSaveState(noteId);
      return false;
    }
    clearEditorAutosave(session);
    session.status = "saved";
    void draftVault.close(draftKey(noteId));
    refreshEditorSaveState(noteId);
    return true;
  })();
  state.pendingContentSaves.set(noteId, save);
  save.finally(() => {
    session.flushRequested = false;
    if (state.pendingContentSaves.get(noteId) === save) state.pendingContentSaves.delete(noteId);
  });
  return save;
}

async function toggleNoteEditing(content = currentNoteEditor()) {
  if (!content) return;
  const session = noteEditorSession(content);
  if (session.editing) {
    if (!await saveEditorContent(content)) return;
    session.editing = false;
    delete content.dataset.editing;
    state.editorSelection = null;
    const visible = currentNoteEditor();
    const target = Number(visible?.dataset.noteId) === Number(content.dataset.noteId) ? visible : content;
    paintEditorState(target);
    target.closest(".note")?.querySelector('[data-action="toggle-note-edit"]')?.focus();
  } else {
    session.editing = true;
    content.querySelector(".note-empty-body")?.remove();
    paintEditorState(content);
    content.focus({ preventScroll: true });
  }
}

function saveCurrentEditor() {
  if (state.newNoteDraft) return saveNewNote();
  const content = currentNoteEditor();
  if (content) return saveEditorContent(content);
  const button = $("#inline-save");
  if (button && !button.disabled && !$("#inline-composer")?.classList.contains("hidden")) button.click();
  return Promise.resolve(true);
}

async function prepareEditorNavigation() {
  if (!await flushPendingContentSaves({ allowFailedDraft: true })) return false;
  if (!state.newNoteDraft) return true;
  if (state.newNoteSaving) return false;
  if (state.pendingAttachmentReads) {
    showToast('图片正在读取', '读取完成后即可切换，草稿会保留在本机。');
    return false;
  }
  syncNewNoteDraftFromDom();
  const draft = state.newNoteDraft;
  if (!await draftVault.park('new', () => state.newNoteDraft === draft && !state.newNoteSaving && !state.pendingAttachmentReads)) {
    showToast('草稿尚未保存到本机', '请点击草稿状态旁的重试，保存成功后即可切换笔记。');
    return false;
  }
  if (state.newNoteDraft !== draft) return false;
  $('#new-note-content')?.setAttribute('contenteditable', 'false');
  state.newNoteDraft = null;
  state.imageDataUrl = null;
  state.imageName = null;
  paintDraftProtection();
  return true;
}

async function prepareLibraryChange() {
  if (importQueue.busy || state.documentReplacing || importQueue.rows.some(x => x.retrying)) { showToast('文件正在提交', '请等待提交结束后再切换资料库。'); return false; }
  if (state.renameSaving || document.querySelector('[data-draft-rename]')) { showToast('标题尚未保存完成', '请先完成标题或页签名称修改，再切换资料库。'); return false; }
  if (state.newNoteSaving || !await flushPendingContentSaves()) return false;
  if ([...state.noteEditorSessions.values()].some(session => session.draft !== session.saved || session.writeUncertain || session.conflict)) {
    showToast('仍有笔记尚未保存', '请返回未保存的笔记重试，保存成功后再切换资料库。'); return false;
  }
  if (!await draftVault.flushAll()) { showToast('草稿尚未写入本机', '请重试草稿保存后再切换资料库。'); return false; }
  if (!state.newNoteDraft) return true;
  syncNewNoteDraftFromDom();
  const draft = state.newNoteDraft;
  if (String(draft.title || "").trim() || String(draft.content || "").trim() || state.imageDataUrl) {
    return Boolean(await saveNewNote());
  }
  return true;
}

function resetEditorForLibraryChange() {
  resetAskScope();
  clearTimeout(state.documentPollTimer);
  state.documents = []; state.documentStatus = null;
  state.documentReplacementId = null;
  $('#doc-preview-body')?.replaceChildren();
  $('#doc-preview')?.classList.add('hidden');
  $('#doc-fab')?.classList.add('hidden');
  $('#timeline')?.classList.remove('hidden');
  $('#import-status-list')?.replaceChildren();
  draftVault.detach();
  state.draftNoteSources.clear();
  // IDs belong to a library. Remove the old DOM before another library can
  // reuse them, so refreshing cannot recapture an old body as a new draft.
  currentNoteEditor()?.setAttribute("contenteditable", "false");
  $("#editor-dock-content")?.replaceChildren();
  for (const session of state.noteEditorSessions.values()) clearEditorAutosave(session);
  state.noteEditorSessions.clear();
  state.editorActiveTabs.clear();
  state.pendingContentSaves.clear();
  state.editorSelection = null;
  state.selectedNoteId = null;
  state.pendingScrollId = null;
  state.editingId = null;
  state.newNoteDraft = null;
  state.imageDataUrl = null;
  state.imageName = null;
  state.notes = [];
  state.allNotes = [];
}

const WORKBENCH_LAYOUT_KEY = "pocket-memory-workbench-layout-v2";
const DEFAULT_WORKBENCH_LAYOUT = { sidebar: null, content: null };
// Preferences survive viewport clamping; displayed widths are only a projection.
let workbenchLayoutPreference = { ...DEFAULT_WORKBENCH_LAYOUT };
let workbenchLayout = { ...DEFAULT_WORKBENCH_LAYOUT };

function workbenchWidth() {
  return Math.max(800, $(".workspace")?.clientWidth || window.innerWidth || 1600);
}

function defaultWorkbenchLayout() {
  const width = workbenchWidth();
  return { sidebar: Math.round(width * 0.15), content: Math.round(width * 0.40) };
}

function clampWorkbenchLayout(layout = workbenchLayoutPreference) {
  const defaults = defaultWorkbenchLayout();
  const width = workbenchWidth();
  const validWidth = (value, fallback) => Number.isFinite(Number(value)) && Number(value) > 0 ? Number(value) : fallback;
  const sidebar = Math.round(Math.min(Math.max(validWidth(layout.sidebar, defaults.sidebar), 160), width - 280 - 360));
  const content = Math.round(Math.min(Math.max(validWidth(layout.content, defaults.content), 280), width - sidebar - 360));
  return { sidebar, content };
}

function applyWorkbenchLayout(layout, { persist = false, changedKey = null } = {}) {
  workbenchLayout = clampWorkbenchLayout(layout);
  const root = document.body;
  root.style.setProperty("--sidebar-width", `${workbenchLayout.sidebar}px`);
  root.style.setProperty("--content-width", `${workbenchLayout.content}px`);
  // Keep search aligned with the middle column even when the sidebar is wide.
  // Only the header wraps; the workspace keeps its existing column widths.
  root.classList.toggle("header-search-stacked", workbenchWidth() - workbenchLayout.sidebar < 1050);
  for (const key of ['sidebar', 'content']) {
    const resizer = document.querySelector(`.${key}-resizer`);
    resizer?.setAttribute("aria-valuenow", String(workbenchLayout[key]));
    resizer?.setAttribute("aria-valuemin", String(key === 'sidebar' ? 160 : 280));
    resizer?.setAttribute("aria-valuemax", String(workbenchWidth() - 360 - (key === 'sidebar' ? 280 : workbenchLayout.sidebar)));
  }
  if (persist && changedKey) {
    // Resizing one divider must not overwrite the other column's wide-screen preference.
    workbenchLayoutPreference[changedKey] = layout[changedKey] == null ? null : workbenchLayout[changedKey];
    try { localStorage.setItem(WORKBENCH_LAYOUT_KEY, JSON.stringify(workbenchLayoutPreference)); } catch (e) { /* ignore */ }
  }
}

function initializeWorkbenchResizers() {
  try {
    const saved = JSON.parse(localStorage.getItem(WORKBENCH_LAYOUT_KEY) || "null");
    if (saved && typeof saved === "object") {
      for (const key of ['sidebar', 'content']) {
        workbenchLayoutPreference[key] = Number.isFinite(Number(saved[key])) && Number(saved[key]) > 0 ? Number(saved[key]) : null;
      }
    }
  } catch (e) { /* ignore */ }
  applyWorkbenchLayout(workbenchLayoutPreference);

  let drag = null;
  document.querySelectorAll(".column-resizer").forEach((resizer) => {
    resizer.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      drag = { key: resizer.dataset.resizeColumn, pointerId: event.pointerId, initialWidth: workbenchLayout[resizer.dataset.resizeColumn] };
      resizer.setPointerCapture(event.pointerId);
      document.body.classList.add("resizing-columns");
    });
    resizer.addEventListener("dblclick", () => {
      const key = resizer.dataset.resizeColumn;
      applyWorkbenchLayout({ ...workbenchLayoutPreference, [key]: null }, { persist: true, changedKey: key });
    });
    resizer.addEventListener("keydown", (event) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home'].includes(event.key)) return;
      event.preventDefault();
      const key = resizer.dataset.resizeColumn;
      const step = event.shiftKey ? 48 : 16;
      const next = { ...workbenchLayout };
      next[key] = event.key === 'Home' ? null : next[key] + (event.key === 'ArrowLeft' ? -step : step);
      applyWorkbenchLayout(next, { persist: event.key === 'Home' || clampWorkbenchLayout(next)[key] !== workbenchLayout[key], changedKey: key });
    });
  });
  document.addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const workspace = $(".workspace");
    if (!workspace) return;
    const x = event.clientX - workspace.getBoundingClientRect().left;
    const next = { ...workbenchLayout };
    next[drag.key] = drag.key === 'sidebar' ? x : x - workbenchLayout.sidebar;
    applyWorkbenchLayout(next);
  });
  document.addEventListener("pointerup", (event) => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    const key = drag.key;
    const changed = workbenchLayout[key] !== drag.initialWidth;
    drag = null;
    document.body.classList.remove("resizing-columns");
    applyWorkbenchLayout(workbenchLayout, { persist: changed, changedKey: key });
  });
  document.addEventListener("pointercancel", (event) => {
    if (!drag || event.pointerId !== drag.pointerId) return;
    drag = null;
    document.body.classList.remove("resizing-columns");
    applyWorkbenchLayout(workbenchLayoutPreference);
  });
  window.addEventListener("resize", () => applyWorkbenchLayout(workbenchLayoutPreference));
}
initializeWorkbenchResizers();

async function downloadFile(url, fallbackFilename) {
  const response = await fetch(url);
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    throw new Error(payload.error || "下载失败");
  }
  const disposition = response.headers.get("Content-Disposition") || "";
  const encodedMatch = disposition.match(/filename\*\s*=\s*UTF-8''([^;]+)/i);
  const match = disposition.match(/filename="?([^";]+)"?/i);
  const filename = encodedMatch ? decodeURIComponent(encodedMatch[1]) : (match?.[1] || fallbackFilename);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.hidden = true;
  document.body.append(link);
  link.click();
  link.remove();
  // 部分 WebView 会在点击下载后才异步读取 Blob。过早回收会生成 0KB 文件。
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60_000);
  return filename;
}

function escapeHtml(value = "") {
  return String(value).replace(/[&<>"']/g, (char) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;" }[char]
  ));
}

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function searchHighlightTerms() {
  const query = $("#search").value.trim();
  if (!query) return [];
  const terms = new Set();
  const add = (value) => {
    const term = value.trim();
    if (term.length >= 2) terms.add(term);
  };
  add(query);
  for (const token of query.split(/[\s,，。；;:：、"'“”‘’()[\]{}<>《》]+/)) {
    add(token);
    const chineseRuns = token.match(/[\u3400-\u9fff]{2,}/g) || [];
    for (const run of chineseRuns) {
      for (let size = Math.min(4, run.length); size >= 2; size -= 1) {
        for (let index = 0; index <= run.length - size; index += 1) {
          add(run.slice(index, index + size));
        }
      }
    }
  }
  return [...terms].sort((a, b) => b.length - a.length || a.localeCompare(b));
}

function directDocumentSearchHighlightTerms(query = "") {
  // A document search result is not a citation. Highlight only the complete
  // user query here; splitting a Chinese query into two-character fragments
  // makes spreadsheet rows look as though nearly every word matched.
  const term = String(query).trim();
  return term.length >= 3 && term.length <= 80 ? [term] : [];
}

function citationHighlightTerms(evidence = "") {
  // A citation is a precise passage selected by RAG. Keep it intact when
  // opening the source; splitting it into query keywords obscures the actual
  // basis of the answer, especially in long spreadsheets and policy notes.
  const terms = new Set();
  const add = (value) => {
    const term = String(value || "").replace(/\s+/g, " ").trim();
    if (term.length >= 3 && term.length <= 760) terms.add(term);
  };
  const source = String(evidence || "").trim();
  add(source);
  source.split(/\r?\n|[；;。！？!?]/).forEach((line) => {
    add(line);
    // RAG may reconstruct a table row as "核心功能：..." while the source
    // table stores only the cell value. Highlight that value as well, so an
    // opened reference visibly points to the exact evidence rather than an
    // unrelated keyword hit.
    const fieldValue = String(line).split(/[：:]/).slice(1).join("：").trim();
    add(fieldValue);
    const compactFieldValue = fieldValue.replace(/\s+/g, "");
    if (/Agent$/i.test(compactFieldValue)) {
      add(compactFieldValue.replace(/Agent$/i, " Agent"));
    }
    const tableLine = String(line).trim();
    const withoutTableEdges = tableLine.replace(/^\|\s*/, "").replace(/\s*\|$/, "").trim();
    add(withoutTableEdges);
    add(withoutTableEdges.replace(/^[-*+]\s+/, ""));
  });
  return [...terms].sort((a, b) => b.length - a.length || a.localeCompare(b));
}

function citationTableRecords(evidence = "") {
  // Keep cells together as a record. A repeated owner/status is not evidence
  // for every other row that happens to contain the same value.
  const records = [];
  let fields = [];
  const flushFields = () => {
    if (fields.length >= 2) records.push({ fields });
    fields = [];
  };
  for (const line of String(evidence).split(/\r?\n/)) {
    const separator = line.includes("|") ? "|" : line.includes("\t") ? "\t" : null;
    if (separator) {
      flushFields();
      const cells = line.trim().replace(/^\|/, "").replace(/\|$/, "")
        .split(separator).map((cell) => cell.trim()).filter(Boolean);
      if (cells.length >= 2 && !cells.every((cell) => /^:?-{2,}:?$/.test(cell))) records.push({ cells });
      continue;
    }
    for (const segment of line.split(/[；;。！？!?]/)) {
      const match = segment.trim().match(/^([^：:]{1,32})[：:]\s*(.+)$/);
      if (!match) continue;
      const label = match[1].replace(/\s+/g, "").toLowerCase();
      if (fields.some((field) => field.label === label)) flushFields();
      fields.push({ label, value: match[2].trim() });
    }
  }
  flushFields();
  return records;
}

function citationTableRowTerms(row, headers, records) {
  const normalize = (value) => String(value).replace(/\s+/g, "").toLowerCase();
  const values = row.map(normalize);
  const labels = headers.map(normalize);
  const terms = new Set();
  for (const record of records) {
    if (record.cells) {
      let cursor = 0;
      const matches = record.cells.every((cell) => {
        const index = values.indexOf(normalize(cell), cursor);
        if (index < 0) return false;
        cursor = index + 1;
        return true;
      });
      if (matches) row.filter(Boolean).forEach((cell) => terms.add(cell));
    } else {
      const indexes = record.fields.map((field) => labels.indexOf(field.label));
      if (record.fields.every((field, index) => indexes[index] >= 0 && values[indexes[index]] === normalize(field.value))) {
        indexes.forEach((index) => { if (row[index]) terms.add(row[index]); });
      }
    }
  }
  return [...terms].sort((a, b) => b.length - a.length);
}

function scrollToCitation(root) {
  requestAnimationFrame(() => {
    root?.querySelector("mark")?.scrollIntoView({ behavior: "smooth", block: "center" });
  });
}

function highlightText(value = "", terms = []) {
  const text = String(value);
  if (!terms.length || !text) return escapeHtml(text);
  const pattern = new RegExp(terms.map(escapeRegExp).join("|"), "giu");
  let cursor = 0;
  let html = "";
  text.replace(pattern, (match, offset) => {
    html += escapeHtml(text.slice(cursor, offset));
    html += `<mark>${escapeHtml(match)}</mark>`;
    cursor = offset + match.length;
    return match;
  });
  html += escapeHtml(text.slice(cursor));
  return html;
}

// 笔记标题集合缓存：renderWikiLinks 据此判断 [[标题]] 是否失效（目标笔记不存在）。
// 在 loadNotes 赋值 state.allNotes 后通过 invalidateNoteTitleSet() 失效重建。
let _noteTitleSet = null;
function getNoteTitleSet() {
  if (!_noteTitleSet) {
    _noteTitleSet = new Set((state.allNotes || []).map((n) => String(n.title || "")));
  }
  return _noteTitleSet;
}
function invalidateNoteTitleSet() { _noteTitleSet = null; }

function renderWikiLinks(value, terms = []) {
  // Parse identities from raw text, then highlight the visible label only.
  // Highlight markup must never become part of a saved or navigated title.
  const text = String(value || "");
  const titles = getNoteTitleSet();
  let cursor = 0, html = "";
  for (const match of text.matchAll(/\[\[([^\]]+)\]\]/g)) {
    html += highlightText(text.slice(cursor, match.index), terms);
    const trimmed = match[1].trim();
    const broken = titles.size > 0 && !titles.has(trimmed);
    const cls = broken ? "wiki-link wiki-link-broken" : "wiki-link";
    const dataAttrs = broken ? ' data-broken="1"' : "";
    const hint = broken ? "参考笔记不存在" : "点击阅读参考笔记";
    html += `<a class="${cls}" href="#" data-wiki="${escapeHtml(trimmed)}" title="${hint}"${dataAttrs}>${highlightText(trimmed, terms)}</a>`;
    cursor = match.index + match[0].length;
  }
  return html + highlightText(text.slice(cursor), terms);
}

function renderInlineNoteContent(text, terms = []) {
  // 正文源格式允许极小的受控 HTML 集合，用于保留编辑器中的行内格式。
  // 先逐段转义普通文本，只有这里白名单内的标签才会恢复为 HTML，避免把笔记内容直接注入页面。
  const source = String(text || "");
  const tagPattern = /<\/(?:strong|em|u|span)>|<(strong|em|u)>|<span style="(color:\s*#[0-9a-f]{6}(?:;\s*background-color:\s*#[0-9a-f]{6})?|background-color:\s*#[0-9a-f]{6}(?:;\s*color:\s*#[0-9a-f]{6})?)">/gi;
  let html = "";
  let cursor = 0;
  let match;
  const renderText = (value) => renderWikiLinks(value, terms);

  while ((match = tagPattern.exec(source))) {
    html += renderText(source.slice(cursor, match.index));
    const token = match[0].toLowerCase();
    if (token.startsWith("</")) {
      html += token;
    } else if (match[1]) {
      html += `<${match[1].toLowerCase()}>`;
    } else {
      const style = match[2]
        .split(";")
        .map((part) => part.trim())
        .filter(Boolean)
        .map((part) => part.replace(/\s*:\s*/, ":"))
        .join(";");
      html += `<span style="${style}">`;
    }
    cursor = tagPattern.lastIndex;
  }
  return html + renderText(source.slice(cursor));
}

function renderCitationNoteSlice(text, start, spans, renderText = renderInlineNoteContent) {
  const chars = Array.from(text);
  let cursor = 0, html = '';
  for (const span of spans) {
    const a = Math.max(0, span.char_start - start), b = Math.min(chars.length, span.char_end_exclusive - start);
    if (a >= b || a < cursor) continue;
    html += renderText(chars.slice(cursor, a).join(''), []);
    html += '<mark>' + renderText(chars.slice(a, b).join(''), []) + '</mark>';
    cursor = b;
  }
  return html + renderText(chars.slice(cursor).join(''), []);
}

function renderNoteContent(content, terms = [], { citationEvidence = "", citationSpans = null } = {}) {
  // 渲染笔记正文：将表格块渲染为 HTML <table>，其余文本走高亮+双链。
  // 支持两种表格格式：
  //   1. Markdown 表格：每行以 | 开头并以 | 结尾
  //   2. Tab 分隔表格：每行含 \t，且至少 2 行有相同列数（兼容旧笔记和 Excel 粘贴）
  const lines = String(content).split("\n");
  const exact = Array.isArray(citationSpans);
  if (exact) citationSpans = citationSpans.filter(span => span.field === 'content');
  const citationRecords = exact ? [] : citationTableRecords(citationEvidence);
  let html = "";
  let tableLines = [];
  let tableType = null; // "markdown" | "tab"

  const flushTable = () => {
    if (tableLines.length === 0) return;
    const markdown = tableType === "markdown";
    const rows = tableLines.map(({line, start}) => {
      const first = markdown ? line.indexOf('|') + 1 : 0;
      const raw = markdown ? line.slice(first,line.lastIndexOf('|')) : line;
      let pos = start + Array.from(line.slice(0, first)).length;
      return raw.split(markdown ? '|' : '\t').map(value => {
        const pad = value.length - value.trimStart().length;
        const cell = {text: value.trim(), start: pos + Array.from(value.slice(0,pad)).length};
        pos += Array.from(value).length + 1;
        return cell;
      });
    }).filter((row,i) => !(markdown && i===1 && row.every(cell => /^:?-{2,}:?$/.test(cell.text))));
    const headers = rows[0].map(cell => cell.text);
    html += '<table class="note-table"><tbody>';
    rows.forEach((row, i) => {
      const tag = i === 0 ? "th" : "td";
      const rowTerms = citationRecords.length
        ? (i === 0 ? [] : citationTableRowTerms(row.map(cell => cell.text), headers, citationRecords))
        : terms;
      const cells = row.map(cell => {
        const text = exact ? renderCitationNoteSlice(cell.text, cell.start, citationSpans, escapeHtml)
          : highlightText(cell.text, rowTerms);
        return `<${tag}>${text}</${tag}>`;
      }).join("");
      html += `<tr>${cells}</tr>`;
    });
    html += "</tbody></table>";
    tableLines = [];
    tableType = null;
  };

  let textBuffer = [], textStart = 0, lineStart = 0;
  const flushText = () => {
    if (textBuffer.length === 0) return;
    const text = textBuffer.join("\n");
    html += `<p>${Array.isArray(citationSpans) ? renderCitationNoteSlice(text, textStart, citationSpans) : renderInlineNoteContent(text, terms)}</p>`;
    textBuffer = [];
  };

  const isMarkdownTableRow = (line) => {
    const t = line.trim();
    return t.startsWith("|") && t.endsWith("|") && t.length >= 3;
  };
  const isTabTableRow = (line) => line.includes("\t") && line.trim().length > 0;

  for (const line of lines) {
    const mdRow = isMarkdownTableRow(line);
    const tabRow = isTabTableRow(line);
    if (mdRow && (!tableType || tableType === "markdown")) {
      flushText();
      tableType = "markdown";
      tableLines.push({line, start: lineStart});
    } else if (tabRow && (!tableType || tableType === "tab")) {
      flushText();
      tableType = "tab";
      tableLines.push({line, start: lineStart});
    } else {
      flushTable();
      if (!textBuffer.length) textStart = lineStart;
      textBuffer.push(line);
    }
    lineStart += Array.from(line).length + 1;
  }
  flushTable();
  flushText();
  return html;
}

function queryString(values) {
  return new URLSearchParams(Object.entries(values).filter(([, value]) => value)).toString();
}

function withCacheBuster(url) {
  const separator = url.includes("?") ? "&" : "?";
  return `${url}${separator}_=${Date.now()}`;
}

function excerpt(text = "", length = 180) {
  const clean = String(text).replace(/\s+/g, " ").trim();
  if (!clean) return "";
  return clean.length > length ? `${clean.slice(0, length)}...` : clean;
}

function active(filter) {
  return JSON.stringify(state.filter) === JSON.stringify(filter) ? "active" : "";
}

function reportSourceKey(kind, id) {
  return `${kind}:${Number(id)}`;
}

function selectedReportSources() {
  return [...state.reportSelection.values()];
}

function isReportSourceSelected(kind, id) {
  return state.reportSelection.has(reportSourceKey(kind, id));
}

function toggleReportSource(kind, id) {
  const key = reportSourceKey(kind, id);
  if (state.reportSelection.has(key)) {
    state.reportSelection.delete(key);
    return;
  }
  if (state.reportSelection.size >= 8) {
    showToast("最多选择 8 项资料", "建议将资料拆分为两个主题后分别生成文稿");
    return;
  }
  state.reportSelection.set(key, { kind, id: Number(id) });
}

function renderReportSelectionBar() {
  const bar = $("#report-selection-bar");
  if (!bar) return;
  const count = state.reportSelection.size;
  bar.classList.toggle("hidden", !state.reportSelectionMode);
  $("#report-selection-count").textContent = `已选 ${count} 项资料`;
  $("#report-next").disabled = count < 1;
}

function renderFolderTree(folders, depth = 0) {
  return folders.map((folder) => {
    const isExpanded = state.expandedFolders.has(folder.id);
    const isActive = state.filter.folder_id === folder.id ? "active" : "";
    const hasChildren = folder.children && folder.children.length > 0;
    return `
      <div class="folder-node" data-folder-id="${folder.id}">
        <div class="folder-row ${isActive}" data-drop-folder-id="${folder.id}" style="padding-left:${12 + depth * 14}px">
          ${hasChildren ? `<button class="folder-toggle" data-toggle-folder="${folder.id}" type="button" aria-expanded="${isExpanded}" aria-label="${isExpanded ? "收起" : "展开"}${escapeHtml(folder.name)}"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="m6 4 4 4-4 4"/></svg></button>` : `<span class="folder-toggle-placeholder"></span>`}
          <button class="folder-name" data-folder-id="${folder.id}" type="button" title="点击筛选，右键菜单">
            <span>${escapeHtml(folder.name)}</span><b>${folder.note_count}</b>
          </button>
        </div>
        ${hasChildren && isExpanded ? `<div class="folder-children">${renderFolderTree(folder.children, depth + 1)}</div>` : ""}
      </div>`;
  }).join("");
}

function renderRecentNav() {
  // 取最近 5 条按 updated_at 倒序，排除子页签（parent_note_id 非空的）
  // 使用 allNotes 而非 notes，避免搜索/筛选影响最近编辑列表
  const recent = [...(state.allNotes.length ? state.allNotes : state.notes)]
    .filter((n) => !n.parent_note_id)
    .sort((a, b) => new Date(b.updated_at || b.created_at) - new Date(a.updated_at || a.created_at))
    .slice(0, 5);
  const nav = $("#recent-nav");
  if (!nav) return;
  if (!recent.length) {
    nav.innerHTML = `<p class="muted" style="padding:6px 8px">还没有笔记</p>`;
    return;
  }
  nav.innerHTML = recent.map((note) => {
    const ts = note.updated_at || note.created_at;
    const rel = relativeTime(ts);
    const title = escapeHtml(note.title || "（无标题）");
    return `<button class="nav-item recent-item" data-recent-id="${note.id}" title="${title}">
      <span class="recent-title">${title}</span>
      <b class="recent-time">${rel}</b>
    </button>`;
  }).join("");
}

function relativeTime(iso) {
  // 简易相对时间："刚刚 / 5分钟前 / 3小时前 / 2天前 / MM-DD"
  if (!iso) return "";
  const t = new Date(iso);
  const diff = (Date.now() - t.getTime()) / 1000;
  if (diff < 60) return "刚刚";
  if (diff < 3600) return `${Math.floor(diff / 60)}分前`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}时前`;
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)}天前`;
  return `${String(t.getMonth() + 1).padStart(2, "0")}-${String(t.getDate()).padStart(2, "0")}`;
}

async function jumpToNote(noteId) {
  if (!await prepareEditorNavigation()) return;
  // 若笔记不在当前筛选结果中，先清空筛选再 refresh，最后滚动定位
  const inView = state.notes.some((n) => n.id === noteId);
  if (!inView) {
    state.filter = {};
    $("#search").value = "";
    await refresh();
  }
  // 等待渲染后定位
  requestAnimationFrame(() => {
    setTimeout(() => scrollToNote(noteId), 80);
  });
}

function renderSidebar() {
  // 最近编辑列表：取最近 5 条按 updated_at 倒序，主笔记优先（排除子页签）
  renderRecentNav();

  // Reuse the button node so its listener and command-palette entry survive rerenders.
  const newFolderButton = $("#new-folder-btn");
  const newFolderSlot = $("#new-folder-inline");
  const folderFocus = newFolderSlot.contains(document.activeElement) ? document.activeElement : null;
  const folderSelection = folderFocus?.tagName === "INPUT"
    ? [folderFocus.selectionStart, folderFocus.selectionEnd] : null;
  $("#category-nav").innerHTML = `
    <div class="all-notes-row">
      <button class="nav-item ${active({})}" data-filter="all">
        <span>全部笔记</span><b>${state.taxonomy.total}</b>
      </button>
    </div>
    ${state.folders.length ? renderFolderTree(state.folders) : `<p class="muted" style="padding:8px">还没有分区，点击全部笔记右侧 + 创建</p>`}`;
  $("#category-nav .all-notes-row").append(newFolderButton);
  $("#category-nav .all-notes-row").after(newFolderSlot);
  if (folderFocus) {
    folderFocus.focus({ preventScroll: true });
    if (folderSelection) folderFocus.setSelectionRange(...folderSelection);
  }

  $("#tag-nav").innerHTML = state.taxonomy.tags.slice(0, 24).map((tag) => `
    <button class="tag-filter ${active({ tag: tag.name })}" data-tag="${escapeHtml(tag.name)}">
      #${escapeHtml(tag.name)} <b>${tag.count}</b>
    </button>`).join("") || `<p class="muted">还没有标签</p>`;

  const favorites = (state.allNotes || []).filter((note) => note.favorite && !note.parent_note_id);
  $("#favorite-count").textContent = String(favorites.length);
  $("#favorite-nav").innerHTML = favorites.length
    ? favorites.map((note) => `<button class="nav-item favorite-item" data-favorite-id="${note.id}" title="${escapeHtml(note.title)}"><span>♥ ${escapeHtml(note.title || "未命名笔记")}</span></button>`).join("")
    : `<p class="muted" style="padding:6px 8px">暂未收藏笔记</p>`;

  $("#clear-filter").classList.toggle("hidden", Object.keys(state.filter).length === 0);
  const embedding = state.embeddingStatus;
  const intelligence = state.intelligenceStatus;
  const indexed = Number(embedding?.indexed || 0);
  const total = Number(embedding?.total || 0);
  const embeddingText = !embedding
    ? "资料检索：正在检查"
    : !embedding.available
      ? "资料检索：暂不可用"
      : total === 0
        ? "资料检索：导入资料后自动建立"
        : indexed >= total
          ? "资料检索：已就绪"
          : `资料检索：正在建立（${indexed}/${total}）`;
  const pending = Number(intelligence?.pending || 0);
  const intelligenceText = intelligence?.available && pending > 0
    ? `自动整理：正在处理 ${pending} 篇`
    : "";
  $("#embedding-status").textContent = [embeddingText, intelligenceText].filter(Boolean).join("\n");
  if (intelligence?.hardware_profile) {
    renderHardwareProfileUi(intelligence.hardware_profile, intelligence.hardware_profile.mode);
  }
  if (intelligence) {
    renderProviderTrustUi(intelligence);
  }

  renderStatsPanel();
  populateFolderSelect();
}

function renderTagGovernance(data) {
  const content = $("#tag-governance-content");
  if (!content) return;
  const core = data.core_tags || [];
  const rare = data.rare_tags || [];
  const suggestions = data.suggestions || [];
  const renderTag = (tag) => `<span class="managed-tag">#${escapeHtml(tag.name)} <b>${tag.count}</b></span>`;
  content.innerHTML = `
    <section class="tag-governance-section">
      <div class="tag-governance-title"><h3>标签词表</h3><span>${data.total || 0} 个标签</span></div>
      <p>使用次数不少于 2 次的标签会进入模型复用词表。</p>
      <div class="managed-tag-list">${core.map(renderTag).join("") || '<span class="muted">还没有形成常用标签</span>'}</div>
    </section>
    <section class="tag-governance-section">
      <div class="tag-governance-title"><h3>合并建议</h3><span>${suggestions.length} 项待确认</span></div>
      ${suggestions.length ? `<div class="tag-merge-list">${suggestions.map((item) => `
        <div class="tag-merge-row">
          <span>#${escapeHtml(item.from)}</span><span class="tag-merge-arrow">→</span><strong>#${escapeHtml(item.to)}</strong>
          <button class="ghost tag-merge-btn" type="button" data-tag-from="${escapeHtml(item.from)}" data-tag-to="${escapeHtml(item.to)}">合并</button>
        </div>`).join("")}</div>` : '<p class="muted">没有需要人工确认的相近标签。</p>'}
    </section>
    <section class="tag-governance-section">
      <div class="tag-governance-title"><h3>低频标签</h3><span>仅使用 1 次</span></div>
      <div class="managed-tag-list">${rare.map(renderTag).join("") || '<span class="muted">没有低频标签</span>'}</div>
    </section>`;
}

async function openTagManager() {
  const dialog = $("#tag-manager-dialog");
  const content = $("#tag-governance-content");
  if (!dialog || !content) return;
  if (!dialog.open) dialog.showModal();
  content.innerHTML = '<p class="muted">正在读取标签词表...</p>';
  try {
    renderTagGovernance(await request("/api/tags/governance"));
  } catch (error) {
    content.innerHTML = `<p class="ocr-error">${escapeHtml(error.message)}</p>`;
  }
}

function renderStatsPanel() {
  const statsEl = $("#stats-panel");
  if (!statsEl) return;
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const weekStart = new Date(todayStart.getTime() - 6 * 24 * 60 * 60 * 1000);
  const fmt = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} 00:00:00`;
  const todaySince = fmt(todayStart);
  const weekSince = fmt(weekStart);
  // The welcome note is visible guidance, not user-created knowledge.
  const userNotes = state.notes.filter((note) => note.source_type !== "welcome");
  const weekCount = userNotes.filter((note) => new Date(note.created_at) >= weekStart).length;
  const todayCount = userNotes.filter((note) => new Date(note.created_at) >= todayStart).length;
  const categoryCount = state.taxonomy.categories.length;
  const tagCount = state.taxonomy.tags.length;
  const todayActive = state.filter.since === todaySince ? " active" : "";
  const weekActive = state.filter.since === weekSince ? " active" : "";
  statsEl.innerHTML = `
    <div class="stat-item clickable${todayActive}" data-since="${todaySince}" title="点击筛选今日笔记">
      <span class="stat-value">${todayCount}</span>
      <span class="stat-label">今日</span>
    </div>
    <div class="stat-item clickable${weekActive}" data-since="${weekSince}" title="点击筛选本周笔记">
      <span class="stat-value">${weekCount}</span>
      <span class="stat-label">本周</span>
    </div>
    <div class="stat-item">
      <span class="stat-value">${categoryCount}</span>
      <span class="stat-label">分类</span>
    </div>
    <div class="stat-item">
      <span class="stat-value">${tagCount}</span>
      <span class="stat-label">标签</span>
    </div>`;
}

function renderAiStatus(note) {
  if (!note.ai_status || note.ai_status === "not_requested") return "";
  if (note.ai_status === "done") {
    const reason = note.ai_reason || "AI已整理";
    return `<span class="ai-chip done" title="${escapeHtml(reason)}">${escapeHtml(reason)}</span>`;
  }
  const labels = {
    pending: "待整理",
    processing: "整理中",
    failed: "整理失败",
    unavailable: "整理未启用",
  };
  return `<span class="ai-chip ${note.ai_status}">${escapeHtml(labels[note.ai_status] || note.ai_status)}</span>`;
}

function renderAiSummary(note) {
  if (note.ai_status !== "done") return "";
  const summary = String(note.ai_reason || "").trim();
  if (!summary || summary === "AI已整理") return "";
  return `<span class="result-note-ai-summary" title="AI 整理说明：${escapeHtml(summary)}">${escapeHtml(summary)}</span>`;
}

function hasNoteTable(value = "") {
  const lines = String(value || "").split(/\r?\n/);
  let mdRows = 0;
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) continue;
    if (/^\|.+\|$/.test(line)) {
      mdRows += 1;
      if (mdRows >= 2) return true;
    } else {
      mdRows = 0;
    }
    if ((raw.match(/\t/g) || []).length >= 2) return true;
  }
  return false;
}

function resultPreviewText(value = "") {
  // The editor preserves a small formatting whitelist. A list card is only an
  // overview, so formatting markup and raw Markdown syntax should not clutter it.
  const cleanedLines = [];
  for (const rawLine of String(value || "").split(/\r?\n/)) {
    let line = rawLine
      .replace(/<\/?(?:strong|em|u|span)(?:\s+[^>]*)?>/gi, "")
      .trim();
    if (!line) continue;
    // Skip Markdown table alignment separator rows such as | --- | :---: |
    if (/^\|?(?:\s*:?-{2,}:?\s*\|)+\s*:?-{2,}:?\s*\|?$/.test(line)) continue;
    // Convert Markdown pipe table rows into compact dot-separated fields
    if (/^\|.+\|$/.test(line)) {
      line = line
        .replace(/^\|\s*/, "")
        .replace(/\s*\|$/, "")
        .split(/\s*\|\s*/)
        .filter(Boolean)
        .join(" · ");
    }
    line = line
      .replace(/^#{1,6}\s+/, "")
      .replace(/^>\s*/, "")
      .replace(/^[-*+]\s+\[[ xX]\]\s+/, "")
      .replace(/\[\[([^\]]+)\]\]/g, "$1")
      .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
      .replace(/(\*\*|__)(.*?)\1/g, "$2")
      .replace(/`([^`]+)`/g, "$1")
      .trim();
    if (line) cleanedLines.push(line);
  }
  return cleanedLines.join(" ").replace(/\s+/g, " ").trim();
}

function renderSearchReason(note) {
  if (note.search_reason !== "semantic" || note.search_score == null) return "";
  return `<span class="score-chip" title="向量相似度，当前低于 0.50 不返回">语义 ${Number(note.search_score).toFixed(2)}</span>`;
}

function answerSourceCartIdentity(source) {
  if (!source) return null;
  if (source.source_type === "document") {
    const docId = Number(source.source_id ?? source.id);
    return Number.isSafeInteger(docId) && docId > 0
      ? { kind: "document", id: docId, title: String(source.title || "导入文档") }
      : null;
  }
  const rootNoteId = Number(source.parent_note_id ?? source.source_id ?? source.id);
  return Number.isSafeInteger(rootNoteId) && rootNoteId > 0
    ? { kind: "note", id: rootNoteId, title: String(source.title || "未命名笔记") }
    : null;
}

function answerSourceLocationHint(source) {
  const tab = String(source?.tab_name || "").trim();
  if (tab) return `页签：${tab}`;
  const rawLoc = String(source?.location || (Array.isArray(source?.evidence_locations) ? source.evidence_locations[0] : "") || "").trim();
  const cleaned = rawLoc
    .replace(/\s*(?:[·•]\s*)?(?:原文)?字符(?:\s*\d|位置).*$/u, "")
    .replace(/\s*[·•]\s*\d+\s*[–—-]\s*\d+.*$/u, "")
    .trim();
  if (cleaned && !/^(?:原文|完整保存正文|保存正文|原文证据组)$/.test(cleaned)) return cleaned;
  return source?.source_type === "document" ? "导入文档" : "本地笔记";
}

function answerSourceLink(source, label, className) {
  // Keep the backend's citation identity and opening target together. Titles
  // and evidence are user content, so every inserted value stays escaped.
  const cartItem = answerSourceCartIdentity(source);
  const cartAttrs = cartItem
    ? ` data-doc-cart-kind="${escapeHtml(cartItem.kind)}" data-doc-cart-id="${cartItem.id}"`
    : "";
  const locationHint = answerSourceLocationHint(source);
  return source.url
    ? `<a class="${className}" href="#" data-doc-url="${escapeHtml(source.url)}" data-doc-title="${escapeHtml(source.title || "")}" data-doc-location="${escapeHtml(locationHint)}"${cartAttrs} data-doc-exact="${Object.hasOwn(source, 'display_evidence')}" data-doc-ranges="${escapeHtml(JSON.stringify(source.display_document_spans ?? []))}"${source.source_type === 'note' && Object.hasOwn(source, 'display_spans') ? ` data-doc-note-ranges="${escapeHtml(JSON.stringify(source.display_spans))}"` : ''} data-doc-evidence="${escapeHtml(source.display_evidence ?? source.evidence ?? "")}">${escapeHtml(label)}</a>`
    : `<span class="${className}">${escapeHtml(label)}</span>`;
}

function documentLinkOptions(link) {
  let spans = [];
  try { const value = JSON.parse(link.dataset.docRanges || '[]'); if (Array.isArray(value)) spans = value; } catch (_) { /* no guessed highlight */ }
  let noteSpans = null;
  if (Object.hasOwn(link.dataset, 'docNoteRanges')) {
    noteSpans = [];
    try { const value = JSON.parse(link.dataset.docNoteRanges); if (Array.isArray(value)) noteSpans = value; } catch (_) { /* stale or invalid references never use a text fallback */ }
  }
  return { exactEvidence: link.dataset.docExact === 'true', documentSpans: spans, noteSpans };
}

function renderSafeAnswerInline(rawText, byIndex = null) {
  const src = String(rawText || "");
  const citeTokens = [];
  const withPlaceholders = byIndex
    ? src.replace(/\[(\d+)\]/g, (match, num) => {
        const source = byIndex.get(num);
        if (!source) return match;
        const idx = citeTokens.push(answerSourceLink(source, match, "answer-citation")) - 1;
        return `\uE000CITE${idx}\uE001`;
      })
    : src;
  let safe = escapeHtml(withPlaceholders);
  const codeTokens = [];
  safe = safe.replace(/`([^`\r\n]{1,120})`/g, (_m, inner) => {
    const idx = codeTokens.push(`<code class="answer-inline-code">${inner}</code>`) - 1;
    return `\uE000CODE${idx}\uE001`;
  });
  // Render paired **bold** emphasis only; never touch single '*' or underscores like Q4_K_M.
  safe = safe.replace(/\*\*([^\r\n*]+(?:\*(?!\*)[^\r\n*]+)*)\*\*/g, (_m, inner) => {
    const trimmed = inner.trim();
    return trimmed ? `<strong>${inner}</strong>` : _m;
  });
  safe = safe.replace(/\uE000CODE(\d+)\uE001/g, (_m, idx) => codeTokens[Number(idx)] ?? "");
  if (citeTokens.length) {
    safe = safe.replace(/\uE000CITE(\d+)\uE001/g, (_m, idx) => citeTokens[Number(idx)] ?? "");
  }
  return safe;
}

function renderAnswerText(answer, sources = [], { sharedSource = false } = {}) {
  const text = String(answer || "");
  if (sharedSource && sources.length === 1) {
    const shared = renderSharedSourceAnswer(text, sources[0]);
    if (shared) return shared;
  }
  const byIndex = new Map();
  for (const source of sources) {
    const index = String(source.index ?? "");
    if (/^[1-9]\d*$/.test(index) && !byIndex.has(index)) byIndex.set(index, source);
  }
  const references = (value) => [...new Set([...value.matchAll(/\[(\d+)\]/g)]
    .map((match) => match[1]).filter((index) => byIndex.has(index)))];
  const inline = (value) => renderSafeAnswerInline(value, byIndex);
  if (references(text).length < 2) return inline(text);

  // Group only adjacent lines with the same explicit references. Never sort
  // statements, restart their numbering, or infer a citation for an uncited line.
  const groups = [];
  for (const line of text.split(/\r?\n/)) {
    const isReferenceList = /^(?:支持资料编号|参考资料编号|引用来源|来源编号)\s*[:：]\s*(?:\[\d+\]\s*[,，、;；]?\s*)+[。.]?\s*$/.test(line.trim());
    const indices = isReferenceList ? [] : references(line);
    const key = indices.join(",");
    const previous = groups[groups.length - 1];
    if (previous && previous.key === key) previous.text += `\n${line}`;
    else groups.push({ key, indices, text: line });
  }
  return `<div class="answer-grouped">${groups.map((group) => {
    if (!group.indices.length) return `<div class="answer-prose">${inline(group.text)}</div>`;
    const labels = group.indices.map((index) => {
      const source = byIndex.get(index);
      return answerSourceLink(source, `[${index}] ${source.title || "未命名资料"}`, "answer-source-label");
    }).join("");
    return `<div class="answer-source-group"><div class="answer-group-sources"><span>本段引用</span>${labels}</div><div class="answer-group-text">${inline(group.text)}</div></div>`;
  }).join("")}</div>`;
}

function renderSharedSourceAnswer(answer, source) {
  const index = String(source.index);
  const paragraphs = answer.split(/\r?\n[ \t]*\r?\n/);
  const cited = paragraph => [...paragraph.matchAll(/\[(\d+)\]/g)].map(match => match[1]);
  if (paragraphs.filter(paragraph => cited(paragraph).includes(index)).length < 2
      || paragraphs.some(paragraph => cited(paragraph).some(value => value !== index))) return '';
  const withoutReference = paragraph => renderSafeAnswerInline(paragraph.replace(/\[(\d+)\]/g, (match, value) => value === index ? '' : match).trim());
  let html = '', list = [];
  const flush = () => {
    if (list.length) html += `<ul class="answer-record-list">${list.map(text => `<li>${text}</li>`).join('')}</ul>`;
    list = [];
  };
  for (const paragraph of paragraphs) {
    if (cited(paragraph).includes(index)) list.push(withoutReference(paragraph));
    else { flush(); html += `<p class="answer-prose">${renderSafeAnswerInline(paragraph)}</p>`; }
  }
  flush();
  return `<div class="answer-shared-source"><div class="answer-group-sources">${answerSourceLink(source, `[${index}] ${source.title || '未命名资料'}`, 'answer-source-label')}</div>${html}</div>`;
}

function answerNoteGroupIdentity(source) {
  const spans = source.display_spans;
  if (source.source_type !== 'note' || !Number.isSafeInteger(source.source_id) || source.source_id <= 0
      || (source.kind && source.kind !== 'content')
      || (source.source_field && source.source_field !== 'content')
      || !Array.isArray(spans) || !spans.length) return null;
  const parent = source.parent_note_id ?? null, tab = source.tab_name ?? '';
  const url = parent === null ? `/api/notes/${source.source_id}` : `/api/notes/${parent}?tab_id=${source.source_id}`;
  const revision = spans[0]?.source_revision;
  if (source.url !== url || !/^[a-f0-9]{64}$/.test(revision || '')
      || (source.source_revision && source.source_revision !== revision)) return null;
  const members = Array.isArray(source.citation_members) ? source.citation_members : [];
  for (const span of spans) {
    if (!span || span.field !== 'content' || span.source_id !== source.source_id
        || (span.parent_note_id ?? null) !== parent || (span.tab_name ?? '') !== tab
        || span.source_revision !== revision || typeof span.quote !== 'string'
        || !Number.isSafeInteger(span.char_start) || !Number.isSafeInteger(span.char_end_exclusive)
        || span.char_start < 0 || span.char_end_exclusive <= span.char_start
        || Array.from(span.quote).length !== span.char_end_exclusive - span.char_start) return null;
    const proven = members.some(member => member.verification === 'exact_saved_original'
      && member.source_type === 'note' && member.source_id === source.source_id
      && (member.parent_note_id ?? null) === parent && (member.tab_name ?? '') === tab
      && Array.isArray(member.spans) && member.spans.some(raw => raw && raw.field === 'content'
        && (raw.source_id === undefined || raw.source_id === source.source_id)
        && (raw.parent_note_id === undefined || (raw.parent_note_id ?? null) === parent)
        && (raw.tab_name === undefined || (raw.tab_name ?? '') === tab)
        && raw.source_revision === revision && typeof raw.quote === 'string'
        && Number.isSafeInteger(raw.char_start) && Number.isSafeInteger(raw.char_end_exclusive)
        && raw.char_start <= span.char_start && raw.char_end_exclusive >= span.char_end_exclusive
        && Array.from(raw.quote).length === raw.char_end_exclusive - raw.char_start
        && Array.from(raw.quote).slice(span.char_start - raw.char_start, span.char_end_exclusive - raw.char_start).join('') === span.quote));
    if (!proven) return null;
  }
  return JSON.stringify(['note', source.source_key || `note:${source.source_id}`, source.source_id, parent, tab, revision, 'content', url]);
}

function deriveAnswerPresentation(answer, sources = [], passages = []) {
  const contextPassages = answerContextPassages(passages);
  const backgroundIndices = new Set(contextPassages.map(passage => String(passage.source_index)));
  const citedIndices = new Set([...String(answer || '').matchAll(/\[(\d+)\]/g)].map(match => match[1]));
  const mainSources = sources.filter(source => !backgroundIndices.has(String(source.index)) || citedIndices.has(String(source.index)));
  const unchanged = { answer, sources: mainSources, contextSources: sources, contextPassages, grouped: false };
  const indices = sources.map(source => String(source.index));
  if (new Set(indices).size !== indices.length || indices.some(index => !/^[1-9]\d*$/.test(index))) return unchanged;
  const groups = [], byIdentity = new Map();
  for (const source of mainSources) {
    const identity = answerNoteGroupIdentity(source);
    if (identity && byIdentity.has(identity)) byIdentity.get(identity).push(source);
    else {
      const group = [source]; groups.push(group);
      if (identity) byIdentity.set(identity, group);
    }
  }
  const uniqueValues = values => [...new Set(values.filter(value => typeof value === 'string' && value))];
  const uniqueRecords = records => [...new Map(records.map(record => [JSON.stringify(record), record])).values()];
  const merged = groups.flatMap(group => {
    if (group.length < 2) return group.map(source => ({ source, originals: [source] }));
    const ranges = [...new Map(group.flatMap(source => source.display_spans)
      .map(span => [JSON.stringify([span.char_start, span.char_end_exclusive, span.quote]), span])).values()]
      .sort((a, b) => a.char_start - b.char_start);
    if (ranges.some((span, index) => index && span.char_start < ranges[index - 1].char_end_exclusive)) {
      return group.map(source => ({ source, originals: [source] }));
    }
    const join = field => uniqueValues(group.map(source => source[field])).join('\n');
    return [{ originals: group, source: { ...group[0], display_grouped: true,
      display_spans: ranges, display_evidence_count: ranges.length,
      display_evidence: uniqueValues(group.map(source => source.display_evidence ?? source.evidence)).join('\n'),
      display_context: uniqueValues(group.map(source => source.display_context ?? source.excerpt)).join('\n'),
      evidence: join('evidence'), excerpt: join('excerpt'),
      raw_evidence: uniqueRecords(group.flatMap(source => source.raw_evidence || [])),
      citation_members: uniqueRecords(group.flatMap(source => source.citation_members || [])),
      evidence_locations: uniqueValues(group.flatMap(source => source.evidence_locations || [])),
      matched_terms: uniqueValues(group.flatMap(source => source.matched_terms || [])),
      display_partial_focus: group.some(source => source.display_partial_focus),
    } }];
  });
  if (!merged.some(group => group.originals.length > 1)) return unchanged;
  const reserved = new Set([...citedIndices].filter(index => !indices.includes(index)));
  const remap = new Map(); let nextIndex = 1;
  const number = group => {
    while (reserved.has(String(nextIndex))) nextIndex += 1;
    const index = nextIndex++;
    for (const original of group.originals) remap.set(String(original.index), index);
    return { ...group.source, index };
  };
  const displayed = merged.map(number);
  const background = sources.filter(source => !mainSources.includes(source)).map(source => number({ source, originals: [source] }));
  return {
    answer: String(answer || '').replace(/\[(\d+)\]/g, (match, index) => remap.has(index) ? `[${remap.get(index)}]` : match),
    sources: displayed, contextSources: [...displayed, ...background], grouped: true,
    contextPassages: contextPassages.map(passage => ({ ...passage, source_index: remap.get(String(passage.source_index)) ?? passage.source_index })),
  };
}

function answerSourceEvidenceCount(source) {
  if (Number.isSafeInteger(source.display_evidence_count)) return source.display_evidence_count;
  const members = Array.isArray(source.citation_members) ? source.citation_members : [];
  const memberCount = new Set(members.map((member) => member.id || JSON.stringify([
    member.source_type, member.source_id, member.kind, member.spans,
  ]))).size;
  const locations = Array.isArray(source.evidence_locations) ? source.evidence_locations : [];
  const declaredCount = Number(source.evidence_count);
  // A table header and its row are spans of one evidence member, not two
  // independent pieces of evidence. Do not count raw_evidence spans here.
  return Math.max(memberCount, new Set(locations.filter(Boolean)).size,
    Number.isSafeInteger(declaredCount) && declaredCount > 0 ? declaredCount : 0,
    source.evidence ? 1 : 0);
}

function answerSourceMeta(source, options = {}) {
  const labels = [];
  const count = answerSourceEvidenceCount(source);
  if (count && options.showCount !== false) labels.push(`含 ${count} 处证据`);
  const members = Array.isArray(source.citation_members) ? source.citation_members : [];
  const tabs = [...new Set([source, ...members].map((member) => {
    const name = String(member.tab_name || "").trim();
    return name || (member.parent_note_id != null ? String(member.title || "").trim() : "");
  }).filter(Boolean))];
  for (const tab of tabs) labels.push(`页签：${tab}`);

  // Character offsets remain on the original payload for locating evidence.
  // Only human-readable page/sheet/location labels belong on the source card.
  const locations = [source.location, ...(Array.isArray(source.evidence_locations) ? source.evidence_locations : [])];
  const friendlyLocations = locations.flatMap((location) => String(location || "").split(/[；;]/))
    .map((location) => location.trim())
    .filter((location) => !/^(?:完整保存正文|保存正文|原文证据组)(?:\s|[·；]|$)/.test(location))
    .map((location) => location.replace(/\s*(?:[·•]\s*)?(?:原文)?字符(?:\s*\d|位置).*$/u, "").trim())
    .map((location) => location.replace(/\s*[·•]\s*\d+\s*[–—-]\s*\d+(?:\s*[,，]\s*\d+\s*[–—-]\s*\d+)*$/u, "").trim())
    .map((location) => location === "正文表格" ? "表格" : location)
    .map((location) => location === "OCR原字段" ? "图片文字" : location)
    .filter((location) => location && location !== "原文" && !/^\d+\s*[–—-]\s*\d+(?:\s*[,，]\s*\d+\s*[–—-]\s*\d+)*$/.test(location));
  for (const location of new Set(friendlyLocations)) {
    if (!tabs.some((tab) => location === tab || location === `页签：${tab}`)) labels.push(location);
  }
  return labels.map((label) => `<span class="source-chunk">${escapeHtml(label)}</span>`).join("");
}

function renderAnswerSource(source) {
  const evidence = String(source.display_evidence ?? source.evidence ?? "");
  const excerpt = String(source.display_context ?? source.excerpt ?? "");
  const normalize = (value) => value.replace(/\s+/g, " ").trim();
  const normalizedExcerpt = normalize(excerpt);
  const hasExtraContext = normalizedExcerpt && (!evidence || !normalize(evidence).includes(normalizedExcerpt));
  const matchedTerms = Array.isArray(source.matched_terms) ? source.matched_terms.filter((term) => typeof term === "string" && term) : [];
  const evidenceTerms = evidence.split(/\r?\n/).map((term) => term.trim()).filter(Boolean);
  const meta = answerSourceMeta(source);
  const cartItem = answerSourceCartIdentity(source);
  const inCart = cartItem ? isInCompilationCart(cartItem.kind, cartItem.id) : false;
  const cartBtn = cartItem
    ? `<button class="source-cart-btn${inCart ? " active" : ""}" type="button" data-cart-toggle="1" data-cart-kind="${escapeHtml(cartItem.kind)}" data-cart-id="${cartItem.id}" data-cart-title="${escapeHtml(cartItem.title)}" title="${inCart ? "从汇编篮移除" : "加入资料汇编暂存篮"}">${inCart ? "✓ 已入汇编篮" : "＋加入汇编篮"}</button>`
    : "";
  return `<div class="answer-source">
    <div class="answer-source-head">
      <b>[${escapeHtml(source.index)}] ${escapeHtml(source.title || "未命名资料")}</b>
      ${cartBtn}
    </div>
    ${meta ? `<div class="source-reference-meta">${meta}</div>` : ""}
    ${source.url ? answerSourceLink(source, "打开参考文档", "source-link") : ""}
    ${evidence ? `<div class="evidence-box"><strong>证据句</strong>${highlightText(evidence, matchedTerms)}</div>` : ""}
    ${source.display_partial_focus ? '<p class="muted">已定位部分原文，其余内容可在完整上下文中核对。</p>' : ''}
    ${hasExtraContext ? `<details class="source-context"><summary>${source.display_evidence_kind === 'context_only' ? '查看引用上下文（未定位到具体句）' : '查看完整上下文'}</summary><div class="source-excerpt">${highlightText(excerpt, evidenceTerms)}</div></details>` : ""}
  </div>`;
}

function groupClarificationSources(sources = []) {
  const groups = new Map();
  for (const source of Array.isArray(sources) ? sources : []) {
    const key = JSON.stringify([source.source_type || "note", source.source_id ?? source.id ?? source.url ?? source.title,
      source.parent_note_id ?? null, source.tab_name || ""]);
    if (!groups.has(key)) groups.set(key, { sources: [], entities: [] });
    const group = groups.get(key);
    group.sources.push(source);
    for (const name of Array.isArray(source.clarification_entities) ? source.clarification_entities : []) {
      if (!group.entities.includes(name)) group.entities.push(name);
    }
  }
  return [...groups.values()];
}

function renderClarificationSources(sources = []) {
  const groups = groupClarificationSources(sources);
  if (!groups.length) return "";
  return `<section class="clarification-sources" aria-label="帮助确认对象的资料">
    <div class="clarification-sources-heading"><strong>帮助确认对象的资料</strong><p>打开资料后，告诉我具体对象。</p></div>
    ${groups.map((group) => {
      const source = group.sources[0];
      const meta = answerSourceMeta({ ...source, evidence_locations: group.sources.flatMap((item) =>
        [item.location, ...(Array.isArray(item.evidence_locations) ? item.evidence_locations : [])]) }, { showCount: false });
      const excerpts = group.sources.filter((item) => item.evidence).map((item) => {
        const names = Array.isArray(item.clarification_entities) ? item.clarification_entities : [];
        return `<div class="source-excerpt clarification-excerpt">${names.length ? `<strong>${escapeHtml(names.join("、"))}</strong>` : ""}<div>${escapeHtml(item.evidence)}</div>${item.url ? answerSourceLink(item, "定位这段原文", "source-link") : ""}</div>`;
      }).join("");
      return `<div class="answer-source clarification-source">
        <b>${escapeHtml(source.title || "未命名资料")}</b>
        ${group.entities.length ? `<div class="clarification-objects">${group.entities.map((name) => `<span>${escapeHtml(name)}</span>`).join("")}</div>` : ""}
        ${meta ? `<div class="source-reference-meta">${meta}</div>` : ""}
        ${source.url ? answerSourceLink(source, "打开资料", "source-link") : ""}
        ${excerpts ? `<details class="source-context"><summary>查看相关原文</summary>${excerpts}</details>` : ""}
      </div>`;
    }).join("")}
  </section>`;
}

function answerContextPassages(passages = []) {
  return (Array.isArray(passages) ? passages : []).filter(passage => passage
    && passage.kind === 'background' && typeof passage.quote === 'string' && passage.quote.trim());
}

function renderAnswerContextPassages(passages = [], sources = []) {
  const items = answerContextPassages(passages);
  if (!items.length) return '';
  const byIndex = new Map((Array.isArray(sources) ? sources : []).map(source => [String(source.index), source]));
  return `<details class="source-context answer-context-passages"><summary>原文背景与限制</summary>
    ${items.map(passage => {
      const source = byIndex.get(String(passage.source_index));
      // Preserve the exact source identity without treating background as
      // support for the main answer or inventing a text-match fallback.
      const reference = source ? { ...source, display_evidence: source.display_evidence ?? '',
        ...(source.source_type === 'note' ? { display_spans: Array.isArray(source.display_spans) ? source.display_spans : [] } : {}) } : null;
      const link = reference ? answerSourceLink(reference, `[${source.index}] ${source.title || '打开原文'}`, 'source-link')
        : '<span class="muted">来源未定位</span>';
      return `<div class="source-excerpt"><blockquote>${escapeHtml(passage.quote)}</blockquote>${link}</div>`;
    }).join('')}
  </details>`;
}

function renderAnswer(payload, question, scope = null) {
  const kind = payload.kind || "qa";
  const data = payload.data || {};
  const presentation = deriveAnswerPresentation(payload.answer, payload.sources || [], payload.context_passages);
  const answerSources = presentation.sources;
  if (kind === "stats" || kind === "taxonomy") {
    $("#result-count").textContent = "即时结果";
  } else {
    const sourceCount = answerSources.length;
    const clarificationCount = groupClarificationSources(payload.clarification_sources || []).length;
    $("#result-count").textContent = !sourceCount && clarificationCount
      ? `待确认对象 · 相关资料 ${clarificationCount} 条`
      : `参考 ${sourceCount} 条`;
  }
  const engineLabel = payload.engine === "llama-index" ? "LlamaIndex 实验解答" : "智能解答";
  const intentLabel = INTENT_LABELS[kind] || "智能问答";
  const timing = payload.timing || {};
  const elapsed = timing.total_seconds != null ? ` · ${Number(timing.total_seconds).toFixed(2)}s` : "";
  const timingTitle = timing.first_token_seconds != null
    ? `首段返回 ${Number(timing.first_answer_event_seconds ?? timing.first_token_seconds).toFixed(2)}s；证据准备 ${Number(timing.retrieval_seconds || 0).toFixed(2)}s；生成与核验 ${Number(timing.generation_seconds || 0).toFixed(2)}s`
    : (timing.retrieval_seconds != null ? `检索 ${Number(timing.retrieval_seconds).toFixed(2)}s` : "");
  const expandedTerms = (payload.expanded_terms || []).filter((t) => t && t !== question);
  const expandedHtml = expandedTerms.length
    ? `<div class="expanded-terms">查询扩展：<span>${expandedTerms.map(escapeHtml).join("</span> <span>")}</span></div>`
    : "";
  const dataHtml = renderIntentData(kind, data);
  $("#answer-panel").innerHTML = `
    <div class="answer-header">
      <div>
        <p class="eyebrow" title="${escapeHtml(timingTitle)}"><span class="intent-badge">${escapeHtml(intentLabel)}</span> ${escapeHtml(engineLabel)}${escapeHtml(elapsed)}</p>
        <h2>${escapeHtml(question)}</h2>
      </div>
      <div class="answer-header-actions"><button id="close-answer" class="ghost" type="button">关闭</button></div>
    </div>
    ${renderAnswerScope(scope || payload.data?.ask_scope)}
    ${expandedHtml}
    ${dataHtml}
    <div class="answer-response">
      <img class="answer-cat-mark" src="/brand/pocket-memory-small-logo.png" alt="智能问答标识">
      <div class="answer-body">${renderAnswerText(presentation.answer || "没有生成回答。", answerSources, { sharedSource: presentation.grouped })}</div>
    </div>
    ${renderAnswerContextPassages(presentation.contextPassages, presentation.contextSources)}
    ${answerSources.length ? `
      <div class="answer-sources">
        ${answerSources.map(renderAnswerSource).join("")}
      </div>` : ""}
    ${renderClarificationSources(payload.clarification_sources || [])}`;
  const closeAnswer = () => {
    state.askHistory = [];
    $("#answer-panel").innerHTML = `<div class="empty-guide"><p class="muted">在搜索框输入问题，点击「智能问答」<br>会基于你的本地笔记生成回答。</p></div>`;
    $("#result-count").textContent = "";
  };
  $("#close-answer").addEventListener("click", closeAnswer);
}

const INTENT_LABELS = {
  time: "时间查询", stats: "统计", taxonomy: "分类体系", metadata: "元数据筛选",
  list: "笔记列表", summary: "摘要", compare: "对比", entity: "实体定位",
  related: "关联推荐", qa: "智能问答",
};

function renderIntentData(kind, data) {
  if (!data || typeof data !== "object") return "";
  if (kind === "stats" || kind === "taxonomy") {
    const cats = data.categories;
    const tags = data.tags;
    let html = "";
    if (Array.isArray(cats) && cats.length) {
      const maxCount = Math.max(...cats.map((c) => c.count || 0), 1);
      html += `<div class="intent-data-card"><h4>分类分布</h4>${cats.slice(0, 8).map((c) => `
        <div class="intent-bar-row">
          <span class="intent-bar-label">${escapeHtml(c.name)}</span>
          <div class="intent-bar-track"><div class="intent-bar-fill" style="width:${Math.round((c.count / maxCount) * 100)}%"></div></div>
          <span class="intent-bar-count">${c.count || 0}</span>
        </div>`).join("")}</div>`;
    }
    if (Array.isArray(tags) && tags.length) {
      html += `<div class="intent-data-card"><h4>标签</h4><div class="intent-tag-cloud">${tags.slice(0, 20).map((t) =>
        `<span class="intent-tag">${escapeHtml(t.name)}<em>${t.count || 0}</em></span>`).join("")}</div></div>`;
    }
    return html ? `<div class="intent-data-wrap">${html}</div>` : "";
  }
  return "";
}

function renderTags(tags = [], terms = [], noteId = null) {
  const visible = tags.slice(0, 2);
  return visible.map((tag, i) => {
    const editable = noteId != null ? `data-action="edit-tag" data-id="${noteId}" data-tag-index="${i}" title="点击编辑标签"` : "";
    const remove = noteId != null
      ? `<button class="tag-remove" data-action="remove-tag" data-id="${noteId}" data-tag="${escapeHtml(tag)}" type="button" title="删除标签" aria-label="删除标签 ${escapeHtml(tag)}">×</button>`
      : "";
    return `<span class="tag-chip editable" ${editable}><span>#${highlightText(tag, terms)}</span>${remove}</span>`;
  }).join("");
}

function renderOcr(note, terms = []) {
  if (!note.attachment_path || note.ocr_status === "not_applicable") return "";
  const labels = {
    pending: "等待 OCR",
    processing: "正在识别图片文字",
    done: "OCR 文字",
    failed: "OCR 识别失败",
    unavailable: "OCR 未启用",
  };
  return `
    <div class="ocr-panel" data-note-id="${note.id}">
      <span class="ocr-status">${escapeHtml(labels[note.ocr_status] || note.ocr_status)}</span>
      <div class="ocr-content" hidden>
        ${note.ocr_text ? `<pre>${highlightText(note.ocr_text, terms)}</pre>` : ""}
        ${note.ocr_error ? `<p class="ocr-error">${escapeHtml(note.ocr_error)}</p>` : ""}
      </div>
    </div>`;
}

function renderRecallCard() {
  // 仅在无搜索、无筛选时显示每日回顾
  const query = $("#search").value.trim();
  if (query || Object.keys(state.filter).length > 0) return "";

  const now = new Date();
  const todayMonthDay = `${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  const thisYear = now.getFullYear();

  const recalls = [];
  for (const note of state.notes) {
    const d = new Date(note.created_at);
    if (isNaN(d)) continue;
    const md = `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    if (md === todayMonthDay && d.getFullYear() < thisYear) {
      const yearsAgo = thisYear - d.getFullYear();
      recalls.push({ note, yearsAgo });
    }
  }
  if (recalls.length === 0) return "";
  recalls.sort((a, b) => b.yearsAgo - a.yearsAgo);
  const top = recalls.slice(0, 3);

  return `
    <section class="recall-card card">
      <div class="recall-header">
        <span class="recall-icon">🗓️</span>
        <h2>那年今日</h2>
      </div>
      <div class="recall-list">
        ${top.map(({ note, yearsAgo }) => `
          <div class="recall-item">
            <span class="recall-years">${yearsAgo}年前</span>
            <div class="recall-content">
              <strong>${escapeHtml(note.title)}</strong>
              <p class="muted">${escapeHtml(excerpt(note.content || note.ocr_text || "", 60))}</p>
            </div>
          </div>
        `).join("")}
      </div>
    </section>`;
}

function renderNoteBody(note, terms = []) {
  const session = state.noteEditorSessions.get(Number(note.id));
  const editing = Boolean(session?.editing);
  const content = editing ? session.draft : note.content;
  return `<div class="note-content${editing ? " editable" : ""}" contenteditable="${editing ? "true" : "false"}" data-note-id="${note.id}" data-field="content" data-placeholder="从这里开始记录…" aria-label="当前页签正文">${content ? renderNoteContent(content, editing ? [] : terms) : (editing ? "" : "<p class='muted note-empty-body'>此页签暂无正文。点击「编辑」开始记录。</p>")}</div>`;
}

function renderNoteHtml(note, terms) {
  state.draftNoteSources.set(Number(note.id), note);
  const preview = note.matched_excerpt || excerpt(note.content || note.ocr_text || (note.attachment_path ? "图片笔记，展开后查看 OCR 文字。" : ""));
  const subcategoryChip = note.subcategory
    ? `<span class="category-chip editable" data-action="edit-category" data-id="${note.id}" data-field="subcategory" title="点击编辑小分类">${highlightText(note.subcategory, terms)}</span>`
    : `<span class="category-chip editable muted-chip" data-action="edit-category" data-id="${note.id}" data-field="subcategory" title="点击添加小分类">+ 小分类</span>`;
  return `
    <article class="note${note.pinned ? " pinned" : ""}" data-note-id="${note.id}">
      <div class="note-header">
        <h3 class="editable-note-title" data-action="edit-title" data-id="${note.id}" title="编辑模式下可修改标题">${note.pinned ? `${tablerIcon("pinned", "pin-title-icon")} ` : ""}${highlightText(note.title, terms)}</h3>
        <div class="note-header-actions">
          <div class="note-mark-actions" role="group" aria-label="标记笔记">
            ${note.source_type === "welcome" ? "" : `<button class="ghost note-action-btn source-cart-btn${isInCompilationCart("note", note.parent_note_id || note.id) ? " active" : ""}" data-cart-toggle="1" data-cart-kind="note" data-cart-id="${note.parent_note_id || note.id}" data-cart-title="${escapeHtml(note.title || "未命名笔记")}" type="button" title="${isInCompilationCart("note", note.parent_note_id || note.id) ? "从汇编篮移除" : "加入资料汇编暂存篮"}">${isInCompilationCart("note", note.parent_note_id || note.id) ? "✓ 汇编篮" : "＋汇编"}</button>`}
            <button class="ghost note-action-btn pin-btn ${note.pinned ? "active" : ""}" data-action="pin" data-id="${note.id}" type="button" title="${note.pinned ? "取消置顶" : "置顶"}" aria-label="${note.pinned ? "取消置顶" : "置顶"}" aria-pressed="${Boolean(note.pinned)}">${tablerIcon("pinned", "editor-control-icon")}</button>
            <button class="ghost note-action-btn favorite-btn ${note.favorite ? "active" : ""}" data-action="favorite" data-id="${note.id}" type="button" title="${note.favorite ? "取消收藏" : "收藏"}" aria-label="${note.favorite ? "取消收藏" : "收藏"}" aria-pressed="${Boolean(note.favorite)}">${tablerIcon("heart", "editor-control-icon")}</button>
          </div>
          <details class="note-more-menu">
            <summary class="editor-more-trigger" title="更多操作" aria-label="更多操作">${tablerIcon("more", "editor-control-icon")}</summary>
            <div class="note-more-items" role="group" aria-label="更多笔记操作">
              <button class="ghost" data-action="intelligence" data-current-tab-action data-id="${note.id}" type="button">${tablerIcon("sparkles", "editor-control-icon")}<span>重新整理</span></button>
              <button class="ghost" data-action="versions" data-current-tab-action data-id="${note.id}" type="button">${tablerIcon("history", "editor-control-icon")}<span>历史版本</span></button>
              ${note.attachment_path && note.ocr_status !== "not_applicable" ? `<button class="ghost" data-action="ocr" data-id="${note.id}" type="button">${tablerIcon("refresh", "editor-control-icon")}<span>重新识别图片</span></button>` : ""}
              <button class="ghost" data-action="scroll-editor-top" type="button">${tablerIcon("arrow-up", "editor-control-icon")}<span>返回顶部</span></button>
              <div class="note-menu-divider" role="separator"></div>
              <button class="ghost danger" data-action="delete" data-id="${note.id}" type="button">${tablerIcon("trash", "editor-control-icon")}<span>删除笔记</span></button>
            </div>
          </details>
        </div>
      </div>
      <div class="note-meta">
        <span class="category-chip editable" data-action="edit-category" data-id="${note.id}" data-field="category" title="点击编辑大分类">${highlightText(note.source_type === "welcome" ? "欢迎笔记" : note.category, terms)}</span>
        ${subcategoryChip}
        ${renderTags(note.tags || [], terms, note.id)}
        ${note.backlink_count ? `<span class="backlink-chip" title="${note.backlink_count} 篇笔记引用了此笔记">↩ ${note.backlink_count}</span>` : ""}
        ${renderSearchReason(note)}
        ${renderAiStatus(note)}
        ${note.source_url ? `<a class="source-link" href="javascript:void(0)" data-doc-url="${escapeHtml(note.source_url)}" data-doc-title="${escapeHtml(note.title)}">${escapeHtml(note.source_location || "参考文档")}</a>` : ""}
      </div>
      ${note.attachment_path ? `<img class="note-image" src="/data/${escapeHtml(note.attachment_path)}" alt="笔记图片">` : ""}
      <div class="note-tabs-bar" data-note-id="${note.id}" data-active-tab="${note.id}"></div>
      ${preview ? `<div class="note-excerpt">${renderWikiLinks(preview, terms)}</div>` : ""}
      <details class="note-detail">
        <summary>展开全文与操作</summary>
        <div class="editor-detail-body"><div class="editor-detail-inner">
          <div class="note-tab-content" data-note-id="${note.id}">
            ${renderNoteBody(note, terms)}
          </div>
          ${renderOcr(note, terms)}
          <div class="note-footer-actions">
            ${note.attachment_path && note.ocr_status !== "not_applicable" ? `<button class="ghost" data-action="toggle-ocr" data-id="${note.id}" type="button">展开OCR内容</button>` : ""}
          </div>
        </div></div>
      </details>
    </article>`;
}

function renderReferenceNoteHtml(note, terms = [], { citationEvidence = "", citationSpans = null, sourcePreview = false } = {}) {
  const tags = (note.tags || []).slice(0, 2).map((tag) => (
    `<span class="tag-chip"><span>#${highlightText(tag, terms)}</span></span>`
  )).join("");
  return `
    <article class="note reference-note" aria-label="参考笔记只读预览">
      <div class="note-meta reference-note-meta">
        <span class="category-chip">${highlightText(note.source_type === "welcome" ? "欢迎笔记" : (note.category || "未分类"), terms)}</span>
        ${note.subcategory ? `<span class="category-chip">${highlightText(note.subcategory, terms)}</span>` : ""}
        ${tags}
      </div>
      ${note.attachment_path ? `<img class="note-image" src="/data/${escapeHtml(note.attachment_path)}" alt="笔记图片">` : ""}
      <div class="note-tabs-bar" data-note-id="${note.id}" data-active-tab="${note.id}"></div>
      <div class="note-tab-content" data-note-id="${note.id}">
        ${renderReferenceBody(note, terms, citationEvidence, citationSpans, sourcePreview)}
      </div>
    </article>`;
}

function renderReferenceBody(note, terms, citationEvidence, citationSpans, sourcePreview, suppressUnlocatedNotice = false) {
  if (sourcePreview && !Array.isArray(citationSpans)) citationSpans = [];
  const exact = Array.isArray(citationSpans);
  const content = note.content
    ? renderNoteContent(note.content, exact ? [] : terms, { citationEvidence, citationSpans })
    : "<p class='muted'>此页签暂无正文。</p>";
  const ocrSpans = exact ? citationSpans.filter(s => s.field === 'ocr_text') : [];
  let ocr = '';
  if (note.ocr_text && (ocrSpans.length || (note.attachment_path && note.ocr_status !== 'not_applicable'))) {
    const text = exact ? renderCitationNoteSlice(note.ocr_text, 0, ocrSpans, escapeHtml) : highlightText(note.ocr_text, terms);
    ocr = `<section class="reference-ocr"><strong>图片识别文字</strong><pre>${text}</pre></section>`;
  }
  const notice = exact && !suppressUnlocatedNotice && !content.includes('<mark>') && !ocr.includes('<mark>')
    ? '<p class="muted" role="status">未定位：未能确认这处原文的位置，请在来源中核对。</p>' : '';
  return `${notice}<div class="note-content reference-note-content">${content}</div>${ocr}`;
}

function canManuallyReorderNotes() {
  return !state.reportSelectionMode
    && state.resultScope === "note"
    && !$("#search").value.trim();
}

function renderResultNote(note, terms, index) {
  const previewSource = note.matched_excerpt || note.content || note.ocr_text || (note.attachment_path ? "图片笔记，展开后查看 OCR 文字。" : "");
  const preview = excerpt(resultPreviewText(previewSource), 108);
  const isActive = Number(note.id) === Number(state.selectedNoteId);
  const matches = note.search_matches || [];
  const primaryMatch = matches[0] || note;
  const categoryLocation = note.source_type === "welcome" ? "欢迎笔记" : ([note.category, note.subcategory].filter(Boolean).join(" / ") || "未归类");
  const matchLocation = matches.length > 1
    ? `${matches.length} 个命中片段${primaryMatch.source_location ? ` · ${primaryMatch.source_location}` : ""}`
    : categoryLocation;
  const tabMatch = String(primaryMatch.source_url || "").match(/[?&]tab_id=(\d+)/);
  const resultTabId = tabMatch ? Number(tabMatch[1]) : null;
  const isWelcome = note.source_type === "welcome";
  const structChip = !isWelcome && hasNoteTable(note.content) ? '<span class="result-struct-chip">含表格</span>' : "";
  const metaDetails = `<span class="result-note-location" title="${escapeHtml(matchLocation)}">${escapeHtml(matchLocation)}</span>${structChip}${renderAiSummary(note)}`;
  const metaDate = note.updated_at ? `<time class="result-note-date" datetime="${escapeHtml(note.updated_at.slice(0, 10))}">${escapeHtml(note.updated_at.slice(0, 10))}</time>` : "";
  const selectable = state.reportSelectionMode && !isWelcome;
  const selectedForReport = selectable && isReportSourceSelected("note", note.id);
  const inCart = !isWelcome && isInCompilationCart("note", note.id);
  // 搜索命中、欢迎笔记和报告选择模式不支持拖拽；在分区视图中仍可拖到左侧其他分区。
  const draggable = canManuallyReorderNotes() && !isWelcome;
  const dragAttributes = draggable ? ` data-drag-note-id="${note.id}" draggable="true"` : "";
  return `
    <article class="result-note${isWelcome ? " welcome-result-card" : ""}${isActive ? " active" : ""}${selectedForReport ? " report-source-selected" : ""}" data-note-id="${note.id}"${dragAttributes}>
      ${selectable ? `<button class="report-source-toggle ${selectedForReport ? "selected" : ""}" data-report-source-kind="note" data-report-source-id="${note.id}" type="button" aria-label="${selectedForReport ? "取消选择" : "选择资料"}" title="${selectedForReport ? "取消选择" : "选择为汇编资料"}">${selectedForReport ? "✓" : ""}</button>` : ""}
      <button class="result-note-open" draggable="${draggable}" data-action="select-note" data-id="${note.id}" data-result-tab-id="${resultTabId || ""}" type="button">
        ${isWelcome ? "" : `<span class="result-index">${index + 1}</span>`}
        <span class="result-note-main">
          <span class="result-note-title">${highlightText(note.title || "未命名笔记", terms)}</span>
          <span class="result-note-excerpt">${highlightText(preview, terms)}</span>
        </span>
        ${note.attachment_path ? '<span class="result-type">图文</span>' : ""}
        <span class="result-note-meta"><span class="result-note-meta-details">${metaDetails}</span>${metaDate}</span>
      </button>
      <div class="result-note-actions" aria-label="笔记操作">
        ${isWelcome ? "" : `<button class="result-card-action cart-action-btn${inCart ? " active" : ""}" data-cart-toggle="1" data-cart-kind="note" data-cart-id="${note.id}" data-cart-title="${escapeHtml(note.title || "未命名笔记")}" type="button" title="${inCart ? "从汇编篮移除" : "加入资料汇编篮"}" aria-label="${inCart ? "从汇编篮移除" : "加入资料汇编篮"}">${inCart ? "✓" : "＋"}</button>`}
        <button class="result-card-action danger delete-note-btn" data-action="delete" data-id="${note.id}" type="button" title="删除笔记" aria-label="删除笔记">${tablerIcon("trash", "trash-icon")}</button>
        <button class="result-card-action pin-btn ${note.pinned ? "active" : ""}" data-action="pin" data-id="${note.id}" type="button" title="${note.pinned ? "取消置顶" : "置顶"}" aria-label="${note.pinned ? "取消置顶" : "置顶"}">${tablerIcon("pinned", "pin-icon")}</button>
        <button class="result-card-action favorite-btn ${note.favorite ? "active" : ""}" data-action="favorite" data-id="${note.id}" type="button" title="${note.favorite ? "取消收藏" : "收藏"}" aria-label="${note.favorite ? "取消收藏" : "收藏"}">${note.favorite ? "♥" : "♡"}</button>
      </div>
    </article>`;
}

function renderResultDocument(document, index) {
  const status = documentStatusLabel(document.status);
  const matches = document.search_matches || [];
  const primaryMatch = matches[0] || null;
  const location = primaryMatch
    ? `${matches.length} 个相关切片${primaryMatch.source_location ? ` · ${primaryMatch.source_location}` : ""}`
    : `${document.file_type.toUpperCase()} · ${document.chunk_count || 0} 个切片`;
  const preview = primaryMatch
    ? resultPreviewText(primaryMatch.matched_excerpt) || "已命中相关内容，打开后可查看定位切片。"
    : document.status === "ready" ? "已建立本地切片索引，可用于智能问答与引用定位。" : status;
  const selectable = state.reportSelectionMode && document.status === "ready";
  const selectedForReport = selectable && isReportSourceSelected("document", document.id);
  const inCart = document.status === "ready" && isInCompilationCart("document", document.id);
  return `
    <article class="result-note document-result-card${selectedForReport ? " report-source-selected" : ""}" data-document-id="${document.id}">
      ${selectable ? `<button class="report-source-toggle ${selectedForReport ? "selected" : ""}" data-report-source-kind="document" data-report-source-id="${document.id}" type="button" aria-label="${selectedForReport ? "取消选择" : "选择资料"}" title="${selectedForReport ? "取消选择" : "选择为汇编资料"}">${selectedForReport ? "✓" : ""}</button>` : ""}
      <button class="result-note-open" data-document-card-action="preview" data-document-id="${document.id}" data-document-chunk-id="${primaryMatch?.chunk_id || ""}" data-document-evidence="${escapeHtml(primaryMatch?.matched_excerpt || "")}" data-document-search-query="${escapeHtml($("#search")?.value || "")}" type="button">
        <span class="result-index">${index + 1}</span>
        <span class="result-note-main">
          <span class="result-note-title">${escapeHtml(document.original_name)}</span>
          <span class="result-note-excerpt">${highlightText(preview, searchHighlightTerms())}</span>
        </span>
        <span class="result-type">文档</span>
        <span class="result-note-meta"><span class="result-note-meta-details"><span class="result-note-location" title="${escapeHtml(location)}">${escapeHtml(location)}</span></span>${document.updated_at ? `<time class="result-note-date" datetime="${escapeHtml(document.updated_at.slice(0, 10))}">${escapeHtml(document.updated_at.slice(0, 10))}</time>` : ""}</span>
      </button>
      <div class="result-note-actions" aria-label="文档操作">
        ${document.status === "ready" ? `<button class="result-card-action cart-action-btn${inCart ? " active" : ""}" data-cart-toggle="1" data-cart-kind="document" data-cart-id="${document.id}" data-cart-title="${escapeHtml(document.original_name || "导入文档")}" type="button" title="${inCart ? "从汇编篮移除" : "加入资料汇编篮"}" aria-label="${inCart ? "从汇编篮移除" : "加入资料汇编篮"}">${inCart ? "✓" : "＋"}</button>` : ""}
        <button class="result-card-action danger delete-note-btn" data-document-card-action="delete" data-document-id="${document.id}" type="button" title="删除文档" aria-label="删除文档">${tablerIcon("trash", "trash-icon")}</button>
      </div>
    </article>`;
}

function noteResultType(note) {
  if (note.attachment_path) return "image";
  return "note";
}

function visibleResultNotes() {
  if (state.resultScope !== "note") return [];
  // The API already returns the saved pinned/manual order (or search relevance).
  if (state.resultSortDirection === "manual") return [...state.notes];
  const direction = state.resultSortDirection === "asc" ? 1 : -1;
  return [...state.notes].sort((left, right) => {
    const pinned = Number(right.pinned || 0) - Number(left.pinned || 0);
    if (pinned) return pinned;
    const leftTime = new Date(left.updated_at || left.created_at || 0).getTime();
    const rightTime = new Date(right.updated_at || right.created_at || 0).getTime();
    return direction * (leftTime - rightTime);
  });
}

function groupDocumentSearchResults(results, documents) {
  const knownDocuments = new Map((documents || []).map((document) => [Number(document.id), document]));
  const groups = new Map();
  for (const result of results) {
    const documentId = Number(result.document_id || result.id);
    if (!documentId) continue;
    const known = knownDocuments.get(documentId) || {};
    const group = groups.get(documentId) || {
      ...known,
      id: documentId,
      original_name: result.original_name || known.original_name || result.title || "导入文档",
      file_type: known.file_type || "document",
      status: known.status || "ready",
      chunk_count: known.chunk_count || 0,
      updated_at: known.updated_at || "",
      search_matches: [],
    };
    if (!group.search_matches.some((match) => Number(match.chunk_id) === Number(result.chunk_id))) {
      group.search_matches.push(result);
    }
    groups.set(documentId, group);
  }
  return [...groups.values()].sort((left, right) => {
    const leftScore = left.search_matches[0]?.search_score || 0;
    const rightScore = right.search_matches[0]?.search_score || 0;
    return rightScore - leftScore;
  });
}

function groupNoteSearchResults(results) {
  const groups = new Map();
  for (const result of results || []) {
    const noteId = Number(result.id);
    if (!noteId) continue;
    const group = groups.get(noteId);
    if (!group) {
      groups.set(noteId, { ...result, search_matches: [result] });
      continue;
    }
    group.search_matches.push(result);
    if (Number(result.search_score || 0) > Number(group.search_score || 0)) {
      Object.assign(group, result, { search_matches: group.search_matches });
    }
  }
  return [...groups.values()].sort((left, right) => (
    Number(right.search_score || 0) - Number(left.search_score || 0)
  ));
}

function renderEditorDock(terms = []) {
  const dock = $("#editor-dock-content");
  if (!dock) return;
  const previous = currentNoteEditor();
  const previousSession = captureEditorDraft(previous);
  const protectedNavigation = previousSession?.status === "error" && !previousSession.conflict && !previousSession.composing
    && !state.pendingContentSaves.has(Number(previous?.dataset.noteId)) && previousSession.navigationDraft === previousSession.draft;
  if (previousSession && !protectedNavigation && (previousSession.draft !== previousSession.saved || previousSession.composing || previousSession.writeUncertain || ["saving", "error"].includes(previousSession.status))) {
    // Background refresh/filter results cannot replace an unprotected draft.
    state.selectedNoteId = Number(previous.closest(".note")?.dataset.noteId);
    paintEditorState(previous);
    return;
  }
  if (state.newNoteDraft) {
    if (state.newNoteSaving && $("#new-note-content")) return;
    syncNewNoteDraftFromDom();
    renderNewNoteDraft(dock);
    return;
  }
  const selected = state.notes.find((note) => Number(note.id) === Number(state.selectedNoteId))
    || state.allNotes.find((note) => Number(note.id) === Number(state.selectedNoteId))
    || state.notes[0];
  if (!selected) {
    dock.innerHTML = `<div class="editor-empty"><strong>选择一条笔记开始阅读</strong><span>需要修改时，点击笔记上方的「编辑」。</span></div>`;
    return;
  }
  state.selectedNoteId = selected.id;
  dock.innerHTML = renderNoteHtml(selected, terms);
  const noteEl = dock.querySelector(".note");
  noteEl?.querySelector("details.note-detail")?.setAttribute("open", "");
  const tabsBar = noteEl?.querySelector(".note-tabs-bar");
  if (noteEl && tabsBar) {
    const noteHeader = noteEl.querySelector(":scope > .note-header");
    const noteMeta = noteEl.querySelector(":scope > .note-meta");
    const chrome = document.createElement("div");
    chrome.className = "editor-chrome";
    chrome.innerHTML = `
      <div class="editor-metadata-row"></div>
      <div class="editor-tabs-row"><div class="editor-tabs-slot"></div></div>
      <div class="note-edit-actions"><span class="note-save-status" role="status" aria-live="polite">已保存</span><button class="ghost editor-text-action" data-action="retry-note-save" type="button" hidden>${tablerIcon("refresh", "editor-control-icon")}<span>重试</span></button><button class="ghost editor-text-action note-edit-toggle" data-action="toggle-note-edit" type="button">${tablerIcon("edit", "editor-control-icon")}<span>编辑</span></button></div>
      ${renderEditorToolbar({ hidden: true })}`;
    noteEl.prepend(chrome);
    if (noteHeader) chrome.prepend(noteHeader);
    if (noteMeta) chrome.querySelector(".editor-metadata-row").prepend(noteMeta);
    chrome.querySelector(".editor-tabs-slot").append(tabsBar);
  }
  const content = noteEl?.querySelector(".note-content[data-note-id]");
  if (content) {
    const session = state.noteEditorSessions.get(Number(content.dataset.noteId));
    if (session && !session.editing && session.status === "saved") state.noteEditorSessions.delete(Number(content.dataset.noteId));
    paintEditorState(content);
  }
  if (tabsBar) {
    const activeTab = state.editorActiveTabs.get(Number(selected.id));
    if (activeTab && activeTab !== Number(selected.id)) switchTab(Number(selected.id), activeTab, { tabsBar, updateAskScope: false });
    else loadTabsBar(Number(tabsBar.dataset.noteId), tabsBar);
  }
}

function folderOptionsHtml(selectedFolderId = null) {
  const folders = [];
  const collect = (items, depth = 0) => {
    for (const folder of items || []) {
      folders.push({ id: folder.id, name: `${"  ".repeat(depth)}${folder.name}` });
      collect(folder.children, depth + 1);
    }
  };
  collect(state.folders);
  const selected = Number(selectedFolderId);
  return `<option value="">未归类</option>${folders.map((folder) => (
    `<option value="${folder.id}" ${Number(folder.id) === selected ? "selected" : ""}>${escapeHtml(folder.name)}</option>`
  )).join("")}`;
}

function renderEditorToolbar({ hidden = false } = {}) {
  return `
    <div class="editor-toolbar" role="toolbar" aria-label="编辑工具栏"${hidden ? " hidden" : ""}>
      <select class="editor-format-select" aria-label="段落样式" data-editor-command="formatBlock">
        <option value="p">正文</option>
        <option value="h2">标题</option>
        <option value="h3">小标题</option>
      </select>
      <button class="editor-tool" type="button" data-editor-command="bold" title="加粗" aria-label="加粗">${tablerIcon("bold", "editor-control-icon")}</button>
      <button class="editor-tool" type="button" data-editor-command="italic" title="斜体" aria-label="斜体">${tablerIcon("italic", "editor-control-icon")}</button>
      <button class="editor-tool" type="button" data-editor-command="underline" title="下划线" aria-label="下划线">${tablerIcon("underline", "editor-control-icon")}</button>
      <button class="editor-color-swatch" type="button" data-editor-color="foreColor" data-color-value="#1f2f2d" style="--editor-picked-color:#1f2f2d" title="文字颜色" aria-label="文字颜色" aria-haspopup="dialog" aria-expanded="false">
        <span aria-hidden="true">A</span>
      </button>
      <button class="editor-color-swatch editor-highlight-swatch" type="button" data-editor-color="hiliteColor" data-color-value="#fff3a6" style="--editor-picked-color:#fff3a6" title="文字背景颜色" aria-label="文字背景颜色" aria-haspopup="dialog" aria-expanded="false">
        <span aria-hidden="true"></span>
      </button>
      <span class="editor-tool-divider" aria-hidden="true"></span>
      <button class="editor-tool" type="button" data-editor-command="insertUnorderedList" title="无序列表" aria-label="无序列表">${tablerIcon("list", "editor-control-icon")}</button>
      <button class="editor-tool" type="button" data-editor-command="insertOrderedList" title="有序列表" aria-label="有序列表">${tablerIcon("list-numbers", "editor-control-icon")}</button>
      <button class="editor-tool" type="button" data-editor-command="formatBlock" data-editor-value="blockquote" title="引用" aria-label="引用">${tablerIcon("quote", "editor-control-icon")}</button>
    </div>`;
}

function syncNewNoteDraftFromDom() {
  if (!state.newNoteDraft) return;
  const title = $("#new-note-title");
  const content = $("#new-note-content");
  const folder = $("#new-note-folder");
  if (title) state.newNoteDraft.title = title.value;
  if (content) state.newNoteDraft.content = editableContentToMarkdown(content);
  if (folder) state.newNoteDraft.folder_id = folder.value ? Number(folder.value) : null;
  capturePersistentNew();
}

function renderNewNoteDraft(dock) {
  const draft = state.newNoteDraft || {};
  dock.innerHTML = `
    <section class="new-note-editor" aria-label="新建笔记编辑器">
      <div class="new-note-chrome">
        <header class="new-note-header">
          <div>
            <p class="eyebrow">新建笔记</p>
            <input id="new-note-title" class="new-note-title" value="${escapeHtml(draft.title || "")}" placeholder="给这条笔记起个标题" aria-label="笔记标题">
          </div>
          <div class="new-note-actions">
            <span class="note-save-status" data-state="${draft.saveError ? "error" : "dirty"}" role="status" aria-live="polite">${draft.saveError ? "保存失败，草稿已保留" : "未保存"}</span>
            <button class="ghost editor-text-action" data-action="cancel-new-note" type="button">${tablerIcon("x", "editor-control-icon")}<span>取消</span></button>
            <button class="editor-text-action" data-action="save-new-note" type="button">${tablerIcon("save", "editor-control-icon")}<span>保存笔记</span></button>
          </div>
        </header>
        <div class="new-note-metadata">
          <label>存入分区<select id="new-note-folder" aria-label="选择笔记分区">${folderOptionsHtml(draft.folder_id)}</select></label>
          <span class="new-note-hint">保存后可添加标签、页签和图片。</span>
        </div>
        <div class="new-note-tabs" aria-label="新笔记页签"><span class="tab-chip active"><span>页签 1</span></span></div>
        ${renderEditorToolbar()}
      </div>
      <div id="new-note-content" class="note-content editable new-note-content" contenteditable="true" data-draft="1" data-placeholder="从这里开始记录..." title="点击开始编辑">${draft.content ? renderNoteContent(draft.content, []) : ""}</div>
      ${state.imageDataUrl ? `<div class="new-note-attachment"><img src="${escapeHtml(state.imageDataUrl)}" alt="待保存的图片附件"><button class="ghost" data-action="remove-new-note-attachment" type="button">移除图片</button></div>` : ""}
    </section>`;
  paintDraftProtection();
  requestAnimationFrame(() => $("#new-note-content")?.focus());
}

function renderTimeline() {
  // 如果用户正在编辑正文（contenteditable 获焦），跳过本次渲染避免打断编辑
  if (document.activeElement?.closest(".note-content.editable")?.getAttribute("contenteditable") === "true") return;
  const terms = $("#search-mode").value === "semantic"
    ? [...new Set(state.notes.flatMap((note) => note.matched_terms || []))]
    : searchHighlightTerms();

  const hasActiveSearch = Boolean($("#search").value.trim()) || Object.keys(state.filter).length > 0;
  // 导入文档只在“文档”页签中显示：它们是可追溯的知识库原件，而不是可编辑笔记。
  const documents = hasActiveSearch ? state.searchDocuments : state.documents;
  const counts = { note: state.notes.length, document: documents.length };
  $("#result-count").textContent = `${counts.note} 条`;
  Object.entries(counts).forEach(([scope, count]) => {
    const el = $(`#${scope}-result-count`);
    if (el) el.textContent = count;
  });
  const notes = visibleResultNotes();
  const visibleDocuments = state.resultScope === "document" ? documents : [];
  const totalResults = notes.length + visibleDocuments.length;
  $("#result-summary").textContent = totalResults ? `找到 ${totalResults} 条相关结果` : "没有找到相关内容";
  const emptyState = !totalResults
    ? (() => {
        const q = $("#search").value.trim();
        return q
          ? `<p class="muted empty-state">没有找到匹配「${escapeHtml(q)}」的笔记。试试点击「智能问答」直接提问。</p>`
          : state.resultScope === "document"
            ? `<p class="muted empty-state">还没有导入文档。</p>`
            : `<p class="muted empty-state">还没有笔记，按 Ctrl+N 或点击左栏 + 开始记录第一条。</p>`;
      })()
    : "";
  if (notes.length && !notes.some((note) => Number(note.id) === Number(state.selectedNoteId))) {
    state.selectedNoteId = notes[0]?.id || null;
  }
  let userNoteIndex = 0;
  const notesHtml = notes.map((note) => {
    const index = note.source_type === "welcome" ? null : userNoteIndex++;
    return renderResultNote(note, terms, index);
  }).join("");
  const showIndexBadges = Boolean($("#search").value.trim());
  $("#timeline").classList.toggle("browse-clean-list", !showIndexBadges);
  $("#timeline").innerHTML = notesHtml
    + visibleDocuments.map((document, index) => renderResultDocument(document, userNoteIndex + index)).join("") + emptyState;
  renderReportSelectionBar();
  highlightSearchMatch();
  renderEditorDock(terms);
  syncCompilationCartDom();
}

let _lastSearchQuery = "";
function highlightSearchMatch() {
  const query = $("#search").value.trim();
  if (!query) { _lastSearchQuery = ""; return; }
  // 找到第一个包含高亮标记的笔记
  const firstMatch = document.querySelector("#timeline mark");
  if (!firstMatch) return;
  const noteEl = firstMatch.closest(".result-note");
  if (!noteEl) return;
  // 仅在新搜索时滚动，避免每次轮询都跳
  if (_lastSearchQuery !== query) {
    _lastSearchQuery = query;
    setTimeout(() => {
      noteEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 100);
  }
}

async function refresh() {
  const revision = ++state.refreshRevision;
  const query = $("#search").value.trim();
  const mode = $("#search-mode").value;
  const parameters = queryString({ q: query, mode, ...state.filter });
  // Check both the request generation and current controls: typing can change
  // the query before the debounce starts its next request.
  const isCurrent = () => revision === state.refreshRevision
    && parameters === queryString({ q: $("#search").value.trim(), mode: $("#search-mode").value, ...state.filter });
  const filteredView = Boolean(query || Object.keys(state.filter).length);
  const notesUrl = withCacheBuster(query ? `/api/search?${parameters}` : `/api/notes${parameters ? `?${parameters}` : ""}`);
  let searchResults = [];
  let notes, allNotes;
  try {
    if (filteredView) {
      const [filtered, all] = await Promise.all([
        request(notesUrl), request(withCacheBuster("/api/notes")),
      ]);
      searchResults = filtered;
      notes = groupNoteSearchResults(filtered.filter((item) => item.source_type !== "document"));
      allNotes = all;
    } else {
      notes = await request(notesUrl);
      allNotes = notes;
    }
  } catch (error) {
    if (!isCurrent()) return false;
    throw error;
  }
  if (!isCurrent()) return false;
  let documents = state.documents, documentStatus = state.documentStatus;
  try {
    [documents, documentStatus] = await Promise.all([request("/api/documents"), request("/api/documents/status")]);
  } catch (error) {
    if (isCurrent()) console.warn("文档库状态刷新失败", error);
  }
  if (!isCurrent()) return false;
  Object.assign(state, {
    notes, allNotes, documents, documentStatus,
    searchDocuments: filteredView ? groupDocumentSearchResults(
      searchResults.filter((item) => item.source_type === "document"), documents,
    ) : [],
  });
  invalidateNoteTitleSet();
  renderTimeline();
  if (window.PocketStartup) window.PocketStartup.step('notes', true);
  else window.__PM_DESKTOP_READY__ = true;
  const sidebarKeys = ["taxonomy", "folders", "embeddingStatus", "intelligenceStatus"];
  const sidebarResults = await Promise.allSettled([
    request("/api/taxonomy"), request("/api/folders"),
    request("/api/embedding/status"), request("/api/intelligence/status"),
  ]);
  if (!isCurrent()) return false;
  sidebarResults.forEach((result, index) => {
    if (result.status === "fulfilled") state[sidebarKeys[index]] = result.value;
    else console.warn("侧栏状态刷新失败", sidebarKeys[index], result.reason);
  });
  renderSidebar();
  if (state.pendingScrollId != null) {
    const targetId = state.pendingScrollId;
    state.pendingScrollId = null;
    setTimeout(() => { if (isCurrent()) scrollToNote(targetId); }, 80);
  }
  scheduleOcrPoll();
  return true;
}

async function resolveFolderId(category, subcategory = "") {
  // 根据 category/subcategory 查找或创建 folder，返回 folder_id（未分类返回 null）
  if (!category || category === "未分类") return null;
  let topFolder = state.folders.find((f) => f.parent_id === null && f.name === category);
  if (!topFolder) {
    topFolder = await request("/api/folders", {
      method: "POST",
      body: JSON.stringify({ parent_id: null, name: category }),
    });
  }
  if (!subcategory) return topFolder.id;
  let childFolder = (topFolder.children || []).find((f) => f.name === subcategory);
  if (!childFolder) {
    childFolder = await request("/api/folders", {
      method: "POST",
      body: JSON.stringify({ parent_id: topFolder.id, name: subcategory }),
    });
  }
  return childFolder.id;
}

function makeCategoryEditable(chip) {
  // 点击分类 chip 后转为 input 内联编辑，blur 自动保存，Esc 取消
  // 分类编辑与 folder 模型联动：编辑分类 = 移动到对应 folder
  const noteId = Number(chip.dataset.id);
  const field = chip.dataset.field;
  const note = state.notes.find((n) => n.id === noteId);
  if (!note) return;
  const currentValue = note[field] || "";
  const input = document.createElement("input");
  input.type = "text";
  input.value = currentValue;
  input.className = "category-edit-input";
  input.placeholder = field === "category" ? "大分类" : "小分类（可空）";
  input.dataset.field = field;
  chip.replaceWith(input);
  input.focus();
  input.select();
  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    const newValue = input.value.trim();
    if (!commit || newValue === currentValue) {
      await refresh();
      return;
    }
    try {
      // 编辑大分类 → 移到顶级 folder；编辑小分类 → 在当前大分类下找/建子 folder
      const folderId = field === "category"
        ? await resolveFolderId(newValue || "未分类", "")
        : await resolveFolderId(note.category, newValue);
      await request(`/api/notes/${noteId}`, {
        method: "PUT",
        body: JSON.stringify({ folder_id: folderId }),
      });
      showToast("已保存", field === "category" ? "大分类已更新" : "小分类已更新");
      await refresh();
    } catch (err) {
      showToast("保存失败", err.message);
      await refresh();
    }
  };
  input.addEventListener("blur", () => finish(true));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); input.blur(); }
    else if (event.key === "Escape") { event.preventDefault(); finish(false); }
  });
}

function makeTitleEditable(titleEl, restoredTitle = null) {
  const noteId = Number(titleEl.dataset.id);
  const note = state.notes.find((item) => item.id === noteId)
    || (state.allNotes || []).find((item) => item.id === noteId);
  if (!note) return;
  const input = document.createElement("input");
  input.type = "text";
  input.value = restoredTitle ?? note.title ?? "";
  input.className = "note-title-edit-input";
  input.maxLength = 120;
  input.setAttribute("aria-label", "笔记标题");
  const renameKey = draftKey(noteId, 'title');
  input.dataset.draftRename = renameKey;
  const captureTitle = () => {
    if (input.value === note.title) void draftVault.close(renameKey);
    else draftVault.capture(renameKey, draftPayload(note, input.value, 'title'));
  };
  input.addEventListener('input', captureTitle);
  if (restoredTitle !== null) captureTitle();
  titleEl.replaceWith(input);
  input.focus();
  input.select();
  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    const title = input.value.trim();
    if (!commit || !title || title === note.title) {
      void draftVault.close(renameKey);
      await refresh();
      return;
    }
    try {
      captureTitle();
      input.disabled = true;
      state.renameSaving += 1;
      const updated = await request(`/api/notes/${noteId}`, {
        method: "PUT",
        body: JSON.stringify({ title }),
      });
      syncCachedNote(noteId, { title: updated.title, updated_at: updated.updated_at });
      void draftVault.close(renameKey);
      invalidateNoteTitleSet();
      showToast("已保存", "笔记标题已更新");
      await refresh();
    } catch (err) {
      showToast("保存失败", err.message);
      await refresh();
    } finally {
      state.renameSaving = Math.max(0, state.renameSaving - 1);
    }
  };
  input.addEventListener("blur", () => finish(true));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); input.blur(); }
    else if (event.key === "Escape") { event.preventDefault(); finish(false); }
  });
}

function makeTagEditable(chip) {
  // 点击标签 chip 后转为 input 内联编辑，blur 自动保存，Esc 取消
  const noteId = Number(chip.dataset.id);
  const tagIndex = Number(chip.dataset.tagIndex);
  const note = state.notes.find((n) => n.id === noteId);
  if (!note) return;
  const tags = note.tags || [];
  const currentValue = tags[tagIndex] || "";
  const input = document.createElement("input");
  input.type = "text";
  input.value = currentValue;
  input.className = "category-edit-input";
  input.placeholder = "标签名";
  chip.replaceWith(input);
  input.focus();
  input.select();
  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    const newValue = input.value.trim();
    if (!commit || newValue === currentValue) {
      await refresh();
      return;
    }
    try {
      // 更新标签数组：替换指定位置的标签
      const newTags = [...tags];
      if (newValue) {
        newTags[tagIndex] = newValue;
      } else {
        // 清空则删除该标签
        newTags.splice(tagIndex, 1);
      }
      await request(`/api/notes/${noteId}`, {
        method: "PUT",
        body: JSON.stringify({ tags: newTags }),
      });
      showToast("已保存", "标签已更新");
      await refresh();
    } catch (err) {
      showToast("保存失败", err.message);
      await refresh();
    }
  };
  input.addEventListener("blur", () => finish(true));
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter") { event.preventDefault(); input.blur(); }
    else if (event.key === "Escape") { event.preventDefault(); finish(false); }
  });
}

function findFolderById(folders, id) {
  for (const f of folders) {
    if (f.id === id) return f;
    if (f.children) {
      const found = findFolderById(f.children, id);
      if (found) return found;
    }
  }
  return null;
}

function showFolderContextMenu(x, y, folderId) {
  document.querySelectorAll(".context-menu").forEach((m) => m.remove());
  const menu = document.createElement("div");
  menu.className = "context-menu card";
  menu.style.left = `${x}px`;
  menu.style.top = `${y}px`;
  menu.innerHTML = `
    <button class="context-item" data-action="new-note" type="button">📝 在此分区下新建笔记</button>
    <button class="context-item" data-action="new-subfolder" type="button">📂 新建子分区</button>
    <button class="context-item" data-action="generate-moc" type="button">🗺️ 生成 MOC</button>
    <button class="context-item" data-action="rename" type="button">✏️ 重命名</button>
    <button class="context-item danger" data-action="delete" type="button">🗑️ 删除分区</button>`;
  document.body.appendChild(menu);
  const close = () => menu.remove();
  menu.addEventListener("click", async (e) => {
    const item = e.target.closest("[data-action]");
    if (!item) return;
    const action = item.dataset.action;
    close();
    await handleFolderAction(action, folderId);
  });
  setTimeout(() => document.addEventListener("click", close, { once: true }), 0);
}

async function handleFolderAction(action, folderId) {
  if (action === "new-note") {
    state.selectedFolderId = folderId;
    beginNewNote(folderId);
  } else if (action === "new-subfolder") {
    showInlineFolderInput(folderId);
  } else if (action === "rename") {
    const folder = findFolderById(state.folders, folderId);
    const name = window.prompt("重命名分区：", folder ? folder.name : "");
    if (!name || !name.trim()) return;
    try {
      await request(`/api/folders/${folderId}`, { method: "PUT", body: JSON.stringify({ name: name.trim() }) });
      await refresh();
    } catch (err) { showToast("重命名失败", err.message); }
  } else if (action === "delete") {
    if (!await showConfirm("删除此分区及其子分区？笔记会移到未归类。", "删除分区", { confirmText: "删除", isDanger: true })) return;
    try {
      await request(`/api/folders/${folderId}`, { method: "DELETE" });
      if (state.filter.folder_id === folderId) state.filter = {};
      await refresh();
    } catch (err) { showToast("删除失败", err.message); }
  } else if (action === "generate-moc") {
    await generateMoc(folderId);
  }
}

async function generateMoc(folderId) {
  const folder = findFolderById(state.folders, folderId);
  const folderName = folder ? folder.name : "未分类";
  showToast("正在生成", `正在为「${folderName}」生成 MOC，请稍候...`);
  try {
    const moc = await request("/api/moc/generate", {
      method: "POST",
      body: JSON.stringify({ folder_id: folderId }),
    });
    showToast("MOC 已生成", moc.updated ? `「🗺️ MOC: ${folderName}」已更新` : `「🗺️ MOC: ${folderName}」已创建`);
    state.pendingScrollId = moc.id;
    await refresh();
  } catch (err) {
    showToast("MOC 生成失败", err.message);
  }
}

function focusInlineComposer(folderId) {
  beginNewNote(folderId);
}

async function scrollToNote(noteId) {
  // 在结果列表中定位指定笔记，并在右栏编辑器中打开它。
  if (!await prepareEditorNavigation()) return;
  state.selectedNoteId = Number(noteId);
  rememberAskEditorNote(noteId);
  renderTimeline();
  switchPane("editor-pane");
  const btn = document.querySelector(`#timeline [data-id="${noteId}"]`);
  if (!btn) return;
  const noteEl = btn.closest(".result-note");
  if (!noteEl) return;
  noteEl.scrollIntoView({ behavior: "smooth", block: "center" });
  noteEl.classList.add("flash");
  setTimeout(() => noteEl.classList.remove("flash"), 1800);
}

function scheduleOcrPoll() {
  const hasPendingTask = state.notes.some((note) =>
    ["pending", "processing"].includes(note.ocr_status) || ["pending", "processing"].includes(note.ai_status)
  );
  if (!hasPendingTask) {
    clearTimeout(state.ocrPollTimer);
    state.ocrPollTimer = null;
    return;
  }
  if (state.ocrPollTimer) return;
  state.ocrPollTimer = setTimeout(async () => {
    state.ocrPollTimer = null;
    try {
      await refreshStatusOnly();
    } catch (error) {
      console.warn("状态刷新失败", error);
      scheduleOcrPoll();
    }
  }, 1500);
}

async function refreshStatusOnly() {
  // 轻量状态更新：只拉取笔记列表，patch DOM 中的状态 chip，不重建 timeline
  const query = $("#search").value.trim();
  const mode = $("#search-mode").value;
  const parameters = queryString({ q: query, mode, ...state.filter });
  const freshNotes = await request(withCacheBuster(query ? `/api/search?${parameters}` : `/api/notes${parameters ? `?${parameters}` : ""}`));
  // 更新 state.notes 的状态字段
  const statusMap = new Map(freshNotes.map((n) => [n.id, n]));
  let statusChanged = false;
  for (const note of state.notes) {
    const fresh = statusMap.get(note.id);
    if (!fresh) continue;
    if (note.ai_status !== fresh.ai_status || note.ai_reason !== fresh.ai_reason || note.ocr_status !== fresh.ocr_status) {
      note.ai_status = fresh.ai_status;
      note.ai_reason = fresh.ai_reason;
      note.ai_error = fresh.ai_error;
      note.ocr_status = fresh.ocr_status;
      note.ocr_text = fresh.ocr_text;
      note.category = fresh.category;
      note.subcategory = fresh.subcategory;
      note.tags = fresh.tags;
      statusChanged = true;
      // 只更新该笔记的 chip DOM，不重建整个 timeline
      patchNoteStatus(note);
    }
  }
  // 如果有笔记从 pending 变为 done，需要刷新侧栏分类统计
  if (statusChanged) {
    try {
      state.intelligenceStatus = await request("/api/intelligence/status");
      state.taxonomy = await request("/api/taxonomy");
      renderSidebar();
    } catch (err) { /* ignore */ }
  }
  // 检查是否还有 pending 任务
  const stillPending = state.notes.some((note) =>
    ["pending", "processing"].includes(note.ocr_status) || ["pending", "processing"].includes(note.ai_status)
  );
  if (!stillPending) {
    clearTimeout(state.ocrPollTimer);
    state.ocrPollTimer = null;
    // 所有 AI/OCR 任务完成时，做一次全量刷新以展示新增的标签和分类
    if (statusChanged) {
      try { await refresh(); } catch (err) { /* ignore */ }
    }
    return;
  }
  scheduleOcrPoll();
}

function patchNoteStatus(note) {
  // 只更新单条笔记的 AI/OCR 状态 chip，不重建整个 timeline
  const noteEl = document.querySelector(`#timeline .note [data-id="${note.id}"]`)?.closest(".note");
  if (!noteEl) return;
  const metaEl = noteEl.querySelector(".note-meta");
  if (!metaEl) return;
  // 找到 ai-chip 和 ocr 相关元素并替换
  const oldAiChip = metaEl.querySelector(".ai-chip");
  const newAiHtml = renderAiStatus(note);
  if (oldAiChip) {
    if (newAiHtml) {
      oldAiChip.outerHTML = newAiHtml;
    } else {
      oldAiChip.remove();
    }
  } else if (newAiHtml) {
    metaEl.insertAdjacentHTML("afterbegin", newAiHtml);
  }
}

function populateFolderSelect() {
  const select = $("#inline-folder-select");
  if (!select) return;
  select.innerHTML = folderOptionsHtml();
}

async function beginNewNote(folderId = null, { keepAttachment = false } = {}) {
  if (state.newNoteDraft) {
    switchPane("editor-pane");
    $("#new-note-content")?.focus();
    return;
  }
  if (!await prepareEditorNavigation()) return;
  if (!keepAttachment) {
    state.imageDataUrl = null;
    state.imageName = null;
  }
  const preferredFolder = folderId != null ? folderId : (state.filter.folder_id ?? state.selectedFolderId ?? null);
  state.editingId = null;
  state.editorSelection = null;
  state.newNoteDraft = { title: "", content: "", folder_id: preferredFolder };
  state.selectedNoteId = null;
  rememberAskCurrentNote(null);
  $("#inline-composer")?.classList.add("hidden");
  document.querySelectorAll("#timeline .result-note.active").forEach((item) => item.classList.remove("active"));
  switchPane("editor-pane");
  renderEditorDock();
}

async function cancelNewNote() {
  if (state.newNoteSaving) return;
  syncNewNoteDraftFromDom();
  const draft = state.newNoteDraft || {};
  const hasContent = Boolean(String(draft.title || "").trim() || String(draft.content || "").trim() || state.imageDataUrl);
  if (hasContent && !await showConfirm("放弃这条尚未保存的笔记？", "取消新建", { confirmText: "放弃", isDanger: true })) return;
  state.newNoteDraft = null;
  void draftVault.close('new');
  state.imageDataUrl = null;
  state.imageName = null;
  state.selectedNoteId = state.notes[0]?.id || state.allNotes[0]?.id || null;
  renderTimeline();
}

async function saveNewNote() {
  if (state.newNoteSaving) return false;
  syncNewNoteDraftFromDom();
  const draft = state.newNoteDraft || {};
  const content = String(draft.content || "").trim();
  if (!content && !state.imageDataUrl) {
    await showAlert("写点内容，或者粘贴一张截图。");
    return;
  }
  const button = $("#editor-dock-content [data-action='save-new-note']");
  const originalHtml = button?.innerHTML || "保存笔记";
  const status = $("#editor-dock-content .note-save-status");
  const contentEl = $("#new-note-content");
  const titleEl = $("#new-note-title");
  const folderEl = $("#new-note-folder");
  state.newNoteSaving = true;
  if (contentEl) contentEl.setAttribute("contenteditable", "false");
  if (titleEl) titleEl.disabled = true;
  if (folderEl) folderEl.disabled = true;
  if (status) { status.dataset.state = "saving"; status.textContent = "保存中…"; }
  if (button) {
    button.disabled = true;
    button.textContent = "保存中...";
  }
  let created;
  try {
    created = await request("/api/notes", {
      method: "POST",
      body: JSON.stringify({
        title: String(draft.title || "").trim() || "新笔记",
        content,
        folder_id: draft.folder_id || null,
        image_data_url: state.imageDataUrl,
        image_name: state.imageName,
      }),
    });
  } catch (error) {
    draft.saveError = error.message;
    if (status) { status.dataset.state = "error"; status.textContent = "保存失败，草稿已保留"; }
    showToast("保存失败", error.message);
    return false;
  } finally {
    state.newNoteSaving = false;
    if (!created && contentEl?.isConnected) contentEl.setAttribute("contenteditable", "true");
    if (titleEl?.isConnected) titleEl.disabled = false;
    if (folderEl?.isConnected) folderEl.disabled = false;
    if (button?.isConnected) {
      button.disabled = false;
      button.innerHTML = originalHtml;
    }
  }
  // A successful POST is the save boundary. Install the returned note before
  // refreshing, so a failed GET cannot strand the user in a detached draft.
  ++state.refreshRevision;
  state.newNoteDraft = null;
  void draftVault.close('new');
  state.imageDataUrl = null;
  state.imageName = null;
  const cached = new Map([...state.notes, ...state.allNotes].map(note => [Number(note.id), note]));
  cached.set(Number(created.id), created);
  state.notes = [created, ...[...cached.values()].filter(note => Number(note.id) !== Number(created.id))];
  state.allNotes = [...state.notes];
  state.pendingScrollId = created.id;
  state.selectedNoteId = created.id;
  rememberAskCurrentNote(created);
  state.filter = {};
  $("#search").value = "";
  $("#search-clear").classList.add("hidden");
  invalidateNoteTitleSet();
  renderTimeline();
  showToast("保存成功", "新笔记已创建");
  try {
    await refresh();
  } catch (error) {
    showToast("笔记已保存", "列表暂未刷新，已保存的笔记可以继续编辑。请稍后刷新列表。");
    console.warn("笔记已写入，列表刷新失败", error);
  }
  return true;
}

function clearInlineComposer() {
  state.editingId = null;
  state.imageDataUrl = null;
  state.imageName = null;
  $("#inline-content").value = "";
  $("#inline-composer").classList.add("hidden");
  const preview = $("#inline-attachment-preview");
  if (preview) preview.classList.add("hidden");
}

function loadNoteIntoComposer(note) {
  // 将指定笔记载入中区录入条用于编辑
  state.editingId = note.id;
  state.imageDataUrl = null;
  state.imageName = null;
  $("#inline-content").value = note.content;
  $("#inline-composer").classList.remove("hidden");
  const preview = $("#inline-attachment-preview");
  if (preview) preview.classList.add("hidden");
  const folderSelect = $("#inline-folder-select");
  if (folderSelect) folderSelect.value = note.folder_id ? String(note.folder_id) : "";
  $("#inline-content").focus();
  $("#inline-content").scrollIntoView({ behavior: "smooth", block: "center" });
}

function insertAtCursor(textarea, value) {
  const start = textarea.selectionStart;
  textarea.value = textarea.value.slice(0, start) + value + textarea.value.slice(textarea.selectionEnd);
  textarea.selectionStart = textarea.selectionEnd = start + value.length;
}

function tableToMarkdown(text) {
  // 将 Tab 分隔的粘贴内容转为 Markdown 表格。
  // Excel 复制的 text/plain 用 \t 分隔单元格、\r\n 分隔行。
  // 部分应用（如 WPS、网页表格）可能用多个空格分隔，也兼容处理。
  const rawRows = text.replace(/\r\n/g, "\n").replace(/\r/g, "\n").trim().split("\n");
  if (rawRows.length < 2) return null;
  // 判断分隔符：含 \t 用 \t，否则用 2+ 连续空格
  const hasTab = rawRows.some((row) => row.includes("\t"));
  const splitRow = (row) => {
    if (hasTab) return row.split("\t");
    // 多空格分隔：只在连续 2+ 空格处分割，保留单元格内的单空格
    return row.split(/\s{2,}/);
  };
  const rows = rawRows.map((row) => splitRow(row).map((cell) => cell.trim()));
  // 至少 2 行、每行至少 2 列才视为表格
  if (Math.max(...rows.map((row) => row.length)) < 2) return null;
  const width = Math.max(...rows.map((row) => row.length));
  const clean = (cell) => String(cell || "").trim().replace(/\|/g, "\\|").replace(/\n/g, " ");
  const normalize = (row) => Array.from({ length: width }, (_, index) => clean(row[index]));
  const lines = rows.map((row) => `| ${normalize(row).join(" | ")} |`);
  lines.splice(1, 0, `| ${Array.from({ length: width }, () => "---").join(" | ")} |`);
  return lines.join("\n");
}

function editableTableToMarkdown(table) {
  const rows = [...table.querySelectorAll("tr")].map((row) => (
    [...row.children]
      .filter((cell) => cell.matches("th, td"))
      .map((cell) => String(cell.innerText || "").trim().replace(/\|/g, "\\|").replace(/\n+/g, " "))
  ));
  const width = Math.max(0, ...rows.map((row) => row.length));
  if (rows.length < 2 || width < 2) return table.innerText;
  const normalize = (row) => Array.from({ length: width }, (_, index) => row[index] || "");
  const lines = rows.map((row) => `| ${normalize(row).join(" | ")} |`);
  lines.splice(1, 0, `| ${Array.from({ length: width }, () => "---").join(" | ")} |`);
  return lines.join("\n");
}

function normalizeEditorColor(value) {
  const raw = String(value || "").trim();
  const hex = raw.match(/^#([0-9a-f]{3}|[0-9a-f]{6})$/i);
  if (hex) {
    const compact = hex[1];
    return `#${compact.length === 3 ? compact.split("").map((part) => part + part).join("") : compact}`.toLowerCase();
  }
  const rgb = raw.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (!rgb) return "";
  const toHex = (part) => Math.max(0, Math.min(255, Number(part))).toString(16).padStart(2, "0");
  return `#${toHex(rgb[1])}${toHex(rgb[2])}${toHex(rgb[3])}`;
}

function serializeEditableChildren(parent) {
  let result = '';
  for (const child of parent.childNodes) {
    const part = serializeEditableNode(child);
    const block = child.nodeType === Node.ELEMENT_NODE && /^(DIV|P|UL|OL|BLOCKQUOTE|H[1-6]|TABLE)$/.test(child.tagName);
    // Browsers may represent Enter as text + <div>next line</div>.
    if (block && result && !result.endsWith('\n') && !part.startsWith('\n')) result += '\n';
    result += part;
  }
  return result;
}

function serializeEditableNode(node) {
  if (node.nodeType === Node.TEXT_NODE) return node.nodeValue || "";
  if (node.nodeType !== Node.ELEMENT_NODE) return "";

  const tag = node.tagName.toLowerCase();
  if (tag === "br") return "\n";
  if (tag === "table") return `\n${editableTableToMarkdown(node)}\n`;

  const children = () => serializeEditableChildren(node);
  if (tag === "a" && node.classList.contains("wiki-link")) return `[[${node.dataset.wiki || node.textContent || ""}]]`;
  if (tag === "strong" || tag === "b") return `<strong>${children()}</strong>`;
  if (tag === "em" || tag === "i") return `<em>${children()}</em>`;
  if (tag === "u") return `<u>${children()}</u>`;
  if (tag === "ul") return [...node.children].filter((child) => child.tagName === "LI")
    .map((item) => `- ${serializeEditableNode(item).trim()}`).join("\n") + "\n";
  if (tag === "ol") return [...node.children].filter((child) => child.tagName === "LI")
    .map((item, index) => `${index + 1}. ${serializeEditableNode(item).trim()}`).join("\n") + "\n";
  if (tag === "blockquote") return `> ${children().trim().replace(/\n/g, "\n> ")}\n`;
  if (/^h[1-6]$/.test(tag)) return `${"#".repeat(Number(tag.slice(1)))} ${children().trim()}\n`;
  if (tag === "div" || tag === "p") return `${children()}\n`;

  const color = normalizeEditorColor(node.style.color || node.getAttribute("color"));
  const background = normalizeEditorColor(node.style.backgroundColor);
  const content = children();
  if (color || background) {
    const declarations = [color ? `color:${color}` : "", background ? `background-color:${background}` : ""].filter(Boolean).join("; ");
    return `<span style="${declarations}">${content}</span>`;
  }
  return content;
}

function editableContentToMarkdown(content) {
  // 不再使用 innerText：它会抹掉 <strong>/<span> 等编辑格式。
  return serializeEditableChildren(content).replace(/\n{3,}/g, "\n\n").trim();
}

$("#inline-save").addEventListener("click", async () => {
  const content = $("#inline-content").value;
  if (!content.trim() && !state.imageDataUrl) { await showAlert("写点内容，或者粘贴一张截图。"); return; }
  const folderId = $("#inline-folder-select").value || null;
  const body = { title: "", content, folder_id: folderId ? Number(folderId) : null };
  const btn = $("#inline-save");
  btn.disabled = true;
  const originalText = btn.textContent;
  btn.textContent = "保存中...";
  try {
    if (state.editingId) {
      const updated = await request(`/api/notes/${state.editingId}`, { method: "PUT", body: JSON.stringify(body) });
      showToast("保存成功", "笔记已更新");
      state.pendingScrollId = updated.id;
      state.selectedNoteId = updated.id;
    } else {
      body.image_data_url = state.imageDataUrl;
      body.image_name = state.imageName;
      const created = await request("/api/notes", { method: "POST", body: JSON.stringify(body) });
      showToast("保存成功", "新笔记已创建");
      state.pendingScrollId = created.id;
      state.selectedNoteId = created.id;
      // 渐进式引导：首次保存图片笔记时提示 OCR
      if (state.imageDataUrl) {
        progressiveHint("image-ocr", "已自动 OCR", "图片笔记会自动识别文字，稍后在笔记展开后可查看。");
      }
    }
    clearInlineComposer();
    state.filter = {};
    $("#search").value = "";
    $("#search-clear").classList.add("hidden");
    await refresh();
  } catch (err) {
    showToast("保存失败", err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = originalText;
  }
});

$("#inline-cancel").addEventListener("click", clearInlineComposer);
$("#inline-attachment-remove").addEventListener("click", () => {
  state.imageDataUrl = null;
  state.imageName = null;
  const preview = $("#inline-attachment-preview");
  if (preview) preview.classList.add("hidden");
  const img = $("#inline-attachment-img");
  if (img) img.src = "";
});
$("#inline-content").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); $("#inline-save").click(); }
});
async function clearSearchResults({ focus = true } = {}) {
  clearTimeout(window.searchTimer);
  $("#search").value = "";
  state.filter = {};
  $("#search-clear").classList.add("hidden");
  // Focus before refreshing so the editor guard cannot suppress explicit navigation.
  if (focus) $("#search").focus();
  await refresh();
}

$("#search").addEventListener("input", () => {
  $("#search-clear").classList.toggle("hidden", !$("#search").value);
  clearTimeout(window.searchTimer);
  if (!$("#search").value.trim()) {
    void clearSearchResults({ focus: false }).catch((error) => showToast("刷新失败", error.message));
    return;
  }
  window.searchTimer = setTimeout(refresh, 180);
});
$("#search").addEventListener("change", refresh);
$("#search").addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    $("#ask-button").click();
  }
});
$("#search-clear").addEventListener("click", async () => {
  try { await clearSearchResults(); }
  catch (error) { showToast("刷新失败", error.message); }
});
$("#search-mode").addEventListener("change", refresh);
initializeAskScope();
// Read-only preview lifecycle. Final citations belong exclusively to `done`.
function askIsCurrent(session) {
  return state.activeAsk === session && !session.controller.signal.aborted;
}

function stopAskWaiting(message = "已请求停止。本地生成会在当前计算步骤结束后退出；正在准备输入时可能仍需片刻。") {
  const session = state.activeAsk;
  if (!session) return;
  state.activeAsk = null;
  state.stoppedAsk = session;
  clearTimeout(session.previewTimer);
  if (session.requestId && !session.completed) {
    // Independent request: never attach the controller being aborted below.
    fetch('/api/ask/cancel', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ request_id: session.requestId }), keepalive: true,
    }).then(response => {
      if (!response.ok) throw new Error('cancel request failed');
    }).catch(() => {
      if (state.stoppedAsk === session && !state.activeAsk) $("#answer-panel").innerHTML = '<div class="empty-guide"><p>已停止等待，但停止计算请求未送达；本地计算可能继续至完成。</p></div>';
    });
  }
  session.controller.abort();
  state.askHistory = [];
  $("#answer-panel").innerHTML = `<div class="empty-guide"><p>${escapeHtml(message)}</p></div>`;
}

function renderAskWaiting(question, text, scope) {
  $("#answer-panel").innerHTML = `
    <div class="answer-header"><div><p class="eyebrow">智能问答 · 正在整理</p><h2>${escapeHtml(question)}</h2></div>
    <button id="stop-ask-waiting" class="ghost" type="button">停止生成</button></div>
    ${renderAnswerScope(scope)}
    <div class="rag-loading" role="status"><span class="rag-loading-dots" aria-hidden="true"><span></span><span></span><span></span></span>
      <span class="rag-loading-text">${escapeHtml(text)}</span></div>
    <div id="source-preview-slot"></div>`;
  $("#stop-ask-waiting").addEventListener("click", () => stopAskWaiting());
}

function renderSourcePreview(preview) {
  const items = (preview?.items || []).filter((item) => item.id && Array.isArray(item.quotes)
    && item.quotes.length && item.quotes.every((quote) => typeof quote === "string")
    && (/^\/api\/notes\/\d+(?:\?tab_id=\d+)?$/.test(item.url || "")
      || /^\/api\/documents\/\d+\/file(?:\?chunk_id=\d+)?$/.test(item.url || "")));
  if (!items.length) return "";
  const groups = new Map();
  for (const item of items) {
    // Keep page identity: identical titles can belong to different notes or tabs.
    const docGroupUrl = (item.source_type === "document") ? String(item.url || "").split("?")[0] : item.url;
    const key = JSON.stringify([docGroupUrl, item.tab_name || ""]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(item);
  }
  return `<details class="source-preview" aria-label="相关原文预览" open>
    <summary class="source-preview-heading"><strong>查看相关原文</strong><span>${groups.size} 个来源 · ${items.length} 处片段</span></summary>
    <p class="source-preview-notice">相关原文，尚未整理为回答。可能包含不符合提问条件的内容，以最终回答及引用为准。</p>
    <div class="source-preview-list">${[...groups.values()].map((group) => `<details class="source-preview-item">
      <summary><span>${escapeHtml(group[0].title)}</span><small>${escapeHtml([group[0].source_type === "document" ? "导入文档" : (group[0].tab_name ? `页签：${group[0].tab_name}` : ""), `${group.length} 处片段`].filter(Boolean).join(" · "))}</small></summary>
      ${group.map((item) => `<div class="source-preview-fragment">
        <p class="source-preview-location">${escapeHtml(item.location || "原文")}</p>
        <div class="source-preview-quotes">${item.quotes.map((quote) => `<blockquote>${escapeHtml(quote)}</blockquote>`).join("")}</div>
        <span data-source-preview-id="${escapeHtml(item.id)}">${answerSourceLink({ ...item, source_type: item.source_type || 'note', display_evidence: item.quotes.join("\n"), display_spans: Array.isArray(item.display_spans) ? item.display_spans : [] }, "打开这处原文", "source-link")}</span>
      </div>`).join("")}
    </details>`).join("")}</div></details>`;
}

async function checkAskRevision(session) {
  if (!askIsCurrent(session) || !session.previewRevision) return askIsCurrent(session);
  const response = await fetch("/api/ask/source-revision", { cache: "no-store", signal: session.controller.signal });
  if (!response.ok) throw new Error("无法确认资料版本，请重新提问。");
  const payload = await response.json();
  if (!askIsCurrent(session)) return false;
  if (payload.revision !== session.previewRevision) {
    stopAskWaiting("资料在回答期间发生了更新，已收起旧原文。请重新提问以使用最新资料。");
    return false;
  }
  return true;
}

async function openSourcePreviewLink(link) {
  const session = state.activeAsk;
  if (!session || !askIsCurrent(session) || session.completed || !link.isConnected) return;
  try {
    // Do not open a preview from the interval before the next revision poll,
    // or one replaced by the final answer while this check was in flight.
    if (!await checkAskRevision(session) || session.completed || !link.isConnected) return;
    await openDoc(link.dataset.docUrl, link.dataset.docTitle, link.dataset.docEvidence || "", {
      ...documentLinkOptions(link), sourcePreview: true,
      previewIsCurrent: () => askIsCurrent(session) && !session.completed && link.isConnected,
    });
  } catch (error) {
    if (askIsCurrent(session)) stopAskWaiting("暂时无法确认原文版本，请重新提问后打开资料。");
  }
}

function watchAskRevision(session) {
  // One small revision read at a time; no model calls or full-library hashing.
  session.previewTimer = setTimeout(async () => {
    try {
      if (!await checkAskRevision(session)) return;
    } catch (error) {
      if (!askIsCurrent(session)) return;
      const slot = $("#source-preview-slot");
      if (slot) slot.innerHTML = "";
    }
    if (askIsCurrent(session)) watchAskRevision(session);
  }, 1500);
}

async function askWith(endpoint, loadingText) {
  const question = $("#search").value.trim();
  if (!question) { await showAlert("先输入一个问题。"); return; }
  const scope = askScopeSnapshot();
  if (!scope) { await showAlert('请先打开一条笔记，或指定问答资料。'); return; }
  if (endpoint.includes('llama-index') && scope.mode !== 'all') { await showAlert('实验问答暂不支持限定资料，请使用智能问答。'); return; }
  const scopeKey = askScopeKey(scope);
  const history = state.askHistoryScopeKey === scopeKey ? [...state.askHistory] : [];
  stopAskWaiting();
  state.stoppedAsk = null;
  const session = { controller: new AbortController(), previewTimer: null, previewRevision: null,
    requestId: endpoint === '/api/ask' ? crypto.randomUUID() : null, scope };
  state.activeAsk = session;
  switchPane("answer-pane");
  renderAskWaiting(question, loadingText, scope);

  // LlamaIndex 实验链路不支持流式，走原逻辑
  if (endpoint.includes("llama-index")) {
    try {
      const payload = await request(endpoint, { method: "POST", body: JSON.stringify({ question }), signal: session.controller.signal });
      if (askIsCurrent(session)) renderAnswer(payload, question, session.scope);
    } catch (error) {
      if (!askIsCurrent(session)) return;
      $("#answer-panel").innerHTML = `<p class="ocr-error">${escapeHtml(error.message)}</p>`;
    } finally {
      if (state.activeAsk === session) state.activeAsk = null;
    }
    return;
  }

  // 主链路走 SSE 流式
  const clientStarted = performance.now();
  const clientTiming = {};
  try {
    const response = await fetch(endpoint, {
      method: "POST",
      signal: session.controller.signal,
      headers: { "Content-Type": "application/json", 'X-PocketMemory-Request-ID': session.requestId },
      body: JSON.stringify({ question, stream: true, history, scope: askScopeRequest(session.scope) }),
    });
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      const error = new Error(payload.error || `HTTP ${response.status}`);
      error.status = response.status;
      error.payload = payload;
      throw error;
    }
    if (!response.body) throw new Error("浏览器不支持流式读取");

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let sources = [];
    let expandedTerms = [];
    let answerText = "";
    let generationStarted = false;
    let resultKind = "qa";
    let resultData = {};

    while (true) {
      const { done, value } = await reader.read();
      if (!askIsCurrent(session)) { await reader.cancel(); return; }
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.startsWith("data: ")) continue;
        const data = line.slice(6);
        if (data === "[DONE]") continue;
        let event;
        try { event = JSON.parse(data); } catch (e) { continue; }
        if (!askIsCurrent(session)) return;
        if (event.type === "sources") {
          clientTiming.sources_seconds ??= (performance.now() - clientStarted) / 1000;
          sources = event.sources || [];
          expandedTerms = event.expanded_terms || [];
          resultKind = event.kind || "qa";
          resultData = event.data || {};
          if (event.source_preview?.revision) {
            session.previewRevision = event.source_preview.revision;
            const html = renderSourcePreview(event.source_preview);
            if (html && await checkAskRevision(session)) {
              $("#source-preview-slot").innerHTML = html;
              clientTiming.first_useful_content_seconds = (performance.now() - clientStarted) / 1000;
              watchAskRevision(session);
            }
            if (!askIsCurrent(session)) return;
          }
          if (resultKind === 'qa' && sources.length) {
            const loading = $("#answer-panel .rag-loading-text");
            if (loading) loading.textContent = '证据已准备，正在生成并核验回答…';
          }
        } else if (event.type === "token") {
          if (event.text) clientTiming.first_answer_event_seconds ??= (performance.now() - clientStarted) / 1000;
          answerText += event.text;
          // The local model's draft is not source-verified until the stream
          // completes. Keep it off-screen so a later evidence correction does
          // not look like the application contradicted itself.
          if (!generationStarted) {
            generationStarted = true;
            const loading = $("#answer-panel .rag-loading-text");
            if (loading) loading.textContent = "正在生成并核验来源…";
          }
        } else if (event.type === "done") {
          if (!await checkAskRevision(session)) return;
          clearTimeout(session.previewTimer);
          clientTiming.done_seconds = (performance.now() - clientStarted) / 1000;
          // Browser elapsed includes transport/scheduling; it is not queue wait.
          // Retain timings only, never source text or the question.
          state.lastAskPerformance = { client: { ...clientTiming }, server: event.timing || {} };
          if (typeof event.answer !== "string") throw new Error("回答未完成，请重试。");
          answerText = event.answer;
          sources = event.sources || sources;
          resultKind = event.kind || resultKind;
          resultData = event.data || resultData;
          state.askHistory = resultKind === "clarification" || !answerText.trim()
            ? []
            : [
                { role: "user", content: question },
                { role: "assistant", content: answerText.slice(0, 1200) },
              ];
          session.completed = true;
          state.askHistoryScopeKey = scopeKey;
          renderAnswer({ answer: answerText, sources, context_passages: event.context_passages || [], clarification_sources: event.clarification_sources || [], expanded_terms: expandedTerms, kind: resultKind, data: resultData, timing: event.timing || {} }, question, session.scope);
          return;
        } else if (event.type === "error") {
          throw new Error(event.message || "智能问答暂时不可用");
        }
      }
    }
    if (!session.completed && askIsCurrent(session)) throw new Error("连接已中断，回答未完成，请重试。");
  } catch (error) {
    if (askIsCurrent(session)) renderAskError(error);
  } finally {
    clearTimeout(session.previewTimer);
    if (state.activeAsk === session) state.activeAsk = null;
  }
}

function renderAskError(error) {
  const code = error?.payload?.code;
  const modelMissing = error?.status === 503 && code === "model_missing";
  const modelRuntimeUnavailable = error?.status === 503 && code === "model_runtime_unavailable";
  if (!modelMissing && !modelRuntimeUnavailable) {
    $("#answer-panel").innerHTML = `<p class="ocr-error">${escapeHtml(error.message || "智能问答暂时不可用")}</p>`;
    return;
  }
  if (modelRuntimeUnavailable) {
    $("#answer-panel").innerHTML = `
      <div class="empty-guide model-required-guide">
        <strong>智能模型无法加载</strong>
        <p class="muted">模型文件可能已存在，但本机运行组件没有成功加载。</p>
        <p class="muted">原因：${escapeHtml(error.message || "未返回具体原因")}</p>
        <button id="open-model-settings" type="button">查看智能设置</button>
      </div>`;
    $("#open-model-settings")?.addEventListener("click", () => $("#settings-button").click());
    return;
  }
  $("#answer-panel").innerHTML = `
    <div class="empty-guide model-required-guide">
      <strong>智能模型尚未就绪</strong>
      <p class="muted">请在设置的“智能”页下载并校验 Qwen 4B 模型；完成后即可直接提问。</p>
      <button id="open-model-settings" type="button">打开智能设置</button>
    </div>`;
  $("#open-model-settings")?.addEventListener("click", () => $("#settings-button").click());
}

function renderAnswerStreaming(question, sources, currentText, expandedTerms) {
  $("#result-count").textContent = `参考 ${sources.length} 条`;
  const cleanText = currentText.replace(/^[\s\n]+/, "").replace(/\n{3,}/g, "\n\n");
  const terms = (expandedTerms || []).filter((t) => t && t !== question);
  const expandedHtml = terms.length
    ? `<div class="expanded-terms">查询扩展：<span>${terms.map(escapeHtml).join("</span> <span>")}</span></div>`
    : "";
  $("#answer-panel").innerHTML = `
    <div class="answer-header">
      <div>
        <p class="eyebrow">智能解答 · 生成中...</p>
        <h2>${escapeHtml(question)}</h2>
      </div>
      <button id="close-answer" class="ghost" type="button">关闭</button>
    </div>
    ${expandedHtml}
    <div class="answer-response">
      <img class="answer-cat-mark" src="/brand/pocket-memory-small-logo.png" alt="智能问答标识">
      <div class="answer-body typing-cursor">${escapeHtml(cleanText)}</div>
  </div>`;
  $("#close-answer").addEventListener("click", () => {
    state.askHistory = [];
    $("#answer-panel").innerHTML = `<div class="empty-guide"><p class="muted">在搜索框输入问题，点击「智能问答」<br>会基于你的本地笔记生成回答。</p></div>`;
    $("#result-count").textContent = "";
  });
}

$("#ask-button").addEventListener("click", async () => {
  await askWith("/api/ask", "正在基于本地笔记生成回答...");
  // 渐进式引导：首次使用智能问答时提示
  progressiveHint("first-ask", "智能问答", "支持跨笔记、跨页签检索。点击来源链接可直接跳转到具体页签。");
});

$("#new-note-btn").addEventListener("click", () => {
  beginNewNote();
});

function documentStatusLabel(status) {
  return { pending: "等待导入", extracting: "正在提取", indexing: "正在建立索引", ready: "已就绪", failed: "导入失败" }[status] || status;
}

function formatDocumentSize(bytes) {
  if (!Number.isFinite(bytes)) return "";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

async function refreshDocuments() {
  const library = draftVault.library;
  try {
    if (!library) return;
    const headers = {'X-PocketMemory-Library':library};
    const [documents, status] = await Promise.all([request("/api/documents", {headers}), request("/api/documents/status", {headers})]);
    if (library !== draftVault.library) return;
    state.documents = documents;
    state.documentStatus = status;
    if (library) await importQueue.reconcile(documents,library);
    if (library !== draftVault.library) return;
    $('#document-import-hint').textContent = '支持 TXT、DOCX、XLSX、PDF，单个文件最大 10MB。相同内容再次导入会复用原记录；同名但内容不同会保留为另一份文件。';
    if (!document.activeElement?.closest(".note-content.editable")) renderTimeline();
    clearTimeout(state.documentPollTimer);
    if (status.processing) state.documentPollTimer = setTimeout(refreshDocuments, 1200);
  } catch (error) {
    if (library !== draftVault.library) return;
    const hint = $("#document-import-hint");
    if (hint) hint.textContent = `无法读取文档库状态：${error.message}`;
  }
}

function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("无法读取文件"));
    reader.onload = () => resolve(String(reader.result || ""));
    reader.readAsDataURL(file);
  });
}

$("#import-document-btn").addEventListener("click", async () => {
  $("#document-dialog").showModal();
  try { await importQueue.activate(true); renderImportQueue(); } catch (error) { $('#document-import-hint').textContent = error.message; }
  await refreshDocuments();
});

async function uploadDocumentFiles(files) {
  try { await importQueue.add([...files]); }
  catch (error) { $('#document-import-hint').textContent = error.message; }
  await refreshDocuments();
}

function renderImportQueue() {
  const list = $('#import-status-list');
  if (!list || importQueue.scope !== draftVault.library) return;
  const labels = {staging:'正在暂存，请勿关闭页面', staged:'已暂存本机 · 待导入', stage_failed:'暂存未完成', queued:'等待提交', uploading:'正在保存原件', upload_failed:'提交未确认', needs_file:'需重新选择原文件', rejected:'未导入', pending:'原件已保存 · 等待处理', extracting:'原件已保存 · 正在提取', indexing:'原件已保存 · 正在建索引', failed:'原件已保存 · 处理失败', ready:'已就绪'};
  const rows = importQueue.rows;
  const done = rows.filter(x => x.status === 'ready').length;
  const failed = rows.filter(x => ['stage_failed','failed','upload_failed','needs_file','rejected'].includes(x.status)).length;
  $('#import-summary').textContent = `${rows.length} 个文件 · ${done} 个就绪${failed ? ` · ${failed} 个需处理` : ''}${importQueue.hasUnsaved() ? ' · 部分原件尚未暂存，请勿关闭页面。' : rows.some(x => x.staged) ? ' · 未提交原件已暂存，重开后可继续。' : ''}${importQueue.cacheError ? ' · '+importQueue.cacheError : ''}`;
  $('#import-resume').disabled = importQueue.busy || !rows.some(x => !x.documentId && x.staged && ['staged','upload_failed'].includes(x.status));
  PocketImportView.render(list, rows, row => {
    const saved = Boolean(row.documentId);
    const retryable = row.status === 'failed' || (['staged','stage_failed','upload_failed'].includes(row.status) && row.file);
    const missingOriginal = /FileNotFoundError|原文件暂不可用/.test(row.error || '');
    const details = (row.status === 'failed' ? importFailureMessage(row.error) : row.error) || (row.status === 'ready' ? (row.reused ? '相同内容已存在，已复用原记录，没有重复导入。' : '原件和索引已保存。') : saved ? '原件已在当前资料库中，刷新页面后仍可继续查看状态。' : row.staged ? '原件已暂存本机，刷新或重开后可继续导入，无需重新选择。' : '尚未确认原件保存。');
    return `<li class="import-status-item" data-failed="${['stage_failed','failed','upload_failed','needs_file','rejected'].includes(row.status)}"><div class="import-item-heading"><strong>${escapeHtml(row.name)}</strong><span>${missingOriginal ? '原件待恢复' : labels[row.status] || escapeHtml(row.status)}</span></div><p>${escapeHtml(details)}</p>${row.cleanupError ? `<p class="muted">${escapeHtml(row.cleanupError)}</p>` : ''}${row.status === 'failed' && !missingOriginal ? '<p class="muted">原件仍保存在本机，可下载检查。修正后的文件可重新导入；重复提交相同内容不会新增副本。</p>' : ''}${row.error && row.error !== details ? `<details><summary>详细原因</summary><p>${escapeHtml(row.error)}</p></details>` : ''}<div class="import-item-actions">${retryable && !missingOriginal ? `<button type="button" class="ghost" data-import-retry="${escapeHtml(row.key)}" ${importQueue.busy || row.retrying ? 'disabled' : ''}>${row.retrying ? '正在重试' : saved ? '重试处理' : row.status === 'stage_failed' ? '重试暂存' : row.staged ? '继续导入' : '重试提交'}</button>` : ''}${row.status === 'needs_file' || missingOriginal ? '<button type="button" class="ghost" data-import-select>重新选择原文件</button>' : ''}${!saved && ['staged','stage_failed','upload_failed','needs_file','rejected'].includes(row.status) ? `<button type="button" class="ghost" data-import-dismiss="${escapeHtml(row.key)}">移出列表</button>` : ''}${saved ? `${!missingOriginal ? `<a href="/api/documents/${Number(row.documentId)}/file?download=1&library=${encodeURIComponent(importQueue.scope)}" download>下载已保存原件</a>` : ''}<button type="button" class="ghost" data-import-open="${Number(row.documentId)}">查看文件</button>` : ''}</div></li>`;
  }, importQueue.scope);
}
function importFailureMessage(error = '') {
  if (/BadZipFile|PackageNotFoundError|not a zip file|FileDataError/i.test(error)) return '文件内容与格式不符，或文件已损坏。请用原软件打开检查，重新保存后再导入。';
  if (/password|encrypted|加密|密码/i.test(error)) return '文件受密码保护，无法读取内容。请先在原软件中解锁并另存副本，再导入。';
  if (/没有可索引的文本/.test(error)) return '未提取到可用文字。请检查文件内容；扫描件还需要清晰的图像和可用的本机文字识别。';
  if (/FileNotFoundError|原文件暂不可用/.test(error)) return '已保存的原件暂不可用。请重新选择同一原文件，程序会恢复原记录。';
  if (/PermissionError/.test(error)) return '文件暂时被占用，或没有读取权限。关闭占用文件的程序、确认读取权限后重试。';
  if (/MemoryError/.test(error)) return '本机可用内存不足。释放部分内存后重试，或将大文件拆分后导入。';
  return error;
}
$('#import-status-list').addEventListener('click', async event => {
  const dismiss = event.target.closest('[data-import-dismiss]');
  if (dismiss) {
    const row = importQueue.rows.find(x => x.key === dismiss.dataset.importDismiss);
    if (!row?.staged || await showConfirm('移除这份待导入暂存？不会删除磁盘原文件或已经入库的资料。', '移除本机暂存', {confirmText:'移除暂存'})) {
      try { await importQueue.dismiss(dismiss.dataset.importDismiss); } catch (error) { $('#document-import-hint').textContent = `未能移除暂存：${error.message}`; }
    }
  }
  const retry = event.target.closest('[data-import-retry]');
  if (retry) { try { await importQueue.retry(retry.dataset.importRetry); await refreshDocuments(); } catch (error) { $('#document-import-hint').textContent = error.message; } }
  if (event.target.closest('[data-import-select]')) $('#document-file-input').click();
  const open = event.target.closest('[data-import-open]');
  if (open) { try { await openImportedDocument(Number(open.dataset.importOpen)); $('#document-dialog').close(); } catch (error) { $('#document-import-hint').textContent = error.message; } }
});
$('#import-refresh').addEventListener('click', async () => { try { await importQueue.activate(true); await refreshDocuments(); } catch (error) { $('#document-import-hint').textContent=error.message; } });
$('#import-resume').addEventListener('click', async () => { try { await importQueue.resume(); await refreshDocuments(); } catch (error) { $('#document-import-hint').textContent=error.message; } });
$('#import-clear').addEventListener('click', async () => { try { await importQueue.clearCompleted(); } catch (error) { $('#document-import-hint').textContent=`未能清除导入记录：${error.message}`; } });
window.addEventListener('beforeunload', event => { if (importQueue.hasUnsaved()) { event.preventDefault(); event.returnValue = ''; } });

function bindDocumentFileInput(selector) {
  $(selector).addEventListener("change", async (event) => {
    // FileList is live: resetting the input first would empty it before upload starts.
    const files = [...(event.target.files || [])];
    event.target.value = "";
    await uploadDocumentFiles(files);
  });
}

bindDocumentFileInput("#document-file-input");
bindDocumentFileInput("#document-folder-input");
for (const picker of document.querySelectorAll('.document-file-picker[for]')) {
  picker.addEventListener('keydown', event => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      document.getElementById(picker.htmlFor)?.click();
    }
  });
}

function isSupportedDocumentFile(file) {
  const extension = file?.name?.split(".").pop()?.toLowerCase() || "";
  return ["txt", "docx", "xlsx", "pdf"].includes(extension) && Number(file?.size) <= 10 * 1024 * 1024;
}

async function replaceImportedDocument(documentId, file) {
  if (!isSupportedDocumentFile(file)) {
    showToast("无法替换", "请选择不超过 10MB 的 TXT、DOCX、XLSX 或 PDF 文件");
    return;
  }
  if (state.documentReplacing) return;
  const library = draftVault.library;
  if (!library) { showToast('资料库尚未就绪', '请稍后重试。'); return; }
  state.documentReplacing = true;
  let saved = false;
  try {
    const data = await readFileAsDataUrl(file);
    if (library !== draftVault.library) throw new Error('资料库已改变，请切回原资料库后重试。');
    const result = await request(`/api/documents/${documentId}/file`, {
      method: "PUT",
      headers:{'X-PocketMemory-Library':library},
      body: JSON.stringify({ name: file.name, data_url: data }),
    });
    saved = true;
    showToast(result.reused ? '已保留原记录' : '原件已保存', result.status === 'failed' ? '处理失败，可在导入文件面板中查看原因并重试。' : '可在导入文件面板中查看处理进度。');
    await refreshDocuments();
    await openImportedDocument(documentId, file.name);
  } catch (error) {
    showToast(saved ? '原件已保存，暂未刷新界面' : '替换结果未确认', saved ? '请刷新状态，勿重复创建文件。' : `${error.message} 可重新选择同一文件重试。`);
  } finally { state.documentReplacing = false; }
}

$("#document-replace-input").addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  const documentId = state.documentReplacementId;
  event.target.value = "";
  state.documentReplacementId = null;
  if (file && documentId) await replaceImportedDocument(documentId, file);
});

async function handleDocumentAction(document, action) {
  const headers = {'X-PocketMemory-Library':draftVault.library};
  if (action === "preview") {
    await openImportedDocument(document.id, document.original_name);
    return;
  }
  if (action === "download") {
    window.open(`/api/documents/${document.id}/file?download=1&library=${encodeURIComponent(draftVault.library)}`, "_blank", "noopener");
    return;
  }
  if (action === "reindex") {
    try {
      await request(`/api/documents/${document.id}/reindex`, { method: "POST", body: "{}", headers });
      importQueue.revealDocument(document.id, headers['X-PocketMemory-Library']);
      showToast("已提交", "正在重新提取并建立索引");
      await refreshDocuments();
    } catch (error) { showToast("操作失败", error.message); }
    return;
  }
  if (action === "delete" && await showConfirm(`删除“${document.original_name}”及其索引？`, "删除导入文件", { confirmText: "删除", isDanger: true })) {
    try {
      await request(`/api/documents/${document.id}`, { method: "DELETE", headers });
      await importQueue.forget(document.id, headers['X-PocketMemory-Library']);
      showToast("已删除", document.original_name);
      await refreshDocuments();
    } catch (error) { showToast("删除失败", error.message); }
  }
}

// ---------- 小工具 ----------
$("#tool-input").addEventListener("keydown", (e) => { if (e.key === "Enter") $("#tool-run").click(); });

$("#tool-run").addEventListener("click", async () => {
  const input = $("#tool-input").value.trim();
  if (!input) return;
  const resultEl = $("#tool-result");
  resultEl.className = "tool-result";
  resultEl.textContent = "正在解析意图...";
  try {
    const resp = await fetch("/api/tools", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ input }),
    });
    const data = await resp.json();
    if (data.tool && data.tool !== "none") {
      const r = data.result || {};
      if (r.ok) {
        resultEl.className = "tool-result ok";
        if (data.tool === "set_timer") {
          resultEl.textContent = `已设置倒计时：${formatDuration(r.seconds)} 后提醒${r.message ? "「" + r.message + "」" : ""}`;
        } else if (data.tool === "pomodoro_start") {
          resultEl.textContent = `番茄钟开始：专注 ${r.work_minutes} 分钟，休息 ${r.break_minutes} 分钟`;
        } else if (data.tool === "schedule") {
          const repeatLabels = { none: "", daily: "（每天）", weekdays: "（工作日）", weekly: "（每周）", monthly: "（每月）", quarterly: "（每季度）", yearly: "（每年）" };
          resultEl.textContent = `已添加日历提醒：${formatDateTime(r.due_at)} ${r.message}${repeatLabels[r.repeat] || ""}`;
        } else {
          resultEl.textContent = "工具执行成功";
        }
        $("#tool-input").value = "";
      } else {
        resultEl.className = "tool-result error";
        resultEl.textContent = "执行失败：" + (r.error || "未知错误");
      }
    } else {
      resultEl.className = "tool-result error";
      resultEl.textContent = "没有识别出工具意图" + (data.error ? "：" + data.error : "") + "。试试：5分钟后提醒我开会";
    }
  } catch (err) {
    resultEl.className = "tool-result error";
    resultEl.textContent = "请求失败：" + err.message;
  }
  refreshToolActive();
});

async function refreshToolActive() {
  try {
    const resp = await fetch("/api/tools/timers");
    const data = await resp.json();
    state.activeTimers = data.active_timers || [];
    renderToolActive();
  } catch (err) { /* silent */ }
}

function renderToolActive() {
  const activeEl = $("#tool-active");
  const active = state.activeTimers;
  if (!active.length) {
    activeEl.innerHTML = `<p class="muted tool-empty">暂无活跃计时器。<br>试试输入「5分钟后提醒我开会」</p>`;
    return;
  }
  activeEl.innerHTML = active.map((t) => {
    const total = Math.max(0, t.remaining_seconds);
    const mins = Math.floor(total / 60);
    const secs = Math.floor(total) % 60;
    const label = t.kind === "pomodoro_work" ? "番茄钟·工作" : t.kind === "pomodoro_break" ? "番茄钟·休息" : "倒计时";
    return `<div class="tool-active-item">
      <span>${label} · ${escapeHtml(t.message || "")}</span>
      <span class="remaining">${String(mins).padStart(2,"0")}:${String(secs).padStart(2,"0")}</span>
      <button class="ghost" data-cancel="${escapeHtml(String(t.id))}">取消</button>
    </div>`;
  }).join("");
  activeEl.querySelectorAll("[data-cancel]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      await fetch("/api/tools/timers/cancel", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ timer_id: btn.dataset.cancel }),
      });
      refreshToolActive();
    });
  });
}

// 前端每秒本地递减倒计时，避免 3 秒轮询导致的卡顿
function tickTimers() {
  if (!state.activeTimers.length) return;
  state.activeTimers.forEach((t) => {
    if (t.remaining_seconds > 0) t.remaining_seconds -= 1;
  });
  document.querySelectorAll(".tool-active-item .remaining").forEach((el, i) => {
    const t = state.activeTimers[i];
    if (!t) return;
    const total = Math.max(0, t.remaining_seconds);
    const mins = Math.floor(total / 60);
    const secs = Math.floor(total) % 60;
    el.textContent = `${String(mins).padStart(2,"0")}:${String(secs).padStart(2,"0")}`;
  });
}
setInterval(tickTimers, 1000);

// ---------- Toast 提醒 + 蜂鸣 + 轮询 ----------
let _audioCtx = null;

function playBeep() {
  // 柔和的"叮咚"双音：三角波 + 低音量 + 缓入缓出，替代尖锐蜂鸣
  try {
    if (!_audioCtx) _audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const ctx = _audioCtx;
    const notes = [523.25, 659.25]; // C5 → E5，上行小三度
    notes.forEach((freq, i) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.frequency.value = freq;
      osc.type = "triangle";
      const start = ctx.currentTime + i * 0.35;
      gain.gain.setValueAtTime(0, start);
      gain.gain.linearRampToValueAtTime(0.12, start + 0.08);
      gain.gain.linearRampToValueAtTime(0, start + 0.4);
      osc.start(start);
      osc.stop(start + 0.45);
    });
  } catch (e) { /* AudioContext 不可用 */ }
}

function showToast(title, message, isReminder = false, extraClass = "") {
  const container = isReminder ? $("#reminder-container") : $("#toast-container");
  const toast = document.createElement("div");
  toast.className = `toast${isReminder ? " reminder" : ""}${extraClass ? ` ${extraClass}` : ""}`;
  toast.innerHTML = `
    <div class="toast-title"><span class="toast-icon">${isReminder ? "⏰" : "✓"}</span>${escapeHtml(title)}</div>
    <div class="toast-message">${escapeHtml(message)}</div>`;
  const remove = () => {
    toast.classList.add("hide");
    setTimeout(() => toast.remove(), 300);
  };
  // The report-selection toast sits below header controls, so it stays open
  // long enough to read instead of collapsing under the pointer that opened it.
  if (extraClass !== "report-selection-toast") {
    toast.addEventListener("pointerenter", () => toast.classList.add("is-collapsed"), { once: true });
  }
  toast.addEventListener("click", remove);
  container.appendChild(toast);
  // 提醒类停留更久（12s），普通提示 8s
  setTimeout(remove, isReminder ? 12000 : 8000);
}

// ---------- 图片放大 Lightbox ----------
function openLightbox(src, alt) {
  const overlay = document.createElement("div");
  overlay.className = "lightbox-overlay";
  overlay.innerHTML = `<img src="${escapeHtml(src)}" alt="${escapeHtml(alt || "")}">`;
  overlay.addEventListener("click", () => {
    overlay.classList.add("closing");
    setTimeout(() => overlay.remove(), 200);
  });
  document.addEventListener("keydown", function escClose(e) {
    if (e.key === "Escape") { overlay.click(); document.removeEventListener("keydown", escClose); }
  });
  document.body.appendChild(overlay);
}

// ---------- 自定义确认/提示对话框（替代 confirm/alert） ----------
function showDialog({ title, message, confirmText, cancelText, isDanger }) {
  return new Promise((resolve) => {
    const dlg = document.createElement("dialog");
    dlg.className = "app-dialog";
    dlg.innerHTML = `
      <div class="app-dialog-body">
        <h3>${escapeHtml(title || "提示")}</h3>
        <p>${escapeHtml(message || "")}</p>
      </div>
      <div class="app-dialog-actions">
        ${cancelText !== null ? `<button class="ghost" data-act="cancel">${escapeHtml(cancelText || "取消")}</button>` : ""}
        <button class="${isDanger ? "danger" : ""}" data-act="ok">${escapeHtml(confirmText || "确定")}</button>
      </div>`;
    document.body.appendChild(dlg);
    dlg.showModal();
    const close = (val) => { dlg.close(); dlg.remove(); resolve(val); };
    dlg.querySelector('[data-act="ok"]').addEventListener("click", () => close(true));
    const cancelBtn = dlg.querySelector('[data-act="cancel"]');
    if (cancelBtn) cancelBtn.addEventListener("click", () => close(false));
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); close(false); });
  });
}

function showConfirm(message, title, opts = {}) {
  return showDialog({ title: title || "确认操作", message, confirmText: opts.confirmText, cancelText: opts.cancelText, isDanger: opts.isDanger });
}

function showAlert(message, title) {
  return showDialog({ title: title || "提示", message, confirmText: "知道了", cancelText: null });
}

function showPrompt(message, title, opts = {}) {
  // 简易输入对话框：返回用户输入的字符串，取消返回 null
  return new Promise((resolve) => {
    const overlay = document.createElement("div");
    overlay.className = "dialog-overlay";
    const defaultValue = opts.defaultValue || "";
    overlay.innerHTML = `
      <div class="dialog card">
        <h3>${escapeHtml(title || "输入")}</h3>
        <p class="dialog-message">${escapeHtml(message || "")}</p>
        <input type="text" class="dialog-input" value="${escapeHtml(defaultValue)}" placeholder="${escapeHtml(opts.placeholder || "")}">
        <div class="dialog-actions">
          <button class="ghost" data-dialog-cancel type="button">取消</button>
          <button data-dialog-confirm type="button">确定</button>
        </div>
      </div>`;
    document.body.appendChild(overlay);
    const input = overlay.querySelector(".dialog-input");
    input.focus();
    input.select();
    const close = (value) => { overlay.remove(); resolve(value); };
    overlay.querySelector("[data-dialog-cancel]").addEventListener("click", () => close(null));
    overlay.querySelector("[data-dialog-confirm]").addEventListener("click", () => close(input.value.trim()));
    input.addEventListener("keydown", (e) => {
      if (e.key === "Enter") close(input.value.trim());
      else if (e.key === "Escape") close(null);
    });
    overlay.addEventListener("click", (e) => { if (e.target === overlay) close(null); });
  });
}

// ---------- 历史版本与差异对比 ----------
// 行级 diff：返回 [{type:"same"|"add"|"del", text}] 数组，用于高亮渲染
function diffLines(oldText, newText) {
  const oldLines = String(oldText || "").split("\n");
  const newLines = String(newText || "").split("\n");
  // 最长公共子序列（LCS）DP，O(n*m)。笔记长度通常不大，可接受
  const n = oldLines.length, m = newLines.length;
  const dp = Array.from({ length: n + 1 }, () => new Int32Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = oldLines[i] === newLines[j]
        ? dp[i + 1][j + 1] + 1
        : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const result = [];
  let i = 0, j = 0;
  while (i < n && j < m) {
    if (oldLines[i] === newLines[j]) {
      result.push({ type: "same", text: newLines[j] });
      i++; j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      result.push({ type: "del", text: oldLines[i] });
      i++;
    } else {
      result.push({ type: "add", text: newLines[j] });
      j++;
    }
  }
  while (i < n) { result.push({ type: "del", text: oldLines[i++] }); }
  while (j < m) { result.push({ type: "add", text: newLines[j++] }); }
  return result;
}

function renderDiffHtml(diffResult) {
  return diffResult.map((line) => {
    const cls = line.type === "add" ? "diff-add" : line.type === "del" ? "diff-del" : "diff-same";
    const prefix = line.type === "add" ? "+ " : line.type === "del" ? "- " : "  ";
    return `<div class="${cls}">${escapeHtml(prefix + line.text)}</div>`;
  }).join("");
}

async function showVersionsDialog(noteId) {
  let versions = [];
  let currentNote = null;
  try {
    [versions, currentNote] = await Promise.all([
      request(`/api/notes/${noteId}/versions`),
      request(`/api/notes/${noteId}`),
    ]);
  } catch (e) {
    showToast("加载失败", e.message);
    return;
  }
  if (!versions.length) {
    showAlert("这条笔记还没有历史版本。编辑保存后会自动记录版本。", "历史版本");
    return;
  }
  const dlg = document.createElement("dialog");
  dlg.className = "app-dialog versions-dialog";
  // 当前版本作为虚拟条目放在列表顶部，方便与历史版本对比
  const currentEntry = {
    id: "current",
    note_id: noteId,
    title: currentNote.title,
    content: currentNote.content,
    category: currentNote.category,
    subcategory: currentNote.subcategory,
    tags: (currentNote.tags || []).join(","),
    ocr_text: currentNote.ocr_text || "",
    tab_name: currentNote.tab_name || "",
    created_at: currentNote.updated_at,
    is_current: true,
  };
  const allVersions = [currentEntry, ...versions];
  dlg.innerHTML = `
    <div class="versions-dialog-body">
      <div class="versions-header">
        <h3>历史版本</h3>
        <button class="ghost" data-act="close" type="button">✕</button>
      </div>
      <div class="versions-layout">
        <div class="versions-list" data-role="list"></div>
        <div class="versions-diff" data-role="diff">
          <p class="muted">勾选 1 个版本查看内容或恢复，勾选 2 个版本进行差异对比。</p>
        </div>
      </div>
      <div class="versions-actions">
        <span class="muted versions-hint" data-role="hint"></span>
        <button class="ghost" data-act="restore" type="button" disabled>恢复到此版本</button>
      </div>
    </div>`;
  document.body.appendChild(dlg);
  dlg.showModal();

  const listEl = dlg.querySelector('[data-role="list"]');
  const diffEl = dlg.querySelector('[data-role="diff"]');
  const hintEl = dlg.querySelector('[data-role="hint"]');
  const restoreBtn = dlg.querySelector('[data-act="restore"]');
  let selectedIds = [];

  const formatTime = (ts) => ts ? ts.replace("T", " ").slice(0, 16) : "";
  const labelOf = (v) => v.is_current ? "当前版本" : formatTime(v.created_at);
  const tabLabel = (v) => v.tab_name ? ` · ${escapeHtml(v.tab_name)}` : "";

  const renderList = () => {
    listEl.innerHTML = allVersions.map((v) => {
      const selected = selectedIds.includes(v.id);
      return `<div class="version-item ${selected ? "selected" : ""} ${v.is_current ? "is-current" : ""}"
                data-id="${v.id}" data-role="version">
        <label class="version-check" title="${v.is_current ? '当前版本（可用于对比，不可恢复）' : '勾选后可查看、对比或恢复'}">
          <input type="checkbox" ${selected ? "checked" : ""}>
        </label>
        <span class="version-label">${escapeHtml(labelOf(v))}${tabLabel(v)}</span>
      </div>`;
    }).join("");
  };

  const updateRestoreBtn = () => {
    // 当恰好选中 1 个非当前版本时，启用恢复按钮
    const canRestore = selectedIds.length === 1 && selectedIds[0] !== "current";
    restoreBtn.disabled = !canRestore;
  };

  const renderDiff = () => {
    if (selectedIds.length === 0) {
      diffEl.innerHTML = `<p class="muted">勾选 1 个版本查看内容或恢复，勾选 2 个版本进行差异对比。</p>`;
      return;
    }
    if (selectedIds.length === 1) {
      const v = allVersions.find((x) => x.id === selectedIds[0]);
      diffEl.innerHTML = `<div class="version-detail">
        <h4>${escapeHtml(v.title)}${tabLabel(v)}</h4>
        <div class="version-meta">
          <span>分类: ${escapeHtml(v.category)} / ${escapeHtml(v.subcategory || "—")}</span>
          <span>标签: ${escapeHtml(v.tags || "—")}</span>
        </div>
        <pre class="version-content">${escapeHtml(v.content)}</pre>
      </div>`;
      return;
    }
    // 两个版本对比：按 selectedIds 顺序，前者为旧、后者为新
    const oldV = allVersions.find((x) => x.id === selectedIds[0]);
    const newV = allVersions.find((x) => x.id === selectedIds[1]);
    const contentDiff = diffLines(oldV.content, newV.content);
    diffEl.innerHTML = `<div class="version-detail">
      <h4>差异对比：${escapeHtml(labelOf(oldV))} → ${escapeHtml(labelOf(newV))}${tabLabel(newV)}</h4>
      <div class="diff-section-title">正文</div>
      <div class="diff-block">${renderDiffHtml(contentDiff)}</div>
    </div>`;
  };

  const updateHint = () => {
    if (selectedIds.length === 0) hintEl.textContent = "";
    else if (selectedIds.length === 1) hintEl.textContent = selectedIds[0] === "current" ? "已选中当前版本" : "已选择 1 个版本，可恢复或再选 1 个对比";
    else hintEl.textContent = `已选择 2 个版本进行对比`;
  };

  listEl.addEventListener("click", (e) => {
    const item = e.target.closest("[data-role='version']");
    if (!item) return;
    const id = item.dataset.id;
    const idNum = isNaN(Number(id)) ? id : Number(id);
    const input = item.querySelector('input[type="checkbox"]');
    const willSelect = e.target.matches('input[type="checkbox"]') ? input.checked : !selectedIds.includes(idNum);
    if (willSelect) {
      if (!selectedIds.includes(idNum)) {
        if (selectedIds.length >= 2) selectedIds.shift();
        selectedIds.push(idNum);
      }
    } else {
      selectedIds = selectedIds.filter((x) => x !== idNum);
    }
    renderList();
    renderDiff();
    updateHint();
    updateRestoreBtn();
  });

  restoreBtn.addEventListener("click", async () => {
    if (selectedIds.length !== 1 || selectedIds[0] === "current") return;
    const targetId = selectedIds[0];
    if (!await showConfirm("恢复到此版本？当前内容会被覆盖（已自动保存为新版本，可再次恢复）。", "恢复版本", { confirmText: "恢复" })) return;
    try {
      await request(`/api/versions/${targetId}/restore`, { method: "POST", body: "{}" });
      state.noteEditorSessions.delete(Number(noteId));
      showToast("已恢复", "当前内容已覆盖为历史版本");
      dlg.close();
      await refresh();
    } catch (e) {
      showToast("恢复失败", e.message);
    }
  });

  dlg.querySelector('[data-act="close"]').addEventListener("click", () => dlg.close());
  dlg.addEventListener("close", () => dlg.remove());
  dlg.addEventListener("cancel", (e) => { e.preventDefault(); dlg.close(); });

  renderList();
  updateHint();
}

const NOTIFICATION_ICON = "data:image/svg+xml," + encodeURIComponent(
  "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>" +
  "<rect width='64' height='64' rx='12' fill='#7c9a7d'/>" +
  "<text x='32' y='46' font-size='38' text-anchor='middle'>📓</text>" +
  "</svg>"
);

function notifyReminder(title, message) {
  // 后端已弹系统消息框（带系统信息音，最小化也可见），这里只做应用内视觉补充
  showToast(title, message, true);
  if ("Notification" in window && Notification.permission === "granted") {
    const iconLink = $("#notification-icon");
    const icon = (iconLink && iconLink.href) ? iconLink.href : NOTIFICATION_ICON;
    try { new Notification(title, { body: message, icon }); } catch (e) { /* ignore */ }
  }
}

if ("Notification" in window && Notification.permission === "default") {
  document.addEventListener("click", () => Notification.requestPermission(), { once: true });
}

async function pollTimers() {
  try {
    const resp = await fetch("/api/tools/timers");
    const data = await resp.json();
    const dueTimers = data.due_timers || [];
    const dueSchedules = data.due_schedules || [];
    dueTimers.forEach((t) => {
      const msg = t.message || "时间到了";
      if (t.kind === "pomodoro_work") {
        notifyReminder("🍅 番茄钟·工作结束", `${msg}，专注完成，起来活动一下吧～`);
      } else if (t.kind === "pomodoro_break") {
        notifyReminder("☕ 番茄钟·休息结束", `${msg}，休息好了，继续加油！`);
      } else {
        notifyReminder("⏰ 倒计时到啦！", `${msg}，快去看看吧～`);
      }
    });
    dueSchedules.forEach((s) => {
      const msg = s.message || "提醒时间到了";
      notifyReminder("📅 日历提醒", `${msg}，别忘了哦～`);
    });
    // 有计时器到期时清空结果区，避免残留「已设置倒计时」文本
    if (dueTimers.length || dueSchedules.length) {
      const resultEl = $("#tool-result");
      resultEl.className = "tool-result";
      resultEl.textContent = "";
    }
    refreshToolActive();
  } catch (err) { /* silent */ }
}
setInterval(pollTimers, 3000);
refreshToolActive();

// 最近编辑列表点击：跳转到对应笔记
$("#recent-nav").addEventListener("click", async (event) => {
  const item = event.target.closest("[data-recent-id]");
  if (!item) return;
  const noteId = Number(item.dataset.recentId);
  await jumpToNote(noteId);
});

$("#favorite-nav").addEventListener("click", async (event) => {
  const item = event.target.closest("[data-favorite-id]");
  if (!item) return;
  await jumpToNote(Number(item.dataset.favoriteId));
});

$("#category-nav").addEventListener("click", async (event) => {
  const toggleBtn = event.target.closest("[data-toggle-folder]");
  if (toggleBtn) {
    const fid = Number(toggleBtn.dataset.toggleFolder);
    if (state.expandedFolders.has(fid)) state.expandedFolders.delete(fid);
    else state.expandedFolders.add(fid);
    renderSidebar();
    return;
  }
  const folderBtn = event.target.closest("button[data-folder-id]");
  if (folderBtn) {
    const fid = Number(folderBtn.dataset.folderId);
    state.filter = { folder_id: fid };
    // 点击分类名称时也展开/收起子分类（若有子分类），与点击 ▾/▸ 按钮行为一致
    const row = folderBtn.closest(".folder-row");
    if (row && row.querySelector("[data-toggle-folder]")) {
      if (state.expandedFolders.has(fid)) state.expandedFolders.delete(fid);
      else state.expandedFolders.add(fid);
    }
    await refresh();
    return;
  }
  const button = event.target.closest("button[data-filter]");
  if (button && button.dataset.filter === "all") {
    state.filter = {};
    await refresh();
  }
});

// 右键 folder 弹出菜单
$("#category-nav").addEventListener("contextmenu", (event) => {
  const folderBtn = event.target.closest("button[data-folder-id]");
  if (!folderBtn) return;
  event.preventDefault();
  const folderId = Number(folderBtn.dataset.folderId);
  showFolderContextMenu(event.clientX, event.clientY, folderId);
});

let draggedNoteId = null;
let reorderInFlight = false;

function clearNoteDragState() {
  draggedNoteId = null;
  document.querySelectorAll(".folder-row.drop-target").forEach((row) => row.classList.remove("drop-target"));
  document.querySelectorAll(".result-note.drop-before, .result-note.drop-after").forEach((row) => row.classList.remove("drop-before", "drop-after"));
}

function transferNoteId(event) {
  const raw = event.dataTransfer?.getData("text/plain");
  const noteId = Number.parseInt(raw || "", 10);
  return Number.isInteger(noteId) && noteId > 0 ? noteId : null;
}

$("#timeline").addEventListener("dragstart", (event) => {
  if (event.target.closest(".result-note-actions")) {
    event.preventDefault();
    return;
  }
  const card = event.target.closest("[data-drag-note-id]");
  if (!card || reorderInFlight || !canManuallyReorderNotes()) return;
  draggedNoteId = Number(card.dataset.dragNoteId);
  if (!Number.isInteger(draggedNoteId) || draggedNoteId <= 0) {
    clearNoteDragState();
    return;
  }
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", String(draggedNoteId));
  card.classList.add("dragging");
});
$("#timeline").addEventListener("dragend", (event) => {
  event.target.closest("[data-drag-note-id]")?.classList.remove("dragging");
  clearNoteDragState();
});
// Resolve both card interiors and the gaps between cards from the current pointer.
function noteDropTarget(event, sourceId) {
  const timeline = $("#timeline");
  if (!timeline.contains(event.target)) return null;
  let card = event.target.closest("[data-drag-note-id]");
  if (!card && event.target.closest(".result-note")) return null;
  if (!card) {
    const cards = [...timeline.querySelectorAll("[data-drag-note-id]")];
    card = cards.reduce((nearest, candidate) => {
      const rect = candidate.getBoundingClientRect();
      const distance = Math.abs(event.clientY - (rect.top + rect.height / 2));
      return !nearest || distance < nearest.distance ? { card: candidate, distance } : nearest;
    }, null)?.card;
  }
  if (!card || Number(card.dataset.dragNoteId) === sourceId) return null;
  const source = state.notes.find((note) => Number(note.id) === sourceId);
  const target = state.notes.find((note) => Number(note.id) === Number(card.dataset.dragNoteId));
  if (!source || !target || Boolean(source.pinned) !== Boolean(target.pinned)) return null;
  const rect = card.getBoundingClientRect();
  return { card, after: event.clientY > rect.top + rect.height / 2 };
}

function clearNoteDropIndicator() {
  document.querySelectorAll(".result-note.drop-before, .result-note.drop-after").forEach((item) => item.classList.remove("drop-before", "drop-after"));
}

$("#timeline").addEventListener("dragover", (event) => {
  clearNoteDropIndicator();
  const sourceId = draggedNoteId || transferNoteId(event);
  if (!sourceId || reorderInFlight || !canManuallyReorderNotes()) return;
  const target = noteDropTarget(event, sourceId);
  if (!target) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
  target.card.classList.add(target.after ? "drop-after" : "drop-before");
});
$("#timeline").addEventListener("drop", async (event) => {
  const sourceId = draggedNoteId || transferNoteId(event);
  const target = sourceId ? noteDropTarget(event, sourceId) : null;
  if (!target || reorderInFlight || !canManuallyReorderNotes()) {
    clearNoteDropIndicator();
    return;
  }
  event.preventDefault();
  event.stopPropagation();
  clearNoteDropIndicator();
  reorderInFlight = true;
  try {
    await request("/api/notes/reorder", {
      method: "POST",
      body: JSON.stringify({ note_id: sourceId, target_note_id: Number(target.card.dataset.dragNoteId), after: target.after }),
    });
    state.resultSortDirection = "manual";
    renderResultSort();
    showToast("顺序已调整", "已按手动顺序显示并保存");
    await refresh();
  } catch (err) {
    showToast("调整失败", err.message);
  } finally {
    reorderInFlight = false;
    clearNoteDragState();
  }
});
$("#category-nav").addEventListener("dragover", (event) => {
  const row = event.target.closest("[data-drop-folder-id]");
  if (!row) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "move";
  document.querySelectorAll(".folder-row.drop-target").forEach((item) => {
    if (item !== row) item.classList.remove("drop-target");
  });
  row.classList.add("drop-target");
});
$("#category-nav").addEventListener("dragleave", (event) => {
  const row = event.target.closest("[data-drop-folder-id]");
  if (row && !row.contains(event.relatedTarget)) row.classList.remove("drop-target");
});
$("#category-nav").addEventListener("drop", async (event) => {
  const row = event.target.closest("[data-drop-folder-id]");
  if (!row) return;
  event.preventDefault();
  row.classList.remove("drop-target");
  const noteId = draggedNoteId || Number(event.dataTransfer.getData("text/plain"));
  const folderId = Number(row.dataset.dropFolderId);
  if (!noteId || !folderId) return;
  const folder = findFolderById(state.folders, folderId);
  try {
    await request(`/api/notes/${noteId}`, {
      method: "PUT",
      body: JSON.stringify({ folder_id: folderId }),
    });
    showToast("已归类", `已移动到“${folder?.name || "目标文件夹"}”`);
    await refresh();
  } catch (err) {
    showToast("移动失败", err.message);
  }
});

function showInlineFolderInput(parentId = null) {
  document.querySelectorAll(".folder-inline-create").forEach((item) => item.remove());
  const slot = parentId == null
    ? $("#new-folder-inline")
    : document.querySelector(`.folder-node[data-folder-id="${parentId}"]`);
  if (!slot) return;

  const form = document.createElement("form");
  form.className = "folder-inline-create";
  form.innerHTML = `
    <input type="text" maxlength="60" placeholder="输入分区名称" aria-label="分区名称" autocomplete="off">
    <button type="submit" class="ghost" title="创建分区">确定</button>
    <button type="button" class="ghost" data-cancel-folder title="取消">取消</button>`;
  if (parentId == null) slot.replaceChildren(form);
  else slot.insertBefore(form, slot.querySelector(".folder-children"));

  const input = form.querySelector("input");
  const close = () => form.remove();
  form.querySelector("[data-cancel-folder]").addEventListener("click", close);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const name = input.value.trim();
    if (!name) {
      input.focus();
      return;
    }
    const submit = form.querySelector("button[type=submit]");
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      await request("/api/folders", { method: "POST", body: JSON.stringify({ parent_id: parentId, name }) });
      if (parentId != null) state.expandedFolders.add(parentId);
    } catch (error) {
      submit.disabled = false;
      showToast("创建失败", error.message);
      return;
    }
    close();
    try { await refresh(); }
    catch (error) { showToast("分区已创建，列表刷新失败", error.message); }
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    }
  });
  input.focus();
}

$("#new-folder-btn").addEventListener("click", async () => {
  showInlineFolderInput(null);
});

$("#tag-nav").addEventListener("click", async (event) => {
  const button = event.target.closest("button[data-tag]");
  if (!button) return;
  state.filter = { tag: button.dataset.tag };
  await refresh();
});

$("#tag-manager-button")?.addEventListener("click", (event) => {
  event.preventDefault();
  event.stopPropagation();
  openTagManager();
});

$("#tag-manager-close")?.addEventListener("click", () => $("#tag-manager-dialog")?.close());

$("#tag-governance-content")?.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-tag-from][data-tag-to]");
  if (!button) return;
  const source = button.dataset.tagFrom;
  const target = button.dataset.tagTo;
  if (!await showConfirm(`将标签 #${source} 合并到 #${target}？`, "合并标签", { confirmText: "合并" })) return;
  try {
    const result = await request("/api/tags/merge", {
      method: "POST",
      body: JSON.stringify({ from: source, to: target }),
    });
    showToast("已合并标签", `更新了 ${result.affected_notes} 篇笔记`);
    await Promise.all([refresh(), openTagManager()]);
  } catch (error) {
    showToast("合并失败", error.message);
  }
});

$("#clear-filter").addEventListener("click", async () => {
  state.filter = {};
  await refresh();
});

document.querySelectorAll(".result-scope-button").forEach((button) => {
  button.addEventListener("click", () => {
    state.resultScope = button.dataset.resultScope || "note";
    document.querySelectorAll(".result-scope-button").forEach((item) => {
      item.classList.toggle("active", item === button);
    });
    renderTimeline();
  });
});

function renderResultSort() {
  const mode = state.resultSortDirection;
  const button = $("#result-sort");
  button.textContent = mode === "manual" ? "手动顺序" : `按更新时间 ${mode === "asc" ? "↑" : "↓"}`;
  button.title = mode === "manual" ? "拖动笔记调整顺序；点击按更新时间降序排列"
    : mode === "desc" ? "当前按更新时间降序；点击切换升序" : "当前按更新时间升序；点击恢复手动顺序";
}

$("#result-sort").addEventListener("click", () => {
  const modes = ["manual", "desc", "asc"];
  state.resultSortDirection = modes[(modes.indexOf(state.resultSortDirection) + 1) % modes.length];
  renderResultSort();
  renderTimeline();
});

function rememberEditorSelection() {
  const selection = window.getSelection();
  if (!selection?.rangeCount) return;
  const range = selection.getRangeAt(0);
  const container = range.commonAncestorContainer.nodeType === Node.ELEMENT_NODE
    ? range.commonAncestorContainer
    : range.commonAncestorContainer.parentElement;
  const editor = container?.closest?.(".note-content.editable");
  if (editor) state.editorSelection = range.cloneRange();
}

function restoreEditorSelection(editor) {
  const range = state.editorSelection;
  const container = range && (range.commonAncestorContainer.nodeType === Node.ELEMENT_NODE
    ? range.commonAncestorContainer
    : range.commonAncestorContainer.parentElement);
  editor.focus({ preventScroll: true });
  if (!range || !container || !editor.contains(container)) return;
  const selection = window.getSelection();
  selection.removeAllRanges();
  selection.addRange(range);
}

function applyEditorCommand(editor, command, value = null) {
  restoreEditorSelection(editor);
  document.execCommand(command, false, value);
  rememberEditorSelection();
  editor.dispatchEvent(new Event("input", { bubbles: true }));
}

document.addEventListener("selectionchange", rememberEditorSelection);
document.addEventListener("pointerdown", (event) => {
  if (event.target.closest(".editor-toolbar")) rememberEditorSelection();
}, true);

document.addEventListener("mousedown", (event) => {
  if (event.target.closest(".editor-tool, .editor-color-swatch")) event.preventDefault();
});

document.addEventListener("click", (event) => {
  const tool = event.target.closest(".editor-tool, .editor-color-swatch");
  if (!tool) return;
  const editor = $("#editor-dock-content .note-content.editable");
  if (!editor || editor.getAttribute("contenteditable") !== "true") return;
  if (tool.dataset.editorColor) {
    if (!window.PMColorPalette?.open) return;
    rememberEditorSelection();
    const selection = state.editorSelection?.cloneRange();
    const highlight = tool.dataset.editorColor === "hiliteColor";
    window.PMColorPalette.open({
      trigger: tool,
      title: highlight ? "文字背景颜色" : "文字颜色",
      value: document.queryCommandValue(tool.dataset.editorColor) || tool.dataset.colorValue,
      defaultValue: highlight ? "#fff3a6" : "#1f2f2d",
      kind: highlight ? "highlight" : "text",
      onPick: (color) => {
        if (!editor.isConnected || editor.getAttribute("contenteditable") !== "true"
          || $("#editor-dock-content .note-content.editable") !== editor) return;
        if (selection) state.editorSelection = selection;
        tool.dataset.colorValue = color;
        tool.style.setProperty("--editor-picked-color", color);
        applyEditorCommand(editor, tool.dataset.editorColor, color);
      },
    });
    return;
  }
  applyEditorCommand(editor, tool.dataset.editorCommand, tool.dataset.editorValue || null);
});

document.addEventListener("change", (event) => {
  const select = event.target.closest(".editor-format-select");
  if (!select) return;
  const editor = $("#editor-dock-content .note-content.editable");
  if (!editor || editor.getAttribute("contenteditable") !== "true") return;
  applyEditorCommand(editor, "formatBlock", `<${select.value}>`);
});

$("#stats-panel").addEventListener("click", async (event) => {
  const item = event.target.closest(".stat-item[data-since]");
  if (!item) return;
  const since = item.dataset.since;
  // 再次点击同一筛选则取消
  if (state.filter.since === since) {
    delete state.filter.since;
  } else {
    state.filter = { since };
    $("#search").value = "";
    $("#search-clear").classList.add("hidden");
  }
  await refresh();
});

async function handleNoteInteraction(event) {
  const draftAction = event.target.closest("[data-action='save-new-note'], [data-action='cancel-new-note'], [data-action='remove-new-note-attachment']");
  if (draftAction) {
    if (draftAction.dataset.action === "save-new-note") await saveNewNote();
    else if (draftAction.dataset.action === "cancel-new-note") await cancelNewNote();
    else {
      state.imageDataUrl = null;
      state.imageName = null;
      renderEditorDock();
    }
    return;
  }
  const reportSource = event.target.closest("[data-report-source-id]");
  if (reportSource) {
    toggleReportSource(reportSource.dataset.reportSourceKind, Number(reportSource.dataset.reportSourceId));
    renderTimeline();
    return;
  }
  const documentAction = event.target.closest("[data-document-card-action]");
  if (documentAction) {
    const documentId = Number(documentAction.dataset.documentId);
    const document = state.documents.find((item) => item.id === documentId)
      || state.searchDocuments.find((item) => item.id === documentId);
    if (documentAction.dataset.documentCardAction === "preview") {
      await openImportedDocument(documentId, document?.original_name, {
        chunkId: Number(documentAction.dataset.documentChunkId) || null,
        evidence: documentAction.dataset.documentEvidence || "",
        searchQuery: documentAction.dataset.documentSearchQuery || "",
        openedFromSearch: true,
      });
    } else if (document) {
      await handleDocumentAction(document, documentAction.dataset.documentCardAction);
    }
    return;
  }
  const resultSelect = event.target.closest("[data-action='select-note']");
  if (resultSelect) {
    if (!await prepareEditorNavigation()) return;
    state.selectedNoteId = Number(resultSelect.dataset.id);
    rememberAskEditorNote(state.selectedNoteId);
    renderTimeline();
    switchPane("editor-pane");
    const tabId = Number(resultSelect.dataset.resultTabId) || null;
    if (tabId && tabId !== state.selectedNoteId) {
      const tabsBar = document.querySelector(`.note-tabs-bar[data-note-id="${state.selectedNoteId}"]`);
      if (tabsBar) {
        await loadTabsBar(state.selectedNoteId, tabsBar);
        await switchTab(state.selectedNoteId, tabId, { tabsBar });
      }
    }
    return;
  }
  const title = event.target.closest("[data-action='edit-title']");
  if (title) { if (title.closest(".note")?.classList.contains("is-editing")) makeTitleEditable(title); return; }
  const removeTag = event.target.closest("[data-action='remove-tag']");
  if (removeTag) {
    try {
      await request(`/api/notes/${Number(removeTag.dataset.id)}/tags/remove`, {
        method: "POST",
        body: JSON.stringify({ tag: removeTag.dataset.tag }),
      });
      showToast("已删除", `标签“${removeTag.dataset.tag}”不会被自动加回`);
      await refresh();
    } catch (err) {
      showToast("删除失败", err.message);
    }
    return;
  }
  // 分类 chip 内联编辑（点击大分类/小分类直接编辑）
  const catChip = event.target.closest("[data-action='edit-category']");
  if (catChip) { if (catChip.closest(".note")?.classList.contains("is-editing")) makeCategoryEditable(catChip); return; }
  // 标签 chip 内联编辑
  const tagChip = event.target.closest("[data-action='edit-tag']");
  if (tagChip) { if (tagChip.closest(".note")?.classList.contains("is-editing")) makeTagEditable(tagChip); return; }
  // wiki-link 跳转已由 document 级监听统一处理，这里跳过
  if (event.target.closest(".wiki-link")) return;
  const button = event.target.closest("button[data-action]");
  if (!button) return;
  const menu = button.closest(".note-more-menu");
  if (menu) menu.open = false;
  if (button.dataset.action === "toggle-note-edit") {
    await toggleNoteEditing();
    return;
  }
  if (button.dataset.action === "retry-note-save") {
    await saveCurrentEditor();
    return;
  }
  if (button.dataset.action === "scroll-editor-top") {
    const editor = $("#editor-dock-content");
    editor?.scrollTo({ top: 0, behavior: "smooth" });
    return;
  }
  const noteId = Number(button.dataset.id);
  let note = state.notes.find((item) => item.id === noteId)
    || (state.allNotes || []).find((item) => item.id === noteId);
  if (!note) {
    // 笔记可能通过 openDoc 打开，不在 state 列表中，按需获取
    try { note = await request(`/api/notes/${noteId}`); } catch (e) { return; }
  }
  if (!note) return;
  if (button.dataset.action === "delete") {
    if (!await showConfirm(`删除"${note.title}"？`, "删除笔记", { confirmText: "删除", isDanger: true })) return;
    if (!await flushPendingContentSaves()) return;
    try {
      await request(`/api/notes/${note.id}`, { method: "DELETE" });
      if (Number(state.askCurrentNote?.id) === Number(note.parent_note_id || note.id)) rememberAskCurrentNote(null);
      if (Number(state.askEditorNote?.id) === Number(note.parent_note_id || note.id)) state.askEditorNote = null;
      const removedIds = new Set([Number(note.id), state.editorActiveTabs.get(Number(note.id))]);
      for (const id of removedIds) state.noteEditorSessions.delete(id);
      state.editorActiveTabs.delete(Number(note.id));
      showToast("已删除", note.title);
      await refresh();
    } catch (err) {
      showToast("删除失败", err.message);
    }
  } else if (button.dataset.action === "ocr") {
    try {
      await request(`/api/notes/${note.id}/ocr`, { method: "POST", body: "{}" });
      showToast("已提交", "正在重新识别图片文字");
      await refresh();
    } catch (err) {
      showToast("操作失败", err.message);
    }
  } else if (button.dataset.action === "intelligence") {
    if (!await flushPendingContentSaves()) return;
    try {
      await request(`/api/notes/${note.id}/intelligence`, { method: "POST", body: "{}" });
      showToast("已提交", "正在重新整理笔记");
      await refresh();
    } catch (err) {
      showToast("操作失败", err.message);
    }
  } else if (button.dataset.action === "pin") {
    try {
      const result = await request(`/api/notes/${note.id}/pin`, { method: "POST", body: "{}" });
      showToast(result.pinned ? "已置顶" : "已取消置顶", note.title);
      await refresh();
    } catch (err) {
      showToast("操作失败", err.message);
    }
  } else if (button.dataset.action === "favorite") {
    try {
      const result = await request(`/api/notes/${note.id}/favorite`, { method: "POST", body: "{}" });
      showToast(result.favorite ? "已收藏" : "已取消收藏", note.title);
      await refresh();
    } catch (err) {
      showToast("操作失败", err.message);
    }
  } else if (button.dataset.action === "toggle-ocr") {
    const noteEl = button.closest(".note");
    const ocrContent = noteEl?.querySelector(".ocr-content");
    if (!ocrContent) return;
    if (ocrContent.hasAttribute("hidden")) {
      ocrContent.removeAttribute("hidden");
      button.textContent = "折叠OCR内容";
    } else {
      ocrContent.setAttribute("hidden", "");
      button.textContent = "展开OCR内容";
    }
  } else if (button.dataset.action === "versions") {
    if (!await flushPendingContentSaves()) return;
    showVersionsDialog(Number(button.dataset.id));
  }
}

$("#timeline").addEventListener("click", handleNoteInteraction);
$("#editor-dock-content").addEventListener("click", handleNoteInteraction);

document.addEventListener("click", (event) => {
  document.querySelectorAll(".note-more-menu[open]").forEach((menu) => {
    if (!menu.contains(event.target)) menu.open = false;
  });
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const menu = document.querySelector(".note-more-menu[open]");
  if (!menu) return;
  menu.open = false;
  menu.querySelector("summary")?.focus();
  event.preventDefault();
  event.stopImmediatePropagation();
});

// 点击笔记正文时折叠 OCR 内容（避免正文与 OCR 同时占据视觉焦点）
document.addEventListener("click", (event) => {
  const content = event.target.closest(".note-content.editable");
  if (!content) return;
  const noteEl = content.closest(".note");
  if (!noteEl) return;
  const ocrContent = noteEl.querySelector(".ocr-content");
  if (ocrContent && !ocrContent.hasAttribute("hidden")) {
    ocrContent.setAttribute("hidden", "");
    const toggleBtn = noteEl.querySelector('[data-action="toggle-ocr"]');
    if (toggleBtn) toggleBtn.textContent = "展开OCR内容";
  }
});

// 编辑器内的全文默认展开；保留悬停展开，便于小屏幕的紧凑查看。
$("#editor-dock-content").addEventListener("mouseover", (event) => {
  const noteEl = event.target.closest(".note");
  if (!noteEl) return;
  const detail = noteEl.querySelector("details.note-detail");
  if (detail && !detail.open) detail.setAttribute("open", "");
  // 收起其他未在编辑中的笔记详情，避免同时展开多篇造成视觉拥挤
  document.querySelectorAll("#editor-dock-content .note").forEach((el) => {
    if (el === noteEl) return;
    const d = el.querySelector("details.note-detail");
    if (d && d.open && !el.querySelector(".note-content.editable[data-editing]")) {
      d.removeAttribute("open");
    }
  });
});

/* ---- 页签功能 ---- */
async function loadTabsBar(noteId, scopedTabsBar = null) {
  const tabsBar = scopedTabsBar || document.querySelector(`.note-tabs-bar[data-note-id="${noteId}"]`);
  if (!tabsBar || tabsBar.dataset.loaded === "1") return;
  tabsBar.dataset.loaded = "1";
  try {
    const tabs = await request(`/api/notes/${noteId}/tabs`);
    renderTabsBar(tabsBar, tabs, Number(tabsBar.dataset.activeTab));
  } catch (e) { /* ignore */ }
}

function renderTabsBar(tabsBar, tabs, activeId) {
  if (!tabsBar) return;
  // 编辑器始终提供新增入口；参考文档只读预览只保留切换入口。
  const noteId = Number(tabsBar.dataset.noteId);
  const isReference = Boolean(tabsBar.closest(".reference-note"));
  const chips = tabs.map((tab, index) => {
    const isActive = tab.id === activeId;
    const displayName = tab.tab_name || `页签${index + 1}`;
    const color = tabColor(displayName);
    return `<button class="tab-chip ${isActive ? "active" : ""}" data-tab-id="${tab.id}" aria-selected="${isActive}" style="--tab-color:${color}" title="${escapeHtml(displayName)}">
      <span class="tab-dot" style="background:${color}"></span>
      <span class="tab-label" data-tab-id="${tab.id}" data-tab-name="${escapeHtml(displayName)}">${escapeHtml(displayName)}</span>
    </button>`;
  }).join("");
  const addButton = isReference ? "" : `<button class="tab-add-btn" data-action="add-tab-inline" data-note-id="${noteId}" type="button" aria-label="新增页签" title="新增页签：将同一主题拆分为背景、方案、行动项等独立内容"><span class="tab-add-icon" aria-hidden="true">+</span><span class="tab-add-label">新增页签</span></button>`;
  tabsBar.innerHTML = `${chips}${addButton}`;
}

async function switchTab(noteId, tabId, { focusEditor = false, highlightTerms = [], citationEvidence = "", noteSpans = null, sourcePreview = false, previewIsCurrent = null, tabsBar: scopedTabsBar = null, updateAskScope = true } = {}) {
  const tabsBar = scopedTabsBar || document.querySelector(`.note-tabs-bar[data-note-id="${noteId}"]`);
  const noteEl = tabsBar?.closest(".note");
  if (!noteEl) return;
  const isReference = noteEl.classList.contains("reference-note");
  // Keep the original preview identity through manual tab navigation. Equal
  // text in a different tab must never become a replacement location.
  sourcePreview = isReference && (sourcePreview || Array.isArray(tabsBar.sourcePreviewSpans));
  const isUncitedSiblingTab = Boolean(
    isReference && !sourcePreview && tabsBar.referenceTargetTabId && Number(tabId) !== Number(tabsBar.referenceTargetTabId)
  );
  if (sourcePreview) {
    noteSpans = Array.isArray(noteSpans) ? noteSpans : (tabsBar.sourcePreviewSpans || []);
    tabsBar.sourcePreviewSpans = noteSpans;
    highlightTerms = [];
  } else if (isReference && Array.isArray(tabsBar.referenceNoteSpans)) {
    noteSpans = Array.isArray(noteSpans) ? noteSpans : tabsBar.referenceNoteSpans;
    highlightTerms = [];
  } else if (isReference && tabsBar.referenceTargetTabId && Number(tabId) === Number(tabsBar.referenceTargetTabId)) {
    highlightTerms = highlightTerms.length ? highlightTerms : (tabsBar.referenceHighlightTerms || []);
    citationEvidence = citationEvidence || (tabsBar.referenceCitationEvidence || "");
  }
  if (!isReference && !await prepareEditorNavigation()) return false;
  const loadToken = String(Number(tabsBar.dataset.loadToken || 0) + 1);
  tabsBar.dataset.loadToken = loadToken;
  try {
    const tabNote = await request(`/api/notes/${tabId}`);
    const citationSpans = Array.isArray(noteSpans) ? await validatedNoteCitationSpans(tabNote, noteSpans) : null;
    if (!tabsBar.isConnected || tabsBar.dataset.loadToken !== loadToken || (previewIsCurrent && !previewIsCurrent())) return false;
    if (updateAskScope) rememberAskCurrentNote(tabNote, isReference ? 'reference' : 'editor');
    const contentEl = noteEl.querySelector(".note-tab-content");
    tabsBar.dataset.activeTab = tabId;
    contentEl.dataset.activeTab = tabId;
    contentEl.innerHTML = isReference
      ? renderReferenceBody(tabNote, highlightTerms, citationEvidence, citationSpans, sourcePreview, isUncitedSiblingTab)
      : renderNoteBody(tabNote, highlightTerms);
    if (!isReference) {
      state.draftNoteSources.set(Number(tabId), tabNote);
      state.editorActiveTabs.set(Number(noteId), Number(tabId));
      const content = contentEl.querySelector(".note-content[data-note-id]");
      const existing = state.noteEditorSessions.get(Number(tabId));
      if (existing && !existing.editing && existing.status === "saved") state.noteEditorSessions.delete(Number(tabId));
      if (focusEditor) {
        const session = noteEditorSession(content);
        session.editing = true;
        content.querySelector(".note-empty-body")?.remove();
      }
      paintEditorState(content);
      state.editorSelection = null;
    }
    // 折叠状态下，更新 excerpt 预览为当前页签内容
    const detail = noteEl.querySelector("details.note-detail");
    if (detail && !detail.hasAttribute("open")) {
      const excerptEl = noteEl.querySelector(".note-excerpt");
      if (excerptEl) {
        const preview = excerpt(tabNote.content || tabNote.ocr_text || "", 200);
        if (preview) {
          excerptEl.innerHTML = renderWikiLinks(preview);
        }
      }
    }
    // 更新页签高亮
    const tabs = await request(`/api/notes/${noteId}/tabs`);
    if (!tabsBar.isConnected || tabsBar.dataset.loadToken !== loadToken || (previewIsCurrent && !previewIsCurrent())) return false;
    renderTabsBar(tabsBar, tabs, tabId);
    if (focusEditor && !isReference) {
      requestAnimationFrame(() => contentEl.querySelector(".note-content.editable")?.focus());
    }
    if (highlightTerms.length || citationSpans?.length) scrollToCitation(contentEl);
    return true;
  } catch (e) {
    if (previewIsCurrent && !previewIsCurrent()) return false;
    showToast("切换失败", e.message);
  }
}

async function addTab(parentNoteId, scopedTabsBar = null) {
  if (!await flushPendingContentSaves()) return;
    // 统一以页签编号命名，主笔记是页签1。
  try {
    // 查询现有页签数决定编号
    const tabs = await request(`/api/notes/${parentNoteId}/tabs`);
    const n = tabs.length;
    const name = `页签${n + 1}`;
    const tab = await request(`/api/notes/${parentNoteId}/tabs`, {
      method: "POST",
      body: JSON.stringify({ tab_name: name, content: "" }),
    });
    showToast("已创建页签", name);
    // 重新加载页签栏并切换到新页签（新页签正文可编辑）
    const tabsBar = scopedTabsBar || document.querySelector(`.note-tabs-bar[data-note-id="${parentNoteId}"]`);
    if (tabsBar) {
      tabsBar.dataset.loaded = "0";
      tabsBar.dataset.activeTab = tab.id;
      await loadTabsBar(parentNoteId, tabsBar);
      await switchTab(parentNoteId, tab.id, { focusEditor: true, tabsBar });
    }
  } catch (e) {
    showToast("创建失败", e.message);
  }
}

async function deleteTab(tabId) {
  if (!await showConfirm("删除该页签？", "删除页签", { isDanger: true })) return;
  if (!await flushPendingContentSaves()) return;
  try {
    await request(`/api/notes/${tabId}`, { method: "DELETE" });
    state.noteEditorSessions.delete(Number(tabId));
    for (const [parentId, activeId] of state.editorActiveTabs) {
      if (activeId === Number(tabId)) state.editorActiveTabs.delete(parentId);
    }
    showToast("已删除页签", "");
    await refresh();
  } catch (e) {
    showToast("删除失败", e.message);
  }
}

// 页签栏事件委托：点击切换、+ 号新建、右键菜单、双击重命名
let tabClickTimer = null;
document.addEventListener("click", (event) => {
  // + 按钮：直接新建页签
  const addBtn = event.target.closest("[data-action='add-tab-inline']");
  if (addBtn) {
    event.stopPropagation();
    addTab(Number(addBtn.dataset.noteId), addBtn.closest(".note-tabs-bar"));
    return;
  }
  const tabChip = event.target.closest(".tab-chip");
  if (!tabChip) return;
  const tabsBar = tabChip.closest(".note-tabs-bar");
  if (!tabsBar) return;
  const noteId = Number(tabsBar.dataset.noteId);
  const tabId = Number(tabChip.dataset.tabId);
  // 点击 tab-label 时延迟切换，给 dblclick 重命名留出取消时间
  if (event.target.closest(".tab-label")) {
    clearTimeout(tabClickTimer);
    tabClickTimer = setTimeout(() => switchTab(noteId, tabId, { tabsBar }), 220);
    return;
  }
  switchTab(noteId, tabId, { tabsBar });
});

// 双击页签名重命名（内联编辑）
document.addEventListener("dblclick", (event) => {
  const label = event.target.closest(".tab-label");
  if (!label) return;
  if (label.closest(".reference-note")) return;
  event.preventDefault();
  clearTimeout(tabClickTimer); // 取消延迟的 switchTab，避免输入框被刷新掉
  const tabId = Number(label.dataset.tabId);
  const oldName = label.dataset.tabName || label.textContent.replace(/^>/, "");
  makeTabLabelEditable(label, tabId, oldName);
});

function makeTabLabelEditable(label, tabId, oldName, restoredName = null) {
  const input = document.createElement("input");
  input.type = "text";
  input.value = restoredName ?? oldName;
  const renameKey = draftKey(tabId, 'tab_name');
  input.dataset.draftRename = renameKey;
  const original = state.draftNoteSources.get(Number(tabId)) || state.allNotes.find(n => Number(n.id) === Number(tabId));
  const captureName = () => {
    if (!original) return;
    if (input.value === oldName) void draftVault.close(renameKey);
    else draftVault.capture(renameKey, draftPayload(original, input.value, 'tab_name'));
  };
  input.addEventListener('input', captureName);
  if (restoredName !== null) captureName();
  input.className = "tab-rename-input";
  input.style.width = Math.max(60, oldName.length * 12) + "px";
  label.replaceWith(input);
  input.focus();
  input.select();
  let done = false;
  const finish = async (commit) => {
    if (done) return;
    done = true;
    const newName = input.value.trim();
    if (!commit || !newName || newName === oldName) {
      void draftVault.close(renameKey);
      // 取消：还原 label
      const newLabel = document.createElement("span");
      newLabel.className = "tab-label";
      newLabel.dataset.tabId = tabId;
      newLabel.dataset.tabName = oldName;
      newLabel.textContent = oldName;
      input.replaceWith(newLabel);
      return;
    }
    try {
      captureName();
      input.disabled = true;
      state.renameSaving += 1;
      const current = await request(`/api/notes/${tabId}`);
      await request(`/api/notes/${tabId}`, {
        method: "PUT",
        body: JSON.stringify({ tab_name: newName, title: newName }),
      });
      showToast("已重命名", newName);
      void draftVault.close(renameKey);
      await refresh();
    } catch (e) {
      showToast("重命名失败", e.message);
      await refresh();
    } finally {
      state.renameSaving = Math.max(0, state.renameSaving - 1);
    }
  };
  input.addEventListener("blur", () => finish(true));
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); input.blur(); }
    else if (e.key === "Escape") { e.preventDefault(); finish(false); }
  });
}

// Focus changes never end explicit editing or reset the saved baseline.
document.addEventListener("compositionstart", (event) => {
  const content = event.target.closest(".note-content.editable[data-note-id]");
  if (!content || content.getAttribute("contenteditable") !== "true") return;
  const session = noteEditorSession(content);
  session.composing = true;
  clearEditorAutosave(session);
});
document.addEventListener("compositionend", (event) => {
  const content = event.target.closest(".note-content.editable[data-note-id]");
  if (!content || content.getAttribute("contenteditable") !== "true") return;
  const session = noteEditorSession(content);
  session.composing = false;
  captureEditorDraft(content);
  scheduleEditorAutosave(content, session);
  paintEditorState(content);
});
document.addEventListener("input", (event) => {
  const content = event.target.closest(".note-content.editable");
  if (!content || content.getAttribute("contenteditable") !== "true") return;
  if (content.dataset.draft === "1") {
    syncNewNoteDraftFromDom();
    return;
  }
  const session = captureEditorDraft(content);
  if (event.isComposing) {
    session.composing = true;
    clearEditorAutosave(session);
  } else scheduleEditorAutosave(content, session);
  paintEditorState(content);
});
document.addEventListener("blur", (event) => {
  const content = event.target.closest(".note-content.editable");
  if (!content) return;
  if (content.dataset.draft === "1") syncNewNoteDraftFromDom();
  else saveEditorContent(content, { retryFailed: false });
}, true);

document.addEventListener("focus", (event) => {
  const content = event.target.closest(".note-content.editable");
  if (!content) return;
  content.dataset.editing = "1";
  if (content.dataset.draft !== "1") noteEditorSession(content);
}, true);
document.addEventListener("focusout", (event) => {
  const content = event.target.closest(".note-content.editable");
  if (!content) return;
  delete content.dataset.editing;
}, true);

// details 展开时懒加载页签内容（页签栏已在 details 外部，始终可见）
document.addEventListener("toggle", (event) => {
  const detail = event.target.closest("details.note-detail");
  if (!detail || !detail.open) return;
  // 如果 details 内有未加载的页签内容，可在此补充加载逻辑
}, true);

document.addEventListener("contextmenu", (event) => {
  const tabChip = event.target.closest(".tab-chip");
  if (!tabChip || tabChip.closest(".reference-note")) return;
  event.preventDefault();
  const tabId = Number(tabChip.dataset.tabId);
  const label = tabChip.querySelector(".tab-label")?.textContent || "";
  showTabContextMenu(event.clientX, event.clientY, tabId, label);
});

function showTabContextMenu(x, y, tabId, currentName) {
  document.querySelectorAll(".context-menu").forEach((m) => m.remove());
  const menu = document.createElement("div");
  menu.className = "context-menu card";
  menu.style.left = x + "px";
  menu.style.top = y + "px";
  menu.innerHTML = `
    <button class="context-item danger" data-tab-action="delete" type="button">${tablerIcon("trash", "editor-control-icon")} 删除页签</button>`;
  document.body.appendChild(menu);
  menu.addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-tab-action]");
    if (!btn) return;
    const action = btn.dataset.tabAction;
    menu.remove();
    if (action === "delete") await deleteTab(tabId);
  });
  setTimeout(() => {
    document.addEventListener("click", function close() {
      menu.remove();
      document.removeEventListener("click", close);
    }, { once: true });
  }, 0);
}

document.addEventListener("paste", async (event) => {
  const image = [...event.clipboardData.items].find((item) => item.type.startsWith("image/"));
  if (image) {
    event.preventDefault();
    if (state.newNoteSaving) return;
    if (!state.newNoteDraft) await beginNewNote(null, { keepAttachment: true });
    const targetDraft = state.newNoteDraft, epoch = draftVault.epoch;
    if (!targetDraft) return;
    const file = image.getAsFile();
    if (!file) return;
    const reader = new FileReader();
    state.pendingAttachmentReads += 1;
    reader.onloadend = () => { state.pendingAttachmentReads = Math.max(0, state.pendingAttachmentReads - 1); };
    reader.onload = () => {
      if (epoch !== draftVault.epoch || state.newNoteDraft !== targetDraft || state.newNoteSaving) return;
      state.imageDataUrl = reader.result;
      state.imageName = file.name || "clipboard.png";
      // 粘贴截图同样进入右侧新建草稿，避免再回到中栏的小录入条。
      syncNewNoteDraftFromDom();
      renderEditorDock();
      showToast("截图已附加", "保存时写入图片目录");
    };
    reader.readAsDataURL(file);
    return;
  }
  const textarea = $("#inline-content");
  if (event.target !== textarea) return;
  const markdown = tableToMarkdown(event.clipboardData.getData("text/plain"));
  if (!markdown) return;
  event.preventDefault();
  insertAtCursor(textarea, markdown);
});

// 设置面板 TAB 切换
document.querySelectorAll(".settings-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    const target = tab.dataset.tabTarget;
    document.querySelectorAll(".settings-tab").forEach((t) => t.classList.remove("active"));
    document.querySelectorAll(".settings-panel-tab").forEach((p) => p.classList.remove("active"));
    tab.classList.add("active");
    document.querySelector(`.settings-panel-tab[data-tab="${target}"]`).classList.add("active");
  });
});

let settingsLoadSession = null;
let modelStatusPollTimer = null;
const SETTINGS_LOAD_TIMEOUT_MS = 10000;
const SETTINGS_REMOTE_CONTROLS = [
  "#data-dir", "#choose-directory", "#export-data", "#background-input",
  "#upload-background", "#clear-background", "#ai-auto-apply", "#ai-warmup-on-start",
];

function cancelSettingsLoad() {
  clearTimeout(modelStatusPollTimer);
  if (!settingsLoadSession) return;
  const session = settingsLoadSession;
  settingsLoadSession = null;
  clearTimeout(session.timer);
  session.controller.abort();
}

function setSettingsLoadStatus(message = "", phase = "") {
  const status = $("#settings-load-status");
  status.classList.toggle("hidden", !message);
  status.dataset.state = phase;
  $("#settings-load-message").textContent = message;
  $("#settings-retry").hidden = phase !== "error";
  $("#settings-dialog").setAttribute("aria-busy", String(phase === "loading"));
}

async function loadSettingsDialog() {
  cancelSettingsLoad();
  const session = { controller: new AbortController(), timer: null, timedOut: false };
  settingsLoadSession = session;
  const isCurrent = () => settingsLoadSession === session && $("#settings-dialog").open;
  const requestContext = { signal: session.controller.signal, isCurrent };
  SETTINGS_REMOTE_CONTROLS.forEach((selector) => { $(selector).disabled = true; });
  ["#switch-directory", "#migrate-directory", "#unload-model-btn", "#llm-model-select", "#apply-model-btn"]
    .forEach((selector) => { $(selector).disabled = true; });
  state.selectedDirectory = null;
  $("#data-dir").value = "";
  $("#ai-mode-label").textContent = "正在读取设置…";
  $("#ai-warmup-label").textContent = "正在读取设置…";
  $("#model-status-text").textContent = "等待设置加载…";
  $("#unload-model-btn").textContent = "当前未加载";
  $("#llm-model-select").innerHTML = '<option value="">正在读取…</option>';
  toggleClearBtn("#clear-background", false);
  setSettingsLoadStatus("正在读取设置，界面风格可先调整。", "loading");
  session.timer = setTimeout(() => {
    session.timedOut = true;
    session.controller.abort();
  }, SETTINGS_LOAD_TIMEOUT_MS);
  try {
    const settings = await request("/api/settings", { signal: session.controller.signal });
    if (!isCurrent()) return;
    $("#data-dir").value = settings.data_dir;
    toggleClearBtn("#clear-background", !!settings.background);
    $("#ai-auto-apply").checked = settings.ai_auto_apply !== false;
    updateAiModeLabel();
    $("#ai-warmup-on-start").checked = settings.ai_warmup_on_start !== false;
    updateAiWarmupLabel();
    renderHardwareProfileUi(settings.hardware_profile, settings.performance_mode);
    populateDualModeSettingsUi(settings);
    SETTINGS_REMOTE_CONTROLS.forEach((selector) => { $(selector).disabled = false; });
    setSettingsLoadStatus();
    refreshModelStatus(requestContext);
    loadModelList(requestContext);
  } catch (err) {
    if (!isCurrent()) return;
    setSettingsLoadStatus(session.timedOut
      ? "读取设置超时，请确认应用服务仍在运行后重试。界面风格仍可调整。"
      : "暂时无法读取设置，请确认应用服务仍在运行后重试。界面风格仍可调整。", "error");
    $("#ai-mode-label").textContent = "未读取到设置";
    $("#ai-warmup-label").textContent = "未读取到设置";
    $("#model-status-text").textContent = "服务暂不可用";
    $("#llm-model-select").innerHTML = '<option value="">服务暂不可用</option>';
  } finally {
    clearTimeout(session.timer);
  }
}

$("#settings-button").addEventListener("click", () => {
  // 本地外观设置立即可用，远端读取失败也不能阻止弹窗打开。
  const current = savedTheme();
  $("#theme-select").innerHTML = THEMES.map((t) =>
    `<option value="${t.id}" ${t.id === current ? "selected" : ""}>${t.name}</option>`
  ).join("");
  applyTheme(current);
  if (!$("#settings-dialog").open) $("#settings-dialog").showModal();
  loadSettingsDialog();
});

$("#settings-retry").addEventListener("click", () => { loadSettingsDialog(); });
$("#settings-dialog").addEventListener("close", () => {
  // close 事件可能晚于随后的重新打开；此时保留新弹窗的请求。
  if (!$("#settings-dialog").open) cancelSettingsLoad();
});
$("#settings-dialog").addEventListener("cancel", cancelSettingsLoad);

async function refreshModelStatus({ signal, isCurrent = () => true } = {}) {
  clearTimeout(modelStatusPollTimer);
  const el = $("#model-status-text");
  if (!el) return;
  try {
    const status = await request("/api/intelligence/status", { signal });
    if (!isCurrent()) return;
    if (status.is_remote) {
      el.textContent = status.available
        ? `当前使用增强模式：${status.ai_provider_label || status.ai_provider}（${status.remote_model_name || "未命名模型"}）`
        : `${status.reason || "增强模式待配置"}`;
    } else if (status.warming) {
      el.textContent = "模型正在后台预热...";
    } else if (!status.available) {
      el.textContent = `模型不可用：${status.reason || "未返回具体原因"}`;
    } else {
      el.textContent = status.model_loaded
        ? "模型已加载"
        : "模型未加载（内存已释放）";
    }
    renderProviderTrustUi(status);
    const unloadButton = $("#unload-model-btn");
    const canRetry = !status.is_remote && status.can_retry === true && !status.warming && !status.model_loaded;
    unloadButton.dataset.action = canRetry ? "retry" : "unload";
    unloadButton.disabled = status.is_remote || status.warming || (!status.model_loaded && !canRetry);
    unloadButton.textContent = status.is_remote ? "本机内存已释放"
      : status.warming ? "加载中…"
      : status.model_loaded ? "释放模型内存" : canRetry ? "重新加载" : "当前未加载";
    if (status.warming && $("#settings-dialog").open) {
      modelStatusPollTimer = setTimeout(() => {
        if (isCurrent() && $("#settings-dialog").open) refreshModelStatus({ signal, isCurrent });
      }, 1500);
    }
  } catch (err) {
    if (!isCurrent()) return;
    el.textContent = "状态查询失败";
    $("#unload-model-btn").disabled = true;
    $("#unload-model-btn").textContent = "当前未加载";
  }
}

$("#unload-model-btn").addEventListener("click", async () => {
  const btn = $("#unload-model-btn");
  const retry = btn.dataset.action === "retry";
  const session = settingsLoadSession;
  const isCurrent = () => session === settingsLoadSession && $("#settings-dialog").open;
  btn.disabled = true;
  $("#model-status-text").textContent = retry ? "正在重新加载模型…" : "正在卸载模型...";
  try {
    await request(retry ? "/api/intelligence/retry" : "/api/intelligence/unload", {
      method: "POST", body: "{}", signal: session?.controller.signal,
    });
    if (isCurrent()) await refreshModelStatus({ signal: session?.controller.signal, isCurrent });
  } catch (err) {
    if (!isCurrent()) return;
    $("#model-status-text").textContent = `${retry ? "重试" : "卸载"}失败: ${err.message}`;
    btn.disabled = false;
  }
});

// ---------- 模型选择（可插拔替换） ----------
async function loadModelList({ signal, isCurrent = () => true } = {}) {
  const select = $("#llm-model-select");
  if (!select) return;
  try {
    const data = await request("/api/intelligence/models", { signal });
    if (!isCurrent()) return;
    const models = data.models || [];
    const current = data.current || "";
    select.innerHTML = models.length
      ? models.map((m) => {
          const selected = m.path === current || (!current && m.is_default);
          return `<option value="${escapeHtml(m.path)}" ${selected ? "selected" : ""}>
                    ${escapeHtml(m.name)} (${m.size_mb} MB)${m.is_default ? " · 默认" : ""}
                  </option>`;
        }).join("")
      : `<option value="" disabled>未找到模型文件</option>`;
    select.disabled = !models.length;
    $("#apply-model-btn").disabled = !models.length;
  } catch (err) {
    if (!isCurrent()) return;
    select.innerHTML = `<option value="" disabled>加载失败</option>`;
    select.disabled = true;
    $("#apply-model-btn").disabled = true;
  }
}

$("#apply-model-btn").addEventListener("click", async () => {
  const btn = $("#apply-model-btn");
  const select = $("#llm-model-select");
  const modelPath = select.value;
  if (!modelPath) return;
  btn.disabled = true;
  const originalText = btn.textContent;
  btn.textContent = "切换中...";
  try {
    await request("/api/intelligence/models", {
      method: "POST",
      body: JSON.stringify({ model_path: modelPath }),
    });
    showToast("模型已切换", "下次调用时自动加载新模型");
  } catch (err) {
    showToast("切换失败", err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = originalText;
  }
});

// 重新查看启动引导（设置面板按钮，方便演示）
$("#show-onboarding-btn").addEventListener("click", () => {
  $("#settings-dialog").close();
  showOnboardingDialog(true);
});

function updateAiModeLabel() {
  const enabled = $("#ai-auto-apply").checked;
  $("#ai-mode-label").textContent = enabled ? "新笔记将自动整理分类与标签" : "已关闭自动整理，可按需点击“重新整理”";
}

function updateAiWarmupLabel() {
  const enabled = $("#ai-warmup-on-start").checked;
  $("#ai-warmup-label").textContent = enabled
    ? "笔记和草稿就绪后，后台加载模型"
    : "关闭启动预热，首次问答时再加载模型";
}

$("#ai-auto-apply").addEventListener("change", async (e) => {
  const enabled = e.target.checked;
  updateAiModeLabel();
  try {
    await request("/api/settings/ai-mode", {
      method: "POST",
      body: JSON.stringify({ auto_apply: enabled }),
    });
    showToast(enabled ? "已开启自动整理" : "已关闭自动整理", enabled ? "新笔记将自动整理分类与标签" : "新笔记不会自动调用 AI，可按需点击“重新整理”");
  } catch (err) {
    e.target.checked = !enabled;
    updateAiModeLabel();
    showToast("设置失败", err.message);
  }
});

$("#ai-warmup-on-start").addEventListener("change", async (e) => {
  const enabled = e.target.checked;
  updateAiWarmupLabel();
  try {
    const result = await request("/api/settings/ai-warmup", {
      method: "POST",
      body: JSON.stringify({ enabled }),
    });
    if (enabled && result.warming) refreshModelStatus();
    showToast(enabled ? "已开启启动预热" : "已关闭启动预热", enabled
      ? "本次会话将开始后台加载本地模型"
      : "下次启动不会提前加载模型");
  } catch (err) {
    e.target.checked = !enabled;
    updateAiWarmupLabel();
    showToast("设置失败", err.message);
  }
});

function toggleClearBtn(selector, show) {
  const btn = $(selector);
  if (btn) btn.classList.toggle("hidden", !show);
}

$("#theme-select").addEventListener("change", async (e) => {
  const themeId = e.target.value;
  applyTheme(themeId);
  try {
    await request("/api/settings/theme", { method: "POST", body: JSON.stringify({ theme: themeId }) });
  } catch (err) { /* localStorage 已保存，后端失败不影响使用 */ }
});

// ---------- 自定义背景图 ----------
function applyBackground(url) {
  document.body.classList.toggle("has-custom-bg", !!url);
  if (url) {
    document.body.style.backgroundImage = `url("${url}")`;
  } else {
    document.body.style.backgroundImage = "";
  }
}

$("#upload-background").addEventListener("click", () => $("#background-input").click());

$("#background-input").addEventListener("change", async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  state.pendingAttachmentReads += 1;
  reader.onloadend = () => { state.pendingAttachmentReads = Math.max(0, state.pendingAttachmentReads - 1); };
  reader.onload = async () => {
    try {
      const result = await request("/api/settings/background", {
        method: "POST",
        body: JSON.stringify({ image_data_url: reader.result, image_name: file.name }),
      });
      applyBackground(result.url + "?t=" + Date.now());
      toggleClearBtn("#clear-background", true);
      showToast("背景已更新", "自定义背景图已应用");
    } catch (err) {
      showToast("上传失败", err.message);
    }
    e.target.value = "";
  };
  reader.readAsDataURL(file);
});

$("#clear-background").addEventListener("click", async () => {
  try {
    await request("/api/settings/background", { method: "DELETE" });
    applyBackground(null);
    toggleClearBtn("#clear-background", false);
    showToast("已清除", "已恢复主题默认背景");
  } catch (err) {
    showToast("操作失败", err.message);
  }
});

let directorySelectionRevision = 0;
$("#settings-dialog").addEventListener("close", () => { ++directorySelectionRevision; });

function waitForDirectoryApi() {
  if (window.pywebview?.api?.choose_data_directory) return Promise.resolve(window.pywebview.api);
  return new Promise((resolve) => {
    let timer;
    const ready = () => {
      clearTimeout(timer);
      window.removeEventListener("pywebviewready", ready);
      resolve(window.pywebview?.api || null);
    };
    window.addEventListener("pywebviewready", ready, { once: true });
    timer = setTimeout(ready, 2000);
  });
}

$("#choose-directory").addEventListener("click", async () => {
  const button = $("#choose-directory");
  if (button.disabled) return;
  const revision = ++directorySelectionRevision;
  const settingsSession = settingsLoadSession;
  const initial = $("#data-dir").value;
  const originalText = button.textContent;
  const isCurrent = () => revision === directorySelectionRevision && settingsSession === settingsLoadSession && $("#settings-dialog").open;
  button.disabled = true;
  button.textContent = "正在选择…";
  try {
    const api = await waitForDirectoryApi();
    if (!isCurrent()) return;
    if (!api?.choose_data_directory) {
      showToast("请选择资料目录", "请在桌面窗口中选择文件夹，也可直接粘贴完整路径。");
      $("#data-dir").focus();
      return;
    }
    const result = await api.choose_data_directory(initial.trim() || null);
    // Closing/reopening Settings, or editing the path meanwhile, invalidates a late result.
    if (!isCurrent() || $("#data-dir").value !== initial) return;
    if (result?.error) throw new Error(result.error);
    if (!result?.data_dir) return; // Cancel leaves the current path and selection unchanged.
    state.selectedDirectory = result.data_dir;
    $("#data-dir").value = state.selectedDirectory;
    $("#switch-directory").disabled = false;
    $("#migrate-directory").disabled = false;
  } catch (error) {
    if (isCurrent()) showToast("选择目录失败", error.message || "请重试或粘贴完整路径。");
  } finally {
    button.textContent = originalText;
    button.disabled = ["loading", "error"].includes($("#settings-load-status").dataset.state);
  }
});

$("#data-dir").addEventListener("input", (event) => {
  const selected = event.target.value.trim();
  state.selectedDirectory = selected || null;
  $("#switch-directory").disabled = !state.selectedDirectory;
  $("#migrate-directory").disabled = !state.selectedDirectory;
});

$("#switch-directory").addEventListener("click", async () => {
  if (!state.selectedDirectory) return;
  if (!await showConfirm("仅切换到所选数据目录，不复制当前笔记、文档或附件。", "切换数据目录", { confirmText: "切换" })) return;
  if (!await prepareLibraryChange()) return;
  try {
    const result = await request("/api/settings/switch-data-dir", { method: "POST", body: JSON.stringify({ data_dir: state.selectedDirectory }) });
    resetEditorForLibraryChange();
    $("#settings-dialog").close();
    await refresh();
    await draftVault.init();
    showToast("已切换数据目录", result.data_dir);
  } catch (error) {
    showToast("切换失败", error.message);
  }
});

$("#migrate-directory").addEventListener("click", async () => {
  if (!state.selectedDirectory) return;
  if (!await showConfirm("复制全部数据并切换到新目录？原目录会保留。", "迁移数据", { confirmText: "迁移" })) return;
  if (!await prepareLibraryChange()) return;
  try {
    await request("/api/settings/migrate", { method: "POST", body: JSON.stringify({ data_dir: state.selectedDirectory }) });
    resetEditorForLibraryChange();
    $("#settings-dialog").close();
    await refresh();
    await draftVault.init();
  } catch (error) {
    showToast("迁移失败", error.message);
  }
});

$("#export-data").addEventListener("click", async () => {
  const btn = $("#export-data");
  btn.disabled = true;
  const originalText = btn.textContent;
  btn.textContent = "导出中...";
  try {
    const filename = await downloadFile("/api/export/backup", "pocket-memory-backup.zip");
    showToast("备份已开始下载", `已生成完整备份：${filename}`);
  } catch (err) {
    showToast("导出失败", err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = originalText;
  }
});

// ---------- 参考文档主区域预览 ----------
function formatDateTime(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function formatDuration(totalSeconds) {
  const s = Number(totalSeconds) || 0;
  if (s < 60) return `${s} 秒`;
  if (s < 3600) return `${Math.round(s / 60 * 10) / 10} 分钟`;
  if (s < 86400) return `${Math.round(s / 3600 * 10) / 10} 小时`;
  return `${Math.round(s / 86400 * 10) / 10} 天`;
}

function parseFrontMatter(text) {
  const match = text.match(/^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/);
  if (!match) return { meta: null, body: text };
  const meta = {};
  for (const line of match[1].split(/\r?\n/)) {
    const m = line.match(/^(\w+):\s*(.*)$/);
    if (!m) continue;
    let val = m[2].trim();
    if (val.startsWith('"') && val.endsWith('"')) val = val.slice(1, -1);
    if (val.startsWith("[") && val.endsWith("]")) {
      val = val.slice(1, -1).split(",").map((s) => s.trim()).filter(Boolean);
    }
    meta[m[1]] = val;
  }
  return { meta, body: match[2] };
}

function renderMarkdown(text) {
  const { meta, body } = parseFrontMatter(text);
  let html = "";
  if (meta) {
    const tags = Array.isArray(meta.tags) ? meta.tags : [];
    const cat = meta.category ? escapeHtml(meta.category) + (meta.subcategory ? ` / ${escapeHtml(meta.subcategory)}` : "") : "";
    const created = formatDateTime(meta.created_at);
    const updated = formatDateTime(meta.updated_at);
    html += `<div class="doc-meta">`;
    if (cat) html += `<span class="category-chip">${cat}</span>`;
    if (created) html += `<span class="doc-meta-time">创建 ${escapeHtml(created)}</span>`;
    if (updated && updated !== created) html += `<span class="doc-meta-time">更新 ${escapeHtml(updated)}</span>`;
    if (tags.length) {
      html += `<div class="doc-meta-tags">${tags.map((t) => `<span class="tag-chip">#${escapeHtml(t)}</span>`).join("")}</div>`;
    }
    html += `</div>`;
  }
  const lines = body.split("\n");
  let inCode = false;
  let firstH1Skipped = false;
  for (const line of lines) {
    if (line.trim().startsWith("```")) {
      inCode = !inCode;
      html += inCode ? "<pre>" : "</pre>";
      continue;
    }
    if (inCode) { html += escapeHtml(line) + "\n"; continue; }
    const heading = line.match(/^(#{1,6})\s+(.*)/);
    if (heading) {
      if (heading[1].length === 1 && !firstH1Skipped) {
        firstH1Skipped = true;
        continue;
      }
      html += `<h${heading[1].length}>${escapeHtml(heading[2])}</h${heading[1].length}>`;
      continue;
    }
    if (!line.trim()) continue;
    let processed = escapeHtml(line);
    processed = processed.replace(/!\[([^\]]*)\]\(([^)]+)\)/g, (_, alt, src) => {
      let path = src;
      if (!path.startsWith("http") && !path.startsWith("/")) {
        path = "/data/" + path.replace(/^(\.\.\/)+/, "");
      }
      return `<img alt="${alt}" src="${escapeHtml(path)}">`;
    });
    processed = processed.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    processed = processed.replace(/`([^`]+)`/g, "<code>$1</code>");
    html += `<p>${processed}</p>`;
  }
  return html || "<p class='muted'>文档为空</p>";
}

async function validatedNoteCitationSpans(note, spans) {
  // Python offsets count Unicode code points; JS UTF-16 indices must not be used.
  if (!spans.length || !spans.every(span => span && typeof span === 'object') || !globalThis.crypto?.subtle) return [];
  const field = spans[0].field;
  if (!['content','ocr_text'].includes(field) || typeof note[field] !== 'string') return [];
  const body = note[field], chars = Array.from(body);
  const hash = await globalThis.crypto.subtle.digest('SHA-256', new TextEncoder().encode(body));
  const revision = [...new Uint8Array(hash)].map(x => x.toString(16).padStart(2, '0')).join('');
  const result = [], seen = new Set();
  let cursor = 0;
  for (const span of spans.slice().sort((a,b) => a.char_start - b.char_start)) {
    if (!span || span.field !== field || span.source_id !== note.id ||
        (span.parent_note_id ?? null) !== (note.parent_note_id ?? null) ||
        (span.tab_name ?? '') !== (note.tab_name ?? '') || span.source_revision !== revision ||
        !Number.isSafeInteger(span.char_start) || !Number.isSafeInteger(span.char_end_exclusive) ||
        span.char_start < 0 || span.char_end_exclusive <= span.char_start || span.char_end_exclusive > chars.length ||
        chars.slice(span.char_start, span.char_end_exclusive).join('') !== span.quote) return [];
    const key = `${span.char_start}:${span.char_end_exclusive}`;
    if (seen.has(key)) continue;
    // Structured tables keep their existing row renderer; do not split HTML tags.
    if (span.char_start < cursor || /<\/?[a-z][^>]*>/i.test(span.quote)) return [];
    seen.add(key); result.push(span); cursor = span.char_end_exclusive;
  }
  return result;
}

async function openDoc(url, title, evidence = "", options = {}) {
  const documentMatch = url.match(/^\/api\/documents\/(\d+)\/file(?:\?.*)?$/);
  if (documentMatch) {
    const documentParams = new URLSearchParams((url.split("?")[1] || ""));
    await openImportedDocument(Number(documentMatch[1]), title, {
      chunkId: Number(documentParams.get("chunk_id")) || null,
      evidence,
      exactEvidence: options.exactEvidence,
      documentSpans: options.documentSpans,
    });
    return;
  }
  // 优先用 note ID 加载完整笔记（含页签栏+编辑能力），回退到 markdown 只读
  const noteIdMatch = url.match(/[?&]note_id=(\d+)/) || url.match(/^\/api\/notes\/(\d+)/);
  if (noteIdMatch) {
    const noteId = Number(noteIdMatch[1]);
    // 解析 tab_id 参数：用于从智能解答来源直接定位到具体页签
    const tabIdMatch = url.match(/[?&]tab_id=(\d+)/);
    const tabId = tabIdMatch ? Number(tabIdMatch[1]) : null;
    const previewIsCurrent = options.previewIsCurrent || (() => true);
    const noteSpans = options.sourcePreview
      ? (Array.isArray(options.noteSpans) ? options.noteSpans : []) : options.noteSpans;
    const showNotePreview = () => {
      $("#doc-preview-eyebrow").textContent = "参考笔记 · 只读定位";
      $("#doc-preview-title").textContent = title || "参考文档";
      $("#doc-preview-body").innerHTML = `<p class="muted">加载中...</p>`;
      $("#doc-preview").classList.remove("hidden");
      $("#timeline").classList.add("hidden");
      $("#doc-fab").classList.remove("hidden");
      window.scrollTo({ top: 0 });
    };
    if (!options.sourcePreview) showNotePreview();
    try {
      const note = await request(`/api/notes/${noteId}`);
      const citationSpans = Array.isArray(noteSpans) ? await validatedNoteCitationSpans(note, noteSpans) : null;
      if (!previewIsCurrent()) return;
      if (options.sourcePreview) showNotePreview();
      // 引用视图只展示可核对原文，不能携带编辑、删除或整理操作。
      const citationTerms = options.sourcePreview ? [] : citationHighlightTerms(evidence);
      const terms = Array.isArray(citationSpans) ? [] : citationTerms.length || options.exactEvidence ? citationTerms : searchHighlightTerms();
      $("#doc-preview-body").innerHTML = `<div class="timeline reference-timeline">${renderReferenceNoteHtml(note, terms, { citationEvidence: evidence, citationSpans, sourcePreview: options.sourcePreview })}</div>`;
      rememberAskCurrentNote(note, 'reference');
      const tabsBar = $("#doc-preview-body .note-tabs-bar");
      if (tabsBar) {
        tabsBar.referenceTargetTabId = tabId || noteId;
        if (Array.isArray(noteSpans)) tabsBar.referenceNoteSpans = noteSpans;
        tabsBar.referenceHighlightTerms = terms;
        tabsBar.referenceCitationEvidence = evidence;
        if (options.sourcePreview) tabsBar.sourcePreviewSpans = noteSpans;
        if (tabId && tabId !== noteId) {
          tabsBar.dataset.activeTab = tabId;
        }
        await loadTabsBar(Number(tabsBar.dataset.noteId), tabsBar);
        if (!previewIsCurrent()) return;
        if (tabId && tabId !== noteId) {
          await switchTab(noteId, tabId, { highlightTerms: terms, citationEvidence: evidence, noteSpans, sourcePreview: options.sourcePreview, previewIsCurrent, tabsBar });
        }
      }
      if (!tabId || tabId === noteId) scrollToCitation($("#doc-preview-body"));
    } catch (err) {
      if (!previewIsCurrent()) return;
      if (options.sourcePreview) showNotePreview();
      $("#doc-preview-body").innerHTML = `<p class="ocr-error">${escapeHtml(err.message)}</p>`;
    }
    return;
  }
  // 回退：直接渲染 markdown
  $("#doc-preview-eyebrow").textContent = "参考文档 · 原文预览";
  $("#doc-preview-title").textContent = title || "参考文档";
  $("#doc-preview-body").innerHTML = `<p class="muted">加载中...</p>`;
  $("#doc-preview").classList.remove("hidden");
  $("#timeline").classList.add("hidden");
  $("#doc-fab").classList.remove("hidden");
  window.scrollTo({ top: 0 });
  try {
    const resp = await fetch(url);
    if (!resp.ok) throw new Error("文档加载失败");
    $("#doc-preview-body").innerHTML = renderMarkdown(await resp.text());
  } catch (err) {
    $("#doc-preview-body").innerHTML = `<p class="ocr-error">${escapeHtml(err.message)}</p>`;
  }
}

function renderDocumentCitationText(chunk, documentId, spans = []) {
  const chars = Array.from(String(chunk.text || ''));
  const relevant = spans.filter(s => s.document_id === documentId && s.chunk_id === chunk.id);
  let cursor = 0, html = '';
  for (const s of relevant.slice().sort((a, b) => a.char_start - b.char_start)) {
    if (s.field !== 'document_text' || s.source_revision !== chunk.text_revision ||
        !Number.isSafeInteger(s.char_start) || !Number.isSafeInteger(s.char_end_exclusive) ||
        s.char_start < cursor || s.char_end_exclusive <= s.char_start || s.char_end_exclusive > chars.length ||
        chars.slice(s.char_start, s.char_end_exclusive).join('') !== s.quote) return escapeHtml(chunk.text);
    html += escapeHtml(chars.slice(cursor, s.char_start).join('')) + '<mark>' + escapeHtml(s.quote) + '</mark>';
    cursor = s.char_end_exclusive;
  }
  return html + escapeHtml(chars.slice(cursor).join(''));
}

async function openImportedDocument(documentId, fallbackTitle = "导入文档", options = {}) {
  if (state.askCurrentNote?.origin === 'reference') rememberAskCurrentNote(state.askEditorNote);
  const library = draftVault.library;
  $('#doc-preview-body').dataset.documentLibrary = library || '';
  $("#doc-preview-eyebrow").textContent = "参考文档 · 原文预览";
  $("#doc-preview-title").textContent = fallbackTitle;
  $("#doc-preview-body").innerHTML = `<p class="muted">正在加载文档内容与切片...</p>`;
  $("#doc-preview").classList.remove("hidden");
  $("#timeline").classList.add("hidden");
  $("#doc-fab").classList.remove("hidden");
  window.scrollTo({ top: 0 });
  try {
    const payload = await request(`/api/documents/${documentId}/chunks`, {headers:{'X-PocketMemory-Library':library || ''}});
    if (library !== draftVault.library) return;
    const document = payload.document;
    const chunks = payload.chunks || [];
    $("#doc-preview-title").textContent = document.original_name || fallbackTitle;
    const statusText = documentStatusLabel(document.status);
    const previewAction = `
      <button class="ghost" type="button" data-document-preview-replace="${document.id}">替换原件</button>
      <button class="ghost" type="button" data-document-preview-reindex="${document.id}">重新索引</button>
      <button class="ghost" type="button" data-document-preview-download="${document.id}">下载原件</button>
      <button class="ghost danger" type="button" data-document-preview-delete="${document.id}">删除文档</button>`;
    const evidence = String(options.evidence || "").trim();
    // A reference view must highlight the cited evidence, not every two-character
    // fragment of the search question. The latter paints a long spreadsheet row
    // almost entirely yellow and hides the actual supporting rule.
    const highlightTerms = options.openedFromSearch
      ? directDocumentSearchHighlightTerms(options.searchQuery)
      : evidence || options.exactEvidence
        ? citationHighlightTerms(evidence)
        : searchHighlightTerms();
    const chunkHtml = chunks.length
      ? chunks.map((chunk, index) => `<article class="document-chunk${Number(chunk.id) === Number(options.chunkId) ? " is-reference" : ""}" data-document-chunk-id="${chunk.id}">
          <header><strong>切片 ${index + 1}</strong><span>${escapeHtml(chunk.location || "正文")}</span></header>
          <pre>${options.exactEvidence
            ? renderDocumentCitationText(chunk, documentId, options.documentSpans || [])
            : highlightText(chunk.text, highlightTerms)}</pre>
        </article>`).join("")
      : `<p class="muted">${document.status === "failed" ? `提取失败：${escapeHtml(document.error || "请重新建立索引")}` : "尚未生成切片，正在处理或等待重新建立索引。"}</p>`;
    $("#doc-preview-body").innerHTML = `
      <div class="document-preview-meta">
        <span>${escapeHtml(document.file_type.toUpperCase())}</span>
        <span>${formatDocumentSize(document.size_bytes)}</span>
        <span>${document.chunk_count || 0} 个切片</span>
        <span>标准策略</span>
        <span>${escapeHtml(statusText)}</span>
      </div>
      <div class="document-preview-actions">${previewAction}</div>
      <section aria-label="已提取切片">${chunkHtml}</section>`;
    if (options.chunkId) {
      requestAnimationFrame(() => {
        const target = $(`#doc-preview-body [data-document-chunk-id="${options.chunkId}"]`);
        target?.scrollIntoView({ behavior: "smooth", block: "center" });
      });
    }
  } catch (error) {
    if (library === draftVault.library) $("#doc-preview-body").innerHTML = `<p class="ocr-error">${escapeHtml(error.message)}</p>`;
  }
}

async function closeDoc() {
  if (state.askCurrentNote?.origin === 'reference') rememberAskCurrentNote(state.askEditorNote);
  $("#doc-preview").classList.add("hidden");
  $("#timeline").classList.remove("hidden");
  $("#doc-fab").classList.add("hidden");
  // 重新拉取列表，确保从引用视图返回时能看到最新页签、标题和状态。
  await refresh();
}

$("#doc-preview-close").addEventListener("click", closeDoc);
$("#doc-fab").addEventListener("click", closeDoc);

$("#doc-preview-body").addEventListener("click", async (event) => {
  const library = $('#doc-preview-body').dataset.documentLibrary;
  if (!library || library !== draftVault.library) return;
  const headers = {'X-PocketMemory-Library':library};
  const download = event.target.closest("[data-document-preview-download]");
  if (download) window.open(`/api/documents/${download.dataset.documentPreviewDownload}/file?download=1&library=${encodeURIComponent(library)}`, "_blank", "noopener");
  const replace = event.target.closest("[data-document-preview-replace]");
  if (replace) {
    state.documentReplacementId = Number(replace.dataset.documentPreviewReplace);
    $("#document-replace-input").click();
  }
  const reindex = event.target.closest("[data-document-preview-reindex]");
  if (reindex) {
    const documentId = Number(reindex.dataset.documentPreviewReindex);
    request(`/api/documents/${documentId}/reindex`, { method: "POST", body: "{}", headers })
      .then(async () => {
        importQueue.revealDocument(documentId, headers['X-PocketMemory-Library']);
        showToast("已提交", "正在重新提取并建立索引");
        await refreshDocuments();
        await openImportedDocument(documentId);
      })
      .catch((error) => showToast("操作失败", error.message));
  }
  const remove = event.target.closest("[data-document-preview-delete]");
  if (remove) {
    const documentId = Number(remove.dataset.documentPreviewDelete);
    const current = state.documents.find((item) => item.id === documentId);
    showConfirm(`删除“${current?.original_name || "该文档"}”及其索引？`, "删除导入文件", { confirmText: "删除", isDanger: true })
      .then(async (confirmed) => {
        if (!confirmed) return;
        await request(`/api/documents/${documentId}`, { method: "DELETE", headers });
        await importQueue.forget(documentId, headers['X-PocketMemory-Library']);
        showToast("已删除", current?.original_name || "文档");
        await refreshDocuments();
        closeDoc();
      })
      .catch((error) => showToast("删除失败", error.message));
  }
});

async function openWikiNote(title) {
  let target = (state.allNotes || []).find((n) => n.title === title);
  if (!target) {
    try {
      const results = await request(`/api/search?q=${encodeURIComponent(title)}&mode=keyword`);
      target = (Array.isArray(results) ? results : results.notes || [])
        .find(note => note.source_type !== "document" && note.title === title);
    } catch (error) {
      showToast("参考笔记暂时无法打开", error.message);
      return;
    }
  }
  if (target) {
    await openDoc(`/api/notes/${target.id}?note_id=${target.id}`, target.title);
  } else {
    showToast("未找到参考笔记", `未找到标题为「${title}」的笔记`);
  }
}

// 全局 wiki-link 跳转（覆盖 doc-preview 容器）
document.addEventListener("click", async (event) => {
  const wikiLink = event.target.closest(".wiki-link");
  if (!wikiLink) return;
  event.preventDefault();
  await openWikiNote(wikiLink.dataset.wiki);
});

document.addEventListener("click", (event) => {
  const img = event.target.closest("img.note-image, .doc-preview-body img");
  if (img) { openLightbox(img.src, img.alt); return; }
  const link = event.target.closest("[data-doc-url]");
  if (link) {
    event.preventDefault();
    if (link.closest("[data-source-preview-id]")) {
      void openSourcePreviewLink(link);
      return;
    }
    openDoc(link.dataset.docUrl, link.dataset.docTitle, link.dataset.docEvidence || "", documentLinkOptions(link));
  }
});

// 页面加载时应用保存的风格（优先后端 config.json，localStorage 作为回退）
// PyWebView 环境中 localStorage 可能因端口变化丢失，后端持久化更可靠
applyTheme(savedTheme());
request("/api/settings").then((settings) => {
  if (settings.theme && settings.theme !== "ocean-blue" && THEMES.some((t) => t.id === settings.theme)) {
    applyTheme(settings.theme);
  }
  if (settings.background) applyBackground(settings.background);
  renderHardwareProfileUi(settings.hardware_profile, settings.performance_mode);
  populateDualModeSettingsUi(settings);
}).catch(() => { /* 忽略，不影响主功能 */ });

// 问答面板初始引导
$("#answer-panel").innerHTML = `<div class="empty-guide"><p class="muted">在搜索框输入问题，点击「智能问答」<br>会基于你的本地笔记生成回答。</p></div>`;

installDraftEvents();
void draftVault.init().then(ok => window.PocketStartup?.step('drafts', ok));
window.__PM_DESKTOP_READY__ = false;
refresh().catch((err) => {
  window.PocketStartup?.step('notes', false);
  $("#timeline").innerHTML = `<p class="muted empty-state">加载失败：${escapeHtml(err.message)}。请确认服务已启动。</p>`;
  console.error("初始加载失败", err);
});

// The update panel uses these local save guards; the backend makes the final
// process-wide busy decision before any shutdown, including other windows.
function appUpdateBusyReason() {
  if (state.activeAsk) return '智能问答正在进行，请等回答完成后再更新。';
  if (importQueue.busy || state.documentReplacing || importQueue.rows.some(row => row.retrying || ['staging','queued','uploading','pending','extracting','indexing'].includes(row.status))) return '文件正在导入或处理，请完成后再更新。';
  if (importQueue.hasUnsaved()) return '导入文件尚未暂存成功，请先重试暂存或移出列表，再更新程序。';
  if (state.documentStatus?.processing || state.documents.some(row => ['pending','extracting','indexing'].includes(row.status))) return '文件正在提取或建立索引，请完成后再更新。';
  if (state.newNoteSaving || state.renameSaving || state.updatePendingWrites) return '当前操作正在保存，请完成后再更新。';
  if (state.pendingAttachmentReads) return '图片正在读取，请稍后再更新。';
  if (document.querySelector('[data-draft-rename]')) return '请先完成标题或页签名称修改，再更新程序。';
  if (Number(state.intelligenceStatus?.pending || 0) > 0 || [...state.notes, ...state.allNotes].some(note => ['pending','processing'].includes(note.ocr_status) || ['pending','processing'].includes(note.ai_status))) return '资料正在识别或整理，请处理完成后再更新。';
  if ($('#report-generate')?.classList.contains('is-loading')) return '文稿正在生成，请完成后再更新。';
  const composer = $('#inline-composer');
  if (composer && !composer.classList.contains('hidden') && ($('#inline-content')?.value.trim() || state.imageDataUrl)) return '请先保存或取消当前录入内容，再更新程序。';
  if (draftVault.loading || !draftVault.library) return '本机草稿尚未就绪，请稍后再更新。';
  return '';
}

async function prepareAppUpdate() {
  const reason = appUpdateBusyReason();
  if (reason) throw new Error(reason);
  syncNewNoteDraftFromDom();
  capturePersistentNew();
  captureEditorDraft();
  if (!await draftVault.flushAll()) throw new Error('草稿尚未成功写入本机，请重试草稿保存后再更新。');
  if (!await flushPendingContentSaves()) throw new Error('当前笔记尚未保存成功，请重试保存后再更新。');
  syncNewNoteDraftFromDom();
  capturePersistentNew();
  if (!await draftVault.flushAll()) throw new Error('草稿尚未成功写入本机，本次更新尚未开始。');
  const remaining = appUpdateBusyReason();
  if (remaining) throw new Error(remaining);
  return true;
}

window.PocketMemoryUpdateHooks = Object.freeze({busyReason: appUpdateBusyReason, prepare: prepareAppUpdate});

// ---------- 键盘快捷键 ----------
// 快速跳转面板（Ctrl+P）和命令面板（Ctrl+Shift+P）共享键盘选择逻辑
const quickJumpState = { items: [], index: 0, kind: "jump" };

function fuzzyMatch(query, text) {
  // 简易模糊匹配：所有字符按顺序出现即命中，不区分大小写
  if (!query) return true;
  const q = query.toLowerCase();
  const t = (text || "").toLowerCase();
  let qi = 0;
  for (let i = 0; i < t.length && qi < q.length; i++) {
    if (t[i] === q[qi]) qi++;
  }
  return qi === q.length;
}

function renderQuickJumpList(items, listEl, getLabel) {
  listEl.innerHTML = items.length
    ? items.map((item, i) => `
      <li class="quick-jump-item ${i === quickJumpState.index ? "selected" : ""}" data-index="${i}">
        ${escapeHtml(getLabel(item))}
      </li>`).join("")
    : `<li class="quick-jump-empty muted">无匹配结果</li>`;
}

function openQuickJump() {
  const dlg = $("#quick-jump-dialog");
  const input = $("#quick-jump-input");
  const list = $("#quick-jump-list");
  input.value = "";
  quickJumpState.kind = "jump";
  quickJumpState.index = 0;
  // 候选 = 全部主笔记按 updated_at 倒序
  quickJumpState.items = [...state.notes]
    .filter((n) => !n.parent_note_id)
    .sort((a, b) => new Date(b.updated_at || b.created_at) - new Date(a.updated_at || a.created_at));
  renderQuickJumpList(quickJumpState.items, list, (n) => n.title || "（无标题）");
  dlg.showModal();
  input.focus();
}

function openCommandPalette() {
  const dlg = $("#command-palette-dialog");
  const input = $("#command-palette-input");
  const list = $("#command-palette-list");
  input.value = "";
  quickJumpState.kind = "cmd";
  quickJumpState.index = 0;
  quickJumpState.items = getCommandList();
  renderQuickJumpList(quickJumpState.items, list, (c) => `${c.label}  ·  ${c.hint || ""}`);
  dlg.showModal();
  input.focus();
}

function getCommandList() {
  // 命令清单：所有可执行的快捷动作
  return [
    { label: "新建笔记", hint: "Ctrl+N", action: () => beginNewNote() },
    { label: "保存笔记", hint: "Ctrl+S", action: () => saveCurrentEditor() },
    { label: "聚焦搜索", hint: "Ctrl+K", action: () => { $("#search").focus(); $("#search").select(); } },
    { label: "智能问答", hint: "", action: () => $("#ask-button").click() },
    { label: "工具面板", hint: "Ctrl+/", action: () => { switchPane("tool-pane"); $("#tool-input").focus(); } },
    { label: "设置", hint: "", action: () => $("#settings-button").click() },
    { label: "新建顶级分区", hint: "", action: () => $("#new-folder-btn").click() },
    { label: "清除筛选", hint: "", action: () => { state.filter = {}; $("#search").value = ""; refresh(); } },
  ];
}

function handlePaletteInput(value) {
  if (quickJumpState.kind === "jump") {
    const filtered = [...state.notes]
      .filter((n) => !n.parent_note_id && fuzzyMatch(value, n.title))
      .sort((a, b) => new Date(b.updated_at || b.created_at) - new Date(a.updated_at || a.created_at))
      .slice(0, 30);
    quickJumpState.items = filtered;
  } else {
    quickJumpState.items = getCommandList().filter((c) => fuzzyMatch(value, c.label));
  }
  quickJumpState.index = 0;
  const list = quickJumpState.kind === "jump" ? $("#quick-jump-list") : $("#command-palette-list");
  renderQuickJumpList(quickJumpState.items, list, (item) =>
    quickJumpState.kind === "jump" ? (item.title || "（无标题）") : `${item.label}  ·  ${item.hint || ""}`
  );
}

function handlePaletteKey(e) {
  const isJump = quickJumpState.kind === "jump";
  const list = isJump ? $("#quick-jump-list") : $("#command-palette-list");
  // ↑↓ 选择
  if (e.key === "ArrowDown") {
    e.preventDefault();
    if (quickJumpState.items.length === 0) return;
    quickJumpState.index = (quickJumpState.index + 1) % quickJumpState.items.length;
    renderQuickJumpList(quickJumpState.items, list, (item) =>
      isJump ? (item.title || "（无标题）") : `${item.label}  ·  ${item.hint || ""}`
    );
    return;
  }
  if (e.key === "ArrowUp") {
    e.preventDefault();
    if (quickJumpState.items.length === 0) return;
    quickJumpState.index = (quickJumpState.index - 1 + quickJumpState.items.length) % quickJumpState.items.length;
    renderQuickJumpList(quickJumpState.items, list, (item) =>
      isJump ? (item.title || "（无标题）") : `${item.label}  ·  ${item.hint || ""}`
    );
    return;
  }
  // Enter：执行
  if (e.key === "Enter") {
    e.preventDefault();
    const item = quickJumpState.items[quickJumpState.index];
    if (!item) return;
    (isJump ? $("#quick-jump-dialog") : $("#command-palette-dialog")).close();
    if (isJump) {
      jumpToNote(item.id);
    } else if (typeof item.action === "function") {
      item.action();
    }
    return;
  }
}

// 快速跳转面板事件绑定
$("#quick-jump-input").addEventListener("input", (e) => handlePaletteInput(e.target.value));
$("#quick-jump-input").addEventListener("keydown", handlePaletteKey);
$("#quick-jump-list").addEventListener("click", (e) => {
  const li = e.target.closest("[data-index]");
  if (!li) return;
  const item = quickJumpState.items[Number(li.dataset.index)];
  if (!item) return;
  $("#quick-jump-dialog").close();
  jumpToNote(item.id);
});

// 命令面板事件绑定
$("#command-palette-input").addEventListener("input", (e) => handlePaletteInput(e.target.value));
$("#command-palette-input").addEventListener("keydown", handlePaletteKey);
$("#command-palette-list").addEventListener("click", (e) => {
  const li = e.target.closest("[data-index]");
  if (!li) return;
  const item = quickJumpState.items[Number(li.dataset.index)];
  if (!item) return;
  $("#command-palette-dialog").close();
  if (typeof item.action === "function") item.action();
});

// 点击遮罩关闭
$("#quick-jump-dialog").addEventListener("click", (e) => {
  if (e.target === $("#quick-jump-dialog")) $("#quick-jump-dialog").close();
});
$("#command-palette-dialog").addEventListener("click", (e) => {
  if (e.target === $("#command-palette-dialog")) $("#command-palette-dialog").close();
});

document.addEventListener("keydown", (e) => {
  // 在输入框/文本域中只处理 Ctrl+S 和 Ctrl+K
  const inEditor = ["INPUT", "TEXTAREA"].includes(e.target.tagName) || e.target.isContentEditable;

  // Ctrl+S: 保存笔记
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    saveCurrentEditor();
    return;
  }

  // Ctrl+K: 聚焦搜索框
  if ((e.ctrlKey || e.metaKey) && e.key === "k") {
    e.preventDefault();
    $("#search").focus();
    $("#search").select();
    return;
  }

  // Ctrl+N: 在右侧编辑器建立新笔记草稿。
  if ((e.ctrlKey || e.metaKey) && e.key === "n") {
    e.preventDefault();
    beginNewNote();
    return;
  }

  // Ctrl+P: 快速跳转笔记（弹窗内仍允许使用）
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "p" && !e.shiftKey) {
    e.preventDefault();
    if ($("#quick-jump-dialog").open) $("#quick-jump-dialog").close();
    else openQuickJump();
    return;
  }

  // Ctrl+Shift+P: 命令面板
  if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.key.toLowerCase() === "p") {
    e.preventDefault();
    if ($("#command-palette-dialog").open) $("#command-palette-dialog").close();
    else openCommandPalette();
    return;
  }

  // Esc: 多级回退（弹窗 > 文档预览 > 设置 > 录入条 > 清筛选）
  if (e.key === "Escape") {
    // 优先关闭模态弹窗（quick-jump / command-palette / settings / graph）
    if ($("#quick-jump-dialog").open) { $("#quick-jump-dialog").close(); return; }
    if ($("#command-palette-dialog").open) { $("#command-palette-dialog").close(); return; }
    if ($("#settings-dialog").open) { $("#settings-dialog").close(); return; }
    const graphDlg = $("#graph-dialog");
    if (graphDlg && graphDlg.open) { graphDlg.close(); return; }
    if (inEditor) return; // 输入框内的 Esc 由浏览器处理
    if (!$("#doc-preview").classList.contains("hidden")) {
      $("#doc-preview-close").click();
      return;
    }
    if (state.newNoteDraft) {
      cancelNewNote();
      return;
    }
    if (!$("#inline-composer").classList.contains("hidden")) {
      $("#inline-composer").classList.add("hidden");
      return;
    }
    // 最后回退：清除筛选
    if (Object.keys(state.filter).length > 0 || $("#search").value) {
      state.filter = {};
      $("#search").value = "";
      $("#search-clear").classList.add("hidden");
      refresh();
      return;
    }
  }

  // Ctrl+1/2/3: 切换编辑/问答/工具 Tab
  if ((e.ctrlKey || e.metaKey) && ["1", "2", "3"].includes(e.key)) {
    e.preventDefault();
    const panes = ["editor-pane", "answer-pane", "tool-pane"];
    switchPane(panes[Number(e.key) - 1]);
    return;
  }

  // Ctrl+/: 聚焦工具输入框
  if ((e.ctrlKey || e.metaKey) && e.key === "/") {
    e.preventDefault();
    switchPane("tool-pane");
    $("#tool-input").focus();
    return;
  }
});

// ---------- 首次启动引导 + 渐进式引导 ----------
// onboarding 状态持久化到后端文件（.onboarded），不依赖 localStorage（WebView2 可能不持久）

async function isOnboarded() {
  try {
    const res = await request("/api/onboarding/status");
    return !!res.onboarded;
  } catch (e) { return true; } // 查询失败时不弹引导，避免反复打扰
}

async function markOnboarded() {
  try { await request("/api/onboarding/complete", { method: "POST", body: "{}" }); } catch (e) { /* ignore */ }
}

async function showOnboardingIfNeeded() {
  if (await isOnboarded()) return;
  showOnboardingDialog(false);
}

function showOnboardingDialog(force = true) {
  // force=true 用于设置面板手动唤起（跳过 isOnboarded 检查）
  const dlg = $("#onboarding-dialog");
  if (!dlg) return;
  let step = 1;
  const totalSteps = 4;
  const steps = dlg.querySelectorAll(".onboarding-step");
  const dotsEl = $("#onboarding-dots");

  // 克隆按钮移除旧监听器（避免多次调用累积），后续统一使用新节点
  let prevBtn = $("#onboarding-prev");
  const clonedPrev = prevBtn.cloneNode(true);
  prevBtn.parentNode.replaceChild(clonedPrev, prevBtn);
  prevBtn = clonedPrev;

  let nextBtn = $("#onboarding-next");
  const clonedNext = nextBtn.cloneNode(true);
  nextBtn.parentNode.replaceChild(clonedNext, nextBtn);
  nextBtn = clonedNext;

  // 渲染进度点
  const renderDots = () => {
    dotsEl.innerHTML = Array.from({ length: totalSteps }, (_, i) =>
      `<span class="onboarding-dot ${i + 1 === step ? "active" : ""}"></span>`
    ).join("");
  };

  const renderStep = () => {
    steps.forEach((el) => el.classList.toggle("hidden", Number(el.dataset.step) !== step));
    prevBtn.disabled = step === 1;
    nextBtn.textContent = step === totalSteps ? "开始使用" : "下一步";
    renderDots();
  };

  const liteBootLabel = $("#onboarding-lite-bootstrap");
  if (liteBootLabel) {
    liteBootLabel.hidden = true;
    request("/api/models/default-download").then((dl) => {
      if (dl && dl.installed === false) liteBootLabel.hidden = false;
    }).catch(() => {});
  }

  prevBtn.addEventListener("click", () => {
    if (step > 1) { step--; renderStep(); }
  });
  nextBtn.addEventListener("click", () => {
    if (step < totalSteps) { step++; renderStep(); }
    else {
      if (liteBootLabel && !liteBootLabel.hidden && $("#onboarding-auto-prepare-model")?.checked) {
        void startSilentLiteModelDownload();
      }
      dlg.close();
    }
  });

  // 无论以何种方式关闭（Esc、backdrop、按钮）都标记为已引导
  const onClose = () => {
    markOnboarded();
    dlg.removeEventListener("close", onClose);
  };
  dlg.addEventListener("close", onClose);

  renderStep();
  dlg.showModal();
}

// 渐进式引导：首次触发特定行为时 toast 提示，每个引导点仅显示一次
function progressiveHint(key, title, message) {
  const storageKey = `pocket-memory-hint-${key}`;
  try {
    if (localStorage.getItem(storageKey) === "1") return;
    localStorage.setItem(storageKey, "1");
  } catch (e) { /* ignore */ }
  // 延迟 1.5s 让用户先看到操作结果
  setTimeout(() => showToast(title, message), 1500);
}

// Ctrl+P 首次使用提示
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "p" && !e.shiftKey) {
    progressiveHint("ctrl-p", "快速跳转", "按 Ctrl+P 可随时跳转到任意笔记，支持模糊搜索。");
  }
}, { once: true });

// ==================== 双链补全 [[笔记标题]] ====================
const wikiCompleteState = {
  active: false,      // 是否正在显示补全
  editor: null,       // 当前编辑器元素（contenteditable 或 textarea）
  items: [],          // 候选笔记列表
  index: 0,           // 当前选中索引
  query: "",          // [[ 后输入的查询文本
  range: null,        // contenteditable 的光标位置（用于定位弹窗）
};

function openWikiComplete(editor, query, rect) {
  wikiCompleteState.active = true;
  wikiCompleteState.editor = editor;
  wikiCompleteState.query = query;
  // 从全量笔记列表筛选
  const allNotes = state.allNotes || state.notes || [];
  const q = query.toLowerCase();
  let candidates;
  if (!q) {
    candidates = allNotes.slice(0, 10);
  } else {
    candidates = allNotes
      .filter((n) => (n.title || "").toLowerCase().includes(q))
      .slice(0, 10);
  }
  wikiCompleteState.items = candidates;
  wikiCompleteState.index = 0;
  renderWikiCompleteList(rect);
}

function renderWikiCompleteList(rect) {
  const panel = $("#wiki-complete");
  const listEl = $("#wiki-complete-list");
  listEl.innerHTML = "";
  if (!wikiCompleteState.items.length) {
    listEl.innerHTML = `<li class="wiki-complete-empty">未找到匹配笔记，按 Esc 取消</li>`;
  } else {
    wikiCompleteState.items.forEach((note, i) => {
      const li = document.createElement("li");
      li.className = i === wikiCompleteState.index ? "selected" : "";
      li.textContent = note.title || "未命名笔记";
      li.addEventListener("mousedown", (e) => {
        e.preventDefault(); // 防止编辑器失焦
        wikiCompleteState.index = i;
        insertWikiLink();
      });
      listEl.appendChild(li);
    });
  }
  // 仅在有 rect 时定位（键盘导航时不重定位）
  if (rect) {
    panel.style.left = `${rect.left}px`;
    panel.style.top = `${rect.bottom + 4}px`;
  }
  panel.classList.remove("hidden");
}

function closeWikiComplete() {
  wikiCompleteState.active = false;
  wikiCompleteState.editor = null;
  wikiCompleteState.items = [];
  wikiCompleteState.index = 0;
  $("#wiki-complete").classList.add("hidden");
}

function insertWikiLink() {
  const note = wikiCompleteState.items[wikiCompleteState.index];
  if (!note) return;
  const editor = wikiCompleteState.editor;
  const title = note.title || "未命名笔记";
  const linkText = `[[${title}]]`;

  if (editor.tagName === "TEXTAREA") {
    // textarea：在光标位置插入
    const start = editor.selectionStart;
    const end = editor.selectionEnd;
    // 找到 [[ 的位置，替换到光标处
    const before = editor.value.substring(0, start);
    const after = editor.value.substring(end);
    const bracketPos = before.lastIndexOf("[[");
    if (bracketPos >= 0) {
      const newBefore = before.substring(0, bracketPos);
      editor.value = newBefore + linkText + after;
      const newCursor = newBefore.length + linkText.length;
      editor.setSelectionRange(newCursor, newCursor);
    }
  } else {
    // contenteditable：用 Selection API 插入文本节点
    const sel = window.getSelection();
    if (!sel.rangeCount) { closeWikiComplete(); return; }
    const range = sel.getRangeAt(0);
    // 找到 [[ 开始的位置，删除到当前光标
    const node = range.startContainer;
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.textContent;
      const offset = range.startOffset;
      const before = text.substring(0, offset);
      const after = text.substring(offset);
      const bracketPos = before.lastIndexOf("[[");
      if (bracketPos >= 0) {
        const newText = before.substring(0, bracketPos) + linkText + after;
        node.textContent = newText;
        const newOffset = bracketPos + linkText.length;
        const newRange = document.createRange();
        newRange.setStart(node, newOffset);
        newRange.setEnd(node, newOffset);
        sel.removeAllRanges();
        sel.addRange(newRange);
      }
    }
  }
  // 触发 input 事件让编辑器感知变化
  editor.dispatchEvent(new Event("input", { bubbles: true }));
  closeWikiComplete();
}

// 监听编辑器输入，检测 [[ 触发补全
document.addEventListener("input", (event) => {
  const editor = event.target;
  if (!editor) return;
  // 只处理 contenteditable 笔记内容和 textarea 录入条
  const isEditable = editor.classList?.contains("note-content") && editor.classList?.contains("editable");
  const isTextarea = editor.id === "inline-content";
  if (!isEditable && !isTextarea) return;

  // 获取光标前的文本
  let textBeforeCursor = "";
  let rect = null;
  if (editor.tagName === "TEXTAREA") {
    const start = editor.selectionStart;
    textBeforeCursor = editor.value.substring(0, start);
    // textarea 光标坐标估算（用 mirror div 更准，但简化处理用编辑器位置）
    rect = editor.getBoundingClientRect();
    rect = { left: rect.left + 20, bottom: rect.top + 30 };
  } else {
    const sel = window.getSelection();
    if (!sel.rangeCount) { closeWikiComplete(); return; }
    const range = sel.getRangeAt(0);
    textBeforeCursor = range.startContainer.textContent?.substring(0, range.startOffset) || "";
    // 获取光标坐标用于定位弹窗
    const tempRange = range.cloneRange();
    tempRange.collapse(true);
    let caretRect = tempRange.getBoundingClientRect();
    if (caretRect.left === 0 && caretRect.top === 0) {
      // contenteditable 有时拿不到坐标，用编辑器位置
      const editorRect = editor.getBoundingClientRect();
      caretRect = { left: editorRect.left + 20, bottom: editorRect.top + 30 };
    }
    rect = caretRect;
  }

  // 检测 [[ 模式：光标前有 [[，且 [[ 后没有 ]]
  const lastOpen = textBeforeCursor.lastIndexOf("[[");
  if (lastOpen < 0) { closeWikiComplete(); return; }
  const afterBracket = textBeforeCursor.substring(lastOpen + 2);
  if (afterBracket.includes("]]")) { closeWikiComplete(); return; }
  // 查询文本不超过 30 字（避免误触发）
  if (afterBracket.length > 30) { closeWikiComplete(); return; }

  openWikiComplete(editor, afterBracket, rect);
});

// 补全弹窗键盘导航
document.addEventListener("keydown", (e) => {
  if (!wikiCompleteState.active) return;
  const panel = $("#wiki-complete");
  if (panel.classList.contains("hidden")) return;

  if (e.key === "ArrowDown") {
    e.preventDefault();
    wikiCompleteState.index = Math.min(wikiCompleteState.index + 1, wikiCompleteState.items.length - 1);
    renderWikiCompleteList(null);
  } else if (e.key === "ArrowUp") {
    e.preventDefault();
    wikiCompleteState.index = Math.max(wikiCompleteState.index - 1, 0);
    renderWikiCompleteList(null);
  } else if (e.key === "Enter") {
    e.preventDefault();
    e.stopPropagation();
    insertWikiLink();
  } else if (e.key === "Escape") {
    e.preventDefault();
    closeWikiComplete();
  }
}, true); // 捕获阶段，优先于编辑器默认行为

// 点击外部关闭补全
document.addEventListener("mousedown", (event) => {
  if (!wikiCompleteState.active) return;
  if (!event.target.closest("#wiki-complete")) {
    closeWikiComplete();
  }
});

// 初始化时检查是否需要 onboarding（延迟到 DOM 就绪）
setTimeout(showOnboardingIfNeeded, 800);

// 知识图谱的独立 Canvas 视图由 graph-light.js 提供。

/* ---------- 资料汇编：选择资料 -> 模板编排 -> 编辑/导出 ---------- */
let reportTemplates = [];

function cleanReportSourceLabel(value = "") {
  return String(value || "未命名资料")
    .replace(/\|/g, " ")
    .replace(/^\s*#{1,6}\s*/, "")
    .replace(/\s+/g, " ")
    .replace(/^[\s\-·]+|[\s\-·]+$/g, "")
    .slice(0, 140) || "未命名资料";
}

function reportSourceDetails(source) {
  if (source.kind === "note") {
    const note = (state.allNotes || []).find((item) => Number(item.id) === Number(source.id));
    return { ...source, label: cleanReportSourceLabel(note?.title || "已删除笔记"), meta: "笔记" };
  }
  const document = (state.documents || []).find((item) => Number(item.id) === Number(source.id));
  return { ...source, label: cleanReportSourceLabel(document?.original_name || "已删除文档"), meta: "文档" };
}

function renderReportSelectedSources() {
  const sources = selectedReportSources().map(reportSourceDetails);
  const list = $("#report-selected-list");
  if (!list) return;
  list.innerHTML = sources.map((source) => `<div class="report-selected-item"><span><strong>${escapeHtml(source.label)}</strong><small>${escapeHtml(source.meta)}</small></span><button class="ghost" type="button" data-report-remove-source="${escapeHtml(reportSourceKey(source.kind, source.id))}" title="移除此资料">×</button></div>`).join("") || `<p class="muted">尚未选择资料。</p>`;
}

function updateReportTemplateHint() {
  const current = reportTemplates.find((item) => item.id === $("#report-template")?.value);
  const hint = $("#report-template-hint");
  if (hint) hint.textContent = current?.description || "";
}

function evidenceButton(item) {
  return `<button class="report-evidence" type="button" contenteditable="false" data-report-evidence-kind="${escapeHtml(item.source_kind)}" data-report-evidence-id="${item.source_id}" data-report-evidence-target-note-id="${item.target_note_id || ""}" data-report-evidence-chunk-id="${item.chunk_id || ""}" data-report-evidence-title="${escapeHtml(item.source_label)}" data-report-evidence-text="${escapeHtml(item.text)}">来源 · ${escapeHtml(item.source_label)} / ${escapeHtml(item.location)}</button>`;
}

function reportClaimSourceButton(claim, index) {
  return `<button class="report-evidence" type="button" contenteditable="false" data-report-evidence-kind="${escapeHtml(claim.source_kind)}" data-report-evidence-id="${claim.source_id}" data-report-evidence-target-note-id="${claim.target_note_id || ""}" data-report-evidence-chunk-id="${claim.chunk_id || ""}" data-report-evidence-title="${escapeHtml(claim.source_label)}" data-report-evidence-text="${escapeHtml(claim.quote)}">来源[${index}] · ${escapeHtml(claim.source_label)} / ${escapeHtml(claim.location)}</button>`;
}

function renderReportDraft(draft) {
  const sourceNames = (draft.sources || []).map((source) => escapeHtml(source.label)).join("、");
  const orderedClaims = (draft.sections || []).flatMap((section) => section.claims || []);
  const claimById = new Map(orderedClaims.map((claim) => [claim.id, claim]));
  const referenceNumbers = new Map(orderedClaims.map((claim, index) => [claim.id, index + 1]));
  const citationButtons = (claimIds = []) => claimIds.map((claimId) => {
    const claim = claimById.get(claimId);
    return claim ? reportClaimSourceButton(claim, referenceNumbers.get(claimId)) : "";
  }).join("");
  const sections = (draft.sections || []).map((section, index) => {
    const claims = (section.claims || []).map((claim) => {
      const referenceNumber = referenceNumbers.get(claim.id);
      return `<article class="report-claim"><div class="report-claim-topline"><p class="report-claim-text">${escapeHtml(claim.text)}</p></div><details class="report-evidence-detail"><summary>查看原文证据</summary><blockquote>“${escapeHtml(claim.quote)}”</blockquote>${reportClaimSourceButton(claim, referenceNumber)}</details></article>`;
    }).join("");
    return `<section class="report-section"><div class="report-section-number">0${index + 1}</div><div><h2>${escapeHtml(section.title)}</h2><p class="report-section-lead">${escapeHtml(section.intro || "")}</p><div class="report-section-citations">${citationButtons(section.claim_ids || [])}</div><div class="report-claim-list">${claims}</div></div></section>`;
  }).join("");
  const summary = draft.summary || {};
  return `<article class="report-sheet"><header class="report-sheet-header"><p>POCKET MEMORY · 本地资料汇编</p><h1>${escapeHtml(draft.title)}</h1><div>${escapeHtml(draft.template_label)}</div></header><section class="report-intro report-summary"><span class="report-kicker">AI 归纳摘要</span><p>${escapeHtml(summary.text || "已根据所选资料完成编排。")}</p><div class="report-summary-citations">${citationButtons(summary.claim_ids || [])}</div></section>${sections}<footer class="report-sheet-footer"><strong>资料范围</strong><br>${sourceNames || "无"}</footer></article>`;
}

function showReportGenerationProgress() {
  const preview = $("#report-preview");
  const startedAt = Date.now();
  const stages = [
    [0, "核验资料", "检查每条内容是否能回到原文定位。"],
    [2600, "提取事实", "从资料中提炼可引用的事实，不把推测写进文稿。"],
    [10500, "组织章节", "根据资料主题编排摘要与章节结构。"],
  ];
  const render = () => {
    const elapsed = Math.floor((Date.now() - startedAt) / 1000);
    const activeIndex = stages.reduce((current, stage, index) => (
      elapsed * 1000 >= stage[0] ? index : current
    ), 0);
    preview.innerHTML = `<section class="report-generation" role="status" aria-live="polite">
      <div class="report-generation-orbit" aria-hidden="true"><span></span><i></i><b></b></div>
      <div class="report-generation-copy"><p class="report-generation-kicker">本地 AI 正在工作</p><h3>正在编排这份资料汇编</h3><p>资料越长、事实越多，所需时间会不同。你可以先核对左侧已选资料。</p></div>
      <ol class="report-generation-steps">${stages.map(([_, label, detail], index) => {
        const stateName = index < activeIndex ? "done" : index === activeIndex ? "active" : "";
        return `<li class="${stateName}"><span>${index < activeIndex ? "✓" : `0${index + 1}`}</span><div><strong>${escapeHtml(label)}</strong><small>${escapeHtml(detail)}</small></div></li>`;
      }).join("")}</ol>
      <div class="report-generation-elapsed">已用时 <strong>${elapsed}</strong> 秒</div>
    </section>`;
  };
  preview.contentEditable = "false";
  preview.classList.add("is-generating");
  render();
  const timer = window.setInterval(render, 500);
  return () => {
    window.clearInterval(timer);
    preview.classList.remove("is-generating");
  };
}

async function openReportDialog() {
  if (state.reportSelection.size < 1) {
    showToast("请选择资料", "在中间列表中勾选笔记或文档后继续");
    return;
  }
  try {
    reportTemplates = await request("/api/reports/templates");
    const select = $("#report-template");
    select.innerHTML = reportTemplates.map((item) => `<option value="${escapeHtml(item.id)}">${escapeHtml(item.label)}</option>`).join("");
    updateReportTemplateHint();
    renderReportSelectedSources();
    const title = $("#report-title");
    if (!title.value.trim()) title.value = "我的资料汇编";
    $("#report-dialog").showModal();
  } catch (error) {
    showToast("无法打开资料汇编", error.message);
  }
}

function leaveReportSelection({ clear = false } = {}) {
  state.reportSelectionMode = false;
  if (clear) state.reportSelection.clear();
  renderTimeline();
}

function exportReportHtml() {
  const preview = $("#report-preview");
  const title = $("#report-title").value.trim() || "Pocket Memory 资料汇编";
  const exportNode = preview.cloneNode(true);
  exportNode.querySelectorAll("[data-report-evidence-id]").forEach((button) => {
    const source = button.dataset.reportEvidenceTitle || "原始资料";
    const location = button.textContent.replace(/^来源\[\d+\]\s*·\s*/, "");
    const reference = document.createElement("p");
    reference.className = "report-export-reference";
    reference.textContent = `核验来源：${location || source}`;
    button.replaceWith(reference);
  });
  exportNode.querySelectorAll("[contenteditable]").forEach((element) => element.removeAttribute("contenteditable"));
  const stylesheet = `body{margin:0;background:#f3f7f6;color:#193338;font:16px/1.8 "Microsoft YaHei",Arial,sans-serif}.report-sheet{max-width:920px;margin:0 auto;padding:42px 7vw 70px}.report-sheet-header{padding:25px 30px;background:linear-gradient(135deg,#0c837d,#29aca3);color:#fff;border-radius:12px}.report-sheet-header p{margin:0 0 4px;font-size:10px;letter-spacing:1.2px}.report-sheet-header h1{margin:0 0 6px;font-size:31px;line-height:1.2}.report-sheet-header div{font-size:13px}.report-intro{margin:26px 0 34px;padding:20px 24px;border-left:4px solid #1b9e95;background:#fff;border-radius:8px;box-shadow:0 8px 22px rgba(25,82,77,.06)}.report-intro p{margin:5px 0 0}.report-kicker{color:#158c84;font-size:11px;font-weight:800;letter-spacing:.9px}.report-summary>p{max-width:790px;color:#24494a;font-size:16px;font-weight:600;line-height:1.85}.report-summary-citations,.report-section-citations{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px}.report-quality{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.report-quality span{padding:3px 10px;border-radius:999px;background:#e3f4ef;color:#177a73;font-size:12px}.report-section{display:grid;grid-template-columns:50px 1fr;gap:18px;margin:34px 0}.report-section-number{color:#10978e;font-size:18px;font-weight:700;padding-top:5px}.report-section h2{margin:0 0 12px;font-size:25px}.report-section-lead{max-width:790px;margin:0;color:#53706d;font-size:15px;line-height:1.8}.report-claim-list{display:grid;gap:12px;margin-top:14px}.report-claim{padding:18px 20px;background:#fff;border:1px solid #dbe9e5;border-radius:8px;box-shadow:0 8px 20px rgba(25,82,77,.045)}.report-claim-topline{display:flex;gap:12px;align-items:flex-start}.report-claim-text{margin:0;font-weight:600}.report-evidence-detail{margin-top:10px}.report-evidence-detail summary{color:#5d8680;font-size:13px;cursor:pointer}.report-evidence-detail blockquote{margin:10px 0 0;padding:9px 12px;border-left:3px solid #a7ddd4;background:#f3faf8;color:#49696a;font-size:14px}.report-export-reference{margin:10px 0 0;color:#167f77;font-size:12px}.report-sheet-footer{margin-top:48px;padding-top:20px;border-top:1px solid #cfe2dd;color:#607a7a;font-size:13px}@media(max-width:640px){.report-sheet{padding:24px 18px}.report-sheet-header{padding:22px}.report-sheet-header h1{font-size:27px}.report-section{grid-template-columns:1fr}.report-section-number{padding:0}}`;
  const html = `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeHtml(title)}</title><style>${stylesheet}</style></head><body>${exportNode.innerHTML}</body></html>`;
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `${title.replace(/[\\/:*?"<>|]/g, "-")}.html`;
  link.click();
  URL.revokeObjectURL(link.href);
}

$("#report-button").addEventListener("click", () => {
  const count = readCompilationCart().length;
  window.location.href = count > 0 ? "/reports.html?from_cart=1" : "/reports.html";
});

$("#report-cancel-selection").addEventListener("click", () => leaveReportSelection({ clear: true }));
$("#report-next").addEventListener("click", openReportDialog);
$("#report-back-to-selection").addEventListener("click", () => {
  $("#report-dialog").close();
  state.reportSelectionMode = true;
  renderTimeline();
});
$("#report-template").addEventListener("change", updateReportTemplateHint);
$("#report-selected-list").addEventListener("click", (event) => {
  const button = event.target.closest("[data-report-remove-source]");
  if (!button) return;
  state.reportSelection.delete(button.dataset.reportRemoveSource);
  renderReportSelectedSources();
  renderReportSelectionBar();
});
$("#report-generate").addEventListener("click", async () => {
  const title = $("#report-title").value.trim();
  if (!title) { showToast("请输入汇编标题", "例如：项目复盘或方案介绍"); return; }
  const button = $("#report-generate");
  button.disabled = true;
  button.classList.add("is-loading");
  button.textContent = "正在编排文稿...";
  const stopProgress = showReportGenerationProgress();
  try {
    const draft = await request("/api/reports/draft", { method: "POST", body: JSON.stringify({ title, template: $("#report-template").value, sources: selectedReportSources() }) });
    state.reportDraft = draft;
    const preview = $("#report-preview");
    preview.innerHTML = renderReportDraft(draft);
    preview.contentEditable = "true";
    $("#report-export").disabled = false;
    showToast("文稿已生成", "正文可直接编辑；每一项都保留原始资料入口");
  } catch (error) {
    $("#report-preview").innerHTML = `<p class="muted">文稿未能生成：${escapeHtml(error.message || "请检查已选资料后重试")}</p>`;
    showToast("生成失败", error.message);
  } finally {
    stopProgress();
    button.disabled = false;
    button.classList.remove("is-loading");
    button.textContent = "生成文稿";
  }
});
$("#report-export").addEventListener("click", exportReportHtml);
$("#report-preview").addEventListener("click", async (event) => {
  const evidence = event.target.closest("[data-report-evidence-id]");
  if (!evidence) return;
  const id = Number(evidence.dataset.reportEvidenceId);
  const kind = evidence.dataset.reportEvidenceKind;
  const chunkId = Number(evidence.dataset.reportEvidenceChunkId) || null;
  const targetNoteId = Number(evidence.dataset.reportEvidenceTargetNoteId) || null;
  const url = kind === "document"
    ? `/api/documents/${id}/file${chunkId ? `?chunk_id=${chunkId}` : ""}`
    : `/api/notes/${id}${targetNoteId && targetNoteId !== id ? `?tab_id=${targetNoteId}` : ""}`;
  await openDoc(url, evidence.dataset.reportEvidenceTitle, evidence.dataset.reportEvidenceText);
});

// A narrow bridge keeps the office tools separate from the editor and RAG UI.
window.PocketOfficeHost = {
  library: () => draftVault.library,
  getCurrent() {
    const editor = currentNoteEditor();
    if (editor) {
      const id = Number(editor.dataset.noteId);
      const note = state.draftNoteSources.get(id) || state.allNotes.find(item => Number(item.id) === id);
      const text = editor.querySelector('.note-empty-body') ? '' : editableContentToMarkdown(editor);
      return {text, source:{note_id:id, title:note?.title || '当前笔记'}};
    }
    if (state.newNoteDraft) {
      syncNewNoteDraftFromDom();
      return {text:state.newNoteDraft.content || '', source:null};
    }
    return null;
  },
  async openNote(source) {
    if (!source?.note_id) return;
    // Source preview resolves the exact note/tab ID even under active filters.
    await openDoc(`/api/notes/${Number(source.note_id)}`, source.title || '原笔记', '');
  },
  refresh: () => refresh(),
};

/* ---- Phase 1 Workbench Polish: Compilation Cart, Citation Hover Peek & Performance Mode ---- */

function readCompilationCart() {
  try {
    const raw = localStorage.getItem("pm-compilation-cart-v1");
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter((item) => item
      && (item.kind === "note" || item.kind === "document")
      && Number.isSafeInteger(Number(item.id))
      && Number(item.id) > 0)
      .slice(0, 8)
      .map((item) => ({ kind: item.kind, id: Number(item.id), title: String(item.title || "") }));
  } catch (_) {
    return [];
  }
}

function writeCompilationCart(items) {
  try {
    if (!items || !items.length) localStorage.removeItem("pm-compilation-cart-v1");
    else localStorage.setItem("pm-compilation-cart-v1", JSON.stringify(items.slice(0, 8)));
  } catch (_) { /* ignore storage quota errors */ }
  syncCompilationCartDom();
}

function isInCompilationCart(kind, id) {
  const targetId = Number(id);
  return readCompilationCart().some((item) => item.kind === kind && item.id === targetId);
}

function toggleCompilationCartItem(kind, id, title = "") {
  const numId = Number(id);
  if (!Number.isSafeInteger(numId) || numId <= 0) return false;
  const items = readCompilationCart();
  const idx = items.findIndex((item) => item.kind === kind && item.id === numId);
  if (idx >= 0) {
    items.splice(idx, 1);
    writeCompilationCart(items);
    return false;
  }
  if (items.length >= 8) {
    showToast("汇编篮最多暂存 8 份资料", "可先进入资料汇编生成一份文稿，或移除部分资料");
    return false;
  }
  items.push({ kind, id: numId, title: String(title || (kind === "document" ? "导入文档" : "笔记")) });
  writeCompilationCart(items);
  return true;
}

function syncCompilationCartDom() {
  const items = readCompilationCart();
  const count = items.length;
  document.body.classList.toggle("has-compilation-cart", count > 0);
  const badge = $("#report-cart-badge");
  if (badge) {
    badge.hidden = count === 0;
    badge.textContent = String(count);
  }
  const bar = $("#compilation-cart-bar");
  if (bar) {
    bar.hidden = count === 0;
    if (count > 0) {
      const previewNames = items.slice(0, 2).map((item) => item.title || "资料").join("、");
      const suffix = count > 2 ? ` 等` : "";
      bar.innerHTML = `
        <span class="compilation-cart-summary" title="${escapeHtml(items.map((i) => i.title).join("、"))}">汇编篮已选 <b>${count}</b> 份（${escapeHtml(previewNames)}${suffix}）</span>
        <button type="button" class="compilation-cart-go" data-cart-action="go">去生成文稿 ↗</button>
        <button type="button" class="compilation-cart-clear" data-cart-action="clear" title="清空汇编暂存篮">清空</button>`;
    }
  }
  document.querySelectorAll("[data-cart-toggle]").forEach((btn) => {
    const inCart = isInCompilationCart(btn.dataset.cartKind, btn.dataset.cartId);
    btn.classList.toggle("active", inCart);
    if (btn.classList.contains("cart-action-btn")) {
      btn.textContent = inCart ? "✓" : "＋";
      btn.title = inCart ? "从汇编篮移除" : "加入资料汇编篮";
      btn.setAttribute("aria-label", btn.title);
    } else if (btn.classList.contains("citation-peek-btn")) {
      btn.textContent = inCart ? "✓ 已在汇编篮" : "＋加入汇编篮";
    } else if (btn.closest(".note-mark-actions")) {
      btn.textContent = inCart ? "✓ 汇编篮" : "＋汇编";
      btn.title = inCart ? "从汇编篮移除" : "加入资料汇编暂存篮";
    } else {
      btn.textContent = inCart ? "✓ 已入汇编篮" : "＋加入汇编篮";
      btn.title = inCart ? "从汇编篮移除" : "加入资料汇编暂存篮";
    }
  });
}

document.addEventListener("click", (event) => {
  const toggleBtn = event.target.closest("[data-cart-toggle]");
  if (toggleBtn) {
    event.preventDefault();
    event.stopPropagation();
    toggleCompilationCartItem(toggleBtn.dataset.cartKind, toggleBtn.dataset.cartId, toggleBtn.dataset.cartTitle);
    return;
  }
  const cartAction = event.target.closest("[data-cart-action]");
  if (cartAction) {
    event.preventDefault();
    if (cartAction.dataset.cartAction === "go") {
      window.location.href = "/reports.html?from_cart=1";
    } else if (cartAction.dataset.cartAction === "clear") {
      writeCompilationCart([]);
    }
  }
});

/* ---- Citation [1] Hover / Focus Peek Popover ---- */
(() => {
  let showTimer = null;
  let hideTimer = null;
  let activeAnchor = null;

  function hidePeek() {
    clearTimeout(showTimer);
    clearTimeout(hideTimer);
    activeAnchor = null;
    const pop = $("#citation-peek-popover");
    if (pop) pop.hidden = true;
  }

  function positionPeek(pop, anchor) {
    const rect = anchor.getBoundingClientRect();
    const popRect = pop.getBoundingClientRect();
    const margin = 10;
    let left = rect.left + rect.width / 2 - popRect.width / 2;
    left = Math.max(12, Math.min(left, window.innerWidth - popRect.width - 12));
    // Place strictly above or below the citation link so we never cover its click target.
    let top = rect.top - popRect.height - margin;
    if (top < 12) {
      top = rect.bottom + margin;
    }
    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  function showPeekFor(anchor) {
    const pop = $("#citation-peek-popover");
    if (!pop || !anchor || !anchor.isConnected) return;
    const title = anchor.dataset.docTitle || "参考资料";
    const evidence = String(anchor.dataset.docEvidence || "").trim();
    const location = anchor.dataset.docLocation || "本地来源";
    const cartKind = anchor.dataset.docCartKind || "";
    const cartId = anchor.dataset.docCartId || "";
    const inCart = cartKind && cartId ? isInCompilationCart(cartKind, cartId) : false;
    const quoteHtml = evidence
      ? `<mark>${escapeHtml(evidence.length > 220 ? `${evidence.slice(0, 220)}…` : evidence)}</mark>`
      : '<span class="muted">点击打开完整参考原文核对上下文。</span>';
    const cartBtn = cartKind && cartId
      ? `<button type="button" class="citation-peek-btn${inCart ? " active" : ""}" data-cart-toggle="1" data-cart-kind="${escapeHtml(cartKind)}" data-cart-id="${escapeHtml(cartId)}" data-cart-title="${escapeHtml(title)}">${inCart ? "✓ 已在汇编篮" : "＋加入汇编篮"}</button>`
      : "";
    activeAnchor = anchor;
    pop.innerHTML = `
      <div class="citation-peek-head">
        <span class="citation-peek-title">${escapeHtml(title)}</span>
        <span class="citation-peek-loc">${escapeHtml(location)}</span>
      </div>
      <div class="citation-peek-quote">${quoteHtml}</div>
      <div class="citation-peek-actions">
        <button type="button" class="citation-peek-btn" data-peek-open="1">定位完整原文 ↗</button>
        ${cartBtn}
      </div>`;
    pop.hidden = false;
    positionPeek(pop, anchor);
  }

  const panel = $("#answer-panel");
  const pop = $("#citation-peek-popover");
  if (panel && pop) {
    panel.addEventListener("mouseover", (event) => {
      const link = event.target.closest("a.answer-citation, a.answer-source-label");
      if (!link) return;
      clearTimeout(hideTimer);
      if (activeAnchor === link && !pop.hidden) return;
      clearTimeout(showTimer);
      showTimer = setTimeout(() => showPeekFor(link), 140);
    });
    panel.addEventListener("mouseout", (event) => {
      const link = event.target.closest("a.answer-citation, a.answer-source-label");
      if (!link) return;
      clearTimeout(showTimer);
      hideTimer = setTimeout(hidePeek, 180);
    });
    panel.addEventListener("focusin", (event) => {
      const link = event.target.closest("a.answer-citation, a.answer-source-label");
      if (link) showPeekFor(link);
    });
    panel.addEventListener("focusout", (event) => {
      const link = event.target.closest("a.answer-citation, a.answer-source-label");
      if (link) hideTimer = setTimeout(hidePeek, 150);
    });
    panel.addEventListener("mousedown", (event) => {
      if (event.target.closest("a.answer-citation, a.answer-source-label")) hidePeek();
    });
    pop.addEventListener("mouseenter", () => clearTimeout(hideTimer));
    pop.addEventListener("mouseleave", () => { hideTimer = setTimeout(hidePeek, 150); });
    pop.addEventListener("click", (event) => {
      if (event.target.closest("[data-peek-open]")) {
        event.preventDefault();
        const target = activeAnchor;
        hidePeek();
        target?.click();
      }
    });
    window.addEventListener("scroll", hidePeek, true);
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !pop.hidden) hidePeek();
    });
  }
})();

/* ---- Hardware Profile & Performance Mode Controls ---- */
function formatHardwareProfileSummary(profile = {}, modeOverride = null) {
  const mode = modeOverride || profile.mode || "auto";
  const modeMeta = {
    auto: { icon: "⚡", short: "自动识别", name: "自动识别（推荐）" },
    eco: { icon: "🍃", short: "办公静音", name: "办公静音省电" },
    balanced: { icon: "⚖️", short: "均衡模式", name: "均衡模式" },
    turbo: { icon: "🚀", short: "性能满血", name: "性能满血" },
  }[mode] || { icon: "⚡", short: "自动识别", name: "自动识别" };

  if (!profile || !profile.logical_cores) {
    return { pillText: `${modeMeta.icon} ${modeMeta.short}`, detailText: `当前档位：${modeMeta.name}` };
  }
  const gpuActive = Boolean(profile.gpu_offload_supported && Number(profile.llm_n_gpu_layers) !== 0);
  const archText = profile.is_hybrid
    ? `${profile.performance_cores}大核+${profile.efficiency_cores}能效核`
    : `${profile.physical_cores}物理核 / ${profile.logical_cores}线程`;
  const accelText = gpuActive ? "GPU 显卡卸载已开启" : `推理 ${profile.llm_threads} 线程 · 纯本机运行`;
  const shortDetail = gpuActive ? "GPU 加速" : `${profile.llm_threads}核调度`;
  return {
    pillText: `${modeMeta.icon} ${modeMeta.short} · ${shortDetail}`,
    detailText: `本机硬件：${archText} · ${accelText}`,
  };
}

function renderHardwareProfileUi(profile = {}, modeOverride = null) {
  const mode = modeOverride || profile?.mode || "auto";
  const { pillText, detailText } = formatHardwareProfileSummary(profile || {}, mode);
  const pillLabel = $("#sidebar-perf-label");
  if (pillLabel) pillLabel.textContent = pillText;
  const pillBtn = $("#sidebar-perf-btn");
  if (pillBtn) pillBtn.title = `${detailText}（点击切换性能档位）`;
  const summaryEl = $("#hardware-profile-summary");
  if (summaryEl) summaryEl.textContent = detailText;
  document.querySelectorAll("[data-perf-mode]").forEach((btn) => {
    const activeMode = btn.dataset.perfMode === mode;
    btn.classList.toggle("active", activeMode);
    btn.setAttribute("aria-checked", String(activeMode));
  });
}

async function applyPerformanceMode(mode) {
  try {
    const result = await request("/api/settings/performance-mode", {
      method: "POST",
      body: JSON.stringify({ mode }),
    });
    renderHardwareProfileUi(result.hardware_profile, result.performance_mode);
    const names = { auto: "自动识别", eco: "办公静音省电", balanced: "均衡模式", turbo: "性能满血" };
    showToast(`已切换为「${names[result.performance_mode] || result.performance_mode}」`, "新的硬件线程与加速策略将在下次推理时自动生效");
  } catch (err) {
    showToast("性能档位保存失败", err.message || "请确认本地服务正常运行");
  }
}

(() => {
  const sidebarBtn = $("#sidebar-perf-btn");
  const quickMenu = $("#perf-quick-menu");
  if (sidebarBtn && quickMenu) {
    sidebarBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      const willOpen = quickMenu.hidden;
      quickMenu.hidden = !willOpen;
      sidebarBtn.setAttribute("aria-expanded", String(willOpen));
    });
    quickMenu.addEventListener("click", (event) => {
      const opt = event.target.closest("[data-perf-mode]");
      if (!opt) return;
      event.stopPropagation();
      quickMenu.hidden = true;
      sidebarBtn.setAttribute("aria-expanded", "false");
      void applyPerformanceMode(opt.dataset.perfMode);
    });
    document.addEventListener("click", (event) => {
      if (!quickMenu.hidden && !event.target.closest(".perf-mode-quick-wrap")) {
        quickMenu.hidden = true;
        sidebarBtn.setAttribute("aria-expanded", "false");
      }
    });
  }
  const settingsGroup = $("#performance-mode-group");
  if (settingsGroup) {
    settingsGroup.addEventListener("click", (event) => {
      const btn = event.target.closest("[data-perf-mode]");
      if (!btn) return;
      void applyPerformanceMode(btn.dataset.perfMode);
    });
  }
  syncCompilationCartDom();
})();

/* ---- Phase 2: Dual-Mode Intelligence, Silent Lite Model Bootstrap & MCP ---- */

function phase2Store() {
  if (!window.__pmPhase2) {
    window.__pmPhase2 = {
      presets: {},
      mcpConfig: null,
      dlTimer: null,
      hasSavedKey: false,
      maskedKey: "",
    };
  }
  return window.__pmPhase2;
}

function renderProviderTrustUi(intelStatus = {}) {
  const card = $("#local-trust-card");
  const titleEl = $("#local-trust-title");
  const badgeEl = $("#local-trust-badge");
  const shieldEl = $("#local-trust-shield");
  if (!card || !titleEl || !badgeEl) return;

  const provider = String(intelStatus.ai_provider || "local");
  const isLocalDaemon = provider === "ollama" || provider === "lmstudio";
  const isExternalNetwork = provider !== "local" && !isLocalDaemon;
  card.classList.toggle("is-remote", isExternalNetwork);

  if (provider === "local") {
    titleEl.textContent = "纯本机运行";
    badgeEl.textContent = "0 外联";
    if (shieldEl) shieldEl.title = "所有笔记、文档索引与模型推理均在本机运行，不上传云端";
  } else if (isLocalDaemon) {
    titleEl.textContent = provider === "lmstudio" ? "本机 LM Studio" : "本机 Ollama";
    badgeEl.textContent = "0 外发";
    if (shieldEl) shieldEl.title = `已连接本机推理服务（${intelStatus.remote_model_name || "本地模型"}），数据留在本机`;
  } else {
    titleEl.textContent = "增强模型连接";
    badgeEl.textContent = "仅发片段";
    if (shieldEl) shieldEl.title = `当前连接：${intelStatus.ai_provider_label || provider}（点击可一键切回纯本机私密模式）`;
  }
}

function renderLiteDownloadState(dl) {
  const settingsCard = $("#lite-model-download-card");
  const sideBox = $("#sidebar-dl-box");
  if (!dl) return;
  const installed = Boolean(dl.installed);

  // Full package users (installed === true) NEVER see any model download UI.
  if (settingsCard) {
    settingsCard.hidden = installed;
    if (!installed) {
      const total = Math.max(1, Number(dl.total_bytes || dl.expected_size || 1));
      const done = Math.max(0, Number(dl.downloaded_bytes || 0));
      const pct = Math.min(100, Math.round((done / total) * 100));
      const progress = $("#lite-dl-progress");
      const pctLabel = $("#lite-dl-percent");
      const desc = $("#lite-dl-desc");
      const startBtn = $("#lite-dl-start-btn");
      const cancelBtn = $("#lite-dl-cancel-btn");
      const active = dl.state === "downloading" || dl.state === "verifying";

      if (progress) {
        progress.hidden = !active && done === 0;
        progress.value = pct;
      }
      if (pctLabel) {
        pctLabel.textContent = dl.state === "verifying" ? "正在校验完整性…"
          : active || done > 0 ? `${pct}%（${(done / (1024 ** 3)).toFixed(2)} / ${(total / (1024 ** 3)).toFixed(2)} GB）`
          : "约 2.3 GB";
      }
      if (desc) {
        desc.textContent = dl.state === "failed" && dl.error
          ? `下载暂停：${dl.error}（支持断点续传）`
          : "当前轻量包已支持笔记记录、文档导入、图片识别、语义检索与原文直答。需要离线跨篇总结时，可一键在后台自动准备内置引擎。";
      }
      if (startBtn) {
        startBtn.disabled = active;
        startBtn.textContent = active ? "后台准备中…" : done > 0 ? "继续后台准备" : "后台准备离线引擎";
      }
      if (cancelBtn) {
        cancelBtn.hidden = !dl.can_cancel;
      }
    }
  }

  if (sideBox) {
    const activeOrPaused = !installed && (dl.state === "downloading" || dl.state === "verifying" || dl.state === "paused" || dl.state === "failed");
    sideBox.hidden = !activeOrPaused;
    if (activeOrPaused) {
      const total = Math.max(1, Number(dl.total_bytes || dl.expected_size || 1));
      const done = Math.max(0, Number(dl.downloaded_bytes || 0));
      const pct = Math.min(100, Math.round((done / total) * 100));
      const textEl = $("#sidebar-dl-text");
      const actBtn = $("#sidebar-dl-action");
      const progEl = $("#sidebar-dl-progress");
      if (progEl) progEl.value = pct;
      if (textEl) {
        textEl.textContent = dl.state === "verifying" ? "正在校验离线引擎…"
          : dl.state === "downloading" ? `后台准备引擎 ${pct}%`
          : `引擎准备已暂停 (${pct}%)`;
      }
      if (actBtn) {
        actBtn.dataset.dlMode = dl.can_cancel ? "cancel" : "resume";
        actBtn.textContent = dl.can_cancel ? "暂停" : "继续";
      }
    }
  }

  const p2 = phase2Store();
  clearTimeout(p2.dlTimer);
  if (!installed && (dl.state === "downloading" || dl.state === "verifying")) {
    p2.dlTimer = setTimeout(() => { void pollLiteModelDownload(); }, 1200);
  }
}

async function pollLiteModelDownload() {
  try {
    const dl = await request("/api/models/default-download");
    renderLiteDownloadState(dl);
    if (dl.installed) {
      showToast("离线深度总结引擎已就绪", "现在可完全断网使用跨篇智能总结与资料汇编");
      if ($("#settings-dialog")?.open) void refreshModelStatus();
    }
  } catch (_) { /* ignore transient poll failure */ }
}

async function startSilentLiteModelDownload() {
  try {
    const dl = await request("/api/models/default-download", { method: "POST", body: "{}" });
    renderLiteDownloadState(dl);
  } catch (err) {
    showToast("未能启动后台引擎准备", err.message || "可在设置 → 智能中重试");
  }
}

function renderVendorModelPills(provider) {
  const p2 = phase2Store();
  const preset = p2.presets[provider] || {};
  const models = Array.isArray(preset.models) ? preset.models : [];
  const pillsEl = $("#vendor-model-pills");
  const datalistEl = $("#provider-model-datalist");
  const currentModel = ($("#remote-model-name")?.value || "").trim();

  if (datalistEl) {
    datalistEl.innerHTML = models.map((m) => `<option value="${escapeHtml(m)}"></option>`).join("");
  }
  if (pillsEl) {
    if (!models.length) {
      pillsEl.hidden = true;
      pillsEl.innerHTML = "";
    } else {
      pillsEl.hidden = false;
      pillsEl.innerHTML = models.map((m) =>
        `<button type="button" class="model-pill-btn${currentModel === m ? " active" : ""}" data-vendor-model="${escapeHtml(m)}">${escapeHtml(m)}</button>`
      ).join("");
    }
  }
}

function syncEngineModeTabs(mode) {
  const isLocal = mode === "local";
  document.querySelectorAll("#intel-engine-mode-seg [data-engine-mode]").forEach((btn) => {
    const active = btn.dataset.engineMode === mode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  const subEl = $("#intel-source-sub");
  if (subEl) {
    subEl.textContent = isLocal
      ? "全部数据与模型推理留在本机，不发起外部联网"
      : "原文检索与核对留在本机，仅将命中片段发往所选服务生成总结";
  }
  const localBento = $("#local-engine-bento");
  const remotePanel = $("#remote-provider-panel");
  if (localBento) localBento.hidden = !isLocal;
  if (remotePanel) remotePanel.hidden = isLocal;
}

function syncProviderPanelVisibility(provider, { fromUserSwitch = false } = {}) {
  const p2 = phase2Store();
  const isLocal = provider === "local";
  syncEngineModeTabs(isLocal ? "local" : "remote");

  if (!isLocal) {
    const select = $("#ai-provider-select");
    if (select && select.value !== provider) select.value = provider;
    const preset = p2.presets[provider] || {};
    const probeBtn = $("#probe-ollama-btn");
    const chipsEl = $("#ollama-model-chips");
    const keyInput = $("#remote-api-key");
    const keyLabel = $("#remote-api-key-label");
    const urlRow = $("#remote-url-row");
    const urlInput = $("#remote-base-url");
    const modelInput = $("#remote-model-name");

    if (probeBtn) probeBtn.hidden = provider !== "ollama";
    if (chipsEl && provider !== "ollama") chipsEl.hidden = true;

    const keylessLocal = provider === "ollama" || provider === "lmstudio";
    if (keyInput) {
      keyInput.hidden = keylessLocal;
      keyInput.disabled = keylessLocal;
    }
    if (keyLabel) {
      keyLabel.textContent = keylessLocal ? "认证方式" : "访问密钥";
    }
    let keylessBadge = $("#keyless-local-note");
    if (keylessLocal && !keylessBadge && $("#remote-key-field")) {
      keylessBadge = document.createElement("span");
      keylessBadge.id = "keyless-local-note";
      keylessBadge.className = "pref-sub";
      keylessBadge.style.flex = "1";
      $("#remote-key-field").insertBefore(keylessBadge, $("#test-provider-btn"));
    }
    if (keylessBadge) {
      keylessBadge.hidden = !keylessLocal;
      keylessBadge.textContent = "本机回环连接无需密钥";
    }

    const needsManualUrl = provider === "intranet" || provider === "custom";
    const urlLabel = $("#remote-url-label");
    if (urlRow && (fromUserSwitch || needsManualUrl)) {
      urlRow.hidden = !needsManualUrl;
      if (urlLabel) urlLabel.hidden = !needsManualUrl;
    }

    if (fromUserSwitch) {
      if (urlInput && preset.base_url !== undefined) urlInput.value = preset.base_url || "";
      if (modelInput && preset.default_model !== undefined) modelInput.value = preset.default_model || "";
    } else {
      if (urlInput && (!urlInput.value.trim() || Object.values(p2.presets).some((p) => p.base_url && p.base_url === urlInput.value.trim()))) {
        urlInput.value = preset.base_url || "";
      }
      if (modelInput && (!modelInput.value.trim() || Object.values(p2.presets).some((p) => p.default_model && p.default_model === modelInput.value.trim()))) {
        modelInput.value = preset.default_model || "";
      }
    }

    renderVendorModelPills(provider);
    if (provider === "ollama") {
      void probeLocalOllamaModels();
    }
  }
}

function populateDualModeSettingsUi(settings = {}) {
  const p2 = phase2Store();
  p2.presets = settings.provider_presets || p2.presets;
  p2.mcpConfig = settings.mcp_config || p2.mcpConfig;
  p2.hasSavedKey = Boolean(settings.has_remote_api_key);
  p2.maskedKey = String(settings.masked_remote_api_key || "");
  p2.savedProvider = String(settings.ai_provider || "local");

  const provider = p2.savedProvider;
  const select = $("#ai-provider-select");
  if (select && provider !== "local") select.value = provider;
  const urlInput = $("#remote-base-url");
  if (urlInput && settings.remote_base_url) urlInput.value = settings.remote_base_url;
  const modelInput = $("#remote-model-name");
  if (modelInput && settings.remote_model_name) modelInput.value = settings.remote_model_name;
  const keyInput = $("#remote-api-key");
  if (keyInput) {
    keyInput.value = "";
    keyInput.placeholder = p2.hasSavedKey ? `已保存密钥（${p2.maskedKey}），留空保持不变` : "sk-...";
  }
  const statusEl = $("#provider-save-status");
  if (statusEl) statusEl.textContent = "";

  syncProviderPanelVisibility(provider);
  if (settings.default_model_download) {
    renderLiteDownloadState(settings.default_model_download);
  }
  renderProviderTrustUi({
    ai_provider: provider,
    ai_provider_label: p2.presets[provider]?.label || provider,
    remote_model_name: settings.remote_model_name || "",
  });
}

async function probeLocalOllamaModels() {
  const chipsEl = $("#ollama-model-chips");
  if (!chipsEl) return;
  const baseUrl = $("#remote-base-url")?.value.trim() || "http://127.0.0.1:11434";
  chipsEl.hidden = false;
  chipsEl.innerHTML = '<span class="muted">正在扫描本机 Ollama 模型…</span>';
  try {
    const res = await request(`/api/intelligence/ollama-models?base_url=${encodeURIComponent(baseUrl)}`);
    const models = res.models || [];
    if (!models.length) {
      chipsEl.innerHTML = '<span class="muted">未检测到运行中的 Ollama 模型，可手动填写模型名。</span>';
      return;
    }
    chipsEl.innerHTML = models.map((m) =>
      `<button type="button" class="ollama-chip-btn" data-ollama-pick="${escapeHtml(m.name)}">${escapeHtml(m.name)}${m.size_gb ? ` (${m.size_gb}G)` : ""}</button>`
    ).join("");
    if (!$("#remote-model-name")?.value.trim()) {
      $("#remote-model-name").value = models[0].name;
    }
  } catch (_) {
    chipsEl.innerHTML = '<span class="muted">未检测到本机 Ollama 服务。</span>';
  }
}

(() => {
  const modeSeg = $("#intel-engine-mode-seg");
  if (modeSeg) {
    modeSeg.addEventListener("click", async (event) => {
      const btn = event.target.closest("[data-engine-mode]");
      if (!btn) return;
      const mode = btn.dataset.engineMode;
      if (mode === "local") {
        syncProviderPanelVisibility("local");
        const p2 = phase2Store();
        if (p2.savedProvider && p2.savedProvider !== "local") {
          try {
            const res = await request("/api/settings/ai-provider", {
              method: "POST",
              body: JSON.stringify({ provider: "local" }),
            });
            p2.savedProvider = "local";
            renderProviderTrustUi(res.status || { ai_provider: "local" });
            void refreshModelStatus();
            showToast("已切回本机私密模式", "所有检索与推理均留在本机离线运行");
          } catch (err) {
            showToast("模式切换失败", err.message || "请重试");
          }
        }
      } else {
        const currentVendor = $("#ai-provider-select")?.value || "deepseek";
        syncProviderPanelVisibility(currentVendor, { fromUserSwitch: !$("#remote-model-name")?.value.trim() });
      }
    });
  }

  $("#toggle-gguf-drawer-btn")?.addEventListener("click", () => {
    const panel = $("#local-gguf-panel");
    if (panel) panel.hidden = !panel.hidden;
  });

  $("#toggle-custom-url-btn")?.addEventListener("click", () => {
    const row = $("#remote-url-row");
    const lbl = $("#remote-url-label");
    if (row) {
      const nextHidden = !row.hidden;
      row.hidden = nextHidden;
      if (lbl) lbl.hidden = nextHidden;
    }
  });

  const providerSelect = $("#ai-provider-select");
  if (providerSelect) {
    providerSelect.addEventListener("change", () => {
      syncProviderPanelVisibility(providerSelect.value, { fromUserSwitch: true });
    });
  }

  $("#vendor-model-pills")?.addEventListener("click", (event) => {
    const pill = event.target.closest("[data-vendor-model]");
    if (!pill) return;
    const input = $("#remote-model-name");
    if (input) input.value = pill.dataset.vendorModel;
    document.querySelectorAll("#vendor-model-pills .model-pill-btn").forEach((b) => {
      b.classList.toggle("active", b === pill);
    });
  });

  $("#remote-model-name")?.addEventListener("input", () => {
    const val = ($("#remote-model-name")?.value || "").trim();
    document.querySelectorAll("#vendor-model-pills .model-pill-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.vendorModel === val);
    });
  });

  $("#probe-ollama-btn")?.addEventListener("click", () => { void probeLocalOllamaModels(); });
  $("#ollama-model-chips")?.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-ollama-pick]");
    if (!chip) return;
    const input = $("#remote-model-name");
    if (input) input.value = chip.dataset.ollamaPick;
  });

  $("#test-provider-btn")?.addEventListener("click", async () => {
    const statusEl = $("#provider-save-status");
    const btn = $("#test-provider-btn");
    const typedKey = $("#remote-api-key")?.value || "";
    const payload = {
      provider: $("#ai-provider-select")?.value || "custom",
      base_url: $("#remote-base-url")?.value.trim() || "",
      model_name: $("#remote-model-name")?.value.trim() || "",
      ...(typedKey ? { api_key: typedKey } : {}),
    };
    if (btn) btn.disabled = true;
    if (statusEl) statusEl.textContent = "正在验证模型连接…";
    try {
      const res = await request("/api/settings/ai-provider/test", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (statusEl) statusEl.textContent = `✓ 连接成功（模型：${res.model}，响应：${res.reply || "OK"}）`;
    } catch (err) {
      if (statusEl) statusEl.textContent = `✕ 连接未通过：${err.message}`;
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  $("#save-provider-btn")?.addEventListener("click", async () => {
    const statusEl = $("#provider-save-status");
    const btn = $("#save-provider-btn");
    const typedKey = $("#remote-api-key")?.value || "";
    const payload = {
      provider: $("#ai-provider-select")?.value || "custom",
      base_url: $("#remote-base-url")?.value.trim() || "",
      model_name: $("#remote-model-name")?.value.trim() || "",
      ...(typedKey ? { api_key: typedKey } : {}),
    };
    if (btn) btn.disabled = true;
    if (statusEl) statusEl.textContent = "正在保存配置…";
    try {
      const res = await request("/api/settings/ai-provider", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const p2 = phase2Store();
      p2.savedProvider = res.ai_provider;
      p2.hasSavedKey = Boolean(res.has_remote_api_key);
      p2.maskedKey = String(res.masked_remote_api_key || "");
      if ($("#remote-api-key")) {
        $("#remote-api-key").value = "";
        $("#remote-api-key").placeholder = p2.hasSavedKey ? `已保存密钥（${p2.maskedKey}），留空保持不变` : "sk-...";
      }
      if (statusEl) statusEl.textContent = "✓ 已启用增强大模型模式，随时可切回本机私密模式";
      renderProviderTrustUi(res.status || { ai_provider: res.ai_provider, remote_model_name: res.remote_model_name });
      void refreshModelStatus();
      showToast("已切换至增强大模型模式", `当前模型：${res.remote_model_name}`);
    } catch (err) {
      if (statusEl) statusEl.textContent = `✕ 保存失败：${err.message}`;
    } finally {
      if (btn) btn.disabled = false;
    }
  });

  // Quick click on blue remote shield switches back to 100% local private mode
  $("#local-trust-shield")?.addEventListener("click", async () => {
    if (!$("#local-trust-card")?.classList.contains("is-remote")) return;
    try {
      const res = await request("/api/settings/ai-provider", {
        method: "POST",
        body: JSON.stringify({ provider: "local" }),
      });
      renderProviderTrustUi(res.status || { ai_provider: "local" });
      showToast("已一键切回纯本机私密模式", "0 网络外联保护已恢复");
    } catch (_) { /* ignore */ }
  });

  $("#lite-dl-start-btn")?.addEventListener("click", () => { void startSilentLiteModelDownload(); });
  $("#lite-dl-cancel-btn")?.addEventListener("click", async () => {
    try {
      const dl = await request("/api/models/default-download/cancel", { method: "POST", body: "{}" });
      renderLiteDownloadState(dl);
    } catch (_) {}
  });
  $("#sidebar-dl-action")?.addEventListener("click", async (event) => {
    const mode = event.currentTarget.dataset.dlMode;
    if (mode === "cancel") {
      const dl = await request("/api/models/default-download/cancel", { method: "POST", body: "{}" });
      renderLiteDownloadState(dl);
    } else {
      void startSilentLiteModelDownload();
    }
  });

  $("#copy-mcp-config-btn")?.addEventListener("click", async () => {
    const p2 = phase2Store();
    const snippet = JSON.stringify(p2.mcpConfig || { mcpServers: { "pocket-memory": { command: "PocketMemory.exe", args: ["--mcp"] } } }, null, 2);
    const statusEl = $("#mcp-copy-status");
    try {
      await navigator.clipboard.writeText(snippet);
      if (statusEl) {
        statusEl.hidden = false;
        statusEl.textContent = " · ✓ 已复制";
      }
      showToast("MCP 连接配置已复制", "粘贴至外部 AI 助手的 MCP 设置即可检索本机知识库");
    } catch (_) {
      if (statusEl) {
        statusEl.hidden = false;
        statusEl.textContent = snippet;
      }
    }
  });
})();
