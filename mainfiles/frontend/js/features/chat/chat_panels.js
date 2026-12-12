/**
 * Chat panels (P8-CHAT-1): side chat, ask-other-models tabs, and
 * version-preserving assistant edit. Side/multi answers are ephemeral
 * until the user explicitly keeps one in the chat.
 */
import { apiPatch, apiPost } from '../../shared/http.js';
import { renderMarkdown } from '../../shared/markdown.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { getModels } from '../../core/state.js';

function openDialog(title, bodyHtml) {
  document.querySelector('[data-chat-panel]')?.close();
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog chat-panel-dialog';
  dialog.dataset.chatPanel = '';
  dialog.setAttribute('aria-label', title);
  dialog.innerHTML = `<h2>${escapeHtml(title)}</h2>${bodyHtml}`;
  dialog.addEventListener('close', () => dialog.remove(), { once: true });
  document.body.appendChild(dialog);
  dialog.showModal();
  return dialog;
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
  let last = null;
  dialog.querySelector('[data-side-close]').addEventListener('click', () => dialog.close());
  keep.addEventListener('click', async () => {
    if (!last) return;
    keep.disabled = true;
    try {
      await keepExchange(chatId, last.question, last.answer, last.model, onKept);
      dialog.close();
    } catch (error) {
      status.textContent = `Could not add it. ${error.message}`;
      keep.disabled = false;
    }
  });
  dialog.querySelector('[data-side-ask]').addEventListener('click', async (event) => {
    const question = q.value.trim();
    if (!question) { status.textContent = 'Type a question first.'; return; }
    event.currentTarget.disabled = true;
    status.textContent = 'Asking…';
    try {
      const data = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/side-ask`,
        { question, message_id: messageId || null, model: modelId || null })).json();
      last = { question, answer: data.answer, model: data.model };
      answerBox.innerHTML = renderMarkdown(data.answer);
      answerBox.hidden = false;
      keep.hidden = false;
      status.textContent = 'Not saved yet — Add to chat keeps it.';
    } catch (error) {
      status.textContent = `Could not ask. ${error.message}`;
    } finally {
      event.currentTarget.disabled = false;
    }
  });
  q.focus();
}

/** Ask other models: same prompt, 2–4 models, tabbed answers. */
export function openMultiAsk({ chatId, initialPrompt, onKept }) {
  const models = getModels();
  const dialog = openDialog('Ask other models', `
    <p class="settings-hint">Send one prompt to two to four models and
    compare the answers side by side in tabs. Nothing is saved unless
    you keep an answer.</p>
    <label>Prompt
      <textarea class="provider-key-input" data-multi-q rows="3">${escapeHtml(initialPrompt || '')}</textarea></label>
    <fieldset class="chat-panel-models"><legend>Models</legend>
      ${models.map((m) => `<label><input type="checkbox" value="${escapeHtml(m.id)}">
        ${escapeHtml(m.name || m.id)}</label>`).join('') || '<p>No models connected.</p>'}
    </fieldset>
    <p role="status" data-multi-status></p>
    <div data-multi-results></div>
    <div class="chat-panel-actions">
      <button type="button" class="btn-secondary" data-multi-close>Close</button>
      <button type="button" class="btn-primary" data-multi-ask>Ask models</button>
    </div>`);
  const status = dialog.querySelector('[data-multi-status]');
  const resultsBox = dialog.querySelector('[data-multi-results]');
  dialog.querySelector('[data-multi-close]').addEventListener('click', () => dialog.close());
  dialog.querySelector('[data-multi-ask]').addEventListener('click', async (event) => {
    const prompt = dialog.querySelector('[data-multi-q]').value.trim();
    const chosen = [...dialog.querySelectorAll('[data-multi-models] input:checked, .chat-panel-models input:checked')]
      .map((input) => input.value).slice(0, 4);
    if (!prompt) { status.textContent = 'Type a prompt first.'; return; }
    if (chosen.length < 2) { status.textContent = 'Choose at least two models.'; return; }
    event.currentTarget.disabled = true;
    status.textContent = `Asking ${chosen.length} models…`;
    try {
      const data = await (await apiPost(
        `/chats/${encodeURIComponent(chatId)}/multi-ask`,
        { content: prompt, models: chosen })).json();
      status.textContent = 'Not saved yet — keep the answer you like.';
      resultsBox.innerHTML = `
        <div role="tablist" aria-label="Model answers" class="chat-panel-tabs">
          ${data.results.map((r, i) => `<button type="button" role="tab"
            aria-selected="${i === 0}" data-multi-tab="${i}">${escapeHtml(
              models.find((m) => m.id === r.model)?.name || r.model)}</button>`).join('')}
        </div>
        ${data.results.map((r, i) => `<section role="tabpanel" data-multi-panel="${i}"
            ${i ? 'hidden' : ''}>
            ${r.error ? `<p class="settings-hint">This model did not answer: ${escapeHtml(r.error)}</p>`
                      : `<div class="chat-panel-answer">${renderMarkdown(r.answer)}</div>
                         <button type="button" class="btn-secondary btn-sm"
                           data-multi-keep="${i}">Keep this answer in the chat</button>`}
          </section>`).join('')}`;
      resultsBox.querySelectorAll('[data-multi-tab]').forEach((tab) => {
        tab.addEventListener('click', () => {
          resultsBox.querySelectorAll('[data-multi-tab]').forEach((t) =>
            t.setAttribute('aria-selected', String(t === tab)));
          resultsBox.querySelectorAll('[data-multi-panel]').forEach((panel) => {
            panel.hidden = panel.dataset.multiPanel !== tab.dataset.multiTab;
          });
        });
      });
      resultsBox.querySelectorAll('[data-multi-keep]').forEach((button) => {
        button.addEventListener('click', async () => {
          const result = data.results[Number(button.dataset.multiKeep)];
          button.disabled = true;
          try {
            await keepExchange(chatId, prompt, result.answer, result.model, onKept);
            dialog.close();
          } catch (error) {
            status.textContent = `Could not keep it. ${error.message}`;
            button.disabled = false;
          }
        });
      });
    } catch (error) {
      status.textContent = `Could not ask. ${error.message}`;
    } finally {
      event.currentTarget.disabled = false;
    }
  });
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
  dialog.querySelector('[data-edit-close]').addEventListener('click', () => dialog.close());
  dialog.querySelector('[data-edit-save]').addEventListener('click', async (event) => {
    const content = dialog.querySelector('[data-edit-text]').value;
    if (!content.trim()) {
      dialog.querySelector('[data-edit-status]').textContent = 'The reply cannot be empty.';
      return;
    }
    event.currentTarget.disabled = true;
    try {
      const saved = await (await apiPatch(
        `/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(message.id)}`,
        { content })).json();
      dialog.close();
      onSaved?.(saved);
    } catch (error) {
      dialog.querySelector('[data-edit-status]').textContent =
        `Could not save. ${error.message}`;
      event.currentTarget.disabled = false;
    }
  });
}
