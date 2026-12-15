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
import { apiGet, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { getModels, getSelectedModel } from '../../core/state.js';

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

console.log('[Module] create/motion.js loaded');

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

function renderStepsEditor(container, steps) {
  container.innerHTML = '';
  steps.forEach((step, i) => {
    const row = el(`<div class="motion-step-row">
      <input type="text" class="provider-key-input" data-motion-step-title
        placeholder="Step title" aria-label="Step ${i + 1} title">
      <input type="number" class="provider-key-input" data-motion-step-t
        min="0" step="0.5" placeholder="t (s)" aria-label="Step ${i + 1} time in seconds">
      <button class="btn-secondary btn-sm" type="button" data-motion-step-remove>Remove</button>
    </div>`);
    row.querySelector('[data-motion-step-title]').value = step.title || '';
    row.querySelector('[data-motion-step-t]').value = step.t ?? 0;
    row.querySelector('[data-motion-step-remove]').addEventListener('click', () => {
      steps.splice(i, 1);
      renderStepsEditor(container, steps);
    });
    container.appendChild(row);
  });
}

function readSteps(container) {
  const steps = [];
  container.querySelectorAll('.motion-step-row').forEach((row) => {
    const title = row.querySelector('[data-motion-step-title]').value.trim();
    const t = parseFloat(row.querySelector('[data-motion-step-t]').value);
    if (title) steps.push({ title, t: Number.isFinite(t) && t >= 0 ? t : 0 });
  });
  return steps;
}

function renderResult(container, result) {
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
  player.style.maxWidth = '100%';
  container.appendChild(player);
  const meta = el('<p class="settings-hint"></p>');
  meta.textContent = `Engine: ${result.engine || 'unknown'} · ${video.duration_s ?? '?'}s · `
    + `${video.width || '?'}×${video.height || '?'} · ${video.codec || ''}`;
  container.appendChild(meta);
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
    row.querySelector('[data-motion-history-item]').addEventListener('click', () => onSelect(job));
    container.appendChild(row);
  });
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
      <label>Template
        <select class="provider-key-input" data-motion-template aria-label="Starter template">
          <option value="">Blank scene…</option>
        </select>
      </label>
      <label>Title
        <input type="text" class="provider-key-input" data-motion-title
          placeholder="Fourier series builds a square wave" aria-label="Scene title">
      </label>
      <label>Scene code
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
      <label>Quality
        <select class="provider-key-input" data-motion-quality aria-label="Render quality">
          <option value="low">Low (480p, fastest)</option>
          <option value="medium" selected>Medium (720p)</option>
          <option value="high">High (1080p)</option>
        </select>
      </label>
      <div>
        <button class="btn" type="button" data-motion-render>Render video</button>
        <button class="btn-secondary" type="button" data-motion-send-chat disabled>Send video to chat</button>
      </div>
      <p class="settings-hint" data-motion-status></p>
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
  const statusLine = bodyEl.querySelector('[data-motion-status]');
  const resultBox = bodyEl.querySelector('[data-motion-result]');
  const historyBox = bodyEl.querySelector('[data-motion-history]');

  let steps = [{ title: 'Opening frame', t: 0 }];
  let currentJob = null;
  let currentResult = null;
  renderStepsEditor(stepsBox, steps);

  const showJob = async (job) => {
    currentJob = job;
    currentResult = null;
    sendChatBtn.disabled = true;
    try {
      const data = await (await apiGet(`/media-jobs/${encodeURIComponent(job.id)}`)).json();
      const result = data.result || {};
      if (data.status === 'succeeded' && result.video) {
        currentResult = result;
        statusLine.textContent = `Render succeeded (${result.engine || 'unknown engine'}).`;
        renderResult(resultBox, result);
        sendChatBtn.disabled = false;
      } else if (data.status === 'failed') {
        statusLine.textContent = `Render failed: ${data.error || 'unknown error'}`;
        resultBox.innerHTML = '';
      } else {
        statusLine.textContent = `Job ${data.status}…`;
      }
    } catch (err) {
      statusLine.textContent = `Could not load job: ${err?.message || err}`;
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
    const tick = async () => {
      try {
        const data = await (await apiGet(`/media-jobs/${encodeURIComponent(job.id)}`)).json();
        job.status = data.status;
        job.error = data.error;
        renderHistory(historyBox, showJob);
        if (data.status === 'succeeded' || data.status === 'failed' || data.status === 'cancelled') {
          stopPolling();
          await showJob(job);
        } else {
          statusLine.textContent = `Rendering… (job ${data.status})`;
        }
      } catch (err) {
        stopPolling();
        statusLine.textContent = `Polling failed: ${err?.message || err}`;
      }
    };
    pollTimer = setInterval(tick, 2000);
    tick();
  };

  try {
    const status = await loadEngines();
    const manim = status.manim_ce || {};
    const manimgx = status.manimgx || {};
    enginesLine.textContent = manim.available
      ? `Engine ready: ${manim.reason}. manimgx: ${manimgx.reason || 'unavailable'}.`
      : `No render engine available: ${manim.reason || 'manim not installed'}. `
        + `manimgx: ${manimgx.reason || 'unavailable'}. Renders will fail until an engine is installed.`;
  } catch (err) {
    enginesLine.textContent = `Could not check engines: ${err?.message || err}`;
  }

  try {
    const list = await loadTemplates();
    list.forEach((tpl) => {
      const opt = document.createElement('option');
      opt.value = tpl.id;
      opt.textContent = tpl.title;
      templateSelect.appendChild(opt);
    });
  } catch (err) {
    enginesLine.textContent += ' Templates could not be loaded.';
  }

  templateSelect.addEventListener('change', () => {
    const tpl = templates.find((t) => t.id === templateSelect.value);
    if (!tpl) return;
    titleInput.value = tpl.title || '';
    codeInput.value = tpl.scene_code || '';
    steps = (tpl.steps || []).map((s) => ({ title: s.title, t: s.t }));
    renderStepsEditor(stepsBox, steps);
  });

  bodyEl.querySelector('[data-motion-add-step]').addEventListener('click', () => {
    steps = readSteps(stepsBox);
    steps.push({ title: '', t: 0 });
    renderStepsEditor(stepsBox, steps);
  });

  renderBtn.addEventListener('click', async () => {
    const sceneCode = codeInput.value;
    if (!sceneCode.trim()) {
      showToast({ type: 'error', title: 'Write a scene first (or pick a template).' });
      markInvalid(codeInput);
      return;
    }
    renderBtn.disabled = true;
    statusLine.textContent = 'Starting render…';
    resultBox.innerHTML = '';
    try {
      const created = await (await apiPost('/media-jobs', {
        kind: 'motion',
        scene_code: sceneCode,
        steps: readSteps(stepsBox),
        quality: qualitySelect.value,
        engine: 'auto',
        title: titleInput.value.trim() || undefined,
      })).json();
      const job = { id: created.id, status: created.status, title: titleInput.value.trim() };
      history.unshift(job);
      await refreshHistory();
      pollJob(job);
    } catch (err) {
      statusLine.textContent = `Could not start the render: ${err?.message || err}`;
      showToast({ type: 'error', title: err?.message || 'Render could not start.' });
    } finally {
      renderBtn.disabled = false;
    }
  });

  sendChatBtn.addEventListener('click', async () => {
    if (!currentJob || !currentResult) return;
    // Snapshot the reviewed result up front: the poll loop's showJob
    // can replace currentResult mid-click (it nulls it while refetching),
    // and the send must carry the video the user just reviewed.
    const resultToSend = currentResult;
    const model = getSelectedModel()?.id || getModels()[0]?.id;
    if (!model) {
      showToast({ type: 'error', title: 'No model available to open a chat.' });
      return;
    }
    sendChatBtn.disabled = true;
    try {
      const title = titleInput.value.trim() || 'Motion explainer';
      const chat = await (await apiPost('/chats', { title: `Motion: ${title}`.slice(0, 60), model })).json();
      const stepLines = (resultToSend.storyboard || [])
        .map((f) => `- Step ${f.step} (${f.timestamp_s}s): ${f.title}`)
        .join('\n');
      const video = resultToSend.video;
      await apiPost(`/chats/${encodeURIComponent(chat.id)}/messages`, {
        messages: [
          { role: 'user', content: `Explain this motion video: ${title}` },
          { role: 'assistant',
            content: `Here is the rendered explainer: [${title} video](${video.url}) `
              + `(${video.duration_s}s, ${video.width}x${video.height}, ${resultToSend.engine}).\n\n`
              + `Storyboard:\n${stepLines}\n\nAsk me anything about what it shows.` },
        ],
      });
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
      sendChatBtn.disabled = false;
    }
  });

  renderHistory(historyBox, showJob);
  return () => { stopPolling(); };
}
