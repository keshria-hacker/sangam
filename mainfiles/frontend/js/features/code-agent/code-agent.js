/**
 * Code Agent tab — autonomous coding agent UI (Sangam-native).
 * Task input + live execution log (thoughts, tool calls, results).
 */
import { apiFetch, apiPost, parseSSE, plainApiMessage } from '../../shared/http.js';
import * as jobsMod from '../../core/jobs.js';
import { showToast } from '../../shared/toast.js';
import { wireSectionTabs } from '../../shared/section_tabs.js';
import { setWorkspaceDraftStatus, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { appendStep, clearLog } from '../../shared/runlog.js';
import { createTerminalViewer } from '../../shared/terminal.js';
import { getModels } from '../../core/state.js';
import { wireFormDraft } from '../../shared/inline_editor_back.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}


// Pending task for the Chat escalation (SG-0469): set by
// openCodeAgentWithTask() before the tab opens; consumed once by
// renderCodeAgentView() into #caTask.
let pendingCodeTask = null;

/**
 * Open the Code tab with a task prefilled (Chat "Open in Code Agent"
 * escalation, SG-0469). The task is not submitted — the user reviews it
 * and presses Run.
 */
export async function openCodeAgentWithTask(task) {
  pendingCodeTask = typeof task === 'string' ? task : '';
  const { showToolSection } = await import('../tabs/tabs.js');
  showToolSection('work', 'code');
}

/**
 * Render the Code Agent into a tab body.
 */
async function renderCodeAgentView(bodyEl) {
  bodyEl.innerHTML = `
    <div class="code-agent">
      <section class="ca-human" aria-label="Write code yourself">
        <h3>Write code yourself</h3>
        <p class="settings-hint">No AI needed. Write a file, save it in your workspace, and run it here. Python (.py) and JavaScript (.js) can run; other files can be edited and saved. Click a file in Workspace below to open it here. Shortcuts: Ctrl+S saves, Ctrl+Enter runs, Tab indents.</p>
        <p class="settings-hint"><strong>Run file is not sandboxed:</strong> the code runs on your computer with your account's permissions and can read and change your files and use the network. Only run code you trust.</p>
        <div class="ca-files-controls">
          <input type="text" id="caHumanPath" name="path" class="provider-key-input" value="hello.py" aria-label="File name" placeholder="hello.py">
          <button class="btn-secondary btn-sm" id="caHumanOpen" type="button">Open file</button>
          <button class="btn-secondary btn-sm" id="caHumanSave" type="button">Save file</button>
          <button class="btn-primary btn-sm" id="caHumanRun" type="button"><i class="fa-solid fa-play" aria-hidden="true"></i> Run file</button>
        </div>
        <textarea id="caHumanCode" name="code" rows="10" spellcheck="false" autocapitalize="none" autocorrect="off" aria-label="Your code" placeholder="print('Hello from Sangam')"></textarea>
        <p class="settings-hint" id="caHumanStatus" role="status"></p>
        <pre role="region" class="ca-file-preview hidden" id="caHumanOut" tabindex="0" aria-label="Program output"></pre>
      </section>
      <h3>Or ask the code agent</h3>
      <div class="ca-input-row">
        <textarea id="caTask" name="task" rows="3" placeholder="Describe the coding task, e.g. add input validation and a test" aria-label="Coding task"></textarea>
        <div class="ca-controls">
          <label class="ca-iter">Max steps
            <select id="caIters" class="provider-key-input">
              <option value="6">6</option>
              <option value="12" selected>12</option>
              <option value="20">20</option>
            </select>
          </label>
          <label class="ca-tdd"><input type="checkbox" id="caTdd"> Write the test first <span class="settings-hint">TDD</span></label>
          <button class="btn-secondary" id="caEstimate" type="button">Estimate cost</button>
          <button class="btn-primary" id="caRun" type="button"><i class="fa-solid fa-play" aria-hidden="true"></i> Run agent</button>
          <button class="btn-secondary hidden" id="caStop" type="button" aria-label="Stop the code agent"><i class="fa-solid fa-stop" aria-hidden="true"></i> Stop</button>
        </div>
        <details class="ca-run-options">
          <summary>Run options</summary>
          <div class="ca-controls">
          <label class="ca-mode">Mode
            <select id="caMode" class="provider-key-input" aria-label="Run mode">
              <option value="build" selected>Build</option>
              <option value="review">Review</option>
              <option value="audit">Audit</option>
              <option value="ponytail-review">Ponytail review</option>
              <option value="ponytail-audit">Ponytail audit</option>
            </select>
          </label>
          <label class="ca-mode">Reuse ladder
            <select id="caPonytail" class="provider-key-input" aria-label="Reuse ladder mode">
              <option value="off" selected>Off</option>
              <option value="lite">Lite — ladder only</option>
              <option value="full">Full — ladder + review</option>
              <option value="ultra">Ultra — ladder + review + audit hooks</option>
            </select>
          </label>
          <label class="ca-mode">Permission
            <select id="caPermission" class="provider-key-input" aria-label="Permission mode">
              <option value="ask" selected>Ask — approve edits &amp; commands</option>
              <option value="plan">Plan — read-only, review each step before building</option>
              <option value="accept-edits">Accept edits — edits auto, commands ask</option>
              <option value="auto">Auto — safe actions auto, rest ask</option>
              <option value="bypass">Bypass — no approval prompts this run</option>
            </select>
          </label>
          <label class="ca-mode">Folder scope
            <input type="text" id="caScope" class="provider-key-input" placeholder="Whole workspace" aria-label="Monorepo folder scope" list="caScopeList">
            <datalist id="caScopeList"></datalist>
          </label>
          <label class="ca-lifecycle"><input type="checkbox" id="caIsolate"> Work in a separate copy <span class="settings-hint">its own branch, kept for review</span></label>
          <label class="ca-lifecycle"><input type="checkbox" id="caLifecycle"> Guided run lifecycle <span class="settings-hint">clarify → design → plan → build → test → review → finish</span></label>
          <fieldset class="ca-gates hidden" id="caGates">
            <legend>Pause for approval before…</legend>
            <label><input type="checkbox" data-gate-stage="clarify"> Clarify</label>
            <label><input type="checkbox" data-gate-stage="design"> Design</label>
            <label><input type="checkbox" data-gate-stage="plan"> Plan</label>
            <label><input type="checkbox" data-gate-stage="build"> Build</label>
            <label><input type="checkbox" data-gate-stage="test"> Test</label>
            <label><input type="checkbox" data-gate-stage="review"> Review</label>
            <label><input type="checkbox" data-gate-stage="finish"> Finish</label>
          </fieldset>
          </div>
        </details>
        <div id="caEstimateOut" class="settings-hint" role="status"></div>
      </div>
      <div class="ca-log" id="caLog">
        <div class="no-results"><strong>Nothing here yet — press Run to start.</strong>The agent will inspect your workspace, edit files, and run commands here. When a run starts, this panel shows the files it plans to change, the commands it runs, and the result of each step. Nothing runs until you press Run.</div>
      </div>
      <p class="settings-hint" data-ca-phase role="status"></p>
      <section class="ca-debt" aria-label="Shortcut notes">
        <h3>Shortcut notes in your code</h3>
        <p class="settings-hint">Places where your code says <code>shortcut:</code> — a quick way taken for now — are listed here, ones with no plan to improve them first. Resolve asks the code agent to fix one properly.</p>
        <button class="btn-secondary btn-sm" id="caDebtLoad" type="button">Load shortcut notes</button>
        <p class="settings-hint" id="caDebtStatus" role="status"></p>
        <div id="caDebtList" data-debt-list></div>
      </section>
      <section class="ca-terminal" aria-label="Terminal output">
        <h3>Terminal</h3>
        <div class="ca-terminal-view" id="caTerminal"></div>
      </section>
      <section class="ca-folders" aria-label="Folders on this computer">
        <h3>Folders on this computer</h3>
        <p class="settings-hint">Folders you allowed the file tools to use. A file-tool write in an added folder shows the folder, the file and a preview of the change, and always asks you first. Command and code tools are not confined to these folders — their approval settings are the control.</p>
        <div data-ca-folder-grants><p class="settings-hint">Loading folders…</p></div>
      </section>
      <section class="ca-workspace" aria-label="Workspace explorer">
        <h3>Workspace</h3>
        <p class="settings-hint">Browse the code workspace, preview a file, and see its git diff. Secret-like files are never previewed.</p>
        <div class="ca-files-controls">
          <button class="btn-secondary btn-sm" id="caWsLoad" type="button">Load workspace</button>
          <button class="btn-secondary btn-sm" id="caGitStatus" type="button">Git status</button>
          <button class="btn-secondary btn-sm" id="caCommitDraft" type="button">Draft commit</button>
          <button class="btn-secondary btn-sm" id="caPrDraft" type="button">Draft pull request</button>
        </div>
        <p class="settings-hint" id="caWsStatus" role="status"></p>
        <div class="ca-explorer-grid">
          <div id="caWsTree"></div>
          <div>
            <button class="btn-secondary btn-sm hidden" id="caWsEdit" type="button">Edit this file above</button>
            <pre role="region" class="ca-file-preview hidden" id="caWsPreview" tabindex="0" aria-label="Workspace file preview"></pre>
            <pre role="region" class="ca-file-preview hidden" id="caWsDiff" tabindex="0" aria-label="Workspace file diff"></pre>
          </div>
        </div>
        <div id="caGitOut"></div>
        <details>
          <summary>Code help for the previewed file</summary>
          <p class="settings-hint">Definition, references and hover for a symbol; ghost-text and next-edit suggestions from your model. Suggestions are shown only — nothing is written.</p>
          <div class="ca-files-controls">
            <input type="text" id="caLspSymbol" class="provider-key-input" placeholder="Symbol name" aria-label="Symbol name">
            <button class="btn-secondary btn-sm" id="caLspDefinition" type="button">Definition</button>
            <button class="btn-secondary btn-sm" id="caLspReferences" type="button">References</button>
            <button class="btn-secondary btn-sm" id="caGhost" type="button">Ghost-text</button>
            <button class="btn-secondary btn-sm" id="caNextEdit" type="button">Next edit</button>
          </div>
          <p class="settings-hint" id="caLspStatus" role="status"></p>
          <pre role="region" class="ca-file-preview hidden" id="caLspOut" tabindex="0" aria-label="Code help result"></pre>
        </details>
      </section>
      <section class="ca-files" aria-label="Workspace files">
        <h3>Files</h3>
        <p class="settings-hint">Your uploaded files and code artifacts — the files the Code Agent can work with. Another account's files never appear here.</p>
        <div class="ca-files-controls">
          <input type="search" id="caFileSearch" class="provider-key-input" placeholder="Filter files…" aria-label="Filter workspace files">
          <button class="btn-secondary btn-sm" id="caFilesRefresh" type="button">Refresh files</button>
        </div>
        <p class="settings-hint" id="caFilesStatus" role="status"></p>
        <div class="ca-explorer-grid">
          <div id="caFileTree"></div>
          <pre role="region" class="ca-file-preview hidden" id="caFilePreview" tabindex="0" aria-label="File preview"></pre>
        </div>
      </section>
      <details class="ca-explore">
        <summary><i class="fa-solid fa-diagram-project" aria-hidden="true"></i> Find code</summary>
        <form class="ca-explore-row">
          <select id="caMapQuery" class="provider-key-input" aria-label="Code lookup type">
            <option value="explain">What calls / uses…</option>
            <option value="path">How do A and B connect…</option>
          </select>
          <input type="text" id="caMapTarget" class="provider-key-input" aria-label="Code symbol or path"
            placeholder="Symbol name, or A -> B">
          <button class="btn-secondary btn-sm" id="caMapGo" type="submit">Ask</button>
        </form>
        <p id="caMapStatus" class="settings-hint" role="status"></p>
        <pre role="region" class="ca-map-out hidden" id="caMapOut" tabindex="0" aria-label="Code lookup result"></pre>
      </details>
    </div>`;

  // Round Z Lane B: read-only folder summary (lazy; widening
  // access lives in Settings, never on this page or a phone).
  import('../settings/folder_grants.js')
    .then(({ renderFolderGrantsSummary }) => {
      const host = bodyEl.querySelector('[data-ca-folder-grants]');
      if (host) return renderFolderGrantsSummary(host);
      return null;
    })
    .catch(() => {
      const host = bodyEl.querySelector('[data-ca-folder-grants]');
      if (host) host.innerHTML = '<p class="settings-hint">Folders could not be loaded. Nothing was changed.</p>';
    });
  const taskEl = bodyEl.querySelector('#caTask');
  const runBtn = bodyEl.querySelector('#caRun');
  const stopBtn = bodyEl.querySelector('#caStop');
  const logEl = bodyEl.querySelector('#caLog');
  const phaseEl = bodyEl.querySelector('[data-ca-phase]');
  // SG-0255: the terminal viewer is a separate region from the run
  // log — it shows the raw command output behind the agent's steps,
  // with search/filter, copy and error highlighting (terminal.js).
  const terminal = createTerminalViewer(bodyEl.querySelector('#caTerminal'));
  // P9-EXIST human coding: open/save/run own files, provider-free.
  const humanPath = bodyEl.querySelector('#caHumanPath');
  const humanCode = bodyEl.querySelector('#caHumanCode');
  const humanStatus = bodyEl.querySelector('#caHumanStatus');
  const humanOut = bodyEl.querySelector('#caHumanOut');
  const humanJson = async (path, payload) => {
    const res = payload
      ? await apiPost(path, payload)
      : await apiFetch(path);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
    return data;
  };
  // P12-CAPABILITY: the human editor used to lose work quietly —
  // opening another file discarded unsaved edits, saving a large
  // (truncated-on-open) file overwrote it with only its first part,
  // and Tab jumped out of the editor. Track dirty/truncated state
  // and guard both paths; Ctrl+S / Ctrl+Enter / Tab behave as a
  // person writing code expects.
  let caHumanSaved = humanCode.value;
  let caHumanTruncatedPath = '';
  // P15-CREATIVE stale-save guard: remember the opened file's hash so
  // saving refuses to overwrite a version changed since opening.
  let caHumanOpened = { path: '', sha256: null };
  const caHumanDirty = () => humanCode.value !== caHumanSaved;
  const caHumanTruncated = () => caHumanTruncatedPath !== ''
    && humanPath.value.trim() === caHumanTruncatedPath;
  humanCode.addEventListener('input', () => {
    if (caHumanDirty()) humanStatus.textContent = 'Unsaved changes';
  });
  // RAAD: unsaved code vanished on reload/refresh with no warning
  // (measured in Chromium: typed file + code, reload, editor back
  // to empty hello.py). Keep the words on this device, scoped to
  // the account like chat drafts; a successful save forgets them
  // (humanSave dispatches reset) because they are in the file.
  wireFormDraft(bodyEl.querySelector('.ca-human'), 'code-human', {
    only: '#caHumanPath, #caHumanCode',
    max: 200000,
    onRestore: () => {
      if (caHumanDirty()) {
        humanStatus.textContent = 'Unsaved changes — your words '
          + 'were kept on this device from before.';
      }
    },
  });
  humanCode.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      bodyEl.querySelector('#caHumanSave').click();
    } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      bodyEl.querySelector('#caHumanRun').click();
    } else if (e.key === 'Tab') {
      e.preventDefault();
      const { selectionStart, selectionEnd, value } = humanCode;
      if (e.shiftKey) {
        const lineStart = value.lastIndexOf('\n', selectionStart - 1) + 1;
        const cut = value.slice(lineStart).match(/^ {1,4}/)?.[0].length || 0;
        if (cut) {
          humanCode.setRangeText('', lineStart, lineStart + cut, 'end');
          humanCode.selectionStart = Math.max(lineStart, selectionStart - cut);
          humanCode.selectionEnd = Math.max(lineStart, selectionEnd - cut);
        }
      } else {
        humanCode.setRangeText('    ', selectionStart, selectionEnd, 'end');
      }
      humanCode.dispatchEvent(new Event('input', { bubbles: true }));
    }
  });
  // P45-UI38: Open/Save/Run guarded only themselves; saving or
  // opening while a run was in flight raced the run's own save.
  const humanBtns = ['#caHumanOpen', '#caHumanSave', '#caHumanRun']
    .map((sel) => bodyEl.querySelector(sel));
  let humanBusy = false;
  const setHumanBusy = (busy) => {
    humanBusy = busy;
    humanBtns.forEach((b) => { if (b) b.disabled = busy; });
  };
  bodyEl.querySelector('#caHumanOpen').addEventListener('click', async () => {
    if (humanBusy) return;
    setHumanBusy(true);
    try {
      // RX-A: read the file first, ask about discarding only once it
      // is known to open — before, a missing/outside file still
      // demanded "Discard and open" and then errored (reproduced in
      // Chromium), which reads as the unsaved code being thrown away
      // for nothing. A failed open never touches the editor.
      const data = await humanJson(`/code-agent/workspace/preview?path=${encodeURIComponent(humanPath.value.trim())}`);
      if (data.binary) throw new Error('That is a binary file — it cannot be edited here.');
      if (caHumanDirty() && !await showConfirmDialog({
        title: 'Discard unsaved changes?',
        message: 'Your unsaved code will be replaced by the file you open.',
        confirmLabel: 'Discard and open',
      })) {
        humanStatus.textContent = 'Kept your unsaved code — the file was not opened.';
        return;
      }
      humanCode.value = data.content || '';
      caHumanSaved = humanCode.value;
      caHumanOpened = { path: humanPath.value.trim(), sha256: data.sha256 || null };
      caHumanTruncatedPath = data.truncated ? humanPath.value.trim() : '';
      humanStatus.textContent = data.truncated
        ? `Opened ${data.path} — first part only (file is large). Saving is blocked so the rest is not lost; change the file name to save this part as a copy.`
        : `Opened ${data.path}.`;
    } catch (err) {
      // BB-TABS: the default name (hello.py) does not exist on a fresh
      // workspace, so the first Open click used to answer with backend
      // jargon ("not a file: hello.py") and no next step.
      const wanted = humanPath.value.trim();
      humanStatus.textContent = /^not a file:/.test(err.message)
        ? `No file named ${wanted || 'that'} yet — write your code below and press Save file to create it, or pick a file from Workspace below.`
        : `Could not open: ${err.message}`;
    } finally { setHumanBusy(false); }
  });
  const humanSave = async () => {
    if (caHumanTruncated()) {
      throw new Error('only the first part of this large file is '
        + 'shown, so saving would delete the rest. Change the file '
        + 'name to save this part as a copy instead.');
    }
    const savePath = humanPath.value.trim();
    // RY-A: snapshot what was sent; words typed while saving are
    // not on disk and must stay dirty, not be marked saved.
    const sentContent = humanCode.value;
    const data = await humanJson('/code-agent/workspace/file', {
      path: savePath, content: sentContent,
      ...(caHumanOpened.path === savePath && caHumanOpened.sha256
        ? { expected_sha256: caHumanOpened.sha256 } : {}),
    });
    caHumanSaved = sentContent;
    caHumanOpened = { path: savePath, sha256: data.sha256 || null };
    if (humanCode.value === sentContent
        && humanPath.value.trim() === savePath) {
      bodyEl.querySelector('.ca-human')
        ?.dispatchEvent(new Event('reset'));
    }
    humanStatus.textContent = `Saved ${data.path} (${data.lines} lines).`;
    return data;
  };
  bodyEl.querySelector('#caHumanSave').addEventListener('click', async () => {
    if (humanBusy) return;
    // RO-A: a fresh editor is empty and named hello.py, so one
    // accidental Save wiped the saved hello.py to 0 lines with no
    // warning (reproduced in a real browser). Emptying a file you
    // opened here stays allowed; saving empty over a file you have
    // not opened does not.
    if (!humanCode.value.trim()
        && caHumanOpened.path !== humanPath.value.trim()) {
      humanStatus.textContent = 'Nothing to save yet — the editor is '
        + 'empty, and saving now would replace '
        + `${humanPath.value.trim() || 'that file'} with an empty file. `
        + 'Write some code first, or open the file if you really '
        + 'mean to empty it.';
      humanCode.focus();
      return;
    }
    setHumanBusy(true);
    try { await humanSave(); } catch (err) { humanStatus.textContent = `Could not save: ${err.message}`; }
    finally { setHumanBusy(false); }
  });
  bodyEl.querySelector('#caHumanRun').addEventListener('click', async () => {
    if (humanBusy) return;
    // G4: the grey example in the empty box is only a hint, not
    // code — running it created an empty file and said "Finished
    // (exit code 0) (no output)", which reads as success.
    if (!humanCode.value.trim()) {
      humanStatus.textContent = 'Write some code first — the grey '
        + 'example is only a hint. Then press Run file.';
      humanCode.focus();
      return;
    }
    setHumanBusy(true);
    try {
      // RR-A: Run saves first — say so, or the person cannot tell
      // their unsaved edit just replaced the file on disk.
      const hadUnsaved = caHumanDirty();
      const saved = await humanSave();
      humanStatus.textContent = hadUnsaved
        ? 'Saved your changes. Running…' : 'Running…';
      // Run the file that was saved, even if the name box changed
      // while saving.
      const run = await humanJson('/code-agent/workspace/run',
        { path: saved.path });
      humanOut.classList.remove('hidden');
      humanOut.textContent = [run.stdout, run.stderr].filter(Boolean).join('\n')
        || '(no output)';
      const savedNote = hadUnsaved ? 'Your changes were saved first. ' : '';
      humanStatus.textContent = savedNote + (run.timed_out
        ? 'Stopped — the program ran too long.'
        : run.returncode === 0
          ? `Finished — no errors${run.truncated ? ' (output shortened)' : ''}.`
          : `Your code hit an error — the details are below (exit code ${run.returncode})${run.truncated ? ', output shortened' : ''}.`);
    } catch (err) {
      // G4: the previous run's output stayed on screen under a
      // "Could not run" status, reading as this run's result.
      humanOut.textContent = '';
      humanOut.classList.add('hidden');
      humanStatus.textContent = `Could not run: ${err.message}`;
    }
    finally { setHumanBusy(false); }
  });
  // SG-0088 (D-WS2-2): unified file tree — the caller's uploads +
  // code artifacts, owner-scoped by the endpoints themselves. No raw
  // WORKSPACE_ROOT listing: it defaults to the server project root.
  const filesStatus = bodyEl.querySelector('#caFilesStatus');
  const fileTree = bodyEl.querySelector('#caFileTree');
  const fileSearch = bodyEl.querySelector('#caFileSearch');
  const filePreview = bodyEl.querySelector('#caFilePreview');
  let codeFiles = { files: [], artifacts: [] };
  let filesRequest = 0;
  let codeFilesLoaded = false;
  async function loadCodeFiles(query = '') {
    const request = ++filesRequest;
    filesStatus.textContent = 'Loading files…';
    // P45-UI38: shown files stay while reloading; wiping first
    // made a failed refresh/search read as "no files".
    try {
      const params = query ? `?q=${encodeURIComponent(query)}` : '';
      const [filesData, artifactsData] = await Promise.all([
        (await apiFetch(`/files${params}`)).json(),
        (await apiFetch('/artifacts?type=code')).json(),
      ]);
      if (request !== filesRequest || !bodyEl.isConnected) return;
      if (!Array.isArray(filesData.files) || !Array.isArray(artifactsData.artifacts)) {
        throw new Error('The file list came back unreadable.');
      }
      const needle = query.toLowerCase();
      codeFiles = {
        files: filesData.files.filter((f) => f && f.id != null)
          .map((f) => ({ ...f, filename: String(f.filename || '(unnamed file)') })),
        artifacts: artifactsData.artifacts
          .filter((a) => a && a.id != null)
          .map((a) => ({ ...a, title: String(a.title || '(untitled artifact)') }))
          .filter((a) => !needle || a.title.toLowerCase().includes(needle)),
      };
      codeFilesLoaded = true;
      renderCodeFileTree();
      filesStatus.textContent = '';
    } catch (err) {
      if (request !== filesRequest || !bodyEl.isConnected) return;
      filesStatus.textContent = codeFilesLoaded
        ? `Could not load files: ${err?.message || err} — the files below are from before and may be out of date. Press Refresh files to try again.`
        : `Could not load files: ${err?.message || err} Press Refresh files to try again.`;
    }
  }
  function renderCodeFileTree() {
    fileTree.replaceChildren();
    filePreview.classList.add('hidden');
    filePreview.textContent = '';
    const groups = [
      { title: 'Uploads', rows: codeFiles.files, label: (f) => f.filename,
        open: (f) => previewCodeFile(f), empty: 'No uploaded files yet.' },
      { title: 'Code artifacts', rows: codeFiles.artifacts, label: (a) => a.title,
        open: (a) => openCodeArtifact(a), empty: 'No code artifacts yet.' },
    ];
    for (const group of groups) {
      const heading = document.createElement('h4');
      heading.className = 'ca-files-group';
      heading.textContent = `${group.title} (${group.rows.length})`;
      fileTree.append(heading);
      if (!group.rows.length) {
        const empty = document.createElement('p');
        empty.className = 'settings-hint';
        empty.textContent = group.empty;
        fileTree.append(empty);
        continue;
      }
      const list = document.createElement('ul');
      list.className = 'ca-file-tree';
      for (const row of group.rows) {
        const item = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-secondary btn-sm';
        button.textContent = group.label(row);
        button.title = group.label(row);
        button.addEventListener('click', () => group.open(row));
        item.append(button);
        list.append(item);
      }
      fileTree.append(list);
    }
  }
  async function previewCodeFile(file) {
    filePreview.classList.remove('hidden');
    filePreview.textContent = 'Loading preview…';
    try {
      const data = await (await apiFetch(`/files/${encodeURIComponent(file.id)}/preview`)).json();
      if (!filePreview.isConnected) return;
      filePreview.textContent = data.preview || 'No extracted text is available.';
    } catch (err) {
      if (filePreview.isConnected) filePreview.textContent = `Could not load preview: ${err?.message || err}`;
    }
  }
  async function openCodeArtifact(artifact) {
    const { openArtifactWorkspace } = await import('../tabs/tabs.js');
    if (bodyEl.isConnected) openArtifactWorkspace(artifact.id);
  }
  let searchTimer = 0;
  fileSearch.addEventListener('input', () => {
    window.clearTimeout(searchTimer);
    searchTimer = window.setTimeout(() => loadCodeFiles(fileSearch.value.trim()), 300);
  });
  bodyEl.querySelector('#caFilesRefresh')?.addEventListener('click', () => loadCodeFiles(fileSearch.value.trim()));
  void loadCodeFiles();
  const iterationsEl = bodyEl.querySelector('#caIters');
  const tddEl = bodyEl.querySelector('#caTdd');
  const modeEl = bodyEl.querySelector('#caMode');
  const ponytailEl = bodyEl.querySelector('#caPonytail');
  const lifecycleEl = bodyEl.querySelector('#caLifecycle');
  const gatesEl = bodyEl.querySelector('#caGates');
  const estimateBtn = bodyEl.querySelector('#caEstimate');
  const estimateOut = bodyEl.querySelector('#caEstimateOut');
  const selectedGates = () => [...bodyEl.querySelectorAll('#caGates [data-gate-stage]:checked')]
    .map((box) => box.dataset.gateStage);
  const syncGates = () => gatesEl.classList.toggle('hidden', !lifecycleEl.checked || (modeEl.value || 'build') !== 'build');
  // RAAD: the coding-task words also died on reload. Only the task
  // box persists — permission mode, run mode and approval gates in
  // the same panel always start at their safe defaults.
  wireFormDraft(bodyEl.querySelector('.ca-input-row'), 'code-task', {
    only: '#caTask',
  });
  if (pendingCodeTask) {
    taskEl.value = pendingCodeTask;
    pendingCodeTask = null;
    taskEl.dispatchEvent(new Event('input', { bubbles: true }));
  }
  const signature = () => JSON.stringify([taskEl.value.trim(), iterationsEl.value, tddEl.checked, modeEl.value, ponytailEl.value, lifecycleEl.checked, selectedGates()]);
  let completedSignature = null;
  // P33-AUTO-AGENT: one idempotency key per run intent (the form
  // signature), kept while the outcome is unknown (network
  // failure, status 0, dropped stream) and rotated after a
  // definitive answer or a stop, so a deliberate re-run still runs.
  let runIntent = null;
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl, Boolean(taskEl.value.trim()) && signature() !== completedSignature);
  taskEl.addEventListener('input', syncDraft);
  iterationsEl.addEventListener('change', syncDraft);
  tddEl.addEventListener('change', syncDraft);
  modeEl.addEventListener('change', syncDraft);
  ponytailEl.addEventListener('change', syncDraft);
  modeEl.addEventListener('change', syncGates);
  lifecycleEl.addEventListener('change', syncDraft);
  lifecycleEl.addEventListener('change', syncGates);
  gatesEl.addEventListener('change', syncDraft);
  syncGates();
  // P3-11 pre-run estimate: the scored provider choice + its audit
  // log (POST /runs/estimate — the real routing scores, never a
  // silent default), shown before the run starts.
  estimateBtn.addEventListener('click', async () => {
    estimateBtn.disabled = true;
    estimateOut.textContent = 'Estimating…';
    try {
      const res = await apiPost('/runs/estimate', { task: 'coding' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      if (data.refused || !data.model_id) {
        // G4: "No provider fits: No usable candidates were
        // supplied.." told a beginner nothing. Name the fix.
        estimateOut.textContent = /cost cap/i.test(data.reason || '')
          ? 'Every connected model would cost more than your per-run cap, so there is no estimate. Raise the cap in Settings, or connect a cheaper or local model.'
          : 'No model is connected yet, so there is no cost to estimate. Connect a model (or a free local one) in Settings, then try again.';
        return;
      }
      const cost = typeof data.estimated_cost_usd === 'number'
        ? `$${Number(data.estimated_cost_usd).toFixed(4)}` : 'cost unknown';
      const scores = Array.isArray(data.scores) ? data.scores : [];
      // RO-A: the raw model id (mock::smoke-test) and scoring
      // jargon reached the beginner; name the model as the picker
      // does and say the comparison in plain words.
      const modelName = (id) => getModels().find((m) => m.id === id)?.name
        || String(id || '').split('::').pop() || 'the connected model';
      const rows = scores.map((s) => `${modelName(s.model)}: ${typeof s.estimated_cost_usd === 'number' ? `$${Number(s.estimated_cost_usd).toFixed(4)}` : 'cost unknown'}`
        + `${typeof s.avg_duration_ms === 'number' ? `, about ${Math.round(s.avg_duration_ms)} ms a reply` : ', speed not measured yet'}`
        + `, ${plural(s.capability_matches ?? 0, 'needed ability', 'needed abilities')}, ${plural(s.runs ?? 0, 'past run')}`).join(' | ');
      estimateOut.textContent = `Model that would run: ${modelName(data.model_id)} · estimated cost per run: ${cost}.`
        + (rows ? ` Compared: ${rows}.` : '');
    } catch (err) {
      estimateOut.textContent = `Could not estimate: ${err?.message || err}`;
    } finally {
      estimateBtn.disabled = false;
    }
  });
  let abort = null;

  // P17-PLAN: inline plan annotation. A plan-mode run ends with a
  // structured plan step; the user edits / comments on / skips each
  // step here, then approves (the annotated plan becomes the build
  // run's task) or rejects (nothing is built). One primary action;
  // every control is a native, labelled input for keyboard use.
  const renderPlanCard = (planStep) => {
    const steps = Array.isArray(planStep.tool_args?.steps) ? planStep.tool_args.steps : [];
    const runId = planStep.tool_args?.run_id || '';
    if (!steps.length || !runId) return;
    const card = document.createElement('section');
    card.className = 'ca-plan-card';
    card.setAttribute('aria-label', 'Review the plan');
    const heading = document.createElement('h4');
    heading.textContent = 'Review the plan';
    const hint = document.createElement('p');
    hint.className = 'settings-hint';
    hint.textContent = 'Edit any step, add a note for the agent, or skip a step. Approving builds exactly this version — skipped steps are not done.';
    const list = document.createElement('ol');
    list.className = 'ca-plan-steps';
    const rows = steps.map((step, i) => {
      const li = document.createElement('li');
      li.className = 'ca-plan-step';
      const textLabel = document.createElement('label');
      textLabel.textContent = `Step ${i + 1}`;
      const text = document.createElement('textarea');
      text.rows = 2;
      text.value = step.text || '';
      text.setAttribute('aria-label', `Step ${i + 1} text`);
      textLabel.append(text);
      const comment = document.createElement('input');
      comment.type = 'text';
      comment.placeholder = 'Note for the agent (optional)';
      comment.setAttribute('aria-label', `Comment on step ${i + 1}`);
      const skipLabel = document.createElement('label');
      skipLabel.className = 'ca-plan-skip';
      const skip = document.createElement('input');
      skip.type = 'checkbox';
      skipLabel.append(skip, document.createTextNode(' Skip this step'));
      li.append(textLabel, comment, skipLabel);
      list.append(li);
      return { step, text, comment, skip };
    });
    const status = document.createElement('p');
    status.className = 'settings-hint';
    status.setAttribute('role', 'status');
    const actions = document.createElement('div');
    actions.className = 'ca-plan-actions';
    const approveBtn = document.createElement('button');
    approveBtn.type = 'button';
    approveBtn.className = 'btn-primary';
    approveBtn.textContent = 'Approve and build';
    const rejectBtn = document.createElement('button');
    rejectBtn.type = 'button';
    rejectBtn.className = 'btn-secondary';
    rejectBtn.textContent = 'Reject plan';
    actions.append(approveBtn, rejectBtn);
    const isChanged = () => rows.some(({ step, text, comment, skip }) => skip.checked
      || text.value.trim() !== (step.text || '') || comment.value.trim());
    const syncLabel = () => {
      approveBtn.textContent = isChanged()
        ? 'Approve with changes and build' : 'Approve and build';
      // P18-UI11: approving with every step skipped (or a step
      // emptied) only earned a server error. Say why up front.
      const allSkipped = rows.every(({ skip }) => skip.checked);
      const emptyStep = rows.some(({ text, skip }) => !skip.checked && !text.value.trim());
      approveBtn.disabled = allSkipped || emptyStep;
      status.textContent = allSkipped
        ? 'Every step is skipped — unskip at least one, or reject the plan.'
        : emptyStep ? 'A step is empty — write it or skip it.' : '';
    };
    card.addEventListener('input', syncLabel);
    card.addEventListener('change', syncLabel);
    const decide = async (decision) => {
      approveBtn.disabled = true;
      rejectBtn.disabled = true;
      status.textContent = decision === 'approve' ? 'Approving…' : 'Rejecting…';
      try {
        const annotations = rows
          .filter(({ step, text, comment, skip }) => skip.checked
            || text.value.trim() !== (step.text || '') || comment.value.trim())
          .map(({ step, text, comment, skip }) => ({
            step_id: step.id, text: text.value, comment: comment.value,
            skipped: skip.checked,
          }));
        const res = await apiPost('/code-agent/plan/decide', {
          run_id: runId, decision, annotations,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        if (data.status === 'rejected') {
          status.textContent = 'Plan rejected. Nothing was built.';
          card.querySelectorAll('textarea, input').forEach((el) => { el.disabled = true; });
          return;
        }
        // The annotated plan IS the build task; permission returns to
        // Ask so edits/commands still need approval during the build.
        taskEl.value = data.execution_task || '';
        const permissionEl = bodyEl.querySelector('#caPermission');
        if (permissionEl) permissionEl.value = 'ask';
        status.textContent = 'Approved — building the plan you reviewed.';
        syncDraft();
        runBtn.click();
      } catch (err) {
        status.textContent = `Could not decide: ${err?.message || err} You can fix it and try again.`;
        approveBtn.disabled = false;
        rejectBtn.disabled = false;
      }
    };
    approveBtn.addEventListener('click', () => decide('approve'));
    rejectBtn.addEventListener('click', () => decide('reject'));
    card.append(heading, hint, list, actions, status);
    logEl.append(card);
    heading.setAttribute('tabindex', '-1');
    heading.focus();
  };

  runBtn.addEventListener('click', async () => {
    if (abort) return;
    const task = taskEl.value.trim();
    if (!task) { showToast({ type: 'info', message: 'Describe the task first.' }); markInvalid(taskEl); return; }
    const submittedSignature = signature();
    const maxIterations = parseInt(iterationsEl.value, 10) || 12;
    const tddMode = tddEl.checked;
    // Phase 3 P3-4: lifecycle is build-only; the backend 422s a
    // lifecycle review/audit run, so the checkbox is ignored there.
    const runMode = modeEl.value || 'build';
    const lifecycleMode = lifecycleEl.checked && runMode === 'build';
    // Phase 3 P3-56: ponytail ladder mode rides with build runs only;
    // the backend 422s a lifecycle run that carries one.
    const ponytailMode = ponytailEl.value || 'off';
    if (!runIntent || runIntent.scope !== submittedSignature) {
      runIntent = { scope: submittedSignature, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    runBtn.classList.add('hidden');
    stopBtn.classList.remove('hidden');
    clearLog(logEl);
    terminal.clear();
    abort = new AbortController();
    const controller = abort;
    const jobId = jobsMod.startJob({
      kind: 'code-agent',
      title: task.slice(0, 60),
      workspaceId: bodyEl.closest('.tool-tab-body')?.id,
      abort: () => controller.abort(),
    });
    // SG-0233: a concise phase line, updated per SSE step, so the run
    // is visible without reading the whole log; the Activity Tray job
    // carries the same phase as its progress/detail.
    let stepCount = 0;
    const setPhase = (text, { progress = null } = {}) => {
      phaseEl.textContent = text;
      jobsMod.updateJob(jobId, { progress: progress ?? stepCount / maxIterations, detail: text });
    };
    setPhase('Starting…');

    try {
      // Phase 8 C: pass requireApproval setting to the agent run.
      const { getSetting } = await import('../../shared/settings_store.js');
      const requireApproval = getSetting('requireApproval') || [];
      const res = await apiFetch('/code-agent/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task, max_iterations: maxIterations, tdd_mode: tddMode, mode: runMode, lifecycle: lifecycleMode, ponytail_mode: ponytailMode, require_approval: requireApproval, approval_gates: lifecycleMode ? selectedGates() : undefined, permission_mode: bodyEl.querySelector('#caPermission')?.value || 'ask', scope: bodyEl.querySelector('#caScope')?.value.trim() || '', isolate: Boolean(bodyEl.querySelector('#caIsolate')?.checked), idempotency_key: runIntent.key }),
        signal: controller.signal,
      });
      if (!res.ok && res.status !== 200) throw new Error(plainApiMessage(res.status));
      let completed = false;
      let ended = false;
      let lastError = '';
      let planStep = null;
      for await (const { event, data } of parseSSE(res.body)) {
        if (event === 'error') throw new Error(data);
        if (!data) continue;
        const step = JSON.parse(data);
        if (step.kind === 'end') {
          ended = true;
          break;
        }
        if (step.kind === 'done') completed = true;
        // P18-PLAN: a lifecycle plan is decided at its build-stage
        // gate (Runs board), not by this post-run card.
        if (step.kind === 'plan'
            && step.tool_args?.surface !== 'lifecycle') planStep = step;
        if (step.kind === 'error') lastError = step.content || '';
        stepCount += 1;
        if (step.kind === 'tool_call') {
          setPhase(`Step ${stepCount}/${maxIterations} · Running ${step.tool || 'tool'}…`);
        } else if (step.kind === 'test_gate') {
          // Phase 4 P4-E3: the wired test gate — the verdict is text
          // in the log; the phase line says which attempt it was.
          const verdict = String(step.tool_args?.status || '');
          setPhase(verdict === 'passed' ? 'Tests passed'
            : verdict === 'failed' ? `Tests failed (attempt ${Number(step.tool_args?.attempt) || 1}) — fixing…`
            : verdict === 'untested' ? 'No test command declared — untested'
            : 'Running tests…');
        } else if (step.kind === 'review_gate') {
          setPhase(step.tool_args?.status === 'failed' ? 'Review gate failed' : 'Review gate passed');
        } else if (step.kind === 'stage') {
          setPhase(`Lifecycle · ${step.stage || 'stage'} ${step.stage_status || ''}`);
        } else if (step.kind === 'thought') {
          setPhase(`Step ${stepCount}/${maxIterations} · Thinking…`);
        } else if (step.kind === 'done') {
          setPhase('Done', { progress: 1 });
        } else if (step.kind === 'error') {
          setPhase(`Failed: ${String(step.content || '').slice(0, 120)}`);
        }
        // SG-0255: raw command output goes to the terminal viewer —
        // tool results as output lines, errors as error lines.
        if (step.kind === 'tool_result') terminal.appendText(step.content || '');
        if (step.kind === 'error') terminal.appendLine(step.content || '');
        appendStep(logEl, step, { signal: controller.signal });
        // SG-0088 (D-WS2-3): file edits surface their unified diff
        // as a Diff block in the log (the raw JSON stays in the step).
        if (step.kind === 'tool_result' && (step.tool === 'edit_file' || step.tool === 'write_file')) {
          appendCodeDiff(logEl, step);
        }
      }
      if (controller.signal.aborted) {
        runIntent = null;
        setPhase('Stopped');
        jobsMod.finishJob(jobId, 'stopped');
      } else if (!ended) {
        throw new Error('The code stream ended before completion.');
      } else if (!completed) {
        runIntent = null;
        const message = lastError || 'The code agent ended without a result.';
        if (!lastError) appendStep(logEl, { kind: 'error', content: message });
        setPhase(`Failed: ${message.slice(0, 120)}`);
        jobsMod.finishJob(jobId, 'failed', message);
      } else {
        runIntent = null;
        setPhase(planStep ? 'Plan ready for your review' : 'Done', { progress: 1 });
        jobsMod.finishJob(jobId, 'done');
        completedSignature = submittedSignature;
        syncDraft();
        if (planStep) renderPlanCard(planStep);
      }
    } catch (err) {
      if (controller.signal.aborted) {
        runIntent = null;
        setPhase('Stopped');
        jobsMod.finishJob(jobId, 'stopped');
      } else {
        if (err?.status && err.status !== 0) runIntent = null;
        controller.abort();
        appendStep(logEl, { kind: 'error', content: String(err?.message || err) });
        terminal.appendLine(String(err?.message || err));
        setPhase(`Failed: ${String(err?.message || err).slice(0, 120)}`);
        jobsMod.finishJob(jobId, 'failed', String(err?.message || err));
      }
    } finally {
      runBtn.classList.remove('hidden');
      stopBtn.classList.add('hidden');
      abort = null;
    }
  });

  stopBtn.addEventListener('click', () => { abort?.abort(); });

  // Phase 3 P3-56: debt ledger — read-only harvest of `shortcut:`
  // comments, ranked rot-first, each with a resolve action that
  // prefills the task box with the fix task (nothing runs until Run).
  const debtBtn = bodyEl.querySelector('#caDebtLoad');
  const debtStatus = bodyEl.querySelector('#caDebtStatus');
  const debtList = bodyEl.querySelector('#caDebtList');
  debtBtn.addEventListener('click', async () => {
    debtBtn.disabled = true;
    debtStatus.textContent = 'Loading shortcut notes…';
    // P45-UI38: shown rows stay until the reload succeeds.
    try {
      const data = await (await apiFetch('/code-agent/debt')).json();
      if (!Array.isArray(data.items)) throw new Error('The shortcut notes came back unreadable.');
      const items = data.items.filter((item) => item && typeof item === 'object');
      debtList.replaceChildren();
      debtStatus.textContent = items.length
        ? `${plural(Number(data.count) || items.length, 'shortcut note')}, ${Number(data.rot_count) || 0} with no plan to improve them.`
        : 'No shortcut notes found in your workspace.';
      for (const item of items) {
        const row = document.createElement('div');
        row.className = 'ca-debt-row';
        const label = document.createElement('span');
        label.textContent = `${String(item.file || '(unknown file)')}:${Number(item.line) || '?'} — limit of this shortcut: ${String(item.ceiling || '(not recorded)')}; improve when: ${String(item.trigger || '(no plan recorded)')}${item.rot ? ' — no plan to improve it yet' : ''}`;
        const resolve = document.createElement('button');
        resolve.type = 'button';
        resolve.className = 'btn-secondary btn-sm';
        resolve.textContent = 'Resolve';
        resolve.addEventListener('click', async () => {
          // P45-UI38: Resolve overwrote a typed task silently.
          const next = String(item.resolve_task || '');
          if (taskEl.value.trim() && taskEl.value !== next && !await showConfirmDialog({
            title: 'Discard the task you typed?',
            message: 'Resolve will replace the task box with the fix task for this shortcut.',
            confirmLabel: 'Discard and replace',
          })) return;
          taskEl.value = next;
          taskEl.focus();
          syncDraft();
        });
        row.append(label, resolve);
        debtList.append(row);
      }
    } catch (err) {
      debtStatus.textContent = debtList.children.length
        ? `Could not load the shortcut notes: ${err?.message || err} — the rows below are from before and may be out of date.`
        : `Could not load the shortcut notes: ${err?.message || err}`;
    } finally {
      debtBtn.disabled = false;
    }
  });


  // P8-CODE-1 workspace explorer + git helpers. Everything is a plain
  // list/preview; commit and PR creation need an explicit confirm and
  // state what they do (PR creation pushes the current branch).
  const wsStatus = bodyEl.querySelector('#caWsStatus');
  const wsTree = bodyEl.querySelector('#caWsTree');
  const wsPreview = bodyEl.querySelector('#caWsPreview');
  const wsDiff = bodyEl.querySelector('#caWsDiff');
  const gitOut = bodyEl.querySelector('#caGitOut');
  const scopeValue = () => bodyEl.querySelector('#caScope')?.value.trim() || '';
  async function wsJson(url, options) {
    const res = await apiFetch(url, options);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
    return data;
  }
  void (async () => {
    try {
      const data = await wsJson('/code-agent/workspace/scopes');
      const list = bodyEl.querySelector('#caScopeList');
      for (const scope of data.scopes || []) {
        const option = document.createElement('option');
        option.value = scope.path;
        option.label = scope.source;
        list.append(option);
      }
    } catch { /* scope stays a free-text folder */ }
  })();
  bodyEl.querySelector('#caWsLoad')?.addEventListener('click', async () => {
    wsStatus.textContent = 'Loading workspace…';
    // P45-UI38: shown tree stays until the reload succeeds.
    try {
      const scope = scopeValue();
      const data = await wsJson(`/code-agent/workspace/tree${scope ? `?scope=${encodeURIComponent(scope)}` : ''}`);
      if (!Array.isArray(data.entries)) throw new Error('The workspace list came back unreadable.');
      data.entries = data.entries.filter((e) => e && typeof e === 'object')
        .map((e) => ({ ...e, name: String(e.name || '(unnamed)'), path: String(e.path || ''),
          depth: Number(e.depth) || 0 }));
      wsTree.replaceChildren();
      wsStatus.textContent = `${data.entries.length} entries${data.truncated ? ' (only the first part is shown)' : ''}${data.is_git ? '' : ' — not a git repository'}.`;
      const list = document.createElement('ul');
      list.className = 'ca-file-tree';
      for (const entry of data.entries) {
        const item = document.createElement('li');
        item.style.marginLeft = `${entry.depth * 14}px`;
        if (entry.type === 'directory') {
          item.textContent = `${entry.name}/`;
        } else {
          const button = document.createElement('button');
          button.type = 'button';
          button.className = 'btn-secondary btn-sm';
          button.textContent = entry.name + (entry.git ? ` (${entry.git})` : '') + (entry.secret ? ' (secret — no preview)' : '');
          button.disabled = entry.secret;
          button.addEventListener('click', async () => {
            wsPreview.classList.remove('hidden');
            wsDiff.classList.remove('hidden');
            wsPreview.textContent = 'Loading preview…';
            wsDiff.textContent = '';
            try {
              const preview = await wsJson(`/code-agent/workspace/preview?path=${encodeURIComponent(entry.path)}`);
              wsPreview.dataset.path = entry.path;
              wsPreview.textContent = preview.binary ? 'Binary file — no text preview.' : (preview.content || '(empty file)');
              // P12-CAPABILITY: the hint above promises clicking a
              // workspace file opens it in the editor — it only
              // previewed. Offer the real open, with the same
              // unsaved-changes and truncated-file guards.
              const editBtn = bodyEl.querySelector('#caWsEdit');
              editBtn.classList.toggle('hidden', Boolean(preview.binary));
              editBtn.onclick = async () => {
                if (caHumanDirty() && !await showConfirmDialog({
                  title: 'Discard unsaved changes?',
                  message: 'Your unsaved code will be replaced by this file.',
                  confirmLabel: 'Discard and open',
                })) return;
                humanPath.value = entry.path;
                humanCode.value = preview.content || '';
                caHumanSaved = humanCode.value;
                caHumanOpened = { path: entry.path, sha256: preview.sha256 || null };
                caHumanTruncatedPath = preview.truncated ? entry.path : '';
                humanStatus.textContent = preview.truncated
                  ? `Opened ${entry.path} — first part only (file is large). Saving is blocked so the rest is not lost.`
                  : `Opened ${entry.path}.`;
                humanCode.focus();
              };
              const diff = await wsJson(`/code-agent/git/diff?path=${encodeURIComponent(entry.path)}`);
              wsDiff.textContent = diff.empty ? 'No git diff for this file.' : diff.diff;
            } catch (err) {
              wsPreview.textContent = `Could not load: ${err?.message || err}`;
            }
          });
          item.append(button);
        }
        list.append(item);
      }
      wsTree.append(list);
    } catch (err) {
      wsStatus.textContent = wsTree.children.length
        ? `Could not load workspace: ${err?.message || err} — the tree below is from before and may be out of date.`
        : `Could not load workspace: ${err?.message || err}`;
    }
  });

  // P8-MISC-1 LSP-lite + ghost-text + next-edit (suggestions only).
  const lspStatus = bodyEl.querySelector('#caLspStatus');
  const lspOut = bodyEl.querySelector('#caLspOut');
  function showLsp(text) {
    lspOut.classList.remove('hidden');
    lspOut.textContent = text;
  }
  // P45-UI38: Definition/References/Ghost/Next-edit each guarded
  // nothing; double-clicks and siblings could spend twice.
  const lspBtns = ['#caLspDefinition', '#caLspReferences', '#caGhost', '#caNextEdit']
    .map((sel) => bodyEl.querySelector(sel));
  let lspBusy = false;
  const setLspBusy = (busy) => {
    lspBusy = busy;
    lspBtns.forEach((b) => { if (b) b.disabled = busy; });
  };
  async function lspCall(method) {
    if (lspBusy) return;
    const symbol = bodyEl.querySelector('#caLspSymbol')?.value.trim() || '';
    if (!symbol) { lspStatus.textContent = 'Type a symbol name first.'; return; }
    setLspBusy(true);
    lspStatus.textContent = 'Looking…';
    try {
      const data = await wsJson('/code-agent/lsp', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ method, symbol, path: wsPreview.dataset.path || '' }),
      });
      const rows = (Array.isArray(data.definitions) ? data.definitions
        : Array.isArray(data.references) ? data.references : [])
        .filter((r) => r && r.range && r.range.start);
      lspStatus.textContent = data.note || `${plural(rows.length, 'result')}.`;
      showLsp(rows.length ? rows.map((r) => (
        `${r.path}:${(r.range.start.line + 1)} ${r.signature || r.preview || ''}`)).join('\n')
        : 'Nothing found in this workspace.');
    } catch (err) {
      lspStatus.textContent = `Could not look up: ${err?.message || err}`;
    } finally { setLspBusy(false); }
  }
  bodyEl.querySelector('#caLspDefinition')?.addEventListener('click', () => lspCall('definition'));
  bodyEl.querySelector('#caLspReferences')?.addEventListener('click', () => lspCall('references'));
  bodyEl.querySelector('#caGhost')?.addEventListener('click', async () => {
    if (lspBusy) return;
    const content = wsPreview.textContent || '';
    if (!wsPreview.dataset.path || !content) {
      lspStatus.textContent = 'Preview a file first.';
      return;
    }
    setLspBusy(true);
    lspStatus.textContent = 'Asking your model…';
    try {
      const data = await wsJson('/code-agent/ghost-text', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: wsPreview.dataset.path,
          prefix: content.slice(-8000), suffix: '' }),
      });
      lspStatus.textContent = data.note || '';
      showLsp(data.insertion || '(no suggestion)');
    } catch (err) {
      lspStatus.textContent = `Ghost-text unavailable: ${err?.message || err}`;
    } finally { setLspBusy(false); }
  });
  bodyEl.querySelector('#caNextEdit')?.addEventListener('click', async () => {
    if (lspBusy) return;
    const content = wsPreview.textContent || '';
    if (!wsPreview.dataset.path || !content) {
      lspStatus.textContent = 'Preview a file first.';
      return;
    }
    setLspBusy(true);
    lspStatus.textContent = 'Asking your model…';
    try {
      const data = await wsJson('/code-agent/next-edit', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: wsPreview.dataset.path, content }),
      });
      if (data.suggestion) {
        lspStatus.textContent = `Suggested next edit at line ${data.suggestion.line}: ${data.suggestion.reason}`;
        showLsp(`- ${data.suggestion.old}\n+ ${data.suggestion.new}`);
      } else {
        lspStatus.textContent = data.abstain_reason || 'No suggestion.';
        showLsp('(abstained — nothing suggested)');
      }
    } catch (err) {
      lspStatus.textContent = `Next edit unavailable: ${err?.message || err}`;
    } finally { setLspBusy(false); }
  });
  function showGitText(text) {
    const pre = document.createElement('pre');
    pre.className = 'ca-file-preview';
    pre.tabIndex = 0;
    pre.textContent = text;
    gitOut.replaceChildren(pre);
    return pre;
  }
  bodyEl.querySelector('#caGitStatus')?.addEventListener('click', async () => {
    try {
      const scope = scopeValue();
      const data = await wsJson(`/code-agent/git/status${scope ? `?scope=${encodeURIComponent(scope)}` : ''}`);
      const lines = [`Branch ${data.branch || '(detached)'}${data.upstream ? ` → ${data.upstream}` : ''} · ahead ${data.ahead}, behind ${data.behind}`];
      if (data.clean) lines.push('Working tree clean.');
      else for (const f of data.files) lines.push(`${f.state}: ${f.path}`);
      showGitText(lines.join('\n'));
    } catch (err) { showGitText(`Git status failed: ${err?.message || err}`); }
  });
  bodyEl.querySelector('#caCommitDraft')?.addEventListener('click', async () => {
    try {
      const scope = scopeValue();
      const draft = await wsJson(`/code-agent/git/commit-draft${scope ? `?scope=${encodeURIComponent(scope)}` : ''}`);
      if (draft.empty || !Array.isArray(draft.files)) { showGitText(draft.detail || 'Nothing to commit.'); return; }
      showGitText(draft.message);
      const commitBtn = document.createElement('button');
      commitBtn.type = 'button';
      commitBtn.className = 'btn-secondary btn-sm';
      commitBtn.textContent = `Commit ${plural(draft.files.length, 'file')}`;
      commitBtn.addEventListener('click', async () => {
        if (commitBtn.disabled) return;
        if (!await showConfirmDialog({ title: 'Commit files?', message: `Commit exactly ${plural(draft.files.length, 'file')} on ${draft.branch}? Nothing else is staged.`, confirmLabel: 'Commit', danger: false })) return;
        commitBtn.disabled = true;
        try {
          const done = await wsJson('/code-agent/git/commit', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message: draft.message, paths: draft.files, confirm: true }) });
          showGitText(`Committed ${done.sha}: ${done.paths.join(', ')}`);
        } catch (err) { showGitText(`Commit failed: ${err?.message || err}`); commitBtn.disabled = false; gitOut.append(commitBtn); }
      });
      gitOut.append(commitBtn);
    } catch (err) { showGitText(`Commit draft failed: ${err?.message || err}`); }
  });
  bodyEl.querySelector('#caPrDraft')?.addEventListener('click', async () => {
    try {
      const draft = await wsJson('/code-agent/git/pr-draft');
      if (draft.empty) { showGitText(draft.detail); return; }
      showGitText(`${draft.title}\n\n${draft.body}`);
      const prBtn = document.createElement('button');
      prBtn.type = 'button';
      prBtn.className = 'btn-secondary btn-sm';
      prBtn.textContent = 'Create pull request';
      prBtn.addEventListener('click', async () => {
        if (prBtn.disabled) return;
        if (!await showConfirmDialog({ title: 'Create pull request?', message: `This pushes branch ${draft.branch} to origin and opens a PR into ${draft.base}.`, confirmLabel: 'Create PR', danger: false })) return;
        prBtn.disabled = true;
        try {
          const done = await wsJson('/code-agent/git/pr', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: draft.title, body: draft.body, base: draft.base, confirm: true }) });
          showGitText(`Pull request created: ${done.url}`);
        } catch (err) { showGitText(`PR creation failed: ${err?.message || err}`); prBtn.disabled = false; gitOut.append(prBtn); }
      });
      gitOut.append(prBtn);
    } catch (err) { showGitText(`PR draft failed: ${err?.message || err}`); }
  });

  wireCodeLookup(bodyEl.querySelector('.ca-explore'));
  // FIX2-SCREENS: fine pointer only (phone keyboard would cover the tab).
  setTimeout(() => { if (matchMedia('(pointer:fine)').matches) taskEl.focus(); }, 0);
}

