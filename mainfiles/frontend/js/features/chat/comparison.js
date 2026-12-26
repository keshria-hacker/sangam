import { apiFetch } from '../../shared/http.js';
import { validArtifactId, validArtifactRevisionId } from '../../shared/artifact_preview.js';

function readChat(id, signal) {
  // Stabilisation batch 5 (D-STAB5-4): GET /chats/{id} returns one page
  // (latest 200). Comparison diffs whole conversations, so page through
  // with `before` cursors until the server says nothing older remains.
  // A response without pagination fields is a whole history (stubs and
  // older servers), so one page is enough there; an empty page ends the
  // walk even if has_more is stale.
  return (async () => {
    const messages = [];
    let before;
    let chat = null;
    for (;;) {
      const query = before ? `?limit=200&before=${encodeURIComponent(before)}` : '?limit=200';
      const page = await apiFetch(`/chats/${encodeURIComponent(id)}${query}`, { signal })
        .then((response) => response.json());
      if (!chat) chat = page;
      const pageMessages = Array.isArray(page.messages) ? page.messages : [];
      messages.unshift(...pageMessages);
      if (pageMessages.length === 0 || page.has_more !== true) break;
      before = pageMessages[0].id;
      if (!before) break;
    }
    return { ...chat, messages };
  })();
}

function attachments(message) {
  const files = [...(message.file_ids || [])].sort();
  const media = (message.media || []).map(({ id }) => id).sort();
  return [files, media];
}

function evidence(message) {
  return [message.tool_calls || [], message.citations || [], message.artifacts || []];
}

function firstDifference(left, right) {
  const sharedLength = Math.min(left.length, right.length);
  for (let index = 0; index < sharedLength; index += 1) {
    const before = left[index];
    const after = right[index];
    if (before.role !== after.role || before.content !== after.content) return { index, reason: 'text' };
    if ((before.model || '') !== (after.model || '')) return { index, reason: 'model' };
    if (JSON.stringify(attachments(before)) !== JSON.stringify(attachments(after))) {
      return { index, reason: 'attachments' };
    }
    if (JSON.stringify(evidence(before)) !== JSON.stringify(evidence(after))) return { index, reason: 'evidence' };
  }
  if (left.length === right.length) return null;
  return { index: sharedLength, reason: 'length', longer: left.length > right.length ? 'current' : 'comparison' };
}

function describeDifference(difference) {
  if (!difference) return 'Both conversations have the same messages.';
  const message = difference.index + 1;
  if (difference.reason === 'model') return `The model differs at message ${message}.`;
  if (difference.reason === 'attachments') return `Attachments differ at message ${message}.`;
  if (difference.reason === 'evidence') return `Saved evidence differs at message ${message}.`;
  if (difference.reason === 'length') return `The ${difference.longer} conversation continues at message ${message}.`;
  return `The first difference is at message ${message}.`;
}

function messageMetadata(message) {
  const summary = [];
  if (message.model) summary.push(message.model);
  const fileCount = message.file_ids?.length || 0;
  if (fileCount) summary.push(`${fileCount} attached ${fileCount === 1 ? 'file' : 'files'}`);
  for (const media of message.media || []) {
    if (media.filename) summary.push(media.filename);
  }
  for (const citation of message.citations || []) {
    const name = citation.title || citation.url;
    if (name) summary.push(`Source: ${name}`);
  }
  const toolCount = message.tool_calls?.length || 0;
  const artifactCount = message.artifacts?.length || 0;
  if (toolCount) summary.push(`${toolCount} tool ${toolCount === 1 ? 'call' : 'calls'}`);
  if (artifactCount) summary.push(`${artifactCount} ${artifactCount === 1 ? 'artifact' : 'artifacts'}`);
  return summary;
}

