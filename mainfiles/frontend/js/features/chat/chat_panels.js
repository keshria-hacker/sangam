/**
 * Chat panels (P8-CHAT-1): side chat, ask-other-models tabs, and
 * version-preserving assistant edit. Side/multi answers are ephemeral
 * until the user explicitly keeps one in the chat.
 *
 * UI round 27: every spend/write here fires once (rewrite, drafts,
 * background command, keep), the risky-command confirmation is tied
 * to the exact command words, stale answers cannot be kept under
 * edited words, validation marks and focuses the blamed field, load
 * errors retry in place, long lists are capped with a showing-note,
 * and closing a panel returns focus to where it was opened from.
 */
import { apiPatch, apiPost } from '../../shared/http.js';
import { renderMarkdown } from '../../shared/markdown.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { getModels } from '../../core/state.js';

function openDialog(title, bodyHtml) {
  const existing = document.querySelector('[data-chat-panel]');
  // Focus returns to the opener on close; replacing an open panel
  // keeps the original opener, not a button inside the old panel.
  const restoreTo = existing?._restoreTo
    || (document.activeElement instanceof HTMLElement ? document.activeElement : null);
  existing?.close();
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog chat-panel-dialog';
  dialog.style.overflowWrap = 'anywhere';
  dialog.dataset.chatPanel = '';
  dialog.setAttribute('aria-label', title);
  dialog.innerHTML = `<h2>${escapeHtml(title)}</h2>${bodyHtml}`;
  dialog._restoreTo = restoreTo;
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (restoreTo?.isConnected && restoreTo.getClientRects().length
        && (document.activeElement === document.body
          || !document.activeElement?.isConnected)) {
      restoreTo.focus();
    }
  }, { once: true });
  document.body.appendChild(dialog);
  dialog.showModal();
  return dialog;
}

/* RY-A: Back/Escape/Close used to close a panel mid-write (rewrite
   apply, keep, save) — the result or failure then landed unseen —
   and silently threw away typed words (side question, edit text).
   One guard for every panel: busy refuses in plain words in the
   panel's own status line; dirty asks inline (a confirm overlay
   would be inert under the modal). Programmatic success closes call
   dialog.close() directly and are not second-guessed. */
function requestPanelClose(dialog) {
  if (dialog.requestClose) { dialog.requestClose(); return; }
  if (dialog.dispatchEvent(new Event('cancel', { cancelable: true }))) {
    dialog.close();
  }
}
function guardPanelClose(dialog, { busy, dirty, status }) {
  let askRow = null;
  dialog.addEventListener('cancel', (event) => {
    if (askRow && !askRow.hidden) {
      event.preventDefault();
      askRow.hidden = true;
      return;
    }
    if (busy?.()) {
      event.preventDefault();
      if (status) {
        status.textContent = 'Wait a moment — this is still working. '
          + 'Nothing is lost; close when it finishes.';
      }
      return;
    }
    if (!dirty?.()) return;
    event.preventDefault();
    if (!askRow) {
      askRow = document.createElement('div');
      askRow.className = 'chat-panel-actions';
      askRow.innerHTML = '<span role="alert">Discard your typed words? '
        + 'They have not been saved.</span>'
        + '<button type="button" class="btn-secondary" data-guard-keep>'
        + 'Keep editing</button>'
        + '<button type="button" class="btn-secondary" data-guard-discard>'
        + 'Discard my words</button>';
      askRow.querySelector('[data-guard-keep]')
        .addEventListener('click', () => {
          askRow.hidden = true;
          dialog.querySelector('textarea, input')?.focus();
        });
      askRow.querySelector('[data-guard-discard]')
        .addEventListener('click', () => {
          if (!busy?.()) dialog.close();
        });
      dialog.appendChild(askRow);
    }
    askRow.hidden = false;
    askRow.querySelector('[data-guard-keep]').focus();
  });
}

