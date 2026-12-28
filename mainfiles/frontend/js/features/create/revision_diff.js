import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { validArtifactRevisionId } from '../../shared/artifact_preview.js';

// P51B106-F: the export note rides a header percent-encoded UTF-8
// (its plain words carry em dashes a raw header cannot hold, which
// used to crash the export). Decode back to the exact words; a
// plain unencoded note from an older server still reads as itself.
export function exportNoteText(res) {
  const raw = res.headers.get('X-Sangam-Export-Note');
  if (!raw) return null;
  try { return decodeURIComponent(raw); } catch { return raw; }
}

export function wireRevisionDiff(panel, artifact) {
  const form = panel.querySelector('form');
  const choice = form.querySelector('select');
  const submit = form.querySelector('button');
  const retry = panel.querySelector('[data-retry-versions]');
  const status = panel.querySelector('[role="status"]');
  const output = panel.querySelector('pre');
  const base = `/artifacts/${encodeURIComponent(artifact.id)}`;
  let versionsLoaded = false;
  let loadingVersions = false;
  let comparison;

  async function loadVersions() {
    if (!panel.open || versionsLoaded || loadingVersions) return;
    loadingVersions = true;
    retry.hidden = true;
    status.textContent = 'Loading saved revisions…';
    try {
      const { versions } = await (await apiFetch(`${base}/versions`)).json();
      if (!panel.isConnected) return;
      const alternatives = versions.filter(({ revision_id, version }) =>
        revision_id !== artifact.revision_id && validArtifactRevisionId(revision_id) && Number.isSafeInteger(version));
      const versionCounts = new Map([[artifact.version, 1]]);
      for (const { version } of alternatives) versionCounts.set(version, (versionCounts.get(version) || 0) + 1);
      for (const version of alternatives) {
        const suffix = versionCounts.get(version.version) > 1 ? ` (${version.revision_id})` : '';
        const option = new Option(`Version ${version.version}${suffix}`, version.revision_id);
        choice.add(option);
      }
      form.hidden = alternatives.length === 0;
      status.textContent = alternatives.length ? '' : 'There are no other saved revisions.';
      versionsLoaded = true;
    } catch (error) {
      if (!panel.isConnected) return;
      status.textContent = `Could not load revisions. ${error?.message || String(error)}`;
      retry.hidden = false;
    } finally {
      loadingVersions = false;
    }
  }

  function clearComparison() {
    comparison?.abort();
    comparison = null;
    submit.removeAttribute('aria-disabled');
    output.hidden = true;
    output.textContent = '';
    status.textContent = '';
  }

  panel.addEventListener('toggle', () => {
    if (panel.open) void loadVersions();
    else if (comparison) clearComparison();
  });
  retry.addEventListener('click', () => {
    panel.querySelector('summary').focus();
    void loadVersions();
  });
  choice.addEventListener('change', clearComparison);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (comparison || !panel.open) return;
    const target = choice.value;
    const request = new AbortController();
    comparison = request;
    submit.setAttribute('aria-disabled', 'true');
    output.hidden = true;
    status.textContent = 'Comparing saved source…';
    try {
      const query = new URLSearchParams({ from_revision_id: artifact.revision_id, to_revision_id: target });
      const diff = await (await apiFetch(`${base}/diff?${query}`, { signal: request.signal })).json();
      if (request.signal.aborted || !panel.isConnected) return;
      if (diff.from_revision_id !== artifact.revision_id || diff.to_revision_id !== target) {
        throw new Error('The compared revisions did not match this request.');
      }
      const direction = `Version ${diff.from_version} to version ${diff.to_version}.`;
      status.textContent = direction + (diff.truncated ? ' Showing the first changes.' : diff.diff ? '' : ' Source is unchanged.');
      output.textContent = diff.diff;
      output.hidden = !diff.diff;
    } catch (error) {
      if (request.signal.aborted || !panel.isConnected) return;
      status.textContent = `Could not compare revisions. ${error?.message || String(error)}`;
    } finally {
      if (comparison === request) {
        comparison = null;
        submit.removeAttribute('aria-disabled');
      }
    }
  });
}

