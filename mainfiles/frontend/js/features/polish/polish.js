/**
 * P7-17 polish cluster UI:
 * - Search entry: `/?q=…&focus=…` (browser search-engine / OpenSearch
 *   landing) opens a focused-search overlay with focus-preset chips,
 *   web results and a media lane.
 * - Group chat section: participants with speaking order, turn-taking,
 *   per-speaker redo.
 * - Podcast studio section: 1-4 speakers, episode profile, editable
 *   script, honest TTS lane status, per-line + whole-episode render.
 */
import { apiFetch, apiGet, apiPatch, apiPost } from '../../shared/http.js';
import { escapeHtml, webLink } from '../../shared/utils.js';
import { trapFocus } from '../../shared/focus_trap.js';

console.log('[Module] polish/polish.js loaded');

const FOCI = ['all', 'academic', 'news', 'code', 'docs', 'discussion', 'images', 'videos'];

// ------------------------------------------------------------------ search
export function initSearchEntry() {
  const params = new URLSearchParams(window.location.search);
  const q = (params.get('q') || '').trim();
  if (!q) return;
  void openSearchOverlay(q, FOCI.includes(params.get('focus')) ? params.get('focus') : 'all');
}

async function openSearchOverlay(query, focus) {
  document.querySelector('[data-search-overlay]')?.remove();
  const overlay = document.createElement('div');
  overlay.className = 'auth-overlay';
  overlay.dataset.searchOverlay = '';
  overlay.innerHTML = `
    <div class="auth-card search-overlay-card" role="dialog" aria-modal="true" aria-label="Search results">
      <div class="search-overlay-row">
        <input class="provider-key-input" data-search-q value="${escapeHtml(query)}"
               aria-label="Search query" aria-describedby="searchOverlayStatus">
        <button class="btn-primary btn-sm" type="button" data-search-go>Search</button>
        <button class="btn-secondary btn-sm" type="button" data-search-close>Close</button>
      </div>
      <div data-search-foci role="group" aria-label="Focus preset" class="search-overlay-foci">
        ${FOCI.map((f) => `<button type="button" class="btn-secondary btn-sm"
          data-focus="${f}" aria-pressed="${f === focus}">${f}</button>`).join(' ')}
      </div>
      <p role="status" id="searchOverlayStatus" data-search-status>Searching…</p>
      <button class="btn-secondary btn-sm" type="button" data-search-retry hidden>Try again</button>
      <section aria-label="Media results" data-search-media></section>
      <section aria-label="Web results" data-search-results></section>
    </div>`;
  document.body.appendChild(overlay);
  const input = overlay.querySelector('[data-search-q]');
  const status = overlay.querySelector('[data-search-status]');
  const mediaBox = overlay.querySelector('[data-search-media]');
  const resultsBox = overlay.querySelector('[data-search-results]');
  let currentFocus = focus;
  let runSeq = 0;
  const retry = overlay.querySelector('[data-search-retry]');
  // P23-UI16: aria-modal keeps its promise — Tab stays inside and
  // closing returns focus to wherever the person was.
  const releaseTrap = trapFocus(overlay);
  let closed = false;
  const close = () => {
    if (closed) return;
    closed = true;
    releaseTrap();
    overlay.remove();
    const url = new URL(window.location.href);
    url.searchParams.delete('q');
    url.searchParams.delete('focus');
    window.history.replaceState({}, '', url);
  };
  overlay.querySelector('[data-search-close]').addEventListener('click', close);
  overlay.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
  });

  async function run() {
    const q = input.value.trim();
    if (!q) {
      // Was a silent return leaving stale results/status behind.
      status.textContent = 'Type something to search for.';
      input.setAttribute('aria-invalid', 'true');
      input.focus();
      return;
    }
    input.removeAttribute('aria-invalid');
    retry.hidden = true;
    const seq = ++runSeq;
    status.textContent = 'Searching…';
    mediaBox.replaceChildren();
    resultsBox.replaceChildren();
    try {
      const data = await (await apiGet(
        `/search?q=${encodeURIComponent(q)}&focus=${currentFocus}`)).json();
      if (!overlay.isConnected || seq !== runSeq) return;
      status.textContent = `${data.results.length} web result(s) · focus ${data.focus_label}`
        + (data.effective_query !== data.query ? ` · searched: ${data.effective_query}` : '')
        + ` · provider ${data.provider}`;
      const media = Array.isArray(data.media) ? data.media : [];
      const mediaTitle = document.createElement('h4');
      mediaTitle.textContent = 'Media';
      mediaBox.appendChild(mediaTitle);
      if (!media.length) {
        const note = document.createElement('p');
        note.className = 'settings-hint';
        note.textContent = data.media_status || 'No media results.';
        mediaBox.appendChild(note);
      } else {
        const grid = document.createElement('div');
        grid.className = 'search-media-grid';
        for (const item of media) {
          const href = webLink(item.url);
          const card = document.createElement(href ? 'a' : 'div');
          if (href) { card.href = href; card.target = '_blank'; card.rel = 'noopener noreferrer'; }
          const imgSrc = webLink(item.media_url || '');
          if (imgSrc && item.kind === 'image') {
            const img = document.createElement('img');
            img.src = imgSrc; img.alt = item.title || ''; img.loading = 'lazy';
            card.appendChild(img);
          }
          const label = document.createElement('span');
          label.textContent = `${item.kind === 'video' ? '▶ ' : ''}${item.title || item.url}`;
          card.appendChild(label);
          grid.appendChild(card);
        }
        mediaBox.appendChild(grid);
      }
      const list = document.createElement('ul');
      for (const item of data.results) {
        const li = document.createElement('li');
        const href = webLink(item.url);
        if (href) {
          const a = document.createElement('a');
          a.href = href; a.target = '_blank'; a.rel = 'noopener noreferrer';
          a.textContent = item.title || item.url;
          li.appendChild(a);
        } else {
          const strong = document.createElement('strong');
          strong.textContent = item.title || item.url;
          li.appendChild(strong);
        }
        const snippet = document.createElement('p');
        snippet.textContent = item.snippet || '';
        li.appendChild(snippet);
        list.appendChild(li);
      }
      resultsBox.appendChild(list);
    } catch (error) {
      if (overlay.isConnected && seq === runSeq) {
        status.textContent = `Search failed. ${error.message}`;
        retry.hidden = false;
      }
    }
  }
  overlay.querySelector('[data-search-go]').addEventListener('click', run);
  retry.addEventListener('click', run);
  input.addEventListener('input', () => input.removeAttribute('aria-invalid'));
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') void run(); });
  for (const chip of overlay.querySelectorAll('[data-focus]')) {
    chip.addEventListener('click', () => {
      currentFocus = chip.dataset.focus;
      for (const c of overlay.querySelectorAll('[data-focus]')) {
        c.setAttribute('aria-pressed', String(c === chip));
      }
      void run();
    });
  }
  input.focus();
  await run();
}

