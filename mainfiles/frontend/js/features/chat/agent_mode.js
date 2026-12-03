/**
 * Agent mode — tool-using chat loop (Sangam-native).
 * Streams POST /api/agent/run SSE into an assistant message node:
 * thought/tool steps as cards, final answer as the message body.
 * The calling Chat view owns the request and its cancellation signal.
 */
import { apiFetch, parseSSE } from '../../shared/http.js';
import { getSetting } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { appendStep } from '../../shared/runlog.js';

console.log('[Module] agent_mode.js loaded');

/**
 * Run agent mode for a user message. Appends an assistant node with
 * live step cards, then the final answer. Returns the answer text.
 */
export async function runAgentGeneration({ content, model, messagesEl, scrollToBottom, signal }) {
  if (signal.aborted) return '';
  const node = document.createElement('div');
  node.className = 'msg assistant agent-mode-msg';
  node.setAttribute('role', 'article');
  node.innerHTML = `
    <div class="msg-avatar" aria-hidden="true"><i class="fa-solid fa-robot"></i></div>
    <div class="msg-body">
      <div class="msg-meta"><span class="msg-author">${escapeHtml(model?.name || 'Agent')}</span>
      <span class="msg-agent-badge"><i class="fa-solid fa-robot"></i> agent mode</span></div>
      <div class="agent-steps"></div>
      <article class="assistant-response" aria-live="polite"></article>
    </div>`;
  messagesEl.appendChild(node);
  scrollToBottom(true);
  const stepsEl = node.querySelector('.agent-steps');
  const bodyEl = node.querySelector('.assistant-response');

  let answer = '';

  try {
    const res = await apiFetch('/agent/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: content,
        model: model?.id || '',
        // SG-0045: honour the "Default max steps" setting instead of the
        // old hardcoded 8. Clamped to the /agent/run backend limit of 15.
        max_steps: Math.max(1, Math.min(15, Number(getSetting('agentMaxSteps')) || 8)),
      }),
      signal,
    });
    for await (const { event, data } of parseSSE(res.body)) {
      signal.throwIfAborted();
      if (event === 'error') throw new Error(data);
      if (!data) continue;
      const step = JSON.parse(data);
      if (step.kind === 'end') return answer;
      if (step.kind === 'answer') {
        answer = step.content;
        bodyEl.innerHTML = `<p>${escapeHtml(answer).replace(/\n/g, '<br>')}</p>`;
      } else {
        const card = appendStep(stepsEl, step, { signal });
        if (card.isConnected) scrollToBottom(true);
      }
    }
    throw new Error('The Agent stream ended before completion.');
  } catch (err) {
    if (signal.aborted || err?.name === 'AbortError') {
      if (!answer) bodyEl.innerHTML = '<p class="msg-stopped"><i>Stopped.</i></p>';
    } else {
      appendStep(stepsEl, { kind: 'error', content: String(err?.message || err) });
      showToast({ type: 'warning', title: 'Agent mode', message: 'Agent run failed.' });
    }
  }
  return '';
}