function appendSource(container, text) {
  const source = document.createElement('pre');
  source.className = 'artifact-source';
  source.tabIndex = 0;
  source.setAttribute('role', 'region');
  source.setAttribute('aria-label', 'Evidence source');
  source.textContent = text.length > 64000 ? `${text.slice(0, 64000)}\n\nPreview truncated at 64,000 characters.` : text;
  container.append(source);
}

function evidenceButton(label, action) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn-secondary btn-sm';
  button.textContent = label;
  button.addEventListener('click', action);
  return button;
}

function evidenceDetails(label, load, signal) {
  const details = document.createElement('details');
  const title = document.createElement('summary');
  title.textContent = label;
  const body = document.createElement('div');
  details.append(title, body);
  let loading = false;
  let loaded = false;
  async function display() {
    if (loading || loaded || !details.open || signal.aborted) return;
    loading = true;
    const status = document.createElement('p');
    status.setAttribute('role', 'status');
    status.textContent = 'Loading evidence…';
    body.replaceChildren(status);
    try {
      const render = await load();
      if (signal.aborted || !body.isConnected) return;
      body.replaceChildren();
      render(body, title);
      loaded = true;
    } catch (error) {
      if (signal.aborted || !body.isConnected) return;
      status.textContent = `Could not load evidence. ${error?.message || String(error)}`;
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.textContent = 'Retry preview';
      retry.addEventListener('click', () => {
        title.focus();
        void display();
      });
      body.replaceChildren(status, retry);
    } finally {
      loading = false;
    }
  }
  details.addEventListener('toggle', display);
  return details;
}

function renderDifferenceEvidence(chatId, message, signal, openEvidence) {
  const evidence = document.createElement('div');
  evidence.className = 'chat-compare-evidence';
  const validId = (id) => typeof id === 'string' && /^[a-f0-9]{12}$/.test(id);
  if (validId(chatId) && validId(message.id)) {
    const messageId = message.id;
    const openAttachment = (attachmentId, kind) => openEvidence(signal, tabs =>
      tabs.openChatAttachmentWorkspace({ chatId, messageId, attachmentId, kind }));
    const fileNames = new Map((message.files || [])
      .filter((file) => validId(file?.id) && file.filename)
      .map((file) => [file.id, file.filename]));
    for (const [index, id] of (message.file_ids || []).entries()) {
      if (!validId(id)) continue;
      evidence.append(evidenceDetails(fileNames.get(id) || `Attached file ${index + 1}`, async () => {
        const path = `/chats/${chatId}/messages/${messageId}/attachments/${id}`;
        const file = await (await apiFetch(path, { signal })).json();
        return (body, title) => {
          title.textContent = file.filename || title.textContent;
          appendSource(body, file.preview || 'No extracted text is available.');
          body.append(evidenceButton('Open file in tab', () => openAttachment(id, 'file')));
        };
      }, signal));
    }
    for (const media of message.media || []) {
      if (!validId(media?.id) || (media.kind !== 'image' && media.kind !== 'audio')) continue;
      const label = media.filename ? `Open ${media.filename} in tab` : `Open ${media.kind} in tab`;
      evidence.append(evidenceButton(label, () => openAttachment(media.id, media.kind)));
    }
  }
  for (const artifact of message.artifacts || []) {
    if (!artifact || typeof artifact !== 'object') continue;
    const label = typeof artifact.title === 'string' && artifact.title ? artifact.title : 'Artifact';
    const id = artifact.saved_artifact?.id;
    const revisionId = artifact.saved_artifact?.revision_id;
    const linked = validArtifactId(id) && validArtifactRevisionId(revisionId);
    if (!linked && typeof artifact.content !== 'string') continue;
    evidence.append(evidenceDetails(label, async () => {
      if (!linked) return (body) => appendSource(body, artifact.content);
      const query = new URLSearchParams({ revision_id: revisionId });
      const saved = await (await apiFetch(`/artifacts/${id}?${query}`, { signal })).json();
      if (saved.id !== id || saved.revision_id !== revisionId) throw new Error('The saved revision did not match this request.');
      return (body, title) => {
        title.textContent = `${saved.title || label} · Version ${saved.version}`;
        appendSource(body, saved.content || '');
        body.append(evidenceButton('Open revision in tab', () => openEvidence(signal,
          tabs => tabs.openArtifactWorkspace(id, { revisionId }))));
      };
    }, signal));
  }
  // SG-0086 Gap 9: a citation's excerpt is evidence too — Chat renders the
  // same citation behind a "Preview source" disclosure, but Compare's
  // metadata line names sources only and this evidence block covered
  // attachments and artifacts alone. The difference message's citations
  // get the same disclosure here, built with DOM APIs like the rest of
  // this module (no fetch needed — the excerpt is already in the message);
  // the field order and 2400-character slice match citationMarkup in
  // message_view.js, and a citation with no excerpt text gets none
  // (nothing to expose). Other messages keep the summary line, as
  // attachments and artifacts do.
  for (const citation of message.citations || []) {
    if (!citation || typeof citation !== 'object') continue;
    const excerpt = [citation.content, citation.snippet, citation.text, citation.reason]
      .find((value) => typeof value === 'string' && value.trim());
    if (!excerpt) continue;
    const title = citation.title || citation.label || citation.filename
      || (typeof citation.text === 'string' && citation.text ? citation.text.slice(0, 80) : 'Source');
    const details = document.createElement('details');
    details.className = 'citation-preview';
    const summary = document.createElement('summary');
    summary.textContent = 'Preview source';
    const name = document.createElement('span');
    name.className = 'sr-only';
    name.textContent = ` ${title}`;
    summary.append(name);
    const body = document.createElement('p');
    body.textContent = excerpt.slice(0, 2400);
    details.append(summary, body);
    evidence.append(details);
  }
  return evidence.childElementCount ? evidence : null;
}

