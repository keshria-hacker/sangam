import { apiFetch } from '../../shared/http.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { getSetting } from '../../shared/settings_store.js';
import { getDraftRecoveryPreference, setDraftRecoveryEnabled } from '../chat/draft_recovery.js';
import { getDocumentDraftRecoveryPreference, setDocumentDraftRecoveryEnabled } from '../create/document_drafts.js';
import { showTool, showToolSection, getWorkspaceMemoryPreference, setWorkspaceMemoryEnabled } from '../tabs/tabs.js';
import { readConnectorStatuses } from './sections.js';

function readJson(path, signal) {
  return apiFetch(path, { signal }).then((response) => response.json());
}

function listNames(target, names) {
  const list = document.createElement('ul');
  for (const name of names.slice(0, 6)) {
    const item = document.createElement('li');
    item.textContent = name;
    list.append(item);
  }
  if (list.childElementCount) target.append(list);
  if (names.length > 6) {
    const remaining = document.createElement('p');
    remaining.textContent = `Plus ${names.length - 6} more.`;
    target.append(remaining);
  }
}

function wireArchiveReview(details) {
  const list = details.querySelector('[data-archive-review-list]');
  const status = details.querySelector('[data-archive-review-status]');
  let current;
  const refresh = details.querySelector('[data-refresh-archive-review]');
  async function load() {
    current?.abort();
    current = new AbortController();
    const { signal } = current;
    refresh.disabled = true;
    status.textContent = 'Checking archived conversations…';
    list.replaceChildren();
    try {
      const data = await readJson('/privacy/archive-review', signal);
      if (signal.aborted || !details.isConnected) return;
      if (!Array.isArray(data.conversations)) throw new Error('Invalid archive review response.');
      const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' });
      for (const conversation of data.conversations) {
        const row = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-secondary';
        button.textContent = conversation.title || 'Untitled conversation';
        button.style.overflowWrap = 'anywhere';
        button.addEventListener('click', async () => {
          try {
            const { openChat } = await import('../sidebar/sidebar.js');
            if (button.isConnected) openChat(conversation.id);
          } catch {
            status.textContent = 'Could not open that conversation. Try again, or open it from Chat history.';
            button.focus();
          }
        });
        const date = new Date(conversation.review_at);
        const labels = [];
        if (conversation.project_name) labels.push(conversation.project_name);
        if (Number.isFinite(date.getTime())) labels.push(`Review since ${dateFormat.format(date)}`);
        const note = document.createElement('small');
        note.textContent = labels.join(' · ');
        row.append(button, note);
        list.append(row);
      }
      status.textContent = data.conversations.length
        ? data.more ? 'Showing the 50 oldest archives due for review.' : `${data.conversations.length} due for review.`
        : 'No archived conversations are due for review.';
    } catch {
      if (!signal.aborted && details.isConnected) {
        status.textContent = 'Could not load archive review. Use Refresh archive review to try again.';
      }
    } finally {
      if (current?.signal === signal) refresh.disabled = false;
    }
  }
  details.addEventListener('toggle', () => {
    if (details.open) void load();
    else current?.abort();
  });
  details.querySelector('[data-refresh-archive-review]').addEventListener('click', load);
}

