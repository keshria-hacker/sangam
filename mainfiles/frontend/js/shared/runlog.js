/**
 * RunLog — shared live execution log component (Sangam-native).
 *
 * Used by Code Agent, Design, Agent mode, and (later) Teams/Learn.
 * Renders thought / tool_call / tool_result / done / error steps.
 * One implementation, no copy-paste.
 */
import { escapeHtml, plainToolName, plainToolSubject } from './utils.js';
import { onLiveEvent } from './live_events.js';
import { fileChangePreviewHtml } from './file_diff_preview.js';


/**
 * Append a step to a log container. Returns the created element.
 * step: { kind, content, tool }
 */
export function appendStep(logEl, step, { signal } = {}) {
  const div = document.createElement('div');
  div.className = `rl-step rl-${step.kind}`;
  const text = step.content || '';
  if (step.kind === 'deduplicated') {
    // P33-AUTO-AGENT: this intent already ran; the steps below are
    // the original run re-shown, not a second execution.
    div.innerHTML = `<div class="rl-thought"><i class="fa-solid fa-copy" aria-hidden="true"></i> ${escapeHtml(text)}</div>`;
  } else if (step.kind === 'thought') {
    if (!text || text === 'Agent starting…' || text === 'Starting code agent…') return div;
    // Q1-CALM: the per-turn tool-selection record (tool names +
    // relevance scores) is developer depth. The main flow gets one
    // plain line; the exact record stays one click deeper. The
    // recorded step itself is unchanged.
    if (text.startsWith('Tools selected for this turn')) {
      div.innerHTML = `<details class="rl-result rl-detail">`
        + `<summary>Chose the tools for this step</summary>`
        + `<pre>${escapeHtml(text)}</pre></details>`;
    } else {
      div.innerHTML = `<div class="rl-thought">${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
    }
  } else if (step.kind === 'tool_call') {
    // Q1-CALM: plain activity first ("create a note — Shopping");
    // raw arguments one click deeper, never JSON in the main flow.
    const subject = plainToolSubject(step.tool_args) || plainToolSubject(text);
    div.innerHTML = `<div class="rl-tool"><i class="fa-solid fa-wrench" aria-hidden="true"></i> <span title="${escapeHtml(step.tool || '')}">${escapeHtml(plainToolName(step.tool))}${subject ? ` — ${escapeHtml(subject)}` : ''}</span></div>`
      + (text ? `<details class="rl-detail"><summary>See details</summary><pre>${escapeHtml(text.slice(0, 3000))}</pre></details>` : '');
  } else if (step.kind === 'tool_result') {
    const ok = !text.includes('"error"');
    div.innerHTML = `<details class="rl-result ${ok ? '' : 'rl-error'}">`
      + `<summary>${ok ? 'Done' : 'Something went wrong'} — ${escapeHtml(plainToolName(step.tool))}</summary>`
      + `<pre>${escapeHtml(text.slice(0, 3000))}</pre></details>`;
    // Owner law: agent actions are visible AND undoable. Chat tool
    // calls render an Undo card; the agent run log buried the server
    // undo descriptor in raw JSON with no button. Offer the same
    // one-click Undo here when the descriptor says delete is safe.
    let undoPath = null;
    try {
      const parsed = JSON.parse(text);
      if (parsed?.undo?.kind === 'delete' && typeof parsed.undo.path === 'string'
          && parsed.undo.path.startsWith('/')) undoPath = parsed.undo.path;
    } catch { /* not JSON — no undo descriptor */ }
    if (undoPath) {
      const undoBtn = document.createElement('button');
      undoBtn.type = 'button';
      undoBtn.className = 'btn-secondary btn-sm rl-undo';
      undoBtn.textContent = 'Undo';
      undoBtn.addEventListener('click', async () => {
        if (undoBtn.disabled) return;
        undoBtn.disabled = true;
        try {
          const { apiDelete } = await import('./http.js');
          await apiDelete(undoPath);
          undoBtn.textContent = 'Undone';
        } catch {
          undoBtn.disabled = false;
          undoBtn.textContent = 'Undo failed — try again';
        }
      });
      div.appendChild(undoBtn);
    }
  } else if (step.kind === 'usage') {
    // T9: final usage event from the agent SSE stream. Tokens are
    // shown always; cost only when the run's model is priced, never
    // a fabricated number for an unpriced model.
    const u = step.usage || {};
    const cost = (u.cost_known && typeof u.cost_usd === 'number')
      ? `$${String(Math.round(u.cost_usd * 1e6) / 1e6)}`
      : 'cost unknown (unpriced model)';
    div.innerHTML = `<div class="rl-usage"><i class="fa-solid fa-coins" aria-hidden="true"></i> `
      + `${u.total_tokens ?? 0} tokens`
      + ` (${u.prompt_tokens ?? 0} in / ${u.completion_tokens ?? 0} out) · ${escapeHtml(cost)}</div>`;
  } else if (step.kind === 'stage') {
    // Phase 3 P3-4: run-lifecycle stage line — stage name, status, and
    // the recorded output excerpt. Status is text, never colour-only.
    const stageName = (step.stage || 'stage').replace(/-/g, ' ');
    const status = step.stage_status || '';
    const label = status === 'started' ? 'started'
      : status === 'completed' ? 'done'
      : status === 'skipped' ? 'skipped' : status;
    const output = text.replace(/^Stage (started|completed|skipped):\s*\S+\s*—?\s*/, '')
      .replace(/^Lifecycle started:\s*\S+\s*/, '');
    div.innerHTML = `<div class="rl-stage"><i class="fa-solid fa-list-check" aria-hidden="true"></i> `
      + `<strong>${escapeHtml(stageName)}</strong> · ${escapeHtml(label)}`
      + (output ? `<span class="rl-args">${escapeHtml(output.slice(0, 300))}</span>` : '')
      + `</div>`;
  } else if (step.kind === 'blast_radius') {
    // Phase 3 P3-15: what depends on the file the run just edited —
    // callers, dependent files, covering tests. Text, never colour-only.
    div.innerHTML = `<div class="rl-blast"><i class="fa-solid fa-diagram-project" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'review') {
    // Phase 3 P3-37/P3-56: a recorded review verdict step (fresh-context
    // or ponytail review/audit). Previously this kind had no branch and
    // the verdict was invisible in the run log — a genuine bug fixed
    // here: review findings are text, never colour-only.
    div.innerHTML = `<div class="rl-review"><i class="fa-solid fa-magnifying-glass" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'reuse_ladder') {
    // Phase 3 P3-56: the recorded reuse-ladder rung for the run — which
    // rung the pre-check stopped at, or that rungs 3-7 apply in-run.
    div.innerHTML = `<div class="rl-ladder"><i class="fa-solid fa-recycle" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'test_gate') {
    // Phase 4 P4-E3: the wired test-gate verdict — declared command,
    // source, exit code and passed/failed/untested status. Text,
    // never colour-only: an "untested" gate is a fact, not a pass.
    div.innerHTML = `<div class="rl-test-gate"><i class="fa-solid fa-vial-circle-check" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'decision') {
    // Phase 3 P3-68: the typed-decision step — the question, the
    // probability distribution, the threshold and the outcome
    // (acted / routed-to-human). Text, never colour-only: a routed
    // decision is a routing, not a failure.
    div.innerHTML = `<div class="rl-decision"><i class="fa-solid fa-gauge-high" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'decision_conflict') {
    // Phase 3 P3-15: the run's change contradicts a recorded learning
    // and is held until an override is recorded. The conflicting
    // decision, its reason, and its decider are quoted in the text.
    div.innerHTML = `<div class="rl-conflict"><i class="fa-solid fa-scale-balanced" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'plan') {
    // P17-PLAN: the annotatable plan — the review card itself is
    // rendered by the Code Agent tab (and, P19-PLAN, by chat Agent
    // mode); the log keeps the plain line.
    div.innerHTML = `<div class="rl-plan"><i class="fa-solid fa-list-check" aria-hidden="true"></i> ${escapeHtml(text)}</div>`;
  } else if (step.kind === 'plan_decision') {
    // P19-PLAN: the recorded plan decision — status as text, never
    // colour-only.
    div.innerHTML = `<div class="rl-plan"><i class="fa-solid fa-list-check" aria-hidden="true"></i> ${escapeHtml(text)}</div>`;
  } else if (step.kind === 'done' || step.kind === 'answer') {
    div.innerHTML = `<div class="rl-done"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> ${escapeHtml(text).replace(/\n/g, '<br>')}</div>`;
  } else if (step.kind === 'error') {
    if (step.approval_id) {
      logEl.querySelector(`[data-approval-id="${CSS.escape(step.approval_id)}"]`)
        ?.dispatchEvent(new Event('sangam:approval-expired'));
    }
    div.innerHTML = `<div class="rl-error-msg"><i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i> ${escapeHtml(text)}</div>`;
  } else if (step.kind === 'approval_needed' && step.tool === 'ask_user') {
    // P8-AGENT-2 ask_user: the agent asked a question and is waiting.
    // Answer with an option button or free text; the answer rides the
    // approval decision's edited_instruction back to the loop.
    if (step.approval_id) div.dataset.approvalId = step.approval_id;
    const options = step.tool_args?.options || [];
    div.innerHTML = `<div class="rl-approval">
      <i class="fa-solid fa-circle-question" aria-hidden="true"></i>
      <span><strong>The agent asks:</strong> ${escapeHtml(text)}</span>
      <span class="rl-approval-btns">
        ${options.map((o) => `<button type="button" class="btn-secondary btn-sm" data-ask-option="${escapeHtml(o)}">${escapeHtml(o)}</button>`).join('')}
      </span>
      <span class="rl-ask-row">
        <input type="text" data-ask-input maxlength="1000"
               aria-label="Your answer" placeholder="Type your answer">
        <button type="button" class="btn-primary btn-sm" data-ask-send>Answer</button>
        <button type="button" class="btn-secondary btn-sm" data-ask-decline>Decline</button>
      </span><span role="status"></span></div>`;
    const status = div.querySelector('[role="status"]');
    const input = div.querySelector('[data-ask-input]');
    let submitted = false;
    const send = async (approved, answer) => {
      if (submitted) return;
      submitted = true;
      div.querySelectorAll('button, input').forEach((el) => { el.disabled = true; });
      status.textContent = 'Sending…';
      try {
        const { apiFetch } = await import('./http.js');
        await apiFetch(`/approvals/${encodeURIComponent(step.approval_id)}/decide`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ approved, edited_instruction: answer || '',
                                 reason: approved ? '' : 'declined to answer' }),
          signal,
        });
        status.textContent = approved ? `Answered: ${answer}` : 'Declined.';
      } catch (error) {
        submitted = false;
        div.querySelectorAll('button, input').forEach((el) => { el.disabled = false; });
        status.textContent = `Could not send answer. ${error.message}`;
      }
    };
    div.querySelectorAll('[data-ask-option]').forEach((btn) => {
      btn.addEventListener('click', () => send(true, btn.dataset.askOption));
    });
    div.querySelector('[data-ask-send]')?.addEventListener('click', () => {
      const answer = input.value.trim();
      if (answer) send(true, answer);
      else status.textContent = 'Type an answer first, or pick an option.';
    });
    input?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') div.querySelector('[data-ask-send]')?.click();
    });
    div.querySelector('[data-ask-decline]')?.addEventListener('click',
      () => send(false, ''));
    div.addEventListener('sangam:approval-expired', () => {
      status.textContent = 'Question expired.';
      div.querySelectorAll('button, input').forEach((el) => { el.disabled = true; });
    });
  } else if (step.kind === 'approval_needed') {
    if (step.approval_id) div.dataset.approvalId = step.approval_id;
    // P3-68: when the approval follows a typed decision, the decision
    // summary rides at the end of the content (after " — ") — render
    // it as its own line so the probabilities are visible, not cut off
    // by the 160-char args slice.
    const decisionIdx = text.indexOf(' — Typed decision ');
    const decisionText = decisionIdx >= 0 ? text.slice(decisionIdx + 3) : '';
    let argsText = decisionIdx >= 0 ? text.slice(0, decisionIdx) : text;
    argsText = argsText.replace(/^Approval needed:\s*\S+\(/, '(');
    // Q1-CALM: the ask is plain ("create a note — Shopping"); the
    // raw argument JSON is one click deeper, still there to judge.
    const subject = plainToolSubject(step.tool_args) || plainToolSubject(argsText);
    div.innerHTML = `<div class="rl-approval">
      <i class="fa-solid fa-shield-halved" aria-hidden="true"></i>
      <span class="rl-approval-main"><strong>Allow Sangam to ${escapeHtml(plainToolName(step.tool))}${subject ? ` — ${escapeHtml(subject)}` : ''}?</strong>
      <span class="settings-hint">Nothing runs until you approve it. Deny stops this step; approving covers this one call only.</span>
      ${fileChangePreviewHtml(step)}
      ${argsText ? `<details class="rl-detail"><summary>See details</summary><pre>${escapeHtml(argsText.slice(0, 1000))}</pre></details>` : ''}</span>
      ${decisionText ? `<div class="rl-decision-line"><i class="fa-solid fa-gauge-high" aria-hidden="true"></i> ${escapeHtml(decisionText)}</div>` : ''}
      <span class="rl-approval-btns">
        <button type="button" class="btn-primary btn-sm" data-approve="1">Approve</button>
        <button type="button" class="btn-secondary btn-sm" data-approve="0">Deny</button>
      </span><span role="status"></span></div>`;
    const buttons = div.querySelectorAll('[data-approve]');
    const group = div.querySelector('.rl-approval-btns');
    const status = div.querySelector('[role="status"]');
    let submitted = false;
    let submittedFrom;
    let closed = false;
    const setDisabled = (disabled) => buttons.forEach((button) => { button.disabled = disabled; });
    // Q1-CALM: the same approval can be decided in the strip while
    // this card is showing. When that happens, close this card as
    // decided instead of leaving live Approve/Deny buttons for a
    // second decision (the double-approval path).
    const unsubscribe = step.approval_id ? onLiveEvent((event) => {
      if (event?.type !== 'approvals_changed'
          || event.approval_id !== step.approval_id || submitted) return;
      finish(event.decision === 'denied' ? 'Denied' : 'Approved');
      group.remove();
    }) : null;
    function finish(message) {
      if (closed) return;
      unsubscribe?.();
      const focused = group.contains(document.activeElement) || (submittedFrom && document.activeElement === document.body);
      closed = true;
      setDisabled(true);
      status.textContent = message;
      signal?.removeEventListener('abort', stopped);
      if (focused) {
        status.tabIndex = -1;
        status.focus({ preventScroll: true });
      }
    }
    const stopped = () => finish('Request stopped.');
    div.addEventListener('sangam:approval-expired', () => finish('Approval expired.'));
    if (signal?.aborted) stopped();
    else signal?.addEventListener('abort', stopped, { once: true });
    if (!step.approval_id) {
      finish('This approval request has no identifier.');
    }
    buttons.forEach((btn) => {
      btn.addEventListener('click', async () => {
        if (submitted || closed) return;
        submitted = true;
        submittedFrom = document.activeElement === btn ? btn : null;
        const approved = btn.dataset.approve === '1';
        setDisabled(true);
        status.textContent = 'Submitting decision…';
        try {
          const { apiFetch } = await import('./http.js');
          if (!div.isConnected || closed) return;
          await apiFetch(`/agent/approve/${encodeURIComponent(step.approval_id)}`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ approved }), signal,
          });
          if (closed) return;
          finish(approved ? 'Approved' : 'Denied');
          group.remove();
        } catch (error) {
          if (closed || !div.isConnected) return;
          if (error.status === 404) {
            finish('This approval is no longer available.');
            return;
          }
          submitted = false;
          setDisabled(false);
          status.textContent = `Could not send decision. ${error.message}`;
          if (submittedFrom && document.activeElement === document.body) submittedFrom.focus();
          submittedFrom = null;
        }
      });
    });
  }
  if (div.innerHTML) {
    logEl.appendChild(div);
    logEl.scrollTop = logEl.scrollHeight;
  }
  return div;
}

/** Clear a log container. */
export function clearLog(logEl) {
  logEl.innerHTML = '';
}
