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
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';

console.log('[Module] media/studio.js loaded');

export async function renderStudioSection(container) {
  container.innerHTML = `
    <div class="studio-panel sg-lane">
      <section class="sg-panel sg-prompt-panel" aria-labelledby="studioJobsTitle">
      <div class="sg-panel-head"><h3 class="sg-panel-title" id="studioJobsTitle">New pipeline job</h3></div>
      <textarea id="studioText" class="sg-prompt-box" rows="4" aria-label="Pipeline script or prompt"
        placeholder="Describe it — text to voice, an image prompt, or audiobook text…"></textarea>
      <div class="sg-prompt-row">
        <select id="studioKind" class="provider-key-input" aria-label="Pipeline job kind">
          <option value="tts">Voice a script</option>
          <option value="image">Image</option>
          <option value="audiobook">Audiobook</option>
        </select>
        <label class="kn-toggle"><input type="checkbox" id="studioCheckpoint">
          Pause for approval between steps</label>
        <button class="btn-primary" id="studioCreate">Create pipeline job</button>
      </div>
      <p class="settings-hint">Stages run in order. No voice cloning or face identity.</p>
      </section>
      <section class="sg-panel" aria-label="Pipeline gallery">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Gallery</h3></div>
        <div id="studioJobs" class="sg-gallery"><p class="settings-hint">No pipeline jobs yet — create one above.</p></div>
      </section>
      <details class="sg-panel sg-panel-collapse">
      <summary id="studioDiagramTitle">Diagram check</summary>
      <p class="settings-hint">Validate a typed diagram JSON, or check a layout grid.</p>
      <div class="studio-form">
        <textarea id="studioDiagram" class="create-ed-input" rows="3" aria-label="Diagram JSON"
          placeholder='{"schema_version": 1, "diagram_type": "erd", "meta": {"title": "…", "evidence": "illustrative"}, "tables": []}'></textarea>
        <button class="btn-secondary btn-sm" id="studioValidate">Validate diagram</button>
        <pre id="studioValidateOut" class="settings-hint" role="status"></pre>
      </div>
      </details>
      <details class="sg-panel sg-panel-collapse">
      <summary id="studioDubTitle">Subtitles for video</summary>
      <p class="settings-hint">Fit a script onto timed segments; exports SRT, VTT and ASS. Timings are never invented.</p>
      <div class="studio-form">
        <textarea id="studioDub" class="create-ed-input" rows="3" aria-label="Timed subtitle segments and script"
          placeholder='{"segments": [{"start": 0, "end": 2.5, "text": "Hello"}], "script": "Hello"}'></textarea>
        <button class="btn-secondary btn-sm" id="studioDubBtn">Build subtitles</button>
        <div class="sg-prompt-row">
          <button class="btn-secondary btn-sm" type="button" data-subtitle-download="srt" disabled>Download .srt</button>
          <button class="btn-secondary btn-sm" type="button" data-subtitle-download="vtt" disabled>Download .vtt</button>
          <button class="btn-secondary btn-sm" type="button" data-subtitle-download="ass" disabled>Download .ass</button>
        </div>
        <pre id="studioDubOut" class="settings-hint" role="status"></pre>
      </div>
      </details>
      <section class="sg-panel" aria-labelledby="studioGenTitle">
      <div class="sg-panel-head"><h3 class="sg-panel-title" id="studioGenTitle">Make a video or music</h3></div>
      <p class="settings-hint" id="genStatus">Checking what is configured…</p>
      <textarea id="genPrompt" class="sg-prompt-box" rows="3" aria-label="What to generate"
        placeholder="Describe the video or track…"></textarea>
      <textarea id="genLyrics" class="create-ed-input" rows="2" aria-label="Lyrics (music only)"
        placeholder="Lyrics (music only, optional)"></textarea>
      <div class="sg-prompt-row">
        <select id="genKind" class="provider-key-input" aria-label="Generate video or music">
          <option value="video">Video</option>
          <option value="music">Music</option>
        </select>
        <input id="genModel" class="provider-key-input" type="text" aria-label="Provider model (optional)"
          placeholder="Model (optional)">
        <input id="genBaseUrl" class="provider-key-input" type="url" aria-label="Provider base URL (optional)"
          placeholder="Provider base URL (optional)">
        <input id="genKey" class="provider-key-input" type="password" autocomplete="off"
          aria-label="Your provider API key" placeholder="Your provider API key">
        <button class="btn-secondary" id="genCreate">Generate</button>
      </div>
      <p class="settings-hint">Your key is used for this job only and is never stored — so retrying a failed job needs the key entered again. Generation happens at your provider and can take minutes; the job keeps running if you leave this tab.</p>
      <div id="genResult" role="status"></div>
      </section>
    </div>`;

  const select = (id) => container.querySelector(id);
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
  const TERMINAL_PIPELINE_STATUSES = new Set(['succeeded', 'failed']);
  let listRevision = 0;

  function syncPendingMarker() {
    container.toggleAttribute(
      'data-workspace-pending-action',
      activeRequests.size > 0 || watchedJobs.size > 0,
    );
  }

  function watchPipelineJob(jobId) {
    // One watcher per job: the create/approve submit already adds the
    // id to watchedJobs before this starts polling.
    let approvalReloaded = false;
    const timer = setInterval(async () => {
      if (!container.isConnected) { clearInterval(timer); return; }
      try {
        const data = await (await apiFetch(`/media-jobs/${encodeURIComponent(jobId)}`)).json();
        if (!data || typeof data.status !== 'string') {
          // Cannot see a job status at all (e.g. a fixture list
          // response): treat as terminal so the marker cannot stick
          // forever. Nothing to announce without a status.
          clearInterval(timer);
          watchedJobs.delete(jobId);
          if (container.isConnected) { syncPendingMarker(); void loadJobs(); }
          return;
        }
        if (data.status === 'awaiting_approval' && !approvalReloaded) {
          // Paused for approval: not terminal — keep polling — but
          // re-render once so the Approve button is visible.
          approvalReloaded = true;
          if (container.isConnected) void loadJobs();
          return;
        }
        if (TERMINAL_PIPELINE_STATUSES.has(data.status)) {
          clearInterval(timer);
          watchedJobs.delete(jobId);
          if (container.isConnected) { syncPendingMarker(); void loadJobs(); }
        }
      } catch {
        // Transient poll failure: keep watching; the marker stays
        // until a later poll proves the job finished.
      }
    }, 2000);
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
      if (!text) throw new Error('Enter some text or a prompt first');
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
      showToast({ type: 'success', title: `Pipeline job ${data.id} created (${data.status})` });
      // SG-0010: the job keeps running after the 202 — watch it until
      // a terminal state so the tab's close warning survives submit.
      if (data.id) { watchedJobs.add(data.id); syncPendingMarker(); watchPipelineJob(data.id); }
      void loadJobs();
    },
  });

  const validation = select('#studioValidateOut');
  bindDraft({
    buttonId: '#studioValidate',
    read: () => diagramInput.value,
    onError: (message) => { validation.textContent = `Could not validate: ${message}`; },
    async run(source) {
      const res = await apiPost('/diagrams/validate', { diagram: JSON.parse(source) });
      const result = await res.json();
      validation.textContent = JSON.stringify(result, null, 2);
      return result.valid;
    },
  });

  const subtitles = select('#studioDubOut');
  // P15-CREATIVE: built subtitles download as real files (the panel
  // promised SRT/VTT/ASS export but only showed text, ASS hidden).
  let subtitleFiles = {};
  for (const btn of container.querySelectorAll('[data-subtitle-download]')) {
    btn.addEventListener('click', () => {
      const kind = btn.dataset.subtitleDownload;
      const text = subtitleFiles[kind];
      if (!text) return;
      const url = URL.createObjectURL(new Blob([text], { type: 'text/plain' }));
      const link = document.createElement('a');
      link.href = url; link.download = `subtitles.${kind}`; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
  bindDraft({
    buttonId: '#studioDubBtn',
    read: () => dubInput.value,
    onError: (message) => { subtitles.textContent = `Could not build subtitles: ${message}`; },
    async run(source) {
      const res = await apiPost('/voice/dub', JSON.parse(source));
      const data = await res.json();
      subtitleFiles = { srt: data.srt || '', vtt: data.vtt || '', ass: data.ass || '' };
      for (const btn of container.querySelectorAll('[data-subtitle-download]')) {
        btn.disabled = !subtitleFiles[btn.dataset.subtitleDownload];
      }
      subtitles.textContent = `SRT:\n${data.srt}\nVTT:\n${data.vtt}\nASS:\n${data.ass || ''}`;
    },
  });

  async function loadJobs() {
    const revision = ++listRevision;
    try {
      const data = await (await apiFetch('/media-jobs')).json();
      if (!container.isConnected || revision !== listRevision) return;
      const staged = (data.jobs || []).filter((j) => j.input && j.input.pipeline);
      if (!staged.length) {
        jobs.innerHTML = '<p class="settings-hint">No pipeline jobs yet — create one above.</p>';
        return;
      }
      jobs.innerHTML = staged.map((j) => `
      <article class="sg-card">
        <div class="sg-card-head"><strong>${escapeHtml(j.kind)}</strong>
          <span class="kn-chip">${escapeHtml(j.status)}</span></div>
        <div class="sg-card-body"><span class="settings-hint">Job ${escapeHtml(j.id)}</span>
        <details><summary>Stage detail</summary><pre class="settings-hint">${escapeHtml(JSON.stringify(j.result?.pipeline_state || {}, null, 2))}</pre></details></div>
        <div class="sg-card-foot">
        ${j.status === 'awaiting_approval'
          ? `<button class="btn-primary btn-sm" data-approve="${escapeHtml(j.id)}">Approve &amp; continue</button>`
          : ''}
        ${['failed', 'cancelled'].includes(j.status)
          ? `<button class="btn-secondary btn-sm" data-retry-job="${escapeHtml(j.id)}">Retry job</button>`
          : ''}
        </div>
      </article>`).join('');
      jobs.querySelectorAll('[data-retry-job]').forEach((b) => {
        const id = b.dataset.retryJob;
        b.disabled = activeRequests.has(id);
        b.addEventListener('click', () => submit(b, async () => {
          try {
            const data = await (await apiPost(`/media-jobs/${encodeURIComponent(id)}/retry`, {})).json();
            if (!container.isConnected) return;
            showToast({ type: 'success', title: `Pipeline job retried — new job ${data.id}` });
            // SG-0010: the retried job keeps running — watch it until
            // a terminal state, as after create.
            if (data.id && !watchedJobs.has(data.id)) {
              watchedJobs.add(data.id); syncPendingMarker(); watchPipelineJob(data.id);
            }
          
  // P8-MEDIA-1: video/music generation panel.
  const genStatus = select('#genStatus');
  const genResult = select('#genResult');
  void apiFetch('/media-gen/status').then((r) => r.json()).then((st) => {
    if (!container.isConnected) return;
    const line = (label, v) => v?.configured
      ? `${label}: ready (${v.provider_host}${v.model ? `, ${v.model}` : ''}).`
      : `${label}: not configured on the server — enter your provider base URL and key below.`;
    genStatus.textContent = `${line('Video', st.video)} ${line('Music', st.music)}`;
  }).catch(() => { if (container.isConnected) genStatus.textContent = 'Could not check generation setup.'; });

  select('#genCreate').addEventListener('click', async () => {
    const kind = select('#genKind').value;
    const prompt = select('#genPrompt').value.trim();
    if (!prompt) { showToast({ type: 'info', title: 'Describe what to generate first' }); return; }
    const btn = select('#genCreate');
    btn.disabled = true;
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
      select('#genKey').value = '';
      const poll = async () => {
        if (!container.isConnected) return;
        try {
          const data = await (await apiFetch(`/media-jobs/${encodeURIComponent(job.id)}`)).json();
          const r = data.result || {};
          if (data.status === 'succeeded' && r.media_id) {
            const blob = await (await apiFetch(`/media/${encodeURIComponent(r.media_id)}`)).blob();
            const url = URL.createObjectURL(blob);
            genResult.innerHTML = kind === 'video'
              ? `<video controls src="${url}" style="max-width:100%"></video>`
              : `<audio controls src="${url}"></audio>`;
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
          genResult.innerHTML = `<p class="settings-hint">Generating at your provider — ${escapeHtml(r.provider_status || data.status)}${pct}. This can take minutes.</p>`;
          setTimeout(poll, 3000);
        } catch {
          setTimeout(poll, 5000);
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
          } catch (err) {
            if (container.isConnected) showToast({ type: 'error', title: 'Retry failed', message: err?.message || String(err) });
          }
        }, id));
      });
      jobs.querySelectorAll('[data-approve]').forEach((b) => {
        const id = b.dataset.approve;
        b.disabled = activeRequests.has(id);
        b.addEventListener('click', () => submit(b, async () => {
          try {
            await apiPost(`/media-jobs/${encodeURIComponent(id)}/approve`, {});
            if (!container.isConnected) return;
            showToast({ type: 'success', title: 'Approved — pipeline continues' });
            // SG-0010: the approved job keeps running — watch it until
            // a terminal state, as after create.
            if (!watchedJobs.has(id)) { watchedJobs.add(id); syncPendingMarker(); watchPipelineJob(id); }
          
  // P8-MEDIA-1: video/music generation panel.
  const genStatus = select('#genStatus');
  const genResult = select('#genResult');
  void apiFetch('/media-gen/status').then((r) => r.json()).then((st) => {
    if (!container.isConnected) return;
    const line = (label, v) => v?.configured
      ? `${label}: ready (${v.provider_host}${v.model ? `, ${v.model}` : ''}).`
      : `${label}: not configured on the server — enter your provider base URL and key below.`;
    genStatus.textContent = `${line('Video', st.video)} ${line('Music', st.music)}`;
  }).catch(() => { if (container.isConnected) genStatus.textContent = 'Could not check generation setup.'; });

  select('#genCreate').addEventListener('click', async () => {
    const kind = select('#genKind').value;
    const prompt = select('#genPrompt').value.trim();
    if (!prompt) { showToast({ type: 'info', title: 'Describe what to generate first' }); return; }
    const btn = select('#genCreate');
    btn.disabled = true;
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
      select('#genKey').value = '';
      const poll = async () => {
        if (!container.isConnected) return;
        try {
          const data = await (await apiFetch(`/media-jobs/${encodeURIComponent(job.id)}`)).json();
          const r = data.result || {};
          if (data.status === 'succeeded' && r.media_id) {
            const blob = await (await apiFetch(`/media/${encodeURIComponent(r.media_id)}`)).blob();
            const url = URL.createObjectURL(blob);
            genResult.innerHTML = kind === 'video'
              ? `<video controls src="${url}" style="max-width:100%"></video>`
              : `<audio controls src="${url}"></audio>`;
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
          genResult.innerHTML = `<p class="settings-hint">Generating at your provider — ${escapeHtml(r.provider_status || data.status)}${pct}. This can take minutes.</p>`;
          setTimeout(poll, 3000);
        } catch {
          setTimeout(poll, 5000);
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
          } catch (err) {
            if (container.isConnected) showToast({ type: 'error', title: 'Approve failed', message: err?.message || String(err) });
          }
        }, id));
      });
    } catch {
      if (container.isConnected && revision === listRevision) {
        jobs.innerHTML = '<p class="settings-hint">Could not load pipeline jobs.</p>';
      }
    }
  }


  // P8-MEDIA-1: video/music generation panel.
  const genStatus = select('#genStatus');
  const genResult = select('#genResult');
  void apiFetch('/media-gen/status').then((r) => r.json()).then((st) => {
    if (!container.isConnected) return;
    const line = (label, v) => v?.configured
      ? `${label}: ready (${v.provider_host}${v.model ? `, ${v.model}` : ''}).`
      : `${label}: not configured on the server — enter your provider base URL and key below.`;
    genStatus.textContent = `${line('Video', st.video)} ${line('Music', st.music)}`;
  }).catch(() => { if (container.isConnected) genStatus.textContent = 'Could not check generation setup.'; });

  select('#genCreate').addEventListener('click', async () => {
    const kind = select('#genKind').value;
    const prompt = select('#genPrompt').value.trim();
    if (!prompt) { showToast({ type: 'info', title: 'Describe what to generate first' }); return; }
    const btn = select('#genCreate');
    btn.disabled = true;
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
      select('#genKey').value = '';
      const poll = async () => {
        if (!container.isConnected) return;
        try {
          const data = await (await apiFetch(`/media-jobs/${encodeURIComponent(job.id)}`)).json();
          const r = data.result || {};
          if (data.status === 'succeeded' && r.media_id) {
            const blob = await (await apiFetch(`/media/${encodeURIComponent(r.media_id)}`)).blob();
            const url = URL.createObjectURL(blob);
            genResult.innerHTML = kind === 'video'
              ? `<video controls src="${url}" style="max-width:100%"></video>`
              : `<audio controls src="${url}"></audio>`;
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
          genResult.innerHTML = `<p class="settings-hint">Generating at your provider — ${escapeHtml(r.provider_status || data.status)}${pct}. This can take minutes.</p>`;
          setTimeout(poll, 3000);
        } catch {
          setTimeout(poll, 5000);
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
