/* Message DOM rendering only; streaming/logic lives in chat.js. */
import { copyTextToClipboard, escapeHtml, formatTime, syncScrollFade, webLink } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { ApiError, apiDelete, apiFetch, apiPatch, apiPost, getApiBaseUrl, plainApiMessage } from '../../shared/http.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';
import { addResponseOutline, finalizeMarkdownRender, linkWarnings, renderMarkdown } from '../../shared/markdown.js';
import { ARTIFACT_FRAME_CSP, artifactGuardScript, validArtifactId, validArtifactRevisionId } from '../../shared/artifact_ids.js';
import { PROVIDER_COLORS } from '../../shared/constants.js';
// P40-PERF
// needed when a message actually carries a chart artifact, so it
// loads on first chart (the react/figure artifact precedent below)
// instead of riding every first load. The mime check stays inline.
const isDataChartMime = (mime) => mime === 'application/vnd.sangam.bar-chart+json'
  || mime === 'application/vnd.sangam.line-chart+json';
import { getSetting } from '../../shared/settings_store.js';

// FIX6-SEC: avatar photo fallback without an inline onerror
// handler (inline handlers are what script-src 'unsafe-inline'
// exists for; app-generated markup should not need one). Error
// events do not bubble, so listen in the capture phase.
document.addEventListener('error', (event) => {
  const img = event.target;
  if (img?.classList?.contains('msg-avatar-photo') && img.dataset.fallback) {
    img.outerHTML = img.dataset.fallback;
  }
}, true);

// RR-E: only ApiError words (already plain) reach the person; a raw
// TypeError gets the plain fallback instead.
const plainMsg = (e, f = 'Try again in a moment.') => (e instanceof ApiError ? e.message : f);
const pendingChatActions = new WeakMap();
const renderedCharts = new WeakMap();
const validId = (id) => typeof id === 'string' && /^[a-f0-9]{12}$/.test(id);

function startChatAction(origin) {
  const workspace = origin.closest('.tool-tab-body, #chatView');
  if (!workspace) return () => {};
  pendingChatActions.set(workspace, (pendingChatActions.get(workspace) || 0) + 1);
  workspace.setAttribute('data-workspace-pending-action', '');
  return () => {
    const remaining = pendingChatActions.get(workspace) - 1;
    if (remaining) pendingChatActions.set(workspace, remaining);
    else {
      pendingChatActions.delete(workspace);
      workspace.removeAttribute('data-workspace-pending-action');
    }
  };
}