// SG-0088 (D-WS2-3): render a file-edit tool result's unified diff
// as a Diff details block in the run log. The step content is the
// truncated JSON result; a missing or unparsable diff is not an error
// (the log already shows the raw result).
function appendCodeDiff(logEl, step) {
  let result;
  try {
    result = JSON.parse(step.content || '');
  } catch {
    return;
  }
  if (!result || typeof result.diff !== 'string' || !result.diff) return;
  const details = document.createElement('details');
  details.className = 'ca-diff';
  const summary = document.createElement('summary');
  // FIX46-K (agent-edit review pattern): plain words first — what
  // changed and how much — the raw diff stays one click deeper.
  const lines = result.diff.split('\n');
  const added = lines.filter((l) => l.startsWith('+') && !l.startsWith('+++')).length;
  const removed = lines.filter((l) => l.startsWith('-') && !l.startsWith('---')).length;
  summary.textContent = `Changed file: ${result.path || step.tool} · `
    + `${added} line${added === 1 ? '' : 's'} added, `
    + `${removed} removed — open to review`;
  const pre = document.createElement('pre');
  pre.setAttribute('aria-label', `Changes to ${result.path || step.tool}`);
  for (const line of lines) {
    const span = document.createElement('span');
    span.className = line.startsWith('+') && !line.startsWith('+++')
      ? 'ca-diff-add'
      : line.startsWith('-') && !line.startsWith('---')
        ? 'ca-diff-del'
        : line.startsWith('@@') ? 'ca-diff-hunk' : 'ca-diff-ctx';
    span.textContent = `${line}\n`;
    pre.append(span);
  }
  details.append(summary, pre);
  logEl.append(details);
}