// Plain validation: say what is needed, mark the exact field, and
// put the cursor there. Typing in the field clears the mark.
function markInvalid(field, status, message) {
  status.textContent = message;
  if (field) {
    field.setAttribute('aria-invalid', 'true');
    field.focus();
    field.addEventListener('input', () => field.removeAttribute('aria-invalid'),
      { once: true });
    field.addEventListener('change', () => field.removeAttribute('aria-invalid'),
      { once: true });
  }
}

async function keepExchange(chatId, question, answer, model, onKept) {
  await apiPost(`/chats/${encodeURIComponent(chatId)}/append-exchange`,
                { question, answer, model });
  showToast({ type: 'success', title: 'Added to the chat' });
  onKept?.();
}

/** Side chat: ask about this conversation without adding to it. */
export function openSideChat({ chatId, messageId, modelId, onKept }) {
  const dialog = openDialog('Side chat', `
    <p class="settings-hint">Ask about this conversation. Nothing is added
    to the chat unless you choose “Add to chat”.</p>
    <label>Your side question
      <textarea class="provider-key-input" data-side-q rows="3"></textarea></label>
    <p role="status" data-side-status></p>
    <div class="chat-panel-answer" data-side-answer hidden></div>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-side-close>Close</button>
      <button type="button" class="btn-secondary" data-side-keep hidden>Add to chat</button>
      <button type="button" class="btn-primary" data-side-ask>Ask</button>
    </div>`);
  const q = dialog.querySelector('[data-side-q]');
  const status = dialog.querySelector('[data-side-status]');
  const answerBox = dialog.querySelector('[data-side-answer]');
  const keep = dialog.querySelector('[data-side-keep]');
  const askBtn = dialog.querySelector('[data-side-ask]');
  let last = null;
  let sideBusy = false;
  let keepBusy = false;
  const syncSide = () => {
    askBtn.disabled = sideBusy || keepBusy;
    keep.disabled = sideBusy || keepBusy;
    // Keep adds the exact pair that was asked. Once the words change,
    // the answer below is for the earlier question — say so and hold
    // Keep until the words match again or a fresh answer arrives.
    const stale = last && q.value.trim() !== last.question;
    keep.hidden = !last || stale;
    if (stale && !sideBusy) {
      status.textContent = 'Your question changed — the answer below is for your earlier question. Ask again for these words.';
    }
  };
  q.addEventListener('input', syncSide);
  dialog.querySelector('[data-side-close]').addEventListener('click', () => requestPanelClose(dialog));
  guardPanelClose(dialog, { busy: () => sideBusy || keepBusy,
    dirty: () => Boolean(q.value.trim() || last), status });
  keep.addEventListener('click', async () => {
    if (!last || keepBusy || sideBusy) return;
    keepBusy = true;
    syncSide();
    try {
      await keepExchange(chatId, last.question, last.answer, last.model, onKept);
      dialog.close();
    } catch (error) {
      status.textContent = `Could not add it. ${error.message}`;
    } finally {
      keepBusy = false;
      syncSide();
    }
  });
  askBtn.addEventListener('click', async () => {
    if (sideBusy || keepBusy) return;
    const question = q.value.trim();
    if (!question) { markInvalid(q, status, 'Type a question first.'); return; }
    sideBusy = true;
    status.textContent = 'Asking…';
    syncSide();
    try {
      const data = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/side-ask`,
        { question, message_id: messageId || null, model: modelId || null })).json();
      if (!dialog.isConnected) return;
      if (typeof data.answer !== 'string' || !data.answer.trim()) {
        status.textContent = 'The model did not answer. Try again.';
        return;
      }
      last = { question, answer: data.answer, model: data.model };
      answerBox.innerHTML = renderMarkdown(data.answer);
      answerBox.hidden = false;
      status.textContent = q.value.trim() === question
        ? 'Not saved yet — Add to chat keeps it.'
        : 'Your question changed while asking — the answer below is for your earlier question. Ask again for these words.';
    } catch (error) {
      if (dialog.isConnected) status.textContent = `Could not ask. ${error.message}`;
    } finally {
      sideBusy = false;
      syncSide();
    }
  });
  q.focus();
}

/** Ask other models: same prompt, 2–4 models, tabbed answers. */
export function openMultiAsk({ chatId, initialPrompt, onKept }) {
  const allModels = getModels();
  const models = allModels.slice(0, 50);
  const dialog = openDialog('Ask other models', `
    <p class="settings-hint">Send one prompt to two to four models and
    compare the answers side by side in tabs. Nothing is saved unless
    you keep an answer.</p>
    <label>Prompt
      <textarea class="provider-key-input" data-multi-q rows="3">${escapeHtml(initialPrompt || '')}</textarea></label>
    <fieldset class="chat-panel-models"><legend>Models</legend>
      ${models.map((m) => `<label><input type="checkbox" value="${escapeHtml(m.id)}">
        ${escapeHtml(m.name || m.id)}</label>`).join('') || '<p>No models connected.</p>'}
      ${allModels.length > models.length
        ? `<p class="settings-hint">Showing the first ${models.length} of ${allModels.length} models.</p>` : ''}
    </fieldset>
    <p role="status" data-multi-status></p>
    <div data-multi-results></div>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-multi-close>Close</button>
      <button type="button" class="btn-primary" data-multi-ask>Ask models</button>
    </div>`);
  const promptBox = dialog.querySelector('[data-multi-q]');
  const status = dialog.querySelector('[data-multi-status]');
  const resultsBox = dialog.querySelector('[data-multi-results]');
  const askBtn = dialog.querySelector('[data-multi-ask]');
  let multiBusy = false;
  let keepBusy = false;
  let askedSnapshot = null;
  const chosenNow = () => [...dialog.querySelectorAll('.chat-panel-models input:checked')]
    .map((input) => input.value);
  const syncMulti = () => {
    askBtn.disabled = multiBusy || keepBusy;
    const stale = askedSnapshot
      && (promptBox.value.trim() !== askedSnapshot.prompt
        || chosenNow().join('\n') !== askedSnapshot.chosen.join('\n'));
    resultsBox.querySelectorAll('[data-multi-keep]').forEach((button) => {
      button.disabled = multiBusy || keepBusy || Boolean(stale);
    });
    if (stale && !multiBusy) {
      status.textContent = 'Your prompt or model pick changed — the answers below are for your earlier prompt. Ask again for these words.';
    }
    return stale;
  };
  promptBox.addEventListener('input', syncMulti);
  dialog.querySelector('.chat-panel-models').addEventListener('change', syncMulti);
  dialog.querySelector('[data-multi-close]').addEventListener('click', () => requestPanelClose(dialog));
  guardPanelClose(dialog, { busy: () => multiBusy || keepBusy,
    dirty: () => promptBox.value !== (initialPrompt || '')
      || Boolean(askedSnapshot), status });
  askBtn.addEventListener('click', async () => {
    if (multiBusy || keepBusy) return;
    const prompt = promptBox.value.trim();
    const chosen = chosenNow();
    if (!prompt) { markInvalid(promptBox, status, 'Type a prompt first.'); return; }
    if (chosen.length < 2) {
      markInvalid(dialog.querySelector('.chat-panel-models input'), status,
        'Choose at least two models.');
      return;
    }
    if (chosen.length > 4) {
      // Never silently drop a ticked model the user meant to ask.
      markInvalid(dialog.querySelector('.chat-panel-models input:checked'), status,
        `Choose at most four models — untick ${chosen.length - 4} first.`);
      return;
    }
    multiBusy = true;
    status.textContent = `Asking ${chosen.length} models…`;
    syncMulti();
    try {
      const data = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/multi-ask`,
        { content: prompt, models: chosen })).json();
      if (!dialog.isConnected) return;
      const results = Array.isArray(data.results) ? data.results : [];
      askedSnapshot = { prompt, chosen };
      const answered = results.filter((r) => !r.error
        && typeof r.answer === 'string' && r.answer.trim());
      status.textContent = !answered.length
        ? 'No model answered. Nothing was saved — try again.'
        : answered.length < results.length
          ? 'Some models did not answer. Nothing is saved yet — keep the answer you like.'
          : 'Not saved yet — keep the answer you like.';
      resultsBox.innerHTML = results.length ? `
        <div role="tablist" aria-label="Model answers" class="chat-panel-tabs">
          ${results.map((r, i) => `<button type="button" role="tab"
            aria-selected="${i === 0}" tabindex="${i === 0 ? '0' : '-1'}" data-multi-tab="${i}">${escapeHtml(
              models.find((m) => m.id === r.model)?.name || r.model || `Model ${i + 1}`)}</button>`).join('')}
        </div>
        ${results.map((r, i) => `<section role="tabpanel" data-multi-panel="${i}"
            ${i ? 'hidden' : ''}>
            ${r.error || typeof r.answer !== 'string' || !r.answer.trim()
              ? `<p class="settings-hint">This model did not answer${r.error ? `: ${escapeHtml(r.error)}` : '.'}</p>`
              : `<div class="chat-panel-answer">${renderMarkdown(r.answer)}</div>
                 <button type="button" class="btn-secondary btn-sm"
                   data-multi-keep="${i}">Keep this answer in the chat</button>`}
          </section>`).join('')}` : '';
      const tabs = [...resultsBox.querySelectorAll('[data-multi-tab]')];
      const selectTab = (tab, focus = false) => {
        tabs.forEach((t) => {
          t.setAttribute('aria-selected', String(t === tab));
          t.tabIndex = t === tab ? 0 : -1;
        });
        resultsBox.querySelectorAll('[data-multi-panel]').forEach((panel) => {
          panel.hidden = panel.dataset.multiPanel !== tab.dataset.multiTab;
        });
        if (focus) tab.focus();
      };
      tabs.forEach((tab, index) => {
        tab.addEventListener('click', () => selectTab(tab));
        tab.addEventListener('keydown', (event) => {
          const next = { ArrowRight: index + 1, ArrowLeft: index - 1,
            Home: 0, End: tabs.length - 1 }[event.key];
          if (next === undefined) return;
          event.preventDefault();
          selectTab(tabs[(next + tabs.length) % tabs.length], true);
        });
      });
      resultsBox.querySelectorAll('[data-multi-keep]').forEach((button) => {
        button.addEventListener('click', async () => {
          if (keepBusy || multiBusy || syncMulti()) return;
          const result = results[Number(button.dataset.multiKeep)];
          keepBusy = true;
          syncMulti();
          try {
            await keepExchange(chatId, prompt, result.answer, result.model, onKept);
            dialog.close();
          } catch (error) {
            status.textContent = `Could not keep it. ${error.message}`;
          } finally {
            keepBusy = false;
            syncMulti();
          }
        });
      });
    } catch (error) {
      if (dialog.isConnected) status.textContent = `Could not ask. ${error.message}`;
    } finally {
      multiBusy = false;
      syncMulti();
    }
  });
  promptBox.focus();
}