function addCodeDocumentActions(response, chatId, messageId) {
  const savedReply = /^[a-f0-9]{12}$/.test(chatId || '') && /^[a-f0-9]{12}$/.test(messageId || '');
  [...response.querySelectorAll('.code-block')].forEach((block, blockIndex) => {
    const code = block.querySelector('pre > code');
    const controls = block.querySelector('.code-block-controls');
    if (!controls || !code?.textContent.trim() || controls.querySelector('.open-code-document-btn')) return;
    const content = code.textContent;
    const language = /(?:^|\s)language-([a-z0-9_+#.-]{1,32})(?=\s|$)/i.exec(code.className)?.[1] || '';
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'copy-code-btn open-code-document-btn';
    button.textContent = 'Open code in Documents';
    const status = document.createElement('span');
    status.className = 'settings-hint code-document-status';
    status.setAttribute('role', 'status');
    // FIX41-A: secondary code actions live in the overflow menu
    // markdown.js built; Run (below) stays a visible primary.
    const moreMenu = controls.querySelector('.code-more-menu');
    (moreMenu || controls).append(button);
    // FIX43-A: status words ("Saving code…", incomplete warning)
    controls.after(status);

    let artifactId;
    button.addEventListener('click', async () => {
      if (button.disabled) return;
      button.disabled = true;
      status.textContent = '';
      let finish;
      try {
        const { getActiveTabId, openArtifactPreferred } = await import('../tabs/tabs.js');
        // FIX43-A: no visibility check here. Since FIX41 this button
        const originatingTab = getActiveTabId();
        if (savedReply || !artifactId) {
          finish = startChatAction(button);
          status.textContent = 'Saving code…';
          const path = savedReply ? `/chats/${chatId}/messages/${messageId}/code-document` : '/artifacts';
          const payload = savedReply ? { language, content } : {
            title: language ? `Chat code (${language})` : 'Chat code', type: 'code', language, content,
          };
          const result = await (await apiPost(path, payload)).json();
          if (!validArtifactId(result.id)) throw new Error('The server did not return a document.');
          artifactId = result.id;
          // SG-0246 (D-CODE-2): an incomplete file is saved verbatim
          // and the warning names the first issue — never blocked,
          // never silently fixed.
          const completeness = result.completeness;
          status.textContent = (completeness && completeness.complete === false
            && Array.isArray(completeness.issues) && completeness.issues.length)
            ? `This code looks incomplete: ${completeness.issues[0]} — saved as-is.`
            : '';
        }
        if (getActiveTabId() !== originatingTab) return;
        const opened = openArtifactPreferred(artifactId);
        if (opened && !opened.beside) document.getElementById(`tab-${opened.tabId}`)?.focus();
      } catch (error) {
        status.textContent = `Could not ${artifactId ? 'open' : 'save'} code. ${plainMsg(error)}`;
      } finally {
        button.disabled = false;
        finish?.();
      }
    });
    if (/^html?$/i.test(language)) {
      const preview = document.createElement('button');
      preview.type = 'button';
      preview.className = 'copy-code-btn preview-html-btn';
      preview.textContent = 'Preview';
      preview.setAttribute('aria-label', 'Preview HTML');
      preview.addEventListener('click', () => preview.dispatchEvent(
        new CustomEvent('sangam:preview-html', { bubbles: true, detail: content })));
      controls.insertBefore(preview, controls.querySelector('.copy-code-word-btn'));
    }
    // P8-CHAT-1: run Python blocks in the sandbox; edit a block in
    // place (previous reply kept as a version server-side).
    // FIX44-B
    // backend Run already accepts them, the button did not show.
    if (['python', 'py', 'python3', 'py3'].includes(language.toLowerCase())) {
      const run = document.createElement('button');
      run.type = 'button';
      run.className = 'copy-code-btn run-code-btn';
      run.dataset.testId = 'run-code-btn';
      run.textContent = 'Run';
      run.setAttribute('aria-label', 'Run this Python code');
      run.title = 'Run this Python safely here — it cannot open your files or use the internet';
      const output = document.createElement('pre');
      output.className = 'code-run-output';
      output.setAttribute('role', 'status');
      output.setAttribute('aria-label', 'Code run result');
      output.hidden = true;
      block.appendChild(output);
      run.addEventListener('click', async () => {
        // P51B123-C: disabling the focused Run dropped keyboard
        // focus to <body> for good; restore it when the run ends.
        const runHadFocus = document.activeElement === run;
        run.disabled = true;
        output.hidden = false;
        output.textContent = 'Running…';
        try {
          const data = await (await apiPost('/chat/code-run',
            { language: 'python', code: code.textContent })).json();
          const parts = [data.output || '', data.error || '',
                         data.result != null ? `Result: ${JSON.stringify(data.result)}` : '']
            .filter(Boolean);
          output.textContent = parts.join('\n') || 'It ran, but printed nothing.';
        } catch (error) {
          output.textContent = `Could not run. ${error.message}`;
        } finally {
          run.disabled = false;
          if (runHadFocus && document.activeElement === document.body
              && run.isConnected) run.focus({ preventScroll: true });
        }
      });
      const moreWrap = controls.querySelector('.code-more-wrap');
      if (moreWrap) controls.insertBefore(run, moreWrap);
      else controls.appendChild(run);
    }
    if (savedReply) {
      const edit = document.createElement('button');
      edit.type = 'button';
      edit.className = 'copy-code-btn edit-code-btn';
      edit.dataset.testId = 'edit-code-btn';
      edit.textContent = 'Edit code';
      edit.addEventListener('click', () => {
        if (block.querySelector('.code-edit-area')) return;
        const area = document.createElement('textarea');
        area.className = 'code-edit-area provider-key-input';
        area.value = code.textContent;
        area.rows = Math.min(20, Math.max(4, area.value.split('\n').length));
        area.setAttribute('aria-label', 'Edit this code block');
        const save = document.createElement('button');
        save.type = 'button';
        save.className = 'btn-primary btn-sm';
        save.textContent = 'Save code';
        const cancel = document.createElement('button');
        cancel.type = 'button';
        cancel.className = 'btn-secondary btn-sm';
        cancel.textContent = 'Cancel';
        const cleanup = () => { area.remove(); save.remove(); cancel.remove(); };
        cancel.addEventListener('click', cleanup);
        save.addEventListener('click', async () => {
          save.disabled = true;
          try {
            await apiPatch(`/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(messageId)}`,
                           { code_block_index: blockIndex, code: area.value });
            code.textContent = area.value;
            cleanup();
            showToast({ type: 'success', title: 'Code saved',
                        message: 'The earlier reply is kept as a version.' });
            document.dispatchEvent(new CustomEvent('sangam:reload-active-chat'));
          } catch (error) {
            showToast({ type: 'error', title: 'Could not save code', message: error.message });
            save.disabled = false;
          }
        });
        block.append(area, save, cancel);
        area.focus();
      });
      (controls.querySelector('.code-more-menu') || controls).appendChild(edit);
    }
  });
}

function wireArtifactActions(element, artifact, { source, chart }) {
  const type = chart ? 'chart' : 'artifact';
  const canSaveSource = source && typeof artifact.content === 'string' && artifact.content.trim()
    && (['doc', 'markdown', 'text', 'diagram', 'mermaid', 'code', 'html', 'design', 'react', 'figure'].includes(artifact.type)
      || ['text/plain', 'text/markdown', 'text/html', 'text/x-mermaid'].includes(artifact.mime));
  const reference = source && artifact.saved_artifact;
  let saved = validArtifactId(reference?.id) && validArtifactRevisionId(reference?.revision_id) ? reference : null;
  if (!saved && !chart && !canSaveSource) return;
  const controls = document.createElement('div');
  controls.className = 'chart-save-actions';
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'btn-secondary btn-sm';
  const original = document.createElement('button');
  original.type = 'button';
  original.className = 'btn-secondary btn-sm';
  original.textContent = 'Open original revision';
  const beside = document.createElement('button');
  beside.type = 'button';
  beside.className = 'btn-secondary btn-sm';
  beside.textContent = 'Open beside chat';
  beside.title = 'Open this beside the conversation so you can keep chatting while you edit';
  const status = document.createElement('span');
  status.className = 'settings-hint';
  status.setAttribute('role', 'status');
  const refresh = () => {
    button.textContent = saved ? `Open saved ${type}` : `Save ${type}`;
    original.hidden = !saved?.revision_id;
  };
  refresh();
  controls.append(button, beside, original, status);
  element.append(controls);
  async function open(revisionId = null) {
    // P38: from the conversation, artifacts open in the side panel
    // beside the chat by default (full tab if the user chose that).
    const { openArtifactPreferred } = await import('../tabs/tabs.js');
    if (!button.getClientRects().length || !saved) return;
    const opened = openArtifactPreferred(saved.id, { revisionId });
    if (opened && !opened.beside) document.getElementById(`tab-${opened.tabId}`)?.focus();
  }
  beside.addEventListener('click', async () => {
    if (beside.disabled) return;
    beside.disabled = true;
    try {
      if (!saved) {
        status.textContent = `Saving ${type}…`;
        const path = source ? `/chats/${source.chatId}/messages/${source.messageId}/artifacts/${source.index}` : '/artifacts';
        const payload = source ? {} : { title: chart.title, type: 'chart', content: artifact.content };
        const result = await (await apiPost(path, payload)).json();
        if (!validArtifactId(result.id)) throw new Error('The server did not return the saved artifact.');
        saved = result;
        if (source) artifact.saved_artifact = result;
        refresh();
      }
      const { openArtifactBesideChat } = await import('../tabs/tabs.js');
      const opened = openArtifactBesideChat(saved.id);
      status.textContent = opened?.beside
        ? 'Opened in the side panel — keep chatting beside it.'
        : 'Opened in a tab.';
    } catch (error) {
      status.textContent = `Could not open beside chat. ${plainMsg(error)}`;
    } finally {
      beside.disabled = false;
    }
  });
  original.addEventListener('click', () => {
    void open(saved?.revision_id).catch(() => { status.textContent = 'Could not open the original revision.'; });
  });
  button.addEventListener('click', async () => {
    if (button.disabled) return;
    button.disabled = true;
    const opening = Boolean(saved);
    let finish;
    try {
      if (opening) {
        await open();
        return;
      }
      finish = startChatAction(button);
      status.textContent = `Saving ${type}…`;
      const path = source ? `/chats/${source.chatId}/messages/${source.messageId}/artifacts/${source.index}` : '/artifacts';
      const payload = source ? {} : { title: chart.title, type: 'chart', content: artifact.content };
      const result = await (await apiPost(path, payload)).json();
      if (!validArtifactId(result.id) || (source && !validArtifactRevisionId(result.revision_id))) {
        throw new Error('The server did not return the saved artifact.');
      }
      saved = result;
      if (source) artifact.saved_artifact = result;
      status.textContent = 'Saved to Artifacts.';
      refresh();
    } catch (error) {
      status.textContent = `Could not ${opening ? 'open' : 'save'} ${type}. ${plainMsg(error)}`;
    } finally {
      button.disabled = false;
      finish?.();
    }
  });
}

export function getProviderInfo(model) {
  const providerId = model?.provider;
  if (!providerId) return { label: 'Unknown', state: 'offline', color: '#9AA1AC' };
  return {
    label: providerId,
    state: 'online',
    color: PROVIDER_COLORS[providerId] || '#9AA1AC',
  };
}


/** P46-CHAT: one expandable Thinking panel; real steps/reasoning, never invented. */
const THINKING_OPEN_KEY = 'sangam-thinking-open';

function thinkingRememberedOpen() {
  try {
    const value = localStorage.getItem(THINKING_OPEN_KEY);
    return value === null ? null : value === '1';
  } catch { return null; }
}

// P48-UI41: the remembered manual choice must not make the Show
// thinking setting dead. Changing the setting clears the memory,
// so Expand/Collapse in Settings is live again from the next reply.
if (typeof document !== 'undefined') {
  // A completed reply gets no more stream updates. Apply the same
  // preference to its retained panel and to any pending frame.
  document.addEventListener('sangam:thinking-display-changed', ({ detail }) => {
    for (const section of document.querySelectorAll('.msg-thinking')) {
      section.dataset.thinkingDisplay = detail.value;
      if (detail.value === 'hide' || section.querySelector('details')?.open) {
        renderPendingReasoning(section);
      }
    }
  });
  document.addEventListener('sangam:settings-changed', (event) => {
    if (event.detail?.key !== 'showThinking') return;
    try { localStorage.removeItem(THINKING_OPEN_KEY); } catch { /* private mode */ }
  });
}

export function ensureThinkingPanel(node, opts = {}) {
  let section = node.querySelector('.msg-thinking');
  if (section) return section;
  const { getThinkingDisplay } = opts.thinkingState || {};
  const displayPref = getThinkingDisplay ? getThinkingDisplay() : 'collapse';
  const remembered = thinkingRememberedOpen();
  // P51-B
  // starts OPEN so every real step is visible as it happens, then
  // settles collapsed to "Thought for Xs" (setThinkingPhase).
  // 'collapse' now means that settle, 'expand' stays open after
  // done, 'hide' hides reasoning text. A remembered manual
  // choice still wins over all three.
  const open = remembered !== null ? remembered : displayPref !== 'hide';
  section = document.createElement('div');
  section.className = 'msg-reasoning msg-thinking';
  section.dataset.thinkStart = String(Date.now());
  section.dataset.thinkingDisplay = displayPref; // P51-UI44: done/hide honour it
  section.innerHTML = `<details${open ? ' open' : ''}>
      <summary class="msg-phase-status connecting" aria-live="polite">
        <span class="thinking-dot" aria-hidden="true"></span>
        <span class="thinking-label">Thinking…</span>
        <span class="thinking-current"></span>
        <span class="think-elapsed" aria-hidden="true"></span>
        <i class="fa-solid fa-chevron-down thinking-chevron" aria-hidden="true"></i>
      </summary>
      <div class="msg-thinking-body">
        <ul class="msg-thinking-steps"></ul>
        <div class="msg-reasoning-content" hidden></div>
      </div>
    </details>`;
  const details = section.querySelector('details');
  // P49 seam: the toggle event fires asynchronously, so a reply that
  // finishes right after the user expands Thinking could auto-collapse
  // before the choice was recorded. Record it synchronously on the
  // summary click (Enter/Space fire click too); details.open still
  // holds the pre-toggle state here.
  section.querySelector('summary').addEventListener('click', () => {
    section.dataset.userToggled = '1';
    try {
      localStorage.setItem(THINKING_OPEN_KEY, details.open ? '0' : '1');
    } catch { /* private mode: choice lasts this reply only */ }
  });
  details.addEventListener('toggle', () => {
    // P48-UI41: the done-phase auto-collapse below is Sangam's own
    // doing, not the user's choice — recording it overwrote the
    // Expand setting with remembered=0 after the first reply.
    // FIX3-CHAT: only the toggle event matching the programmatic
    // change is ours — a user toggle racing it (async toggle events)
    // must still record the choice and paint pending reasoning.
    if (section.dataset.programmaticToggle
        && String(details.open) === section.dataset.programmaticOpen) {
      delete section.dataset.programmaticToggle;
      delete section.dataset.programmaticOpen;
      return;
    }
    delete section.dataset.programmaticToggle;
    delete section.dataset.programmaticOpen;
    section.dataset.userToggled = '1';
    try {
      localStorage.setItem(THINKING_OPEN_KEY, details.open ? '1' : '0');
    } catch { /* private mode: choice lasts this reply only */ }
    if (details.open) renderPendingReasoning(section);
  });
  // P51B85-B: inserting <details open> fires toggle by itself;
  // unmarked it was recorded as the user's choice, so the panel
  // never settled collapsed. Mark it ours (real toggles differ).
  section.dataset.programmaticToggle = '1';
  section.dataset.programmaticOpen = String(open);
  const body = node.querySelector('.msg-body');
  const ref = body?.querySelector('.msg-content')
    || body?.querySelector('article.assistant-response');
  if (body && ref) body.insertBefore(section, ref);
  else if (body) body.appendChild(section);
  else node.appendChild(section);
  return section;
}

/** Append one honest activity step ("Asking qwen2.5…", "Searching
 * your files") to the Thinking panel. Consecutive duplicates and
 * empty lines are dropped; the list is capped so a long agent run
 * stays readable. */
export function addThinkingStatus(node, text) {
  const line = String(text || '').trim();
  if (!line) return;
  const section = ensureThinkingPanel(node);
  section.hidden = false; // P51-B: a real step is always reachable
  const list = section.querySelector('.msg-thinking-steps');
  if (!list) return;
  const lastText = list.lastElementChild
    ?.querySelector('.thinking-step-text')?.textContent;
  if (lastText === line) return;
  list.querySelectorAll('li.thinking-step-active').forEach((li) => {
    li.classList.remove('thinking-step-active');
    li.classList.add('thinking-step-done');
  });
  const item = document.createElement('li');
  item.className = 'thinking-step thinking-step-active';
  const start = Number(section.dataset.thinkStart || Date.now());
  const at = Math.max(0, (Date.now() - start) / 1000);
  item.innerHTML = '<span class="thinking-step-icon" aria-hidden="true"></span>'
    + '<span class="thinking-step-text"></span>'
    // P51B6-A
    // headline already used the minutes form.
    // P51B9-A
    + `<span class="thinking-step-time">+${at < 9.95 ? `${at.toFixed(1)}s`
      : Math.round(at) < 60 ? `${Math.round(at)}s`
        : Math.round(at) < 3600
          ? `${Math.floor(Math.round(at) / 60)}m ${Math.round(at) % 60}s`
          : `${Math.floor(Math.round(at) / 3600)}h ${Math.floor(Math.round(at) % 3600 / 60)}m`}</span>`;
  item.querySelector('.thinking-step-text').textContent = line;
  list.appendChild(item);
  // Collapsed headline still names the current real step, so the
  // user sees what is happening without expanding (ChatGPT-style).
  const current = section.querySelector('.thinking-current');
  if (current) current.textContent = line.replace(/(?:…|\.\.\.)$/, ''); // P51B9-A
  const cap = section.querySelector('details')?.open ? 200 : 30;
  while (list.children.length > cap) {
    const marker = list.querySelector('.msg-thinking-omitted');
    const firstReal = marker ? list.children[1] : list.firstElementChild;
    if (!firstReal) break;
    firstReal.remove();
    const omitted = Number(section.dataset.omittedSteps || 0) + 1;
    section.dataset.omittedSteps = String(omitted);
    if (!marker) {
      const note = document.createElement('li');
      note.className = 'msg-thinking-omitted';
      note.textContent = `Earlier steps omitted (${omitted})`;
      list.prepend(note);
    } else {
      marker.textContent = `Earlier steps omitted (${omitted})`;
    }
  }
}

export function setThinkingPhase(node, phase, elapsedSec = null, opts = {}) {
  const section = ensureThinkingPanel(node, opts);
  // FIX5: honour a display-pref change made mid-reply, not only
  // the value captured when the panel was created.
  const livePref = opts.thinkingState?.getThinkingDisplay?.();
  if (livePref) section.dataset.thinkingDisplay = livePref;
  const summary = section.querySelector('.msg-phase-status');
  const label = section.querySelector('.thinking-label');
  // P51-B
  // one headline — Thinking… — from the first moment to done,
  // exactly like ChatGPT/Claude. Connecting / asking / reading /
  // tool / writing are real steps INSIDE the panel, never a
  // headline that flips and hides what happened.
  const labels = {
    connecting: 'Thinking…',
    thinking: 'Thinking…',
    writing: 'Thinking…',
    done: 'Done',
    stopped: 'Stopped',
  };
  // FIX44-A: minutes past a minute, not "125.4s".
  // P51B5-A
  // remainder) on the stopped/Temporary lanes, which pass one
  // decimal. Round the whole duration first, then split it.
  const secs = Number(elapsedSec);
  const whole = Number.isFinite(secs) ? Math.round(secs) : 0;
  // P51B8-A
  const usable = elapsedSec !== null && Number.isFinite(secs) && secs >= 0;
  const took = !usable ? '' : secs < 0.1 ? 'under a second'
    : secs < 10 ? `${secs.toFixed(1)}s`
    : whole < 60 ? `${whole}s`
      : whole < 3600 ? `${Math.floor(whole / 60)}m ${whole % 60}s`
        : `${Math.floor(whole / 3600)}h ${Math.floor(whole % 3600 / 60)}m`;
  let text = labels[phase] || labels.connecting;
  if (phase === 'stopped' && usable) {
    text = `Stopped — ${took}`;
  }
  if (phase === 'done' && usable) {
    text = `Thought for ${took}`;
  }
  // P51-B
  // reachable while the reply streams below it.
  if (label) label.textContent = text;
  if (summary) summary.className = `msg-phase-status ${phase}`;
  section.dataset.phase = phase;
  if (phase === 'done' || phase === 'stopped') {
    // FIX4-CHAT-VOICE: the live elapsed counter must not sit next
    // to the final label ("Stopped — 79.9s · 79s").
    const elapsedEl = section.querySelector('.think-elapsed');
    if (elapsedEl) elapsedEl.textContent = '';
    // Claude-style: settle into a quiet "Thought for Xs" line the
    // user can reopen — unless they opened it themselves or chose
    // to keep Thinking expanded.
    const details = section.querySelector('details');
    if (details && details.open && !section.dataset.userToggled
        && section.dataset.thinkingDisplay !== 'expand'
        && thinkingRememberedOpen() !== true) {
      section.dataset.programmaticToggle = '1';
      section.dataset.programmaticOpen = 'false';
      details.open = false;
    }
    // P51-B
    // line the user can reopen to see every real step — it never
    // vanishes (owner could not expand what had disappeared).
    section.hidden = false;
    section.querySelectorAll('li.thinking-step-active').forEach((li) => {
      li.classList.remove('thinking-step-active');
      li.classList.add('thinking-step-done');
    });
    const current = section.querySelector('.thinking-current');
    if (current) current.textContent = '';
  }
}

/**
 * Show or update the provider reasoning inside the Thinking panel.
 * Reasoning is ephemeral — not stored in message history. The
 * showThinking preference hides the reasoning text only; the honest
 * activity steps stay available either way.
 */
function renderPendingReasoning(section) {
  const contentEl = section.querySelector('.msg-reasoning-content');
  // P51-UI44: Hide means reasoning never paints, even on expand.
  if (section.dataset.thinkingDisplay === 'hide') { if (contentEl) contentEl.hidden = true; return; }
  const text = section.pendingReasoning || '';
  if (!contentEl) return;
  contentEl.hidden = !text;
  if (section.renderedReasoning === text) return;
  section.renderedReasoning = text;
  contentEl.innerHTML = renderMarkdown(text);
  if (text.includes('```')) {
    import('../../shared/markdown.js').then((mod) => {
      if (section.renderedReasoning === text) mod.enhanceCodeBlocks(contentEl);
    }).catch(() => {});
  }
}

export function showReasoningInNode(node, text, opts = {}) {
  const { getThinkingDisplay } = opts.thinkingState || {};
  const displayPref = getThinkingDisplay ? getThinkingDisplay() : 'collapse';
  const section = ensureThinkingPanel(node, opts);
  const elapsedEl = section.querySelector('.think-elapsed');
  if (elapsedEl && section.dataset.thinkStart) {
    const secs = Math.floor((Date.now() - Number(section.dataset.thinkStart)) / 1000);
    // P51B5-A
    elapsedEl.textContent = secs > 0
      ? `· ${secs >= 3600 ? `${Math.floor(secs / 3600)}h ${Math.floor(secs % 3600 / 60)}m`
        : secs >= 60 ? `${Math.floor(secs / 60)}m ${secs % 60}s` : `${secs}s`}` : '';
  }
  section.pendingReasoning = text || '';
  if (text && displayPref !== 'hide') section.hidden = false; // FIX45-A
  section.dataset.thinkingDisplay = displayPref; // FIX5: live pref
  if (displayPref === 'hide') {
    const el = section.querySelector('.msg-reasoning-content');
    if (el) el.hidden = true;
    return;
  }
  // FIX2-CHAT: expanded Thinking re-rendered the whole reasoning
  // markdown on every token delta — visible jank with a fast local
  // model. Coalesce to one paint per animation frame, like the
  // reply stream; the latest pending text always wins.
  if (section.querySelector('details')?.open && !section.reasoningFrame) {
    section.reasoningFrame = requestAnimationFrame(() => {
      section.reasoningFrame = null;
      if (section.querySelector('details')?.open) renderPendingReasoning(section);
    });
  }
}


/**
 * Show or update a tool call section inside an assistant message node.
 * Tool calls are rendered as collapsible blocks with function name and arguments.
 * `source` ({chatId, messageId}) is the saved reply the call belongs to; only
 * rendered (finalized) nodes carry one — a live streaming node has no saved
 * message to address yet, so it never offers the retry.
 */
export function toolHtmlEmbed(result) {
  if (typeof result !== 'string' || result.length > 200_000) return null;
  let parsed;
  try { parsed = JSON.parse(result); } catch { return null; }
  if (!parsed || typeof parsed !== 'object' || typeof parsed.html !== 'string'
      || !parsed.html.trim() || parsed.html.length > 200_000) return null;
  const height = Number(parsed.height);
  return {
    html: parsed.html,
    title: typeof parsed.title === 'string' ? parsed.title.slice(0, 120) : '',
    height: Number.isFinite(height) ? Math.min(720, Math.max(80, height)) : 320,
    key: `${parsed.html.length}:${parsed.html.slice(0, 64)}`,
  };
}


/**
 * P9-AGENT-LIVE live activity: plain language first. The summary says
 * what Sangam is doing for the user ("Creating your calendar event"),
 * never the raw tool name; the technical name/args/result stay in the
 * collapsible details for anyone who wants them. A finished action
 * gets a small result card linking to the created thing, with Undo
 * where undoing is safe (delete the thing just created).
 */
const TOOL_ACTIVITY = {
  calendar_list_events: ['Checking your calendar', 'work.calendar'],
  calendar_create_event: ['Creating your calendar event', 'work.calendar'],
  calendar_update_event: ['Updating your calendar event', 'work.calendar'],
  calendar_delete_event: ['Deleting your calendar event', 'work.calendar'],
  email_list_messages: ['Checking your email', 'work.email'],
  email_read_message: ['Reading that email', 'work.email'],
  email_create_draft: ['Drafting your email (not sent)', 'work.email'],
  memory_recall: ['Remembering what you told me', 'knowledge'],
  memory_save: ['Saving this to memory', 'knowledge'],
  knowledge_search: ['Searching your knowledge', 'knowledge.files'],
  search_chats: ['Searching your past chats', null],
  list_notes: ['Looking at your notes', 'create.documents'],
  create_note: ['Saving your note', 'create.documents'],
  list_artifacts: ['Looking at your saved work', 'work.artifacts'],
  create_artifact: ['Creating it for you', 'create.documents'],
  list_automations: ['Checking your automations', 'work.automations'],
  create_automation: ['Setting up your automation draft', 'work.automations'],
  get_workflow: ['Opening your workflow', 'work.workflows'],
  create_workflow: ['Setting up your workflow draft', 'work.workflows'],
  update_workflow: ['Updating your workflow', 'work.workflows'],
  set_workflow_enabled: ['Changing your workflow', 'work.workflows'],
  delete_workflow: ['Deleting your workflow', 'work.workflows'],
  run_workflow: ['Running your workflow', 'work.workflows'],
  test_workflow_node: ['Testing that step', 'work.workflows'],
  list_life_entries: ['Checking your life entries', 'home'],
  add_life_entry: ['Adding that for you', 'home'],
  budget_status: ['Checking your budget', 'settings'],
  list_models_status: ['Checking your models', 'settings.models'],
  list_connectors_status: ['Checking your connectors', 'library.mcp'],
  list_agents_skills: ['Checking your agents and skills', 'work.agents'],
  list_agents: ['Checking your agents', 'work.agents'],
  delegate_to_agent: ['Handing this to your agent', 'work.agents'],
  get_delegation: ['Checking on your agent', 'work.activity'],
  cancel_delegation: ['Stopping your agent', 'work.activity'],
  speak_text: ['Reading it aloud', 'create.voice'],
  publish_artifact: ['Publishing your page', 'work.artifacts'],
  list_eval_tasks: ['Checking your eval tasks', 'work.devqa'],
  create_eval_task: ['Creating your eval task', 'work.devqa'],
  web_search: ['Searching the web', null],
  generate_image: ['Creating your image', 'create.image'],
  render_motion_scene: ['Making your video', 'create.media'],
  diary_write: ['Writing in the diary', 'work.agents'],
  ask_user: ['Asking you a question', null],
  wait_timer: ['Waiting a moment', null],
  get_artifact: ['Opening your saved work', 'work.artifacts'],
  update_artifact: ['Updating it for you', 'create.documents'],
  delete_artifact: ['Deleting your saved work', 'work.artifacts'],
  update_note: ['Updating your note', 'create.documents'],
  delete_note: ['Deleting your note', 'create.documents'],
  set_automation_enabled: ['Changing your automation', 'work.automations'],
  delete_automation: ['Deleting your automation', 'work.automations'],
  delete_life_entry: ['Deleting that entry', 'home'],
  list_projects: ['Looking at your projects', 'knowledge.projects'],
  create_project: ['Creating your project', 'knowledge.projects'],
  list_goals_tasks: ['Checking your goals and tasks', 'home'],
  create_goal: ['Setting your goal', 'home'],
  create_task: ['Adding your task', 'home'],
  update_task_status: ['Updating your task', 'home'],
  edit_photo: ['Editing your photo', 'create.image'],
  extract_web_page: ['Reading that web page', 'knowledge.files'],
  open_surface: ['Opening it for you', null],
  list_surface_actions: ['Checking what I can open and do', null],
  get_setting: ['Checking your setting', 'settings'],
  set_setting: ['Changing your setting', 'settings'],
  switch_model: ['Switching your model', 'settings.models'],
  what_needs_me: ['Checking what needs you', null],  // P47-TELLING (merged)
  queue_for_night: ['Queueing it for tonight', 'work.night'],  // P49-NIGHT
  night_report: ['Reading your morning report', 'work.night'],  // P49-NIGHT
  list_night_queue: ['Checking tonight\'s queue', 'work.night'],
  cancel_night_item: ['Cancelling that night task', 'work.night'],
  get_telling_preferences: ['Checking how I tell you things', null],
  set_telling_preferences: ['Changing how I tell you things', null],
  // P51B11-A
  run_bash: ['Running a command', null],
  run_programmatic_tools: ['Doing those steps together', null],
  execute_code: ['Running your code', null],
  calculate_arithmetic: ['Working out the maths', null],
  code_map: ['Reading how your code fits together', null],
  everyday_tool: ['Using a small tool', null],
  list_undoable: ['Checking what you can undo', null],
  undo_action: ['Undoing that for you', null],
  list_extensions: ['Checking your extensions', null],
  run_automation_now: ['Running your automation', null],
  read_file: ['Reading that file', null],
  write_file: ['Writing that file', null],
  edit_file: ['Editing that file', null],
  list_files: ['Looking at your files', null],
  git_status: ['Checking what changed in your project', null],
  git_diff: ['Reading what changed in your project', null],
  git_log: ['Reading your project history', null],
  git_commit: ['Saving a checkpoint of your project', null],
  update_automation: ['Updating your automation', 'work.automations'],
  list_automation_runs: ['Checking your automation runs', 'work.automations'],
  search_tools: ['Finding the right tool', null],
};

export function toolActivityLabel(name) {
  if (String(name || '').startsWith('api_')) return 'Using your connected service';
  // P51B14-A
  const raw = String(name || '').split(/[./:]/).at(-1) || '';
  // P51B15-A P51B19-A
  const l = TOOL_ACTIVITY[name]?.[0]
    || raw.replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
      .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
      .replace(/[_-]+/g, ' ').trim().toLowerCase()
      .replace(/\b(pdf|url|csv|api|sql|json|xml|html|https|http|ocr|tts|stt|mcp|sms|otp|gst|emi|docx|pptx|xlsx|qr|ip|id|css|ui|os|cpu|gpu|ram|usb|png|jpg|jpeg|svg|mp3|mp4|pc|db|js|ai|aws|gps|ios|rss|pin|sim|upi|nfc|vpn|dns|ssh|smtp|pan|irctc|ifsc|kyc|neft|rtgs|gstin|imap|sftp|ftp|epub|heic|tls|ssl|dhcp|mac|bios|uefi|hdmi|avif|tiff|wav|flac|npm|pnr|crm|gpt|pop|epfo|bsnl|sbi|hdfc|icici|pnb|bob|idfc|rbl|ci|uidai|npci|rbi|sebi|nse|bse|itr|tds|cgpa|sgpa|jee|neet|upsc|ssc|ibps|rrb|nda|pf|esi|hra|ctc|lpa|lic|esic|umang|abha|ntes|cgst|sgst|igst|cbdt|cbic|amfi|mcx|cdsl|nsdl|cred|mca|puc|nhai|oyo|ncert|cbse|icse|ugc|aicte|iit|iim|aiims|isro|drdo|ntpc|ongc|iocl|bpcl|hpcl|gail|sail|mtnl|trai|ncdex|bmtc|ksrtc|msrtc|upsrtc|hrtc|apsrtc|tsrtc|gsrtc|rsrtc|wbtc|dtc|iifl|rtc)(\d*)\b/g,
        (w, a, d) => a.toUpperCase() + (d || ''))
      .replace(/\b(you tube|whats app|o auth|wi fi|i phone|git hub|chat gpt|linked in|vs code|mac os|youtube|whatsapp|oauth|wifi|iphone|github|chatgpt|linkedin|paytm|aadhaar|vscode|macos)\b/g,
        (w) => ({ youtube: 'YouTube', whatsapp: 'WhatsApp',
          oauth: 'OAuth', wifi: 'WiFi', iphone: 'iPhone', github: 'GitHub', chatgpt: 'ChatGPT', linkedin: 'LinkedIn', paytm: 'Paytm', aadhaar: 'Aadhaar', vscode: 'VS Code', macos: 'macOS' })[w.replace(' ', '')])
      .replace(/([a-z])3 d\b/g, '$1 3D')
      .replace(/\b3 d\b/g, '3D')
      .replace(/\b(git lab|digi locker|deep seek|hugging face|docker hub|word press|woo commerce|pay pal|phone pe|one drive|hub spot|red bus|google pay|java script|type script|web p|make my trip|flipkart|swiggy|zomato|razorpay|gmail|claude|gemini|instagram|telegram|spotify|netflix|amazon|kubernetes|python|bluetooth|stack overflow|tensor flow|web assembly|power shell|share point|big basket|jio mart|blinkit|zepto|myntra|meesho|nykaa|croma|airtel|mobikwik|freecharge|ollama|anthropic|terraform|ansible|jenkins|bitbucket|jira|confluence|slack|discord|signal|zoom|outlook|salesforce|zoho|freshdesk|zendesk|shopify|magento|stripe|deno|pnpm|zsh|kotak|canara|bandhan|equitas|ujjivan|google drive|google maps|microsoft teams|play store|app store|zerodha|groww|upstox|google docs|google sheets|google slides|google calendar|microsoft word|microsoft excel|microsoft outlook|apple pay|samsung pay|aarogya setu|ease my trip|trip advisor|cult fit|my fitness pal|google photos|google meet|google classroom|google forms|google keep|google translate|microsoft edge|apple music|apple maps|prime video|jio cinema|share chat|tata motors|reliance jio|vodafone idea|indian railways|delhi metro|axis bank|yes bank|bajaj finance|tata capital|motilal oswal|coin switch|zeb pay|mahindra|sharekhan|binance|kuvera|fyers|mudrex|giottus|bitbns)\b/g, (w) => w.split(' ').map((x) => x[0].toUpperCase() + x.slice(1)).join('')) // P51B18-A brands IPv6
      .replace(/\b(angel one|fas tag|digilocker|py pi|postgre SQL|my sqldb|mongo DB|sq lite|graph qlapi|usbc|bhimupi|node JS|next JS|c sharp|f sharp|dot net|open AI|py torch|llama cpp|indus ind|microsoft power point|my gov|pm kisan|booking com|d mart|microsoft one note|mx player|co win|mo rth|zee5|et money|wazir x|coin dcx|au finance|bank of baroda|disney hotstar|sony liv)\b/g, (w) => ({ 'microsoft one note': 'Microsoft OneNote', 'mx player': 'MX Player', 'co win': 'CoWIN', 'mo rth': 'MoRTH', zee5: 'ZEE5', 'et money': 'ET Money', 'wazir x': 'WazirX', 'coin dcx': 'CoinDCX', 'au finance': 'AU Finance', 'bank of baroda': 'Bank of Baroda', 'disney hotstar': 'Disney+ Hotstar', 'sony liv': 'SonyLIV', 'microsoft power point': 'Microsoft PowerPoint', 'my gov': 'MyGov', 'pm kisan': 'PM-KISAN', 'booking com': 'Booking.com', 'd mart': 'DMart', 'py pi': 'PyPI', 'postgre SQL': 'PostgreSQL', 'my sqldb': 'MySQL DB', 'mongo DB': 'MongoDB', 'sq lite': 'SQLite', 'graph qlapi': 'GraphQL API', usbc: 'USB-C', bhimupi: 'BHIM UPI', 'node JS': 'Node.js', 'next JS': 'Next.js', 'c sharp': 'C#', 'f sharp': 'F#', 'dot net': '.NET', 'open AI': 'OpenAI', 'py torch': 'PyTorch', 'llama cpp': 'llama.cpp', 'indus ind': 'IndusInd', digilocker: 'DigiLocker', 'fas tag': 'FASTag', 'angel one': 'Angel One' })[w])
      .replace(/\bi pv(\d)\b/g, 'IPv$1').replace(/\bo auth(\d)\b/g, 'OAuth$1').replace(/\bwi fi(\d)\b/g, 'WiFi $1')
      .replace(/([a-z])(\d) fa\b/g, '$1 $2FA').replace(/\bIOS\b/g, 'iOS').replace(/\bmac OS\b/g, 'macOS')
      .replace(/\b(s3|ec2)\b/g, (w) => w.toUpperCase()); // P51B16-A P51B17-A P51B21-A P51B22-A
  return (l && (/^(?:iPhone|iOS|macOS)/.test(l) ? l
    : l[0].toUpperCase() + l.slice(1))) || null;
}

function parseToolData(toolCall) {
  if (toolCall.data && typeof toolCall.data === 'object') return toolCall.data;
  if (typeof toolCall.result !== 'string') return null;
  try {
    const parsed = JSON.parse(toolCall.result);
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch { return null; }
}

/** Result card model for a finished action, or null. */
export function toolResultCard(toolCall) {
  if (!toolCall || toolCall.error) return null;
  const data = parseToolData(toolCall);
  if (!data || data.ok !== true) return null;
  const feature = TOOL_ACTIVITY[toolCall.name]?.[1] || null;
  const card = (title, undoPath = null, openFeature = feature) => {
    // P10-AGENT
    // source of truth — delete offers Undo, restore/none say plainly
    // why there is no Undo button instead of silently omitting it.
    const undo = data.undo && typeof data.undo === 'object' ? data.undo : null;
    let undoNote = null;
    let undoMethod = 'DELETE';
    if (undo?.kind === 'delete' && typeof undo.path === 'string') {
      undoPath = undo.path;
    } else if (undo?.kind === 'none') {
      undoPath = null;
      undoNote = `Can't undo — ${undo.reason || 'this cannot be undone.'}`;
    } else if (undo?.kind === 'restore' && typeof undo.path === 'string') {
      // P47-WORKFLOW-AGENT: a restore with a route is a real Undo
      // button (POST puts the previous state back), not just a note.
      undoPath = undo.path;
      undoMethod = undo.method === 'POST' ? 'POST' : 'DELETE';
    } else if (undo?.kind === 'restore') {
      undoPath = null;
      // P47: when a one-click undo_action rides along, the button
      // says it; the note would only repeat it.
      undoNote = data.undo_action ? null
        : (undo.reason || 'The previous state is kept.');
    }
    return {
      title: String(title || 'Done').slice(0, 160),
      undoPath, undoMethod, openFeature, undoNote,
      // P47: one-click restore for setting/model changes, and the
      // exact surface an Open button should show.
      undoAction: data.undo_action && typeof data.undo_action === 'object'
        ? data.undo_action : null,
      openSurface: data.visible_action?.kind === 'open_surface'
        ? data.visible_action.surface_id : null,
      openItemId: data.visible_action?.item_id || null,
    };
  };
  switch (toolCall.name) {
    case 'calendar_create_event':
      return card(data.event?.title || 'Calendar event',
        data.event?.id ? `/calendar/events/${encodeURIComponent(data.event.id)}` : null);
    case 'create_note':
      return card(data.note?.title || 'Note',
        data.note?.id ? `/quick-notes/${encodeURIComponent(data.note.id)}` : null);
    case 'create_artifact': {
      const open = data.artifact?.type === 'diagram' ? 'create.diagrams'
        : data.artifact?.type === 'design' ? 'create.design'
        : data.artifact?.type === 'poster' ? 'create.poster' : 'create.documents';
      return card(data.artifact?.title || 'Created',
        data.artifact?.id ? `/artifacts/${encodeURIComponent(data.artifact.id)}` : null,
        open);
    }
    case 'create_automation':
      return card(`${data.automation?.name || 'Automation'} (draft, off)`,
        data.automation?.id ? `/automations/${encodeURIComponent(data.automation.id)}` : null);
    case 'queue_for_night':
      // P48-NIGHT
      // P49-NIGHT
      return card(`Tonight: ${data.item?.title || 'night task'} (queued)`);
    case 'night_report':
      return card(data.summary || 'Morning report');
    // P50-JARVIS
    case 'list_night_queue':
    case 'cancel_night_item':
    case 'get_telling_preferences':
    case 'set_telling_preferences':
      return card(data.summary || 'Done');
    case 'add_life_entry':
      return card(data.entry?.title || 'Life entry',
        data.entry?.id ? `/life/entries/${encodeURIComponent(data.entry.id)}` : null);
    case 'memory_save':
      return card(data.content || 'Saved to memory',
        data.memory_id ? `/memory/${encodeURIComponent(data.memory_id)}` : null);
    case 'publish_artifact':
      return card(data.page?.title || 'Published page',
        data.page?.id ? `/distribution/pages/${encodeURIComponent(data.page.id)}` : null);
    case 'create_eval_task':
      return card(`${data.eval_task?.name || 'Eval task'} (not approved yet)`);
    case 'speak_text':
      return card('Speech saved to your media');
    case 'edit_photo':
      return card('Edited photo saved — original unchanged');
    case 'extract_web_page':
      return card(data.title ? `Read: ${data.title}` : 'Read that web page');
    case 'email_create_draft':
      return card('Email draft saved — review and send it yourself');
    // P10-AGENT result cards.
    case 'update_artifact':
      return card(`${data.artifact?.title || 'Updated'} (version ${data.artifact?.version ?? ''})`.trim());
    case 'delete_artifact':
    case 'delete_note':
    case 'delete_automation':
    case 'delete_life_entry':
      return card(`Deleted ${data.deleted?.title || data.deleted?.name || 'item'}`);
    case 'update_note':
      return card(data.note?.title || 'Note updated');
    case 'set_automation_enabled':
      return card(`${data.automation?.name || 'Automation'} is ${data.automation?.enabled ? 'on' : 'off'}`);
    // P47-WORKFLOW-AGENT result cards.
    case 'create_workflow':
      return card(`${data.workflow?.name || 'Workflow'} (draft, off)`,
        data.workflow?.id ? `/workflows/${encodeURIComponent(data.workflow.id)}` : null);
    case 'update_workflow':
      return card(`${data.workflow?.name || 'Workflow'} updated (${data.workflow?.enabled ? 'on' : 'draft, off'})`);
    case 'set_workflow_enabled':
      return card(`${data.workflow?.name || 'Workflow'} is ${data.workflow?.enabled ? 'on' : 'off'}`);
    case 'delete_workflow':
      return card(`Deleted ${data.deleted?.name || 'workflow'}`);
    case 'run_workflow':
      return card(`${data.workflow?.name || 'Workflow'} run — ${data.run?.status || 'started'}`);
    case 'test_workflow_node':
      return card(`Step test — ${data.result?.status || 'done'}`);
    case 'get_workflow':
      return card(data.workflow?.name || 'Workflow');
    // P48-DELEGATE
    case 'delegate_to_agent':
      return card(`${data.agent?.name || 'Agent'} — ${data.delegation?.status || 'started'}`);
    case 'cancel_delegation':
      return card(`${data.delegation?.agent_name || 'Agent'} — ${data.delegation?.status || 'stopped'}`);
    case 'get_delegation':
      return data.delegation
        ? card(`${data.delegation.agent_name || 'Agent'} — ${data.delegation.status || 'checked'}`)
        : card(`${data.count ?? 0} recent delegation${data.count === 1 ? '' : 's'}`);
    case 'create_project':
      return card(data.project?.name || 'Project');
    case 'create_goal':
      return card(data.goal?.title || 'Goal');
    case 'create_task':
      return card(data.task?.title || 'Task');
    case 'update_task_status':
      return card(`${data.task?.title || 'Task'} — ${data.task?.status || 'updated'}`);
    // P47-SURFACE-SETTINGS result cards.
    case 'open_surface':
      return card(`Opened ${data.title || 'surface'}`, null,
        data.surface_id || null);
    case 'set_setting':
      return card(data.message || 'Setting changed', null, 'settings');
    case 'switch_model':
      return card(data.message || 'Model switched', null,
        'settings.models');
    case 'get_setting':
      return card(data.message || 'Setting checked', null, 'settings');
    default:
      // Any other mutating result with a server undo descriptor still
      // gets an honest card (Undo, or why there is none).
      if (data.undo || data.summary) return card(data.summary || 'Done');
      return null;
  }
}

function renderToolResultCard(toolEl, toolCall) {
  const model = toolResultCard(toolCall);
  let cardEl = toolEl.querySelector('.tool-result-card');
  if (!model) { cardEl?.remove(); return; }
  const key = `${toolCall.name}:${model.title}:${model.undoPath || ''}:${model.undoNote || ''}`;
  if (cardEl?.dataset.cardKey === key) return;
  cardEl?.remove();
  cardEl = document.createElement('div');
  cardEl.className = 'tool-result-card';
  cardEl.dataset.cardKey = key;
  const title = document.createElement('span');
  title.className = 'tool-result-title';
  title.textContent = toolCall.undone ? `${model.title} — undone` : model.title;
  cardEl.appendChild(title);
  if (model.openFeature || model.openSurface) {
    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'btn-secondary btn-sm tool-result-open';
    openBtn.textContent = 'Open';
    openBtn.addEventListener('click', async () => {
      const { openSurfaceVisibly } = await import('./surface_actions.js');
      await openSurfaceVisibly(model.openSurface || model.openFeature,
        { itemId: model.openItemId || null });
    });
    cardEl.appendChild(openBtn);
  }
  if (model.undoAction && !toolCall.undone) {
    const undoBtn = document.createElement('button');
    undoBtn.type = 'button';
    undoBtn.className = 'btn-secondary btn-sm tool-result-undo';
    undoBtn.textContent = 'Undo';
    undoBtn.addEventListener('click', async () => {
      if (undoBtn.disabled) return;
      undoBtn.disabled = true;
      try {
        const { undoVisibleAction } = await import('./surface_actions.js');
        if (!await undoVisibleAction(model.undoAction)) {
          throw new Error('That change could not be put back.');
        }
        toolCall.undone = true;
        undoBtn.textContent = 'Undone';
        title.textContent = `${model.title} — undone`;
        showToast({ type: 'success', title: 'Undone' });
      } catch (error) {
        undoBtn.disabled = false;
        showToast({ type: 'error', title: 'Could not undo',
                    message: plainMsg(error) });
      }
    });
    cardEl.appendChild(undoBtn);
  }
  if (model.undoPath && !toolCall.undone) {
    const undoBtn = document.createElement('button');
    undoBtn.type = 'button';
    undoBtn.className = 'btn-secondary btn-sm tool-result-undo';
    undoBtn.textContent = 'Undo';
    undoBtn.addEventListener('click', async () => {
      if (undoBtn.disabled) return;
      undoBtn.disabled = true;
      try {
        if (model.undoMethod === 'POST') await apiPost(model.undoPath, {});
        else await apiDelete(model.undoPath);
        toolCall.undone = true;
        undoBtn.textContent = 'Undone';
        title.textContent = `${model.title} — undone`;
        showToast({ type: 'success', title: 'Undone' });
      } catch (error) {
        undoBtn.disabled = false;
        showToast({ type: 'error', title: 'Could not undo',
                    message: plainMsg(error) });
      }
    });
    cardEl.appendChild(undoBtn);
  }
  if (model.undoNote && !toolCall.undone) {
    const note = document.createElement('span');
    note.className = 'tool-result-undo-note';
    note.textContent = model.undoNote;
    cardEl.appendChild(note);
  }
  toolEl.appendChild(cardEl);
}

export function showToolCallInNode(node, toolCall, source = null) {
  let container = node.querySelector(".msg-tool-calls");
  if (!container) {
    container = document.createElement("div");
    container.className = "msg-tool-calls";
    container.setAttribute('role', 'group');
    container.setAttribute('aria-label', 'Tool activity');
    const body = node.querySelector(".msg-body");
    const ref = body.querySelector(".msg-content") || body.querySelector("article.assistant-response");
    if (ref) {
      body.insertBefore(container, ref);
    } else {
      body.appendChild(container);
    }
  }

  let toolEl = container.querySelector(`[data-tool-id="${CSS.escape(toolCall.id)}"]`);
  if (!toolEl) {
    toolEl = document.createElement("div");
    toolEl.className = "tool-call";
    toolEl.dataset.toolId = toolCall.id;
    // Q1-CALM: collapsed by default — the summary is the plain
    // activity line; raw input/result JSON is one click deeper.
    toolEl.innerHTML = `<details>
      <summary><i class="fa-solid fa-wrench" aria-hidden="true"></i>
        <span class="tool-call-name" title="${escapeHtml(toolCall.name || 'Tool')}">${escapeHtml(toolActivityLabel(toolCall.name) || toolCall.name || 'Tool')}</span>
        <span class="tool-call-status" role="status"></span>
      </summary>
      <div class="tool-call-args" hidden><pre tabindex="0" role="region" aria-label="Tool input"><code></code></pre></div>
      <div class="tool-call-result" hidden><pre tabindex="0" role="region" aria-label="Tool result"><code></code></pre></div>
    </details>`;
    container.appendChild(toolEl);
  }

  for (const [key, selector] of [['arguments', '.tool-call-args'], ['result', '.tool-call-result']]) {
    if (toolCall[key] == null) continue;
    const block = toolEl.querySelector(selector);
    block.hidden = !toolCall[key];
    const code = block.querySelector('code');
    const value = String(toolCall[key]);
    if (code.textContent !== value) code.textContent = value;
  }
  // P8-EXT-1 rich tool embeds (Open WebUI row #57): a tool result that
  // is JSON with an "html" string renders in a fully sandboxed frame
  // (no scripts, no same-origin, no forms) above the raw result,
  // which stays available in the details. External tools (MCP /
  // OpenAPI) can return dashboards/tables this way; the frame can
  // never run code or reach Sangam.
  const embed = toolHtmlEmbed(toolCall.result);
  let frame = toolEl.querySelector('.tool-call-embed');
  if (!embed) {
    frame?.remove();
  } else if (!frame || frame.dataset.embedKey !== embed.key) {
    frame?.remove();
    frame = document.createElement('iframe');
    frame.className = 'tool-call-embed';
    frame.dataset.embedKey = embed.key;
    frame.setAttribute('sandbox', '');
    frame.setAttribute('referrerpolicy', 'no-referrer');
    frame.setAttribute('loading', 'lazy');
    frame.title = embed.title || `${toolCall.name || 'Tool'} result`;
    frame.style.height = `${embed.height}px`;
    // SAFE-0: CSP kills form navigation; the load-watch replaces
    // the frame with a plain notice if a link tries to turn this
    // embed into another site inside Sangam's chrome.
    frame.srcdoc = `<meta http-equiv="Content-Security-Policy" content="${ARTIFACT_FRAME_CSP}">`
      + artifactGuardScript() + embed.html;
    // The rich embed is the readable result, not developer depth:
    // it stays visible outside the collapsed details.
    toolEl.appendChild(frame);
    import('../../shared/artifact_kv_bridge.js')
      .then((m) => m.guardArtifactFrame(frame)).catch(() => {});
  }
  const completed = toolCall.status === 'completed' || toolCall.result != null;
  const status = toolEl.querySelector('.tool-call-status');
  const label = toolCall.error ? 'Failed' : completed ? 'Completed'
    : toolCall.status === 'starting' ? 'Running…' : 'Interrupted';
  // P10-AGENT
  // "Still working" past 20s) instead of a frozen "Running…".
  if (label === 'Running…') {
    if (!toolEl._toolStartedAt) toolEl._toolStartedAt = Date.now();
    const tick = () => {
      // FIX5-CHAT-VOICE: a stopped/switched-away tool node must not
      // keep a 1 s interval alive for the whole session.
      if (!toolEl.isConnected && Date.now() - toolEl._toolStartedAt > 2000) {
        clearInterval(toolEl._toolTimer);
        toolEl._toolTimer = null;
        return;
      }
      const seconds = Math.floor((Date.now() - toolEl._toolStartedAt) / 1000);
      status.textContent = seconds >= 20
        ? `Still working… ${seconds}s` : `Running… ${seconds}s`;
    };
    tick();
    if (!toolEl._toolTimer) toolEl._toolTimer = setInterval(tick, 1000);
  } else {
    if (toolEl._toolTimer) {
      clearInterval(toolEl._toolTimer);
      toolEl._toolTimer = null;
    }
    if (status.textContent !== label) status.textContent = label;
  }
  status.classList.toggle('running', label === 'Running…');
  status.classList.toggle('complete', label === 'Completed');
  status.classList.toggle('error', label === 'Failed');
  renderToolResultCard(toolEl, toolCall);
  // SG-0378 (D-CR-9): a failed call to a known, enabled, read-only tool
  // offers a manual retry that re-runs just that tool and shows the fresh
  // result in place. The button needs a saved message to address, so it
  // only appears when the caller passed a source; mutating tools never
  // carry retryable (D-CR-6) and the endpoint enforces the same gate.
  const retryable = Boolean(toolCall.error) && toolCall.retryable === true
    && typeof source?.chatId === 'string' && source.chatId
    && typeof source?.messageId === 'string' && source.messageId;
  // RT-A: a failed step says so in plain words and its Retry stays
  // visible — inside the collapsed details nobody could find it.
  let note = toolEl.querySelector('.tool-call-error-note');
  if (toolCall.error) {
    if (!note) {
      note = document.createElement('p');
      note.className = 'tool-call-error-note';
      toolEl.appendChild(note);
    }
    note.textContent = retryable
      ? 'This step did not finish. You can try it again.'
      : 'This step did not finish.';
  } else {
    note?.remove();
  }
  let retryBtn = toolEl.querySelector('.tool-call-retry-btn');
  if (!retryable) {
    retryBtn?.remove();
    return;
  }
  if (!retryBtn) {
    retryBtn = document.createElement('button');
    retryBtn.type = 'button';
    retryBtn.className = 'btn-secondary btn-sm tool-call-retry-btn';
    retryBtn.textContent = 'Retry';
    retryBtn.setAttribute('aria-label',
      `Retry: ${toolActivityLabel(toolCall.name) || 'this step'}`);
    toolEl.appendChild(retryBtn);
    retryBtn.addEventListener('click', async () => {
      if (retryBtn.disabled) return;
      retryBtn.disabled = true;
      const finish = startChatAction(retryBtn);
      try {
        const updated = await (await apiPost(
          `/chats/${encodeURIComponent(source.chatId)}/messages/${encodeURIComponent(source.messageId)}`
          + `/tool-calls/${encodeURIComponent(toolCall.id)}/retry`, {},
        )).json();
        const next = updated?.tool_call;
        if (!next || typeof next !== 'object') throw new Error('The retry did not return a tool result.');
        Object.assign(toolCall, next);
        // Object.assign copies keys but never removes them: a
        // successful retry returns no `error`, so drop the stale
        // failure here or the status would stay "Failed" (and the
        // Retry button with it) after a 200.
        if (next.error == null) delete toolCall.error;
        showToolCallInNode(node, toolCall, source);
        showToast({ type: 'success', title: 'That worked this time' });
      } catch (error) {
        showToast({ type: 'error', title: 'Could not try that again', message: plainMsg(error) });
      } finally {
        retryBtn.disabled = false;
        finish();
      }
    });
  }
}


export function isPromptSource(source) {
  if (source.purpose === 'prompt_context') return true;
  const id = typeof source.source_id === 'string' ? source.source_id : '';
  return (source.source_type === 'document' && id.startsWith('doc:'))
    || (source.source_type === 'memory' && id.startsWith('memory:'))
    || (source.source_type === 'observation' && source.reason === 'Observation recalled into context');
}

export function promptSourceLabel(source) {
  switch (source.source_type) {
    case 'document': return 'Attached file';
    case 'project_file': return 'Project file';
    case 'project_document': return 'Project document';
    case 'project_note': return 'Project note';
    case 'project_webpage': return 'Saved webpage';
    case 'web_search': return 'Web search result';
    case 'memory': return 'Saved memory';
    case 'observation': return 'Saved observation';
    default: return 'Context source';
  }
}

function citationNumber(citation, fallback) {
  return Number.isSafeInteger(citation.index) && citation.index > 0 ? citation.index : fallback;
}

// P4-G1 (G-08, D-P4G1-4): a citation that carries a chunk anchor
// (file_id + chunk_index / element_id, as the chat stream now emits
// for retrieved chunks) can open the exact passage. Anything else
// keeps today's behaviour (title + optional web link + preview).
export function citationPassageAnchor(citation) {
  if (!citation || typeof citation !== 'object') return null;
  const fileId = typeof citation.file_id === 'string' ? citation.file_id : '';
  if (!/^[a-f0-9]{12}$/.test(fileId)) return null;
  if (Number.isSafeInteger(citation.chunk_index) && citation.chunk_index >= 0) {
    return { fileId, chunkIndex: citation.chunk_index };
  }
  if (typeof citation.element_id === 'string' && citation.element_id) {
    return { fileId, elementId: citation.element_id };
  }
  return null;
}

async function openCitationPassage(citation, trigger) {
  const anchor = citationPassageAnchor(citation);
  if (!anchor || document.getElementById('citationPassageDialog')) return;
  const dialog = document.createElement('dialog');
  dialog.id = 'citationPassageDialog';
  dialog.className = 'file-preview-dialog citation-passage-dialog';
  dialog.setAttribute('aria-labelledby', 'citationPassageTitle');
  dialog.innerHTML = `
    <h2 id="citationPassageTitle"></h2>
    <p class="settings-hint" data-passage-status role="status">Loading passage…</p>
    <pre class="passage-view" data-passage-view hidden></pre>
    <form method="dialog"><button class="btn-secondary" autofocus>Close passage</button></form>`;
  dialog.querySelector('h2').textContent =
    citation.title || citation.filename || 'Source passage';
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (trigger?.isConnected) trigger.focus();
  }, { once: true });
  document.body.appendChild(dialog);
  dialog.showModal();
  const status = dialog.querySelector('[data-passage-status]');
  const view = dialog.querySelector('[data-passage-view]');
  const query = anchor.chunkIndex !== undefined
    ? `chunk_index=${anchor.chunkIndex}`
    : `element_id=${encodeURIComponent(anchor.elementId)}`;
  try {
    const data = await (await apiFetch(
      `/files/${encodeURIComponent(anchor.fileId)}/passage?${query}`)).json();
    if (!dialog.open) return;
    // Build with text nodes only: passage text is untrusted file
    // content and must never become markup. The cited chunk is the
    // <mark>, scrolled into view inside its neighbouring context.
    const mark = document.createElement('mark');
    mark.textContent = data.passage || '';
    view.replaceChildren(
      document.createTextNode(data.before ? `${data.before}\n\n` : ''),
      mark,
      document.createTextNode(data.after ? `\n\n${data.after}` : ''),
    );
    view.hidden = false;
    const where = Number.isSafeInteger(data.chunk_index)
      ? `Passage ${data.chunk_index + 1}${data.chunk_count ? ` of ${data.chunk_count}` : ''} in ${data.filename || 'this file'}, highlighted below.`
      : `Cited passage in ${data.filename || 'this file'}, highlighted below.`;
    status.textContent = where;
    mark.scrollIntoView({ block: 'center' });
  } catch (error) {
    if (dialog.open) {
      status.textContent = `Could not open the passage. ${plainMsg(error)}`;
    }
  }
}

// P8-CHAT-1: excerpt citations without a chunk anchor open a
// paragraph-numbered panel (copy one paragraph, or all). Chunk-anchored
export function citationParagraphs(citation) {
  const excerpt = [citation?.content, citation?.snippet, citation?.text, citation?.reason]
    .find((value) => typeof value === 'string' && value.trim()) || '';
  return excerpt.split(/\n\s*\n/).map((part) => part.trim()).filter(Boolean);
}

function openCitationParagraphs(citation, trigger) {
  if (document.getElementById('citationParagraphDialog')) return;
  const paragraphs = citationParagraphs(citation);
  if (!paragraphs.length) return;
  const dialog = document.createElement('dialog');
  dialog.id = 'citationParagraphDialog';
  dialog.className = 'file-preview-dialog citation-passage-dialog';
  dialog.setAttribute('aria-label', 'Source paragraphs');
  const heading = document.createElement('h2');
  heading.textContent = citation.title || citation.filename || 'Source';
  dialog.appendChild(heading);
  paragraphs.forEach((paragraph, i) => {
    const row = document.createElement('div');
    row.className = 'citation-paragraph-row';
    const text = document.createElement('p');
    text.textContent = paragraph;
    const copy = document.createElement('button');
    copy.type = 'button';
    copy.className = 'btn-secondary btn-sm';
    copy.textContent = `Copy paragraph ${i + 1}`;
    copy.addEventListener('click', () => {
      copyTextToClipboard(paragraph).then(() =>
        showToast({ type: 'success', title: `Paragraph ${i + 1} copied` }))
        .catch(() => showToast({ type: 'error', title: `Paragraph ${i + 1} could not be copied`, message: 'Select it and copy it manually.' }));
    });
    row.append(text, copy);
    dialog.appendChild(row);
  });
  const closeForm = document.createElement('form');
  closeForm.method = 'dialog';
  closeForm.innerHTML = '<button class="btn-secondary" autofocus>Close</button>';
  dialog.appendChild(closeForm);
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (trigger?.isConnected) trigger.focus();
  }, { once: true });
  document.body.appendChild(dialog);
  dialog.showModal();
}