function wireCodeLookup(explorer) {
  const form = explorer.querySelector('form');
  const kind = explorer.querySelector('#caMapQuery');
  const target = explorer.querySelector('#caMapTarget');
  const ask = explorer.querySelector('#caMapGo');
  const status = explorer.querySelector('#caMapStatus');
  const result = explorer.querySelector('#caMapOut');
  const read = () => ({ query: kind.value, target: target.value.trim() });
  let pending = false;
  let shown = null;

  const matches = (query) => query?.target === target.value.trim() && query.query === kind.value;
  function syncLookup() {
    ask.disabled = pending || !target.value.trim();
    ask.title = pending ? 'Looking up code…' : ask.disabled ? 'Type a symbol name or path first' : '';
    explorer.toggleAttribute('data-workspace-pending-action', pending);
    setWorkspaceDraftStatus(explorer, Boolean(target.value.trim()) && !matches(shown));
  }
  function explainSelection() {
    if (!pending) status.textContent = shown && !matches(shown) ? 'Showing the previous lookup.' : '';
    syncLookup();
  }
  kind.addEventListener('change', explainSelection);
  target.addEventListener('input', explainSelection);
  syncLookup();

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (ask.disabled) return;
    const query = read();
    pending = true;
    status.textContent = 'Looking up code…';
    syncLookup();
    try {
      const data = await (await apiPost('/code-agent/code-map', query)).json();
      if (!explorer.isConnected || !matches(query)) return;
      if (data.error) {
        status.textContent = String(data.error);
        return;
      }
      shown = query;
      result.textContent = JSON.stringify(data, null, 2).slice(0, 4000);
      result.classList.remove('hidden');
      status.textContent = 'Code lookup complete.';
    } catch {
      if (explorer.isConnected) status.textContent = 'Code lookup failed. Try again.';
    } finally {
      pending = false;
      if (explorer.isConnected) {
        if (!matches(query)) status.textContent = 'The lookup changed. Ask again to see the current result.';
        syncLookup();
      }
    }
  });
}