// P15-OFFICE track-changes-lite: review what changed between an older
// saved version and the version open in the editor. Each change can be
// kept or undone; "Use reviewed text as draft" hands the result to the
// editor as an unsaved draft (with undo) — saving makes a new version,
// history is never rewritten. Plain words first: Keep / Undo, not
// accept/reject jargon, though the Word download uses real tracked
// changes Word itself can accept or reject.
export function wireChangeReview(panel, artifact, { onUseDraft, onClose } = {}) {
  const base = `/artifacts/${encodeURIComponent(artifact.id)}`;
  panel.innerHTML = `
    <div class="change-review-head">
      <strong>Review changes</strong>
      <label class="settings-hint">Compare version ${artifact.version} with
        <select class="provider-key-input" data-review-from aria-label="Older version to compare with"></select>
      </label>
      <button type="button" class="btn-secondary btn-sm" data-review-close>Close</button>
    </div>
    <p class="settings-hint" role="status" data-review-status>Loading saved versions…</p>
    <button type="button" class="btn-secondary btn-sm" data-review-retry hidden>Try again</button>
    <div class="change-review-actions" hidden>
      <button type="button" class="btn-secondary btn-sm" data-review-all="keep">Keep all</button>
      <button type="button" class="btn-secondary btn-sm" data-review-all="undo">Undo all</button>
      <span class="settings-hint" data-review-count></span>
    </div>
    <div class="change-review-list"></div>
    <div class="change-review-actions" hidden>
      <button type="button" class="btn-primary btn-sm" data-review-use>Use reviewed text as draft</button>
      <button type="button" class="btn-secondary btn-sm" data-review-word>Download Word with these changes marked</button>
    </div>
    <p class="settings-hint">Keeping or undoing here changes nothing until you use the reviewed text and save it as a new version. Older versions stay as they are.</p>`;
  const status = panel.querySelector('[data-review-status]');
  const choice = panel.querySelector('[data-review-from]');
  const list = panel.querySelector('.change-review-list');
  const count = panel.querySelector('[data-review-count]');
  const actionRows = panel.querySelectorAll('.change-review-actions');
  let changes = [];
  let decisions = new Map();
  // P37-UI30: Keep/Undo choices belong to the version pair they were
  // made on; switching away and back must not reset them.
  const decisionsByVersion = new Map();
  let loadedFrom = null;
  let fromVersion = null;
  let request = 0;
  const retryBtn = panel.querySelector('[data-review-retry]');

  const syncCount = () => {
    const undone = [...decisions.values()].filter((d) => d === 'undo').length;
    count.textContent = changes.length
      ? `${changes.length - undone} kept · ${undone} undone` : '';
    list.querySelectorAll('[data-change]').forEach((card) => {
      const decision = decisions.get(Number(card.dataset.change)) || 'keep';
      card.dataset.decision = decision;
      card.querySelectorAll('[data-decide]').forEach((btn) => {
        btn.setAttribute('aria-pressed', String(btn.dataset.decide === decision));
      });
    });
  };

  function renderChanges() {
    list.replaceChildren();
    for (const change of changes) {
      const card = document.createElement('div');
      card.className = 'change-review-card';
      card.dataset.change = String(change.id);
      const label = { added: 'Added', removed: 'Removed', changed: 'Changed' }[change.kind] || 'Changed';
      const head = document.createElement('div');
      head.className = 'change-review-card-head';
      const title = document.createElement('strong');
      title.textContent = label;
      head.append(title);
      for (const [value, text] of [['keep', 'Keep this change'], ['undo', 'Undo this change']]) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-secondary btn-sm';
        btn.dataset.decide = value;
        btn.textContent = text;
        btn.addEventListener('click', () => {
          decisions.set(change.id, value);
          syncCount();
        });
        head.append(btn);
      }
      const body = document.createElement('p');
      body.className = 'change-review-text';
      if (!change.segments.length) {
        body.textContent = '(blank line)';
      }
      for (const segment of change.segments) {
        const node = segment.kind === 'added'
          ? document.createElement('ins')
          : segment.kind === 'removed'
            ? document.createElement('del')
            : document.createElement('span');
        node.textContent = segment.text;
        body.append(node);
      }
      card.append(head, body);
      list.append(card);
    }
    actionRows.forEach((row) => { row.hidden = changes.length === 0; });
    syncCount();
  }

  async function loadChanges() {
    const mine = ++request;
    const from = choice.value;
    if (!from) return;
    retryBtn.hidden = true;
    status.textContent = 'Reading the changes…';
    try {
      const query = new URLSearchParams({
        from_revision_id: from, to_revision_id: artifact.revisionId,
      });
      const data = await (await apiFetch(`${base}/changes?${query}`)).json();
      if (mine !== request || !panel.isConnected) return;
      changes = data.changes || [];
      const saved = decisionsByVersion.get(from);
      decisions = new Map(changes.map((c) => [c.id, saved?.get(c.id) || 'keep']));
      decisionsByVersion.set(from, decisions);
      loadedFrom = from;
      fromVersion = data.from_version;
      status.textContent = data.identical
        ? `Version ${data.from_version} and version ${data.to_version} have the same text.`
        : `${data.counts.total} change${data.counts.total === 1 ? '' : 's'} from version ${data.from_version} to version ${data.to_version}: `
          + `${data.counts.added} added, ${data.counts.removed} removed, ${data.counts.changed} changed.`;
      renderChanges();
    } catch (error) {
      if (mine !== request || !panel.isConnected) return;
      // Keep what was already read and decided — a failed reload is
      // not an empty review.
      status.textContent = `Could not read the changes. ${error?.message || String(error)}`
        + (changes.length ? ' The changes below are still the earlier ones.' : '');
      retryBtn.hidden = false;
    }
  }
  retryBtn.addEventListener('click', () => {
    void (choice.options.length ? loadChanges() : loadVersions());
  });

  panel.querySelector('[data-review-close]').addEventListener('click', () => {
    panel.hidden = true;
    onClose?.();
  });
  choice.addEventListener('change', loadChanges);
  panel.querySelectorAll('[data-review-all]').forEach((btn) => {
    btn.addEventListener('click', () => {
      decisions = new Map(changes.map((c) => [c.id, btn.dataset.reviewAll]));
      syncCount();
    });
  });
  panel.querySelector('[data-review-use]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    const chosenFrom = choice.value;
    const chosenDecisions = JSON.stringify(Object.fromEntries(decisions));
    try {
      const data = await (await apiFetch(`${base}/changes/apply`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          from_revision_id: chosenFrom,
          to_revision_id: artifact.revisionId,
          decisions: Object.fromEntries(decisions),
        }),
      })).json();
      if (!panel.isConnected) return;
      if (choice.value !== chosenFrom
          || JSON.stringify(Object.fromEntries(decisions)) !== chosenDecisions) {
        status.textContent = 'Your choices changed while the reviewed text was being prepared, so it was not used. Press the button again when ready.';
        return;
      }
      await onUseDraft?.(data);
    } catch (error) {
      status.textContent = `Could not prepare the reviewed text. ${error?.message || String(error)}`;
    } finally {
      btn.disabled = false;
    }
  });
  panel.querySelector('[data-review-word]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    const chosenFrom = choice.value;
    status.textContent = 'Preparing the Word file…';
    try {
      const res = await apiFetch(`${base}/export`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          format: 'docx', tracked_from_revision_id: chosenFrom,
          tracked_to_revision_id: artifact.revisionId,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(plainApiMessage(res.status, err.detail));
      }
      const blob = await res.blob();
      // RAG-D: an empty reply saved as a Word file and reported
      // "Downloaded" — refuse it plainly, like every other
      // create download (RAF-D).
      if (blob.size === 0) {
        throw new Error('The Word file came back empty, so nothing was saved to your device. Try again.');
      }
      // RAV-D: a 200 HTML/JSON error page (ended sign-in
      // behind a proxy) saved under this file name.
      // RAZ-D: a text/plain or type-less error body saved
      // as the Word file beside them.
      if (blob.type.startsWith('text/html')
          || blob.type.startsWith('application/json')
          || blob.type.startsWith('application/problem+json')
          || blob.type.startsWith('application/problem+xml')
          || blob.type.startsWith('application/xhtml+xml')
          || blob.type.startsWith('application/xml')
          || blob.type.startsWith('text/xml')
          || blob.type.startsWith('text/plain')
          || blob.type === ''
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || /\+xml(;|$)/.test(blob.type)) {
        throw new Error('The Word file came back as an error page, so nothing was downloaded. Sign in again, then retry.');
      }
      const disposition = res.headers.get('Content-Disposition') || '';
      const encoded = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1] || '';
      let decoded = '';
      try { decoded = decodeURIComponent(encoded); } catch { decoded = ''; }
      const name = decoded
        || disposition.match(/filename="([^"]+)"/)?.[1]
        || 'document-tracked.docx';
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url; link.download = name; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      // P51B106-F: the export note (tables/code as plain lines, or
      // no changes between the versions) was never shown here.
      const note = exportNoteText(res);
      status.textContent = `Downloaded ${name}.`
        + (note ? ` ${note}` : ' Word can accept or reject each marked change.')
        + (choice.value !== chosenFrom
          ? ' It marks the version you had picked when you pressed download.' : '');
    } catch (error) {
      const reason = error?.message || String(error);
      status.textContent = `Could not download the Word file. ${reason}`
        + (reason.includes('Nothing was downloaded')
          ? '' : ' Nothing was downloaded.');
    } finally {
      btn.disabled = false;
    }
  });

  async function loadVersions() {
    retryBtn.hidden = true;
    try {
      const { versions } = await (await apiFetch(`${base}/versions`)).json();
      if (!panel.isConnected) return;
      const older = versions.filter(({ revision_id }) =>
        revision_id !== artifact.revisionId && validArtifactRevisionId(revision_id));
      for (const version of older) {
        choice.add(new Option(`Version ${version.version}`, version.revision_id));
      }
      if (!older.length) {
        status.textContent = 'There is no older saved version yet. Save a new version, then review what changed.';
        choice.disabled = true;
        return;
      }
      await loadChanges();
    } catch (error) {
      if (!panel.isConnected) return;
      status.textContent = `Could not load saved versions. ${error?.message || String(error)}`;
      retryBtn.hidden = false;
    }
  }
  void loadVersions();
  return { get fromVersion() { return fromVersion; } };
}