// SAFE-0: citations/sources show their real host plainly.
function sourceHostMarkup(url) {
  if (!url) return { host: '', title: '' };
  try {
    const u = new URL(url), warn = linkWarnings(u).join('; ');
    return { host: ` <span class="citation-host">(${escapeHtml(u.host)}${warn ? ' — check address' : ''})</span>`,
      title: ` title="Goes to ${escapeHtml(u.host)} (opens in new tab)${warn ? ` — warning: ${warn}` : ''}"` };
  } catch { return { host: '', title: '' }; }
}

function citationMarkup(citation, index) {
  const title = escapeHtml(citation.title || citation.label || citation.filename
    || (typeof citation.text === 'string' && citation.text.slice(0, 80)) || 'Source');
  const url = webLink(citation.url);
  const excerpt = [citation.content, citation.snippet, citation.text, citation.reason]
    .find((value) => typeof value === 'string' && value.trim());
  const anchor = citationPassageAnchor(citation);
  const source = sourceHostMarkup(url);
  return `<span class="citation-badge">[${index}]</span>
    <span class="citation-title">${title}</span>
    ${anchor ? `<button type="button" class="btn-secondary btn-sm citation-passage-btn" data-test-id="citation-passage-btn">Open passage<span class="sr-only"> in ${title}</span></button>` : ''}
    ${excerpt && !anchor ? `<button type="button" class="btn-secondary btn-sm citation-paragraphs-btn" data-test-id="citation-paragraphs-btn">Read paragraphs<span class="sr-only"> from ${title}</span></button>` : ''}
    ${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"${source.title}>Open source${source.host}<span class="sr-only"> ${title} (opens in new tab)</span></a>` : ''}
    ${excerpt ? `<details class="citation-preview"><summary>Preview source<span class="sr-only"> ${title}</span></summary><p>${escapeHtml(excerpt.slice(0, 2400))}</p></details>` : ''}`;
}

export function showCitationInNode(node, citation) {
  let container = node.querySelector(".msg-citations");
  if (!container) {
    container = document.createElement("div");
    container.className = "msg-citations";
    container.setAttribute('role', 'group');
    container.setAttribute('aria-label', 'Citations');
    const body = node.querySelector(".msg-body");
    const ref = body.querySelector(".msg-actions") || body.querySelector("article.assistant-response");
    if (ref) {
      body.insertBefore(container, ref);
    } else {
      body.appendChild(container);
    }
  }

  const find = (idx) => container.querySelector(`[data-citation-index="${idx}"]`);
  let idx = citationNumber(citation, 0);
  if (!idx) {
    idx = container.childElementCount + 1;
    while (find(idx)) idx += 1;
  }
  let citeEl = find(idx);
  if (!citeEl) {
    citeEl = document.createElement("div");
    citeEl.className = "citation-item";
    citeEl.dataset.citationIndex = idx;
    container.appendChild(citeEl);
  }
  const view = citationInteraction(citeEl);
  citeEl.innerHTML = citationMarkup(citation, idx);
  citeEl.querySelector('.citation-passage-btn')?.addEventListener('click', (event) => {
    void openCitationPassage(citation, event.currentTarget);
  });
  citeEl.querySelector('.citation-paragraphs-btn')?.addEventListener('click', (event) => {
    openCitationParagraphs(citation, event.currentTarget);
  });
  restoreCitationInteraction(citeEl, view);
}

function citationInteraction(item) {
  const active = document.activeElement;
  const focused = item.contains(active)
    ? (active.matches('summary') ? 'summary'
      : active.matches('.citation-passage-btn') ? '.citation-passage-btn'
      : active.matches('a') ? 'a' : 'item') : null;
  return { focused, open: Boolean(item.querySelector('details')?.open) };
}

function restoreCitationInteraction(item, view) {
  const preview = item.querySelector('details');
  if (preview) preview.open = view.open;
  if (!view.focused) return;
  const next = (view.focused !== 'item' && item.querySelector(view.focused)) || item;
  if (next === item) item.tabIndex = -1;
  next.focus({ preventScroll: true });
}

export function replaceLiveReply(live, final) {
  const active = document.activeElement;
  const citationViews = [];
  for (const item of live.querySelectorAll('.msg-citations [data-citation-index]')) {
    const view = citationInteraction(item);
    if (!view.open && !view.focused) continue;
    const next = final.querySelector(`.msg-citations [data-citation-index="${item.dataset.citationIndex}"]`);
    if (next) citationViews.push({ next, view });
  }
  const chartViews = [];
  for (const content of live.querySelectorAll('.msg-artifacts .artifact-content')) {
    const previous = renderedCharts.get(content);
    if (!previous?.chart) continue;
    const id = CSS.escape(content.parentElement.dataset.artifactId);
    const next = final.querySelector(`.msg-artifacts [data-artifact-id="${id}"] .artifact-content`);
    const saved = renderedCharts.get(next);
    if (saved?.mime !== previous.mime || saved.content !== previous.content) continue;
    const plot = content.querySelector('.chart-line-scroll');
    chartViews.push({ next, content, plot, left: plot?.scrollLeft, focused: content.contains(active) ? active : null });
  }
  const toolViews = [];
  for (const tool of live.querySelectorAll('.msg-tool-calls [data-tool-id]')) {
    const id = CSS.escape(tool.dataset.toolId);
    const next = final.querySelector(`.msg-tool-calls [data-tool-id="${id}"]`);
    if (!next) continue;
    const open = tool.querySelector('details').open;
    const controls = ['summary', '.tool-call-args pre', '.tool-call-result pre'].map((selector) => {
      const before = tool.querySelector(selector);
      return { after: next.querySelector(selector), left: before.scrollLeft, top: before.scrollTop, focused: before === active };
    });
    toolViews.push({ next, open, controls });
  }
  // SG-0086 reasoning finalisation: the live Thinking section is the only
  // evidence block the final node never rebuilds — buildMessageNode renders
  // tool calls, citations and artifacts from the saved message, but the
  // reasoning trace is ephemeral (not stored in message history), so the
  // swap used to drop it whole: content, open/closed state, scroll and
  // focus all vanished the moment the reply finalised. Transplant the live
  // section like the chart pattern transplants live chart content below,
  // then run the final render pass over its markdown: while streaming it
  // only ever got syntax highlighting, so its tables, math and diagrams
  // never received the row-header / scroll-region / text-view treatment
  // the reply body gets in buildMessageNode. Finalising here — once, on
  // complete content — is safe because the per-delta re-render in
  // showReasoningInNode replaces the content wholesale. A reload still
  // has no reasoning to show (nothing is persisted); only the in-session
  // finalisation is preserved.
  let reasoningView = null;
  const liveReasoning = live.querySelector('.msg-reasoning');
  if (liveReasoning && !final.querySelector('.msg-reasoning')) {
    reasoningView = { section: liveReasoning, focused: liveReasoning.contains(active) ? active : null };
  }
  live.replaceWith(final);
  if (reasoningView) {
    const body = final.querySelector('.msg-body');
    const ref = body?.querySelector('article.assistant-response');
    if (body) body.insertBefore(reasoningView.section, ref || null);
    else final.prepend(reasoningView.section);
    const reasoningContent = reasoningView.section.querySelector('.msg-reasoning-content');
    if (reasoningContent) finalizeMarkdownRender(reasoningContent);
    reasoningView.focused?.focus({ preventScroll: true });
  }
  for (const { next, view } of citationViews) restoreCitationInteraction(next, view);
  for (const { next, content, plot, left, focused } of chartViews) {
    next.replaceWith(content);
    if (plot) plot.scrollLeft = left;
    focused?.focus({ preventScroll: true });
  }
  for (const { next, open, controls } of toolViews) {
    next.querySelector('details').open = open;
    for (const { after, left, top, focused } of controls) {
      after.scrollLeft = left;
      after.scrollTop = top;
      if (focused) after.focus({ preventScroll: true });
    }
  }
}

function promptSourcesMarkup(sources) {
  if (!sources.length) return '';
  return `<details class="msg-prompt-sources" data-test-id="msg-prompt-sources">
    <summary>Context supplied to the model (${sources.length})</summary>
    <ul>${sources.map((source) => {
      const title = escapeHtml(source.title);
      const url = webLink(source.url);
      const label = promptSourceLabel(source);
      const hostInfo = sourceHostMarkup(url);
      return `<li><span class="prompt-source-type">${label}</span>
        ${url ? `<a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer"${hostInfo.title}>${title}${hostInfo.host}<span class="sr-only"> (opens in new tab)</span></a>` : title}
      </li>`;
    }).join('')}</ul>
  </details>`;
}


/**
 * Show || update an artifact inside an assistant message node.
 * Artifacts are rendered as separate content blocks (e.g., files, images, code).
 */
export function showArtifactInNode(node, artifact, { finalized = false, source = null, index = 0 } = {}) {
  if (!artifact || typeof artifact !== 'object') return;
  let container = node.querySelector(".msg-artifacts");
  if (!container) {
    container = document.createElement("div");
    container.className = "msg-artifacts";
    const body = node.querySelector(".msg-body");
    const ref = body.querySelector(".msg-actions") || body.querySelector("article.assistant-response");
    if (ref) {
      body.insertBefore(container, ref);
    } else {
      body.appendChild(container);
    }
  }

  const id = String(artifact.id ?? `reply-artifact-${index}`);
  const chart = isDataChartMime(artifact.mime);
  let artifactEl = finalized ? null : container.querySelector(`[data-artifact-id="${CSS.escape(id)}"]`);
  if (!artifactEl) {
    artifactEl = document.createElement("div");
    artifactEl.className = "artifact";
    artifactEl.dataset.artifactId = id;
    if (!chart) {
      artifactEl.innerHTML = '<div class="artifact-header"><span class="artifact-type"><i class="fa-solid fa-file-code" aria-hidden="true"></i> ' + escapeHtml(artifact.type || "artifact") + '</span><span class="artifact-title">' + escapeHtml(artifact.title || "Untitled") + '</span></div>';
    }
    const content = document.createElement('div');
    content.className = 'artifact-content';
    artifactEl.append(content);
    container.appendChild(artifactEl);
  }

  const contentEl = artifactEl.querySelector(".artifact-content");
  let chartData;
  let chartPending = false;
  const mime = typeof artifact.mime === 'string' ? artifact.mime : '';
  if (contentEl && artifact.content !== undefined) {
    if (chart) {
      const previous = renderedCharts.get(contentEl);
      if (previous?.content === artifact.content && previous.mime === mime) {
        chartData = previous.chart;
        if (previous.pending) {
          chartPending = true;
          if (finalized) {
            previous.wire = () => wireArtifactActions(
              artifactEl, artifact, { source, chart: previous.chart });
          }
        }
      }
      else {
        // P40-PERF
        // render landing after a newer artifact replaced this one.
        chartPending = true;
        const wanted = { content: artifact.content, mime, chart: null, pending: true, wire: null };
        renderedCharts.set(contentEl, wanted);
        import('./data_chart.js').then((mod) => {
          if (renderedCharts.get(contentEl) !== wanted) return;
          wanted.chart = mod.renderDataChart(contentEl, artifact.content);
          wanted.pending = false;
          if (wanted.wire) wanted.wire();
          else if (finalized) wireArtifactActions(artifactEl, artifact, { source, chart: wanted.chart });
        }).catch(() => {
          wanted.pending = false;
          if (renderedCharts.get(contentEl) === wanted) {
            contentEl.textContent = 'Chart data is unavailable.';
          }
        });
      }
    } else if (artifact.type === 'react') {
      import('../../shared/react_artifact.js').then((mod) => {
        if (contentEl.isConnected) mod.renderReactArtifact(contentEl, artifact.content);
      }).catch(() => { contentEl.textContent = artifact.content; });
    } else if (artifact.type === 'figure') {
      // P3-23 (#89 anatomy, SVG-only): a figure artifact is its JSON
      // model; the shared renderer projects it to interactive SVG.
      import('../../shared/figure_artifact.js').then((mod) => {
        if (contentEl.isConnected) mod.renderFigureArtifact(contentEl, artifact.content);
      }).catch(() => { contentEl.textContent = artifact.content; });
    } else if (mime.startsWith("text/") || artifact.type === "code") {
      contentEl.innerHTML = "<pre><code>" + escapeHtml(artifact.content) + "</code></pre>";
      import("../../shared/markdown.js").then(mod => { mod.enhanceCodeBlocks(contentEl); }).catch(() => {});
    } else if (mime.startsWith("image/")) {
      contentEl.innerHTML = '<img src="' + escapeHtml(artifact.content) + '" alt="' + escapeHtml(artifact.title) + '" loading="lazy">';
    } else {
      contentEl.textContent = artifact.content;
    }
  }
  if (finalized && !chartPending) wireArtifactActions(artifactEl, artifact, { source, chart: chartData });
}

/**
 * Static HTML for persisted msg.media attachments (MediaAttachment list).
 *
 * Legacy migration Phase 5 (SG-0094/SG-0147): the unscoped
 * ``GET /media/{id}`` route is owner-required, so a stored image
 * is fetched through the chat attachment route (which checks the
 * caller can see the referencing message) whenever the caller
 * passes that scoped ``path``; the bare ``/media/{id}`` URL is
 * only the fallback for images rendered outside a message
 * (composer chip, studio), where the bytes belong to the viewer.
 */
export async function loadChatImage(image, id, path) {
  if (!/^[a-f0-9]{12}$/.test(id)) return;
  try {
    const blob = await (await apiFetch(path || `/media/${id}`)).blob();
    if (!image.isConnected || !blob.type.startsWith('image/')) return;
    const url = URL.createObjectURL(blob);
    const release = () => URL.revokeObjectURL(url);
    image.addEventListener('load', release, { once: true });
    image.addEventListener('error', release, { once: true });
    image.src = url;
  } catch {
  }
}

let inlineAudio;

export function releaseInlineChatAudio(root) {
  if (inlineAudio && (!inlineAudio.item.isConnected || root?.contains(inlineAudio.item))) inlineAudio.release();
}

function wireInlineChatAudio(item, media, chatId, messageId) {
  const button = item.querySelector('[data-load-audio]');
  const status = item.querySelector('[data-audio-status]');
  if (!button || !status) return;
  button.hidden = false;
  button.addEventListener('click', async () => {
    inlineAudio?.release();
    const controller = new AbortController();
    let audio;
    let url;
    const release = () => {
      if (inlineAudio?.item === item) inlineAudio = undefined;
      controller.abort();
      audio?.pause();
      audio?.remove();
      if (url) URL.revokeObjectURL(url);
      button.hidden = false;
      button.disabled = false;
      status.textContent = '';
    };
    inlineAudio = { item, release };
    const fail = () => {
      const hadFocus = document.activeElement === audio || document.activeElement === document.body;
      release();
      status.textContent = 'Could not load the audio player. Try again.';
      if (hadFocus && button.getClientRects().length) button.focus();
    };
    document.addEventListener('sangam:workspace-visibility-changed', () => {
      if (!item.getClientRects().length) release();
    }, { signal: controller.signal });
    document.addEventListener('sangam:before-send', release, { signal: controller.signal });
    status.textContent = 'Loading audio…';
    button.disabled = true;
    try {
      const path = `/chats/${chatId}/messages/${messageId}/attachments/${media.id}`;
      const blob = await (await apiFetch(path, { signal: controller.signal })).blob();
      if (controller.signal.aborted) return;
      if (!item.getClientRects().length) {
        release();
        return;
      }
      if (!(blob.type.startsWith('audio/') || blob.type === 'video/webm')) throw new Error('Unsupported audio');
      audio = document.createElement('audio');
      audio.controls = true;
      audio.preload = 'metadata';
      audio.tabIndex = 0;
      audio.setAttribute('aria-label', media.filename || 'Audio reply');
      audio.addEventListener('error', fail, { once: true, signal: controller.signal });
      url = URL.createObjectURL(blob);
      audio.src = url;
      button.after(audio);
      button.hidden = true;
      status.textContent = '';
      if (document.activeElement === document.body || document.activeElement === button) audio.focus();
    } catch {
      if (!controller.signal.aborted) fail();
    }
  });
}

export function mediaHtml(msg, { chatId, messageId } = {}) {
  if (!msg.media || msg.media.length === 0) return "";
  // Phase 5: stored media in a message is served through the
  // chat attachment route (chat-scoped; legacy rows stay
  // reachable there), not the unscoped /media/{id} URL, which
  // is owner-required now. Non-stored URLs are left untouched.
  const scopedPath = (id) => (validId(chatId) && validId(messageId) && /^[a-f0-9]{12}$/.test(id || '')
    ? `/chats/${chatId}/messages/${messageId}/attachments/${id}` : null);
  // P3-76 (D-P3-76-3): recipe panel in the chat attachment view. Disk
  // media carries its recipe in media_json; provider-generated blobs
  // have no metadata path, so they say "recipe unknown" honestly.
  const recipePanel = (m) => {
    const r = m.recipe;
    if (!r) {
      return m.generated === true
        ? '<details class="media-recipe"><summary>Recipe</summary><p class="settings-hint">Recipe unknown — this media was generated by a provider stream that carries no prompt, model or seed.</p></details>'
        : '';
    }
    const rows = [
      ['Kind', r.kind], ['Prompt', r.prompt], ['Model', r.model],
      ['Engine', r.engine], ['Seed', r.seed],
      ['Operations', (r.parameters?.operations || []).map((o) => o.op).join(' → ') || null],
      ['Voice', r.parameters?.voice],
      ['Derived from', r.source_media_id], ['Source run', r.source_run_id],
    ].filter(([, v]) => v !== null && v !== undefined && v !== '');
    return `<details class="media-recipe"><summary>Recipe</summary><dl>${rows.map(([k, v]) => `<div><dt>${escapeHtml(k)}</dt><dd>${escapeHtml(String(v))}</dd></div>`).join('')}</dl></details>`;
  };
  return '<div class="msg-media">' + msg.media.map((m) => {
    const url = escapeHtml(scopedPath(m.id) || m.url || "");
    const label = escapeHtml(m.filename || m.kind);
    if (m.generated === true) {
      if (m.kind === 'audio') return `<div class="media-item generated-chat-audio">
        <div class="media-label">${label}</div>
        <button type="button" class="msg-action-btn" data-load-audio hidden>Load audio</button>
        <span data-audio-status role="status"></span>${recipePanel(m)}
      </div>`;
      if (m.kind === 'video') return `<div class="media-item"><video controls preload="metadata" src="${url}"></video><div class="media-label">${label}</div>${recipePanel(m)}</div>`;
      return `<div class="media-item"><div class="media-label">${label}</div>${recipePanel(m)}</div>`;
    }
    if (m.kind === 'image' && m.requires_vision && /^[a-f0-9]{12}$/.test(m.id)) {
      return `<div class="media-item"><img data-chat-image-id="${m.id}" alt="${label}"></div>`;
    }
    if (m.kind === "audio") {
      return '<div class="media-item"><audio controls preload="metadata" src="' + url + '"></audio><div class="media-label">' + label + '</div>' + recipePanel(m) + '</div>';
    }
    if (m.kind === "video") {
      return '<div class="media-item"><video controls preload="metadata" src="' + url + '"></video><div class="media-label">' + label + '</div>' + recipePanel(m) + '</div>';
    }
    return '<div class="media-item"><img src="' + url + '" alt="' + label + '" loading="lazy">' + recipePanel(m) + '</div>';
  }).join("") + "</div>";
}

export function wireChatAttachments(node, message, chatId) {
  if (!node || !validId(chatId) || !validId(message.id) || node.hasAttribute('data-attachments-wired')) return;
  const body = node.querySelector('.msg-body');
  if (!body) return;
  node.setAttribute('data-attachments-wired', '');
  const action = (attachmentId, kind, label) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'msg-action-btn';
    button.textContent = label;
    button.addEventListener('click', async () => {
      try {
        const { openChatAttachmentWorkspace } = await import('../tabs/tabs.js');
        if (!button.getClientRects().length) return;
        const id = openChatAttachmentWorkspace({ chatId, messageId: message.id, attachmentId, kind });
        if (id && !document.getElementById(`tabbody-${id}`)?.dataset.splitPane) {
          document.getElementById(`tab-${id}`)?.focus();
        }
      } catch (error) {
        showToast({ type: 'error', title: 'Could not open attachment', message: plainMsg(error) });
      }
    });
    return button;
  };
  const fileIds = [...new Set((message.file_ids || []).filter(validId))];
  if (fileIds.length) {
    const files = document.createElement('div');
    files.className = 'chat-file-actions';
    files.setAttribute('role', 'group');
    files.setAttribute('aria-label', 'Attached files');
    const names = new Map((message.files || [])
      .filter((file) => validId(file?.id) && file.filename)
      .map((file) => [file.id, file.filename]));
    fileIds.forEach((fileId, index) => files.append(action(fileId, 'file',
      names.has(fileId) ? `Open ${names.get(fileId)}`
        : fileIds.length === 1 ? 'Open attached file' : `Open attached file ${index + 1}`)));
    const before = body.querySelector(':scope > .msg-actions');
    body.insertBefore(files, before);
  }
  for (const [index, item] of body.querySelectorAll(':scope > .msg-media > .media-item').entries()) {
    const media = message.media?.[index];
    if (!validId(media?.id) || (media.kind !== 'image' && media.kind !== 'audio')) continue;
    if (media.generated && media.kind === 'audio') wireInlineChatAudio(item, media, chatId, message.id);
    item.append(action(media.id, media.kind,
      media.filename ? `Open ${media.filename} in tab`
        : media.kind === 'image' ? 'Open image in tab' : 'Open audio in tab'));
  }
}

/**
 * Get provider display info for a model.
 */
export function createMessageRenderer(workspace) {
  return (message) => buildMessageNode(message, workspace);
}

function wireBranchButton(node, message, branchMessage) {
  const button = node.querySelector('.branch-msg-btn');
  if (!button || !branchMessage) return;
  button.addEventListener('click', async () => {
    if (button.disabled || !message.id) return;
    // FIX36-A: disabling the focused button, then opening the
    // branch (which rebuilds the transcript), left focus on
    // <body> in the new chat. Land in its composer instead
    // (fine pointer only — no phone keyboard summon); on failure
    // the button itself is the place to return to.
    const composer = node.closest('.chat-view')
      ?.querySelector('.composer-textarea');
    button.disabled = true;
    try {
      const opened = await branchMessage(message);
      if (opened && composer?.isConnected
          && window.matchMedia('(pointer: fine)').matches) {
        composer.focus({ preventScroll: true });
      } else if (button.isConnected) {
        button.disabled = false;
        button.focus({ preventScroll: true });
      }
    } catch (error) {
      showToast({ type: 'error', title: 'Could not branch conversation', message: plainMsg(error) });
      if (button.isConnected) button.focus({ preventScroll: true });
    } finally {
      button.disabled = false;
    }
  });
}

function labelMarkup(labels) {
  if (!labels) return '';
  const list = [...(labels.pinned ? ['Pinned'] : []), ...(labels.favorite ? ['Favorite'] : []),
    ...(Array.isArray(labels.tags) ? labels.tags : [])];
  return list.length ? `<div class="message-labels" role="group" aria-label="Message labels">${list.map((tag) =>
    `<span>${escapeHtml(String(tag))}</span>`).join('')}</div>` : '';
}

function wireCopyMessage(button, message, node) {
  button?.addEventListener('click', async () => {
    try {
      // P49-UI42: Copy format setting — Markdown keeps the raw
      // reply; Plain text copies what is on screen (no ** or #),
      // for pasting into email/notes. User messages are already
      // plain unless markdown rendering is on for them.
      let text = node?._viewedText ?? (typeof message.content === 'string' ? message.content : '');
      if (getSetting('copyMessageFormat') === 'plain') {
        const rendered = node?.querySelector('article.assistant-response, .msg-content');
        if (rendered?.innerText?.trim()) text = rendered.innerText.trim();
      }
      if (!text.trim()) {
        showToast({ type: 'info', title: 'Nothing to copy' });
        return;
      }
      await copyTextToClipboard(text);
      showToast({ type: 'success', title: 'Message copied' });
    } catch {
      showToast({ type: 'error', title: 'Could not copy the message' });
    }
  });
}

let selectionAction = null;

function getMessageSelection() {
  const selection = document.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount !== 1) return null;
  const contentFor = (node) => (node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement)
    ?.closest('.msg-content, .assistant-response');
  const content = contentFor(selection.anchorNode);
  if (!content || content !== contentFor(selection.focusNode) || !content.getClientRects().length) return null;
  const text = selection.toString();
  return text.trim() ? { content, text } : null;
}

