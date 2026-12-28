import { apiFetch, apiGet, apiPost, apiPut } from '../../shared/http.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { getSetting } from '../../shared/settings_store.js';
import { getModels, getSelectedModel } from '../../core/state.js';
import { createProjectPlan } from './project_plan.js';
import { rememberedCount, rememberCount } from '../../shared/surface.js';
import { orderedProjectSources, SOURCE_PRIORITY } from './project_sources.js';

// SG-0093 (D-WS2-6/8): the task lifecycle, shared with the Agents
// Tasks view (hub.js) — keep in sync with backend/goal_models.py.
const TASK_STATUSES = ['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'];
// RM-C: plain words on screen (the Agents Tasks view already had
// them); the stored values above never change.
const TASK_STATUS_LABELS = {
  backlog: 'Backlog', todo: 'To do', in_progress: 'In progress',
  in_review: 'Being checked', blocked: 'Blocked', done: 'Done',
  cancelled: 'Cancelled',
};

// P46-AUTO-AGENT: one idempotency key per create intent, kept
// while the outcome is unknown (a lost response retries the same
// intent instead of duplicating the project/task/member/glossary
// version/pack chat) and rotated after a definitive answer.
const intentKeys = new Map();
function intentKey(scope) {
  if (!intentKeys.has(scope)) {
    intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return intentKeys.get(scope);
}
function settleIntentKey(scope, error) {
  if (!error || (error.status && error.status !== 409)) intentKeys.delete(scope);
}

export async function renderProjectsWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <h3>Projects</h3>
      <p class="settings-hint">A project keeps its own instructions, memory and chats together.</p>
      <label>Open a project <select class="provider-key-input"></select></label>
      <label>Search projects <input type="search" class="provider-key-input" data-project-search
        placeholder="Search by name or instructions…" maxlength="200"></label>
      <label><input type="checkbox" data-show-archived> Show archived projects</label>
      <label><input type="checkbox" data-show-shared> Show projects shared with me</label>
      <!-- P4-A4 (F-P2-24): a small list of existing projects above the form —
           the select alone hid what exists. Clicking a name opens it. -->
      <ul data-project-list>${'<li class="sg-skel-row" aria-hidden="true"></li>'.repeat(rememberedCount('projects', 1))}</ul>
      <form data-project-editor class="field-stack">
        <label>Name <input class="provider-key-input" maxlength="80" required></label>
        <label>Chat instructions <textarea class="provider-key-input" rows="4" maxlength="2000"></textarea></label>
        <label>Default Chat model <select class="provider-key-input" data-project-model></select></label>
        <label><input type="checkbox" data-project-tools checked> Let the model use tools in project chat</label>
        <label>Project memory <textarea class="provider-key-input" rows="3" maxlength="2000" data-project-memory aria-describedby="projectMemoryHint"></textarea></label>
        <label><input type="checkbox" data-project-summary-memory aria-describedby="projectMemoryHint"> Use summaries from other conversations in this project</label>
        <p class="settings-hint" id="projectMemoryHint">Chat may send this memory, and summaries you switch on, to the model you choose for this project.</p>
        <label>Days before archive review
          <input class="provider-key-input" type="number" min="1" max="3650" step="1"
                 data-project-retention aria-describedby="projectRetentionHint">
        </label>
        <p class="settings-hint" id="projectRetentionHint">Blank keeps archives off the review list. Conversations can override this setting. Review never deletes data by itself.</p>
        <button type="submit" class="btn-primary">Create project</button>
      </form>
      <details>
        <summary>Import a saved project copy</summary>
        <p>This creates a new project from a saved copy. Newer copies also bring back plans, saved documents, notes and source text. Original uploaded files can be added again separately.</p>
        <form data-project-import>
          <label>Saved project copy <input type="file" accept=".json,application/json" required></label>
          <button type="submit" class="btn-secondary">Import as new project</button>
        </form>
      </details>
      <p role="status"></p>
      <button type="button" class="btn-secondary" data-retry-project hidden>Try loading projects again</button>
      <button type="button" class="btn-secondary" data-reload-settings hidden>Load latest settings and keep edits</button>
      <section data-project-members hidden>
        <button type="button" class="btn-secondary" data-export>Download a copy of this project</button>
        <label><input type="checkbox" data-export-source-text> Include saved source text</label>
        <h3>Pack project</h3>
        <p class="settings-hint">Pack the whole project into one Markdown or XML file — file tree, per-file token counts and a total — to hand to a model. Files matching known credential formats refuse the pack and are named, never silently dropped. Large projects split into numbered parts instead of being truncated.</p>
        <button type="button" class="btn-secondary" data-pack-preview>Pack project preview</button>
        <label>Pack format
          <select class="provider-key-input" data-pack-format>
            <option value="markdown">Markdown</option>
            <option value="xml">XML</option>
          </select>
        </label>
        <label>Include only (glob patterns, comma-separated)
          <input class="provider-key-input" data-pack-include placeholder="e.g. src/**, *.md">
        </label>
        <label>Ignore (glob patterns, comma-separated)
          <input class="provider-key-input" data-pack-ignore placeholder="e.g. **/test_*.py">
        </label>
        <p class="settings-hint" data-pack-status role="status"></p>
        <div data-pack-parts hidden></div>
        <button type="button" class="btn-secondary" data-pack-to-chat hidden>Copy to chat</button>
        <button type="button" class="btn-secondary" data-pack-redacted hidden>Pack anyway (redact secrets)</button>
        <button type="button" class="btn-secondary" data-archive>Archive project</button>
        <button type="button" class="btn-secondary" data-delete-project aria-haspopup="dialog">Delete project…</button>
        <section data-project-sharing>
          <h3>Sharing</h3>
          <p class="settings-hint" data-sharing-status role="status"></p>
          <ul data-sharing-list></ul>
          <form data-sharing-add class="field-stack">
            <label>Share with (username) <input class="provider-key-input" maxlength="64" required></label>
            <label>Role <select class="provider-key-input">
              <option value="viewer">Viewer — can read</option>
              <option value="editor">Editor — can rename and edit instructions</option>
            </select></label>
            <button type="submit" class="btn-secondary">Share project</button>
          </form>
        </section>
        <section data-project-plan aria-label="Project plan"></section>
        <section data-project-knowledge aria-label="Knowledge">
          <h3>Knowledge</h3>
          <p class="settings-hint">Everything linked to this project — conversations, files, documents, notes and webpages — in one place.</p>
          <ul data-knowledge-list></ul>
          <p data-knowledge-status role="status"></p>
        </section>
        <section data-project-tasks aria-label="Project tasks">
          <h3>Tasks</h3>
          <ul data-task-list></ul>
          <form data-task-create>
            <label>New task <input class="provider-key-input" maxlength="200" required placeholder="Task title"></label>
            <button type="submit" class="btn-secondary" aria-label="Add task to project tasks">Add task</button>
          </form>
          <p data-task-status role="status"></p>
        </section>
        <form data-search>
          <label>Search project sources <input type="search" class="provider-key-input" maxlength="200" required></label>
          <button type="submit" class="btn-secondary">Search project</button>
        </form>
        <section data-search-results aria-label="Project search results" hidden>
          <p role="status"></p>
          <ul></ul>
        </section>
        <h3>Conversations</h3>
        <form data-new-chat>
          <label>Conversation title <input class="provider-key-input" maxlength="60" placeholder="New project chat"></label>
          <button type="submit" class="btn-secondary">Start project chat</button>
          <p role="status"></p>
        </form>
        <ul data-chats></ul>
        <label>Add conversation <select class="provider-key-input" data-chat-options></select></label>
        <button type="button" class="btn-secondary" data-add-chat>Add conversation</button>
        <button type="button" class="btn-secondary" data-retry-chats hidden>Retry loading conversations</button>
        <p data-chat-options-status role="status"></p>
        <h3>Files</h3>
        <ul data-files></ul>
        <form data-project-upload>
          <label>Upload a file to this project <input type="file" required></label>
          <button type="submit" class="btn-secondary">Upload to project</button>
          <p role="status"></p>
        </form>
        <form data-file-filter>
          <label>Find an uploaded file to add <input type="search" class="provider-key-input" maxlength="150"></label>
          <button type="submit" class="btn-secondary">Find uploaded files</button>
          <p role="status"></p>
        </form>
        <label>Add uploaded file <select class="provider-key-input" data-file-options></select></label>
        <button type="button" class="btn-secondary" data-add-file>Add file</button>
        <h3>Saved documents</h3>
        <ul data-documents></ul>
        <form data-document-filter>
          <label>Find a saved document to add <input type="search" class="provider-key-input" maxlength="150"></label>
          <button type="submit" class="btn-secondary">Find documents</button>
          <p role="status"></p>
        </form>
        <label>Add saved document <select class="provider-key-input" data-document-options></select></label>
        <button type="button" class="btn-secondary" data-add-document>Add document</button>
        <h3>Notebook notes</h3>
        <ul data-notes></ul>
        <form data-note-filter>
          <label>Find a notebook note to add <input type="search" class="provider-key-input" maxlength="150"></label>
          <button type="submit" class="btn-secondary">Find notes</button>
          <p role="status"></p>
        </form>
        <label>Add notebook note <select class="provider-key-input" data-note-options></select></label>
        <button type="button" class="btn-secondary" data-add-note>Add note</button>
        <h3>Saved webpages</h3>
        <ul data-webpages></ul>
        <form data-webpage-filter>
          <label>Find a saved webpage to add <input type="search" class="provider-key-input" maxlength="150"></label>
          <button type="submit" class="btn-secondary">Find webpages</button>
          <p role="status"></p>
        </form>
        <label>Add saved webpage <select class="provider-key-input" data-webpage-options></select></label>
        <button type="button" class="btn-secondary" data-add-webpage>Add webpage</button>
        <h3>Glossary</h3>
        <p class="settings-hint">One word where twenty would do. The agent loop loads this glossary into every chat turn in this project, and every save is a new version of GLOSSARY.md. One term per line: Term — definition.</p>
        <form data-glossary-form class="field-stack">
          <label>Terms <textarea class="provider-key-input" rows="6" data-glossary-terms aria-label="Glossary terms"></textarea></label>
          <button type="submit" class="btn-secondary">Save glossary</button>
          <p role="status" data-glossary-status></p>
        </form>
      </section>
    </section>`;
  const projects = body.querySelector('select');
  const projectList = body.querySelector('[data-project-list]');
  const showArchived = body.querySelector('[data-show-archived]');
  const showShared = body.querySelector('[data-show-shared]');
  const projectSearch = body.querySelector('[data-project-search]');
  const editor = body.querySelector('[data-project-editor]');
  const importForm = body.querySelector('[data-project-import]');
  const importFile = importForm.querySelector('input');
  const name = editor.querySelector('input[maxlength="80"]');
  const instructions = editor.querySelector('textarea');
  const defaultModel = editor.querySelector('[data-project-model]');
  const allowTools = editor.querySelector('[data-project-tools]');
  const memory = editor.querySelector('[data-project-memory]');
  const summaryMemory = editor.querySelector('[data-project-summary-memory]');
  const archiveRetention = editor.querySelector('[data-project-retention]');
  const save = editor.querySelector('button');
  const status = body.querySelector('[role="status"]');
  const retryProject = body.querySelector('[data-retry-project]');
  const reloadSettings = body.querySelector('[data-reload-settings]');
  const members = body.querySelector('[data-project-members]');
  const archive = members.querySelector('[data-archive]');
  const deleteProject = members.querySelector('[data-delete-project]');
  // SG-0732: project sharing (live membership).
  const sharing = members.querySelector('[data-project-sharing]');
  const sharingStatus = sharing.querySelector('[data-sharing-status]');
  const sharingList = sharing.querySelector('[data-sharing-list]');
  const sharingAdd = sharing.querySelector('[data-sharing-add]');
  let currentRole = 'owner';
  const plan = createProjectPlan(members.querySelector('[data-project-plan]'), markDraft);
  // SG-0093 (D-WS2-7/8): the unified Knowledge list and the project
  // Tasks section live inside the members area (owner-only writes).
  const knowledgeList = members.querySelector('[data-knowledge-list]');
  const knowledgeStatus = members.querySelector('[data-knowledge-status]');
  const taskList = members.querySelector('[data-task-list]');
  const taskCreate = members.querySelector('[data-task-create]');
  const taskTitle = taskCreate.querySelector('input');
  const taskStatus = members.querySelector('[data-task-status]');
  const search = members.querySelector('[data-search]');
  const searchInput = search.querySelector('input');
  const results = members.querySelector('[data-search-results]');
  const searchStatus = results.querySelector('[role="status"]');
  const searchList = results.querySelector('ul');
  const chatOptions = members.querySelector('[data-chat-options]');
  const chatOptionsStatus = members.querySelector('[data-chat-options-status]');
  const retryChats = members.querySelector('[data-retry-chats]');
  const newChat = members.querySelector('[data-new-chat]');
  const chatTitle = newChat.querySelector('input');
  const newChatStatus = newChat.querySelector('[role="status"]');
  const fileOptions = members.querySelector('[data-file-options]');
  const fileFilter = members.querySelector('[data-file-filter]');
  const fileFilterStatus = fileFilter.querySelector('[role="status"]');
  const uploadForm = members.querySelector('[data-project-upload]');
  const uploadFile = uploadForm.querySelector('input');
  const uploadStatus = uploadForm.querySelector('[role="status"]');
  const documentOptions = members.querySelector('[data-document-options]');
  const documentFilter = members.querySelector('[data-document-filter]');
  const documentFilterStatus = documentFilter.querySelector('[role="status"]');
  const noteOptions = members.querySelector('[data-note-options]');
  const noteFilter = members.querySelector('[data-note-filter]');
  const noteFilterStatus = noteFilter.querySelector('[role="status"]');
  const webpageOptions = members.querySelector('[data-webpage-options]');
  const webpageFilter = members.querySelector('[data-webpage-filter]');
  const webpageFilterStatus = webpageFilter.querySelector('[role="status"]');
  let request = 0;
  let searchRequest = 0;
  let linkedChatIds = new Set();
  let linkedFileIds = new Set();
  let linkedDocumentIds = new Set();
  let pending = false;
  // True only while a membership change (Add/Remove) is in flight —
  // distinct from the shared `pending` flag, which other writers
  // (save, archive, upload) also set. renderKnowledge reads this so a
  // list rebuilt by a save never disables its Remove buttons.
  let membershipChanging = false;
  let baseline = '';
  let selected = '';
  let memberDraftProject = '';
  let importing = false;
  let activeWrites = 0;
  let savedModelId = '';
  let settingsRevision = null;
  let sourceSettings = {};
  let reloadProject;

  const optionRequests = {
    chats: {
      select: chatOptions, label: 'conversation', status: chatOptionsStatus,
      url: () => '/chats',
      render: (chats) => {
        const available = chats.filter((chat) => !linkedChatIds.has(chat.id));
        fillOptions(chatOptions, 'Choose a conversation', available
          .map((chat) => [chat.id, chat.project_id ? `${chat.title} (move from another project)` : chat.title]));
        chatOptionsStatus.textContent = available.length ? '' : 'No unlinked conversations found.';
      },
    },
    files: {
      form: fileFilter, select: fileOptions, label: 'file', status: fileFilterStatus,
      url: (_id, query) => query.size ? `/files?${query}` : '/files',
      render: ({ files, has_more }) => fillFiles(files, has_more),
    },
    documents: {
      form: documentFilter, select: documentOptions, label: 'document', status: documentFilterStatus,
      url: (_id, query) => query.size ? `/artifacts?type=doc&${query}` : '/artifacts?type=doc',
      render: ({ artifacts, pagination }) => fillDocuments(artifacts, pagination?.has_more),
    },
    notes: {
      form: noteFilter, select: noteOptions, label: 'note', status: noteFilterStatus,
      url: (id, query) => `/projects/${id}/note-options${query.size ? `?${query}` : ''}`,
      render: ({ notes, has_more }) => fillNotes(notes, has_more),
    },
    webpages: {
      form: webpageFilter, select: webpageOptions, label: 'webpage', status: webpageFilterStatus,
      url: (id, query) => `/projects/${id}/webpage-options${query.size ? `?${query}` : ''}`,
      render: ({ webpages, has_more }) => fillWebpages(webpages, has_more),
    },
  };

  function projectLoadFailed(error, reload) {
    // FIX2-SCREENS: plain words first — the raw server detail alone
    // ("FIX2 simulated…" in the sweep) named neither the screen nor
    // what to do. Detail stays available in the title.
    status.textContent = 'Could not load projects just now. Your saved projects are safe — try again.';
    status.title = error?.message || '';
    reloadProject = reload;
    retryProject.hidden = false;
  }

  async function loadSourceOptions(kind, id, term = '') {
    const group = optionRequests[kind];
    const projectRequest = request;
    const lookup = group.lookup = Symbol();
    const isCurrent = () => projectRequest === request && group.lookup === lookup && body.isConnected;
    const query = new URLSearchParams(term ? { q: term } : {});
    // REF-15 (strengthened 2026-12-10): preserve a just-made selection
    // across the reload. The select used to be emptied BEFORE the fetch,
    // so a reload landing between picking an option and clicking Add
    // dropped the choice mid-flight — changeMembership read an empty
    // value and no-op'd ("Choose a webpage first", no POST) and the
    // smoke run lost a webpage membership that way (REF-6). REF-15's
    // keep/restore only repaired the value AFTER the fetch; the window
    // during the fetch stayed open and the smoke lost the same
    // membership again. Now the options are replaced only once the new
    // values arrive (render() swaps them atomically), so the selection
    // is never empty mid-flight. A kept value is restored only if it
    // is still offered after the reload (e.g. it is not restored once
    // the item is linked).
    group.status.textContent = `Loading ${group.label} options…`;
    if (kind === 'chats') retryChats.hidden = true;
    try {
      const response = await apiGet(group.url(encodeURIComponent(id), query));
      const values = await response.json();
      if (isCurrent()) {
        const keep = group.select.value;
        group.render(values);
        if (keep && [...group.select.options].some((option) => option.value === keep)) {
          group.select.value = keep;
        }
      }
    } catch (error) {
      if (!isCurrent()) return;
      group.status.textContent = `Could not load ${group.label} options. ${error.message}`;
      if (kind === 'chats') retryChats.hidden = false;
    }
  }

  function beginWrite() {
    activeWrites += 1;
    body.setAttribute('data-workspace-pending-action', '');
    deleteProject.disabled = true;
    return () => {
      activeWrites -= 1;
      body.toggleAttribute('data-workspace-pending-action', activeWrites > 0);
      deleteProject.disabled = activeWrites > 0;
    };
  }

  function editorValues() {
    return { name: name.value, instructions: instructions.value, default_model: defaultModel.value,
      allow_model_tools: allowTools.checked, memory: memory.value, use_conversation_memory: summaryMemory.checked,
      archive_retention_days: archiveRetention.value === '' ? null : Number(archiveRetention.value) };
  }

  function markDraft() {
    const dirty = JSON.stringify(editorValues()) !== baseline || plan.hasDraft();
    setWorkspaceDraftStatus(editor, dirty);
  }

  function markMemberDrafts() {
    setWorkspaceDraftStatus(uploadForm, Boolean(uploadFile.files.length));
    setWorkspaceDraftStatus(newChat, Boolean(chatTitle.value.trim()));
  }

  function hasProjectDraft() {
    return [editor, uploadForm, newChat].some((form) => form.dataset.workspaceDraft === 'true');
  }

  function fillModelOptions(value) {
    const models = getModels();
    fillOptions(defaultModel, 'Use the current Chat model', models.map((model) => [model.id, model.name || model.id]));
    if (value && !models.some(({ id }) => id === value)) defaultModel.append(new Option(`Unavailable: ${value}`, value));
    defaultModel.value = value;
  }

  function writeEditorValues(project) {
    name.value = project?.name || '';
    instructions.value = project?.instructions || '';
    fillModelOptions(project?.default_model || '');
    allowTools.checked = project?.allow_model_tools !== false;
    memory.value = project?.memory || '';
    summaryMemory.checked = project?.use_conversation_memory === true;
    archiveRetention.value = project?.archive_retention_days ?? '';
  }

  function setEditor(project) {
    writeEditorValues(project);
    savedModelId = project?.default_model || '';
    settingsRevision = project?.settings_revision || null;
    reloadSettings.hidden = true;
    baseline = JSON.stringify(editorValues());
    save.textContent = project ? 'Save project' : 'Create project';
    markDraft();
  }

  function fillOptions(select, empty, entries) {
    select.replaceChildren(new Option(empty, ''), ...entries.map(([id, label]) => new Option(label, id)));
  }

  function fillFiles(files, hasMore) {
    const candidates = files.filter((file) => !linkedFileIds.has(file.id));
    fillOptions(fileOptions, 'Choose a file', candidates.map((file) => [file.id, file.filename]));
    fileFilterStatus.textContent = hasMore ? 'Refine the filename to find more files.'
      : candidates.length ? '' : 'No unlinked files found.';
  }

  function fillDocuments(artifacts, hasMore) {
    const candidates = artifacts.filter((artifact) => !linkedDocumentIds.has(artifact.id));
    fillOptions(documentOptions, 'Choose a document', candidates.map((artifact) => [artifact.id, artifact.title]));
    documentFilterStatus.textContent = hasMore ? 'Refine the search to find more documents.'
      : candidates.length ? '' : 'No unlinked documents found.';
  }

  function fillNotes(notes, hasMore) {
    fillOptions(noteOptions, 'Choose a note', notes.map((note) => [note.id, `${note.title} · ${note.notebook}`]));
    noteFilterStatus.textContent = hasMore ? 'Refine the search to find more notes.'
      : notes.length ? '' : 'No unlinked notes found.';
  }

  function fillWebpages(webpages, hasMore) {
    fillOptions(webpageOptions, 'Choose a webpage', webpages.map((page) => [page.id, `${page.url} · ${page.notebook}`]));
    webpageFilterStatus.textContent = hasMore ? 'Refine the search to find more webpages.'
      : webpages.length ? '' : 'No unlinked webpages found. Add webpages to a notebook first.';
  }

  async function loadProjects(id = '', archived = showArchived.checked,
                              keepSearch = false) {
    // SG-0732: the shared filter lists projects shared with the caller.
    // P15-CAPABILITY: q searches name/instructions server-side. When a
    // specific project must be selected (after save/import), the
    // search is cleared so it cannot hide that project.
    if (id && !keepSearch) projectSearch.value = '';
    const needle = projectSearch.value.trim();
    const params = new URLSearchParams(showShared.checked
      ? { shared: 'true' } : { archived: String(archived) });
    if (needle) params.set('q', needle);
    const path = `/projects?${params}`;
    const previousLabel = projects.selectedOptions[0]?.textContent || '';
    const { projects: rows } = await (await apiGet(path)).json();
    if (!body.isConnected) return;
    fillOptions(projects, showShared.checked ? 'Choose a shared project' : archived ? 'Choose an archived project' : 'New project',
      rows.map((project) => [project.id, project.name]));
    // A search must not silently deselect the open project.
    if (id && !rows.some((project) => project.id === id)) {
      projects.append(new Option(previousLabel || 'Open project', id));
    }
    projects.value = id;
    // P4-A4 (F-P2-24): the list above the form — name + one line (the
    // first line of its instructions). Clicking a name opens it through
    // the select's own change path, draft guard included.
    if (!needle) rememberCount('projects', Math.min(rows.length, 6));
    const shownRows = rows.slice(0, 6);
    projectList.replaceChildren(...shownRows.map((project) => {
      const item = document.createElement('li');
      const open = document.createElement('button');
      open.type = 'button';
      open.className = 'btn-secondary btn-sm';
      open.textContent = project.name;
      open.setAttribute('aria-label', `Open project ${project.name}`);
      open.addEventListener('click', () => {
        projects.value = project.id;
        projects.dispatchEvent(new Event('change'));
      });
      item.append(open);
      const line = document.createElement('span');
      line.className = 'settings-hint';
      const firstLine = String(project.instructions || '').split('\n')[0].trim();
      line.textContent = firstLine ? ` — ${firstLine.slice(0, 120)}` : ' — No instructions yet.';
      item.append(' ', line);
      return item;
    }));
    if (rows.length > shownRows.length) {
      const more = document.createElement('li');
      more.className = 'settings-hint';
      more.textContent = `And ${rows.length - shownRows.length} more — search above to find one.`;
      projectList.append(more);
    }
    if (!rows.length) {
      const empty = document.createElement('li');
      empty.className = 'settings-hint';
      empty.textContent = needle
        ? 'No projects match that search.'
        : 'No projects yet — create one below.';
      projectList.append(empty);
    }
  }

  let projectSearchTimer = null;
  projectSearch.addEventListener('input', () => {
    clearTimeout(projectSearchTimer);
    projectSearchTimer = setTimeout(() => {
      void loadProjects(projects.value, showArchived.checked, true).catch(() => {
        status.textContent = 'Could not search projects.';
      });
    }, 250);
  });

  // SG-0732: load a project's members; only the owner sees the add form.
  async function loadSharing(id, role) {
    sharingAdd.hidden = role !== 'owner';
    try {
      const { members: rows } = await (await apiGet(`/projects/${encodeURIComponent(id)}/members`)).json();
      sharingStatus.textContent = rows.length ? '' : 'Not shared with anyone yet.';
      sharingList.replaceChildren(...rows.map((member) => {
        const item = document.createElement('li');
        item.textContent = `${member.username} — ${member.role}`;
        if (role === 'owner') {
          const remove = document.createElement('button');
          remove.type = 'button';
          remove.className = 'btn-secondary btn-sm hub-danger';
          remove.textContent = 'Remove';
          remove.setAttribute('aria-label', `Remove ${member.username} from this project`);
          remove.addEventListener('click', async () => {
            const approvedRemove = await showConfirmDialog({
              title: `Remove ${member.username} from this project?`,
              message: 'This member will lose access to the project.',
              confirmLabel: 'Remove',
            });
            if (!approvedRemove) return;
            try {
              await apiFetch(`/projects/${encodeURIComponent(id)}/members/${encodeURIComponent(member.user_id)}`, { method: 'DELETE' });
              await loadSharing(id, role);
            } catch (error) {
              sharingStatus.textContent = error.message;
            }
          });
          item.append(' ', remove);
        }
        return item;
      }));
    } catch (error) {
      sharingStatus.textContent = `Could not load sharing: ${error.message}`;
      sharingList.replaceChildren();
    }
  }

  function action(label, handler) {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn-secondary';
    button.textContent = label;
    button.addEventListener('click', handler);
    return button;
  }

  async function openConversation(chatId) {
    const { openChat } = await import('../sidebar/sidebar.js');
    await openChat(chatId);
  }

  async function openDocument(artifactId) {
    const { openArtifactWorkspace } = await import('../tabs/tabs.js');
    if (body.isConnected) openArtifactWorkspace(artifactId);
  }

  async function previewFile(fileId) {
    const current = request;
    try {
      const file = await (await apiGet(`/files/${encodeURIComponent(fileId)}/preview`)).json();
      if (request === current) status.textContent = file.preview || 'No extracted text is available.';
    } catch (error) { if (request === current) status.textContent = error.message; }
  }

  async function previewNote(note, trigger) {
    const dialog = document.createElement('dialog');
    dialog.className = 'file-preview-dialog';
    dialog.setAttribute('aria-label', note.title);
    dialog.innerHTML = '<h2></h2><p role="status"></p><pre hidden></pre>'
      + '<form method="dialog"><button class="btn-secondary" autofocus>Close preview</button></form>';
    dialog.querySelector('h2').textContent = note.title;
    const message = dialog.querySelector('[role="status"]');
    message.textContent = 'Loading note…';
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (trigger?.isConnected) trigger.focus();
    }, { once: true });
    body.append(dialog);
    dialog.showModal();
    try {
      const path = `/notebooks/${encodeURIComponent(note.notebook_id)}/notes/${encodeURIComponent(note.id)}`;
      const { content } = await (await apiGet(path)).json();
      if (!dialog.open) return;
      const preview = dialog.querySelector('pre');
      preview.textContent = content;
      preview.hidden = !content;
      message.textContent = content ? '' : 'This note is empty.';
    } catch (error) {
      if (dialog.open) message.textContent = error.message;
    }
  }

  function editSourceSettings(kind, row, title, trigger) {
    const projectId = projects.value;
    const current = request;
    const initial = sourceSettings[kind]?.[row.id];
    const dialog = document.createElement('dialog');
    dialog.className = 'file-preview-dialog project-source-settings-dialog';
    dialog.setAttribute('aria-label', 'Project source settings');
    dialog.innerHTML = `
      <h2>Source settings</h2>
      <p data-source-name></p>
      <p class="settings-hint">Priority and trust affect the order in Projects and the source picker. Chat treats the text as reference material.</p>
      <form>
        <label>Priority <select class="provider-key-input" autofocus></select></label>
        <label><input type="checkbox"> Trusted source</label>
        <p role="status"></p>
        <div class="project-plan-actions">
          <button type="button" class="btn-secondary">Cancel</button>
          <button type="submit" class="btn-primary">Save source settings</button>
        </div>
      </form>`;
    dialog.querySelector('[data-source-name]').textContent = title;
    const form = dialog.querySelector('form');
    const priority = form.querySelector('select');
    priority.replaceChildren(...SOURCE_PRIORITY.map(([value, label]) => new Option(label, value)));
    priority.value = initial?.source_priority || 'normal';
    const trusted = form.querySelector('input');
    trusted.checked = Boolean(initial?.source_trusted);
    const feedback = form.querySelector('[role=status]');
    let saving = false;
    form.querySelector('[type=button]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('cancel', (event) => { if (saving) event.preventDefault(); });
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (trigger.isConnected) trigger.focus();
    }, { once: true });
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (saving || current !== request || !trigger.isConnected) return;
      saving = true;
      const finishWrite = beginWrite();
      for (const control of form.elements) control.disabled = true;
      try {
        const path = `/projects/${encodeURIComponent(projectId)}/source-settings/${kind}/${encodeURIComponent(row.id)}`;
        // P51-AUTO-AGENT: CAS on the values read when the
        // dialog opened; a stale save refuses plainly.
        await apiPut(path, {
          source_priority: priority.value,
          source_trusted: trusted.checked,
          expected_source_priority: initial?.source_priority || 'normal',
          expected_source_trusted: Boolean(initial?.source_trusted),
        });
        dialog.close();
        if (current !== request || !trigger.isConnected) return;
        await showProject(projectId, true);
        if (projects.value === projectId) {
          members.querySelector(`[data-source-settings="${kind}/${CSS.escape(row.id)}"]`)?.focus();
        }
      } catch (error) {
        feedback.textContent = error.message;
      } finally {
        finishWrite();
        saving = false;
        for (const control of form.elements) control.disabled = false;
      }
    });
    body.append(dialog);
    dialog.showModal();
  }

  // D-STAB14-10 (corrected): NO Open or Remove action here. Both live
  // in the unified Knowledge list (renderKnowledge below) — the single
  // place to open and remove linked sources. Rendering either action
  // here too gave every linked source two identically-named buttons in
  // the same tab (the full app-smoke failed on it twice, and the
  // SG-0093 workspace-tabs check pins the titled buttons in the
  // unified list). Per-kind rows keep the title as text plus Source
  // settings and the add forms below them.
  function memberList(selector, rows, kind, labelKey) {
    const list = members.querySelector(selector);
    const configured = sourceSettings[kind] || {};
    list.replaceChildren();
    for (const row of orderedProjectSources(rows, ({ id }) => configured[id])) {
      const item = document.createElement('li');
      item.append(row[labelKey]);
      if (kind !== 'chats') {
        const settings = action(`Source settings for ${row[labelKey]}`, (event) =>
          editSourceSettings(kind, row, row[labelKey], event.currentTarget));
        settings.dataset.sourceSettings = `${kind}/${row.id}`;
        settings.setAttribute('aria-haspopup', 'dialog');
        settings.setAttribute('aria-label', settings.textContent);
        settings.textContent = 'Source settings';
        item.append(' ', settings);
        const flags = configured[row.id];
        const priority = SOURCE_PRIORITY.find(([key]) => key === flags?.source_priority)?.[1];
        if (priority && flags.source_priority !== 'normal') item.append(` ${priority} priority`);
        if (flags?.source_trusted) item.append(' · Trusted');
      }
      list.append(item);
    }
  }

  // SG-0093 (D-WS2-7): one unified Knowledge list — every linked
  // source kind in a single place, rendered from the GET /projects/{id}
  // payload the workspace already loads (no new endpoint, no RAG
  // widening). D-STAB14-10 (corrected): this list is the SINGLE place
  // with the Open and Remove actions — rendering either action in the
  // per-kind lists too gave every source two identically-named buttons
  // in the same tab (the full app-smoke failed on it twice). Per-kind
  // rows keep the title as text plus Source settings and the add forms.
  function renderKnowledge(project) {
    const entries = [
      ...project.chats.map((row) => ({ kind: 'chat', id: row.id, title: row.title,
        open: () => openConversation(row.id), removeKind: 'chats' })),
      ...project.files.map((row) => ({ kind: 'file', id: row.id, title: row.filename,
        open: () => previewFile(row.id), removeKind: 'files' })),
      ...project.documents.map((row) => ({ kind: 'document', id: row.id, title: row.title,
        open: () => openDocument(row.id), removeKind: 'documents' })),
      ...project.notes.map((row) => ({ kind: 'note', id: row.id, title: row.title,
        open: (trigger) => previewNote(row, trigger), removeKind: 'notes' })),
      ...project.webpages.map((row) => ({ kind: 'webpage', id: row.id, title: row.url,
        open: () => previewFile(row.file_id), removeKind: 'webpages' })),
    ];
    knowledgeList.replaceChildren();
    if (!entries.length) {
      knowledgeStatus.textContent = 'Nothing linked yet — add conversations, files, documents, notes or webpages below.';
      return;
    }
    knowledgeStatus.textContent = '';
    for (const entry of entries) {
      const item = document.createElement('li');
      const badge = document.createElement('span');
      badge.className = 'lib-kind';
      badge.textContent = entry.kind;
      const removeButton = action(`Remove ${entry.title}`,
        () => changeMembership(entry.removeKind, entry.id, false));
      // Same race as changeMembership: this list re-renders mid-flight
      // (showProject refreshes it before its trailing awaits finish),
      // so a Remove rendered while a membership change is in flight
      // must start disabled — otherwise the guard in changeMembership
      // would silently drop the click. changeMembership re-enables the
      // live buttons when the flight ends.
      if (membershipChanging) removeButton.disabled = true;
      item.append(badge, ' ',
        action(entry.title, (event) => entry.open(event.currentTarget)), ' ',
        removeButton);
      knowledgeList.append(item);
    }
  }

  // SG-0093 (D-WS2-8): project tasks — list + create + per-row status
  // advance. Writes are owner-only (the form is hidden and the selects
  // omitted for viewers/editors); members read.
  async function loadProjectTasks(id, limit = 100) {
    const current = request;
    taskCreate.hidden = currentRole !== 'owner';
    taskList.replaceChildren();
    taskStatus.textContent = 'Loading tasks…';
    try {
      const data = await (await apiGet(
        `/projects/${encodeURIComponent(id)}/tasks?limit=${limit}`)).json();
      if (request !== current || !members.isConnected) return;
      const rows = data.tasks || [];
      taskStatus.textContent = rows.length
        ? `Showing ${rows.length} of ${data.total ?? rows.length} tasks.`
        : 'No tasks yet.';
      for (const task of rows) {
        const item = document.createElement('li');
        const title = document.createElement('strong');
        title.textContent = task.title;
        const badge = document.createElement('span');
        badge.className = 'lib-kind';
        badge.textContent = TASK_STATUS_LABELS[task.status] || task.status;
        const priority = document.createElement('span');
        priority.className = 'settings-hint';
        priority.textContent = task.priority ? `${task.priority[0].toUpperCase()}${task.priority.slice(1)} priority` : '';
        item.append(title, ' ', badge, ' ', priority);
        if (currentRole === 'owner') {
          const select = document.createElement('select');
          select.className = 'provider-key-input';
          select.setAttribute('aria-label', `Status for ${task.title}`);
          select.replaceChildren(...TASK_STATUSES.map((s) => new Option(TASK_STATUS_LABELS[s] || s, s)));
          select.value = task.status;
          select.addEventListener('change', async () => {
            const next = select.value;
            const previous = task.status;
            select.disabled = true;
            try {
              await apiFetch(`/tasks/${encodeURIComponent(task.id)}`, {
                method: 'PATCH', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ status: next }),
              });
              await loadProjectTasks(projects.value);
            } catch (error) {
              select.value = previous;
              taskStatus.textContent = error.message;
            } finally {
              select.disabled = false;
            }
          });
          item.append(' ', select);
        }
        taskList.append(item);
      }
      if (data.has_more) {
        const more = document.createElement('button');
        more.type = 'button';
        more.className = 'btn-secondary btn-sm';
        more.textContent = 'Show more project tasks';
        more.addEventListener('click', () => loadProjectTasks(id, limit + 100));
        taskList.append(more);
      }
    } catch (error) {
      if (request === current && members.isConnected) taskStatus.textContent = error.message;
    }
  }

  // Phase 3 P3-54 (D-P54-2): the per-project glossary — a versioned
  // GLOSSARY.md artifact, loaded by the agent loop every turn. One
  // term per line ("Term — definition"); every save is a new version.
  const glossaryForm = members.querySelector('[data-glossary-form]');
  const glossaryTerms = glossaryForm.querySelector('[data-glossary-terms]');
  const glossaryStatus = glossaryForm.querySelector('[data-glossary-status]');
  let glossaryVersion = null; // P51-AUTO-AGENT CAS base
  async function loadGlossary(id) {
    const current = request;
    glossaryStatus.textContent = 'Loading glossary…';
    try {
      const data = await (await apiGet(`/projects/${encodeURIComponent(id)}/glossary`)).json();
      if (request !== current || !members.isConnected) return;
      glossaryVersion = data.version ?? 0;
      glossaryTerms.value = (data.terms || []).map((t) => `${t.term} — ${t.definition}`).join('\n');
      glossaryStatus.textContent = data.version ? `GLOSSARY.md v${data.version}` : 'No glossary yet — add the first term.';
    } catch (error) {
      if (request === current && members.isConnected) glossaryStatus.textContent = `Could not load glossary: ${error?.message || String(error)}`;
    }
  }
  glossaryForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = projects.value;
    if (!id) return;
    const terms = glossaryTerms.value.split('\n').map((line) => line.trim()).filter(Boolean).map((line) => {
      const idx = line.search(/[:\u2014-]/);
      if (idx === -1) return { term: line, definition: '' };
      return { term: line.slice(0, idx).trim(), definition: line.slice(idx + 1).trim() };
    }).filter((t) => t.term && t.definition);
    glossaryStatus.textContent = 'Saving glossary…';
    const scope = `glossary:${id}:${JSON.stringify(terms)}`;
    try {
      const data = await (await apiPut(`/projects/${encodeURIComponent(id)}/glossary`,
        { terms, idempotency_key: intentKey(scope),
          ...(glossaryVersion !== null
            ? { expected_version: glossaryVersion } : {}) })).json();
      settleIntentKey(scope);
      glossaryVersion = data.version ?? glossaryVersion;
      glossaryStatus.textContent = data.deduplicated
        ? `Glossary was already saved by the earlier request (GLOSSARY.md v${data.version}).`
        : `Glossary saved (GLOSSARY.md v${data.version}). The next chat turn uses these terms.`;
    } catch (error) {
      settleIntentKey(scope, error);
      glossaryStatus.textContent = `Could not save glossary: ${error?.message || String(error)}`;
    }
  });

  async function showProject(id, preserveEditor = false) {
    if (!body.isConnected) return;
    const current = ++request;
    retryProject.hidden = true;
    if (!preserveEditor) {
      setEditor(null);
      save.disabled = name.disabled = instructions.disabled = defaultModel.disabled = allowTools.disabled
        = memory.disabled = summaryMemory.disabled = archiveRetention.disabled
        = Boolean(id) || showArchived.checked;
      save.title = save.disabled ? 'Loading this project…' : '';
    }
    if (!preserveEditor || id !== memberDraftProject) members.hidden = true;
    plan.selectProject(id);
    search.reset();
    fileFilter.reset();
    if (id !== memberDraftProject) {
      memberDraftProject = id;
      newChat.reset();
      uploadForm.reset();
      newChatStatus.textContent = '';
      uploadStatus.textContent = '';
      markMemberDrafts();
    }
    documentFilter.reset();
    noteFilter.reset();
    webpageFilter.reset();
    results.hidden = true;
    searchList.replaceChildren();
    if (!id) {
      status.textContent = '';
      // SG-0732: no project selected — the editor creates a new one.
      currentRole = 'owner';
      editor.inert = false;
      archive.hidden = false;
      deleteProject.hidden = false;
      return;
    }
    status.textContent = 'Loading project…';
    try {
      const project = await (await apiGet(`/projects/${encodeURIComponent(id)}`)).json();
      if (request !== current || !members.isConnected) return;
      if (!preserveEditor) setEditor(project);
      // SG-0732: the caller's role on this project governs the editor
      // (viewers cannot edit; editors send only the fields they may
      // change) and the owner-only buttons.
      currentRole = project.role || 'owner';
      editor.inert = currentRole === 'viewer';
      archive.hidden = currentRole !== 'owner';
      deleteProject.hidden = currentRole !== 'owner';
      await loadSharing(id, currentRole);
      sourceSettings = project.source_settings || {};
      archive.textContent = project.archived_at ? 'Restore project' : 'Archive project';
      newChat.hidden = Boolean(project.archived_at);
      memberList('[data-chats]', project.chats, 'chats', 'title');
      memberList('[data-files]', project.files, 'files', 'filename');
      memberList('[data-documents]', project.documents, 'documents', 'title');
      memberList('[data-notes]', project.notes, 'notes', 'title');
      memberList('[data-webpages]', project.webpages, 'webpages', 'url');
      // SG-0093: the unified Knowledge list and the project Tasks
      // section refresh with the project.
      renderKnowledge(project);
      await loadProjectTasks(id);
      await loadGlossary(id);
      linkedChatIds = new Set(project.chats.map(({ id: item }) => item));
      linkedFileIds = new Set(project.files.map(({ id: item }) => item));
      linkedDocumentIds = new Set(project.documents.map(({ id: item }) => item));
      for (const kind of Object.keys(optionRequests)) loadSourceOptions(kind, id);
      members.hidden = false;
      status.textContent = '';
    } catch (error) {
      if (request === current && body.isConnected) {
        if (error.status === 404) members.hidden = true;
        projectLoadFailed(error, () => showProject(id, preserveEditor));
      }
    } finally {
      if (!preserveEditor && request === current && !members.hidden) {
        save.disabled = name.disabled = instructions.disabled = defaultModel.disabled = allowTools.disabled
          = memory.disabled = summaryMemory.disabled = archiveRetention.disabled = false;
        save.title = '';
      }
    }
  }

  async function changeMembership(kind, item, include) {
    if (pending || importing || projects.disabled || !projects.value) return;
    if (!item) {
      // REF-15: an Add with nothing selected used to silently no-op
      // (the reload race emptied the select first, REF-6) — say so in
      // place instead of dropping the click without feedback. Removals
      // always carry an id, so only the Add path reaches this.
      if (include) status.textContent = `Choose a ${optionRequests[kind]?.label || kind} first.`;
      return;
    }
    pending = true;
    membershipChanging = true;
    // Smoke race (2026-12-10): `pending` stays true through
    // showProject's trailing awaits (tasks, glossary) AFTER the
    // Knowledge list already shows the previous change — a fast
    // second Add/Remove click landed in that window and the guard
    // above silently dropped it (no request, no feedback; the
    // app-smoke lost a webpage membership that way, twice). Disable
    // the membership buttons for the flight so the click waits for
    // the first change to land instead of vanishing — a disabled
    // button is also the honest state for keyboard users. The
    // buttons are re-queried live when the flight ends: showProject
    // rebuilds the Knowledge list mid-flight, so buttons captured
    // here would be detached by then.
    const setMemberButtonsDisabled = (disabled) => {
      members.querySelectorAll('[data-add-chat], [data-add-file], [data-add-document], [data-add-note], [data-add-webpage]')
        .forEach((button) => { button.disabled = disabled; });
      [...knowledgeList.querySelectorAll('button')]
        .filter((button) => button.textContent.startsWith('Remove '))
        .forEach((button) => { button.disabled = disabled; });
    };
    setMemberButtonsDisabled(true);
    const finishWrite = beginWrite();
    const id = projects.value;
    try {
      // P51-AUTO-AGENT: Add expects not-included, Remove
      // expects included — a stale toggle refuses plainly.
      await apiPut(`/projects/${encodeURIComponent(id)}/${kind}/${encodeURIComponent(item)}`,
        { include, expected_include: !include });
      if (projects.value === id) {
        await showProject(id, true);
        // H3: Add/Remove landed silently; a Remove especially
        // needs words (and the way back) where the person is.
        const label = optionRequests[kind]?.label || kind;
        status.textContent = include
          ? `Added that ${label} to this project.`
          : `Removed that ${label} from this project. `
            + 'It still exists — add it again below if that was a mistake.';
      }
    } catch (error) {
      if (projects.value === id) status.textContent = error.message;
    } finally {
      finishWrite();
      setMemberButtonsDisabled(false);
      membershipChanging = false;
      pending = false;
    }
  }

  projects.addEventListener('change', async () => {
    if (hasProjectDraft()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved project edits?',
        message: 'Your unsaved project edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) {
        projects.value = selected;
        return;
      }
    }
    selected = projects.value;
    showProject(selected);
  });
  retryProject.addEventListener('click', async () => {
    await reloadProject?.();
    if (!body.isConnected || ![document.body, retryProject].includes(document.activeElement)) return;
    (retryProject.hidden ? (selected ? name : projects) : retryProject).focus();
  });
  retryChats.addEventListener('click', () => {
    chatOptions.focus();
    loadSourceOptions('chats', projects.value);
  });
  for (const [kind, { form }] of Object.entries(optionRequests)) {
    form?.addEventListener('submit', (event) => {
      event.preventDefault();
      if (projects.value) loadSourceOptions(kind, projects.value, form.querySelector('input').value.trim());
    });
  }
  body.addEventListener('sangam:project-document-saved', async ({ detail: { projectId } }) => {
    if (projectId !== projects.value || members.hidden) return;
    const current = request;
    try {
      const project = await (await apiGet(`/projects/${encodeURIComponent(projectId)}`)).json();
      if (current !== request || !members.isConnected) return;
      sourceSettings.documents = project.source_settings?.documents || {};
      memberList('[data-documents]', project.documents, 'documents', 'title');
      // D-STAB14-10: the unified Knowledge list holds the Remove action,
      // so it must refresh here too — otherwise a just-saved document is
      // listed (and removable) in the per-kind list but missing above.
      renderKnowledge(project);
      linkedDocumentIds = new Set(project.documents.map(({ id }) => id));
      for (const option of [...documentOptions.options]) {
        if (linkedDocumentIds.has(option.value)) option.remove();
      }
    } catch (error) {
      if (current === request) status.textContent = error.message;
    }
  });
  showArchived.addEventListener('change', async () => {
    if (hasProjectDraft()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved project edits?',
        message: 'Your unsaved project edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) {
        showArchived.checked = !showArchived.checked;
        return;
      }
    }
    showArchived.disabled = projects.disabled = true;
    const previous = selected;
    selected = '';
    await showProject('');
    try { await loadProjects(); }
    catch (error) {
      showArchived.checked = !showArchived.checked;
      selected = previous;
      await showProject(selected);
      status.textContent = error.message;
    } finally {
      showArchived.disabled = projects.disabled = false;
    }
  });
  // SG-0732: the shared filter reloads the project list from ?shared=true.
  showShared.addEventListener('change', async () => {
    if (hasProjectDraft()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved project edits?',
        message: 'Your unsaved project edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) {
        showShared.checked = !showShared.checked;
        return;
      }
    }
    showShared.disabled = projects.disabled = true;
    const previous = selected;
    selected = '';
    await showProject('');
    try { await loadProjects(); }
    catch (error) {
      showShared.checked = !showShared.checked;
      selected = previous;
      await showProject(selected);
      status.textContent = error.message;
    } finally {
      showShared.disabled = projects.disabled = false;
    }
  });
  // SG-0732: share the selected project with another account by username.
  sharingAdd.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = projects.value;
    if (!id) return;
    const username = sharingAdd.querySelector('input').value.trim();
    const role = sharingAdd.querySelector('select').value;
    if (!username) return;
    const scope = `member:${id}:${username}:${role}`;
    try {
      const data = await (await apiFetch(`/projects/${encodeURIComponent(id)}/members`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username, role, idempotency_key: intentKey(scope) }),
      })).json();
      settleIntentKey(scope);
      sharingAdd.reset();
      sharingStatus.textContent = data.deduplicated
        ? 'That account was already added by the earlier request.' : '';
      await loadSharing(id, currentRole);
    } catch (error) {
      settleIntentKey(scope, error);
      sharingStatus.textContent = error.message;
    }
  });
  editor.addEventListener('input', markDraft);
  uploadFile.addEventListener('change', markMemberDrafts);
  chatTitle.addEventListener('input', markMemberDrafts);
  const markImportDraft = () => setWorkspaceDraftStatus(importForm, Boolean(importFile.files.length));
  importFile.addEventListener('change', markImportDraft);
  defaultModel.addEventListener('focus', () => fillModelOptions(defaultModel.value));
  importForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (importing || projects.disabled || pending) return;
    const file = importFile.files[0];
    if (!file) return;
    if (file.size > 32 * 1024 * 1024) {
      status.textContent = 'Project snapshot is over 32 MB.';
      return;
    }
    if (hasProjectDraft()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved project edits and import?',
        message: 'Your unsaved project edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) return;
    }
    const button = importForm.querySelector('button');
    importing = button.disabled = importFile.disabled = projects.disabled = showArchived.disabled = true;
    const finishWrite = beginWrite();
    editor.inert = members.inert = true;
    status.textContent = 'Importing project…';
    let imported;
    const scope = `import:${file.name}:${file.size}:${file.lastModified}`;
    try {
      const response = await apiFetch('/projects/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-Idempotency-Key': intentKey(scope) },
        body: file,
      });
      imported = await response.json();
      settleIntentKey(scope);
      if (!body.isConnected) return;
      importForm.reset();
      markImportDraft();
      await loadProjects(imported.project.id, false);
      showArchived.checked = false;
      selected = imported.project.id;
      await showProject(selected);
      if (!members.hidden) {
        const sources = imported.sources === undefined ? '' : ` Restored ${imported.sources} saved sources.`;
        const planning = imported.plan_items ? ` Restored ${imported.plan_items} plan items.` : '';
        status.textContent = imported.deduplicated
          ? 'This snapshot was already imported by the earlier request; showing that project.'
          : `Imported ${imported.conversations} conversations and ${imported.messages} messages.${sources}${planning}`;
      }
    } catch (error) {
      settleIntentKey(scope, error);
      status.textContent = imported ? 'Project imported. Reopen Projects to refresh the list.' : error.message;
    } finally {
      finishWrite();
      editor.inert = members.inert = false;
      importing = button.disabled = importFile.disabled = projects.disabled = showArchived.disabled = false;
    }
  });
  editor.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (save.disabled || importing || pending || projects.disabled || reloadSettings.disabled) return;
    if (!name.value.trim()) {
      // H3: spaces passed the required check and the refusal
      // named no field. Say it here and focus the name.
      status.textContent = 'Give the project a name first.';
      name.setAttribute('aria-invalid', 'true');
      name.addEventListener('input',
        () => name.removeAttribute('aria-invalid'), { once: true });
      name.focus();
      return;
    }
    // SG-0732: an editor member sends only the fields they may change;
    // the server still enforces the restriction (403 otherwise).
    const payload = currentRole === 'editor'
      ? { name: name.value.trim(), instructions: instructions.value.trim() || null,
          default_model: defaultModel.value || null }
      : { ...editorValues(), name: name.value.trim(), instructions: instructions.value.trim() || null,
          default_model: defaultModel.value || null, memory: memory.value.trim() || null };
    const id = projects.value;
    if (id && settingsRevision) payload.expected_settings_revision = settingsRevision;
    const scope = id ? null : `create:${JSON.stringify(payload)}`;
    if (scope) payload.idempotency_key = intentKey(scope);
    save.disabled = projects.disabled = showArchived.disabled = name.disabled = instructions.disabled
      = defaultModel.disabled = allowTools.disabled = memory.disabled = summaryMemory.disabled = archiveRetention.disabled = true;
    const finishWrite = beginWrite();
    try {
      const response = id ? await apiPut(`/projects/${encodeURIComponent(id)}`, payload)
        : await apiPost('/projects', payload);
      const project = await response.json();
      if (scope) settleIntentKey(scope);
      if (!body.isConnected) return;
      selected = project.id;
      setEditor(project);
      await loadProjects(selected);
      await showProject(selected, true);
    } catch (error) {
      if (scope) settleIntentKey(scope, error);
      status.textContent = error.message;
      if (id && error.status === 409) reloadSettings.hidden = false;
    } finally {
      finishWrite();
      save.disabled = projects.disabled = showArchived.disabled = name.disabled = instructions.disabled
        = defaultModel.disabled = allowTools.disabled = memory.disabled = summaryMemory.disabled = archiveRetention.disabled = false;
    }
  });
  reloadSettings.addEventListener('click', async () => {
    const id = projects.value;
    const current = request;
    reloadSettings.disabled = true;
    status.textContent = 'Loading latest project settings…';
    try {
      const latest = await (await apiGet(`/projects/${encodeURIComponent(id)}`)).json();
      if (request !== current || !body.isConnected) return;
      const earlier = JSON.parse(baseline);
      const edits = Object.entries(editorValues()).filter(([key, value]) => value !== earlier[key]);
      setEditor(latest);
      const currentValues = editorValues();
      const changedTwice = edits.some(([key, value]) => currentValues[key] !== earlier[key] && currentValues[key] !== value);
      writeEditorValues({ ...currentValues, ...Object.fromEntries(edits) });
      markDraft();
      const selectedOption = projects.selectedOptions[0];
      if (selectedOption) selectedOption.textContent = latest.name;
      status.textContent = changedTwice
        ? 'Some of your edited settings also changed in the saved project. Review your edits before saving.'
        : 'Loaded the latest settings and kept your edits.';
      if (document.activeElement === document.body || document.activeElement === reloadSettings) name.focus();
    } catch (error) {
      if (request === current && body.isConnected) status.textContent = error.message;
    } finally {
      reloadSettings.disabled = false;
    }
  });
  newChat.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = projects.value;
    if (!id || pending || importing || save.disabled || projects.disabled) return;
    const model = savedModelId || getSelectedModel()?.id;
    if (!model) {
      newChatStatus.textContent = 'Choose a model in Chat or set a default model here.';
      return;
    }
    const current = request;
    const submittedTitle = chatTitle.value;
    const title = submittedTitle.trim() || 'New project chat';
    pending = true;
    const finishWrite = beginWrite();
    const button = newChat.querySelector('button');
    button.disabled = true;
    try {
      const chat = await (await apiPost('/chats', {
        title, model, project_id: id,
        ...(getSetting('newChatUsesSavedMemory') === false ? { disable_saved_memory: true } : {}),
      })).json();
      if (current !== request || !newChat.isConnected) return;
      // H3: the sidebar still said "No conversations yet" after
      // the first project chat was created and opened.
      import('../sidebar/sidebar.js')
        .then(({ loadChatList }) => loadChatList()).catch(() => {});
      const edited = chatTitle.value !== submittedTitle;
      if (!edited) newChat.reset();
      markMemberDrafts();
      await showProject(id, true);
      if (projects.value === id && newChat.isConnected) {
        if (edited) newChatStatus.textContent = 'Project chat created. Your edited title is still ready to use.';
        else await openConversation(chat.id);
      }
    } catch (error) {
      if (projects.value === id) newChatStatus.textContent = error.message;
    } finally {
      finishWrite();
      pending = button.disabled = false;
    }
  });
  members.querySelector('[data-add-chat]').addEventListener('click', () => changeMembership('chats', chatOptions.value, true));
  members.querySelector('[data-add-file]').addEventListener('click', () => changeMembership('files', fileOptions.value, true));
  uploadForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = projects.value;
    const file = uploadFile.files[0];
    if (!id || pending || importing || projects.disabled || !file) return;
    const button = uploadForm.querySelector('button');
    const wasFocused = document.activeElement === button;
    const current = request;
    const form = new FormData();
    form.append('file', file);
    pending = uploadFile.disabled = button.disabled = true;
    const finishWrite = beginWrite();
    uploadStatus.textContent = 'Uploading…';
    try {
      await apiFetch(`/files?project_id=${encodeURIComponent(id)}`, { method: 'POST', body: form });
      if (projects.value === id && uploadFile.files[0] === file && uploadForm.isConnected) {
        uploadForm.reset();
        markMemberDrafts();
      }
      if (current === request && projects.value === id) {
        await showProject(id, true);
        if (projects.value === id && !members.hidden) uploadStatus.textContent = 'File uploaded and linked.';
      }
    } catch (error) {
      if (current === request) uploadStatus.textContent = error.message;
    } finally {
      finishWrite();
      pending = uploadFile.disabled = button.disabled = false;
      if (wasFocused && projects.value === id && [button, document.body].includes(document.activeElement)
          && uploadForm.getClientRects().length) {
        (uploadFile.files.length ? button : uploadFile).focus();
      }
    }
  });
  members.querySelector('[data-add-document]').addEventListener('click', () =>
    changeMembership('documents', documentOptions.value, true));
  members.querySelector('[data-add-note]').addEventListener('click', () =>
    changeMembership('notes', noteOptions.value, true));
  members.querySelector('[data-add-webpage]').addEventListener('click', () =>
    changeMembership('webpages', webpageOptions.value, true));
  // SG-0093 (D-WS2-8): create a task scoped to this project (owner only
  // — the form is hidden for members, and the server enforces it).
  taskCreate.addEventListener('submit', async (event) => {
    event.preventDefault();
    const id = projects.value;
    const title = taskTitle.value.trim();
    if (!id || !title || pending) return;
    pending = true;
    const finishWrite = beginWrite();
    const button = taskCreate.querySelector('button');
    button.disabled = true;
    const scope = `task:${id}:${title}`;
    try {
      const data = await (await apiPost(`/projects/${encodeURIComponent(id)}/tasks`,
        { title, idempotency_key: intentKey(scope) })).json();
      settleIntentKey(scope);
      taskCreate.reset();
      await loadProjectTasks(id);
      taskStatus.textContent = data.deduplicated
        ? 'That task was already added by the earlier request.' : 'Task added.';
    } catch (error) {
      settleIntentKey(scope, error);
      taskStatus.textContent = error.message;
    } finally {
      finishWrite();
      pending = button.disabled = false;
    }
  });
  archive.addEventListener('click', async () => {
    const id = projects.value;
    const archived = !showArchived.checked;
    if (!id || pending || save.disabled || projects.disabled) return;
    if (hasProjectDraft()) {
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved project edits?',
        message: 'Your unsaved project edits will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) return;
    }
    pending = archive.disabled = projects.disabled = showArchived.disabled = true;
    editor.inert = members.inert = true;
    const finishWrite = beginWrite();
    try {
      await apiPut(`/projects/${encodeURIComponent(id)}/archive`, { archived });
      selected = '';
      await showProject('');
      // H3: same stale-list bug as delete — the archived/restored
      // project stayed in the list above the form.
      await loadProjects('').catch(() => {});
      projects.value = '';
      status.textContent = archived
        ? 'Project archived. Tick “Show archived projects” to bring it back.'
        : 'Project restored.';
    } catch (error) {
      status.textContent = error.message;
    } finally {
      finishWrite();
      editor.inert = members.inert = false;
      pending = archive.disabled = projects.disabled = showArchived.disabled = false;
    }
  });
  deleteProject.addEventListener('click', () => {
    const id = projects.value;
    if (!id || pending || importing || activeWrites || projects.disabled || save.disabled) return;
    const path = `/projects/${encodeURIComponent(id)}`;
    const dialog = document.createElement('dialog');
    dialog.className = 'file-preview-dialog';
    dialog.setAttribute('aria-labelledby', 'project-deletion-title');
    dialog.innerHTML = `
      <h2 id="project-deletion-title">Delete project</h2>
      <p role="status"></p>
      <button type="button" class="btn-secondary" data-review-retry hidden>Retry deletion review</button>
      <form hidden>
        <p><strong data-review-name></strong></p>
        <p data-review-summary></p>
        <p>Project settings, plans and source links are removed. Conversations stay private to your account in Chat. Original files, saved documents, notes and webpages stay available. You can undo straight after deleting — the project, its plan and its links come back. Sharing and published links are not restored.</p>
        <p data-unsaved-warning hidden>Unsaved project edits will be discarded.</p>
        <label>Type the project name
          <input class="provider-key-input" maxlength="80" required autocomplete="off">
        </label>
        <button type="submit" class="btn-danger" disabled>Permanently delete project</button>
      </form>
      <button type="button" class="btn-secondary" data-cancel autofocus>Cancel</button>`;
    const form = dialog.querySelector('form');
    const field = form.querySelector('input');
    const submit = form.querySelector('[type="submit"]');
    const feedback = dialog.querySelector('[role="status"]');
    const retry = dialog.querySelector('[data-review-retry]');
    const cancel = dialog.querySelector('[data-cancel]');
    const controller = new AbortController();
    let review;
    let submitting = false;
    let deleted = false;
    dialog.querySelector('[data-unsaved-warning]').hidden = !hasProjectDraft();

    async function loadReview(message = '') {
      const restoreFocus = Boolean(message) || document.activeElement === retry;
      review = null;
      form.hidden = retry.hidden = submit.disabled = true;
      field.value = '';
      feedback.textContent = 'Loading deletion review…';
      try {
        const data = await (await apiFetch(`${path}/deletion-review`, { signal: controller.signal })).json();
        if (!dialog.open || !dialog.isConnected) return;
        review = data;
        dialog.querySelector('[data-review-name]').textContent = data.name;
        const count = (amount, noun) => `${amount.toLocaleString()} ${noun}${amount === 1 ? '' : 's'}`;
        dialog.querySelector('[data-review-summary]').textContent =
          `${count(data.conversations, 'conversation')} to keep, ${count(data.plan_items, 'plan item')} to remove, `
          + `${count(data.source_links, 'source link')} to remove and ${count(data.published_links, 'published link')} to revoke.`;
        form.hidden = false;
        feedback.textContent = message;
        if (restoreFocus && document.activeElement !== cancel) field.focus();
      } catch (error) {
        if (!dialog.open || !dialog.isConnected) return;
        feedback.textContent = `Could not load the review. ${error.message}`;
        retry.hidden = false;
        if (restoreFocus && document.activeElement !== cancel) retry.focus();
      }
    }
    retry.addEventListener('click', () => loadReview());
    cancel.addEventListener('click', () => dialog.close());
    dialog.addEventListener('cancel', (event) => {
      if (submitting) event.preventDefault();
    });
    dialog.addEventListener('close', () => {
      controller.abort();
      dialog.remove();
      if (body.isConnected) (deleted ? projects : deleteProject).focus();
    }, { once: true });
    field.addEventListener('input', () => {
      submit.disabled = submitting || !review || field.value !== review.name;
    });
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!review || submitting || projects.value !== id || activeWrites || field.value !== review.name) return;
      submitting = submit.disabled = field.disabled = cancel.disabled = true;
      const finishWrite = beginWrite();
      feedback.textContent = 'Deleting project…';
      let stale = false;
      let undoId = '';
      const deletedName = review.name;
      try {
        const result = await (await apiFetch(path, {
          method: 'DELETE',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ confirmation_name: field.value, review_revision: review.review_revision }),
        })).json().catch(() => ({}));
        undoId = result.undo_journal_id || '';
        deleted = true;
      } catch (error) {
        stale = error.status === 409;
        if (!stale && dialog.open) feedback.textContent = error.message;
      } finally {
        finishWrite();
        submitting = field.disabled = cancel.disabled = false;
        submit.disabled = !review || field.value !== review.name;
      }
      if (stale && dialog.open && dialog.isConnected) {
        void loadReview('The project changed. Review the latest details and confirm again.');
      }
      if (!deleted) return;
      import('../sidebar/sidebar.js').then(({ loadChatList }) => loadChatList()).catch(() => {});
      if (projects.isConnected && projects.value === id) {
        selected = projects.value = '';
        await showProject('');
        // H3: the list above the form kept showing (and offering)
        // the deleted project — only the select option was
        // removed. Reload the list so it tells the truth.
        await loadProjects('').catch(() => {});
        status.textContent = 'Project deleted. Its conversations are in Chat.';
      }
      if (dialog.open) dialog.close();
      // H3: offer the Undo the journal supports, where the
      // person already is. No journal entry (too large to keep)
      // means no Undo button — never a broken one.
      showToast({ type: 'success', title: 'Project deleted',
        message: undoId
          ? `“${deletedName}” is deleted. Undo brings it back with its plan and links.`
          : `“${deletedName}” is deleted. It was too large to keep an undo copy.`,
        ...(undoId ? { action: { label: 'Undo', run: async () => {
          try {
            const result = await (await apiFetch(
              `/undo/${encodeURIComponent(undoId)}`,
              { method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: '{}' })).json();
            showToast({ type: 'success', title: 'Undone',
              message: result.message || '' });
            import('../sidebar/sidebar.js')
              .then(({ loadChatList }) => loadChatList()).catch(() => {});
            if (body.isConnected) {
              selected = id;
              await loadProjects(id).catch(() => {});
              await showProject(id);
            }
          } catch (error) {
            showToast({ type: 'error', title: 'Could not undo',
              message: error?.message || '' });
          }
        } } } : {}) });
    });
    body.append(dialog);
    dialog.showModal();
    void loadReview();
  });
  search.addEventListener('submit', async (event) => {
    event.preventDefault();
    const term = searchInput.value.trim();
    const projectId = projects.value;
    if (!term || !projectId) return;
    const current = request;
    const lookup = ++searchRequest;
    const isCurrent = () => current === request && lookup === searchRequest && results.isConnected;
    results.hidden = false;
    searchList.replaceChildren();
    searchStatus.textContent = 'Searching project…';
    try {
      const params = new URLSearchParams({ q: term });
      const response = await apiGet(`/projects/${encodeURIComponent(projectId)}/search?${params}`);
      const { chats, files, documents, notes, webpages, truncated } = await response.json();
      if (!isCurrent()) return;
      // RK-A: show the matched window under a body-only match,
      // so the result explains itself (knowledge-search rule).
      const addResult = (kind, label, open, snippet) => {
        const item = document.createElement('li');
        item.append(`${kind} · `, action(label, open));
        if (snippet) {
          const line = document.createElement('span');
          line.className = 'settings-hint';
          line.textContent = ` — ${snippet}`;
          item.append(line);
        }
        searchList.append(item);
      };
      for (const chat of chats) addResult('Conversation', chat.title, () => openConversation(chat.id), chat.snippet);
      for (const file of files) addResult('File', file.filename, () => previewFile(file.id), file.snippet);
      for (const artifact of documents) addResult('Document', artifact.title, () => openDocument(artifact.id), artifact.snippet);
      for (const note of notes) addResult('Note', note.title, (event) => previewNote(note, event.currentTarget), note.snippet);
      for (const page of webpages) addResult('Webpage', page.url, () => previewFile(page.file_id), page.snippet);
      const count = chats.length + files.length + documents.length + notes.length + webpages.length;
      searchStatus.textContent = count
        ? `${count} ${count === 1 ? 'match' : 'matches'}${truncated ? ' shown. Refine your search for more.' : '.'}`
        : 'No matching project sources.';
    } catch (error) {
      if (isCurrent()) searchStatus.textContent = error.message;
    }
  });
  members.querySelector('[data-export]').addEventListener('click', async (event) => {
    const id = projects.value;
    const button = event.currentTarget;
    const includeText = members.querySelector('[data-export-source-text]').checked;
    const contents = includeText ? 'project instructions, conversation text, project memory, plan checkpoints and saved source text'
      : 'project instructions, conversation text and linked source names';
    if (!id || button.disabled) return;
    // RBA-D: guard before the confirm and re-check the
    // pick/contents after deciding — a changed pick
    // exported the earlier project unnamed.
    button.disabled = true;
    const approvedExport = await showConfirmDialog({
      title: `Export ${contents}?`,
      message: 'Review the downloaded file before sharing it.',
      confirmLabel: 'Export',
      danger: false,
    });
    if (!approvedExport) { button.disabled = false; return; }
    if (projects.value !== id
        || members.querySelector('[data-export-source-text]').checked !== includeText) {
      button.disabled = false;
      status.textContent = 'Your project pick changed while you were deciding, so the earlier project was not exported. Press Export again for the pick now shown.';
      return;
    }
    try {
      const response = await apiGet(`/projects/${encodeURIComponent(id)}/export${includeText ? '?include_source_text=true' : ''}`);
      const blob = await response.blob();
      // RAY-D: a 200 error page saved as the project JSON
      // (genuine application/json keeps its file); empty too.
      if (blob.size === 0) throw new Error('The project export came back empty, so nothing was downloaded. Try again.');
      if (blob.type.startsWith('text/html')
          || /\+json(;|$)/.test(blob.type)
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || /\+xml(;|$)/.test(blob.type)
          || blob.type.startsWith('text/plain')
          || blob.type === '') {
        throw new Error('The project export came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `sangam-project-${id}.json`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
  // P3-50 Pack project: preview totals (with the explicit part list)
  // before exporting, then download or copy per part, or attach the
  // whole pack as the context of a new chat. Strict secret failure names
  // the offending files; the user may explicitly retry with redaction —
  // a secret value is never emitted either way.
  const packStatus = members.querySelector('[data-pack-status]');
  const packParts = members.querySelector('[data-pack-parts]');
  const packToChat = members.querySelector('[data-pack-to-chat]');
  const packRedacted = members.querySelector('[data-pack-redacted]');
  const packFormat = members.querySelector('[data-pack-format]');
  const packInclude = members.querySelector('[data-pack-include]');
  const packIgnore = members.querySelector('[data-pack-ignore]');
  // Whether the last preview ran strict (true) or redacted (false);
  // downloads and copies follow the preview so they never disagree.
  let packStrict = true;
  function packSecretMessage(error) {
    const secretFiles = error.detail?.secret_files;
    if (error.status !== 422 || !Array.isArray(secretFiles) || !secretFiles.length) return null;
    return `Pack refused — ${secretFiles.length} ${secretFiles.length === 1 ? 'file matches' : 'files match'} known credential formats and ${secretFiles.length === 1 ? 'was' : 'were'} NOT packed: ${secretFiles.map((entry) => entry.path).join(', ')}. Remove ${secretFiles.length === 1 ? 'it' : 'them'} from the project, or pack with secrets redacted.`;
  }
  function packQuery(failOnSecrets) {
    const params = new URLSearchParams();
    if (packInclude.value.trim()) params.set('include', packInclude.value.trim());
    if (packIgnore.value.trim()) params.set('ignore', packIgnore.value.trim());
    if (!failOnSecrets) params.set('fail_on_secrets', 'false');
    return params.toString();
  }
  function packFileName(id, format, part, partCount) {
    return `sangam-project-${id}-pack${partCount > 1 ? `-part${part}-of-${partCount}` : ''}.${format === 'xml' ? 'xml' : 'md'}`;
  }
  async function fetchPackText(id, format, part, failOnSecrets) {
    const params = new URLSearchParams({ format });
    if (part) params.set('part', String(part));
    if (packInclude.value.trim()) params.set('include', packInclude.value.trim());
    if (packIgnore.value.trim()) params.set('ignore', packIgnore.value.trim());
    if (!failOnSecrets) params.set('fail_on_secrets', 'false');
    const response = await apiGet(`/projects/${encodeURIComponent(id)}/pack?${params}`);
    // RAV judge: a 200 HTML error page saved as the pack
    // .md/.xml file; refuse it plainly instead.
    if ((response.headers.get('content-type') || '')
        .startsWith('text/html')) {
      throw new Error('That pack came back as an error page, '
        + 'so nothing was downloaded. Sign in again, then retry.');
    }
    return response.text();
  }
  function renderPackParts(id, data) {
    packParts.innerHTML = '';
    packParts.hidden = false;
    for (const part of data.parts) {
      const row = document.createElement('p');
      row.className = 'settings-hint';
      row.textContent = `Part ${part.part} of ${data.part_count} — ${part.file_count} ${part.file_count === 1 ? 'file' : 'files'} · ${part.total_tokens.toLocaleString()} tokens `;
      const download = document.createElement('button');
      download.type = 'button';
      download.className = 'btn-secondary';
      download.textContent = `Download part ${part.part}`;
      download.addEventListener('click', async (event) => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
          const format = packFormat.value;
          const url = URL.createObjectURL(new Blob([await fetchPackText(id, format, part.part, packStrict)], {
            type: format === 'xml' ? 'application/xml' : 'text/markdown',
          }));
          const link = document.createElement('a');
          link.href = url;
          link.download = packFileName(id, format, part.part, data.part_count);
          link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          packStatus.textContent = `Part ${part.part} downloaded. Review it before sharing it.`;
        } catch (error) {
          packStatus.textContent = packSecretMessage(error) || error.message;
        } finally {
          button.disabled = false;
        }
      });
      const copy = document.createElement('button');
      copy.type = 'button';
      copy.className = 'btn-secondary';
      copy.textContent = `Copy part ${part.part}`;
      copy.addEventListener('click', async (event) => {
        const button = event.currentTarget;
        button.disabled = true;
        try {
          await copyTextToClipboard(await fetchPackText(id, packFormat.value, part.part, packStrict));
          packStatus.textContent = `Part ${part.part} copied to clipboard. Review it before pasting it anywhere.`;
        } catch (error) {
          packStatus.textContent = packSecretMessage(error) || error.message;
        } finally {
          button.disabled = false;
        }
      });
      row.append(download, ' ', copy);
      packParts.append(row);
    }
  }
  async function runPackPreview(failOnSecrets) {
    const id = projects.value;
    if (!id) return;
    packStatus.textContent = 'Packing preview…';
    packRedacted.hidden = true;
    try {
      const query = packQuery(failOnSecrets);
      const data = await (await apiGet(`/projects/${encodeURIComponent(id)}/pack-preview${query ? `?${query}` : ''}`)).json();
      packStrict = failOnSecrets;
      const method = data.token_method === 'cl100k_base' ? 'exact token counts' : 'estimated token counts';
      const excluded = data.excluded.map((entry) => `${entry.path} (${entry.reason})`).join(', ');
      packStatus.textContent = `${data.file_count} ${data.file_count === 1 ? 'file' : 'files'} · `
        + `${data.total_tokens.toLocaleString()} tokens (${method})`
        + (data.part_count > 1 ? ` · splits into ${data.part_count} parts` : '')
        + (data.redacted_count ? ` · ${data.redacted_count} ${data.redacted_count === 1 ? 'file' : 'files'} with secrets redacted` : '')
        + (data.excluded_count ? ` · excluded: ${excluded}` : ' · nothing excluded')
        + (failOnSecrets ? '' : ' · packed with secrets redacted');
      renderPackParts(id, data);
      packToChat.hidden = false;
    } catch (error) {
      packParts.hidden = true;
      packToChat.hidden = true;
      const secretMessage = packSecretMessage(error);
      if (secretMessage) {
        packStatus.textContent = secretMessage;
        packRedacted.hidden = false;
      } else {
        packStatus.textContent = error.message;
      }
    }
  }
  members.querySelector('[data-pack-preview]').addEventListener('click', async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await runPackPreview(true);
    } finally {
      button.disabled = false;
    }
  });
  packRedacted.addEventListener('click', async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await runPackPreview(false);
    } finally {
      button.disabled = false;
    }
  });
  packToChat.addEventListener('click', async (event) => {
    const id = projects.value;
    const button = event.currentTarget;
    if (!id) return;
    const model = savedModelId || getSelectedModel()?.id;
    if (!model) {
      packStatus.textContent = 'Choose a model in Chat or set a default model here.';
      return;
    }
    button.disabled = true;
    packStatus.textContent = 'Packing project into a new chat…';
    const packBody = {
      format: packFormat.value,
      model,
      ...(packInclude.value.trim() ? { include: packInclude.value.trim() } : {}),
      ...(packIgnore.value.trim() ? { ignore: packIgnore.value.trim() } : {}),
      fail_on_secrets: packStrict,
    };
    const scope = `pack:${id}:${JSON.stringify(packBody)}`;
    try {
      const data = await (await apiPost(`/projects/${encodeURIComponent(id)}/pack-to-chat`,
        { ...packBody, idempotency_key: intentKey(scope) })).json();
      settleIntentKey(scope);
      packStatus.textContent = data.deduplicated
        ? 'That pack chat was already created by the earlier request; opening it.'
        : `New chat created with the pack as context (${data.file_count} ${data.file_count === 1 ? 'file' : 'files'}, ${data.total_tokens.toLocaleString()} tokens${data.part_count > 1 ? `, ${data.part_count} parts` : ''}).`;
      await openConversation(data.chat_id);
    } catch (error) {
      settleIntentKey(scope, error);
      const secretMessage = packSecretMessage(error);
      if (secretMessage) {
        packStatus.textContent = secretMessage;
        packRedacted.hidden = false;
      } else {
        packStatus.textContent = error.message;
      }
    } finally {
      button.disabled = false;
    }
  });
  async function loadInitialProjects() {
    retryProject.hidden = true;
    save.disabled = projects.disabled = showArchived.disabled = true;
    save.title = projects.title = showArchived.title = 'Loading your projects…';
    status.textContent = 'Loading your projects…';
    try {
      await loadProjects();
      status.textContent = '';
    } catch (error) {
      projectLoadFailed(error, loadInitialProjects);
    } finally {
      save.disabled = projects.disabled = showArchived.disabled = false;
      save.title = projects.title = showArchived.title = '';
    }
  }

  setEditor(null);
  await loadInitialProjects();
}