// -------------------------------------------------------------- group chat
export async function renderGroupChatSection(container) {
  const wrap = document.createElement('section');
  wrap.className = 'sg-panel';
  wrap.setAttribute('aria-label', 'Group chat');
  wrap.innerHTML = `
    <div class="sg-panel-head"><h4 class="sg-panel-title">Group chat</h4></div>
    <p class="settings-hint">Several models in one conversation. They reply in the
      speaking order you pick, each seeing what the others said. Redo any single
      speaker without restarting the round.</p>
    <label>Title <input class="provider-key-input" data-gc-title value="Group chat"></label>
    <label>Participants (one per line: Name | model | persona)
      <textarea class="provider-key-input" rows="3" data-gc-participants
        placeholder="Ada | mock::smoke-test | sceptical engineer&#10;Ben | mock::smoke-test | optimist"></textarea></label>
    <label>Speaking order
      <select class="provider-key-input" data-gc-order>
        <option value="sequential">In listed order</option>
        <option value="reverse">Reverse order</option>
        <option value="rotating_start">Rotating first speaker</option>
      </select></label>
    <button class="btn-secondary btn-sm" type="button" data-gc-create>Create group</button>
    <label>Your groups <select class="provider-key-input" data-gc-list></select></label>
    <div data-gc-transcript aria-live="polite"></div>
    <label>Message <textarea class="provider-key-input" rows="2" data-gc-input></textarea></label>
    <button class="btn-secondary btn-sm" type="button" data-gc-send>Send to group</button>
    <p role="status" data-gc-status></p>`;
  container.appendChild(wrap);
  const status = wrap.querySelector('[data-gc-status]');
  const list = wrap.querySelector('[data-gc-list]');
  const transcript = wrap.querySelector('[data-gc-transcript]');
  let current = null;

  function renderTranscript(group) {
    current = group;
    transcript.replaceChildren();
    const head = document.createElement('p');
    head.className = 'settings-hint';
    head.textContent = `Order: ${group.order_mode} · `
      + group.participants.map((p) => `${p.name} (${p.model})`).join(' → ');
    transcript.appendChild(head);
    for (const msg of group.messages || []) {
      const row = document.createElement('div');
      const who = document.createElement('strong');
      who.textContent = msg.speaker_name;
      const body = document.createElement('p');
      body.textContent = msg.content;
      row.append(who, body);
      if (msg.speaker_id !== 'user') {
        const redo = document.createElement('button');
        redo.type = 'button';
        redo.className = 'btn-secondary btn-sm';
        redo.textContent = `Redo ${msg.speaker_name}`;
        redo.addEventListener('click', async () => {
          status.textContent = `Redoing ${msg.speaker_name}…`;
          try {
            await apiPost(`/group-chats/${group.id}/messages/${msg.id}/redo`, {});
            await loadGroup(group.id);
            status.textContent = 'Reply redone; the previous version is kept in its history.';
          } catch (error) { status.textContent = `Redo failed. ${error.message}`; }
        });
        row.appendChild(redo);
        if (msg.versions?.length) {
          const note = document.createElement('span');
          note.className = 'settings-hint';
          note.textContent = ` (${msg.versions.length} earlier version(s) kept)`;
          row.appendChild(note);
        }
      }
      transcript.appendChild(row);
    }
  }

  async function loadGroup(id) {
    if (!id) return;
    const group = await (await apiGet(`/group-chats/${encodeURIComponent(id)}`)).json();
    if (wrap.isConnected) renderTranscript(group);
  }
  async function refreshList(selectId) {
    const data = await (await apiGet('/group-chats')).json();
    if (!wrap.isConnected) return;
    list.replaceChildren(...(data.group_chats || []).map((g) => {
      const option = document.createElement('option');
      option.value = g.id;
      option.textContent = g.title;
      return option;
    }));
    const target = selectId || list.value;
    if (target) { list.value = target; await loadGroup(target); }
  }
  list.addEventListener('change', () => void loadGroup(list.value));
  wrap.querySelector('[data-gc-create]').addEventListener('click', async () => {
    const participants = wrap.querySelector('[data-gc-participants]').value
      .split('\n').map((line) => line.split('|').map((s) => s.trim()))
      .filter((parts) => parts[0])
      .map(([name, model, persona]) => ({ name, model: model || '', system_prompt: persona || '' }));
    try {
      const group = await (await apiPost('/group-chats', {
        title: wrap.querySelector('[data-gc-title]').value,
        participants,
        order_mode: wrap.querySelector('[data-gc-order]').value,
      })).json();
      status.textContent = 'Group created.';
      await refreshList(group.id);
    } catch (error) { status.textContent = `Could not create group. ${error.message}`; }
  });
  wrap.querySelector('[data-gc-send]').addEventListener('click', async () => {
    if (!current) { status.textContent = 'Create or pick a group first.'; return; }
    const input = wrap.querySelector('[data-gc-input]');
    status.textContent = 'Speakers are replying in order…';
    try {
      const result = await (await apiPost(`/group-chats/${current.id}/turn`,
        { content: input.value })).json();
      input.value = '';
      await loadGroup(current.id);
      status.textContent = result.failures?.length
        ? `Done, with failures: ${result.failures.map((f) => `${f.speaker_name} (${f.error})`).join('; ')}`
        : 'All speakers replied.';
    } catch (error) { status.textContent = `Send failed. ${error.message}`; }
  });
  try { await refreshList(); } catch { status.textContent = 'Could not load group chats.'; }
}