document.addEventListener('selectionchange', () => {
  const next = getMessageSelection()?.content.closest('.msg')?.querySelector('.copy-selection-btn') || null;
  if (selectionAction === next) return;
  if (selectionAction) selectionAction.hidden = true;
  if (next) next.hidden = false;
  selectionAction = next;
});

function wireCopySelection(node) {
  const button = node.querySelector('.copy-selection-btn');
  button.addEventListener('pointerdown', (event) => {
    if (event.button === 0 && event.pointerType === 'mouse') event.preventDefault();
  });
  button.addEventListener('click', async () => {
    const selected = getMessageSelection();
    if (selected?.content.closest('.msg') !== node) return;
    try {
      await copyTextToClipboard(selected.text);
      showToast({ type: 'success', title: 'Selection copied' });
    } catch {
      showToast({ type: 'error', title: 'Could not copy the selected text' });
    }
  });
}

// P8-EXT-1: the owner's declarative reply actions (Settings → Your
// actions & filters). Fetched once and cached briefly; buttons live
// in the More menu so the reply row stays calm. An action fills the
// composer (review first) or sends straight away, per its valve.
let customActionsCache = { at: 0, actions: [] };
let customActionsFlight = null;
let customActionsToastAt = 0;
async function loadCustomActions() {
  if (Date.now() - customActionsCache.at < 30_000) return customActionsCache.actions;
  customActionsFlight ??= (async () => {
    try {
      const data = await (await apiFetch('/ext/actions-filters')).json();
      const actions = (Array.isArray(data?.actions) ? data.actions : [])
        .filter((a) => a && a.enabled !== false && a.label && a.prompt);
      customActionsCache = { at: Date.now(), actions };
    } catch {
      customActionsCache = { at: Date.now() - 25_000, actions: [] };
      if (Date.now() - customActionsToastAt > 30_000) {
        customActionsToastAt = Date.now();
        showToast({ type: 'error', title: 'Your custom actions could not be loaded',
          message: 'They are missing from the More menu for now. Try again in a moment.' });
      }
    } finally {
      customActionsFlight = null;
    }
    return customActionsCache.actions;
  })();
  return customActionsFlight;
}

