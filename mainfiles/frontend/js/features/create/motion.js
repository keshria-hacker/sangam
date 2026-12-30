/**
 * Motion explainer studio — Create > Motion (P3-41, #74 manimgx ADAPT).
 *
 * The agent (or the user) writes a Manim-style Python scene; the studio
 * renders it to MP4 through POST /media-jobs kind="motion" and shows the
 * storyboard frames for review — the manimgx `inspect` loop (render ->
 * storyboard -> revise -> re-render). A render that fails shows the
 * engine's error, never a fake video. "Send to chat" creates a chat
 * carrying the video link + storyboard steps (chat does not render video
 * attachments inline yet — the link is the Phase 1 return path).
 *
 * Existing styles/classes only, no new CSS. Values are set via
 * textContent / properties, never innerHTML with user data.
 */
import { apiFetch, apiGet, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { getModels, getSelectedModel } from '../../core/state.js';
import {
  retryFormDraft, saveExtraDraft, syncFormDraft, wireExtraDraft,
  wireFormDraft,
} from '../../shared/inline_editor_back.js';
import { setWorkspaceDraftStatus } from '../../shared/utils.js';
import { wireGuardedDownloadLinks } from '../../shared/downloads.js';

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


let templates = [];
let engines = null;
let pollTimer = null;
let history = [];

async function loadEngines() {
  if (engines) return engines;
  const data = await (await apiGet('/motion/engines')).json();
  engines = data || {};
  return engines;
}

async function loadTemplates() {
  if (templates.length) return templates;
  const data = await (await apiGet('/motion/templates')).json();
  templates = (data && data.templates) || [];
  return templates;
}

function stopPolling() {
  if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
}

function el(html) {
  const t = document.createElement('template');
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

// P37-UI30: the rows on screen are the truth. Removing or adding a
// step used to re-render from the stale array captured at mount, so
// step titles typed since then were lost (or the wrong row went).
function readStepsRaw(container) {
  return [...container.querySelectorAll('.motion-step-row')].map((row) => ({
    title: row.querySelector('[data-motion-step-title]').value,
    t: row.querySelector('[data-motion-step-t]').value,
  }));
}

function renderStepsEditor(container, steps, onSteps) {
  container.innerHTML = '';
  steps.forEach((step, i) => {
    const row = el(`<div class="motion-step-row">
      <input type="text" class="provider-key-input" data-motion-step-title
        placeholder="Step title" aria-label="Step ${i + 1} title">
      <input type="number" class="provider-key-input" data-motion-step-t
        min="0" step="0.5" placeholder="Seconds" aria-label="Step ${i + 1} time in seconds">
      <button class="btn-secondary btn-sm" type="button" data-motion-step-remove aria-label="Remove step ${i + 1}">Remove</button>
    </div>`);
    row.querySelector('[data-motion-step-title]').value = step.title || '';
    row.querySelector('[data-motion-step-t]').value = step.t ?? 0;
    row.querySelector('[data-motion-step-remove]').addEventListener('click', () => {
      const current = readStepsRaw(container);
      current.splice(i, 1);
      onSteps(current);
      renderStepsEditor(container, current, onSteps);
      const removes = container.querySelectorAll('[data-motion-step-remove]');
      (removes[Math.min(i, removes.length - 1)]
        || container.parentElement?.querySelector('[data-motion-add-step]'))?.focus();
    });
    container.appendChild(row);
  });
}

// Returns null (and marks the blamed field) instead of silently
// dropping a step that has a time but no title, or silently turning
// a bad time into 0. A wholly untouched empty row is skipped.
function readSteps(container) {
  const steps = [];
  for (const row of container.querySelectorAll('.motion-step-row')) {
    const titleField = row.querySelector('[data-motion-step-title]');
    const tField = row.querySelector('[data-motion-step-t]');
    const title = titleField.value.trim();
    const rawT = tField.value.trim();
    const t = parseFloat(rawT);
    if (!title) {
      if (rawT && rawT !== '0') {
        showToast({ type: 'error', title: 'Give this step a title, or clear its time.' });
        markInvalid(titleField);
        return null;
      }
      continue;
    }
    if (rawT && (!Number.isFinite(t) || t < 0)) {
      showToast({ type: 'error', title: 'Step time must be 0 seconds or more.' });
      markInvalid(tField);
      return null;
    }
    steps.push({ title, t: Number.isFinite(t) ? t : 0 });
  }
  // RAF-D: a render accepts at most 12 storyboard steps; the
  // refusal used to arrive only from the server at Render.
  if (steps.length > 12) {
    showToast({ type: 'error',
      title: 'A render can use at most 12 storyboard steps',
      message: `This scene has ${steps.length}. Remove ${steps.length - 12} step${steps.length - 12 === 1 ? '' : 's'}, then render. Nothing was sent.` });
    return null;
  }
  return steps;
}

function renderResult(container, result, sceneTitle = '', staleCheck = null) {
  container.innerHTML = '';
  const video = result.video;
  if (!video) {
    container.appendChild(el('<p class="settings-hint">Render finished, but no video came back. Check Create › Media for the job record.</p>'));
    return;
  }
  const title = el('<h4>Video</h4>');
  container.appendChild(title);
  const player = document.createElement('video');
  player.controls = true;
  player.preload = 'metadata';
  player.src = video.url;
  player.setAttribute('data-motion-video', '');
  player.className = 'media-result-video';
  container.appendChild(player);
  const meta = el('<p class="settings-hint"></p>');
  meta.textContent = `Engine: ${result.engine || 'unknown'} · ${video.duration_s ?? '?'}s · `
    + `${video.width || '?'}×${video.height || '?'} · ${video.codec || ''}`;
  container.appendChild(meta);
  // RAK-D: the rendered video could be played and sent to
  // chat but never downloaded from here — the player's own
  // right-click menu was the only way out, and it saves an
  // error reply as the file. Offer the same guarded download
  // media results have: an error/empty reply is plain words
  // and nothing is downloaded; the href stays for right-click.
  if (video.url) {
    const base = String(sceneTitle || '').trim()
      .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
      .replace(/^-+|-+$/g, '').toLowerCase() || 'motion-video';
    const link = document.createElement('a');
    link.className = 'media-download-link';
    link.href = video.url;
    link.download = `${base}.mp4`;
    link.textContent = 'Download video';
    link.setAttribute('aria-label',
      `Download video: ${sceneTitle || 'motion explainer'}`);
    container.appendChild(link);
    wireGuardedDownloadLinks(container, (message) => showToast(
      { type: 'error', title: 'Download failed', message }),
      // RAO-D: the stale note named Send, but Download said a
      // plain "Downloaded" for the earlier scene's video.
      (name) => showToast(
        { type: 'success', title: `Downloaded ${name}`,
          message: staleCheck?.()
            ? 'It holds the earlier scene — your newer changes '
              + 'are not in the file. Render again for the scene '
              + 'now on screen.'
            : undefined }));
  }
  container.appendChild(el('<h4>Storyboard — review each step</h4>'));
  const grid = el('<div data-motion-storyboard></div>');
  (result.storyboard || []).forEach((frame) => {
    const figure = el(`<figure>
      <img alt="" data-motion-frame-img>
      <figcaption></figcaption>
    </figure>`);
    figure.querySelector('[data-motion-frame-img]').src = frame.url;
    figure.querySelector('figcaption').textContent =
      `Step ${frame.step}: ${frame.title} — ${frame.timestamp_s}s`;
    grid.appendChild(figure);
  });
  container.appendChild(grid);
  if (result.log) {
    const details = el('<details class="advanced-section"><summary>Render log</summary><pre></pre></details>');
    details.querySelector('pre').textContent = result.log;
    container.appendChild(details);
  }
}

function renderHistory(container, onSelect) {
  const focusedJob = container.contains(document.activeElement)
    ? document.activeElement.dataset.motionHistoryItem : null;
  container.innerHTML = '';
  if (!history.length) {
    container.appendChild(el('<p class="settings-hint">No renders yet in this session.</p>'));
    return;
  }
  history.forEach((job) => {
    const row = el(`<div>
      <button class="btn-secondary btn-sm" type="button" data-motion-history-item></button>
      <span class="settings-hint"></span>
    </div>`);
    row.querySelector('[data-motion-history-item]').textContent =
      `${job.title || 'Untitled scene'} — ${job.status}`;
    row.querySelector('.settings-hint').textContent = ` ${job.id}`;
    const item = row.querySelector('[data-motion-history-item]');
    item.dataset.motionHistoryItem = job.id;
    item.addEventListener('click', () => onSelect(job));
    container.appendChild(row);
  });
  if (focusedJob) {
    container.querySelector(`[data-motion-history-item="${CSS.escape(focusedJob)}"]`)?.focus();
  }
}

export async function renderMotionSection(bodyEl) {
  bodyEl.innerHTML = `
    <div class="motion-section">
      <h3>Motion</h3>
      <div class="settings-hint">
        <strong>Motion explainers:</strong> write a Manim-style Python scene
        (one class inheriting from <code>Scene</code>; import only manim, math,
        random, numpy; use <code>Text</code>, not <code>Tex</code> — no LaTeX
        here), render it to video, and review the storyboard frames before
        you send it to chat. A failed render shows the real error.
      </div>
      <p class="settings-hint" data-motion-engines>Checking engines…</p>
      <button class="btn-secondary btn-sm" type="button" data-motion-load-retry hidden>Try checking again</button>
      <label class="motion-field">Template
        <select class="provider-key-input" data-motion-template aria-label="Starter template">
          <option value="">Blank scene…</option>
        </select>
      </label>
      <label class="motion-field">Title
        <input type="text" class="provider-key-input" data-motion-title
          placeholder="Fourier series builds a square wave" aria-label="Scene title">
      </label>
      <label class="motion-field">Scene code
        <textarea class="provider-key-input" data-motion-code rows="18"
          spellcheck="false" aria-label="Manim scene code"
          placeholder="from manim import *\n\n\nclass MyScene(Scene):\n    def construct(self):\n        ..."></textarea>
      </label>
      <div>
        <h4>Storyboard steps</h4>
        <p class="settings-hint">One review frame is extracted per step, at its time in seconds.</p>
        <div data-motion-steps></div>
        <button class="btn-secondary btn-sm" type="button" data-motion-add-step>Add step</button>
      </div>
      <label class="motion-field motion-quality">Quality
        <select class="provider-key-input" data-motion-quality aria-label="Render quality">
          <option value="low">Low (480p, fastest)</option>
          <option value="medium" selected>Medium (720p)</option>
          <option value="high">High (1080p)</option>
        </select>
      </label>
      <div class="motion-actions">
        <button class="btn-primary" type="button" data-motion-render>Render video</button>
        <button class="btn-secondary" type="button" data-motion-send-chat disabled title="Render a video first — then you can send it to chat">Send video to chat</button>
      </div>
      <p class="settings-hint" data-motion-status role="status"></p>
      <button class="btn-secondary btn-sm" type="button" data-motion-poll-retry hidden>Check the render again</button>
      <div data-motion-result></div>
      <h4>Session history</h4>
      <div data-motion-history></div>
    </div>`;

  const enginesLine = bodyEl.querySelector('[data-motion-engines]');
  const templateSelect = bodyEl.querySelector('[data-motion-template]');
  const titleInput = bodyEl.querySelector('[data-motion-title]');
  const codeInput = bodyEl.querySelector('[data-motion-code]');
  const stepsBox = bodyEl.querySelector('[data-motion-steps]');
  const qualitySelect = bodyEl.querySelector('[data-motion-quality]');
  const renderBtn = bodyEl.querySelector('[data-motion-render]');
  const sendChatBtn = bodyEl.querySelector('[data-motion-send-chat]');
  // FIX39-C: a disabled Send with no reason read as broken; the
  // title says what unlocks it and clears once it can be used.
  const setSendChatDisabled = (v) => {
    sendChatBtn.disabled = v;
    sendChatBtn.title = v
      ? (sendChatBtn.textContent.trim() === 'Sent to chat'
        ? 'Already sent to chat' : 'Render a video first — then you can send it to chat')
      : '';
  };
  const statusLine = bodyEl.querySelector('[data-motion-status]');
  const resultBox = bodyEl.querySelector('[data-motion-result]');
  const historyBox = bodyEl.querySelector('[data-motion-history]');

  let steps = [{ title: 'Opening frame', t: 0 }];
  let currentJob = null;
  let currentResult = null;
  // P37-UI30 unseen-state guards: typed scene vs template picks, one
  // render at a time for the whole run, the exact scene a result
  // belongs to, and send-to-chat that cannot duplicate a chat.
  let sceneDirty = false;
  let stepsTouched = false;
  let templateValue = '';
  let renderActive = false;
  let renderedScene = null; // snapshot the shown video belongs to
  let renderedJobId = null; // job that snapshot belongs to
  let sentChatId = null;
  let sentForJobId = null;
  let messageSentForJobId = null;
  let showSeq = 0;
  let disposed = false;
  const pollRetryBtn = bodyEl.querySelector('[data-motion-poll-retry]');
  const loadRetryBtn = bodyEl.querySelector('[data-motion-load-retry]');
  const sceneSnapshot = () => JSON.stringify({
    title: titleInput.value, code: codeInput.value,
    steps: readStepsRaw(stepsBox), quality: qualitySelect.value,
  });
  const syncStaleNote = () => {
    if (!currentResult || !renderedScene) return;
    if (sceneSnapshot() !== renderedScene) {
      statusLine.textContent = 'The video below is from the earlier scene. '
        + 'Render again to see your changes; Send video to chat sends that earlier video.';
    } else if (statusLine.textContent.startsWith(
        'The video below is from the earlier scene.')) {
      // RAN-D: editing back to the rendered scene left the
      // stale word standing over a video that matches again.
      statusLine.textContent = 'The video below matches the scene above.';
    }
  };
  for (const field of [titleInput, codeInput, qualitySelect]) {
    field.addEventListener('input', () => { sceneDirty = true; syncStaleNote(); });
    field.addEventListener('change', () => { sceneDirty = true; syncStaleNote(); });
  }
  // RAC-D: storyboard steps are dynamic rows, not form fields,
  // so they reset on reload beside the kept scene (RAB-D
  // residual). Keep them as an extra draft in the same
  // account scope; the untouched opening step keeps nothing.
  // RAO-D: the steps keep result was ignored, so steps too
  // large / storage-full vanished on reload with no leave
  // warning beside the kept title/code. Keep warning until
  // the steps are actually kept on this device.
  let stepsKept = true;
  const saveStepsDraft = () => {
    const raw = readStepsRaw(stepsBox)
      .map((step) => ({ title: step.title, t: step.t }));
    const isDefault = raw.length === 1
      && raw[0].title === 'Opening frame' && String(raw[0].t) === '0';
    if (isDefault) {
      saveExtraDraft('motion-steps', null);
      stepsKept = true;
    } else {
      stepsKept = saveExtraDraft('motion-steps', raw);
    }
  };
  const onSteps = (next) => {
    steps = next; sceneDirty = true; stepsTouched = true;
    // RAP-D: removing a step (not typing in one) skipped the
    // earlier-scene note beside the shown video.
    saveStepsDraft(); syncDraft(); syncStaleNote();
  };
  stepsBox.addEventListener('input', () => {
    sceneDirty = true; stepsTouched = true;
    saveStepsDraft(); syncStaleNote();
  });
  renderStepsEditor(stepsBox, steps, onSteps);
  // RAB-D: the typed scene vanished on reload with no warning
  // (measured desktop + 390px), and closing the tab never
  // asked. Keep title + code on this device, account-scoped
  // like chat drafts, and nothing renders until Render is
  // pressed again. A template pick syncs the kept words to
  // the template, so reload never resurrects a replaced scene.
  // RAC-D: quality pick kept too (measured: high came back
  // medium); steps ride the extra draft above.
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl,
    sceneDirty, { warnOnUnload: sceneDirty && !stepsKept });
  bodyEl.addEventListener('input', syncDraft);
  bodyEl.addEventListener('change', syncDraft);
  // RAG-D: the template pick reset to "Blank scene…" on reload
  // beside the kept scene it came from. Keep it too; its
  // options load later, so retryFormDraft re-applies it below.
  wireFormDraft(bodyEl, 'motion', {
    only: '[data-motion-title], [data-motion-code], '
      + '[data-motion-quality], [data-motion-template]',
    max: 200000,
    onRestore: () => {
      sceneDirty = true;
      templateValue = templateSelect.value;
      syncDraft();
    },
  });
  wireExtraDraft(bodyEl, 'motion-steps', (saved) => {
    // RAF-D: restoring the kept scene words marks the scene
    // dirty, and that used to block restoring the steps beside
    // them (measured desktop + 390px: steps came back as the
    // single opening frame). Only steps typed in this visit
    // must not be overwritten.
    if (stepsTouched || !Array.isArray(saved) || !saved.length
        || saved.length > 50
        || !saved.every((step) => step
          && typeof step.title === 'string' && step.title.length <= 200
          && (typeof step.t === 'string' || typeof step.t === 'number'))) {
      return;
    }
    steps = saved.map((step) => ({ title: step.title, t: step.t }));
    renderStepsEditor(stepsBox, steps, onSteps);
    sceneDirty = true;
    syncDraft();
  });

  const showJob = async (job) => {
    const mine = ++showSeq;
    // RAT-D: capture the title at pick time — reading the title
    // box after the fetch named the download for a title typed
    // while it loaded, not the scene that was rendered.
    const pickedTitle = job.title || titleInput.value;
    currentJob = job;
    currentResult = null;
    setSendChatDisabled(true);
    try {
      const data = await (await apiGet(`/media-jobs/${encodeURIComponent(job.id)}`)).json();
      if (mine !== showSeq || disposed) return;
      const result = data.result || {};
      if (data.status === 'succeeded' && result.video) {
        currentResult = result;
        // RAN-D: a history pick was judged against no scene (or
        // another render's), so edits after picking gave no
        // earlier-scene word. Snapshot the scene as picked;
        // a render started here keeps its render-time snapshot
        // so edits while rendering still count.
        if (renderedJobId !== job.id) {
          renderedJobId = job.id;
          renderedScene = sceneSnapshot();
        }
        statusLine.textContent = `Render succeeded (${result.engine || 'unknown engine'}).`;
        renderResult(resultBox, result, pickedTitle,
          () => Boolean(renderedScene)
            && sceneSnapshot() !== renderedScene);
        const alreadySent = sentForJobId === job.id && sentChatId;
        sendChatBtn.textContent = alreadySent ? 'Sent to chat' : 'Send video to chat';
        setSendChatDisabled(Boolean(alreadySent));
        syncStaleNote();
      } else if (data.status === 'failed') {
        statusLine.textContent = `Render failed: ${data.error || 'Sangam did not say why. Try again.'}`;
        resultBox.innerHTML = '';
      } else {
        statusLine.textContent = `Job ${data.status}…`;
      }
    } catch (err) {
      if (mine !== showSeq || disposed) return;
      statusLine.textContent = `Could not load that render: ${err?.message || err}. Pick it again to retry.`;
    }
    renderHistory(historyBox, showJob);
  };

  const refreshHistory = async () => {
    // A new render stops the previous job's poll timer, so refresh the
    // session history from the server instead of showing stale states.
    try {
      const data = await (await apiGet('/media-jobs')).json();
      const byId = new Map((data.jobs || []).map((j) => [j.id, j.status]));
      history.forEach((job) => {
        if (byId.has(job.id)) job.status = byId.get(job.id);
      });
    } catch (err) {
      // History refresh is best-effort; the poll loop is the authority.
      console.warn('[Motion] history refresh failed', err);
    }
    renderHistory(historyBox, showJob);
  };

  const pollJob = (job) => {
    stopPolling();
    pollRetryBtn.hidden = true;
    let failures = 0;
    let jobEtag = null; // P42-PERF: conditional watcher poll (studio parity)
    let tickInFlight = false; // P43-PERF: never stack watcher checks
    const tick = async () => {
      if (tickInFlight) return;
      tickInFlight = true;
      try { await tickOnce(); } finally { tickInFlight = false; }
    };
    const tickOnce = async () => {
      if (disposed) { stopPolling(); return; }
      if (document.hidden) return; // P40-PERF: resume next tick when visible
      try {
        const res = await apiFetch(`/media-jobs/${encodeURIComponent(job.id)}`, {
          headers: jobEtag ? { 'X-Sangam-If-None-Match': jobEtag } : {},
        });
        if (res.status === 304) { failures = 0; return; } // unchanged
        jobEtag = res.headers.get('etag') || jobEtag;
        const data = await res.json();
        failures = 0;
        job.status = data.status;
        job.error = data.error;
        renderHistory(historyBox, showJob);
        if (data.status === 'succeeded' || data.status === 'failed' || data.status === 'cancelled') {
          stopPolling();
          renderActive = false;
          renderBtn.disabled = false;
          await showJob(job);
        } else {
          statusLine.textContent = `Rendering… (job ${data.status})`;
        }
      } catch (err) {
        // One failed check used to stop checking forever. Retry a
        // few times, then offer the check again in place — the
        // render itself may still be running.
        failures += 1;
        if (failures < 3) {
          statusLine.textContent = 'Could not check the render just now — trying again…';
          return;
        }
        stopPolling();
        renderActive = false;
        renderBtn.disabled = false;
        statusLine.textContent = `Could not check the render: ${err?.message || err}. `
          + 'It may still be running.';
        pollRetryBtn.hidden = false;
        pollRetryBtn.onclick = () => {
          renderActive = true;
          renderBtn.disabled = true;
          pollJob(job);
        };
      }
    };
    pollTimer = setInterval(tick, 2000);
    tick();
  };

  async function loadMeta() {
    loadRetryBtn.hidden = true;
    let failed = false;
    try {
      const status = await loadEngines();
      const manim = status.manim_ce || {};
      const manimgx = status.manimgx || {};
      enginesLine.textContent = manim.available
        ? `Engine ready: ${manim.reason}. manimgx: ${manimgx.reason || 'unavailable'}.`
        : `No render engine available: ${manim.reason || 'manim not installed'}. `
          + `manimgx: ${manimgx.reason || 'unavailable'}. Renders will fail until an engine is installed.`;
    } catch (err) {
      failed = true;
      enginesLine.textContent = `Could not check engines: ${err?.message || err}`;
    }
    try {
      const list = await loadTemplates();
      for (const tpl of list) {
        if (templateSelect.querySelector(`option[value="${CSS.escape(tpl.id)}"]`)) continue;
        const opt = document.createElement('option');
        opt.value = tpl.id;
        opt.textContent = tpl.title;
        templateSelect.appendChild(opt);
      }
    } catch (err) {
      failed = true;
      enginesLine.textContent += ' Templates could not be loaded.';
    }
    if (failed && !disposed) loadRetryBtn.hidden = false;
    if (!disposed) retryFormDraft(bodyEl);
  }
  loadRetryBtn.addEventListener('click', () => { void loadMeta(); });
  await loadMeta();

  templateSelect.addEventListener('change', async () => {
    const picked = templateSelect.value;
    const tpl = templates.find((t) => t.id === picked);
    if (sceneDirty) {
      const before = sceneSnapshot();
      // RAU-D: guard before the confirm — a second pick
      // while deciding opened a second confirm.
      templateSelect.disabled = true;
      const approved = await showConfirmDialog({
        title: tpl ? 'Replace the scene you typed?' : 'Clear the scene you typed?',
        message: tpl
          ? 'Your title, scene code and steps will be replaced by the template.'
          : 'Your title, scene code and steps will be cleared.',
        confirmLabel: tpl ? 'Replace scene' : 'Clear scene',
        danger: false,
      });
      templateSelect.disabled = false;
      if (!approved) { templateSelect.value = templateValue; return; }
      if (sceneSnapshot() !== before) {
        templateSelect.value = templateValue;
        showToast({ type: 'info', title: 'Your scene changed while you were deciding, so it was kept.' });
        return;
      }
    }
    templateValue = picked;
    titleInput.value = tpl?.title || '';
    codeInput.value = tpl?.scene_code || '';
    steps = tpl ? (tpl.steps || []).map((s) => ({ title: s.title, t: s.t }))
      : [{ title: 'Opening frame', t: 0 }];
    renderStepsEditor(stepsBox, steps, onSteps);
    stepsTouched = true;
    sceneDirty = false;
    syncFormDraft(bodyEl);
    saveStepsDraft();
    syncDraft();
    syncStaleNote();
  });

  bodyEl.querySelector('[data-motion-add-step]').addEventListener('click', () => {
    steps = readStepsRaw(stepsBox);
    if (steps.length >= 12) {
      showToast({ type: 'info',
        title: 'A render can use at most 12 storyboard steps',
        message: 'Remove a step first if you need a different one.' });
      return;
    }
    steps.push({ title: '', t: 0 });
    sceneDirty = true; stepsTouched = true;
    renderStepsEditor(stepsBox, steps, onSteps);
    saveStepsDraft(); syncDraft(); syncStaleNote();
    const titles = stepsBox.querySelectorAll('[data-motion-step-title]');
    titles[titles.length - 1]?.focus();
  });

  renderBtn.addEventListener('click', async () => {
    if (renderActive) return;
    const sceneCode = codeInput.value;
    if (!sceneCode.trim()) {
      showToast({ type: 'error', title: 'Write a scene first (or pick a template).' });
      markInvalid(codeInput);
      return;
    }
    const validSteps = readSteps(stepsBox);
    if (!validSteps) return;
    renderActive = true;
    renderBtn.disabled = true;
    statusLine.textContent = 'Starting render…';
    resultBox.innerHTML = '';
    currentResult = null;
    setSendChatDisabled(true);
    // RAP-D: snapshot before the POST — taking it after the
    // reply folded edits made while the render started into
    // the rendered scene, so they were never named earlier.
    const submittedScene = sceneSnapshot();
    // RAQ-D: the job title was read after the POST returned,
    // so a title typed while it started named the download/
    // chat for a scene it was not rendered from.
    const submittedTitle = titleInput.value.trim();
    try {
      const created = await (await apiPost('/media-jobs', {
        kind: 'motion',
        scene_code: sceneCode,
        steps: validSteps,
        quality: qualitySelect.value,
        engine: 'auto',
        title: submittedTitle || undefined,
      })).json();
      const job = { id: created.id, status: created.status, title: submittedTitle };
      renderedScene = submittedScene;
      renderedJobId = job.id;
      history.unshift(job);
      await refreshHistory();
      pollJob(job);
    } catch (err) {
      renderActive = false;
      renderBtn.disabled = false;
      statusLine.textContent = `Could not start the render: ${err?.message || err}. Your scene is still here — try again.`;
      showToast({ type: 'error', title: err?.message || 'Render could not start.' });
    }
  });

  sendChatBtn.addEventListener('click', async () => {
    if (!currentJob || !currentResult || sendChatBtn.disabled) return;
    if (sentForJobId === currentJob.id && sentChatId) return;
    const jobToSend = currentJob;
    // Snapshot the reviewed result up front: the poll loop's showJob
    // can replace currentResult mid-click (it nulls it while refetching),
    // and the send must carry the video the user just reviewed.
    const resultToSend = currentResult;
    const model = getSelectedModel()?.id || getModels()[0]?.id;
    if (!model) {
      showToast({ type: 'error', title: 'No model available to open a chat.' });
      return;
    }
    setSendChatDisabled(true);
    try {
      // The video belongs to the rendered scene, so its title does
      // too — not whatever the title box says now. A retry after a
      // partial failure reuses the chat already created instead of
      // making a second one.
      const title = jobToSend.title || 'Motion explainer';
      if (!sentChatId || sentForJobId !== jobToSend.id) {
        const chat = await (await apiPost('/chats', { title: `Motion: ${title}`.slice(0, 60), model })).json();
        sentChatId = chat.id;
        sentForJobId = jobToSend.id;
        messageSentForJobId = null;
      }
      const chat = { id: sentChatId };
      const stepLines = (resultToSend.storyboard || [])
        .map((f) => `- Step ${f.step} (${f.timestamp_s}s): ${f.title}`)
        .join('\n');
      const video = resultToSend.video;
      if (messageSentForJobId !== jobToSend.id) {
        await apiPost(`/chats/${encodeURIComponent(chat.id)}/messages`, {
        messages: [
          { role: 'user', content: `Explain this motion video: ${title}` },
          { role: 'assistant',
            content: `Here is the rendered explainer: [${title} video](${video.url}) `
              + `(${video.duration_s}s, ${video.width}x${video.height}, ${resultToSend.engine}).\n\n`
              + `Storyboard:\n${stepLines}\n\nAsk me anything about what it shows.` },
        ],
        });
        messageSentForJobId = jobToSend.id;
      }
      // RAS-D: another render picked while sending owns the
      // button now — do not relabel it sent.
      if (currentJob === jobToSend) {
        sendChatBtn.textContent = 'Sent to chat';
      }
      const { openConversation } = await import('../chat/chat.js');
      await openConversation(chat.id);
      // openConversation loads the chat into the Chat tab's state but
      // does not switch tabs (image/knowledge/library precedent):
      // focus the pinned Chat tab so the video link is actually shown.
      const { switchTab } = await import('../tabs/tabs.js');
      switchTab('main');
    } catch (err) {
      showToast({ type: 'error', title: `Could not send to chat: ${err?.message || err}` });
    } finally {
      // Stay disabled once sent (a second click made a second chat);
      // re-enable only for a retry of an unsent video. RAS-D:
      // only when this job still owns the button.
      if (currentJob === jobToSend) {
        setSendChatDisabled(!currentResult
          || (sentForJobId === jobToSend.id && messageSentForJobId === jobToSend.id));
      }
    }
  });

  renderHistory(historyBox, showJob);
  return () => { disposed = true; stopPolling(); };
}