/** Edit an assistant reply; the previous text stays as a version. */
export function openEditAssistant({ chatId, message, onSaved }) {
  const dialog = openDialog('Edit reply', `
    <p class="settings-hint">Your edit replaces the reply in the chat.
    The original stays available under the version pager on the message.</p>
    <label>Reply text
      <textarea class="provider-key-input" data-edit-text rows="12">${escapeHtml(message.content || '')}</textarea></label>
    <p role="status" data-edit-status></p>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-edit-close>Cancel</button>
      <button type="button" class="btn-primary" data-edit-save>Save edit</button>
    </div>`);
  const textBox = dialog.querySelector('[data-edit-text]');
  const status = dialog.querySelector('[data-edit-status]');
  const saveBtn = dialog.querySelector('[data-edit-save]');
  let saveBusy = false;
  dialog.querySelector('[data-edit-close]').addEventListener('click', () => requestPanelClose(dialog));
  guardPanelClose(dialog, { busy: () => saveBusy,
    dirty: () => textBox.value !== (message.content || ''), status });
  saveBtn.addEventListener('click', async () => {
    if (saveBusy) return;
    const content = textBox.value;
    if (!content.trim()) {
      markInvalid(textBox, status, 'The reply cannot be empty.');
      return;
    }
    saveBusy = true;
    saveBtn.disabled = true;
    status.textContent = 'Saving…';
    try {
      const saved = await (await apiPatch(
        `/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(message.id)}`,
        { content })).json();
      const changedAgain = textBox.value !== content;
      dialog.close();
      onSaved?.(saved);
      if (changedAgain) {
        showToast({ type: 'info',
          title: 'Saved the version you sent — newer typing in the box was not saved' });
      }
    } catch (error) {
      status.textContent = `Could not save. ${error.message}`;
    } finally {
      saveBusy = false;
      saveBtn.disabled = false;
    }
  });
  textBox.focus();
}