function wireCustomActions(node, msg) {
  const menu = node.querySelector('.msg-more-menu');
  if (!menu || !msg.content) return;
  void loadCustomActions().then((actions) => {
    if (!node.isConnected || !actions.length) return;
    for (const action of actions) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'msg-action-btn custom-action-btn';
      btn.dataset.testId = 'custom-action-btn';
      btn.textContent = String(action.label).slice(0, 40);
      btn.addEventListener('click', () => {
        // FIX4-CHAT-VOICE: the composer of THIS message's chat view
        // (a workspace tab has its own), not whichever #messageInput
        // happens to be first in the document.
        const view = node.closest('.chat-view');
        const input = view?.querySelector('[data-chat-field="messageInput"], #messageInput')
          || document.getElementById('messageInput');
        if (!input) return;
        const next = String(action.prompt).replaceAll('{{CONTENT}}', node._viewedText ?? msg.content);
        if (input.value.trim() && input.value !== next) {
          showToast({ type: 'info', title: 'Your draft was kept',
            message: 'Send or clear your draft first, then use this action.' });
          input.focus();
          return;
        }
        input.value = next;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
        if (action.send) {
          (view?.querySelector('[data-chat-field="sendBtn"], #sendBtn')
            || document.getElementById('sendBtn'))?.click();
        }
      });
      menu.appendChild(btn);
    }
    syncScrollFade(menu); // PPT10: late items can add hidden rows
  });
}