function wireChatShareReview(details) {
  const list = details.querySelector('[data-chat-share-list]');
  const status = details.querySelector('[data-chat-share-status]');
  const refresh = details.querySelector('[data-refresh-chat-shares]');
  const previous = details.querySelector('[data-chat-shares-previous]');
  const next = details.querySelector('[data-chat-shares-next]');
  let offset = 0;
  let requestedOffset = 0;
  let nextOffset = null;
  let read;
  let revoking = false;

  function syncControls() {
    refresh.disabled = previous.disabled = next.disabled = Boolean(read) || revoking;
    for (const button of list.querySelectorAll('button')) button.disabled = Boolean(read) || revoking;
  }

  async function revoke(share, button) {
    if (read || revoking) return;
    // SG-0384 (D-SN-2): revoking kills the published URL permanently
    // (re-publish mints a new link), so it confirms first.
    const approvedRevoke = await showConfirmDialog({
      title: 'Revoke this public link?',
      message: 'Anyone with the link will lose access. You can publish a new link later.',
      confirmLabel: 'Revoke link',
    });
    if (!approvedRevoke) return;
    const hadFocus = document.activeElement === button;
    revoking = true;
    details.setAttribute('data-workspace-pending-action', '');
    syncControls();
    status.textContent = 'Revoking the public link…';
    try {
      const query = new URLSearchParams({ expected: share.id });
      if (share.message_id) query.set('message_id', share.message_id);
      await apiFetch(`/chats/${encodeURIComponent(share.chat_id)}/share?${query}`, { method: 'DELETE' });
      if (!details.isConnected) return;
      button.closest('li').remove();
      await load(offset, 'Public link revoked.');
    } catch (error) {
      if (details.isConnected) status.textContent = error.message || 'Could not revoke the public link.';
    } finally {
      revoking = false;
      details.removeAttribute('data-workspace-pending-action');
      syncControls();
      if (hadFocus && details.open && details.getClientRects().length && document.activeElement === document.body) {
        (button.isConnected ? button : refresh).focus();
      }
    }
  }

  async function load(requested, notice = '') {
    read?.abort();
    const controller = new AbortController();
    read = controller;
    requestedOffset = requested;
    syncControls();
    status.textContent = 'Checking public links…';
    list.setAttribute('aria-busy', 'true');
    try {
      const data = await readJson(`/privacy/chat-shares?offset=${requested}`, controller.signal);
      if (controller.signal.aborted || !details.isConnected) return;
      if (!Array.isArray(data.shares)) throw new Error('Invalid public link list.');
      if (!data.shares.length && requested > 0) {
        await load(Math.max(0, requested - 50), notice);
        return;
      }
      offset = requested;
      nextOffset = data.next_offset;
      previous.hidden = offset === 0;
      next.hidden = nextOffset == null;
      list.replaceChildren();
      for (const share of data.shares) {
        const row = document.createElement('li');
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-secondary';
        button.textContent = 'Revoke';
        const conversation = share.title || 'Untitled conversation';
        const messageDate = share.message_id ? new Date(share.message_at).toLocaleString() : '';
        const speaker = share.message_role === 'assistant' ? 'Assistant' : 'User';
        button.setAttribute('aria-label', share.message_id
          ? `Revoke link for ${speaker.toLowerCase()} message in ${conversation}, ${messageDate}`
          : `Revoke link for ${conversation}`);
        button.addEventListener('click', () => revoke(share, button));
        const title = document.createElement('strong');
        title.style.overflowWrap = 'anywhere';
        title.textContent = share.message_id ? `${speaker} message in ${conversation}` : conversation;
        const note = document.createElement('small');
        const expires = new Date(share.expires_at);
        note.textContent = [share.project_name, messageDate,
          Number.isFinite(expires.getTime()) ? `Expires ${expires.toLocaleString()}` : 'Expiry not recorded']
          .filter(Boolean).join(' · ');
        row.append(title, note, button);
        list.append(row);
      }
      const summary = data.shares.length ? `${data.shares.length} active links shown.` : 'No public links are active.';
      status.textContent = [notice, summary].filter(Boolean).join(' ');
    } catch {
      if (!controller.signal.aborted && details.isConnected) {
        status.textContent = [notice, 'Could not load public links. Refresh to try again.'].filter(Boolean).join(' ');
      }
    } finally {
      if (read === controller) {
        read = null;
        list.removeAttribute('aria-busy');
        syncControls();
      }
    }
  }

  async function navigate(requested) {
    const hadFocus = details.contains(document.activeElement);
    await load(requested);
    if (hadFocus && details.open && details.getClientRects().length && document.activeElement === document.body) {
      refresh.focus();
    }
  }

  details.addEventListener('toggle', () => {
    if (details.open && !revoking) void load(offset);
    else if (!details.open) read?.abort();
  });
  refresh.addEventListener('click', () => navigate(requestedOffset));
  previous.addEventListener('click', () => navigate(Math.max(0, offset - 50)));
  next.addEventListener('click', () => navigate(nextOffset));
}