/** P8-CHAT-2 conversation overview map: cards, favourites, branches, lock. */
export async function openOverview({ chatId, onChanged }) {
  const dialog = openDialog('Conversation overview', `
    <p class="settings-hint">Every message as a card. Mark favourites,
    switch branches, or lock the chat read-only.</p>
    <p role="status" data-ov-status>Loading…</p>
    <div data-ov-body></div>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-ov-retry hidden>Try again</button>
      <button type="button" class="btn-secondary" data-ov-lock hidden></button>
      <button type="button" class="btn-secondary" data-ov-close>Close</button>
    </div>`);
  const closeBtn = dialog.querySelector('[data-ov-close]');
  closeBtn.addEventListener('click', () => requestPanelClose(dialog));
  const status = dialog.querySelector('[data-ov-status]');
  const body = dialog.querySelector('[data-ov-body]');
  const lockBtn = dialog.querySelector('[data-ov-lock]');
  const retryBtn = dialog.querySelector('[data-ov-retry]');
  let locked = false;
  let loadBusy = false;
  let lockBusy = false;
  const favBusy = new Set();
  const paintLock = () => {
    lockBtn.textContent = locked ? 'Unlock chat' : 'Lock chat (read-only)';
    lockBtn.disabled = lockBusy;
  };
  lockBtn.addEventListener('click', async () => {
    if (lockBusy) return;
    lockBusy = true;
    paintLock();
    try {
      const data = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/lock`,
        { locked: !locked })).json();
      locked = Boolean(data.locked);
      status.textContent = locked
        ? 'Locked. This chat is read-only until you unlock it.'
        : 'Unlocked. You can send and edit again.';
      onChanged?.();
    } catch (error) {
      status.textContent = `Could not change the lock. ${error.message}`;
    } finally {
      lockBusy = false;
      paintLock();
    }
  });
  async function loadOverview() {
    if (loadBusy) return;
    loadBusy = true;
    retryBtn.disabled = true;
    status.textContent = 'Loading…';
    try {
      const { apiGet } = await import('../../shared/http.js');
      const data = await (await apiGet(
        `/chats/${encodeURIComponent(chatId)}/overview`)).json();
      if (!dialog.isConnected) return;
      locked = Boolean(data.locked);
      const cards = Array.isArray(data.cards) ? data.cards : [];
      const shown = cards.slice(0, 100);
      status.textContent = data.summary
        ? `Summary: ${data.summary}` : `${cards.length} messages.`;
      const branches = Array.isArray(data.branches) ? data.branches : [];
      const branchHtml = [
        data.parent ? `<button type="button" class="btn-secondary btn-sm" data-ov-branch="${escapeHtml(data.parent.id)}">Parent: ${escapeHtml(data.parent.title)}</button>` : '',
        ...branches.slice(0, 20).map((b) => `<button type="button" class="btn-secondary btn-sm" data-ov-branch="${escapeHtml(b.id)}">Branch: ${escapeHtml(b.title)}</button>`),
      ].join(' ');
      body.innerHTML = `${branchHtml ? `<p>${branchHtml}</p>` : ''}
        ${branches.length > 20
          ? `<p class="settings-hint">Showing the first 20 of ${branches.length} branches.</p>` : ''}
        ${cards.length ? `<ol class="chat-overview-cards">${shown.map((c) => `
          <li class="chat-overview-card">
            <strong>${c.role === 'user' ? 'You' : 'Reply'} ${c.index + 1}</strong>
            ${c.model ? `<span class="settings-hint">${escapeHtml(c.model)}</span>` : ''}
            <p>${escapeHtml(c.excerpt || '')}</p>
            <span class="settings-hint">${[
              c.versions ? `${c.versions} earlier ${c.versions === 1 ? 'version' : 'versions'}` : '',
              c.citations ? `${c.citations} ${c.citations === 1 ? 'citation' : 'citations'}` : '',
              c.tool_calls ? `${c.tool_calls} tool ${c.tool_calls === 1 ? 'call' : 'calls'}` : '',
              c.artifacts ? `${c.artifacts} ${c.artifacts === 1 ? 'artifact' : 'artifacts'}` : '',
              c.has_media ? 'media' : '',
            ].filter(Boolean).join(' · ')}</span>
            <button type="button" class="btn-secondary btn-sm" data-ov-fav="${escapeHtml(c.message_id)}" aria-pressed="${Boolean(c.favourite)}">${c.favourite ? 'Favourite' : 'Mark favourite'}</button>
          </li>`).join('')}</ol>
        ${cards.length > shown.length
          ? `<p class="settings-hint">Showing the first ${shown.length} of ${cards.length} messages.</p>` : ''}`
        : '<p class="settings-hint">No messages in this conversation yet.</p>'}`;
      body.querySelectorAll('[data-ov-branch]').forEach((btn) => {
        btn.addEventListener('click', () => {
          btn.disabled = true;
          window.location.hash = `chat=${btn.dataset.ovBranch}`;
          window.location.reload();
        });
      });
      body.querySelectorAll('[data-ov-fav]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const id = btn.dataset.ovFav;
          if (favBusy.has(id)) return;
          favBusy.add(id);
          btn.disabled = true;
          const next = btn.getAttribute('aria-pressed') !== 'true';
          try {
            await apiPost(`/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(id)}/favourite`,
                          { favourite: next });
            btn.setAttribute('aria-pressed', String(next));
            btn.textContent = next ? 'Favourite' : 'Mark favourite';
          } catch (error) {
            status.textContent = `Could not save. ${error.message}`;
          } finally {
            favBusy.delete(id);
            btn.disabled = false;
          }
        });
      });
      retryBtn.hidden = true;
      lockBtn.hidden = false;
      paintLock();
      if (document.activeElement === retryBtn) lockBtn.focus();
    } catch (error) {
      if (!dialog.isConnected) return;
      status.textContent = `Could not load the overview. ${error.message}`;
      retryBtn.hidden = false;
      if (document.activeElement === document.body) retryBtn.focus();
    } finally {
      loadBusy = false;
      retryBtn.disabled = false;
    }
  }
  guardPanelClose(dialog, {
    busy: () => lockBusy || favBusy.size > 0, status });
  retryBtn.addEventListener('click', loadOverview);
  closeBtn.focus();
  await loadOverview();
}

/** P8-CHAT-2 response controls: rewrite styles + multiple drafts. */
export function openRewrite({ chatId, message, modelId, onSaved }) {
  const styles = [['shorter', 'Shorter'], ['longer', 'Longer'],
    ['simpler', 'Simpler'], ['casual', 'Casual'],
    ['professional', 'Professional']];
  const dialog = openDialog('Rewrite reply', `
    <p class="settings-hint">The current reply stays as an earlier
    version, so nothing is lost.</p>
    <div class="chat-panel-actions" role="group" aria-label="Rewrite style">
      ${styles.map(([v, label]) => `<button type="button" class="btn-secondary btn-sm" data-rw-style="${v}">${label}</button>`).join('')}
      <button type="button" class="btn-secondary btn-sm" data-rw-drafts>Show 3 drafts</button>
    </div>
    <p role="status" data-rw-status></p>
    <div data-rw-results></div>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-rw-close>Close</button>
    </div>`);
  const status = dialog.querySelector('[data-rw-status]');
  const resultsBox = dialog.querySelector('[data-rw-results]');
  let rwBusy = false;
  const syncRw = () => {
    dialog.querySelectorAll('[data-rw-style], [data-rw-drafts], [data-rw-use]')
      .forEach((btn) => { btn.disabled = rwBusy; });
  };
  dialog.querySelector('[data-rw-close]').addEventListener('click', () => requestPanelClose(dialog));
  guardPanelClose(dialog, { busy: () => rwBusy,
    dirty: () => Boolean(resultsBox.firstElementChild), status });
  dialog.querySelectorAll('[data-rw-style]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (rwBusy) return;
      rwBusy = true;
      status.textContent = 'Rewriting…';
      syncRw();
      try {
        await apiPost(`/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(message.id)}/rewrite`,
                      { style: btn.dataset.rwStyle, model: modelId || null });
        dialog.close();
        onSaved?.();
      } catch (error) {
        status.textContent = `Could not rewrite. ${error.message}`;
      } finally {
        rwBusy = false;
        syncRw();
      }
    });
  });
  dialog.querySelector('[data-rw-drafts]').addEventListener('click', async () => {
    if (rwBusy) return;
    rwBusy = true;
    status.textContent = 'Writing drafts…';
    syncRw();
    try {
      const data = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(message.id)}/drafts`,
        { count: 3, model: modelId || null })).json();
      if (!dialog.isConnected) return;
      const drafts = Array.isArray(data.drafts) ? data.drafts : [];
      const usable = drafts.filter((d) => !d.error
        && typeof d.draft === 'string' && d.draft.trim());
      status.textContent = !usable.length
        ? 'No draft came back. Nothing was saved — try again.'
        : usable.length < drafts.length
          ? 'Some drafts failed. Nothing is saved until you use a draft.'
          : 'Nothing is saved until you use a draft.';
      resultsBox.innerHTML = drafts.map((d, i) => d.error
        || typeof d.draft !== 'string' || !d.draft.trim()
        ? `<p class="settings-hint">Draft ${i + 1} failed${d.error ? `: ${escapeHtml(d.error)}` : '.'}</p>`
        : `<section class="chat-panel-answer">${renderMarkdown(d.draft)}
             <button type="button" class="btn-secondary btn-sm" data-rw-use="${i}">Use this draft</button>
           </section>`).join('');
      resultsBox.querySelectorAll('[data-rw-use]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          if (rwBusy) return;
          rwBusy = true;
          syncRw();
          try {
            await apiPatch(`/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(message.id)}`,
                           { content: drafts[Number(btn.dataset.rwUse)].draft });
            dialog.close();
            onSaved?.();
          } catch (error) {
            status.textContent = `Could not use it. ${error.message}`;
          } finally {
            rwBusy = false;
            syncRw();
          }
        });
      });
    } catch (error) {
      if (dialog.isConnected) status.textContent = `Could not write drafts. ${error.message}`;
    } finally {
      rwBusy = false;
      syncRw();
    }
  });
  dialog.querySelector('[data-rw-style]').focus();
}