// P50-UI43: one More menu open; outside press closes it.
// FIX38-A: "outside" meant outside the whole message node, so
// pressing the same message's text or another of its action
// buttons left the menu hanging open over the conversation.
// Outside the menu and its trigger is the real boundary (the
// trigger's own click then toggles, as before).
let openMessageMenu = null;
let messageMenuNumber = 0;
function closeOtherMessageMenus(except) {
  if (openMessageMenu && openMessageMenu.node !== except) openMessageMenu.close();
}
document.addEventListener('pointerdown', (event) => {
  if (openMessageMenu
      && !openMessageMenu.menu.contains(event.target)
      && !openMessageMenu.trigger.contains(event.target)) {
    openMessageMenu.close();
  }
});

function wireMessageActions(node) {
  const trigger = node.querySelector('.msg-more-btn');
  const menu = node.querySelector('.msg-more-menu');
  if (!trigger || !menu) return null;
  // FIX10-UI: aria-expanded named nothing it controlled.
  if (!menu.id) menu.id = `msg-more-menu-${++messageMenuNumber}`;
  trigger.setAttribute('aria-controls', menu.id);
  const syncMenuFade = () => syncScrollFade(menu);
  const closeForBack = () => dismiss(); // RR-E: Back = Escape here
  menu.addEventListener('scroll', syncMenuFade, { passive: true });
  const setOpen = (open) => {
    if (open) closeOtherMessageMenus(node);
    menu.classList.toggle('hidden', !open);
    if (open) { // FIX44-A: anchored/flipped on phones too
      const actions = trigger.parentElement;
      const width = menu.offsetWidth;
      const left = node.classList.contains('user')
        ? actions.offsetWidth - width
        : Math.max(0, Math.min(trigger.offsetLeft,
            actions.offsetWidth - width));
      menu.style.left = `${left}px`;
      // FIX27-A: bound below by the composer's top edge, not the
      // viewport — the menu slid behind it. Flip/cap to fit.
      menu.style.maxHeight = '';
      const rect = trigger.getBoundingClientRect();
      const composer = node.closest('.chat-view')?.querySelector('.composer');
      const belowBound = composer
        ? composer.getBoundingClientRect().top - 8 : window.innerHeight - 8;
      const below = belowBound - rect.bottom - 6;
      const above = rect.top - 14;
      const natural = Math.min(menu.scrollHeight + 2, 360,
        window.innerHeight - 120);
      const up = natural > below && above > below;
      menu.classList.toggle('msg-more-menu-up', up);
      menu.style.maxHeight = `${Math.max(120,
        Math.min(360, up ? above : below))}px`;
      syncMenuFade();
    }
    trigger.setAttribute('aria-expanded', String(open));
    if (open) { openMessageMenu = { node, menu, trigger, close: () => setOpen(false) }; pushOverlayHistory(closeForBack); }
    else { popOverlayHistory(closeForBack); if (openMessageMenu?.node === node) openMessageMenu = null; }
  };
  const dismiss = () => {
    const restoreFocus = menu.contains(document.activeElement) && trigger.isConnected;
    setOpen(false);
    if (restoreFocus) trigger.focus();
  };
  trigger.addEventListener('click', () => setOpen(menu.classList.contains('hidden')));
  trigger.addEventListener('keydown', (event) => {
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    if (menu.classList.contains('hidden')) setOpen(true);
    const items = [...menu.querySelectorAll('button:not([disabled]):not(.hidden)')];
    (event.key === 'ArrowDown' ? items[0] : items.at(-1))?.focus();
  });
  menu.addEventListener('click', dismiss);
  menu.addEventListener('keydown', (event) => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    const items = [...menu.querySelectorAll('button:not([disabled]):not(.hidden)')];
    if (!items.length) return;
    event.preventDefault();
    const at = items.indexOf(document.activeElement);
    const next = event.key === 'Home' ? 0
      : event.key === 'End' ? items.length - 1
        : (at + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
    items[next].focus();
  });
  node.querySelector('.msg-actions').addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !menu.classList.contains('hidden')) {
      event.preventDefault();
      event.stopPropagation();
      dismiss();
      return;
    }
    // FIX29-A: arrows/Home/End walk the visible action buttons.
    if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(event.key)
        || event.target.closest?.('.msg-more-menu')) return;
    const items = [...node.querySelectorAll(
      '.msg-actions > button:not([disabled]), .msg-actions > .msg-action-btn:not([disabled])')]
      .filter((el) => el.offsetParent);
    if (!items.length) return;
    event.preventDefault();
    const at = items.indexOf(document.activeElement);
    const next = event.key === 'Home' ? 0
      : event.key === 'End' ? items.length - 1
      : (at + (event.key === 'ArrowRight' ? 1 : -1) + items.length) % items.length;
    items[next].focus();
  });
  return trigger;
}

/** P46-CHAT: user avatar — photo when set and loadable, otherwise
 * initials (never a broken-image icon; the old markup put a literal
 * ${...} in the img src, so the photo could never load). */
export function userAvatarHtml() {
  const name = String(getSetting('displayName') || '').trim();
  const initials = name
    ? name.split(/\s+/).slice(0, 2).map((part) => Array.from(part)[0] || '').join('').toUpperCase()
    : '';
  const fallback = initials
    ? `<span class="msg-avatar-initials">${escapeHtml(initials)}</span>`
    : '<i class="fa-solid fa-user" aria-hidden="true"></i>';
  const choice = getSetting('profileAvatar');
  if (choice === 'photo') {
    const src = escapeHtml(`${getApiBaseUrl()}/user/profile/avatar`);
    return `<img class="msg-avatar-photo" src="${src}" alt="" `
      + `data-fallback="${escapeHtml(fallback)}">`;
  }
  if (choice) return escapeHtml(choice);
  return fallback;
}

// FIX2-CHAT: unsaved message-edit drafts, keyed by message id.
// sessionStorage-backed so a reload mid-edit keeps the words too
// (same tab only; Save/Cancel clear the entry).
const editDrafts = {
  get(id) { try { return sessionStorage.getItem(`sangam-edit-draft:${id}`); } catch { return null; } },
  set(id, text) { try { sessionStorage.setItem(`sangam-edit-draft:${id}`, text); } catch { /* private mode */ } },
  delete(id) { try { sessionStorage.removeItem(`sangam-edit-draft:${id}`); } catch { /* private mode */ } },
};

// FIX5-CHAT-VOICE: one final-render wiring, reused after version
// paging (restoring pre-finalize HTML used to kill code actions,
// the outline and citation links).
function wireFinalResponse(node, chatId, msg) {
  const response = node.querySelector('.assistant-response');
  if (!response) return;
  finalizeMarkdownRender(response);
  addCodeDocumentActions(response, chatId, msg.id);
  addResponseOutline(response);
  for (const link of response.querySelectorAll('a[href]')) {
    const index = /^#(?:cite|source)-(\d+)$/.exec(link.getAttribute('href'))?.[1];
    const citation = index && node.querySelector(`[data-citation-index="${index}"]`);
    if (!citation || link.dataset.citeWired) continue;
    link.dataset.citeWired = '1';
    link.addEventListener('click', (event) => {
      event.preventDefault();
      citation.tabIndex = -1;
      citation.focus();
    });
  }
}

