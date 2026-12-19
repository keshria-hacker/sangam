/**
 * Agent mode — tool-using chat loop (Sangam-native).
 * Streams POST /api/agent/run SSE into an assistant message node:
 * thought/tool steps as cards, final answer as the message body.
 * The calling Chat view owns the request and its cancellation signal.
 */
import { apiFetch, parseSSE, plainApiMessage } from '../../shared/http.js';
import { getSetting } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';
import { appendStep } from '../../shared/runlog.js';

// P33-AUTO-AGENT: one idempotency key per agent-mode intent
// (scoped to the exact message+model), kept while the outcome is
// unknown (network failure, status 0, dropped stream) so a retry
// re-shows the original run; rotated after a definitive answer
// or a stop, so sending the same message again still runs.
let agentIntent = null;


/**
 * Run agent mode for a user message. Appends an assistant node with
 * live step cards, then the final answer. Returns the answer text.
 */
export async function runAgentGeneration({ content, model, messagesEl, scrollToBottom, signal, planFirst = false }) {
  if (signal.aborted) return '';
  const node = document.createElement('div');
  node.className = 'msg assistant agent-mode-msg';
  node.setAttribute('role', 'article');
  node.innerHTML = `
    <div class="msg-avatar" aria-hidden="true"><i class="fa-solid fa-robot" aria-hidden="true"></i></div>
    <div class="msg-body">
      <div class="msg-meta"><span class="msg-author">${escapeHtml(model?.name || 'Agent')}</span>
      <span class="msg-agent-badge"><i class="fa-solid fa-robot" aria-hidden="true"></i> agent mode</span></div>
      <div class="agent-steps"></div>
      <article class="assistant-response" data-test-id="assistant-response"></article>
      <p class="sr-only" role="status" data-agent-status></p>
    </div>`;
  messagesEl.appendChild(node);
  scrollToBottom(true);
  const stepsEl = node.querySelector('.agent-steps');
  const bodyEl = node.querySelector('.assistant-response');
  // D-A11Y-3: the only live region in agent mode — terminal outcomes and
  // approval requests only (per-step chatter stays silent, as in Design
  // Studio). The reply article itself is never a live region (D-A11Y-2).
  const statusEl = node.querySelector('[data-agent-status]');

  let answer = '';
  let pendingApproval = null;
  let planCard = null;

  // P19-PLAN: the Plan first review card. Same shape as the Code
  // Agent plan card (shared ca-plan-* styles): edit any step, add a
  // note, or skip a step, then approve to start or reject — nothing
  // has been done yet, and tool approvals still ask during the run.
  const renderPlanCard = (step) => {
    const planSteps = Array.isArray(step.tool_args?.steps)
      ? step.tool_args.steps : [];
    const card = document.createElement('section');
    card.className = 'ca-plan-card';
    card.setAttribute('aria-label', 'Review the plan');
    const heading = document.createElement('h4');
    heading.textContent = 'Review the plan';
    const hint = document.createElement('p');
    hint.className = 'settings-hint';
    hint.textContent = 'Nothing has been done yet. Edit any step, add a note, or skip a step. Approving starts exactly this version — skipped steps are not done, and changes still ask first.';
    const list = document.createElement('ol');
    list.className = 'ca-plan-steps';
    const rows = planSteps.map((planStep, i) => {
      const li = document.createElement('li');
      li.className = 'ca-plan-step';
      const textLabel = document.createElement('label');
      textLabel.textContent = `Step ${i + 1}`;
      const text = document.createElement('textarea');
      text.rows = 2;
      text.value = planStep.text || '';
      text.setAttribute('aria-label', `Step ${i + 1} text`);
      textLabel.append(text);
      const comment = document.createElement('input');
      comment.type = 'text';
      comment.placeholder = 'Note for the agent (optional)';
      comment.setAttribute('aria-label', `Note on step ${i + 1}`);
      const skipLabel = document.createElement('label');
      skipLabel.className = 'ca-plan-skip';
      const skip = document.createElement('input');
      skip.type = 'checkbox';
      skipLabel.append(skip, document.createTextNode(' Skip this step'));
      li.append(textLabel, comment, skipLabel);
      list.append(li);
      return { planStep, text, comment, skip };
    });
    const status = document.createElement('p');
    status.className = 'settings-hint';
    status.setAttribute('role', 'status');
    const actions = document.createElement('div');
    actions.className = 'ca-plan-actions';
    const approveBtn = document.createElement('button');
    approveBtn.type = 'button';
    approveBtn.className = 'btn-primary';
    approveBtn.textContent = 'Approve and start';
    const rejectBtn = document.createElement('button');
    rejectBtn.type = 'button';
    rejectBtn.className = 'btn-secondary';
    rejectBtn.textContent = 'Reject plan';
    actions.append(approveBtn, rejectBtn);
    const isChanged = () => rows.some(({ planStep, text, comment, skip }) => skip.checked
      || text.value.trim() !== (planStep.text || '') || comment.value.trim());
    const syncLabel = () => {
      approveBtn.textContent = isChanged()
        ? 'Approve with changes and start' : 'Approve and start';
      const allSkipped = rows.every(({ skip }) => skip.checked);
      const emptyStep = rows.some(({ text, skip }) => !skip.checked && !text.value.trim());
      approveBtn.disabled = allSkipped || emptyStep;
      status.textContent = allSkipped
        ? 'Every step is skipped — unskip at least one, or reject the plan.'
        : emptyStep ? 'A step is empty — write it or skip it.' : '';
    };
    card.addEventListener('input', syncLabel);
    card.addEventListener('change', syncLabel);
    const setEnabled = (enabled) => {
      card.querySelectorAll('textarea, input, button')
        .forEach((el) => { el.disabled = !enabled; });
      if (enabled) syncLabel();
    };
    const decide = async (decision) => {
      setEnabled(false);
      status.textContent = decision === 'approve' ? 'Approving…' : 'Rejecting…';
      try {
        const annotations = rows
          .filter(({ planStep, text, comment, skip }) => skip.checked
            || text.value.trim() !== (planStep.text || '') || comment.value.trim())
          .map(({ planStep, text, comment, skip }) => ({
            step_id: planStep.id, text: text.value,
            comment: comment.value, skipped: skip.checked,
          }));
        const res = await apiFetch('/agent/plan/decide', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            approval_id: step.approval_id, decision, annotations,
          }),
          signal,
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        status.textContent = data.status === 'rejected'
          ? 'Plan rejected. Nothing was done.'
          : 'Approved — starting the plan you reviewed.';
        statusEl.textContent = status.textContent;
      } catch (err) {
        if (signal.aborted) return;
        status.textContent = `Could not decide: ${err?.message || err} You can fix it and try again.`;
        setEnabled(true);
      }
    };
    approveBtn.addEventListener('click', () => decide('approve'));
    rejectBtn.addEventListener('click', () => decide('reject'));
    card.append(heading, hint, list, actions, status);
    card.dataset.approvalId = step.approval_id || '';
    card.expirePlan = () => {
      setEnabled(false);
      status.textContent = 'Plan review expired. Nothing was done.';
    };
    stepsEl.append(card);
    statusEl.textContent = 'Plan ready — review the steps, then approve or reject.';
    heading.setAttribute('tabindex', '-1');
    heading.focus();
    return card;
  };

  const intentScope = JSON.stringify([content, model?.id || '', Boolean(planFirst)]);
  if (!agentIntent || agentIntent.scope !== intentScope) {
    agentIntent = { scope: intentScope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
  }
  try {
    const res = await apiFetch('/agent/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        message: content,
        model: model?.id || '',
        idempotency_key: agentIntent.key,
        // SG-0045: honour the "Default max steps" setting instead of the
        // old hardcoded 8. Clamped to the /agent/run backend limit of 15.
        max_steps: Math.max(1, Math.min(15, Number(getSetting('agentMaxSteps')) || 8)),
        // P19-PLAN: opt-in Plan first — steps for approval before
        // anything is changed; per-tool approval still applies.
        plan_first: Boolean(planFirst),
      }),
      signal,
    });
    for await (const { event, data } of parseSSE(res.body)) {
      signal.throwIfAborted();
      if (event === 'error') throw new Error(data);
      if (!data) continue;
      const step = JSON.parse(data);
      if (step.kind === 'end') {
        agentIntent = null;
        // The run is not finished while an approval is still pending —
        // claiming so would mislead a screen-reader user into thinking
        // no action is needed. The step's own status announces the
        // Approve/Deny outcome when it is decided (runlog.js).
        statusEl.textContent = pendingApproval === 'plan'
          ? 'Agent run paused — plan review needed'
          : pendingApproval
            ? `Agent run paused — approval needed for tool ${pendingApproval}`
            : (answer ? 'Agent response complete' : 'Agent run finished');
        return answer;
      }
      if (step.kind === 'answer') {
        answer = step.content;
        bodyEl.innerHTML = `<p>${escapeHtml(answer).replace(/\n/g, '<br>')}</p>`;
      } else if (step.kind === 'plan' && step.approval_id
          && Array.isArray(step.tool_args?.steps)) {
        // P19-PLAN: the waiting plan gets the review card, not a
        // plain log line.
        planCard = renderPlanCard(step);
        pendingApproval = 'plan';
        scrollToBottom(true);
      } else {
        const card = appendStep(stepsEl, step, { signal });
        if (step.kind === 'approval_needed') {
          pendingApproval = step.tool || 'unknown';
          statusEl.textContent = `Approval needed for tool ${pendingApproval}`;
        }
        if (step.kind === 'plan_decision') pendingApproval = null;
        if (step.kind === 'error' && step.approval_id
            && planCard?.dataset.approvalId === step.approval_id) {
          planCard.expirePlan();
          pendingApproval = null;
        }
        if (card.isConnected) scrollToBottom(true);
      }
    }
    throw new Error('The Agent stream ended before completion.');
  } catch (err) {
    if (signal.aborted || err?.name === 'AbortError') {
      agentIntent = null;
      statusEl.textContent = 'Agent run stopped.';
      if (!answer) bodyEl.innerHTML = '<p class="msg-stopped"><i>Stopped.</i></p>';
    } else {
      if (err?.status && err.status !== 0) agentIntent = null;
      statusEl.textContent = `Agent run failed: ${err?.message || err}`;
      appendStep(stepsEl, { kind: 'error', content: String(err?.message || err) });
      showToast({ type: 'warning', title: 'Agent mode', message: 'Agent run failed.' });
    }
  }
  return '';
}
