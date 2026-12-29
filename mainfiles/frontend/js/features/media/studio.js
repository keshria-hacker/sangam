/**
 * Studio section (Batch 11) — a SECTION inside Create, not a destination.
 *
 * One panel for the unified media pipeline: create a staged pipeline
 * job, approve a checkpoint, validate a diagram, critique a prototype,
 * and run a node graph. Every output is an asset with its sidecar
 * (engine, parameters, evidence, cost) shown next to it. Plain-language
 * empty states explain what each tool does and what it refuses to do:
 * no voice cloning, no face-identity work. Video/music generation
 * (P8-MEDIA-1) runs through the user's own provider key via the
 * backend adapters — never faked, honestly unavailable unconfigured.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { wireGuardedDownloadLinks } from '../../shared/downloads.js';
import { escapeHtml, plural, setWorkspaceDraftStatus } from '../../shared/utils.js';
import {
  wireAllDetailsBack, wireFormDraft,
} from '../../shared/inline_editor_back.js';


// G4: creation cards showed raw kind codes ("tts"); use the
// words the create form uses.
const KIND_LABELS = { tts: 'Voice a script', image: 'Image',
  audiobook: 'Audiobook', video: 'Video', music: 'Music' };
const kindLabel = (kind) => KIND_LABELS[kind] || String(kind || 'Creation');

// RQ-D: studio cards showed raw status codes ("awaiting_approval")
// and hid the failure reason; plain words like the other gallery.
const STATUS_LABELS = { pending: 'Waiting', running: 'Working…',
  awaiting_approval: 'Waiting for your approval', succeeded: 'Done',
  failed: 'Failed', cancelled: 'Cancelled' };
const statusLabel = (status) => STATUS_LABELS[status]
  || String(status || '').replaceAll('_', ' ');

// P24-UI17: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking a file clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

export async function renderStudioSection(container) {
  container.innerHTML = `
    <div class="studio-panel sg-lane">
      <section class="sg-panel sg-prompt-panel" aria-labelledby="studioJobsTitle">
      <div class="sg-panel-head"><h3 class="sg-panel-title" id="studioJobsTitle">Make voice, image or audiobook</h3></div>
      <textarea id="studioText" name="studio-text" class="sg-prompt-box" rows="4" aria-label="Words to turn into voice, image or audiobook"
        placeholder="Describe it — text to voice, an image prompt, or audiobook text…"></textarea>
      <div class="sg-prompt-row">
        <select id="studioKind" name="studio-kind" class="provider-key-input" aria-label="What to make">
          <option value="tts">Voice a script</option>
          <option value="image">Image</option>
          <option value="audiobook">Audiobook</option>
        </select>
        <label class="kn-toggle"><input type="checkbox" id="studioCheckpoint" name="studio-checkpoint">
          Pause for approval between steps</label>
        <button class="btn-primary" id="studioCreate">Start creating</button>
      </div>
      <p class="settings-hint">Stages run in order. No voice cloning or face identity.</p>
      </section>
      <section class="sg-panel" aria-label="Your creations">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Gallery</h3></div>
        <div id="studioJobs" class="sg-gallery"><p class="settings-hint">Loading your creations…</p></div>
        <div data-studio-pager></div>
      </section>
      <details class="sg-panel sg-panel-collapse">
      <summary id="studioDiagramTitle">Diagram check</summary>
      <p class="settings-hint">Advanced: check a diagram written as JSON, or check a layout grid.</p>
      <div class="studio-form">
        <textarea id="studioDiagram" name="studio-diagram" class="create-ed-input" rows="3" spellcheck="false" autocapitalize="off" aria-label="Diagram JSON"
          placeholder='{"schema_version": 1, "diagram_type": "erd", "meta": {"title": "…", "evidence": "illustrative"}, "tables": []}'></textarea>
        <button class="btn-secondary btn-sm" id="studioValidate">Validate diagram</button>
        <pre id="studioValidateOut" class="settings-hint" role="status"></pre>
      </div>
      </details>
      <details class="sg-panel sg-panel-collapse">
      <summary id="studioDubTitle">Subtitles for video</summary>
      <p class="settings-hint">Fit a script onto timed segments; downloads subtitle files (.srt, .vtt, .ass — the usual subtitle formats). Timings are never invented.</p>
      <div class="studio-form">
        <textarea id="studioDub" name="studio-dub" class="create-ed-input" rows="3" spellcheck="false" autocapitalize="off" aria-label="Timed subtitle segments and script"
          placeholder='{"segments": [{"start": 0, "end": 2.5, "text": "Hello"}], "script": "Hello"}'></textarea>
        <button class="btn-secondary btn-sm" id="studioDubBtn">Build subtitles</button>
        <div class="sg-prompt-row">
          <button class="btn-secondary btn-sm" type="button" data-subtitle-download="srt" disabled title="Build subtitles first" aria-describedby="studioDubHint">Download .srt</button>
          <button class="btn-secondary btn-sm" type="button" data-subtitle-download="vtt" disabled title="Build subtitles first" aria-describedby="studioDubHint">Download .vtt</button>
          <button class="btn-secondary btn-sm" type="button" data-subtitle-download="ass" disabled title="Build subtitles first" aria-describedby="studioDubHint">Download .ass</button>
        </div>
        <p class="settings-hint" id="studioDubHint">Build subtitles first — the download buttons turn on after.</p>
        <pre id="studioDubOut" class="settings-hint" role="status"></pre>
      </div>
      </details>
      <section class="sg-panel" aria-labelledby="studioGenTitle">
      <div class="sg-panel-head"><h3 class="sg-panel-title" id="studioGenTitle">Make a video or music</h3></div>
      <p class="settings-hint" id="genStatus">Checking what is configured…</p>
      <textarea id="genPrompt" name="gen-prompt" class="sg-prompt-box" rows="3" aria-label="What to generate"
        placeholder="Describe the video or track…"></textarea>
      <textarea id="genLyrics" name="gen-lyrics" class="create-ed-input" rows="2" aria-label="Lyrics (music only)"
        placeholder="Lyrics (music only, optional)" hidden></textarea>
      <div class="sg-prompt-row">
        <select id="genKind" name="gen-kind" class="provider-key-input" aria-label="Generate video or music">
          <option value="video">Video</option>
          <option value="music">Music</option>
        </select>
        <input id="genModel" name="gen-model" class="provider-key-input" type="text" aria-label="Model name (optional)"
          placeholder="Model (optional)">
        <input id="genBaseUrl" name="gen-base-url" class="provider-key-input" type="url" aria-label="Service address (optional)"
          placeholder="Service address (optional)">
        <input id="genKey" class="provider-key-input" type="password" autocomplete="off"
          aria-label="Your API key" placeholder="Your API key">
        <button class="btn-primary" id="genCreate" aria-label="Generate video or music">Generate</button>
      </div>
      <p class="settings-hint">Your key is used for this job only and is never stored — so retrying a failed job needs the key entered again. Generation happens at the service you picked and can take minutes; the job keeps running if you leave this tab.</p>
      <div id="genResult" role="status"></div>
      </section>
    </div>`;

  wireAllDetailsBack(container); // RX-B: Back closes Diagram/Subtitles
  // RAB-D: studio words (script, diagram JSON, subtitle
  // segments, video/music prompt + lyrics) vanished on reload
  // with no warning, though tab close already asked. Keep
  // them on this device, account-scoped like chat drafts.
  // The provider key is never stored; nothing runs until a
  // button is pressed again. RAE-D: kind/model/service picks
  // reset beside the kept words (audiobook/music/model/address
  // came back defaults, measured desktop + 390px) — keep them
  // too. RAF-D: the approval-pause tick reset too, so a
  // reloaded pipeline would run without the pause the person
  // asked for — keep that tick (restoring it only ever adds
  // an approval pause, never removes one).
  wireFormDraft(container, 'media-studio', {
    only: '#studioText, #studioDiagram, #studioDub, '
      + '#genPrompt, #genLyrics, #studioKind, #genKind, '
      + '#genModel, #genBaseUrl, #studioCheckpoint',
    max: 200000,
    onRestore: () => {
      container.querySelector('#genLyrics').hidden =
        container.querySelector('#genKind').value !== 'music';
      container
        .querySelectorAll('#studioText, #studioDiagram, #studioDub, '
          + '#genPrompt, #genLyrics')
        .forEach((el) => el.dispatchEvent(
          new Event('input', { bubbles: true })));
    },
  });
  const select = (id) => container.querySelector(id);
  addPasswordShowHide(select('#genKey'), 'key');
  const kindInput = select('#studioKind');
  const script = select('#studioText');
  const checkpoint = select('#studioCheckpoint');
  const diagramInput = select('#studioDiagram');
  const dubInput = select('#studioDub');
  const jobs = select('#studioJobs');
  const activeRequests = new Set();
  // SG-0010: pipeline jobs keep running server-side after their 202,
  // exactly like Media jobs (media.js watchJob). The pending-action
  // marker must survive the submit until the job reaches a terminal
  // state, so closing the tab warns "leave submitted server requests
  // running". Confirming the close never cancels the job: pipeline
  // jobs are deliberately not registered in the client job store, so
  // closeTabs() has nothing to stop. A job paused for approval stays
  // pending: it still needs the user.
  const watchedJobs = new Set();
  const TERMINAL_PIPELINE_STATUSES = new Set(['succeeded', 'failed', 'cancelled']);
  let listRevision = 0;

  function syncPendingMarker() {
    container.toggleAttribute(
      'data-workspace-pending-action',
      activeRequests.size > 0 || watchedJobs.size > 0,
    );
  }

  function watchPipelineJob(jobId) {
    // One watcher per job: the create/approve submit already adds the
    // id to watchedJobs before this starts polling. P41-UI34: a
    // cancelled job is terminal (it polled forever), polls never
    // overlap, hidden tabs skip, and failures back off 2s -> 15s
    // (parity with media.js watchJob, P40-UI33).
    let approvalReloaded = false;
    let pollInFlight = false;
    let delay = 2000;
    let jobEtag = null; // P41-PERF: conditional watcher poll
    const finish = () => {
      watchedJobs.delete(jobId);
      if (container.isConnected) { syncPendingMarker(); void loadJobs(); }
    };
    const tick = async () => {
      if (!container.isConnected) return;
      if (document.hidden || pollInFlight) { setTimeout(tick, delay); return; }
      pollInFlight = true;
      try {
        const res = await apiFetch(`/media-jobs/${encodeURIComponent(jobId)}`, {
          headers: jobEtag ? { 'X-Sangam-If-None-Match': jobEtag } : {},
        });
        delay = 2000;
        if (res.status === 304) {
          // unchanged job state: keep watching
        } else {
          jobEtag = res.headers.get('etag') || jobEtag;
          const data = await res.json();
          if (!data || typeof data.status !== 'string') { finish(); return; }
          if (data.status === 'awaiting_approval' && !approvalReloaded) {
            approvalReloaded = true;
            if (container.isConnected) void loadJobs();
          } else if (TERMINAL_PIPELINE_STATUSES.has(data.status)) {
            finish(); return;
          }
        }
      } catch {
        delay = Math.min(15000, delay * 2);
      } finally {
        pollInFlight = false;
      }
      if (container.isConnected) setTimeout(tick, delay);
    };
    setTimeout(tick, delay);
  }

  async function submit(button, run, key = button) {
    if (activeRequests.has(key)) return;
    activeRequests.add(key);
    button.disabled = true;
    container.setAttribute('data-workspace-pending-action', '');
    try {
      await run();
    } finally {
      activeRequests.delete(key);
      button.disabled = false;
      for (const other of jobs.querySelectorAll('[data-approve]')) {
        other.disabled = activeRequests.has(other.dataset.approve);
      }
      // SG-0010: keep the marker while a created pipeline job is still
      // running; watchPipelineJob() clears it at a terminal state.
      syncPendingMarker();
    }
  }

  function bindDraft({ buttonId, read, run, onError }) {
    const button = select(buttonId);
    const form = button.closest('.studio-form, .sg-prompt-panel');
    let saved = JSON.stringify(read());
    const update = () => setWorkspaceDraftStatus(form, JSON.stringify(read()) !== saved);
    form.addEventListener('input', update);
    form.addEventListener('change', update);
    button.addEventListener('click', () => submit(button, async () => {
      const input = read();
      try {
        if (await run(input) === false) return;
        saved = JSON.stringify(input);
        update();
      } catch (err) {
        if (container.isConnected) onError(err?.message || String(err));
      }
    }));
  }

  bindDraft({
    buttonId: '#studioCreate',
    read: () => ({ kind: kindInput.value, text: script.value, checkpoint: checkpoint.checked }),
    onError: (message) => showToast({ type: 'error', title: 'Job failed', message }),
    async run({ kind, text, checkpoint: pause }) {
      text = text.trim();
      if (!text) { markInvalid(script); throw new Error('Enter some text or a prompt first'); }
      const limit = kind === 'image' ? 2000 : 8000;
      if (text.length > limit) {
        markInvalid(script);
        throw new Error(`That is too long — this can be up to ${limit.toLocaleString()} characters, and this is ${text.length.toLocaleString()}. Shorten it, then start again. Nothing was sent.`);
      }
      const stage = kind === 'image'
        ? { name: 'generate', action: 'image', checkpoint_required: pause, input: { prompt: text } }
        : kind === 'audiobook'
          ? { name: 'plan', action: 'audiobook_plan', checkpoint_required: pause, input: { text } }
          : { name: 'voice', action: 'voice_script', checkpoint_required: pause, input: { text } };
      const res = await apiPost('/media-jobs', {
        kind,
        text: kind === 'image' ? undefined : text,
        prompt: kind === 'image' ? text : undefined,
        pipeline: { stages: [stage] },
      });
      const data = await res.json();
      if (!container.isConnected) return;
      showToast({ type: 'success', title: `Creation started — ${statusLabel(data.status).toLowerCase()}` });
      // SG-0010: the job keeps running after the 202 — watch it until
      // a terminal state so the tab's close warning survives submit.
      if (data.id) { watchedJobs.add(data.id); syncPendingMarker(); watchPipelineJob(data.id); }
      void loadJobs();
    },
  });

  const validation = select('#studioValidateOut');
  // P41-UI34: a result for earlier words must not stand as current.
  let builtDiagramSource = null;
  let builtDiagramOutput = '';
  diagramInput.addEventListener('input', () => {
    if (builtDiagramSource === null) return;
    validation.textContent = diagramInput.value === builtDiagramSource
      ? builtDiagramOutput
      : `This result is for the earlier diagram — validate again for the words above.\n${builtDiagramOutput}`;
  });
  bindDraft({
    buttonId: '#studioValidate',
    read: () => diagramInput.value,
    onError: (message) => { validation.textContent = `Could not validate: ${message}`; },
    async run(source) {
      let diagram;
      try { diagram = JSON.parse(source); } catch {
        // Round W-C: the raw browser wording ("Unexpected token
        // ... is not valid JSON") reached the person verbatim.
        markInvalid(diagramInput);
        throw new Error('That is not readable as JSON yet. Check the brackets and quotes — the example in the box shows the shape — then validate again. Your words are unchanged.');
      }
      const res = await apiPost('/diagrams/validate', { diagram });
      const result = await res.json();
      builtDiagramSource = source;
      // RX-B: the answer was raw JSON with machine codes and
      // paths. Plain words first: valid, or each problem and
      // how to fix it.
      const problems = Array.isArray(result?.diagnostics)
        ? result.diagnostics : [];
      builtDiagramOutput = result?.valid && !problems.length
        ? 'This diagram is valid — its shape and parts check out.'
        : ['This diagram is not valid yet:',
          ...problems.map((d) => `- ${d?.message || 'A problem with no words given.'}${d?.supportedFixes ? ` ${d.supportedFixes}` : ''}`),
          ...(problems.length ? [] : ['- Sangam could not say why — check the example shape in the box, then validate again.']),
        ].join('\n');
      // RAN-D: words edited while validating left this result
      // standing as current; name it the earlier diagram.
      validation.textContent = diagramInput.value !== source
        ? `This result is for the earlier diagram — validate again for the words above.\n${builtDiagramOutput}`
        : builtDiagramOutput;
      return result.valid;
    },
  });

  const subtitles = select('#studioDubOut');
  // P15-CREATIVE: built subtitles download as real files (the panel
  // promised SRT/VTT/ASS export but only showed text, ASS hidden).
  let subtitleFiles = {};
  let builtSubtitleSource = null;
  let builtSubtitleOutput = '';
  dubInput.addEventListener('input', () => {
    if (builtSubtitleSource === null) return;
    const current = dubInput.value === builtSubtitleSource;
    for (const btn of container.querySelectorAll('[data-subtitle-download]')) {
      btn.disabled = !current || !subtitleFiles[btn.dataset.subtitleDownload];
      btn.title = btn.disabled ? 'Build subtitles again for the current words first' : '';
    }
    subtitles.textContent = current ? builtSubtitleOutput
      : `These subtitles are for the earlier words — build again before downloading.\n${builtSubtitleOutput}`;
    const hint = select('#studioDubHint');
    if (hint) hint.textContent = current
      ? 'Subtitles are built — pick a format to download.'
      : 'These subtitles are for the earlier words — build again to turn downloads back on.';
  });
  for (const btn of container.querySelectorAll('[data-subtitle-download]')) {
    btn.addEventListener('click', () => {
      const kind = btn.dataset.subtitleDownload;
      const text = subtitleFiles[kind];
      if (!text) return;
      const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
      const link = document.createElement('a');
      link.href = url; link.download = `subtitles.${kind}`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      // RAN-D: subtitle downloads landed in silence.
      showToast({ type: 'success', title: `Downloaded subtitles.${kind}` });
    });
  }
  bindDraft({
    buttonId: '#studioDubBtn',
    read: () => dubInput.value,
    onError: (message) => { subtitles.textContent = `Could not build subtitles: ${message}`; },
    async run(source) {
      let payload;
      try { payload = JSON.parse(source); } catch {
        markInvalid(dubInput);
        throw new Error('That is not readable as JSON yet. Check the brackets and quotes — the example in the box shows the shape — then build again. Your words are unchanged.');
      }
      const res = await apiPost('/voice/dub', payload);
      const data = await res.json();
      subtitleFiles = { srt: data.srt || '', vtt: data.vtt || '', ass: data.ass || '' };
      builtSubtitleSource = source;
      // RAN-D: words edited while building left downloads live
      // for the earlier words; keep them off until rebuilt.
      const current = dubInput.value === source;
      for (const btn of container.querySelectorAll('[data-subtitle-download]')) {
        btn.disabled = !current || !subtitleFiles[btn.dataset.subtitleDownload];
        btn.title = !current
          ? 'Build subtitles again for the current words first'
          : (btn.disabled ? 'This subtitle format was not produced' : '');
      }
      // Round W-C: a format the builder did not produce printed
      // as the word "undefined", and the hint still promised a
      // download. Name only what exists.
      builtSubtitleOutput = [['SRT', data.srt], ['VTT', data.vtt],
        ['ASS', data.ass]].filter(([, text]) => text)
        .map(([name, text]) => `${name}:\n${text}`).join('\n')
        || 'No subtitle file was produced for those words.';
      subtitles.textContent = dubInput.value !== source
        ? `These subtitles are for the earlier words — build again before downloading.\n${builtSubtitleOutput}`
        : builtSubtitleOutput;
      const hint = select('#studioDubHint');
      const ready = Object.values(subtitleFiles).filter(Boolean).length;
      if (hint) hint.textContent = dubInput.value !== source
        ? 'These subtitles are for the earlier words — build again to turn downloads back on.'
        : ready
          ? 'Subtitles are built — pick a format to download.'
          : 'No subtitle format was produced, so there is nothing to download. Check the segments and script, then build again.';
    },
  });

  // Round T-C: creations silently stopped at the newest 100
  // media jobs (staged ones filtered client-side, so far fewer
  // could show). Page staged creations from the server with an
  // honest count and Load more, like the main gallery.
  async function loadJobs(append = false) {
    if (append && jobs.dataset.loadingMore) return;
    const revision = ++listRevision;
    const shownBefore = append
      ? jobs.querySelectorAll('.sg-card').length
      : Number(jobs.dataset.shown || '0');
    const target = append ? shownBefore + 50
      : Math.max(50, shownBefore);
    const pager = container.querySelector('[data-studio-pager]');
    if (append) {
      jobs.dataset.loadingMore = '1';
      const btn = pager?.querySelector('[data-studio-load-more]');
      if (btn) { btn.disabled = true; btn.textContent = 'Loading more…'; }
    }
    try {
      const staged = [];
      let total = 0;
      let offset = append ? shownBefore : 0;
      while (offset < target) {
        const limit = Math.min(100, target - offset);
        const data = await (await apiFetch(
          `/media-jobs?staged_only=true&limit=${limit}&offset=${offset}`)).json();
        if (!container.isConnected || revision !== listRevision) return;
        const page = data.jobs || [];
        staged.push(...page);
        total = Number(data.total ?? staged.length);
        offset += page.length;
        if (!page.length || offset >= total) break;
      }
      const shown = (append ? shownBefore : 0) + staged.length;
      jobs.dataset.shown = String(shown);
      jobs.dataset.hasJobs = shown ? '1' : '';
      if (pager) {
        pager.innerHTML = total > shown
          ? `<p class="settings-hint" role="status">Showing ${shown} of ${plural(total, 'creation')}.</p>`
            + '<button class="btn-secondary btn-sm" type="button" data-studio-load-more '
            + `aria-label="Load more creations, showing ${shown} of ${total}">Load more</button>`
          : total > 50
            ? `<p class="settings-hint" role="status">Showing all ${plural(total, 'creation')}.</p>`
            : '';
        pager.querySelector('[data-studio-load-more]')
          ?.addEventListener('click', () => void loadJobs(true));
      }
      if (!staged.length && !append) {
        jobs.innerHTML = '<p class="settings-hint">No creations yet — start one above.</p>'
          + '<button type="button" class="btn-secondary btn-sm sg-empty-action" data-studio-start>Write what to make</button>';
        jobs.querySelector('[data-studio-start]')?.addEventListener('click', () => {
          const box = container.querySelector('#studioText');
          box?.scrollIntoView({ block: 'center' });
          box?.focus();
        });
        return;
      }
      const cardsHtml = staged.map((j) => {
        // Round W-C: a finished creation showed only raw stage
        // JSON — no picture, player, words or download — and
        // every card's buttons read identically to a screen
        // reader. Show the result like the main gallery does.
        const r = j.result || {};
        const name = escapeHtml(j.title || kindLabel(j.kind));
        // RAT judge: downloads carried no filename and landed
        // under the server path name (media gallery RAT-D twin);
        // carry the card's own title, own letters kept.
        const downloadName = (url, suffix = '') => {
          const base = String(j.title || kindLabel(j.kind)).trim()
            .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
            .replace(/^-+|-+$/g, '').slice(0, 80).replace(/-+$/, '')
            || 'media-result';
          const ext = String(url || '').split(/[?#]/)[0]
            .match(/\.([A-Za-z0-9]{2,5})$/)?.[1];
          return `${base}${suffix}${ext ? `.${ext}` : ''}`;
        };
        let resultHtml = '';
        if (j.status === 'succeeded' && r.text) {
          // RAE-D: a long result showed only its first part
          // with no way to read the rest; the one-job gallery
          // already offers the full text — offer it here too.
          resultHtml += `<p data-studio-result-text>${escapeHtml(String(r.text).slice(0, 300))}</p>`
            + (r.text_truncated || String(r.text).length > 300
              ? `<p class="settings-hint">Showing the first part of ${escapeHtml(String(r.text_length || String(r.text).length))} characters. `
                + `<button class="btn-secondary btn-sm studio-full-text-btn" type="button" data-job-id="${escapeHtml(j.id)}">See the full text</button></p>`
              : '');
        }
        if (j.status === 'succeeded' && r.url) {
          const mime = r.mime_type || '';
          resultHtml += mime.startsWith('video/')
            ? `<video class="media-result-video" controls src="${escapeHtml(r.url)}" aria-label="Video result: ${name}"></video>`
            : mime.startsWith('image/')
              ? `<img src="${escapeHtml(r.url)}" alt="Picture result: ${name}" class="media-result-img">`
              : `<audio class="media-result-audio" controls src="${escapeHtml(r.url)}" aria-label="Sound result: ${name}"></audio>`;
          resultHtml += `<br><a class="media-download-link" href="${escapeHtml(r.url)}" download="${escapeHtml(downloadName(r.url))}" aria-label="Download result: ${name}">Download result</a>`;
        }
        if (j.status === 'succeeded' && !r.url && Array.isArray(r.images)) {
          resultHtml += r.images.map((im, index) => im?.url
            ? `<img src="${escapeHtml(im.url)}" alt="Generated picture ${index + 1}: ${name}" class="media-result-img">`
              + `<br><a class="media-download-link" href="${escapeHtml(im.url)}" download="${escapeHtml(downloadName(im.url, `-${index + 1}`))}" aria-label="Download picture ${index + 1}: ${name}">Download picture</a>`
            : '<p class="settings-hint">One picture could not be shown — it has no file here. Try again.</p>').join('');
        }
        if (j.status === 'succeeded' && !resultHtml) {
          resultHtml = '<p class="settings-hint">This finished, but Sangam has no result to show for it. Try again, or delete this card.</p>';
        }
        const errorText = String(j.error || '');
        return `
      <article class="sg-card">
        <div class="sg-card-head"><strong>${escapeHtml(kindLabel(j.kind))}</strong>
          <span class="kn-chip">${escapeHtml(statusLabel(j.status))}</span></div>
        <div class="sg-card-body">${j.title ? `<p class="settings-hint">${escapeHtml(j.title)}</p>` : ''}${resultHtml}<span class="settings-hint">Code: <code>${escapeHtml(j.id)}</code></span>
        ${j.status === 'failed' && j.error
          ? `<p class="settings-hint">Error: ${escapeHtml(errorText.slice(0, 600))}${errorText.length > 600 ? ' (the rest of this message was cut short here)' : ''}</p>` : ''}
        ${j.status === 'cancelled'
          ? '<p class="settings-hint">Cancelled. Anything already finished stays in the gallery.</p>' : ''}
        <details><summary>Stage detail</summary><pre class="settings-hint" tabindex="0" role="region" aria-label="Stage detail for ${name}">${escapeHtml(JSON.stringify(j.result?.pipeline_state || {}, null, 2))}</pre></details></div>
        <div class="sg-card-foot">
        ${j.status === 'awaiting_approval'
          ? `<button class="btn-primary btn-sm" data-approve="${escapeHtml(j.id)}" aria-label="Approve &amp; continue: ${name}">Approve &amp; continue</button>`
          : ''}
        ${['pending', 'running', 'awaiting_approval'].includes(j.status)
          ? `<button class="btn-secondary btn-sm" data-cancel-job="${escapeHtml(j.id)}" aria-label="Cancel ${name}">Cancel</button>`
          : ''}
        ${['failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary btn-sm" data-retry-job="${escapeHtml(j.id)}" aria-label="Retry job: ${name}">Retry job</button>`
          : ''}
        ${['succeeded', 'failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary btn-sm" data-delete-job="${escapeHtml(j.id)}" aria-label="Delete ${name} from the gallery">Delete</button>`
          : ''}
        </div>
      </article>`;
      }).join('');
      if (append) jobs.insertAdjacentHTML('beforeend', cardsHtml);
      else jobs.innerHTML = cardsHtml;
      // RAJ-D: result/picture downloads refuse an error/empty
      // reply in plain words instead of saving it as the file.
      wireGuardedDownloadLinks(jobs, (message) => showToast(
        { type: 'error', title: 'Download failed', message }),
        (name) => showToast(
          { type: 'success', title: `Downloaded ${name}` }));
      jobs.querySelectorAll('.studio-full-text-btn:not([data-wired])')
        .forEach((btn) => {
          btn.dataset.wired = '1';
          btn.addEventListener('click', async () => {
            if (btn.disabled) return;
            btn.disabled = true;
            btn.textContent = 'Loading the full text…';
            try {
              const data = await (await apiFetch(
                `/media-jobs/${encodeURIComponent(btn.dataset.jobId)}`))
                .json();
              const holder = btn.closest('article')
                ?.querySelector('[data-studio-result-text]');
              if (holder && typeof data.result?.text === 'string') {
                holder.textContent = data.result.text;
                holder.tabIndex = -1;
                btn.closest('p')?.remove();
                holder.focus({ preventScroll: true });
              } else {
                btn.disabled = false;
                btn.textContent = 'See the full text';
                showToast({ type: 'error',
                  title: 'Could not load the full text' });
              }
            } catch (err) {
              btn.disabled = false;
              btn.textContent = 'See the full text';
              showToast({ type: 'error',
                title: 'Could not load the full text',
                message: err?.message || String(err) });
            }
          });
        });
      jobs.querySelectorAll('[data-retry-job]:not([data-wired])').forEach((b) => {
        b.dataset.wired = '1';
        const id = b.dataset.retryJob;
        b.disabled = activeRequests.has(id);
        b.addEventListener('click', () => submit(b, async () => {
          try {
            const data = await (await apiPost(`/media-jobs/${encodeURIComponent(id)}/retry`, {})).json();
            if (!container.isConnected) return;
            showToast({ type: 'success', title: `Creation retried — new creation ${data.id}` });
            // SG-0010: the retried job keeps running — watch it until
            // a terminal state, as after create.
            if (data.id && !watchedJobs.has(data.id)) {
              watchedJobs.add(data.id); syncPendingMarker(); watchPipelineJob(data.id);
            }
            await loadJobs();
          } catch (err) {
            if (container.isConnected) showToast({ type: 'error', title: 'Retry failed', message: err?.message || String(err) });
          }
        }, id));
      });
      jobs.querySelectorAll('[data-approve]:not([data-wired])').forEach((b) => {
        b.dataset.wired = '1';
        const id = b.dataset.approve;
        b.disabled = activeRequests.has(id);
        b.addEventListener('click', () => submit(b, async () => {
          try {
            await apiPost(`/media-jobs/${encodeURIComponent(id)}/approve`, {});
            if (!container.isConnected) return;
            showToast({ type: 'success', title: 'Approved — it continues' });
            // SG-0010: the approved job keeps running — watch it until
            // a terminal state, as after create.
            if (!watchedJobs.has(id)) { watchedJobs.add(id); syncPendingMarker(); watchPipelineJob(id); }
          
            await loadJobs();
          } catch (err) {
            if (container.isConnected) showToast({ type: 'error', title: 'Approve failed', message: err?.message || String(err) });
          }
        }, id));
      });
      jobs.querySelectorAll('[data-cancel-job]:not([data-wired])').forEach((b) => {
        b.dataset.wired = '1';
        const id = b.dataset.cancelJob;
        b.addEventListener('click', () => submit(b, async () => {
          try {
            await apiPost(`/media-jobs/${encodeURIComponent(id)}/cancel`, {});
            showToast({ type: 'success', title: 'Cancelling the job' });
            await loadJobs();
          } catch (err) {
            showToast({ type: 'error', title: 'Could not cancel the job',
              message: err?.message || String(err) });
          }
        }, id));
      });
      jobs.querySelectorAll('[data-delete-job]:not([data-wired])').forEach((b) => {
        b.dataset.wired = '1';
        const id = b.dataset.deleteJob;
        b.addEventListener('click', async () => {
          if (b.disabled) return;
          // RAS-D: guard before the confirm — a double-click
          // opened two confirms and deleted twice.
          b.disabled = true;
          const approved = await showConfirmDialog({
            title: 'Delete this from the gallery?',
            message: 'You can undo this straight after deleting. The result file stays on this computer; only this gallery card goes.',
            confirmLabel: 'Delete',
          });
          if (!approved) { b.disabled = false; return; }
          try {
            const deleted = await (await apiFetch(
              `/media-jobs/${encodeURIComponent(id)}`,
              { method: 'DELETE' })).json().catch(() => ({}));
            showToast({ type: 'success', title: 'Deleted from the gallery',
            ...(deleted.undo_journal_id ? {} : { message: 'It was too large to keep an undo copy.' }),
              ...(deleted.undo_journal_id ? { action: { label: 'Undo', run: async () => {
                try {
                  const result = await (await apiFetch(
                    `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                    { method: 'POST', headers: { 'Content-Type': 'application/json' },
                      body: '{}' })).json();
                  showToast({ type: 'success', title: 'Undone',
                    message: result.message || '' });
                  await loadJobs();
                } catch (err) {
                  showToast({ type: 'error', title: 'Could not undo',
                    message: err?.message });
                }
              } } } : {}) });
            await loadJobs();
          } catch (err) {
            showToast({ type: 'error', title: 'Delete failed',
              message: err?.message || String(err) });
            b.disabled = false;
          }
        });
      });
    } catch {
      if (!container.isConnected || revision !== listRevision) return;
      if (append) {
        const pagerEl = container.querySelector('[data-studio-pager]');
        if (pagerEl) {
          pagerEl.innerHTML = '<p class="settings-hint" role="status">Could not load more — the creations above are still here. '
            + '<button class="btn-secondary btn-sm" type="button" data-studio-load-more aria-label="Try again to load more creations">Try again</button></p>';
          pagerEl.querySelector('[data-studio-load-more]')
            ?.addEventListener('click', () => void loadJobs(true));
        }
        return;
      }
      // P41-UI34 (P40-UI33 leftover): never wipe shown jobs on a
      // failed refresh — keep them, labelled, with retry in place.
      const note = document.createElement('p');
      note.className = 'settings-hint';
      note.dataset.studioJobsNote = '';
      note.textContent = jobs.dataset.hasJobs
        ? 'Could not refresh — the jobs below may be out of date. '
        : 'Could not load your creations. ';
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.setAttribute('data-studio-jobs-retry', '');
      retry.textContent = 'Try again';
      retry.addEventListener('click', () => void loadJobs());
      note.appendChild(retry);
      jobs.querySelector('[data-studio-jobs-note]')?.remove();
      if (jobs.dataset.hasJobs) jobs.prepend(note);
      else jobs.replaceChildren(note);
    } finally {
      delete jobs.dataset.loadingMore;
    }
  }


  // P8-MEDIA-1: video/music generation panel.
  const genStatus = select('#genStatus');
  const genResult = select('#genResult');
  // P41-UI34: typed generation words warn on tab close like the other
  // studio forms (P40-UI33 leftover). The provider key is never part
  // of the draft snapshot.
  const genSection = genResult.closest('section');
  const genDraftFields = ['#genKind', '#genPrompt', '#genLyrics', '#genModel', '#genBaseUrl']
    .map((id) => select(id));
  const readGenDraft = () => JSON.stringify(genDraftFields.map((f) => f.value));
  let savedGenDraft = readGenDraft();
  const syncGenDraft = () => setWorkspaceDraftStatus(genSection, readGenDraft() !== savedGenDraft);
  // RAP-D: words edited after the result landed never gained
  // the earlier-words note (only edits during the run were
  // named, at landing). Keep the result's draft and refresh
  // the note on every later edit; editing back clears it.
  let genResultDraft = null;
  const syncGenStaleNote = () => {
    if (genResultDraft === null) return;
    const note = genResult.querySelector('[data-gen-stale-note]');
    if (readGenDraft() !== genResultDraft) {
      if (!note) {
        const el = document.createElement('p');
        el.className = 'settings-hint';
        el.dataset.genStaleNote = '';
        el.textContent = 'This is for the earlier words — your newer edits were not included. Generate again for the words now on screen.';
        genResult.prepend(el);
      }
    } else if (note) note.remove();
  };
  genSection.addEventListener('input', () => {
    syncGenDraft(); syncGenStaleNote();
  });
  genSection.addEventListener('change', () => {
    syncGenDraft(); syncGenStaleNote();
  });
  void apiFetch('/media-gen/status').then((r) => r.json()).then((st) => {
    if (!container.isConnected) return;
    const line = (label, v) => v?.configured
      ? `${label}: ready (${v.provider_host}${v.model ? `, ${v.model}` : ''}).`
      : `${label}: not configured on the server — enter your provider base URL and key below.`;
    genStatus.textContent = `${line('Video', st.video)} ${line('Music', st.music)}`;
  }).catch(() => { if (container.isConnected) genStatus.textContent = 'Could not check generation setup.'; });

  select('#genKind').addEventListener('change', (event) => {
    select('#genLyrics').hidden = event.target.value !== 'music';
  });
  select('#genCreate').addEventListener('click', async () => {
    const kind = select('#genKind').value;
    const prompt = select('#genPrompt').value.trim();
    if (!prompt) { showToast({ type: 'info', title: 'Describe what to generate first' }); markInvalid(select('#genPrompt')); return; }
    // RX-B: over-long fields met a generic server refusal.
    const tooLong = [
      ['#genPrompt', prompt, 2000, 'The description'],
      ['#genLyrics', select('#genLyrics').value.trim(), 8000, 'The lyrics'],
      ['#genModel', select('#genModel').value.trim(), 200, 'The model name'],
      ['#genBaseUrl', select('#genBaseUrl').value.trim(), 500, 'The service address'],
    ].find(([, value, limit]) => value.length > limit);
    if (tooLong) {
      const [field, value, limit, label] = tooLong;
      showToast({ type: 'info', title: `${label} is too long`,
        message: `It can be up to ${limit.toLocaleString()} characters — this is ${value.length.toLocaleString()}. Shorten it, then generate. Nothing was sent.` });
      markInvalid(select(field));
      return;
    }
    const btn = select('#genCreate');
    if (btn.disabled) return;
    btn.disabled = true;
    genResultDraft = null;
    const submittedGenDraft = readGenDraft();
    const submittedPrompt = prompt;
    container.setAttribute('data-workspace-pending-action', '');
    genResult.innerHTML = '<p class="settings-hint">Sending to your provider…</p>';
    try {
      const res = await apiPost('/media-jobs', {
        kind, prompt,
        lyrics: kind === 'music' ? (select('#genLyrics').value.trim() || undefined) : undefined,
        model: select('#genModel').value.trim() || undefined,
        provider_base_url: select('#genBaseUrl').value.trim() || undefined,
        api_key: select('#genKey').value.trim() || undefined,
      });
      const job = await res.json();
      if (!job.id) throw new Error('The provider job could not be started. Nothing was generated.');
      select('#genKey').value = '';
      savedGenDraft = submittedGenDraft;
      syncGenDraft();
      let genPollDelay = 3000;
      let genEtag = null; // FIX48-D: conditional poll (media/motion parity)
      const poll = async () => {
        if (!container.isConnected) return;
        if (document.hidden) { setTimeout(poll, genPollDelay); return; }
        try {
          const res = await apiFetch(`/media-jobs/${encodeURIComponent(job.id)}`, {
            headers: genEtag ? { 'X-Sangam-If-None-Match': genEtag } : {},
          });
          if (res.status === 304) {
            // Unchanged job: 0 B body, no DOM rewrite, same cadence.
            genPollDelay = 3000;
            setTimeout(poll, genPollDelay);
            return;
          }
          genEtag = res.headers.get('etag') || genEtag;
          const data = await res.json();
          const r = data.result || {};
          if (data.status === 'succeeded' && !r.media_id) {
            // Round W-C: finished with nothing to play polled
            // forever saying "Generating … done".
            genResult.innerHTML = '<p class="settings-hint">That finished, but Sangam has no file to show for it. Nothing more is coming — try generating again.</p>';
            btn.disabled = false;
            container.removeAttribute('data-workspace-pending-action');
            return;
          }
          if (data.status === 'succeeded' && r.media_id) {
            // RAG-D: an error/empty file reply became a broken
            // player plus a download of the error itself.
            const fileRes = await apiFetch(`/media/${encodeURIComponent(r.media_id)}`);
            const blob = fileRes.ok ? await fileRes.blob() : null;
            // RAV-D: a 200 error page became the player and
            // its download, like an empty reply beside it.
            if (!blob || blob.size === 0
                || blob.type.startsWith('text/html')
                || blob.type.startsWith('application/json')
                || blob.type.startsWith('application/problem+json')
                || blob.type.startsWith('application/problem+xml')
                || blob.type.startsWith('application/xhtml+xml')
                || blob.type.startsWith('application/xml')
                || blob.type.startsWith('text/xml')
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || /\+xml(;|$)/.test(blob.type)) {
              genResult.innerHTML = '<p class="settings-hint">That finished, but the file came back as an error page or could not be fetched from Sangam, so there is nothing to play or download yet. Try generating again.</p>';
              btn.disabled = false;
              container.removeAttribute('data-workspace-pending-action');
              return;
            }
            const url = URL.createObjectURL(blob);
            // RAO-D: generation takes minutes and the words/kind
            // stay live; a result for the earlier words stood as
            // current, and its download landed in silence.
            const genStale = () => readGenDraft() !== submittedGenDraft;
            genResultDraft = submittedGenDraft;
            // RAW-D: every generation downloaded under the
            // same generated-video/music name, so two files
            // landed indistinguishable. Carry the submitted
            // prompt's own letters, like poster/podcast.
            const genBase = submittedPrompt
              .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
              .replace(/^-+|-+$/g, '').slice(0, 60)
              .replace(/-+$/, '') || `generated-${kind}`;
            const genName = `${genBase}.${kind === 'video' ? 'mp4' : 'mp3'}`;
            genResult.innerHTML = (kind === 'video'
                ? `<video class="media-result-video" controls src="${url}" aria-label="Your generated video"></video>`
                : `<audio class="media-result-audio" controls src="${url}" aria-label="Your generated music"></audio>`)
              + `<br><a class="media-download-link" href="${url}" download="${genName}">Download ${kind === 'video' ? 'video' : 'music'}</a>`;
            genResult.querySelector('.media-download-link')
              ?.addEventListener('click', () => showToast({
                type: 'success',
                title: `Downloaded ${genName}`,
                message: genStale()
                  ? 'It holds the earlier words or picks — generate again '
                    + 'for the words now on screen.'
                  : undefined,
              }));
            syncGenStaleNote();
            btn.disabled = false;
            container.removeAttribute('data-workspace-pending-action');
            return;
          }
          if (['failed', 'cancelled'].includes(data.status)) {
            genResult.innerHTML = `<p class="settings-hint">${escapeHtml(data.error || 'Generation did not finish.')}</p>`;
            btn.disabled = false;
            container.removeAttribute('data-workspace-pending-action');
            return;
          }
          const pct = typeof r.provider_progress === 'number'
            ? ` (${Math.round(r.provider_progress)}%)` : '';
          genResult.innerHTML = `<p class="settings-hint">Generating at your provider — ${escapeHtml(statusLabel(data.status).toLowerCase())}${pct}. This can take minutes.</p>`;
          genPollDelay = 3000;
          setTimeout(poll, genPollDelay);
        } catch {
          // Named, not silent: the job may still be running.
          genResult.innerHTML = '<p class="settings-hint">Still checking on your generation — the connection hiccuped, trying again. The job keeps running at your provider.</p>';
          genPollDelay = Math.min(15000, genPollDelay * 2);
          setTimeout(poll, genPollDelay);
        }
      };
      void poll();
    } catch (err) {
      genResult.innerHTML = `<p class="settings-hint">${escapeHtml(err?.message || String(err))}</p>`;
      btn.disabled = false;
      container.removeAttribute('data-workspace-pending-action');
    }
  });

  await loadJobs();
  // P7-17: multi-speaker podcast studio section.
  try {
    const { renderPodcastSection } = await import('../polish/polish.js');
    if (container.isConnected) await renderPodcastSection(container);
  } catch { /* studio stays usable without it */ }
}