export function renderPrivacySection(container) {
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section';
  wrap.innerHTML = `
    <h3 class="sp-section-title">Data overview</h3>
    <p class="settings-hint" data-camera-guide data-device-permission-guide tabindex="-1">Camera: there is no camera switch in Sangam. Attach a photo with the attach button beside the message box — on a phone it can open your camera — and camera permission itself is your browser or device setting. Sangam never uses the camera on its own. The same goes for microphone, location and notification permission: those are browser or device settings, not Sangam switches.</p>
    <button type="button" class="btn-secondary" data-privacy-refresh>Refresh overview</button>
    <div class="privacy-overview-grid">
      <section aria-label="Stored memories">
        <h4>Stored memories</h4>
        <div data-privacy-memories role="status"></div>
        <button type="button" class="btn-secondary" data-privacy-open="memory">Manage memories</button>
      </section>
      <section aria-label="Project data">
        <h4>Project data</h4>
        <div data-privacy-current role="status"></div>
        <div data-privacy-archived role="status"></div>
        <button type="button" class="btn-secondary" data-privacy-open="projects">Open Projects</button>
      </section>
      <section aria-label="Service connections">
        <h4>Service connections</h4>
        <div data-privacy-connectors role="status"></div>
        <div data-privacy-providers role="status"></div>
        <div class="privacy-actions">
          <button type="button" class="btn-secondary" data-privacy-open="connectors">Manage services</button>
          <button type="button" class="btn-secondary" data-privacy-open="provider-keys">Manage provider keys</button>
        </div>
      </section>
      <section aria-label="Performance telemetry">
        <h4>Performance telemetry</h4>
        <p class="settings-hint" data-telemetry-state role="status"></p>
        <p class="settings-hint">When opted in, Sangam stores anonymous performance measurements on this server only: provider, model, reply speed (latency), token counts, estimated cost, success or failure with the error kind (private details removed), and a limited set of Chat stream counts (render updates, slow updates, frame samples, delayed or missing events). Never collected: message or prompt text, your identity, file contents, or provider keys. Nothing is sent anywhere else.</p>
        <p class="settings-hint">Use the “Usage analytics” setting in Privacy &amp; Data to opt in or out. Your recorded events can be inspected in the Usage section.</p>
        <button type="button" class="btn-secondary" data-privacy-open="usage">Open Usage</button>
      </section>
      <section aria-label="What leaves this machine">
        <h4>What leaves this machine</h4>
        <p class="settings-hint">Every network use in Sangam, what leaves, to whom, and the control that stops it. Per-turn egress is recorded as metadata only — categories, counts and byte estimates, never prompt or memory text.</p>
        <div data-egress-summary role="status"></div>
        <details class="privacy-archive-review">
          <summary>All network uses</summary>
          <ul data-egress-catalogue></ul>
        </details>
        <details class="privacy-archive-review">
          <summary>Recent data egress</summary>
          <ul data-egress-events></ul>
        </details>
      </section>
      <section aria-label="Calibrated abstention">
        <h4>When Sangam decides not to act</h4>
        <p class="settings-hint">Document-grounding and memory-write decisions are recorded with their confidence. Calibration is measured from your verdicts on those decisions — never claimed from stated confidence alone.</p>
        <div data-calibration role="status"></div>
      </section>
      <section aria-label="Data retention">
        <h4>Data retention</h4>
        <p class="settings-hint">Chat draft recovery is on by default. Documents draft recovery is on by default too, and stores text in this browser for the signed-in account, so a failed reply or reload does not lose your prompt or your unsaved document and slides edits. Extra Chat tabs also need workspace memory for their unsent drafts.</p>
        <label><input type="checkbox" data-privacy-draft="chat"> Recover Chat drafts on reload</label>
        <label><input type="checkbox" data-privacy-draft="documents"> Recover Documents drafts on reload</label>
        <label><input type="checkbox" data-privacy-workspace-memory> Remember open workspaces</label>
        <p class="settings-hint">Restores open tabs and saved Chat or Documents selections for this account.</p>
        <p class="settings-hint" data-privacy-storage role="status"></p>
        <p class="settings-hint">Artifact pruning runs when you request it from Runs.</p>
        <button type="button" class="btn-secondary" data-privacy-open="activity">Review artifact retention</button>
        <details class="privacy-archive-review" data-archive-review>
          <summary>Review archived conversations</summary>
          <p class="settings-hint">Open a conversation to review its history. Delete it from Chat history when you choose.</p>
          <button type="button" class="btn-secondary" data-refresh-archive-review>Refresh archive review</button>
          <p role="status" data-archive-review-status></p>
          <ul data-archive-review-list></ul>
        </details>
        <h4>Delete account</h4>
        <p class="settings-hint">Permanently delete your account and the data it owns — chats, settings, keys, tokens and paired phones. This cannot be undone; you will be asked for your password and to type your username.</p>
        <button type="button" class="btn-secondary" data-privacy-open="profile">Delete account…</button>
        <details class="privacy-archive-review" data-chat-shares>
          <summary>Review public conversation links</summary>
          <p class="settings-hint">Revoking a link stops new visits to the snapshot.</p>
          <button type="button" class="btn-secondary" data-refresh-chat-shares>Refresh public links</button>
          <p role="status" data-chat-share-status></p>
          <ul data-chat-share-list></ul>
          <div class="privacy-actions">
            <button type="button" class="btn-secondary" data-chat-shares-previous hidden>Previous public links</button>
            <button type="button" class="btn-secondary" data-chat-shares-next hidden>Next public links</button>
          </div>
        </details>
      </section>
    </div>`;
  container.append(wrap);
  // SG-0174 (D-DOC2-5): the disclosure states the current opt-in choice;
  // refreshed on focus so flipping the toggle elsewhere updates it.
  const telemetryState = wrap.querySelector('[data-telemetry-state]');
  function syncTelemetry() {
    telemetryState.textContent = getSetting('analyticsOptIn') === true
      ? 'Performance telemetry is on: anonymous measurements are being recorded on this server.'
      : 'Performance telemetry is off: nothing is being recorded.';
  }
  syncTelemetry();
  wrap.addEventListener('focusin', syncTelemetry);
  wireArchiveReview(wrap.querySelector('[data-archive-review]'));
  wireChatShareReview(wrap.querySelector('[data-chat-shares]'));

  const drafts = [
    { field: wrap.querySelector('[data-privacy-draft="chat"]'), read: getDraftRecoveryPreference, write: setDraftRecoveryEnabled },
    { field: wrap.querySelector('[data-privacy-draft="documents"]'), read: getDocumentDraftRecoveryPreference,
      write: setDocumentDraftRecoveryEnabled },
  ];
  const storageNote = wrap.querySelector('[data-privacy-storage]');
  function syncDrafts() {
    for (const { field, read } of drafts) {
      const { available, enabled } = read();
      field.disabled = !available;
      field.checked = enabled;
    }
  }
  for (const { field, write } of drafts) {
    field.addEventListener('change', () => {
      storageNote.textContent = write(field.checked)
        ? 'Draft recovery preference updated.' : 'Could not update browser draft recovery.';
      syncDrafts();
    });
  }
  // REF-4 (M-P34): workspace memory moved here from the "+" picker —
  // same store (tabs.js), now next to the draft-recovery toggles.
  const workspaceMemoryField = wrap.querySelector('[data-privacy-workspace-memory]');
  function syncWorkspaceMemory() {
    const { available, enabled } = getWorkspaceMemoryPreference();
    workspaceMemoryField.disabled = !available;
    workspaceMemoryField.checked = enabled;
  }
  workspaceMemoryField.addEventListener('change', () => {
    storageNote.textContent = setWorkspaceMemoryEnabled(workspaceMemoryField.checked)
      ? 'Workspace memory preference updated.' : 'Could not update workspace memory.';
    syncWorkspaceMemory();
  });
  wrap.addEventListener('focusin', syncWorkspaceMemory);
  wrap.addEventListener('focusin', syncDrafts);
  wrap.addEventListener('click', (event) => {
    const destination = event.target.closest('[data-privacy-open]')?.dataset.privacyOpen;
    if (destination === 'projects') showTool('knowledge.projects');
    else if (destination === 'activity') showToolSection('work', 'activity');
    else if (destination) showToolSection('settings', destination);
  });

  let current;
  const refreshButton = wrap.querySelector('[data-privacy-refresh]');
  async function refresh() {
    current?.abort();
    current = new AbortController();
    const { signal } = current;
    refreshButton.disabled = true;
    refreshButton.title = 'Loading the overview';
    syncDrafts();
    syncWorkspaceMemory();
    const read = async (selector, label, get, render) => {
      const target = wrap.querySelector(selector);
      target.textContent = `Loading ${label}…`;
      try {
        const data = await get();
        if (!signal.aborted && wrap.isConnected) render(target, data);
      } catch {
        if (!signal.aborted && wrap.isConnected) target.textContent = `Could not load ${label}.`;
      }
    };
    const projects = (archived) => read(
      archived ? '[data-privacy-archived]' : '[data-privacy-current]', archived ? 'archived projects' : 'active projects',
      () => readJson(`/projects?archived=${archived}`, signal), (target, data) => {
        if (!Array.isArray(data.projects)) throw new Error('Invalid projects response');
        target.textContent = `${data.projects.length} ${archived ? 'archived' : 'active'} projects`;
        listNames(target, data.projects.map(({ name }) => name).filter(Boolean));
      },
    );
    const ledgers = (async () => {
      // P33-UI26 partial-load honesty: each ledger section stands on
      // its own — one failure must not blank the others (fake-empty).
      const [catalogueR, summaryR, eventsR, calibrationR] = await Promise.allSettled([
        readJson('/ledgers/egress/catalogue', signal),
        readJson('/ledgers/egress/summary', signal),
        readJson('/ledgers/egress/events?limit=10', signal),
        readJson('/ledgers/abstention/calibration', signal),
      ]);
      if (signal.aborted || !wrap.isConnected) return;
      const summaryEl = wrap.querySelector('[data-egress-summary]');
      if (summaryR.status === 'fulfilled') {
        const summary = summaryR.value;
        summaryEl.textContent = summary.events
          ? `${summary.leaving_machine_events} of ${summary.events} recorded turns sent data off this machine (~${Number(summary.bytes_approx_total || 0).toLocaleString()} bytes estimated).`
          : 'No egress recorded yet — it is itemised per turn as you chat.';
      } else {
        summaryEl.textContent = 'Could not load the egress ledger.';
      }
      const list = wrap.querySelector('[data-egress-catalogue]');
      if (catalogueR.status === 'fulfilled') {
        const catalogue = catalogueR.value;
        list.replaceChildren(...(catalogue.network_uses || []).map((use) => {
          const item = document.createElement('li');
          const title = document.createElement('strong');
          title.textContent = use.label;
          const note = document.createElement('small');
          note.textContent = `${use.when}. Leaves: ${use.what_leaves} To: ${use.destination} (${use.locality}). Control: ${use.control}.`;
          item.append(title, document.createElement('br'), note);
          return item;
        }));
      } else {
        const item = document.createElement('li');
        item.textContent = 'Could not load the network-use list.';
        list.replaceChildren(item);
      }
      const eventList = wrap.querySelector('[data-egress-events]');
      if (eventsR.status === 'fulfilled') {
        const events = eventsR.value;
        eventList.replaceChildren(...(events.events || []).map((event) => {
          const item = document.createElement('li');
          item.textContent = `${new Date(event.created_at).toLocaleString()} · ${event.destination_label} (${event.locality}) · ${Object.keys(event.categories || {}).join(', ')} · ~${Number(event.bytes_approx || 0).toLocaleString()} bytes`;
          return item;
        }));
        if (!eventList.childElementCount) {
          const item = document.createElement('li');
          item.textContent = 'No recent egress recorded.';
          eventList.replaceChildren(item);
        }
      } else {
        const item = document.createElement('li');
        item.textContent = 'Could not load recent egress.';
        eventList.replaceChildren(item);
      }
      const calEl = wrap.querySelector('[data-calibration]');
      if (calibrationR.status === 'fulfilled') {
        const calibration = calibrationR.value;
        const overall = calibration.overall || {};
        calEl.textContent = calibration.measured
          ? `${overall.judged} judged decisions · Brier ${overall.brier} · calibration error ${overall.ece} · accuracy when acted ${overall.accuracy_when_acted ?? '—'} · abstention rate ${overall.abstention_rate ?? '—'}.`
          : (calibration.note || 'No verdicts yet.');
      } else {
        calEl.textContent = 'Could not load calibration.';
      }
    })();
    await Promise.all([
      ledgers,
      read('[data-privacy-memories]', 'memory summary', () => readJson('/memory/stats', signal), (target, data) => {
        if (!Number.isSafeInteger(data.total) || data.total < 0) throw new Error('Invalid memory summary');
        target.textContent = `${data.total.toLocaleString()} saved memories on this installation`;
        listNames(target, Object.entries(data.by_kind || {}).filter(([, count]) => Number.isSafeInteger(count) && count > 0)
          .map(([kind, count]) => `${kind} · ${count.toLocaleString()}`));
      }),
      projects(false),
      projects(true),
      read('[data-privacy-connectors]', 'connected accounts', () => readConnectorStatuses({ signal }), (target, services) => {
        const connected = services.filter(({ connected }) => connected === true).map(({ label }) => label);
        target.textContent = connected.length ? 'Connected accounts' : 'No connected accounts.';
        listNames(target, connected);
      }),
      read('[data-privacy-providers]', 'provider key status', () => readJson('/settings/providers', signal), (target, providers) => {
        if (!Array.isArray(providers)) throw new Error('Invalid provider status');
        const linked = providers.filter(({ linked }) => linked === true).map(({ label }) => label).filter(Boolean);
        target.textContent = linked.length ? 'Model providers with configured keys' : 'No model provider keys configured.';
        listNames(target, linked);
      }),
    ]);
    if (current?.signal === signal) {
      refreshButton.disabled = false;
      refreshButton.title = '';
    }
  }
  refreshButton.addEventListener('click', refresh);
  return refresh();
}