// ----------------------------------------------------------------- podcast
export async function renderPodcastSection(container) {
  const wrap = document.createElement('section');
  wrap.className = 'sg-panel';
  wrap.setAttribute('aria-label', 'Podcast studio');
  wrap.innerHTML = `
    <div class="sg-panel-head"><h4 class="sg-panel-title">Podcast studio</h4></div>
    <p class="settings-hint" data-pod-tts>Checking the voice lane…</p>
    <label>Title <input class="provider-key-input" data-pod-title value="My episode"></label>
    <label>Topic <input class="provider-key-input" data-pod-topic></label>
    <label>Source material (optional)
      <textarea class="provider-key-input" rows="3" data-pod-source></textarea></label>
    <label>Episode profile
      <select class="provider-key-input" data-pod-profile>
        <option value="explainer">Explainer</option><option value="interview">Interview</option>
        <option value="debate">Debate</option><option value="story">Story</option>
        <option value="news_brief">News brief</option><option value="custom">Custom</option>
      </select></label>
    <label>Length (minutes) <input class="provider-key-input" type="number" min="1" max="60"
      value="5" data-pod-length></label>
    <label>Speakers, 1-4 (one per line: Name | role | voice | personality)
      <textarea class="provider-key-input" rows="3" data-pod-speakers
        placeholder="Host | host |  | curious&#10;Guest | expert |  | precise"></textarea></label>
    <button class="btn-secondary btn-sm" type="button" data-pod-create>Create episode</button>
    <label>Your episodes <select class="provider-key-input" data-pod-list></select></label>
    <label>Script model <input class="provider-key-input" data-pod-model
      placeholder="model id (blank = extractive fallback, labelled)"></label>
    <button class="btn-secondary btn-sm" type="button" data-pod-generate>Generate script</button>
    <label>Script (one line per turn: Name: text — edit freely, then save)
      <textarea class="provider-key-input" rows="10" data-pod-script></textarea></label>
    <button class="btn-secondary btn-sm" type="button" data-pod-save-script>Save script</button>
    <label>Music bed <select class="provider-key-input" data-pod-bed>
      <option value="none">None</option><option value="calm">Calm pad</option>
      <option value="bright">Bright pad</option></select></label>
    <label>Format <select class="provider-key-input" data-pod-format>
      <option value="wav">WAV</option><option value="mp3">MP3 (needs ffmpeg)</option>
      </select></label>
    <button class="btn-secondary btn-sm" type="button" data-pod-render>Render episode audio</button>
    <div data-pod-audio></div>
    <p role="status" data-pod-status></p>`;
  container.appendChild(wrap);
  const status = wrap.querySelector('[data-pod-status]');
  const list = wrap.querySelector('[data-pod-list]');
  const scriptBox = wrap.querySelector('[data-pod-script]');
  let current = null;

  function showEpisode(ep) {
    current = ep;
    scriptBox.value = (ep.script || []).map((l) => `${l.speaker}: ${l.text}`).join('\n');
    status.textContent = ep.script?.length
      ? `Script: ${ep.script.length} line(s), source ${ep.script_source || 'manual'}, status ${ep.status}.`
      : 'No script yet — generate one or write lines above and save.';
  }
  async function loadEpisode(id) {
    if (!id) return;
    const ep = await (await apiGet(`/podcasts/${encodeURIComponent(id)}`)).json();
    if (wrap.isConnected) showEpisode(ep);
  }
  async function refreshList(selectId) {
    const data = await (await apiGet('/podcasts')).json();
    if (!wrap.isConnected) return;
    list.replaceChildren(...(data.episodes || []).map((ep) => {
      const option = document.createElement('option');
      option.value = ep.id;
      option.textContent = ep.title;
      return option;
    }));
    const target = selectId || list.value;
    if (target) { list.value = target; await loadEpisode(target); }
  }
  list.addEventListener('change', () => void loadEpisode(list.value));
  wrap.querySelector('[data-pod-create]').addEventListener('click', async () => {
    const speakers = wrap.querySelector('[data-pod-speakers]').value
      .split('\n').map((line) => line.split('|').map((s) => s.trim()))
      .filter((parts) => parts[0])
      .map(([name, role, voice, personality]) => ({
        name, role: role || '', voice: voice || '', personality: personality || '' }));
    try {
      const ep = await (await apiPost('/podcasts', {
        title: wrap.querySelector('[data-pod-title]').value,
        topic: wrap.querySelector('[data-pod-topic]').value,
        source_text: wrap.querySelector('[data-pod-source]').value,
        profile: {
          preset: wrap.querySelector('[data-pod-profile]').value,
          length_minutes: Number(wrap.querySelector('[data-pod-length]').value || 5),
        },
        speakers,
      })).json();
      status.textContent = 'Episode created.';
      await refreshList(ep.id);
    } catch (error) { status.textContent = `Could not create episode. ${error.message}`; }
  });
  wrap.querySelector('[data-pod-generate]').addEventListener('click', async () => {
    if (!current) { status.textContent = 'Create or pick an episode first.'; return; }
    status.textContent = 'Writing the script…';
    try {
      const result = await (await apiPost(`/podcasts/${current.id}/script/generate`,
        { model: wrap.querySelector('[data-pod-model]').value.trim() })).json();
      showEpisode(result.episode);
      if (result.model_error) {
        status.textContent += ` Model failed (${result.model_error}); extractive fallback used and labelled.`;
      }
    } catch (error) { status.textContent = `Script generation failed. ${error.message}`; }
  });
  wrap.querySelector('[data-pod-save-script]').addEventListener('click', async () => {
    if (!current) { status.textContent = 'Create or pick an episode first.'; return; }
    const script = scriptBox.value.split('\n')
      .map((line) => line.match(/^\s*([^:]{1,60}):\s*(.+)$/))
      .filter(Boolean)
      .map((m) => ({ speaker: m[1].trim(), text: m[2].trim() }));
    try {
      const ep = await (await apiPatch(`/podcasts/${current.id}`, { script })).json();
      showEpisode(ep);
      status.textContent = 'Script saved.';
    } catch (error) { status.textContent = `Could not save script. ${error.message}`; }
  });
  wrap.querySelector('[data-pod-render]').addEventListener('click', async () => {
    if (!current) { status.textContent = 'Create or pick an episode first.'; return; }
    status.textContent = 'Rendering audio…';
    try {
      const response = await apiFetch(`/podcasts/${current.id}/render`, { method: 'POST',
        body: JSON.stringify({ music_bed: wrap.querySelector('[data-pod-bed]').value,
          format: wrap.querySelector('[data-pod-format]').value }) });
      const blob = await response.blob();
      const audio = document.createElement('audio');
      audio.controls = true;
      audio.src = URL.createObjectURL(blob);
      wrap.querySelector('[data-pod-audio]').replaceChildren(audio);
      status.textContent = 'Episode rendered.';
    } catch (error) {
      status.textContent = `Render failed honestly: ${error.message} The script is unchanged.`;
    }
  });
  try {
    const data = await (await apiGet('/podcasts/profiles')).json();
    const tts = data.tts || {};
    wrap.querySelector('[data-pod-tts]').textContent = tts.available
      ? `Voice lane ready: ${tts.engine}${tts.voices?.length ? ` · voices: ${tts.voices.map((v) => v.id).join(', ')}` : ''}`
      : `Voice lane unavailable: ${tts.detail || 'no TTS engine'} Scripts still work.`;
    await refreshList();
  } catch { status.textContent = 'Could not load the podcast studio.'; }
}
