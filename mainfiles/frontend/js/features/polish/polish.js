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
import { escapeHtml, webLink, plural } from '../../shared/utils.js';
import { popOverlayHistory, pushOverlayHistory, trapFocus } from '../../shared/focus_trap.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import {
  readExtraDraft, saveExtraDraft, wireFormDraft,
} from '../../shared/inline_editor_back.js';


// Validation marks and focuses the blamed field (UI rounds 17-20).
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// One paid/creating action at a time per section: group send and
// redo run every speaker's model, podcast generate/render spend
// too — a double-click used to run (and bill) them twice.
function makeOnce() {
  let busy = false;
  return async (btn, run) => {
    if (busy || !btn || btn.disabled) return;
    busy = true;
    btn.disabled = true;
    try { await run(); } finally {
      busy = false;
      if (btn.isConnected) btn.disabled = false;
    }
  };
}

// P41-UI34: a failed load offers its retry in place, beside the words.
function retryStatus(status, message, retry) {
  status.textContent = `${message} `;
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'btn-secondary btn-sm';
  btn.textContent = 'Try again';
  btn.addEventListener('click', () => void retry());
  status.appendChild(btn);
}

// P42-AUTO-AGENT: one idempotency key per spend/create intent,
// scoped to the exact submitted content, kept while the outcome
// is unknown (lost response / still running) and rotated after a
// definitive answer, so a deliberate repeat is a new action.
const intentKeys = new Map();
function intentKey(scope) {
  if (!intentKeys.has(scope)) {
    intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return intentKeys.get(scope);
}
function settleIntent(scope, error) {
  if (!error || (error.status && error.status !== 409)) {
    intentKeys.delete(scope);
  }
}

const FOCI = ['all', 'academic', 'news', 'code', 'docs', 'discussion', 'images', 'videos'];
const FOCUS_LABELS = { all: 'All', academic: 'Academic', news: 'News',
  code: 'Code', docs: 'Documents', discussion: 'Discussion',
  images: 'Images', videos: 'Videos' };

// ------------------------------------------------------------------ search
export function initSearchEntry() {
  const params = new URLSearchParams(window.location.search);
  const q = (params.get('q') || '').trim();
  if (!q) return;
  void openSearchOverlay(q, FOCI.includes(params.get('focus')) ? params.get('focus') : 'all');
}

let closeSearchOverlay = null;
async function openSearchOverlay(query, focus) {
  closeSearchOverlay?.();
  document.querySelector('[data-search-overlay]')?.remove();
  const overlay = document.createElement('div');
  overlay.className = 'auth-overlay';
  overlay.dataset.searchOverlay = '';
  overlay.innerHTML = `
    <div class="auth-card search-overlay-card" role="dialog" aria-modal="true" aria-label="Search results">
      <div class="search-overlay-row">
        <input class="provider-key-input" data-search-q value="${escapeHtml(query)}"
               aria-label="Search query" aria-describedby="searchOverlayStatus">
        <button class="btn-primary btn-sm" type="button" data-search-go aria-label="Search again">Search</button>
        <button class="btn-secondary btn-sm" type="button" data-search-close>Close</button>
      </div>
      <div data-search-foci role="group" aria-label="Focus preset" class="search-overlay-foci">
        ${FOCI.map((f) => `<button type="button" class="btn-secondary btn-sm"
          data-focus="${f}" aria-pressed="${f === focus}">${FOCUS_LABELS[f]}</button>`).join(' ')}
      </div>
      <p role="status" id="searchOverlayStatus" data-search-status></p>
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
    if (closeSearchOverlay === close) closeSearchOverlay = null;
    popOverlayHistory(close);
    releaseTrap();
    overlay.remove();
    const url = new URL(window.location.href);
    url.searchParams.delete('q');
    url.searchParams.delete('focus');
    window.history.replaceState(window.history.state, '', url);
  };
  closeSearchOverlay = close;
  pushOverlayHistory(close);
  overlay.querySelector('[data-search-close]').addEventListener('click', close);
  overlay.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
  });

  async function run() {
    const q = input.value.trim();
    if (!q) {
      // Was a silent return leaving stale results/status behind.
      status.textContent = resultsBox.children.length
        ? 'Type something to search for. The results below are for the earlier search.'
        : 'Type something to search for.';
      input.setAttribute('aria-invalid', 'true');
      input.focus();
      return;
    }
    input.removeAttribute('aria-invalid');
    retry.hidden = true;
    const seq = ++runSeq;
    status.textContent = 'Searching…';
    // P41-UI34: earlier results stay until the new answer lands; a
    // failure labels them instead of blanking the screen.
    try {
      const data = await (await apiGet(
        `/search?q=${encodeURIComponent(q)}&focus=${currentFocus}`)).json();
      if (!overlay.isConnected || seq !== runSeq) return;
      status.textContent = `${plural(data.results.length, 'web result')} · ${data.focus_label}`
        + (data.effective_query !== data.query ? ` · searched: ${data.effective_query}` : '');
      mediaBox.replaceChildren();
      resultsBox.replaceChildren();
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
      if (!data.results.length) {
        const note = document.createElement('p');
        note.className = 'settings-hint';
        note.textContent = 'No web results for this search. Try different words, or choose All above.';
        resultsBox.appendChild(note);
      }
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
        status.textContent = resultsBox.children.length
          ? `Search failed. ${error.message} Below, showing the earlier results — they may be out of date.`
          : `Search failed. ${error.message}`;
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
  // SB-08: a ?q= link only fills the box. Nothing is searched
  // (nothing leaves this computer) until the person presses
  // Search or Enter themselves.
  status.textContent = 'A link filled this in. Nothing was searched yet — press Search to send this query to the web.';
  input.focus();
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
    <label>Your groups <select class="provider-key-input" data-gc-list><option value="">Loading your groups…</option></select></label>
    <div data-gc-transcript aria-live="polite"></div>
    <label>Message <textarea class="provider-key-input" rows="2" data-gc-input></textarea></label>
    <button class="btn-secondary btn-sm" type="button" data-gc-send>Send to group</button>
    <p role="status" data-gc-status></p>`;
  container.appendChild(wrap);
  const status = wrap.querySelector('[data-gc-status]');
  const list = wrap.querySelector('[data-gc-list]');
  const transcript = wrap.querySelector('[data-gc-transcript]');
  const once = makeOnce();
  let current = null;
  let loadSeq = 0;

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
        redo.addEventListener('click', (event) => {
          void once(event.currentTarget, async () => {
          status.textContent = `Redoing ${msg.speaker_name}…`;
          const scope = `gc-redo:${group.id}:${msg.id}`;
          try {
            const result = await (await apiPost(
              `/group-chats/${group.id}/messages/${msg.id}/redo`,
              { idempotency_key: intentKey(scope) })).json();
            settleIntent(scope);
            await loadGroup(group.id);
            status.textContent = result.deduplicated
              ? 'That redo already ran, so it was not run again.'
              : 'Reply redone; the previous version is kept in its history.';
          } catch (error) {
            settleIntent(scope, error);
            status.textContent = `Redo failed. ${error.message}`;
          }
          });
        });
        row.appendChild(redo);
        if (msg.versions?.length) {
          const note = document.createElement('span');
          note.className = 'settings-hint';
          note.textContent = ` (${plural(msg.versions.length, 'earlier version')} kept)`;
          row.appendChild(note);
        }
      }
      transcript.appendChild(row);
    }
  }

  async function loadGroup(id) {
    if (!id) return;
    const seq = ++loadSeq;
    try {
      const group = await (await apiGet(`/group-chats/${encodeURIComponent(id)}`)).json();
      if (wrap.isConnected && seq === loadSeq) renderTranscript(group);
    } catch (error) {
      if (wrap.isConnected && seq === loadSeq) {
        status.textContent = `Could not load that group. ${error.message}`;
      }
    }
  }
  async function refreshList(selectId) {
    const data = await (await apiGet('/group-chats')).json();
    if (!wrap.isConnected) return;
    const groups = data.group_chats || [];
    // FIX47-C: an empty select collapsed to a 42px sliver at 768px
    // with no cue; say plainly that there is nothing to pick yet.
    list.replaceChildren(...(groups.length ? groups.map((g) => {
      const option = document.createElement('option');
      option.value = g.id;
      option.textContent = g.title;
      return option;
    }) : [new Option('No groups yet — create one above', '')]));
    list.disabled = !groups.length;
    list.title = groups.length ? '' : 'Create a group above first';
    const target = selectId || list.value;
    if (target) { list.value = target; await loadGroup(target); }
  }
  list.addEventListener('change', () => void loadGroup(list.value));
  wrap.querySelector('[data-gc-create]').addEventListener('click', (event) => {
    void once(event.currentTarget, async () => {
    const titleEl = wrap.querySelector('[data-gc-title]');
    const participantsEl = wrap.querySelector('[data-gc-participants]');
    const participants = participantsEl.value
      .split('\n').map((line) => line.split('|').map((s) => s.trim()))
      .filter((parts) => parts[0])
      .map(([name, model, persona]) => ({ name, model: model || '', system_prompt: persona || '' }));
    if (!titleEl.value.trim()) {
      status.textContent = 'Give the group a title first.';
      markInvalid(titleEl);
      return;
    }
    if (participants.length < 2 || participants.length > 6
        || participants.some((part) => !part.model)) {
      status.textContent = 'Add 2 to 6 participants, one per line as: Name | model | persona.';
      markInvalid(participantsEl);
      return;
    }
    const payload = {
      title: titleEl.value.trim(),
      participants,
      order_mode: wrap.querySelector('[data-gc-order]').value,
    };
    const scope = `gc-create:${JSON.stringify(payload)}`;
    try {
      const group = await (await apiPost('/group-chats', {
        ...payload, idempotency_key: intentKey(scope),
      })).json();
      settleIntent(scope);
      status.textContent = group.deduplicated
        ? 'That group already exists — showing it.'
        : 'Group created.';
      try {
        await refreshList(group.id);
      } catch {
        // The group exists; saying "could not create" invites a duplicate.
        retryStatus(status, 'Group created, but the list could not refresh.',
          () => refreshList(group.id));
        return;
      }
      wrap.querySelector('[data-gc-input]')?.focus();
    } catch (error) {
      settleIntent(scope, error);
      status.textContent = `Could not create group. ${error.message}`;
    }
    });
  });
  wrap.querySelector('[data-gc-send]').addEventListener('click', (event) => {
    void once(event.currentTarget, async () => {
    const input = wrap.querySelector('[data-gc-input]');
    if (!current) {
      status.textContent = 'Create or pick a group first.';
      markInvalid(list);
      return;
    }
    const sent = input.value;
    if (!sent.trim()) {
      status.textContent = 'Write a message first.';
      markInvalid(input);
      return;
    }
    status.textContent = 'Speakers are replying in order…';
    const scope = `gc-turn:${current.id}:${sent}`;
    try {
      const result = await (await apiPost(`/group-chats/${current.id}/turn`,
        { content: sent, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      // Never lose words typed while the speakers were replying.
      if (input.value === sent) input.value = '';
      await loadGroup(current.id);
      status.textContent = result.deduplicated
        ? 'That message already ran, so it was not sent again.'
        : result.failures?.length
          ? `Done, with failures: ${result.failures.map((f) => `${f.speaker_name} (${f.error})`).join('; ')}`
          : 'All speakers replied.';
    } catch (error) {
      settleIntent(scope, error);
      status.textContent = `Send failed. ${error.message}`;
    }
    });
  });
  try { await refreshList(); } catch { retryStatus(status, 'Could not load group chats.', refreshList); }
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
    <label>Your episodes <select class="provider-key-input" data-pod-list><option value="">Loading your episodes…</option></select></label>
    <label>Script model <input class="provider-key-input" data-pod-model
      placeholder="Model name (blank = Sangam writes a simple script itself)"></label>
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
  const once = makeOnce();
  let current = null;
  let loadSeq = 0;
  let savedScript = '';
  // RAJ-D: podcast words/picks vanished on reload, unlike every
  // other create surface. Keep the create form and render picks
  // on this device, account-scoped like chat drafts; the episode
  // list loads from Sangam and unsaved script edits ride the
  // extra draft below, keyed to their episode. No key is typed
  // on this surface, so nothing secret is kept.
  wireFormDraft(wrap, 'podcast', {
    only: '[data-pod-title], [data-pod-topic], [data-pod-source], '
      + '[data-pod-profile], [data-pod-length], [data-pod-speakers], '
      + '[data-pod-model], [data-pod-bed], [data-pod-format]',
    max: 200000,
  });
  const keepScriptDraft = () => {
    if (!current) return;
    const dirty = scriptBox.value !== savedScript;
    const kept = saveExtraDraft('podcast-script', dirty
      ? { episodeId: current.id, script: scriptBox.value } : null);
    // RAU-D: edits that could not be kept were silent, so
    // they vanished on reload unnamed (poster/motion twins).
    if (dirty && !kept) {
      status.textContent = 'Your script edits could not be kept '
        + 'on this device — save the script before you leave, '
        + 'or they will be lost on reload.';
    } else if (status.textContent.startsWith(
        'Your script edits could not be kept')) {
      status.textContent = '';
    }
  };
  scriptBox.addEventListener('input', keepScriptDraft);

  function showEpisode(ep) {
    current = ep;
    scriptBox.value = (ep.script || []).map((l) => `${l.speaker}: ${l.text}`).join('\n');
    savedScript = scriptBox.value;
    // RAJ-D: unsaved edits kept on this device come back over
    // this episode's saved script — only this episode's, and
    // only while they still differ from what is saved.
    const kept = readExtraDraft('podcast-script');
    if (kept && kept.episodeId === ep.id
        && typeof kept.script === 'string'
        && kept.script !== savedScript) {
      scriptBox.value = kept.script;
    }
    status.textContent = ep.script?.length
      ? `Script: ${plural(ep.script.length, 'line')}, source ${ep.script_source || 'manual'}, status ${ep.status}.`
      : 'No script yet — generate one or write lines above and save.';
  }
  async function loadEpisode(id) {
    if (!id) return;
    const seq = ++loadSeq;
    try {
      const ep = await (await apiGet(`/podcasts/${encodeURIComponent(id)}`)).json();
      if (wrap.isConnected && seq === loadSeq) showEpisode(ep);
    } catch (error) {
      if (wrap.isConnected && seq === loadSeq) {
        status.textContent = `Could not load that episode. ${error.message}`;
      }
    }
  }
  const scriptDirty = () => scriptBox.value !== savedScript;
  async function confirmDiscardScript() {
    if (!scriptDirty()) return true;
    return showConfirmDialog({
      title: 'Discard your unsaved script edits?',
      message: 'The script box has edits that are not saved. '
        + 'Continuing replaces them. Save the script first to keep them.',
      confirmLabel: 'Discard edits',
    });
  }
  async function refreshList(selectId) {
    // RAS-D: read the pick before replacing the options —
    // afterwards list.value is the first episode, and refresh
    // loaded it over the current one.
    const chosenBefore = list.value;
    const data = await (await apiGet('/podcasts')).json();
    if (!wrap.isConnected) return;
    const episodes = data.episodes || [];
    list.replaceChildren(...(episodes.length ? episodes.map((ep) => {
      const option = document.createElement('option');
      option.value = ep.id;
      option.textContent = ep.title;
      return option;
    }) : [new Option('No episodes yet — create one above', '')]));
    list.disabled = !episodes.length;
    list.title = episodes.length ? '' : 'Create an episode above first';
    const target = selectId || chosenBefore;
    if (target) { list.value = target; await loadEpisode(target); }
  }
  list.addEventListener('change', async () => {
    if (current && list.value !== current.id) {
      // RAW-D: guard before the confirm — a second pick
      // opened a second discard confirm, and script words
      // typed while deciding were discarded unnamed
      // (research switch RAV-D twin).
      const picked = list.value;
      const fromId = current.id;
      const scriptBefore = scriptBox.value;
      list.disabled = true;
      let approved;
      try {
        approved = await confirmDiscardScript();
      } finally { list.disabled = false; }
      if (!approved || current?.id !== fromId) {
        if (current) list.value = current.id;
        return;
      }
      if (scriptBox.value !== scriptBefore) {
        list.value = current.id;
        status.textContent = 'Your script changed while you were deciding, so it was kept and the episode was not switched.';
        return;
      }
      saveExtraDraft('podcast-script', null);
      void loadEpisode(picked);
      return;
    }
    void loadEpisode(list.value);
  });
  wrap.querySelector('[data-pod-create]').addEventListener('click', (event) => {
    void once(event.currentTarget, async () => {
    const titleEl = wrap.querySelector('[data-pod-title]');
    const speakersEl = wrap.querySelector('[data-pod-speakers]');
    const lengthEl = wrap.querySelector('[data-pod-length]');
    const speakers = speakersEl.value
      .split('\n').map((line) => line.split('|').map((s) => s.trim()))
      .filter((parts) => parts[0])
      .map(([name, role, voice, personality]) => ({
        name, role: role || '', voice: voice || '', personality: personality || '' }));
    if (!titleEl.value.trim()) {
      status.textContent = 'Give the episode a title first.';
      markInvalid(titleEl);
      return;
    }
    const seenNames = new Set();
    if (!speakers.length || speakers.length > 4
        || speakers.some((sp) => seenNames.has(sp.name.toLowerCase())
          || !seenNames.add(sp.name.toLowerCase()))) {
      status.textContent = 'Add 1 to 4 speakers with different names, one per line as: Name | role | voice | personality.';
      markInvalid(speakersEl);
      return;
    }
    const length = Number(lengthEl.value);
    if (!Number.isInteger(length) || length < 1 || length > 60) {
      status.textContent = 'Length must be a whole number of minutes, 1 to 60.';
      markInvalid(lengthEl);
      return;
    }
    // RAT-D: snapshot before the confirm — words typed while
    // deciding joined the new episode unnamed, and script edits
    // made meanwhile were discarded with the earlier ones.
    const payload = {
      title: titleEl.value.trim(),
      topic: wrap.querySelector('[data-pod-topic]').value,
      source_text: wrap.querySelector('[data-pod-source]').value,
      profile: {
        preset: wrap.querySelector('[data-pod-profile]').value,
        length_minutes: length,
      },
      speakers,
    };
    const scriptBefore = scriptBox.value;
    if (!await confirmDiscardScript()) return;
    if (scriptBox.value !== scriptBefore
        || titleEl.value.trim() !== payload.title) {
      status.textContent = 'Your words changed while you were deciding, so nothing was created and your newer words are kept. Press Create episode again when ready.';
      return;
    }
    const scope = `pod-create:${JSON.stringify(payload)}`;
    try {
      const ep = await (await apiPost('/podcasts', {
        ...payload, idempotency_key: intentKey(scope),
      })).json();
      settleIntent(scope);
      status.textContent = ep.deduplicated
        ? 'That episode already exists — showing it.'
        : 'Episode created.';
      try {
        await refreshList(ep.id);
      } catch {
        retryStatus(status, 'Episode created, but the list could not refresh.',
          () => refreshList(ep.id));
      }
    } catch (error) {
      settleIntent(scope, error);
      status.textContent = `Could not create episode. ${error.message}`;
    }
    });
  });
  wrap.querySelector('[data-pod-generate]').addEventListener('click', (event) => {
    void once(event.currentTarget, async () => {
    if (!current) {
      status.textContent = 'Create or pick an episode first.';
      markInvalid(list);
      return;
    }
    // RAS-D: the kept draft was deleted before the call, so a
    // failed generation lost those edits on reload. Clear it
    // only once the new script has actually arrived.
    // RAT-D: snapshot before the confirm, like Create above.
    const submittedScript = scriptBox.value;
    const model = wrap.querySelector('[data-pod-model]').value.trim();
    if (!await confirmDiscardScript()) return;
    if (scriptBox.value !== submittedScript) {
      status.textContent = 'Your script changed while you were deciding, so nothing was generated and your newer words are kept. Press Generate script again when ready.';
      return;
    }
    status.textContent = 'Writing the script…';
    const scope = `pod-script:${current.id}:${model}:${savedScript}`;
    try {
      const result = await (await apiPost(`/podcasts/${current.id}/script/generate`,
        { model, idempotency_key: intentKey(scope) })).json();
      settleIntent(scope);
      saveExtraDraft('podcast-script', null);
      const typedWhileGenerating = scriptBox.value;
      showEpisode(result.episode);
      if (typedWhileGenerating !== submittedScript) {
        scriptBox.value = typedWhileGenerating;
        keepScriptDraft();
        status.textContent += ' Words you typed while it wrote are kept in the box, unsaved.';
      }
      if (result.deduplicated) {
        status.textContent += ' That generation already ran, so it was not run again.';
      }
      if (result.model_error) {
        status.textContent += ` The model failed (${result.model_error}); Sangam wrote a simple script from your source words instead.`;
      }
    } catch (error) {
      settleIntent(scope, error);
      status.textContent = `Script generation failed. ${error.message}`;
    }
    });
  });
  wrap.querySelector('[data-pod-save-script]').addEventListener('click', (event) => {
    void once(event.currentTarget, async () => {
    if (!current) {
      status.textContent = 'Create or pick an episode first.';
      markInvalid(list);
      return;
    }
    const script = [];
    const unreadable = [];
    scriptBox.value.split('\n').forEach((line, index) => {
      if (!line.trim()) return;
      const match = line.match(/^\s*([^:]{1,60}):\s*(.+)$/);
      if (match) script.push({ speaker: match[1].trim(), text: match[2].trim() });
      else unreadable.push(index + 1);
    });
    if (unreadable.length) {
      // Unparseable lines used to vanish from the saved script.
      status.textContent = `Line ${unreadable.join(', ')} could not be read. `
        + 'Write each line as: Name: what they say. Nothing was saved.';
      markInvalid(scriptBox);
      return;
    }
    if (!script.length) {
      status.textContent = 'Write at least one script line first — saving an empty script would wipe the saved one.';
      markInvalid(scriptBox);
      return;
    }
    const submittedScript = scriptBox.value;
    try {
      const ep = await (await apiPatch(`/podcasts/${current.id}`, { script })).json();
      const typedWhileSaving = scriptBox.value;
      showEpisode(ep);
      if (typedWhileSaving !== submittedScript) {
        scriptBox.value = typedWhileSaving;
        keepScriptDraft();
        status.textContent = 'Script saved. Your newer edits are kept in the box, unsaved.';
      } else {
        saveExtraDraft('podcast-script', null);
        status.textContent = 'Script saved.';
      }
    } catch (error) { status.textContent = `Could not save script. ${error.message}`; }
    });
  });
  wrap.querySelector('[data-pod-render]').addEventListener('click', (event) => {
    void once(event.currentTarget, async () => {
    if (!current) {
      status.textContent = 'Create or pick an episode first.';
      markInvalid(list);
      return;
    }
    if (!savedScript.trim()) {
      status.textContent = 'Save a script first, then render it.';
      markInvalid(scriptBox);
      return;
    }
    // RAS-D: capture the episode/picks the render is for —
    // reading them after the confirm let changes made while
    // deciding join unnamed, and the finished audio had no
    // download and said a plain "rendered" over newer edits.
    const renderEpisodeId = current.id;
    const renderTitle = current.title || 'episode';
    const submittedBox = scriptBox.value;
    const submittedSaved = savedScript;
    const musicBed = wrap.querySelector('[data-pod-bed]').value;
    const format = wrap.querySelector('[data-pod-format]').value;
    if (scriptDirty() && !await showConfirmDialog({
      title: 'Render the saved script?',
      message: 'The script box has unsaved edits, and rendering uses '
        + 'the saved script — your edits will not be heard. '
        + 'Save the script first to include them.',
      confirmLabel: 'Render saved script',
      danger: false,
    })) return;
    status.textContent = 'Rendering audio…';
    try {
      const response = await apiFetch(`/podcasts/${renderEpisodeId}/render`, { method: 'POST',
        body: JSON.stringify({ music_bed: musicBed, format }) });
      const blob = await response.blob();
      // RAJ-D: an empty audio reply showed a player and
      // "Episode rendered." — refuse it plainly instead.
      if (blob.size === 0) {
        throw new Error(
          'The audio came back empty, so nothing was rendered. '
          + 'Try rendering again.');
      }
      // RAV-D: a 200 error page became the player/download.
      if (blob.type.startsWith('text/html')
          || blob.type.startsWith('application/json')
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || /\+xml(;|$)/.test(blob.type)) {
        throw new Error(
          'The audio came back as an error page, so nothing was rendered. Sign in again, then retry.');
      }
      const url = URL.createObjectURL(blob);
      const audio = document.createElement('audio');
      audio.controls = true;
      audio.src = url;
      const base = String(renderTitle).trim()
        .replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
        .replace(/^-+|-+$/g, '') || 'episode';
      const link = document.createElement('a');
      link.className = 'media-download-link';
      link.href = url;
      link.download = `${base}.${format}`;
      link.textContent = 'Download episode audio';
      // RAT-D: the download landed in silence, unlike every
      // neighbouring download; name the file and earlier picks.
      link.addEventListener('click', () => showToast({
        type: 'success', title: `Downloaded ${base}.${format}`,
        // RAU-D: a bed/format pick changed after rendering
        // was unnamed here, though the render status named it.
        message: (scriptBox.value !== submittedBox
          || savedScript !== submittedSaved
          || current?.id !== renderEpisodeId
          || wrap.querySelector('[data-pod-bed]').value !== musicBed
          || wrap.querySelector('[data-pod-format]').value !== format)
          ? 'It holds the earlier saved script and picks — your newer changes are not heard. Save and render again for the words now on screen.'
          : undefined }));
      wrap.querySelector('[data-pod-audio]').replaceChildren(audio, link);
      const earlier = scriptBox.value !== submittedBox
        || savedScript !== submittedSaved
        || current?.id !== renderEpisodeId
        || wrap.querySelector('[data-pod-bed]').value !== musicBed
        || wrap.querySelector('[data-pod-format]').value !== format;
      status.textContent = earlier
        ? 'Episode rendered. It holds the earlier saved script and picks — your newer changes are not heard. Save and render again for the words now on screen.'
        : 'Episode rendered.';
    } catch (error) {
      status.textContent = `Render failed honestly: ${error.message} Nothing was downloaded. The script is unchanged.`;
    }
    });
  });
  // P41-UI34: the voice-lane check and the episode list load
  // independently — one failing must not hide the other.
  try {
    const data = await (await apiGet('/podcasts/profiles')).json();
    const tts = data.tts || {};
    wrap.querySelector('[data-pod-tts]').textContent = tts.available
      ? `Voice lane ready: ${tts.engine}${tts.voices?.length ? ` · voices: ${tts.voices.map((v) => v.id).join(', ')}` : ''}`
      : `Voice lane unavailable: ${tts.detail || 'no TTS engine'} Scripts still work.`;
  } catch {
    wrap.querySelector('[data-pod-tts]').textContent =
      'Could not check the voice lane. Scripts still work; rendering will say plainly if it cannot.';
  }
  try { await refreshList(); } catch {
    retryStatus(status, 'Could not load your episodes.', refreshList);
  }
}