// ---------------------------------------------------------------------------
// Merged Code page (Phase 8 B7 + D1).
//
// Sub-views: Code Agent | Spec Wizard.
// The spec wizard (POST /spec/build, POST /spec/to-task) had no frontend;
// it now lives here instead of a new tab.
// ---------------------------------------------------------------------------

const CODE_SUBVIEWS = [
  { id: 'agent', label: 'Code Agent',  icon: 'fa-code' },
  { id: 'spec',  label: 'Spec Wizard', icon: 'fa-list-check' },
];

/** Merged Code page — the rail 'Code' entry renders this. */
export async function renderCodePage(bodyEl) {
  bodyEl.innerHTML = `
    <div class="code-page">
      <div class="library-tabs" role="tablist" aria-label="Code sections">
        ${CODE_SUBVIEWS.map((t, i) => `
          <button class="library-tab${i === 0 ? ' active' : ''}" role="tab"
            data-codesub="${t.id}" aria-selected="${i === 0}">
            <i class="fa-solid ${t.icon}" aria-hidden="true"></i> ${t.label}
          </button>`).join('')}
      </div>
      <div class="code-subbody" id="codeSubBody"></div>
    </div>`;
  const subBody = bodyEl.querySelector('#codeSubBody');
  const loads = new Map();
  const show = (id) => {
    tabs.select(id);
    if (!loads.has(id)) {
      const panel = tabs.panel(id);
      loads.set(id, id === 'agent' ? renderCodeAgentView(panel) : Promise.resolve(renderSpecWizard(panel)));
    }
    return loads.get(id);
  };
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), subBody, 'codesub', show);
  await show('agent');
}