function buildMessageNode(msg, {
  getMessages, subscribeMessages, getSelectedModel, getActiveChatId, getIsGenerating, regenerate, continueResponse,
  editMessage, branchMessage, branchWithModel,
  quoteMessage, openMessageLabels, copyMessageLink, exportMessage, resolveMessageModel, getProjectId, saveProjectReply,
}) {
  // P49-UI42: a malformed history row (null/non-string content)
  // crashed the whole render on msg.content.length below.
  if (typeof msg.content !== 'string') msg = { ...msg, content: '' };
  const isUser = msg.role === 'user';
  const shareAction = getProjectId?.()
    ? `<button type="button" class="msg-action-btn share-msg-btn${msg.id ? '' : ' hidden'}">Share message</button>`
    : '';
  const shareMessage = (moreButton) => {
    const chatId = getActiveChatId?.();
    if (getProjectId?.() && validId(chatId) && validId(msg.id)) {
      // P26-PERF
      import('../sidebar/chat_sharing.js')
        .then((m) => m.openShareDialog(chatId, moreButton, { messageId: msg.id }))
        .catch(() => showToast({ type: 'error', title: 'Could not open that panel',
          message: 'Share could not load. Try again in a moment.' }));
    }
  };
  const chatId = getActiveChatId?.();

  if (isUser) {
    // SG-0722: "Save as prompt" is always available on the user's own
    // messages, so the More menu is always rendered for user messages.
    const hasMoreActions = true;
    const node = document.createElement('div');
    node.className = 'msg user';
    // P3-47 (D-P47-3): stable test hook — probes select by
    // [data-test-id="msg-user"], never by the styling classes.
    node.dataset.testId = 'msg-user';
    node.dataset.id = msg.id || '';
    node.setAttribute('role', 'article');
    node.setAttribute('aria-label', `Your message, ${formatTime(msg.created_at)}`);
    // P51B89-B: Speak with Copy/Regenerate whenever browser/server can
  // speak; tap is consent (mic law), auto-speak stays setting-gated.
  node.innerHTML = `
      <div class="msg-avatar" aria-hidden="true">${userAvatarHtml()}</div>
      <div class="msg-body">
        <div class="msg-meta"><span class="msg-author" data-test-id="msg-author">${escapeHtml(getSetting('displayUsername') === true && getSetting('displayName') ? getSetting('displayName') : 'You')}</span><span class="msg-time">${formatTime(msg.created_at)}</span></div>
        <div class="msg-content">${getSetting('renderUserMarkdown') === true ? renderMarkdown(msg.content) : escapeHtml(msg.content)}</div>
        ${mediaHtml(msg, { chatId, messageId: msg.id })}
        <div class="msg-actions always-visible" role="group" aria-label="Message actions">
          <button type="button" class="msg-action-btn msg-edit-btn" aria-label="Edit message" title="Edit message"><i class="fa-regular fa-pen-to-square" aria-hidden="true"></i> <span class="msg-action-label">Edit</span></button>
          <button type="button" class="msg-action-btn copy-msg-btn" data-test-id="copy-msg-btn" aria-label="Copy message" title="Copy message"><i class="fa-regular fa-copy" aria-hidden="true"></i> <span class="msg-action-label">Copy</span></button>
          <button type="button" class="msg-action-btn copy-selection-btn" hidden>Copy selection</button>
          ${hasMoreActions ? `
          <button type="button" class="msg-action-btn msg-more-btn" data-test-id="msg-more-btn" aria-label="More message actions" title="More message actions" aria-expanded="false"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i> <span class="msg-action-label">More</span></button>
          <div class="msg-more-menu hidden" data-test-id="msg-more-menu" role="group" aria-label="More message actions">
            ${branchMessage ? `<button type="button" class="msg-action-btn branch-msg-btn${msg.id ? '' : ' hidden'}"><i class="fa-solid fa-code-branch" aria-hidden="true"></i> Branch from here</button>` : ''}
            ${quoteMessage ? '<button type="button" class="msg-action-btn quote-msg-btn">Quote in draft</button>' : ''}
            ${openMessageLabels ? `<button type="button" class="msg-action-btn labels-msg-btn${msg.id ? '' : ' hidden'}">Edit labels</button>` : ''}
            ${copyMessageLink ? `<button type="button" class="msg-action-btn link-msg-btn${msg.id ? '' : ' hidden'}">Copy message link</button>` : ''}
            ${shareAction}
            ${exportMessage ? '<button type="button" class="msg-action-btn export-msg-btn">Download Markdown</button>' : ''}
            <button type="button" class="msg-action-btn save-prompt-msg-btn">Save as prompt</button>
          </div>` : ''}
        </div>
      </div>`;
    const moreBtn = wireMessageActions(node);
    wireBranchButton(node, msg, branchMessage);
    wireCopyMessage(node.querySelector('.copy-msg-btn'), msg, node);
    wireCopySelection(node);
    node.querySelector('.quote-msg-btn')?.addEventListener('click', () => quoteMessage(msg));
    node.querySelector('.labels-msg-btn')?.addEventListener('click', () => openMessageLabels(msg, moreBtn));
    node.querySelector('.link-msg-btn')?.addEventListener('click', () => copyMessageLink(msg));
    node.querySelector('.share-msg-btn')?.addEventListener('click', () => shareMessage(moreBtn));
    node.querySelector('.export-msg-btn')?.addEventListener('click', () => exportMessage(msg));
    node.querySelector('.save-prompt-msg-btn')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (btn.disabled) return; // P51-UI44: one save per click intent
      const text = (msg.content || '').trim();
      if (!text) {
        showToast({ type: 'error', title: 'Nothing to save' });
        return;
      }
      const title = text.split('\n')[0].trim().slice(0, 40) || 'Saved prompt';
      btn.disabled = true;
      try {
        await apiPost('/prompts', { title, body: text, category: 'general' });
        showToast({ type: 'success', title: 'Saved to Prompt library' });
      } catch (error) {
        showToast({ type: 'error', title: 'Could not save prompt', message: plainMsg(error) });
      } finally { btn.disabled = false; }
    });
    const labels = labelMarkup(msg.labels);
    if (labels) node.querySelector('.msg-body')?.insertAdjacentHTML('beforeend', labels);
    for (const image of node.querySelectorAll('img[data-chat-image-id]')) {
      const id = image.dataset.chatImageId;
      const scoped = validId(chatId) && validId(msg.id) && /^[a-f0-9]{12}$/.test(id || '')
        ? `/chats/${chatId}/messages/${msg.id}/attachments/${id}` : null;
      loadChatImage(image, id, scoped);
    }

    var editBtn = node.querySelector(".msg-edit-btn");
    if (editBtn) {
      editBtn.addEventListener("click", function() {
        var contentEl = node.querySelector(".msg-content");
        if (!contentEl) return;
        var origText = msg.content;
        var ta = document.createElement("textarea");
        ta.className = "msg-edit-textarea";
        ta.setAttribute('aria-label', 'Edit message');
        ta.maxLength = 100_000;
        // FIX2-CHAT: an in-progress edit survives a re-render / chat
        // switch (typed words are never lost) — reopening Edit
        // restores the unsaved edit; Save/Cancel clear it.
        const editDraftKey = msg.id ? `id:${msg.id}` : null;
        ta.value = (editDraftKey && editDrafts.get(editDraftKey)) || origText;
        // FIX27-A: fixed 80px edit slot for a 440px 20-line edit;
        // grow like the composer, capped at 220px.
        const growEdit = () => {
          ta.style.height = 'auto';
          ta.style.height = `${Math.min(Math.max(ta.scrollHeight, 80), 220)}px`;
        };
        ta.addEventListener('input', () => {
          growEdit();
          if (!editDraftKey) return;
          if (ta.value === origText) editDrafts.delete(editDraftKey);
          else editDrafts.set(editDraftKey, ta.value);
        });
        contentEl.replaceWith(ta);
        editBtn.classList.add("hidden");
        // FIX26-A: actions leave while editing (More can
        // delete the message being edited).
        node.classList.add("msg-editing");

        var adiv = document.createElement("div");
        adiv.className = "msg-edit-actions";
        // FIX24-UI: hint quiet left, Cancel then Save in the corner
        // (the dialog order everywhere else in Sangam).
        adiv.innerHTML = '<span class="settings-hint">Enter saves · Shift+Enter new line · Esc cancels</span>'
          + '<button class="msg-edit-cancel" aria-label="Cancel message editing">Cancel</button>'
          + '<button class="msg-edit-save" aria-label="Save message changes">Save</button>';
        ta.after(adiv);
        // FIX32-A: empty Save was clickable and only toasted; the
        // button now tells the truth before the click.
        const saveBtn = adiv.querySelector(".msg-edit-save");
        const syncSave = () => { saveBtn.disabled = !ta.value.trim(); };
        ta.addEventListener('input', syncSave);
        syncSave();
        growEdit();
        ta.focus();
        ta.setSelectionRange(ta.value.length, ta.value.length);
        let saving = false;

        async function doSave() {
          if (saving) return;
          if (getIsGenerating()) {
            showToast({ type: 'info', title: 'Still generating', message: 'Wait for the response to finish before editing.' });
            return;
          }
          // FIX6-CHAT: exact text — trimming destroyed intentional
          // leading/trailing whitespace (indented code) and made an
          // unchanged padded message look changed.
          const text = ta.value;
          // P48-UI41: an empty save silently cancelled the edit
          // and restored the original — the user's clearing looked
          // accepted, then undone. Keep the editor and say why.
          if (!text.trim()) {
            showToast({ type: 'info', title: 'Message cannot be empty', message: 'Write something, or Cancel to keep the original.' });
            ta.focus();
            return;
          }
          if (text === origText || !getMessages().includes(msg)) {
            if (editDraftKey) editDrafts.delete(editDraftKey);
            doCancel();
            return;
          }
          saving = true;
          adiv.setAttribute('aria-busy', 'true');
          // FIX35-A: disabling the focused Save dropped focus to
          // <body> for the whole branch/reply; hand it to this
          // chat's composer first (scoped — a workspace tab has
          // its own box, the global id is the pinned one).
          const composerInput = node.closest('.chat-view')
            ?.querySelector('#messageInput,[data-chat-field="messageInput"]')
            || document.querySelector('#messageInput');
          if (adiv.contains(document.activeElement)
              || document.activeElement === ta) {
            composerInput?.focus({ preventScroll: true });
          }
          const controls = [ta, ...adiv.querySelectorAll('button')];
          for (const control of controls) control.disabled = true;
          let saved;
          try {
            saved = await editMessage(msg, text);
          } catch (error) {
            showToast({ type: 'error', title: 'Could not edit prompt', message: plainMsg(error) });
          } finally {
            for (const control of controls) control.disabled = false;
            syncSave();
            adiv.removeAttribute('aria-busy');
            saving = false;
          }
          if (saved && editDraftKey) editDrafts.delete(editDraftKey);
          if (!node.isConnected) {
            // FIX29-A: saving re-renders the message, so the edit
            // box (and its focus) is gone — focus fell to <body>.
            composerInput?.focus({ preventScroll: true });
            return;
          }
          if (saved) doCancel();
          else ta.focus();
        }
        function doCancel() {
          if (saving) return;
          var rst = document.createElement("div");
          rst.className = "msg-content";
          rst.innerHTML = getSetting('renderUserMarkdown') === true
            ? renderMarkdown(origText) : escapeHtml(origText);
          ta.replaceWith(rst);
          editBtn.classList.remove("hidden");
          node.classList.remove("msg-editing");
          adiv.remove();
          editBtn.focus();
        }
        adiv.querySelector(".msg-edit-save").addEventListener("click", doSave);
        adiv.querySelector(".msg-edit-cancel").addEventListener("click", () => { if (editDraftKey) editDrafts.delete(editDraftKey); doCancel(); });
        ta.addEventListener("keydown", function(e) {
          if (e.isComposing || e.keyCode === 229) return;
          // FIX29-A: Alt+Enter is a newline in the composer
          // (FIX28-A) but saved the edit here, sending half-written
          // text. Same rule: Alt alone inserts a newline at the
          // caret; Ctrl/Cmd+Alt+Enter does not save either.
          if (e.key === "Enter" && e.altKey && !e.ctrlKey && !e.metaKey) {
            e.preventDefault();
            ta.setRangeText('\n', ta.selectionStart, ta.selectionEnd, 'end');
            ta.dispatchEvent(new Event('input', { bubbles: true }));
            return;
          }
          if (e.key === "Enter" && !e.shiftKey && !e.altKey) { e.preventDefault(); doSave(); }
          if (e.key === "Escape") { e.preventDefault(); if (editDraftKey) editDrafts.delete(editDraftKey); doCancel(); }
        });
      });
    }
    wireChatAttachments(node, msg, chatId);
    return node;
  }

  // Assistant message
  // Local commands bypass the selected model, even when one is available.
  const model = msg.instant ? { name: 'Sangam' } : msg.model
    ? resolveMessageModel?.(msg.model) || { name: msg.model, provider: msg.model.split('::')[0] }
    : getSelectedModel();
  const info = getProviderInfo(model);
  const node = document.createElement('div');
  node.className = 'msg assistant';
  // P3-47 (D-P47-3): stable test hook — probes select by
  // [data-test-id="msg-assistant"], never by the styling classes.
  node.dataset.testId = 'msg-assistant';
  node.dataset.id = msg.id || '';
  node._viewedText = msg.content; // P51-UI44: pager actions use on-screen text
  const promptForReply = () => { const ms = getMessages?.() || []; const i = ms.indexOf(msg);
    return i > 0 ? ms.slice(0, i).findLast((m) => m.role === 'user') : null; };
  const viewingEarlier = () => node._viewedText !== msg.content;
  node.setAttribute('role', 'article');
  node.setAttribute('aria-label', `Message from ${escapeHtml(model?.name || msg.model || 'Assistant')}, ${formatTime(msg.created_at)}`);
  node.style.setProperty('--provider-color', info.color);

    
  // Reload shapes normalized to live shapes.
  const reloadToolCalls = Array.isArray(msg.tool_calls) ? msg.tool_calls.filter((tool) => tool && typeof tool === 'object').map((tc, index) => ({
    ...tc,
    id: typeof tc.id === 'string' && tc.id ? tc.id : `saved-tool-${index}`,
    status: tc.status === 'starting' ? 'interrupted' : tc.status,
    arguments: typeof tc.arguments === 'string' ? tc.arguments
      : (tc.arguments == null ? '' : JSON.stringify(tc.arguments)),
  })) : [];
  const sources = Array.isArray(msg.citations) ? msg.citations.filter((c) => c && typeof c === 'object').map((c) => ({
    ...c,
    title: c.title || c.label || c.filename
      || (typeof c.text === 'string' && c.text ? c.text.slice(0, 80) : 'Source'),
  })) : [];
  const reloadCitations = sources.filter((source) => !isPromptSource(source));
  const reloadArtifacts = Array.isArray(msg.artifacts) ? msg.artifacts : [];

  const stateStrip = msg.generation?.state_strip;
  const stateStripText = stateStrip && typeof stateStrip.text === 'string'
    ? stateStrip.text.trim() : '';
  const stateStripHtml = stateStripText
    ? `<div class="msg-state-strip" data-test-id="msg-state-strip" title="Current state, from your project and plan — not generated by the model">${escapeHtml(stateStripText)}</div>`
    : '';

  // Render tool calls if present
  const toolCallsHtml = reloadToolCalls.length ? '<div class="msg-tool-calls" role="group" aria-label="Tool activity"></div>' : '';

  // Render citations if present
  const citationsHtml = reloadCitations.length ? '<div class="msg-citations" role="group" aria-label="Citations"></div>' : '';

  // FIX41-B
  // stopped inside a code fence (length limit or the model just
  // stopped) says so and names the next step, instead of looking
  // finished until Run fails. Small local models get the honest
  // quality note; a bigger model writes code more reliably.
  // P51B3-A
  // complete code, not incomplete (odd fence-line count).
  let _openFence = '';
  for (const _line of String(msg.content || '').split('\n')) {
    const _m = /^\s*(`{3,}|~{3,})\s*(.*?)\s*$/.exec(_line); // P51B76-G info
    if (!_m || _m[2].includes(_m[1][0])) continue;
    if (!_openFence) _openFence = _m[1];
    else if (_m[1][0] === _openFence[0] && _m[1].length >= _openFence.length
        && !_m[2]) _openFence = '';
  }
  const codeIncomplete = Boolean(_openFence);
  const sizeMatch = /:(\d+(?:\.\d+)?)([bm])\b/i.exec(msg.model || '');
  const smallModel = sizeMatch
    && (sizeMatch[2].toLowerCase() === 'm' || Number(sizeMatch[1]) <= 2);
  const allMsgs = getMessages?.() || [];
  const atMsg = allMsgs.indexOf(msg);
  // P51B85-B: a latest unsaved (Temporary) reply offered Continue
  // it can never honour. Older saved replies keep theirs (FIX43-A:
  // visible, click explains Branch); latest saved/interrupted work.
  const isLatestMsg = atMsg >= 0 && atMsg === allMsgs.length - 1;
  const canContinue = msg.content.length <= 100_000
    && Boolean(msg.id || msg.interrupted || !isLatestMsg);
  const continueNextStep = canContinue
    ? 'Continue reply carries on from here'
    : 'Ask for the next part in a new message';
  // FIX42-A: own plain line above actions.
  const truncatedHtml = (!msg.interrupted && msg.generation?.truncated !== true && codeIncomplete
      ? `<div class="msg-code-incomplete-notice" role="status"><span class="msg-stopped" data-test-id="msg-code-incomplete"><strong>This code looks incomplete</strong> — it may not run. ${continueNextStep}, or ask the model to rewrite the whole file${smallModel ? '; a small local model may still make mistakes — a bigger model writes code more reliably' : ''}.</span>${canContinue ? '<button type="button" class="continue-reply-btn" data-test-id="continue-reply-btn">Continue reply</button>' : ''}</div>`
      : '');
  const prevReply = (atMsg < 0 ? allMsgs : allMsgs.slice(0, atMsg))
    .findLast((m) => m.role === 'assistant');
  const prevName = prevReply
    ? (resolveMessageModel?.(prevReply.model)?.name || prevReply.model || '') : '';
  const repeatMeta = Boolean(prevName
    && prevName === (model?.name || msg.model || ''));
  const metaHtml = repeatMeta && getSetting('showMessageTimes') !== true ? ''
    : `<div class="msg-meta">${repeatMeta ? '' : `
        <span class="msg-author" data-test-id="msg-author">${escapeHtml(model?.name || msg.model || "Assistant")}</span>
        ${msg.instant || !model?.provider || (model.name || msg.model || '').toLowerCase().includes(info.label.toLowerCase()) ? '' : `<span class="msg-provider-tag" style="color:color-mix(in srgb, ${info.color} 50%, var(--text-primary))">${escapeHtml(info.label)}</span>`}`}
        <span class="msg-time">${formatTime(msg.created_at)}</span>
        ${Number.isFinite(msg.response_time) ? `<span class="msg-response-time" title="Reply took ${msg.response_time.toFixed(1)} seconds">${msg.response_time.toFixed(1)}s</span>` : ""}
      </div>`;

  node.innerHTML = `
    <div class="msg-body">
      ${metaHtml}
      ${stateStripHtml}
      <article class="assistant-response" data-test-id="assistant-response">${msg.content ? (getSetting('renderAssistantMarkdown') === false ? escapeHtml(msg.content) : renderMarkdown(msg.content)) : ""}</article>
      ${toolCallsHtml}
      ${citationsHtml}
      ${promptSourcesMarkup(sources.filter(isPromptSource))}
      ${reloadArtifacts.length ? '<div class="msg-artifacts"></div>' : ''}
      ${mediaHtml(msg, { chatId, messageId: msg.id })}
      ${labelMarkup(msg.labels)}
      ${!msg.interrupted && msg.generation?.truncated === true ? `<div class="msg-truncated-notice" role="status">
        <span class="msg-stopped" data-test-id="msg-truncated"><strong>Stopped at the length limit.</strong> This reply is incomplete${codeIncomplete ? ' and the code may not run' : ''}. ${msg.content.length > 100_000 ? 'It is too long to continue here — ask for the next part in a new message' : continueNextStep}${smallModel ? '; a small local model may still make mistakes — a bigger model writes code more reliably' : ''}.</span>
        ${canContinue ? '<button type="button" class="continue-reply-btn" data-test-id="continue-reply-btn">Continue reply</button>' : ''}
      </div>` : ''}
      ${truncatedHtml}
      ${msg.generation?.web_search_status === 'failed' ? '<div class="chat-auto-search">Web search unavailable — written without web sources.</div>' : msg.generation?.web_search_status === 'empty' ? '<div class="chat-auto-search">Searched the web, found no sources — written without web sources.</div>' : ''}
      <div class="msg-actions always-visible" role="group" aria-label="Message actions">
        <button type="button" class="msg-action-btn copy-msg-btn" data-test-id="copy-msg-btn" aria-label="Copy message" title="Copy message"><i class="fa-regular fa-copy" aria-hidden="true"></i> <span class="msg-action-label">Copy</span></button>
        <button type="button" class="msg-action-btn copy-selection-btn" hidden>Copy selection</button>
        ${msg.interrupted ? `<span class="msg-stopped" data-test-id="msg-stopped">${msg.incompleteStream ? 'Response interrupted' : 'Stopped'}</span>` : ''}
        ${msg.interrupted && canContinue ? '<button type="button" class="msg-action-btn continue-reply-btn" data-test-id="continue-reply-btn">Continue reply</button>' : ''}
        <button class="msg-action-btn regenerate-btn" data-test-id="regenerate-btn" aria-label="Regenerate response" title="Regenerate response"><i class="fa-solid fa-arrow-rotate-right" aria-hidden="true"></i> <span class="msg-action-label">Regenerate</span></button>
        ${window.__sangamVoice || 'speechSynthesis' in window ? '<button type="button" class="msg-action-btn speak-msg-btn" aria-label="Speak: read this message aloud" title="Speak: read this message aloud" aria-pressed="false"><i class="fa-solid fa-volume-high" aria-hidden="true"></i> <span class="msg-action-label">Speak</span></button>' : ''}
        ${Array.isArray(msg.generation?.versions) && msg.generation.versions.length ? `<span class="msg-version-pager" data-test-id="msg-version-pager" role="group" aria-label="Earlier versions of this reply">
          <button type="button" class="msg-action-btn version-prev-btn" aria-label="View earlier version">‹</button>
          <span class="msg-version-label">Version ${msg.generation.versions.length + 1} of ${msg.generation.versions.length + 1}</span>
          <button type="button" class="msg-action-btn version-next-btn" aria-label="View later version" disabled>›</button>
          <button type="button" class="msg-action-btn version-restore-btn" hidden>Use this version</button>
        </span>` : ''}
        ${msg.generation?.edited_at ? '<span class="msg-edited" data-test-id="msg-edited">Edited</span>' : ''}
        <button class="msg-action-btn msg-more-btn" data-test-id="msg-more-btn" type="button" aria-label="More message actions" title="More message actions" aria-expanded="false"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i> <span class="msg-action-label">More</span></button>
        <div class="msg-more-menu hidden" data-test-id="msg-more-menu" role="group" aria-label="More message actions">
        <button class="msg-action-btn save-msg-btn" aria-label="Save as Markdown file"><i class="fa-regular fa-bookmark" aria-hidden="true"></i> Save as Markdown file</button>
        <button type="button" class="msg-action-btn save-artifact-btn">Save as document</button>
        ${getProjectId?.() && msg.content?.trim() ? `<button type="button" class="msg-action-btn save-project-reply-btn${msg.id ? '' : ' hidden'}">Save reply to project</button>` : ''}
        ${branchMessage ? `<button type="button" class="msg-action-btn branch-msg-btn${msg.id ? '' : ' hidden'}"><i class="fa-solid fa-code-branch" aria-hidden="true"></i> Branch from here</button>` : ''}
        ${branchWithModel ? `<button type="button" class="msg-action-btn branch-model-btn${msg.id ? '' : ' hidden'}">Branch with another model</button>` : ''}
        ${msg.id && chatId ? `<button type="button" class="msg-action-btn edit-reply-btn" data-test-id="edit-reply-btn">Edit reply</button>
        <button type="button" class="msg-action-btn side-chat-btn" data-test-id="side-chat-btn">Side chat</button>
        <button type="button" class="msg-action-btn multi-ask-btn" data-test-id="multi-ask-btn">Ask other models</button>
        <button type="button" class="msg-action-btn rewrite-btn" data-test-id="rewrite-btn">Rewrite reply</button>
        <button type="button" class="msg-action-btn overview-btn" data-test-id="overview-btn">Conversation overview</button>
        <button type="button" class="msg-action-btn bg-command-btn" data-test-id="bg-command-btn">Run command in background</button>` : ''}
        ${quoteMessage ? '<button type="button" class="msg-action-btn quote-msg-btn">Quote in draft</button>' : ''}
        ${openMessageLabels ? `<button type="button" class="msg-action-btn labels-msg-btn${msg.id ? '' : ' hidden'}">Edit labels</button>` : ''}
        ${copyMessageLink ? `<button type="button" class="msg-action-btn link-msg-btn${msg.id ? '' : ' hidden'}">Copy message link</button>` : ''}
        ${shareAction}
        ${exportMessage ? '<button type="button" class="msg-action-btn export-msg-btn">Download Markdown</button>' : ''}
        <button class="msg-action-btn workflow-msg-btn" aria-label="Turn this chat into a workflow"><i class="fa-solid fa-diagram-project" aria-hidden="true"></i> Workflow</button>
        <button type="button" class="msg-action-btn inspect-msg-btn" aria-label="Inspect this message's evidence" aria-controls="inspectorPanel"><i class="fa-solid fa-circle-info" aria-hidden="true"></i> Inspect</button>
        <button class="msg-action-btn quality-msg-btn" aria-label="Check writing: this message's writing quality"><i class="fa-solid fa-spell-check" aria-hidden="true"></i> Check writing</button>
        <button class="msg-action-btn humanize-msg-btn" aria-label="Natural rewrite: rewrite this message in plainer, more natural phrasing"><i class="fa-solid fa-pen" aria-hidden="true"></i> Natural rewrite</button>
        ${msg.id ? `<button class="msg-action-btn feedback-btn${msg.feedback === 'up' ? ' feedback-active' : ''}" data-test-id="feedback-btn" aria-label="Thumbs up" data-value="up" aria-pressed="${msg.feedback === 'up'}"><i class="fa-regular fa-thumbs-up" aria-hidden="true"></i></button>
        <button class="msg-action-btn feedback-btn${msg.feedback === 'down' ? ' feedback-active' : ''}" data-test-id="feedback-btn" aria-label="Thumbs down" data-value="down" aria-pressed="${msg.feedback === 'down'}"><i class="fa-regular fa-thumbs-down" aria-hidden="true"></i></button>` : ''}
        </div>
      </div>
    </div>`; // Copy button
  reloadToolCalls.forEach((tool) => showToolCallInNode(node, tool,
    validId(chatId) && validId(msg.id) ? { chatId, messageId: msg.id } : null));
  reloadCitations.forEach((citation) => showCitationInNode(node, citation));
  reloadArtifacts.forEach((artifact, index) => {
    if (artifact && typeof artifact === 'object') {
      const source = /^[a-f0-9]{12}$/.test(chatId || '') && /^[a-f0-9]{12}$/.test(msg.id || '')
        ? { chatId, messageId: msg.id, index } : null;
      showArtifactInNode(node, artifact, { finalized: true, source, index });
    }
  });
  wireChatAttachments(node, msg, chatId);
  const moreBtn = wireMessageActions(node);
  wireBranchButton(node, msg, branchMessage);
  wireCopyMessage(node.querySelector('.copy-msg-btn'), msg, node);
  wireCopySelection(node);

  // Regenerate button
  const regenBtn = node.querySelector('.regenerate-btn');
  regenBtn.addEventListener('click', () => regenerate(msg));
  node.querySelector('.branch-model-btn')?.addEventListener('click', () => branchWithModel(msg));
  const refreshAfterPanel = () => {
    // Panels append or edit saved messages; reload this conversation
    // through the same path a reopen uses.
    document.dispatchEvent(new CustomEvent('sangam:reload-active-chat'));
  };
  const openPanel = async (load, open) => {
    try { open(await load()); } catch {
      showToast({ type: 'error', title: 'Could not open that panel',
        message: 'Try again in a moment.' });
    }
  };
  const panels = () => import('./chat_panels.js');
  node.querySelector('.edit-reply-btn')?.addEventListener('click', () => viewingEarlier()
    ? showToast({ type: 'info', title: 'Use this version first', message: 'Edit uses the current reply.' })
    : openPanel(panels, (m) => m.openEditAssistant({ chatId, message: msg, onSaved: refreshAfterPanel })));
  node.querySelector('.side-chat-btn')?.addEventListener('click', () => openPanel(panels,
    (m) => m.openSideChat({ chatId, messageId: msg.id,
      modelId: getSelectedModel?.()?.id || msg.model, onKept: refreshAfterPanel })));
  node.querySelector('.rewrite-btn')?.addEventListener('click', () => viewingEarlier()
    ? showToast({ type: 'info', title: 'Use this version first', message: 'Rewrite uses the current reply.' })
    : openPanel(panels, (m) => m.openRewrite({ chatId, message: msg,
      modelId: getSelectedModel?.()?.id || msg.model, onSaved: refreshAfterPanel })));
  node.querySelector('.overview-btn')?.addEventListener('click', () => openPanel(panels,
    (m) => m.openOverview({ chatId, onChanged: refreshAfterPanel })));
  node.querySelector('.bg-command-btn')?.addEventListener('click', () => openPanel(panels,
    (m) => m.openBackgroundCommand({ chatId,
      modelId: getSelectedModel?.()?.id || msg.model, onDone: refreshAfterPanel })));
  node.querySelector('.multi-ask-btn')?.addEventListener('click', () => openPanel(panels,
    (m) => {
      m.openMultiAsk({ chatId, initialPrompt: promptForReply()?.content || '',
        onKept: refreshAfterPanel });
    }));
  const versions = Array.isArray(msg.generation?.versions) ? msg.generation.versions : [];
  if (versions.length) {
    let viewing = versions.length; // index of current; < length = a version
    const label = node.querySelector('.msg-version-label');
    const prev = node.querySelector('.version-prev-btn');
    const next = node.querySelector('.version-next-btn');
    const restore = node.querySelector('.version-restore-btn');
    const article = node.querySelector('article.assistant-response');
    const currentHtml = article.innerHTML;
    const show = () => {
      label.textContent = `Version ${viewing + 1} of ${versions.length + 1}`;
      prev.disabled = viewing === 0;
      next.disabled = viewing === versions.length;
      restore.hidden = viewing === versions.length;
      node._viewedText = viewing === versions.length ? msg.content
        : (typeof versions[viewing]?.content === 'string' ? versions[viewing].content : '');
      if (viewing === versions.length) article.innerHTML = currentHtml;
      else article.innerHTML = node._viewedText ? renderMarkdown(node._viewedText)
        : '<p class="settings-hint">This version is empty.</p>';
      wireFinalResponse(node, chatId, msg);
    };
    // FIX36-A: reaching either end disables the focused pager
    // button and focus fell to <body>; hand it to the sibling
    // that can still move (mouse users keep their place too).
    prev.addEventListener('click', () => {
      const hadFocus = document.activeElement === prev;
      viewing = Math.max(0, viewing - 1); show();
      if (hadFocus && prev.disabled) next.focus();
    });
    next.addEventListener('click', () => {
      const hadFocus = document.activeElement === next;
      viewing = Math.min(versions.length, viewing + 1); show();
      if (hadFocus && next.disabled) prev.focus();
    });
    restore.addEventListener('click', async () => {
      // FIX36-A: disabling the focused restore (and the pager)
      // dropped focus to <body>; More keeps the place during the
      // restore, then the composer takes it after the reload
      // rebuilds this node (fine pointer only).
      const hadFocus = document.activeElement === restore;
      if (hadFocus) moreBtn?.focus({ preventScroll: true });
      restore.disabled = true;
      prev.disabled = next.disabled = true; // no navigating mid-restore
      try {
        await apiPost(`/chats/${encodeURIComponent(chatId)}/messages/${encodeURIComponent(msg.id)}/restore`,
                      { version_index: viewing });
        refreshAfterPanel();
        if (hadFocus && window.matchMedia('(pointer: fine)').matches) {
          node.closest('.chat-view')?.querySelector('.composer-textarea')
            ?.focus({ preventScroll: true });
        }
      } catch (error) {
        showToast({ type: 'error', title: 'Could not restore that version', message: error.message });
        restore.disabled = false;
        show();
      }
    });
  }
  node.querySelector('.quote-msg-btn')?.addEventListener('click', () => quoteMessage(msg, node._viewedText));
  node.querySelector('.labels-msg-btn')?.addEventListener('click', () => openMessageLabels(msg, moreBtn));
  node.querySelector('.link-msg-btn')?.addEventListener('click', () => copyMessageLink(msg));
  node.querySelector('.share-msg-btn')?.addEventListener('click', () => shareMessage(moreBtn));
  node.querySelector('.export-msg-btn')?.addEventListener('click', () => exportMessage(msg, node._viewedText));
  node.querySelector('.continue-reply-btn')?.addEventListener('click', () => continueResponse(msg));
  const saveProject = node.querySelector('.save-project-reply-btn');
  saveProject?.addEventListener('click', async () => {
    if (saveProject.disabled) return;
    if (viewingEarlier()) { showToast({ type: 'info', title: 'Use this version first', message: 'That saves the current reply.' }); return; }
    saveProject.disabled = true;
    const finish = startChatAction(saveProject);
    try {
      await saveProjectReply(msg);
    } catch (error) {
      showToast({ type: 'error', title: 'Could not save the reply to the project', message: error.message });
    } finally {
      saveProject.disabled = false;
      finish();
    }
  });

  const saveBtn = node.querySelector('.save-msg-btn');
  const saveArtifact = node.querySelector('.save-artifact-btn');
  let savedArtifactId; let savedArtifactText;
  saveArtifact.addEventListener('click', async () => {
    if (saveArtifact.disabled) return;
    const text = node._viewedText ?? msg.content;
    if (!text?.trim()) {
      showToast({ type: 'info', title: 'Nothing to save' });
      return;
    }
    saveArtifact.disabled = true;
    let finish;
    try {
      const { getActiveTabId, openArtifactWorkspace } = await import('../tabs/tabs.js');
      if (!node.getClientRects().length) return;
      const initiatingTab = getActiveTabId();
      const canonical = text === msg.content && /^[a-f0-9]{12}$/.test(chatId || '') && /^[a-f0-9]{12}$/.test(msg.id || '');
      let reference = savedArtifactText === text ? savedArtifactId : undefined;
      if (canonical || !reference) finish = startChatAction(saveArtifact);
      if (canonical) {
        const saved = await (await apiPost(`/chats/${chatId}/messages/${msg.id}/document`, {})).json();
        reference = saved.id;
      } else if (!reference) {
        const firstLine = text.split('\n', 1)[0].replace(/^#+\s+/, '').trim();
        const saved = await (await apiPost('/artifacts', {
          title: firstLine.slice(0, 80) || 'Chat reply', type: 'doc', content: text,
        })).json();
        savedArtifactId = reference = saved.id; savedArtifactText = text;
      }
      if (!validArtifactId(reference)) throw new Error('The server did not return a document.');
      if (node.getClientRects().length && getActiveTabId() === initiatingTab) {
        const tabId = openArtifactWorkspace(reference);
        if (tabId) document.getElementById(`tab-${tabId}`)?.focus();
      }
    } catch (error) {
      showToast({ type: 'error', title: 'Could not open the reply in Documents', message: error.message });
    } finally {
      saveArtifact.disabled = false;
      finish?.();
    }
  });
  saveBtn?.addEventListener('click', async () => {
    if (saveBtn.disabled) return;
    const text = node._viewedText ?? msg.content;
    if (!text?.trim()) {
      showToast({ type: 'info', title: 'Nothing to save' });
      return;
    }
    saveBtn.disabled = true;
    const finish = startChatAction(saveBtn);
    const stamp = new Date().toISOString().replace(/[:.]/g, '-').slice(0, 16);
    const form = new FormData();
    form.append('file', new Blob([text || ''], { type: 'text/markdown' }), `sangam-answer-${stamp}.md`);
    try {
      const res = await apiFetch('/files', { method: 'POST', body: form });
      if (!res.ok) throw new Error(plainApiMessage(res.status, (await res.json().catch(() => ({}))).detail));
      const originalSaveHtml = saveBtn.innerHTML;
      saveBtn.innerHTML = '<i class="fa-solid fa-check" aria-hidden="true"></i> Saved';
      // FIX5: Saved is a moment, not a life sentence — re-enable
      // so the reply can be saved again (e.g. after an edit).
      setTimeout(() => {
        saveBtn.disabled = false;
        if (saveBtn.isConnected) saveBtn.innerHTML = originalSaveHtml;
      }, 2500);
      showToast({ type: 'success', title: 'Answer saved', message: 'Saved as a file — find it in Create → Documents.' });
    } catch (err) {
      saveBtn.disabled = false;
      showToast({ type: 'error', title: 'Save failed', message: plainMsg(err) });
    } finally {
      finish();
    }
  });

  const wfBtn = node.querySelector('.workflow-msg-btn');
  wfBtn?.addEventListener('click', async () => {
    if (wfBtn.disabled) return;
    wfBtn.disabled = true;
    let finish;
    try {
      const { getActiveTabId, showToolSection } = await import('../tabs/tabs.js');
      if (!node.getClientRects().length) return;
      const initiatingTab = getActiveTabId();
      const lastUser = promptForReply();
      const prompt = lastUser?.content?.trim() || '{{input.q}}';
      const name = `From chat: ${(lastUser?.content || 'answer').slice(0, 60)}`;
      finish = startChatAction(wfBtn);
      // P40-AUTO-AGENT: one key per button intent, kept while the
      // outcome is unknown so a retry cannot create it twice.
      if (!wfBtn.dataset.intentKey) {
        wfBtn.dataset.intentKey = globalThis.crypto?.randomUUID?.()
          || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      }
      const res = await apiFetch('/workflows', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name,
          definition: { nodes: [{ id: 'prompt', type: 'llm', config: { prompt } }], edges: [] },
          trigger: 'manual',
          idempotency_key: wfBtn.dataset.intentKey,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      delete wfBtn.dataset.intentKey;
      showToast({ type: 'success', title: data.deduplicated ? 'Already created' : 'Workflow created', message: `"${name}" is ready in Work → Workflows.` });
      if (node.getClientRects().length && getActiveTabId() === initiatingTab) showToolSection('work', 'workflows');
    } catch (err) {
      showToast({ type: 'error', title: 'Workflow failed', message: plainMsg(err) });
    } finally {
      wfBtn.disabled = false;
      finish?.();
    }
  });

  const inspectBtn = node.querySelector('.inspect-msg-btn');
  inspectBtn?.addEventListener('click', () => openPanel(
    () => import('../inspector/inspector.js'),
    (m) => m.inspectMessage(msg, { origin: moreBtn, subscribeMessages, chatId })));

  const speakBtn = node.querySelector('.speak-msg-btn');
  if (speakBtn) {
    const baseHtml = speakBtn.innerHTML;
    speakBtn.addEventListener('click', async () => {
      // FIX5-CHAT-VOICE: speak the markdown source so cleanForSpeech
      // omits code blocks — rendered innerText has no fences, so
      // code was read aloud in full.
      const text = node._viewedText ?? msg.content ?? '';
      if (!text.trim()) {
        showToast({ type: 'info', title: 'Nothing to read aloud' });
        return;
      }
      try {
        const m = await import('../voice/voice.js');
        m.speakText(text, node);
      } catch {
        showToast({ type: 'error', title: 'Could not read this aloud',
          message: 'Voice could not load. Try again in a moment.' });
      }
    });
    // Reflect controller state on this button. FIX4-CHAT-VOICE:
    // unsubscribe once this node leaves the document — every
    // rendered reply used to leave a live listener (and its whole
    // node) behind for the rest of the session.
    import('../voice/voice.js').then((m) => {
      const off = m.onVoiceState((state) => {
        if (!node.isConnected) { off(); return; }
        const active = (state === 'speaking' || state === 'fetching') && m.getSpeakingNode() === node;
        speakBtn.classList.toggle('speaking', active);
        speakBtn.innerHTML = active
          ? '<i class="fa-solid fa-stop" aria-hidden="true"></i> Stop'
          : baseHtml;
        speakBtn.setAttribute('aria-pressed', String(active));
        // P51B113-C: visible text said Stop while the name/title
        // still said Speak, and aria-pressed was absent at rest.
        const speakName = active ? 'Stop reading aloud'
          : 'Speak: read this message aloud';
        speakBtn.setAttribute('aria-label', speakName);
        speakBtn.title = speakName;
      });
    }).catch(() => {});
  }

  function qualityPanel() {
    let panel = node.querySelector('.msg-quality-panel');
    if (!panel) {
      panel = document.createElement('div');
      panel.className = 'msg-quality-panel';
      const actions = node.querySelector('.msg-actions');
      (actions ? actions.parentNode : node).insertBefore(panel, actions ? actions.nextSibling : null);
    }
    return panel;
  }
  let qualityBusy = false; // P51-UI44: check/rewrite share one panel
  const checkBtn = node.querySelector('.quality-msg-btn');
  checkBtn?.addEventListener('click', async () => {
    if (qualityBusy || checkBtn.disabled) return;
    const text = node._viewedText ?? msg.content;
    if (!text?.trim()) {
      showToast({ type: 'info', title: 'Nothing to check' });
      return;
    }
    qualityBusy = true;
    checkBtn.disabled = true;
    if (rewriteBtn) rewriteBtn.disabled = true;
    const panel = qualityPanel();
    panel.innerHTML = '<p>Checking writing…</p>';
    try {
      const res = await apiFetch('/quality/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: text || '' }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      const r = data.readability || {};
      const pre = data.adhd_pre_send_check || {};
      const fmt = (hits) => (hits || []).map((h) => `<li>${escapeHtml(h.pattern || h.rule || '')} (line ${h.line}): “${escapeHtml(h.quote || '')}” — ${escapeHtml(h.fix || h.suggestion || '')}</li>`).join('');
      panel.innerHTML = `<div class="quality-report"><p><strong>Writing check:</strong> ${escapeHtml(data.summary || '')}</p>`
        + `<p>Readability (rough figures, not a grade): ${r.words ?? 0} words, ${r.sentences ?? 0} sentences, avg ${r.avg_sentence_words ?? 0} words/sentence, ${r.long_sentences ?? 0} long sentences. ${escapeHtml(r.note || '')}</p>`
        + (pre.issues?.length ? `<p>Concise-replies pre-send check: ${escapeHtml(pre.issues.join('; '))}</p>` : '<p>Concise-replies pre-send check: first line is an action and last line is a next step.</p>')
        + (data.slop?.length ? `<p>Slop hits:</p><ul>${fmt(data.slop)}</ul>` : '')
        + (data.structure?.length ? `<p>Structural patterns:</p><ul>${fmt(data.structure)}</ul>` : '')
        + `<p>Full ranked findings with fixes: use Check in Settings → Quality, or POST /quality/check. This panel never rewrites your message.</p></div>`;
    } catch (err) {
      panel.innerHTML = `<p>Quality check failed. ${escapeHtml(plainMsg(err))}</p>`;
    } finally {
      qualityBusy = false;
      checkBtn.disabled = false;
      if (rewriteBtn) rewriteBtn.disabled = false;
    }
  });
  const rewriteBtn = node.querySelector('.humanize-msg-btn');
  rewriteBtn?.addEventListener('click', async () => {
    if (qualityBusy || rewriteBtn.disabled) return;
    const text = node._viewedText ?? msg.content;
    if (!text?.trim()) {
      showToast({ type: 'info', title: 'Nothing to rewrite' });
      return;
    }
    qualityBusy = true;
    rewriteBtn.disabled = true;
    if (checkBtn) checkBtn.disabled = true;
    const panel = qualityPanel();
    panel.innerHTML = '<p>Rewriting for readability…</p>';
    try {
      const res = await apiFetch('/quality/humanize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: text || '' }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
      if (!data.rewritten?.trim()) throw new Error('The rewrite came back empty.');
      const changes = (data.changes || []).map((c) => `<li>${escapeHtml(c.pattern)}: “${escapeHtml(c.before)}” → “${escapeHtml(c.after)}”</li>`).join('');
      panel.innerHTML = `<div class="quality-rewrite"><p><strong>Natural rewrite (readability only):</strong></p>`
        + `<article class="assistant-response" data-test-id="assistant-response">${renderMarkdown(data.rewritten || '')}</article>`
        + `<p>${escapeHtml(data.note || '')}</p>`
        + (changes ? `<p>What changed:</p><ul>${changes}</ul>` : '<p>No changes: the text was already plain.</p>')
        + `<button class="msg-action-btn quality-copy-btn" type="button"><i class="fa-regular fa-copy" aria-hidden="true"></i> Copy rewrite</button>`
        + `<p>The original message above is unchanged — copy the rewrite only if you want it.</p></div>`;
      const rewriteArticle = panel.querySelector('.assistant-response');
      if (rewriteArticle) finalizeMarkdownRender(rewriteArticle);
      panel.querySelector('.quality-copy-btn')?.addEventListener('click', () => {
        if (!data.rewritten?.trim()) { showToast({ type: 'info', title: 'Nothing to copy' }); return; }
        copyTextToClipboard(data.rewritten || '').then(() => {
          showToast({ type: 'success', title: 'Rewrite copied' });
        }).catch(() => showToast({ type: 'error', title: 'Rewrite could not be copied' }));
      });
    } catch (err) {
      panel.innerHTML = `<p>Rewrite failed. ${escapeHtml(plainMsg(err, 'Your text is unchanged. Try again in a moment.'))}</p>`;
    } finally {
      qualityBusy = false;
      rewriteBtn.disabled = false;
      if (checkBtn) checkBtn.disabled = false;
    }
  });

  let feedbackSaving = false;
  node.querySelectorAll('.feedback-btn').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (feedbackSaving) return;
      feedbackSaving = true;
      node.querySelectorAll('.feedback-btn').forEach((b) => { b.disabled = true; });
      const value = btn.dataset.value;                 // "up" | "down"
      const wasActive = btn.classList.contains('feedback-active');
      // Server clears feedback when the same value is re-sent (toggle-off undo),
      // so the client always sends the clicked value as-is.
      // Optimistic UI: flip active state immediately, revert on failure.
      node.querySelectorAll('.feedback-btn').forEach((b) => {
        b.classList.remove('feedback-active');
        b.setAttribute('aria-pressed', 'false');
      });
      if (!wasActive) {
        btn.classList.add('feedback-active');
        btn.setAttribute('aria-pressed', 'true');
      }
      try {
        await apiFetch(`/messages/${msg.id}/feedback`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ value }),
        });
        msg.feedback = wasActive ? null : value;   // keep local state in sync for re-renders
        showToast(wasActive
          ? { type: 'info', title: 'Feedback cleared' }
          : { type: 'success', title: 'Thanks!', message: 'Feedback saved.' });
      } catch (err) {
        // Revert optimistic update on failure.
        node.querySelectorAll('.feedback-btn').forEach((b) => {
          b.classList.remove('feedback-active');
          b.setAttribute('aria-pressed', 'false');
        });
        const saved = msg.feedback;
        if (saved) {
          const activeBtn = node.querySelector(`.feedback-btn[data-value="${saved}"]`);
          activeBtn?.classList.add('feedback-active');
          activeBtn?.setAttribute('aria-pressed', 'true');
        }
        showToast({ type: 'error', title: 'Could not save feedback', message: err.message || 'Please try again.' });
      } finally {
        feedbackSaving = false;
        node.querySelectorAll('.feedback-btn').forEach((b) => { b.disabled = false; });
      }
    });
  });

  wireCustomActions(node, msg);
  wireFinalResponse(node, chatId, msg);
  return node;
}