function renderConversation(pane, chat, difference, signal, openEvidence) {
  pane.querySelector('h3').textContent = chat.title || 'Untitled conversation';
  const list = pane.querySelector('ol');
  list.replaceChildren();
  const fragment = document.createDocumentFragment();
  for (const [index, message] of chat.messages.entries()) {
    const item = document.createElement('li');
    const role = document.createElement('strong');
    role.textContent = message.role === 'user' ? 'You' : message.role === 'assistant' ? 'Assistant' : 'System';
    if (index === difference?.index) {
      item.setAttribute('data-first-difference', '');
      item.tabIndex = -1;
      item.setAttribute('aria-label', `First difference, message ${index + 1}. ${role.textContent}.`);
    }
    const text = document.createElement('p');
    text.textContent = message.content;
    item.append(role, text);
    const metadata = messageMetadata(message);
    if (metadata.length) {
      const context = document.createElement('p');
      context.className = 'settings-hint chat-compare-metadata';
      context.textContent = metadata.join(' · ');
      item.append(context);
    }
    if (index === difference?.index) {
      const evidence = renderDifferenceEvidence(chat.id, message, signal, openEvidence);
      if (evidence) item.append(evidence);
    }
    fragment.append(item);
  }
  list.append(fragment);
}

export function openChatComparison(chatId, trigger) {
  if (document.getElementById('chatCompareDialog')) return;
  const dialog = document.createElement('dialog');
  dialog.id = 'chatCompareDialog';
  dialog.className = 'chat-compare-dialog';
  dialog.setAttribute('aria-labelledby', 'chatCompareTitle');
  dialog.innerHTML = `
    <header>
      <h2 id="chatCompareTitle">Compare conversations</h2>
      <form method="dialog"><button type="submit" class="btn-secondary btn-sm" autofocus>Close</button></form>
    </header>
    <p class="settings-hint">Compares the text of two saved conversations, message by message — model, attachments, saved evidence and length — and jumps to the first difference. No model call; nothing is generated here.</p>
    <div class="chat-compare-controls">
      <label>Compare with <select class="provider-key-input" disabled></select></label>
      <button type="button" class="btn-secondary btn-sm" data-jump-difference hidden>Jump to difference</button>
      <button type="button" class="btn-secondary btn-sm" data-retry hidden>Retry</button>
    </div>
    <p class="settings-hint" role="status"></p>
    <div class="chat-compare-grid" hidden>
      <section aria-label="Current conversation"><h3></h3><ol tabindex="0" aria-label="Current messages"></ol></section>
      <section aria-label="Comparison conversation"><h3></h3><ol tabindex="0" aria-label="Comparison messages"></ol></section>
    </div>`;
  const select = dialog.querySelector('select');
  const status = dialog.querySelector('[role="status"]');
  const retry = dialog.querySelector('[data-retry]');
  const jump = dialog.querySelector('[data-jump-difference]');
  const grid = dialog.querySelector('.chat-compare-grid');
  const [leftPane, rightPane] = grid.children;
  const lifetime = new AbortController();
  let activeComparison;
  let restoreFocus = true;

  async function openEvidence(signal, selectTab) {
    try {
      const tabs = await import('../tabs/tabs.js');
      if (signal.aborted || !dialog.open) return;
      const id = selectTab(tabs);
      if (!id) {
        status.textContent = 'Close another workspace before opening this evidence.';
        return;
      }
      restoreFocus = false;
      dialog.close();
      document.getElementById(`tab-${id}`)?.focus();
    } catch (error) {
      if (!signal.aborted && dialog.open) {
        status.textContent = `Could not open evidence. ${error?.message || String(error)}`;
      }
    }
  }

  async function compareSelected() {
    activeComparison?.abort();
    const controller = new AbortController();
    activeComparison = controller;
    retry.hidden = true;
    jump.hidden = true;
    grid.hidden = true;
    status.textContent = 'Loading both conversations…';
    try {
      const [left, right] = await Promise.all([
        readChat(chatId, controller.signal), readChat(select.value, controller.signal),
      ]);
      if (controller.signal.aborted) return;
      const difference = firstDifference(left.messages, right.messages);
      renderConversation(leftPane, left, difference, controller.signal, openEvidence);
      renderConversation(rightPane, right, difference, controller.signal, openEvidence);
      grid.hidden = false;
      jump.hidden = !difference;
      status.textContent = describeDifference(difference);
    } catch (error) {
      if (controller.signal.aborted) return;
      status.textContent = `Could not load the comparison. ${error.message}`;
      retry.hidden = false;
    }
  }

  async function loadChoices() {
    retry.hidden = true;
    status.textContent = 'Loading saved conversations…';
    try {
      const response = await apiFetch('/chats', { signal: lifetime.signal });
      const chats = (await response.json()).filter((chat) => chat.id !== chatId);
      if (lifetime.signal.aborted) return;
      select.replaceChildren(...chats.map((chat) => new Option(chat.title || 'Untitled conversation', chat.id)));
      select.disabled = !chats.length;
      if (chats.length) await compareSelected();
      else status.textContent = 'Save another conversation to compare it here.';
    } catch (error) {
      if (lifetime.signal.aborted) return;
      status.textContent = `Could not load saved conversations. ${error.message}`;
      retry.hidden = false;
    }
  }

  dialog.addEventListener('close', () => {
    lifetime.abort();
    activeComparison?.abort();
    dialog.remove();
    if (restoreFocus && trigger?.getClientRects().length) trigger.focus();
  }, { once: true });
  select.addEventListener('change', compareSelected);
  retry.addEventListener('click', () => select.value ? compareSelected() : loadChoices());
  jump.addEventListener('click', () => {
    let firstMessage;
    for (const pane of grid.children) {
      const message = pane.querySelector('[data-first-difference]');
      if (!message) continue;
      pane.querySelector('ol').scrollTop = message.offsetTop;
      firstMessage ||= message;
    }
    firstMessage?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    firstMessage?.focus({ preventScroll: true });
  });
  document.body.append(dialog);
  dialog.showModal();
  loadChoices();
}