/** D1: spec wizard — build a spec doc, optionally convert to a Code Agent task. */
function renderSpecWizard(container) {
  container.innerHTML = `
    <div class="spec-wizard">
      <p class="settings-hint">Describe the feature and enter each goal, constraint, plan step and task on its own line. The wizard builds a spec document — and can turn it into Code Agent tasks.</p>
      <div class="spec-form">
        <label>Title<input class="provider-key-input" data-spec="title" placeholder="Feature title"></label>
        <label>Problem<textarea class="provider-key-input" data-spec="problem" rows="3" placeholder="What problem does this solve?"></textarea></label>
        <label>Goals<textarea class="provider-key-input" data-spec="goals" rows="3" placeholder="Goals, one per line"></textarea></label>
        <label>Constraints<textarea class="provider-key-input" data-spec="constraints" rows="2" placeholder="Constraints, one per line"></textarea></label>
        <label>Plan<textarea class="provider-key-input" data-spec="plan" rows="3" placeholder="Plan steps, one per line"></textarea></label>
        <label>Tasks<textarea class="provider-key-input" data-spec="tasks" rows="3" placeholder="Tasks, one per line"></textarea></label>
      </div>
      <div class="spec-actions">
        <button class="btn-primary btn-sm" type="button" data-spec-build>Build spec</button>
        <button class="btn-secondary btn-sm" type="button" data-spec-task>Prepare Code Agent tasks</button>
      </div>
      <p class="settings-hint" data-spec-status role="status"></p>
      <div class="spec-output" data-spec-output></div>
    </div>`;

  const fields = [...container.querySelectorAll('[data-spec]')];
  const lists = new Set(['goals', 'constraints', 'plan', 'tasks']);
  const readSpec = () => Object.fromEntries(fields.map((field) => {
    const name = field.dataset.spec;
    const value = field.value.trim();
    return [name, lists.has(name) ? value.split('\n').map((line) => line.trim()).filter(Boolean) : value];
  }));
  const build = container.querySelector('[data-spec-build]');
  const prepare = container.querySelector('[data-spec-task]');
  const out = container.querySelector('[data-spec-output]');
  const status = container.querySelector('[data-spec-status]');
  let pending = false;
  let shown = null;
  let openTask = null;
  function syncSpec() {
    const current = readSpec();
    build.disabled = prepare.disabled = pending || !current.title;
    if (openTask) openTask.disabled = pending || shown !== JSON.stringify(current);
    container.toggleAttribute('data-workspace-pending-action', pending);
    setWorkspaceDraftStatus(container, fields.some((field) => Boolean(field.value.trim())));
  }
  container.addEventListener('input', (event) => {
    if (!event.target.matches('[data-spec]')) return;
    if (!pending) {
      status.textContent = shown && shown !== JSON.stringify(readSpec()) ? 'Showing the previous build.' : '';
    }
    syncSpec();
  });
  syncSpec();

  async function submitSpec(prepareTask) {
    const body = readSpec();
    if (pending || !body.title) return;
    const signature = JSON.stringify(body);
    pending = true;
    status.textContent = prepareTask ? 'Preparing Code Agent tasks…' : 'Building spec…';
    syncSpec();
    try {
      const data = await (await apiPost(prepareTask ? '/spec/to-task' : '/spec/build', body)).json();
      if (!container.isConnected || signature !== JSON.stringify(readSpec())) return;
      const content = prepareTask ? data.task : data.spec;
      if (typeof content !== 'string' || !content.trim()) throw new Error('The result was empty.');
      renderSpecResult(content, prepareTask, data.task_briefs, body.tasks);
      shown = signature;
      status.textContent = prepareTask ? 'Code Agent tasks ready for review.' : 'Spec ready for review.';
    } catch {
      if (container.isConnected) status.textContent = 'Build failed. Try again.';
    } finally {
      pending = false;
      if (container.isConnected) {
        if (signature !== JSON.stringify(readSpec())) status.textContent = 'The draft changed. Build again to use the current inputs.';
        syncSpec();
      }
    }
  }

  function renderSpecResult(content, prepareTask, briefs, tasks) {
    const heading = document.createElement('h4');
    heading.textContent = prepareTask ? 'Code Agent task' : 'Spec';
    const preview = document.createElement('pre');
    preview.className = 'lib-skill-md';
    preview.setAttribute('role', 'region');
    preview.setAttribute('aria-label', heading.textContent);
    preview.tabIndex = 0;
    preview.textContent = content;
    out.replaceChildren(heading, preview);
    openTask = null;
    if (!prepareTask) return;

    if (Array.isArray(briefs) && briefs.length > 1 && briefs.every((brief) => typeof brief === 'string' && brief.trim())) {
      const label = document.createElement('label');
      label.className = 'spec-task-choice';
      label.textContent = 'Task to review ';
      const choices = document.createElement('select');
      choices.className = 'provider-key-input';
      briefs.forEach((_, index) => choices.add(new Option(tasks[index] || `Task ${index + 1}`, String(index))));
      preview.textContent = briefs[0];
      choices.addEventListener('change', () => { preview.textContent = briefs[Number(choices.value)]; });
      label.append(choices);
      preview.before(label);
    }
    openTask = document.createElement('button');
    openTask.type = 'button';
    openTask.className = 'btn-primary btn-sm';
    openTask.dataset.specRun = '';
    openTask.textContent = 'Open in Code Agent';
    openTask.addEventListener('click', async () => {
      if (pending || shown !== JSON.stringify(readSpec())) return;
      const page = container.closest('.code-page');
      const taskEl = page?.querySelector('#caTask');
      if (!taskEl) return;
      const task = preview.textContent;
      if (taskEl.value.trim() && taskEl.value !== task) {
        const approvedReplace = await showConfirmDialog({
          title: 'Replace the coding task draft?',
          message: 'Replace the current coding task draft with this spec task?',
          confirmLabel: 'Replace',
          danger: false,
        });
        if (!approvedReplace) return;
      }
      page.querySelector('[data-codesub="agent"]').click();
      taskEl.value = task;
      taskEl.dispatchEvent(new Event('input', { bubbles: true }));
      taskEl.focus();
    });
    out.append(openTask);
  }

  build.addEventListener('click', () => submitSpec(false));
  prepare.addEventListener('click', () => submitSpec(true));
}