/** P8-CHAT-2 background command: result returns to this chat. */
export function openBackgroundCommand({ chatId, modelId, onDone }) {
  const dialog = openDialog('Run a command in the background', `
    <p class="settings-hint">The command runs in your workspace and the
    result is added to this chat. Risky commands ask you to confirm;
    destructive ones are blocked.</p>
    <label>Command
      <input type="text" class="provider-key-input" data-cmd-text
             placeholder="git status"></label>
    <label class="popover-check"><input type="checkbox" data-cmd-resume>
      <span>Ask the model to continue from the result</span></label>
    <p role="status" data-cmd-status></p>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-cmd-close>Close</button>
      <button type="button" class="btn-primary" data-cmd-run aria-label="Run this command in the background">Run</button>
    </div>`);
  const status = dialog.querySelector('[data-cmd-status]');
  const input = dialog.querySelector('[data-cmd-text]');
  const resumeBox = dialog.querySelector('[data-cmd-resume]');
  const runBtn = dialog.querySelector('[data-cmd-run]');
  let cmdBusy = false;
  let cmdStarting = false;
  let cmdStarted = false;
  // Confirmation belongs to the exact words that were judged risky.
  // Any edit (or flipping the model-continue choice) asks again.
  let confirmedFor = null;
  const clearConfirm = () => {
    if (confirmedFor !== null) {
      confirmedFor = null;
      status.textContent = 'The command changed, so Sangam will check it again before running.';
    }
  };
  input.addEventListener('input', clearConfirm);
  resumeBox.addEventListener('change', clearConfirm);
  dialog.querySelector('[data-cmd-close]').addEventListener('click', () => requestPanelClose(dialog));
  guardPanelClose(dialog, { busy: () => cmdStarting,
    dirty: () => Boolean(input.value.trim()) && !cmdStarted, status });
  async function run() {
    if (cmdBusy) return;
    const command = input.value.trim();
    if (!command) { markInvalid(input, status, 'Type a command first.'); return; }
    const confirmAsk = confirmedFor === command;
    cmdBusy = true;
    cmdStarting = true;
    runBtn.disabled = true;
    status.textContent = 'Starting…';
    try {
      const job = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/background-command`,
        { command, confirm_ask: confirmAsk,
          resume_with_model: resumeBox.checked,
          model: modelId || null })).json();
      confirmedFor = null;
      cmdStarting = false;
      cmdStarted = true;
      status.textContent = 'Running in the background. The result will appear in this chat. You can close this panel.';
      const { apiFetch } = await import('../../shared/http.js');
      let polls = 0;
      let checkFailures = 0;
      let jobEtag = null;
      const poll = async () => {
        polls += 1;
        try {
          // FIX50-D: conditional 1.5 s poll — unchanged running
          // answer is 304/0 B; keep polling at the same cadence.
          const res = await apiFetch(
            `/chats/${encodeURIComponent(chatId)}/background-command/${encodeURIComponent(job.job_id)}`,
            { headers: jobEtag ? { 'X-Sangam-If-None-Match': jobEtag } : {} });
          checkFailures = 0;
          if (res.status === 304) {
            if (polls >= 40) {
              status.textContent = 'It is still running. The result will appear in this chat when it finishes.';
              onDone?.();
              return;
            }
            setTimeout(poll, 1500);
            return;
          }
          jobEtag = res.headers.get('etag') || jobEtag;
          const now = await res.json();
          if (now.status === 'running') {
            if (polls >= 40) {
              status.textContent = 'It is still running. The result will appear in this chat when it finishes.';
              onDone?.();
              return;
            }
            setTimeout(poll, 1500);
            return;
          }
          status.textContent = now.status === 'done'
            ? 'Done — the result is in the chat.' : `Failed: ${now.error || 'see the chat'}`;
          onDone?.();
        } catch {
          checkFailures += 1;
          if (checkFailures >= 5 || polls >= 40) {
            status.textContent = 'The command started, but Sangam could not check whether it finished. Look in the chat for its result before running it again.';
            onDone?.();
            return;
          }
          setTimeout(poll, 3000);
        }
      };
      setTimeout(poll, 1000);
      // Run stays disabled while this command is known to be running,
      // so it cannot be started twice from this panel.
    } catch (error) {
      const detail = error.detail || error.body?.detail;
      if (detail && detail.tier === 'ask' && !confirmAsk) {
        confirmedFor = command;
        status.textContent = `${detail.reason} Press Run again to confirm this exact command.`;
        runBtn.focus();
      } else if (detail && detail.tier === 'block') {
        confirmedFor = null;
        status.textContent = `Blocked: ${detail.reason} ${detail.recovery_hint || ''}`;
      } else {
        status.textContent = `Could not start. ${error.message}`;
      }
      cmdBusy = false;
      cmdStarting = false;
      runBtn.disabled = false;
    }
  }
  runBtn.addEventListener('click', run);
  input.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); void run(); }
  });
  input.focus();
}
