/**
 * Agent Hub — built-in catalog + custom agents CRUD + runs (Sangam-native, Phase 3).
 *
 * Exports renderAgentHub(bodyEl). Parent wires it as a tab renderer.
 */
import { apiFetch, getApiBaseUrl, parseSSE, plainApiMessage } from '../../shared/http.js';
import { getSetting } from '../../shared/settings_store.js';
import { startJob, finishJob } from '../../core/jobs.js';
import { showToast } from '../../shared/toast.js';
import { copyTextToClipboard, escapeHtml, plainToolName, plainToolSubject, prefersReducedMotion, setWorkspaceDraftStatus, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { wireSectionTabs } from '../../shared/section_tabs.js';
import { rememberedCount, rememberCount, skeletonCards } from '../../shared/surface.js';
import { appendStep, clearLog } from '../../shared/runlog.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

// RW-E: phone Back is each editor's Cancel (the RV-E automations
// pattern) — it closes only the form, asking about unsaved words
// exactly as Cancel does and staying armed while a save is in
// flight or the person keeps editing, instead of switching tab
// underneath and leaving the form open unseen (measured 390px:
// Back from New agent / Build in 4 steps landed on Chat). A form
// the person already navigated away from does not swallow Back:
// the press continues to the previous tab. Manual closes disarm,
// so no dead Back remains.
const formBack = new WeakMap();
function armFormBack(wrap, visible, handler) {
  let rec = formBack.get(wrap);
  if (!rec) {
    rec = {};
    rec.closer = async () => {
      if (!rec.visible()) { history.back(); return; }
      await rec.handler(rec.closer);
    };
    formBack.set(wrap, rec);
  }
  rec.visible = visible;
  rec.handler = handler;
  pushOverlayHistory(rec.closer);
}
function disarmFormBack(wrap) {
  const rec = formBack.get(wrap);
  if (rec) popOverlayHistory(rec.closer);
}
// RX-C: same Back-is-Cancel for inline editors that live inside a
// list row (goal edit), where several can be open at once and a
// list reload must carry the form over instead of destroying its
// typed words. Navigated away from by tap, Back first lands back
// on this tab/section still armed ('suspend'); manual closes
// disarm, so no dead Back remains.
function inlineFormWords(form) {
  return JSON.stringify([...form.querySelectorAll('input, select, textarea')]
    .map((el) => (el.type === 'checkbox' ? el.checked : el.value)));
}
async function confirmDiscardInline(form, baseline, label) {
  if (inlineFormWords(form) === baseline) return true;
  const judged = inlineFormWords(form);
  const ok = await showConfirmDialog({
    title: `Discard your unsaved ${label} changes?`,
    message: 'What you typed has not been saved. '
      + 'Discarding loses those changes.',
    confirmLabel: 'Discard my changes',
  });
  if (ok && form.isConnected && inlineFormWords(form) !== judged) {
    showToast({ type: 'info', title: 'Your newer words were kept',
      message: 'The editor changed while you were deciding, so nothing was discarded.' });
    return false;
  }
  return ok;
}
function armInlineBack(form, handler) {
  let armed = false;
  let suspended = false;
  let dead = false;
  const rearm = () => {
    if (!dead && !armed && form.isConnected) {
      armed = true;
      pushOverlayHistory(closer);
    }
  };
  const closer = () => {
    armed = false;
    if (!form.isConnected) { history.back(); return undefined; }
    if (!form.offsetParent) {
      if (!suspended) { suspended = true; armed = true; return 'suspend'; }
      return 'pass';
    }
    suspended = false;
    return handler(rearm);
  };
  const onVisible = () => {
    if (!form.isConnected) { disarm(); return; }
    if (form.offsetParent) rearm();
  };
  const onTap = () => setTimeout(onVisible, 0);
  document.addEventListener('sangam:tab-changed', onVisible);
  document.addEventListener('sangam:section-selected', onVisible);
  document.addEventListener('click', onTap, true);
  rearm();
  const disarm = () => {
    dead = true;
    document.removeEventListener('sangam:tab-changed', onVisible);
    document.removeEventListener('sangam:section-selected', onVisible);
    document.removeEventListener('click', onTap, true);
    if (armed) { armed = false; popOverlayHistory(closer); }
  };
  return disarm;
}
function focusOpener(bodyEl, selector, wrap) {
  const owned = wrap.contains(document.activeElement)
    || document.activeElement === document.body;
  if (owned) bodyEl.querySelector(selector)?.focus();
}


// P44-AUTO-AGENT: one idempotency key per create/import/
// duplicate/diary/share intent, scoped to the exact payload and
// kept only while the outcome is unknown (network failure), so a
// hand retry after a lost response replays instead of duplicating
// the agent or minting a second share link. Rotated after any
// definitive answer.
// FIX7-SCREENS: My agents and the delegate picker both load the
// agent list when Work opens — share one in-flight answer instead
// of two identical requests. Only the in-flight window is shared,
// so a create/edit reload always reads fresh.
let agentsInFlight = null;
function fetchAgents() {
  if (!agentsInFlight) {
    agentsInFlight = apiFetch('/agents').then((r) => r.json())
      .finally(() => { agentsInFlight = null; });
  }
  return agentsInFlight;
}

const agentIntents = new Map();
function agentIntentKey(scope) {
  if (!agentIntents.has(scope)) {
    agentIntents.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return agentIntents.get(scope);
}
function settleAgentIntent(scope, err) {
  if (!err || err?.status !== 0) agentIntents.delete(scope);
}

// Built-in agents catalog (static)
const BUILTINS = [
  { id: 'researcher', name: 'Researcher', icon: 'fa-magnifying-glass',
    desc: 'Web research with cited answers.', tools: ['web_search'] },
  { id: 'coder', name: 'Coder', icon: 'fa-code',
    desc: 'Writes and edits code, runs commands.', tools: ['list_files', 'read_file', 'write_file', 'edit_file', 'run_bash', 'execute_code', 'code_map'] },
  { id: 'writer', name: 'Writer', icon: 'fa-pen',
    desc: 'Drafts and refines prose. No tools, pure language.', tools: [] },
  { id: 'analyst', name: 'Analyst', icon: 'fa-chart-line',
    desc: 'Research + code for data analysis.', tools: ['web_search', 'execute_code', 'read_file', 'list_files'] },
];

const ALL_TOOLS = ['web_search', 'read_file', 'list_files', 'write_file', 'edit_file',
  'run_bash', 'execute_code', 'code_map', 'generate_image',
  'ask_user', 'wait_timer', 'diary_write'];

// FIX30-D: plain names for the tool pickers — the stored values stay
// the same; nobody should have to read snake_case to tick a box.
const TOOL_LABELS = {
  web_search: 'Search the web', read_file: 'Read files',
  list_files: 'List files', write_file: 'Write files',
  edit_file: 'Edit files', run_bash: 'Run commands',
  execute_code: 'Run code', code_map: 'Map the code',
  generate_image: 'Make images', ask_user: 'Ask you a question',
  wait_timer: 'Wait on a timer', diary_write: 'Write in the diary',
};
const toolLabel = (t) => TOOL_LABELS[t] || t;
const POLICY_LABELS = {
  default: 'Ask for sensitive actions',
  always_ask: 'Ask before every action',
  automatic: 'Automatic (blocked actions stay blocked)',
  read_only: 'Read-only',
};

let modelsCache = null;
let modelsPartialProviders = [];

/** Providers whose catalogs failed to refresh on the last /models fetch
 *  (the X-Sangam-Incomplete-Providers header); models from those
 *  providers may be missing from the list. */
function getModelsPartialProviders() {
  return [...modelsPartialProviders];
}

async function getModels() {
  if (modelsCache) return modelsCache;
  try {
    const res = await apiFetch('/models');
    modelsPartialProviders = (res.headers.get('X-Sangam-Incomplete-Providers') || '')
      .split(',').map((s) => s.trim()).filter(Boolean);
    const data = await res.json();
    modelsCache = data.models || data || [];
  } catch {
    modelsCache = [];
  }
  return modelsCache;
}

/** True when the model can be used for a tool-using run (same rule as the
 *  backend /agent/run 422 gate: tools or chart_tools). */
function modelSupportsTools(model) {
  const caps = model?.capabilities || {};
  return Boolean(caps.tools || caps.chart_tools);
}


/** P8-BIG-1 delegate surface: background hand-off to a saved agent. */
async function wireDelegatePanel(bodyEl) {
  const panel = bodyEl.querySelector('#hubDelegate');
  if (!panel) return;
  const select = panel.querySelector('[data-delegate-agent]');
  const form = panel.querySelector('[data-delegate-form]');
  const status = panel.querySelector('[data-delegate-status]');
  const runsEl = panel.querySelector('[data-delegate-runs]');

  let runsEtag = null;
  let runsInFlight = false;
  async function refreshRuns() {
    // P51-PERF-MOBILE: single-flight, hidden-aware, conditional —
    // a locked phone no longer re-downloads the same run rows.
    if (runsInFlight) return;
    if (document.hidden && runsEtag) {
      setTimeout(() => { if (panel.isConnected) refreshRuns(); }, 5000);
      return;
    }
    runsInFlight = true;
    try {
      const res = await apiFetch('/delegated-runs', {
        headers: runsEtag ? { 'X-Sangam-If-None-Match': runsEtag } : {},
      });
      if (res.status === 304) {
        // Unchanged and something was running last we saw: keep the
        // 5 s cadence until a changed answer says otherwise.
        if (panel.isConnected) {
          setTimeout(() => { if (panel.isConnected) refreshRuns(); }, 5000);
        }
        return;
      }
      runsEtag = res.headers.get('etag') || runsEtag;
      const data = await res.json();
      const runs = data.runs || [];
      runsEl.innerHTML = runs.length ? `<div class="lib-list">${runs.map((r) => `
        <div class="lib-row">
          <div class="lib-row-main">
            <strong>${escapeHtml(r.title.replace(/^Delegated · /, ''))}</strong>
            <span class="settings-hint">${escapeHtml(r.created_at ? new Date(r.created_at).toLocaleString() : '')}${r.error ? ` · ${escapeHtml(r.error)}` : ''}</span>
          </div>
          <span class="lib-status ${r.status === 'done' ? 'on' : 'off'}">${escapeHtml(r.status === 'running' ? 'Working…' : r.status)}</span>
        </div>`).join('')}</div>`
        : '<p class="settings-hint">Nothing delegated yet.</p>';
      if (runs.some((r) => r.status === 'running') && panel.isConnected) {
        setTimeout(() => { if (panel.isConnected) refreshRuns(); }, 5000);
      }
    } catch {
      runsEtag = null; // error render replaces the list; refetch full
      runsEl.innerHTML = '<p class="settings-hint">Could not load delegated tasks.</p>';
    } finally {
      runsInFlight = false;
    }
  }

  try {
    const data = await fetchAgents();
    const agents = Array.isArray(data) ? data : (data.agents || []);
    select.innerHTML = agents.length
      ? agents.map((a) => `<option value="${escapeHtml(a.id)}">${escapeHtml(a.name)}</option>`).join('')
      : '<option value="">Create an agent first (above)</option>';
    select.disabled = !agents.length;
    select.title = agents.length ? '' : 'Create an agent first (above)';
  } catch {
    select.innerHTML = '<option value="">Could not load agents</option>';
  } finally {
    select.removeAttribute('aria-busy');
  }
  refreshRuns();

  // P32-AUTO-AGENT: one idempotency key per delegate intent
  // (scoped to the exact task), kept while the outcome is
  // unknown so a lost response retried by hand returns the run
  // that already started; rotated after a definitive answer.
  let delegateIntent = null;
  form.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const agentId = select.value;
    const task = form.querySelector('[name="task"]').value.trim();
    if (!agentId) { status.textContent = 'Choose an agent first — if none is listed, create one above.'; return; }
    if (!task) { status.textContent = 'Write the task first.'; return; }
    const goal = form.querySelector('[name="goal"]')?.value.trim() || null;
    const checklist = (form.querySelector('[name="checklist"]')?.value || '')
      .split('\n').map((s) => s.trim()).filter(Boolean);
    const scope = JSON.stringify([agentId, task, goal, checklist]);
    if (!delegateIntent || delegateIntent.scope !== scope) {
      delegateIntent = { scope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    const btn = form.querySelector('[type="submit"]');
    btn.disabled = true;
    status.textContent = 'Handing it over…';
    try {
      const res = await apiFetch(`/agents/${agentId}/delegate`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task, goal, checklist,
          idempotency_key: delegateIntent.key }),
      });
      const data = await res.json();
      delegateIntent = null;
      status.textContent = data.message || 'Delegated.';
      form.querySelector('[name="task"]').value = '';
      showToast({ type: 'success', title: data.deduplicated ? 'Already delegated — not started twice' : 'Task delegated' });
      refreshRuns();
    } catch (err) {
      // Network failure (status === 0): outcome unknown, keep
      // the intent key (and the typed task) for the retry. A
      // definitive HTTP answer rotates the key.
      if (err?.status !== 0) delegateIntent = null;
      status.textContent = err?.message || String(err);
    } finally {
      btn.disabled = false;
    }
  });
}


/** P8-AGENT-1: suggest-only routing + bundle import with dry-run. */
function wireRouteImport(bodyEl) {
  const routeForm = bodyEl.querySelector('[data-route-form]');
  routeForm?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const out = bodyEl.querySelector('[data-route-result]');
    const task = routeForm.querySelector('[name="route_task"]').value.trim();
    if (!task) return;
    try {
      const data = await (await apiFetch('/agents/route', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task }),
      })).json();
      const s = data.suggestions || [];
      out.textContent = s.length
        ? s.map((x) => `${x.name} (${x.reasons.join('; ')})`).join(' · ')
        : 'No agent matches yet — add tags or skills to your agents.';
    } catch (err) { out.textContent = err?.message || String(err); }
  });
  const importForm = bodyEl.querySelector('[data-import-form]');
  const goBtn = bodyEl.querySelector('[data-import-go]');
  const result = bodyEl.querySelector('[data-import-result]');
  const readBundle = () => JSON.parse(
    importForm.querySelector('[name="bundle"]').value);
  importForm?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    try {
      const data = await (await apiFetch('/agents/import/dry-run', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bundle: readBundle() }),
      })).json();
      if (!data.ok) {
        result.textContent = `Cannot import: ${(data.errors || []).join('; ')}`;
        goBtn.hidden = true;
        return;
      }
      const notes = [...(data.warnings || []),
        ...(data.dropped_tools?.length
          ? [`Unknown tools dropped: ${data.dropped_tools.map(toolLabel).join(', ')}`] : [])];
      result.textContent = `Ready: "${data.name}" with `
        + `${data.agent.tool_names.length} tools, ${data.agent.skill_names.length} skills.`
        + (notes.length ? ` ${notes.join(' ')}` : '');
      goBtn.hidden = false;
    } catch (err) {
      result.textContent = `Not valid JSON: ${err?.message || err}`;
      goBtn.hidden = true;
    }
  });
  goBtn?.addEventListener('click', async () => {
    const bundle = readBundle();
    const scope = `import:${JSON.stringify(bundle)}`;
    try {
      const data = await (await apiFetch('/agents/import', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bundle,
          idempotency_key: agentIntentKey(scope) }),
      })).json();
      settleAgentIntent(scope);
      showToast({ type: 'success',
        title: data.deduplicated
          ? `Already imported "${data.agent.name}" — not copied twice`
          : `Imported "${data.agent.name}"` });
      goBtn.hidden = true;
      result.textContent = '';
      importForm.reset();
      if (bodyEl.isConnected) await loadMine(bodyEl);
    } catch (err) {
      settleAgentIntent(scope, err);
      result.textContent = err?.message || String(err);
    }
  });
}

/** P8-AGENT-2: per-agent diary (the agent's own home). */
async function openDiary(bodyEl, agent) {
  const wrap = bodyEl.querySelector('#hubFormWrap');
  if (!wrap) return;
  wrap.innerHTML = `<div class="sp-custom-section" data-diary>
    <h4>${escapeHtml(agent.name)} — diary</h4>
    <p class="settings-hint">Notes, decisions and run summaries. The newest
    entries are shown to the agent at the start of each run.</p>
    <div data-diary-list><p class="settings-hint">Loading…</p></div>
    <form class="lib-form" data-diary-form>
      <label>Title <input type="text" name="title" required maxlength="200"></label>
      <label>Note <textarea name="body" rows="2" maxlength="4000"></textarea></label>
      <button class="btn-primary btn-sm" type="submit">Add to diary</button>
      <button class="btn-secondary btn-sm" type="button" data-diary-close>Close</button>
    </form></div>`;
  wrap.scrollIntoView({ block: 'nearest' });
  const list = wrap.querySelector('[data-diary-list]');
  const refresh = async () => {
    try {
      const data = await (await apiFetch(
        `/agents/${encodeURIComponent(agent.id)}/diary`)).json();
      const entries = data.entries || [];
      list.innerHTML = entries.length ? entries.map((e) => `
        <div class="lib-row"><div class="lib-row-main">
          <strong>${escapeHtml(e.title)}</strong>
          <span class="settings-hint">${escapeHtml(e.kind)} · ${escapeHtml(e.created_at ? new Date(e.created_at).toLocaleString() : '')}</span>
          ${e.body ? `<span>${escapeHtml(e.body)}</span>` : ''}
        </div>
        <button class="btn-secondary btn-sm" data-diary-del="${escapeHtml(e.id)}"
          aria-label="Delete diary entry ${escapeHtml(e.title)}">Delete</button></div>`).join('')
        : '<p class="settings-hint">No diary entries yet. Runs add summaries here automatically.</p>';
      list.querySelectorAll('[data-diary-del]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const title = btn.getAttribute('aria-label').replace('Delete diary entry ', '');
          const ok = await showConfirmDialog({
            title: 'Delete diary entry?',
            message: `“${title}” will be permanently deleted.`,
            confirmLabel: 'Delete',
          });
          if (!ok) return;
          try {
            await apiFetch(`/agents/${encodeURIComponent(agent.id)}/diary/${encodeURIComponent(btn.dataset.diaryDel)}`,
              { method: 'DELETE' });
            refresh();
          } catch (err) {
            showToast({ type: 'error', title: 'Diary entry could not be deleted',
              message: err?.message || String(err) });
          }
        });
      });
    } catch (err) {
      list.innerHTML = `<p class="settings-hint" role="alert">Could not load diary: ${escapeHtml(err?.message || err)}</p>`;
    }
  };
  wrap.querySelector('[data-diary-form]')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = ev.target;
    const entry = { title: form.title.value.trim(),
                    body: form.body.value, kind: 'note' };
    const scope = `diary:${agent.id}:${JSON.stringify(entry)}`;
    try {
      await apiFetch(`/agents/${encodeURIComponent(agent.id)}/diary`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...entry,
          idempotency_key: agentIntentKey(scope) }),
      });
      settleAgentIntent(scope);
      form.reset();
      refresh();
    } catch (err) {
      settleAgentIntent(scope, err);
      showToast({ type: 'error', title: 'Diary entry could not be added',
        message: err?.message || String(err) });
    }
  });
  wrap.querySelector('[data-diary-close]')?.addEventListener('click',
    () => { wrap.innerHTML = ''; });
  refresh();
}

/** P8-AGENT-2: skill graph, registry freshness, per-model skill
 *  bindings, dry-route preview and two-axis code review. Plain,
 *  grouped text — the graph is readable without a canvas. */
function wireDepthPanel(bodyEl) {
  const panel = bodyEl.querySelector('#hubDepth');
  if (!panel) return;
  const out = panel.querySelector('[data-depth-result]');
  const show = (text) => { out.textContent = text; };

  panel.querySelector('[data-depth-graph]')?.addEventListener('click', async () => {
    try {
      const g = await (await apiFetch('/agents/skill-graph')).json();
      const byKind = {};
      (g.nodes || []).forEach((n) => {
        (byKind[n.kind] = byKind[n.kind] || []).push(
          n.label + (n.kind === 'skill' && !n.installed ? ' (missing)' : ''));
      });
      const lines = Object.entries(byKind).map(
        ([kind, labels]) => `${kind}s (${labels.length}): ${labels.join(', ')}`);
      lines.push(`connections: ${(g.edges || []).length}`);
      if (g.missing_skills?.length) {
        lines.push(`linked but not installed: ${g.missing_skills.join(', ')}`);
      }
      show(lines.join('\n') || 'No skills or agents linked yet.');
    } catch (err) { show(err?.message || String(err)); }
  });

  const freshness = async (refresh) => {
    try {
      const r = await (await apiFetch(
        refresh ? '/agents/registry-freshness/refresh'
                : '/agents/registry-freshness',
        refresh ? { method: 'POST' } : undefined)).json();
      const lines = [`${r.skills_loaded} skills loaded · checked ${new Date(r.checked_at).toLocaleTimeString()} (${r.scope})`];
      (r.packs || []).forEach((pk) => lines.push(
        `${pk.name}: v${pk.version}${pk.pinned_version ? ` (pinned ${pk.pinned_version})` : ' (unpinned)'}`
        + `${pk.enabled ? ' · on' : ' · off'} · ${pk.skill_count} skills`
        + (pk.update_available ? ' · update available' : '')));
      if (r.bound_missing_skills?.length) {
        lines.push(`linked but missing: ${r.bound_missing_skills.join(', ')}`);
      }
      lines.push(r.fresh ? 'Everything is fresh.' : 'See updates/missing above — applying them is your choice in Skills.');
      show(lines.join('\n'));
    } catch (err) { show(err?.message || String(err)); }
  };
  panel.querySelector('[data-depth-fresh]')?.addEventListener('click',
    () => freshness(false));
  panel.querySelector('[data-depth-refresh]')?.addEventListener('click',
    () => freshness(true));

  panel.querySelector('[data-model-skills-form]')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = ev.target;
    try {
      const data = await (await apiFetch('/agents/model-skills', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model_id: form.model_id.value.trim(),
          skill_names: form.skill_names.value.split(',')
            .map((x) => x.trim()).filter(Boolean),
        }),
      })).json();
      show(`Model ${data.model_id} now uses: ${data.skill_names.join(', ') || '(none)'}. `
        + 'Agent runs on this model get these skills too.');
    } catch (err) { show(err?.message || String(err)); }
  });

  panel.querySelector('[data-dry-route-form]')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const task = ev.target.task.value.trim();
    if (!task) return;
    try {
      const data = await (await apiFetch('/agents/route/dry-run', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task }),
      })).json();
      const w = data.would_run;
      show(w ? `Would run: ${w.agent_name} on ${w.model_id || 'default model'} `
        + `(${POLICY_LABELS[w.approval_policy] || w.approval_policy}, up to ${w.max_steps} steps)\n`
        + `tools: ${w.tools.map(toolLabel).join(', ') || 'none'}\n`
        + `skills: ${w.skills_applied.join(', ') || 'none'}`
        + (w.skills_missing.length ? ` · missing: ${w.skills_missing.join(', ')}` : '')
        + `\nknowledge sources: ${w.knowledge_sources} · diary entries: ${w.diary_entries_used}`
        + '\nPreview only — nothing was run.'
        : 'No agent matches yet — add tags or skills to your agents.');
    } catch (err) { show(err?.message || String(err)); }
  });

  // P42-AUTO-AGENT: one key per review intent (exact diff/spec/
  // standards), kept while the outcome is unknown.
  let twoAxisIntent = null;
  panel.querySelector('[data-two-axis-form]')?.addEventListener('submit', async (ev) => {
    ev.preventDefault();
    const form = ev.target;
    show('Reviewing on both axes…');
    const scope = JSON.stringify(
      [form.diff.value, form.spec.value, form.standards.value]);
    if (!twoAxisIntent || twoAxisIntent.scope !== scope) {
      twoAxisIntent = { scope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    try {
      const data = await (await apiFetch('/agents/code-review/two-axis', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ diff: form.diff.value, spec: form.spec.value,
                               standards: form.standards.value,
                               idempotency_key: twoAxisIntent.key }),
      })).json();
      twoAxisIntent = null;
      show((data.deduplicated
        ? 'That review already ran, so it was not run again.\n\n' : '')
        + `Standards verdict: ${data.standards.verdict || 'not stated'}\n`
        + `${data.standards.findings}\n\n`
        + `Spec verdict: ${data.spec.verdict || 'not stated'}\n`
        + `${data.spec.findings}\n\n${data.note}`);
    } catch (err) {
      if (err?.status && err.status !== 409) twoAxisIntent = null;
      show(err?.message || String(err));
    }
  });
}

export async function renderAgentHub(bodyEl) {
  bodyEl.innerHTML = `
    <div class="agent-hub">
      <div class="hub-header">
        <button class="btn-primary btn-sm" id="hubNew"><i class="fa-solid fa-plus" aria-hidden="true"></i> New agent</button>
        <button class="btn-secondary btn-sm" id="hubBuild4"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Build in 4 steps</button>
      </div>
      <p class="settings-hint" id="hubSetupPresetNote" hidden></p>
      <div class="sp-custom-section" id="hubRuntime">
        <p class="settings-hint" id="hubRunShapeNote">Run shape: Single agent. Open Advanced below to change how a run is shaped.</p>
        <details class="advanced-section">
          <summary>Advanced: run shape</summary>
        <h3 class="sp-section-title"><i class="fa-solid fa-diagram-project" aria-hidden="true"></i> Run mode &amp; task plan</h3>
        <p class="settings-hint">Previewing a plan runs no agent — it only shows the order.</p>
        <label class="settings-hint">Run mode
          <select id="hubRunMode" class="provider-key-input">
            <option value="single">Single agent</option>
            <option value="subagent-per-task">One helper per task (fresh context per task, review per task)</option>
            <option value="hive">Team inbox (shared inbox first, urgent items raised)</option>
            <option value="flow">Step by step (each task waits for the ones before it)</option>
          </select>
        </label>
        <label class="settings-hint">Tasks (one per line, use "A &gt; B" to mean B waits for A)
          <textarea id="hubFlowTasks" class="provider-key-input" rows="3" placeholder="Research&#10;Draft > Research&#10;Review > Draft"></textarea>
        </label>
        <button class="btn-secondary btn-sm" id="hubFlowPreview"><i class="fa-solid fa-list-check" aria-hidden="true"></i> Preview plan</button>
        <div id="hubFlowResult"><p class="settings-hint">No plan previewed yet. Enter tasks and preview to see the run order.</p></div>
        </details>
      </div>
      <div id="hubFormWrap"></div>
      <div id="hubBuilderWrap"></div>
      <!-- P4-A4 (F-P2-25): your agents first, the catalogue second. -->
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">My agents</h3></div>
        <div class="hub-grid" id="hubMine">${skeletonCards(rememberedCount('my-agents', 0), 'Loading agents…')}</div>
        <details><summary>Which agent fits a task? · Import an agent</summary>
          <form class="lib-form" data-route-form>
            <label>Task <input type="text" name="route_task" maxlength="2000"
              placeholder="e.g. review my API design"></label>
            <button class="btn-secondary btn-sm" type="submit">Suggest an agent</button>
            <span class="settings-hint" role="status" data-route-result></span>
          </form>
          <form class="lib-form" data-import-form>
            <label>Agent bundle (JSON from Export)
              <textarea name="bundle" rows="4" spellcheck="false" autocapitalize="off" placeholder='{"format":"sangam-agent-bundle",…}'></textarea></label>
            <button class="btn-secondary btn-sm" type="submit" data-import-preview>Preview import</button>
            <button class="btn-primary btn-sm" type="button" data-import-go hidden aria-label="Import this agent">Import</button>
            <span class="settings-hint" role="status" data-import-result></span>
          </form>
          <p class="settings-hint">Import never installs skill code and never turns on MCP —
          skills stay references you enable separately.</p>
        </details>
      </div>
      <div class="sg-panel" id="hubDelegate">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Delegate a task</h3></div>
        <p class="settings-hint">Hand a task to one of your agents and walk away. It runs in the
        background with the agent's usual tools, budgets and approval rules — you can close this
        tab. The result lands in Runs and you get a notification when it finishes.</p>
        <form class="lib-form" data-delegate-form>
          <label>Agent <select name="agent" data-delegate-agent required disabled aria-busy="true">
            <option value="">Loading your agents…</option></select></label>
          <label>Task <textarea name="task" rows="3" required maxlength="20000"
            placeholder="e.g. Research the three best local backup tools and summarise the trade-offs"></textarea></label>
          <details><summary>Why it matters + checklist (optional)</summary>
          <label>Why this matters <input type="text" name="goal" maxlength="1000"
            placeholder="e.g. Choosing a backup tool before the disk swap"></label>
          <label>Checklist (one per line) <textarea name="checklist" rows="3"
            placeholder="Compare prices&#10;Check restore steps"></textarea></label>
          </details>
          <button class="btn-secondary btn-sm" type="submit">Delegate</button>
          <span class="settings-hint" role="status" data-delegate-status></span>
        </form>
        <div data-delegate-runs><p class="settings-hint">Loading delegated tasks…</p></div>
      </div>
      <div class="sg-panel" id="hubDepth">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Skills &amp; routing</h3></div>
        <details><summary>Skill map, freshness, model skills, routing preview, two-sided review</summary>
        <p class="settings-hint">See how skills, packs, agents and models connect;
        check the local skill registry is fresh; bind skills to a model;
        preview who would run a task; or review a change on two axes
        (Standards vs Spec, judged separately).</p>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" type="button" data-depth-graph>Skill graph</button>
          <button class="btn-secondary btn-sm" type="button" data-depth-fresh>Check freshness</button>
          <button class="btn-secondary btn-sm" type="button" data-depth-refresh>Reload registry &amp; check</button>
        </div>
        <form class="lib-form" data-model-skills-form>
          <label>Model id <input type="text" name="model_id" required maxlength="128"
            placeholder="e.g. gpt-4o"></label>
          <label>Skills for this model (comma separated)
            <input type="text" name="skill_names" maxlength="500"
              placeholder="debugging, api-design"></label>
          <button class="btn-secondary btn-sm" type="submit">Attach skills to model</button>
        </form>
        <form class="lib-form" data-dry-route-form>
          <label>Preview a task (runs nothing)
            <input type="text" name="task" required maxlength="2000"
              placeholder="e.g. review my API design"></label>
          <button class="btn-secondary btn-sm" type="submit">Preview which agent would run it</button>
        </form>
        <form class="lib-form" data-two-axis-form>
          <label>Change to review (diff or code)
            <textarea name="diff" rows="4" required maxlength="60000"></textarea></label>
          <label>Specification (what it should do)
            <textarea name="spec" rows="2" required maxlength="8000"></textarea></label>
          <label>Codebase standards (optional)
            <textarea name="standards" rows="2" maxlength="8000"></textarea></label>
          <button class="btn-secondary btn-sm" type="submit">Two-axis review</button>
        </form>
        <pre class="settings-hint" role="status" data-depth-result style="white-space:pre-wrap"></pre>
        </details>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Built-in agents</h3></div>
        <div class="hub-grid" id="hubBuiltins"></div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Agent templates</h3></div>
        <p class="settings-hint">Starter personas. Use one to create an agent you can edit and run.</p>
      <div class="lib-prompt-controls">
        <label>Division
          <select id="hubTemplateDivision" class="provider-key-input" aria-label="Template division">
            <option value="">All divisions</option>
            <option value="engineering">Engineering</option>
            <option value="testing">Testing</option>
            <option value="security">Security</option>
            <option value="research">Research</option>
            <option value="specialist">Specialists (health, finance, legal, GIS…)</option>
          </select>
        </label>
      </div>
        <div class="hub-grid" id="hubTemplates"><p class="settings-hint" role="status">Loading templates…</p></div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Repository workers</h3></div>
        <p class="settings-hint">Output always waits for your click — nothing is pushed or merged by the agent.</p>
        <div class="hub-grid" id="hubRepoTemplates"><p class="settings-hint" role="status">Loading repository workers…</p></div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title">Monday routines</h3></div>
        <p class="settings-hint">Creates a switched-off automation for Mondays at 9:00 world time (UTC). Switch it on in Work › Automations, where you can change the time and timezone.</p>
        <div class="hub-grid" id="hubRoutineTemplates"><p class="settings-hint" role="status">Loading routines…</p></div>
      </div>
      <div id="hubGroupChat"></div>
      <div id="hubRunWrap"></div>
    </div>`;

  wireDelegatePanel(bodyEl);
  wireRouteImport(bodyEl);
  wireDepthPanel(bodyEl);
  // Built-ins
  const bi = bodyEl.querySelector('#hubBuiltins');
  bi.innerHTML = BUILTINS.map((b) => `
    <div class="hub-card">
      <div class="hub-card-head"><i class="fa-solid ${b.icon}" aria-hidden="true"></i><strong>${escapeHtml(b.name)}</strong></div>
      <p>${escapeHtml(b.desc)}</p>
      <div class="hub-tools">${b.tools.map((t) => `<code>${escapeHtml(toolLabel(t))}</code>`).join(' ') || '<span class="settings-hint">no tools</span>'}</div>
      <button class="btn-secondary btn-sm" data-builtin="${b.id}" data-builtin-action aria-label="Run ${escapeHtml(b.name)}"><i class="fa-solid fa-play" aria-hidden="true"></i> Run</button>
    </div>`).join('');
  syncRovingTabStops(bi, '[data-builtin-action]');
  bi.querySelectorAll('[data-builtin]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const b = BUILTINS.find((x) => x.id === btn.dataset.builtin);
      openRunPanel(bodyEl, { name: b.name, builtin: b });
    });
  });

  // P7-17: conversational group chat section.
  import('../polish/polish.js').then((m) => {
    const host = bodyEl.querySelector('#hubGroupChat');
    if (host && bodyEl.isConnected) return m.renderGroupChatSection(host);
  }).catch(() => {
    const host = bodyEl.querySelector('#hubGroupChat');
    if (host?.isConnected) host.innerHTML = '<p class="settings-hint" role="alert">Group chat could not load. Reload Sangam to try again.</p>';
  });
  bodyEl.querySelector('#hubNew')?.addEventListener('click', () => openForm(bodyEl, null));
  bodyEl.querySelector('#hubBuild4')?.addEventListener('click', () => openBuilder4(bodyEl));
  // P3-45: the applied setup preset name is shown where agent defaults
  // are displayed. Best-effort: a missing backend leaves the note hidden.
  import('../setup-presets/setup_presets.js').then((m) => m.fetchAppliedSetupPreset())
    .then((applied) => {
      if (!applied || !bodyEl.isConnected) return;
      const note = bodyEl.querySelector('#hubSetupPresetNote');
      if (!note) return;
      note.hidden = false;
      note.textContent = `Setup preset: ${applied.label} — agent defaults from the ${applied.label} preset are active. Change it in Settings → Setup presets.`;
    }).catch(() => {});
  const runtime = bodyEl.querySelector('#hubRuntime');
  const tasksInput = bodyEl.querySelector('#hubFlowTasks');
  const result = bodyEl.querySelector('#hubFlowResult');
  let previewRequest = 0;
  const invalidatePreview = () => {
    previewRequest += 1;
    result.textContent = 'Preview the plan to see the current run order.';
  };
  tasksInput.addEventListener('input', () => {
    setWorkspaceDraftStatus(runtime, Boolean(tasksInput.value.trim()));
    invalidatePreview();
  });
  // Keep the visible "Run shape" note in sync with the Advanced selection.
  bodyEl.querySelector('#hubRunMode')?.addEventListener('change', (e) => {
    const note = bodyEl.querySelector('#hubRunShapeNote');
    const label = e.target.selectedOptions?.[0]?.textContent || 'Single agent';
    if (note) note.textContent = `Run shape: ${label}. Open Advanced below to change how a run is shaped.`;
    invalidatePreview();
  });
  bodyEl.querySelector('#hubFlowPreview')?.addEventListener('click', async () => {
    const request = ++previewRequest;
    const mode = bodyEl.querySelector('#hubRunMode')?.value || 'single';
    const lines = tasksInput.value.split('\n').map((l) => l.trim()).filter(Boolean);
    if (!lines.length) {
      result.innerHTML = '<p class="settings-hint">Enter at least one task to preview a plan.</p>';
      return;
    }
    // "B > A" means B waits for A; plain lines have no dependencies.
    const tasks = [];
    const byTitle = new Map();
    lines.forEach((line, i) => {
      const parts = line.split('>').map((s) => s.trim()).filter(Boolean);
      const title = parts[0];
      const id = `t${i + 1}`;
      byTitle.set(title, id);
      tasks.push({ id, title, depends_on: [] });
    });
    lines.forEach((line, i) => {
      const parts = line.split('>').map((s) => s.trim()).filter(Boolean);
      parts.slice(1).forEach((dep) => {
        if (byTitle.has(dep)) tasks[i].depends_on.push(byTitle.get(dep));
      });
    });
    try {
      const data = await (await apiFetch('/agent/runtime/flow', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ tasks }),
      })).json();
      if (request !== previewRequest || !result.isConnected) return;
      const order = (data.execution_order || []).map((id) => {
        const t = tasks.find((x) => x.id === id);
        return t ? t.title : id;
      });
      result.innerHTML = `<p class="settings-hint">Mode: <strong>${escapeHtml({ single: 'Single agent', 'subagent-per-task': 'One helper per task', hive: 'Team inbox', flow: 'Step-by-step' }[mode] || mode)}</strong> — run order:</p>
        <ol>${order.map((t) => `<li>${escapeHtml(t)}</li>`).join('')}</ol>
        <p class="settings-hint">Can start now: ${(data.frontier || []).map((id) => {
          const t = tasks.find((x) => x.id === id);
          return escapeHtml(t ? t.title : id);
        }).join(', ') || 'none'}</p>`;
    } catch (err) {
      if (request !== previewRequest || !result.isConnected) return;
      result.innerHTML = `<p class="team-error">Could not preview plan: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });
  await loadMine(bodyEl);
  await loadTemplates(bodyEl);
  await loadRepoTemplates(bodyEl);
  await loadRoutineTemplates(bodyEl);
  bodyEl.querySelector('#hubTemplateDivision')?.addEventListener('change', () => loadTemplates(bodyEl));
}

/** P3-13: curated agent templates — browse by division, instantiate to
 *  create a ready-made custom agent. */
async function loadTemplates(bodyEl) {
  const wrap = bodyEl.querySelector('#hubTemplates');
  if (!wrap) return;
  const division = bodyEl.querySelector('#hubTemplateDivision')?.value || '';
  try {
    const url = division ? `/agent-templates?division=${encodeURIComponent(division)}` : '/agent-templates';
    const templates = await (await apiFetch(url)).json();
    if (!templates.length) {
      wrap.innerHTML = '<p class="settings-hint">No templates in this division.</p>';
      return;
    }
    wrap.innerHTML = templates.map((t) => `
      <div class="hub-card" data-template-slug="${escapeHtml(t.slug)}">
        <div class="hub-card-head"><i class="fa-solid fa-id-card" aria-hidden="true"></i><strong>${escapeHtml(t.name)}</strong></div>
        <p>${escapeHtml(t.tagline || '')}</p>
        <div class="settings-hint" title="${escapeHtml(t.division)} · ${t.deliverables?.length || 0} deliverables · ${escapeHtml((t.suggested_tools || []).map(toolLabel).join(', ') || 'no tools')}">${escapeHtml(t.division)} · ${t.deliverables?.length || 0} deliverables · ${escapeHtml((t.suggested_tools || []).map(toolLabel).join(', ') || 'no tools')}</div>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-template-instantiate aria-label="Use template: ${escapeHtml(t.name)}"><i class="fa-solid fa-plus" aria-hidden="true"></i> Use template</button>
        </div>
      </div>`).join('');
    syncRovingTabStops(wrap, '[data-template-instantiate]');
    wrap.querySelectorAll('[data-template-instantiate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const card = btn.closest('[data-template-slug]');
        const slug = card?.dataset.templateSlug;
        if (!slug) return;
        btn.disabled = true;
        try {
          const data = await (await apiFetch(`/agent-templates/${encodeURIComponent(slug)}/instantiate`, { method: 'POST' })).json();
          showToast({ type: 'success', title: data.created ? `Agent "${data.agent.name}" created` : `Agent "${data.agent.name}" already exists` });
          if (bodyEl.isConnected) await loadMine(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not use this template', message: err?.message });
        } finally {
          btn.disabled = false;
        }
      });
    });
  } catch (e) {
    wrap.innerHTML = `<p class="settings-hint" role="alert">Could not load templates: ${escapeHtml(e?.message || e)}</p>`;
  }
}

/** P3-72: nine repo-agent templates; output waits for your click. */
async function loadRepoTemplates(bodyEl) {
  const wrap = bodyEl.querySelector('#hubRepoTemplates');
  if (!wrap) return;
  try {
    const templates = await (await apiFetch('/repo-agent-templates')).json();
    wrap.innerHTML = templates.map((t) => `
      <div class="hub-card" data-repo-slug="${escapeHtml(t.slug)}">
        <div class="hub-card-head"><i class="fa-solid fa-code-branch" aria-hidden="true"></i><strong>${escapeHtml(t.name)}</strong></div>
        <p>${escapeHtml(t.tagline || '')}</p>
        <div class="settings-hint">Output waits for your click · asks before every action</div>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-repo-instantiate aria-label="Use template: ${escapeHtml(t.name)}"><i class="fa-solid fa-plus" aria-hidden="true"></i> Use template</button>
        </div>
      </div>`).join('');
    syncRovingTabStops(wrap, '[data-repo-instantiate]');
    wrap.querySelectorAll('[data-repo-instantiate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const slug = btn.closest('[data-repo-slug]')?.dataset.repoSlug;
        if (!slug) return;
        btn.disabled = true;
        try {
          const data = await (await apiFetch(`/repo-agent-templates/${encodeURIComponent(slug)}/instantiate`, { method: 'POST' })).json();
          showToast({ type: 'success', title: data.created ? `Agent "${data.agent.name}" created` : `Agent "${data.agent.name}" already exists` });
          if (bodyEl.isConnected) await loadMine(bodyEl);
        } catch (err) {
          showToast({ type: 'error', title: 'Could not use this template', message: err?.message });
        } finally { btn.disabled = false; }
      });
    });
  } catch (e) {
    wrap.innerHTML = `<p class="settings-hint" role="alert">Could not load repository workers: ${escapeHtml(e?.message || e)}</p>`;
  }
}

/** P3-72: Monday routine templates (created disabled). */
async function loadRoutineTemplates(bodyEl) {
  const wrap = bodyEl.querySelector('#hubRoutineTemplates');
  if (!wrap) return;
  try {
    const templates = await (await apiFetch('/routine-templates')).json();
    wrap.innerHTML = templates.map((t) => `
      <div class="hub-card" data-routine-slug="${escapeHtml(t.slug)}">
        <div class="hub-card-head"><i class="fa-solid fa-calendar-week" aria-hidden="true"></i><strong>${escapeHtml(t.name)}</strong></div>
        <p>${escapeHtml(t.description || '')}</p>
        <div class="settings-hint">${escapeHtml(t.note || '')}</div>
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-routine-instantiate aria-label="Add routine: ${escapeHtml(t.name)} (starts disabled)"><i class="fa-solid fa-plus" aria-hidden="true"></i> Add routine</button>
          <span class="settings-hint">Starts switched off — you turn it on.</span>
        </div>
      </div>`).join('');
    syncRovingTabStops(wrap, '[data-routine-instantiate]');
    wrap.querySelectorAll('[data-routine-instantiate]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const slug = btn.closest('[data-routine-slug]')?.dataset.routineSlug;
        if (!slug) return;
        btn.disabled = true;
        try {
          const data = await (await apiFetch(`/routine-templates/${encodeURIComponent(slug)}/instantiate`, { method: 'POST' })).json();
          showToast({ type: 'success', title: data.created ? `Routine "${data.name}" added (disabled)` : `Routine "${data.name}" already exists`, message: 'Enable it in Work › Automations when you are ready.' });
        } catch (err) {
          showToast({ type: 'error', title: 'Could not add routine', message: err?.message });
        } finally { btn.disabled = false; }
      });
    });
  } catch (e) {
    wrap.innerHTML = `<p class="settings-hint" role="alert">Could not load routines: ${escapeHtml(e?.message || e)}</p>`;
  }
}

/** P3-72 (C7): make your own agent in 4 steps, over POST /agents.
 * Team import already exists in Teams (roster JSON, preview first). */
const builderGuards = new WeakMap();
async function openBuilder4(bodyEl) {
  const wrap = bodyEl.querySelector('#hubBuilderWrap');
  if (!wrap) return;
  // Reopening used to reset a half-built agent silently.
  const existing = builderGuards.get(wrap);
  if (existing && wrap.querySelector('[data-builder4]')
      && !await existing.confirmDiscard()) return;
  const state = { step: 1, name: '', job: '', instructions: '', tools: [], policy: 'default' };
  let creating = false;
  const stepNames = ['Name & job', 'Instructions', 'Tools & approvals', 'Review & create'];
  const collect = () => {
    state.name = wrap.querySelector('[data-b-name]')?.value ?? state.name;
    state.job = wrap.querySelector('[data-b-job]')?.value ?? state.job;
    state.instructions = wrap.querySelector('[data-b-instructions]')?.value ?? state.instructions;
    const checked = [...wrap.querySelectorAll('[data-b-tool]:checked')].map((i) => i.dataset.bTool);
    if (wrap.querySelector('[data-b-tool]')) state.tools = checked;
    state.policy = wrap.querySelector('[data-b-policy]')?.value ?? state.policy;
  };
  const builderDirty = () => {
    collect();
    return Boolean(state.name.trim() || state.job.trim()
      || state.instructions.trim() || state.tools.length
      || state.policy !== 'default');
  };
  async function confirmDiscardBuilder() {
    if (!builderDirty()) return true;
    const snapshot = JSON.stringify(state);
    const approved = await showConfirmDialog({
      title: 'Discard the agent you are building?',
      message: 'Your unsaved builder words will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (!approved) return false;
    collect();
    if (JSON.stringify(state) !== snapshot) {
      showToast({ type: 'info', title: 'Your newer words were kept',
        message: 'The builder changed while you were deciding, so nothing was discarded.' });
      return false;
    }
    return true;
  }
  builderGuards.set(wrap, { confirmDiscard: confirmDiscardBuilder });
  function closeBuilder() {
    disarmFormBack(wrap);
    builderGuards.delete(wrap);
    wrap.innerHTML = '';
    focusOpener(bodyEl, '#hubBuild4', wrap);
  }
  async function cancelBuilder(closer) {
    if (creating) { if (closer) pushOverlayHistory(closer); return; }
    if (await confirmDiscardBuilder()) closeBuilder();
    else if (closer && wrap.querySelector('[data-builder4]')) {
      pushOverlayHistory(closer);
    }
  }
  function render() {
    const steps = stepNames.map((n, i) =>
      `<span class="builder-step${state.step === i + 1 ? ' active' : ''}">${i + 1}. ${escapeHtml(n)}</span>`).join('');
    let body = '';
    if (state.step === 1) {
      body = `<label class="settings-hint">Name <input class="provider-key-input" data-b-name maxlength="100" value="${escapeHtml(state.name)}"></label>
        <label class="settings-hint">Job in one line <input class="provider-key-input" data-b-job maxlength="500" value="${escapeHtml(state.job)}"></label>`;
    } else if (state.step === 2) {
      body = `<label class="settings-hint">Instructions <textarea class="provider-key-input" data-b-instructions rows="5">${escapeHtml(state.instructions)}</textarea></label>`;
    } else if (state.step === 3) {
      body = `<div>${ALL_TOOLS.map((t) => `<label class="approval-option"><input type="checkbox" data-b-tool="${escapeHtml(t)}" ${state.tools.includes(t) ? 'checked' : ''}> ${escapeHtml(toolLabel(t))}</label>`).join('')}</div>
        <label class="settings-hint">When to ask you <select class="provider-key-input" data-b-policy>
          <option value="default" ${state.policy === 'default' ? 'selected' : ''}>${POLICY_LABELS.default}</option>
          <option value="always_ask" ${state.policy === 'always_ask' ? 'selected' : ''}>${POLICY_LABELS.always_ask}</option>
          <option value="automatic" ${state.policy === 'automatic' ? 'selected' : ''}>${POLICY_LABELS.automatic}</option>
        </select></label>`;
    } else {
      body = `<p><strong>${escapeHtml(state.name)}</strong> — ${escapeHtml(state.job)}</p>
        <p class="settings-hint">Tools: ${escapeHtml(state.tools.map(toolLabel).join(', ') || 'none')} · When to ask you: ${escapeHtml(POLICY_LABELS[state.policy] || state.policy)}</p>
        <p class="settings-hint">Importing a whole team instead? Teams can import a team list and preview it first.</p>`;
    }
    wrap.innerHTML = `<div class="sp-custom-section" data-builder4>
      <h3 class="sp-section-title">Build an agent in 4 steps</h3>
      <div class="builder-steps">${steps}</div>
      ${body}
      <div class="hub-actions">
        ${state.step > 1 ? '<button class="btn-secondary btn-sm" data-b-back>Back</button>' : ''}
        ${state.step < 4 ? '<button class="btn-primary btn-sm" data-b-next>Next</button>'
          : '<button class="btn-primary btn-sm" data-b-create>Create agent</button>'}
        <button class="btn-secondary btn-sm" data-b-cancel>Cancel</button>
      </div></div>`;
    wrap.querySelector('[data-b-back]')?.addEventListener('click', () => { collect(); state.step -= 1; render(); });
    wrap.querySelector('[data-b-cancel]')?.addEventListener('click', () => void cancelBuilder(null));
    wrap.querySelector('[data-b-next]')?.addEventListener('click', () => {
      collect();
      if (state.step === 1 && !state.name.trim()) {
        showToast({ type: 'error', title: 'Give the agent a name first.' });
        markInvalid(wrap.querySelector('[data-b-name]'));
        return;
      }
      state.step += 1; render();
    });
    wrap.querySelector('[data-b-create]')?.addEventListener('click', async (e) => {
      if (creating) return;
      creating = true;
      e.currentTarget.disabled = true;
      const payload = {
        name: state.name.trim(), description: state.job.trim(),
        system_prompt: state.instructions.trim() || state.job.trim(),
        tool_names: state.tools, approval_policy: state.policy,
      };
      const scope = `create:${JSON.stringify(payload)}`;
      try {
        const res = await apiFetch('/agents', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ ...payload,
            idempotency_key: agentIntentKey(scope) }),
        });
        if (!res.ok) {
          settleAgentIntent(scope);
          throw new Error(plainApiMessage(res.status, (await res.json().catch(() => ({}))).detail));
        }
        const data = await res.json().catch(() => ({}));
        settleAgentIntent(scope);
        showToast({ type: 'success',
          title: data.deduplicated
            ? `Agent "${state.name.trim()}" already exists — not created twice`
            : `Agent "${state.name.trim()}" created` });
        closeBuilder();
        if (bodyEl.isConnected) await loadMine(bodyEl);
      } catch (err) {
        settleAgentIntent(scope, err);
        showToast({ type: 'error', title: 'Could not create agent', message: err?.message || String(err) });
        e.currentTarget.disabled = false;
      } finally { creating = false; }
    });
  }
  armFormBack(wrap,
    () => Boolean(wrap.querySelector('[data-builder4]')?.offsetParent),
    (closer) => cancelBuilder(closer));
  render();
  wrap.querySelector('[data-b-name]')?.focus({ preventScroll: true });
}


async function loadMine(bodyEl) {
  const wrap = bodyEl.querySelector('#hubMine');
  try {
    const agents = await fetchAgents();
    rememberCount('my-agents', Array.isArray(agents) ? agents.length : 0);
    if (!agents.length) {
      // REF-9 (M-P29, principle 4): the empty state names the job and
      // carries the one action that fills it, in the empty state itself.
      wrap.innerHTML = '<div class="hub-empty"><p class="settings-hint">No agents of your own yet. Create one above to get started.</p>'
        + '<button class="btn-secondary btn-sm" type="button" data-create-agent>Create an agent</button></div>';
      wrap.querySelector('[data-create-agent]').addEventListener('click', () => openForm(bodyEl, null));
      return;
    }
    wrap.innerHTML = agents.map((a) => `
      <div class="hub-card" data-id="${escapeHtml(a.id)}">
        <div class="hub-card-head"><span class="hub-avatar" data-avatar-color="${escapeHtml(a.avatar_color || 'slate')}" aria-hidden="true">${escapeHtml(a.avatar_initials || a.name.slice(0, 2).toUpperCase())}</span><strong>${escapeHtml(a.name)}</strong>${a.share_visibility === 'link' ? ' <span class="settings-hint">shared by link</span>' : ''}</div>
        <p>${escapeHtml(a.description || 'No description.')}</p>
        <div class="hub-tools">${(a.tool_names || []).map((t) => `<code>${escapeHtml(toolLabel(t))}</code>`).join(' ') || '<span class="settings-hint">no tools</span>'}</div>
        <div class="settings-hint">${escapeHtml({ default: 'Asks before changes', read_only: 'Read-only', automatic: 'Automatic', always_ask: 'Always asks' }[a.approval_policy] || a.approval_policy || 'Asks before changes')}${a.cost_budget ? ` · ${Number(a.cost_budget).toFixed(2)} USD budget` : ''}${a.mcp_enabled ? ' · <span data-mcp-badge>Tool server on</span>' : ''} · Version ${a.config_version || 1}</div>
        ${(a.skill_names || []).length ? `<div class="settings-hint">Skills: ${(a.skill_names).map(escapeHtml).join(', ')}</div>` : ''}
        ${(a.tags || []).length ? `<div class="settings-hint">Tags: ${(a.tags).map(escapeHtml).join(', ')}</div>` : ''}
        <div class="settings-hint" data-agent-stats></div>
        ${(a.suggested_prompts || []).map((s) => `<button class="btn-secondary btn-sm" data-suggested="${escapeHtml(s)}">${escapeHtml(s)}</button>`).join(' ')}
        <div class="hub-actions">
          <button class="btn-secondary btn-sm" data-act="run" data-agent-action aria-label="Run ${escapeHtml(a.name)}"><i class="fa-solid fa-play" aria-hidden="true"></i> Run</button>
          <button class="btn-secondary btn-sm" data-act="edit" data-agent-action aria-label="Edit ${escapeHtml(a.name)}"><i class="fa-solid fa-pen" aria-hidden="true"></i> Edit</button>
          <button class="btn-secondary btn-sm" data-act="duplicate" data-agent-action aria-label="Duplicate ${escapeHtml(a.name)}">Duplicate</button>
          <button class="btn-secondary btn-sm" data-act="export" data-agent-action aria-label="Export ${escapeHtml(a.name)}">Export</button>
          <button class="btn-secondary btn-sm" data-act="history" data-agent-action aria-label="History ${escapeHtml(a.name)}">History</button>
          <button class="btn-secondary btn-sm" data-act="diary" data-agent-action aria-label="Diary ${escapeHtml(a.name)}">Diary</button>
          <button class="btn-secondary btn-sm" data-act="share" data-agent-action aria-label="Share ${escapeHtml(a.name)}">${a.share_visibility === 'link' ? 'Sharing on' : 'Share'}</button>
          <button class="btn-secondary btn-sm hub-danger" data-act="del" data-agent-action title="Delete agent" aria-label="Delete ${escapeHtml(a.name)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
        </div>
      </div>`).join('');
    syncRovingTabStops(wrap, '[data-agent-action]');
    wrap.querySelectorAll('.hub-card').forEach((card) => {
      const id = card.dataset.id;
      card.querySelector('[data-act="run"]')?.addEventListener('click', async () => {
        const agent = agents.find((x) => x.id === id);
        // SG-0045 (D-P0X-5): the run panel needs the agent's tools (to
        // know whether the run needs tool calling) and its saved model
        // (to show it, even when it is no longer listed).
        openRunPanel(bodyEl, {
          name: agent.name, agentId: id,
          tools: agent.tool_names || [], modelId: agent.model_id || null,
        });
      });
      card.querySelector('[data-act="edit"]')?.addEventListener('click', async () => {
        const request = Symbol();
        agentFormReads.set(bodyEl, request);
        try {
          const agent = await (await apiFetch(`/agents/${encodeURIComponent(id)}`)).json();
          if (agentFormReads.get(bodyEl) === request) openForm(bodyEl, agent);
        } catch (err) {
          if (bodyEl.isConnected && agentFormReads.get(bodyEl) === request) {
            showToast({ type: 'error', title: 'Could not load agent', message: err?.message });
          }
        }
      });
      const statsEl = card.querySelector('[data-agent-stats]');
      apiFetch(`/agents/${encodeURIComponent(id)}/stats`).then((r) => r.json())
        .then((s) => {
          if (!statsEl?.isConnected || !s.runs) return;
          statsEl.textContent = `${s.runs} runs`
            + (s.success_rate != null ? ` · ${Math.round(s.success_rate * 100)}% finished ok` : '')
            + (s.cost_usd ? ` · $${Number(s.cost_usd).toFixed(2)}` : '');
        }).catch(() => {});
      card.querySelectorAll('[data-suggested]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const agent = agents.find((x) => x.id === id);
          openRunPanel(bodyEl, { name: agent.name, agentId: id,
            tools: agent.tool_names || [], modelId: agent.model_id || null,
            task: btn.dataset.suggested });
        });
      });
      card.querySelector('[data-act="duplicate"]')?.addEventListener('click', async () => {
        const scope = `duplicate:${id}`;
        try {
          const data = await (await apiFetch(
            `/agents/${encodeURIComponent(id)}/duplicate`, {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({
                idempotency_key: agentIntentKey(scope) }),
            })).json();
          settleAgentIntent(scope);
          showToast({ type: 'success',
            title: data.deduplicated
              ? 'Already duplicated — not copied twice'
              : 'Agent duplicated' });
          await loadMine(bodyEl);
        } catch (e) {
          settleAgentIntent(scope, e);
          showToast({ type: 'error', title: 'Duplicate failed', message: e?.message });
        }
      });
      card.querySelector('[data-act="export"]')?.addEventListener('click', async () => {
        try {
          const bundle = await (await apiFetch(`/agents/${encodeURIComponent(id)}/export`)).json();
          await copyTextToClipboard(JSON.stringify(bundle, null, 2));
          showToast({ type: 'success', title: 'Bundle copied — paste it into Import anywhere' });
        } catch (e) { showToast({ type: 'error', title: 'Export failed', message: e?.message }); }
      });
      card.querySelector('[data-act="history"]')?.addEventListener('click', async () => {
        try {
          const data = await (await apiFetch(`/agents/${encodeURIComponent(id)}/versions`)).json();
          const older = (data.versions || []).filter((v) => !v.current);
          if (!older.length) {
            showToast({ type: 'info', title: 'No earlier versions yet' });
            return;
          }
          const pick = older[0];
          const ok = await showConfirmDialog({
            title: `Restore version ${pick.version}?`,
            message: `Current version is ${data.current_version}. Restoring saves as a new version; nothing is lost.`,
            confirmLabel: `Restore v${pick.version}`, danger: false,
          });
          if (!ok) return;
          await apiFetch(`/agents/${encodeURIComponent(id)}/versions/${pick.version}/restore`,
            { method: 'POST' });
          showToast({ type: 'success', title: `Restored version ${pick.version}` });
          await loadMine(bodyEl);
        } catch (e) { showToast({ type: 'error', title: 'History failed', message: e?.message }); }
      });
      card.querySelector('[data-act="diary"]')?.addEventListener('click', async () => {
        const agent = agents.find((x) => x.id === id);
        openDiary(bodyEl, agent);
      });
      card.querySelector('[data-act="share"]')?.addEventListener('click', async () => {
        const agent = agents.find((x) => x.id === id);
        const turningOn = agent.share_visibility !== 'link';
        const ok = await showConfirmDialog({
          title: turningOn ? `Share "${agent.name}" by link?` : `Stop sharing "${agent.name}"?`,
          message: turningOn
            ? 'Anyone with the link sees a read-only card (name, description, avatar, suggested tasks) for 30 days. Your instructions, tools and skills stay private. Turning sharing off kills the link at once.'
            : 'The link stops working immediately.',
          confirmLabel: turningOn ? 'Share by link' : 'Stop sharing',
          danger: !turningOn,
        });
        if (!ok) return;
        const scope = `share:${id}:${turningOn ? 'link' : 'private'}`;
        try {
          const data = await (await apiFetch(`/agents/${encodeURIComponent(id)}/share`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ visibility: turningOn ? 'link' : 'private',
              idempotency_key: agentIntentKey(scope) }),
          })).json();
          settleAgentIntent(scope);
          if (turningOn && data.share_path) {
            const link = `${window.location.origin}${data.share_path}`;
            try {
              await copyTextToClipboard(link);
              showToast({ type: 'success', title: 'Share link copied', message: 'It works for 30 days, or until you turn sharing off.' });
            } catch {
              showToast({ type: 'error', title: 'Sharing is on, but the link could not be copied',
                message: link });
            }
          } else if (turningOn && data.deduplicated) {
            showToast({ type: 'success',
              title: 'Already shared — the first link still works' });
          } else if (turningOn) {
            // FIX5-SEC: the link is shown once (only its hash is
            // stored), so an already-shared agent cannot re-show
            // it. Sharing is on and the first link still works.
            showToast({ type: 'success',
              title: 'Sharing is on — the first link still works',
              message: 'Links are shown once. Turn sharing off and on again for a new link.' });
          } else {
            showToast({ type: 'success', title: 'Sharing off — link revoked' });
          }
          await loadMine(bodyEl);
        } catch (e) {
          settleAgentIntent(scope, e);
          showToast({ type: 'error', title: 'Share failed', message: e?.message });
        }
      });
      card.querySelector('[data-act="del"]')?.addEventListener('click', async () => {
        const approvedDelete = await showConfirmDialog({
          title: `Delete agent "${card.querySelector('strong').textContent}"?`,
          // FIX23-E2E: delete is journaled now — say so.
          message: 'You can undo this from the undo list.',
          confirmLabel: 'Delete',
        });
        if (!approvedDelete) return;
        try {
          await apiFetch(`/agents/${id}`, { method: 'DELETE' });
          showToast({ type: 'success', title: 'Agent deleted' });
          await loadMine(bodyEl);
        } catch (e) {
          showToast({ type: 'error', title: 'Delete failed', message: e?.message });
        }
      });
    });
  } catch (e) {
    wrap.innerHTML = `<p class="settings-hint" role="alert">Could not load agents: ${escapeHtml(e?.message || e)}</p>`;
  }
}

const agentFormReads = new WeakMap();

/** P3-33: the agent's MCP endpoint — same origin as the API base, minus /api. */
function mcpEndpointUrl(agentId) {
  return `${getApiBaseUrl().replace(/\/api\/?$/, '')}/mcp/agents/${agentId}`;
}

/** P3-33: Claude Desktop-style client config for one agent (no real credential inside). */
function mcpClientConfig(agent) {
  const slug = (agent.name || 'sangam-agent').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '') || 'sangam-agent';
  return JSON.stringify({ mcpServers: { [`sangam-${slug}`]: {
    url: mcpEndpointUrl(agent.id),
    headers: { Authorization: 'Bearer <your Sangam API token>' },
  } } }, null, 2);
}

async function copyMcpText(text, label) {
  try {
    await copyTextToClipboard(text);
    showToast({ type: 'success', title: `${label} copied` });
  } catch {
    showToast({ type: 'error', title: `Could not copy ${label}` });
  }
}

async function openForm(bodyEl, agent) {
  agentFormReads.delete(bodyEl);
  const wrap = bodyEl.querySelector('#hubFormWrap');
  if (!wrap?.isConnected) return;
  const previous = wrap.firstElementChild;
  if (previous?.dataset.workspaceDraft === 'true') {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard unsaved agent changes?',
      message: 'Your unsaved agent changes will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (!approvedDiscard) return;
    setWorkspaceDraftStatus(previous, false);
  }
  disarmFormBack(wrap);
  const isEdit = !!agent;
  wrap.innerHTML = `
    <form class="hub-form" id="hubForm">
      <h4>${isEdit ? 'Edit agent' : 'New agent'}</h4>
      <label>Name<input type="text" name="name" required maxlength="100" value="${escapeHtml(agent?.name || '')}" class="provider-key-input"></label>
      <label>Description<input type="text" name="description" maxlength="500" value="${escapeHtml(agent?.description || '')}" class="provider-key-input"></label>
      <details class="hub-character">
        <summary>Character builder (optional)</summary>
        <p class="settings-hint">Describe the character in parts, then turn them into the instructions below and review them before saving. The instructions are what get stored.</p>
        <label>Identity<input type="text" data-character="identity" maxlength="300" placeholder="a retired lighthouse keeper who now debugs servers" class="provider-key-input"></label>
        <label>Personality<input type="text" data-character="personality" maxlength="300" placeholder="dry humour, patient, blunt about bad ideas" class="provider-key-input"></label>
        <label>Speaking style<input type="text" data-character="style" maxlength="300" placeholder="short sentences, nautical metaphors, no exclamation marks" class="provider-key-input"></label>
        <label>Greeting<input type="text" data-character="greeting" maxlength="300" placeholder="Mind the rocks. What broke?" class="provider-key-input"></label>
        <label>Example exchange<textarea data-character="example" rows="3" maxlength="1000" placeholder="User: The deploy failed again.&#10;Assistant: Then we check the lamp first — logs before theories." class="provider-key-input"></textarea></label>
        <button type="button" class="btn-secondary btn-sm" data-character-compose>Write instructions from character</button>
        <span role="status" data-character-result></span>
      </details>
      <label>Instructions for this agent<textarea name="system_prompt" rows="4" class="provider-key-input" placeholder="You are a helpful assistant…">${escapeHtml(agent?.system_prompt || '')}</textarea></label>
      <label>Model<select name="model_id" class="provider-key-input">
        <option value="">Default model</option>
        ${agent?.model_id ? `<option value="${escapeHtml(agent.model_id)}" selected>${escapeHtml(agent.model_id)}</option>` : ''}
      </select></label>
      <fieldset class="hub-tools-field"><legend>Tools</legend>
        ${ALL_TOOLS.map((t) => `
          <label class="popover-check"><input type="checkbox" name="tool" value="${t}"${(agent?.tool_names || []).includes(t) ? ' checked' : ''}> <span>${escapeHtml(toolLabel(t))}</span></label>`).join('')}
      </fieldset>
      <fieldset class="hub-tools-field"><legend>Skills</legend>
        <div data-skill-list><span class="settings-hint">Loading skills…</span></div>
      </fieldset>
      <label>Tags (comma separated)<input type="text" name="tags" maxlength="300"
        value="${escapeHtml((agent?.tags || []).join(', '))}" class="provider-key-input"
        placeholder="research, writing"></label>
      <label>Suggested tasks (one per line)<textarea name="suggested_prompts" rows="2"
        class="provider-key-input" placeholder="Review my latest draft">${escapeHtml((agent?.suggested_prompts || []).join('\n'))}</textarea></label>
      <label>Max steps<input type="number" name="max_steps" min="1" max="25" value="${agent?.max_steps || 8}" class="provider-key-input"></label>
      <label>When to ask you<select name="approval_policy" class="provider-key-input">
        <option value="default"${agent?.approval_policy === 'default' || !agent ? ' selected' : ''}>Default (ask before file writes / commands)</option>
        <option value="read_only"${agent?.approval_policy === 'read_only' ? ' selected' : ''}>Read-only (no writes, commands or calendar/email changes)</option>
        <option value="automatic"${agent?.approval_policy === 'automatic' ? ' selected' : ''}>Automatic (still asks before writes / commands)</option>
        <option value="always_ask"${agent?.approval_policy === 'always_ask' ? ' selected' : ''}>Always ask (approve every action)</option>
      </select></label>
      <label>Cost budget (USD, 0 = no limit)<input type="number" name="cost_budget" min="0" max="100" step="0.01" value="${agent?.cost_budget || 0}" class="provider-key-input"></label>
      <fieldset class="hub-tools-field"><legend>Look &amp; voice</legend>
        <label>Avatar initials<input type="text" name="avatar_initials" maxlength="2"
          value="${escapeHtml(agent?.avatar_initials || '')}" class="provider-key-input"
          placeholder="Auto from name"></label>
        <label>Avatar colour<select name="avatar_color" class="provider-key-input">
          ${['slate', 'teal', 'amber', 'rose', 'indigo', 'green', 'stone'].map((c) =>
            `<option value="${c}"${(agent?.avatar_color || 'slate') === c ? ' selected' : ''}>${c}</option>`).join('')}
        </select></label>
        <label>Background<select name="background" class="provider-key-input">
          ${['plain', 'soft', 'grid', 'dots', 'lines'].map((b) =>
            `<option value="${b}"${(agent?.background || 'plain') === b ? ' selected' : ''}>${b}</option>`).join('')}
        </select></label>
        <label>Voice (optional)<input type="text" name="voice_id" maxlength="64"
          value="${escapeHtml(agent?.voice_id || '')}" class="provider-key-input"
          placeholder="Voice name for read-aloud, e.g. en-US-AriaNeural"></label>
      </fieldset>
      <fieldset class="hub-tools-field"><legend>MCP server</legend>
        <label class="popover-check"><input type="checkbox" name="mcp_enabled" data-mcp-toggle${agent?.mcp_enabled ? ' checked' : ''}> <span>Expose this agent as an MCP server</span></label>
        <p class="settings-hint">When on, MCP clients (e.g. Claude Desktop) can list and call this agent's tools at the endpoint below, with your Sangam sign-in. When off, the endpoint answers 404 and never runs the agent.</p>
        <div data-mcp-details hidden>
          ${isEdit ? `
          <label>Connection address (endpoint)<input type="text" readonly value="${escapeHtml(mcpEndpointUrl(agent.id))}" data-mcp-endpoint class="provider-key-input"></label>
          <button type="button" class="btn-secondary btn-sm" data-mcp-copy-endpoint>Copy connection address (endpoint URL)</button>
          <label>Client config (Claude Desktop)<textarea readonly rows="8" spellcheck="false" data-mcp-config class="provider-key-input">${escapeHtml(mcpClientConfig(agent))}</textarea></label>
          <button type="button" class="btn-secondary btn-sm" data-mcp-copy-config>Copy client config</button>
          <p class="settings-hint">Replace <code>&lt;your Sangam API token&gt;</code> with a token from your account. This copy never contains your real secret.</p>`
          : '<p class="settings-hint">Save the agent first — the endpoint URL and client config appear here once it exists.</p>'}
        </div>
      </fieldset>
      <div class="hub-form-actions">
        <button type="submit" class="btn-primary btn-sm">${isEdit ? 'Save' : 'Create'}</button>
        <button type="button" class="btn-secondary btn-sm" id="hubFormCancel">Cancel</button>
      </div>
    </form>
    <div id="hubKnowledge"></div>`;
  // Fill the model list after the form is visible — discovery can be slow or
  // blocked, and the form must never wait on it to appear.
  const form = wrap.querySelector('#hubForm');
  // P3-69 (D-P3-69-4): character builder — compose the structured
  // fields into the system prompt for review; nothing is saved until
  // the form itself is submitted, and empty fields are omitted, never
  // filled with invented character traits.
  form.querySelector('[data-character-compose]')?.addEventListener('click', () => {
    const field = (key) => form.querySelector(`[data-character="${key}"]`)?.value.trim() || '';
    const name = form.elements.name?.value.trim() || 'this agent';
    const lines = [];
    if (field('identity')) lines.push(`You are ${name}, ${field('identity')}.`);
    if (field('personality')) lines.push(`Personality: ${field('personality')}.`);
    if (field('style')) lines.push(`Speaking style: ${field('style')}.`);
    if (field('greeting')) lines.push(`Open conversations in character, in the spirit of: "${field('greeting')}"`);
    if (field('example')) lines.push(`Example exchange:\n${field('example')}`);
    const resultEl = form.querySelector('[data-character-result]');
    if (!lines.length) {
      if (resultEl) resultEl.textContent = 'Fill in at least one character field first.';
      return;
    }
    lines.push('Stay in character while remaining genuinely helpful; if character and correctness conflict, correctness wins.');
    const promptEl = form.elements.system_prompt;
    promptEl.value = lines.join('\n');
    promptEl.dispatchEvent(new Event('input', { bubbles: true }));
    if (resultEl) resultEl.textContent = 'Composed below — review it before saving.';
    promptEl.focus();
  });
  // P3-33: the MCP details block follows the toggle (edit mode only has
  // an endpoint to show; a new agent gets one after its first save).
  const mcpToggle = form.querySelector('[data-mcp-toggle]');
  const mcpDetails = form.querySelector('[data-mcp-details]');
  const syncMcpDetails = () => { if (mcpDetails) mcpDetails.hidden = !mcpToggle?.checked; };
  mcpToggle?.addEventListener('change', syncMcpDetails);
  syncMcpDetails();
  form.querySelector('[data-mcp-copy-endpoint]')?.addEventListener('click', () => {
    copyMcpText(form.querySelector('[data-mcp-endpoint]')?.value || '', 'Endpoint URL');
  });
  form.querySelector('[data-mcp-copy-config]')?.addEventListener('click', () => {
    copyMcpText(form.querySelector('[data-mcp-config]')?.value || '', 'Client config');
  });
  // SG-0720: knowledge sources live outside the form so their controls
  // never pollute the form's draft fingerprint or submit payload.
  loadAgentKnowledge(wrap.querySelector('#hubKnowledge'), isEdit ? agent.id : null);
  // P8-AGENT-1: bound-skill checkboxes from the live registry. Bound
  // skills that are no longer loaded stay visible and checked so a
  // save never silently drops the binding.
  apiFetch('/skills').then((r) => r.json()).then((skills) => {
    const host = form.querySelector('[data-skill-list]');
    if (!host?.isConnected) return;
    const bound = agent?.skill_names || [];
    const known = new Set((skills || []).map((s) => s.id));
    const rows = (skills || []).map((s) => ({ id: s.id, label: s.name || s.id }));
    bound.filter((id) => !known.has(id))
      .forEach((id) => rows.push({ id, label: `${id} (not available)` }));
    host.innerHTML = rows.length ? rows.map((s) => `
      <label class="popover-check"><input type="checkbox" name="skill" value="${escapeHtml(s.id)}"${bound.includes(s.id) ? ' checked' : ''}> <span>${escapeHtml(s.label)}</span></label>`).join('')
      : '<span class="settings-hint">No skills loaded yet.</span>';
  }).catch(() => {
    const host = form.querySelector('[data-skill-list]');
    if (host) host.innerHTML = '<span class="settings-hint">Could not load skills.</span>';
  });
  const cancel = form.querySelector('#hubFormCancel');
  const fingerprint = () => JSON.stringify([...new FormData(form)]);
  const baseline = fingerprint();
  let saving = false;
  const syncDraft = () => { if (!saving) setWorkspaceDraftStatus(form, fingerprint() !== baseline); };
  form.addEventListener('input', syncDraft);
  form.addEventListener('change', syncDraft);
  const modelSelect = form.elements.model_id;
  getModels().then((models) => {
    if (!modelSelect?.isConnected || !models.length) return;
    const current = modelSelect.value;
    modelSelect.replaceChildren(new Option('Default model', ''), ...models.map((model) => new Option(model.name || model.id, model.id)));
    if (current && !models.some((model) => model.id === current)) modelSelect.add(new Option(current, current));
    modelSelect.value = current;
  }).catch(() => { /* keep Default model only */ });

  const removeForm = () => {
    if (!form.isConnected) return;
    disarmFormBack(wrap);
    setWorkspaceDraftStatus(form, false);
    form.remove();
    focusOpener(bodyEl, '#hubNew', wrap);
  };
  async function confirmDiscardAgentForm() {
    if (form.dataset.workspaceDraft !== 'true') return true;
    const snapshot = fingerprint();
    const approved = await showConfirmDialog({
      title: 'Discard unsaved agent changes?',
      message: 'Your unsaved agent changes will be permanently removed.',
      confirmLabel: 'Discard changes',
    });
    if (!approved) return false;
    if (form.isConnected && fingerprint() !== snapshot) {
      showToast({ type: 'info', title: 'Your newer words were kept',
        message: 'The form changed while you were deciding, so nothing was discarded.' });
      return false;
    }
    return true;
  }
  async function cancelAgentForm(closer) {
    if (saving) { if (closer) pushOverlayHistory(closer); return; }
    if (await confirmDiscardAgentForm()) removeForm();
    else if (closer && form.isConnected) pushOverlayHistory(closer);
  }
  cancel.addEventListener('click', () => void cancelAgentForm(null));
  armFormBack(wrap, () => Boolean(form.offsetParent),
    (closer) => cancelAgentForm(closer));
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (saving) return;
    const fd = new FormData(form);
    const payload = {
      name: fd.get('name'),
      description: fd.get('description') || null,
      system_prompt: fd.get('system_prompt') || null,
      model_id: fd.get('model_id') || null,
      tool_names: fd.getAll('tool'),
      max_steps: parseInt(fd.get('max_steps'), 10) || 8,
      approval_policy: fd.get('approval_policy') || 'default',
      cost_budget: parseFloat(fd.get('cost_budget')) || 0,
      mcp_enabled: fd.get('mcp_enabled') === 'on',
      skill_names: fd.getAll('skill'),
      avatar_initials: fd.get('avatar_initials') || null,
      avatar_color: fd.get('avatar_color') || null,
      background: fd.get('background') || null,
      voice_id: fd.get('voice_id') || null,
      tags: (fd.get('tags') || '').split(',').map((s) => s.trim()).filter(Boolean),
      suggested_prompts: (fd.get('suggested_prompts') || '')
        .split('\n').map((s) => s.trim()).filter(Boolean),
    };
    saving = true;
    form.setAttribute('aria-busy', 'true');
    const controls = [...form.elements].filter((control) => !control.disabled && control !== cancel);
    controls.forEach((control) => { control.disabled = true; });
    try {
      if (isEdit) {
        await apiFetch(`/agents/${encodeURIComponent(agent.id)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        showToast({ type: 'success', title: 'Agent updated' });
      } else {
        const scope = `create:${JSON.stringify(payload)}`;
        try {
          const data = await (await apiFetch('/agents', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ...payload,
              idempotency_key: agentIntentKey(scope) }),
          })).json();
          settleAgentIntent(scope);
          showToast({ type: 'success',
            title: data.deduplicated
              ? 'Agent already exists — not created twice'
              : 'Agent created' });
        } catch (err) {
          settleAgentIntent(scope, err);
          throw err;
        }
      }
      removeForm();
      if (bodyEl.isConnected) await loadMine(bodyEl);
    } catch (err) {
      showToast({ type: 'error', title: 'Save failed', message: err?.message });
    } finally {
      saving = false;
      form.removeAttribute('aria-busy');
      controls.forEach((control) => { control.disabled = false; });
    }
  });
  wrap.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
  // FIX48-C: opening scrolled the form into view but left focus on
  // the New agent/Edit trigger, which scrolls off-screen (measured
  // focusY -191 at 320) — keyboard/SR users were left behind while
  // every other create form focuses its first field.
  form.querySelector('input[name="name"]')?.focus({ preventScroll: true });
}

const activeRunPanels = new WeakMap();

// --- Per-assistant knowledge sources (SG-0720) ---
//
// Attach the agent's own files, projects, or notebooks; the run
// prepends their excerpts to the system prompt. Only the caller's own
// sources can be attached (the server enforces it).

async function loadAgentKnowledge(container, agentId) {
  if (!container) return;
  if (!agentId) {
    container.innerHTML = '<p class="settings-hint">Save the agent first, then attach files, projects, or notebooks as knowledge sources.</p>';
    return;
  }
  container.innerHTML = `
    <fieldset class="hub-tools-field"><legend>Knowledge sources</legend>
      <div data-knowledge-list><p class="settings-hint">Loading…</p></div>
      <div class="lib-prompt-controls">
        <select class="provider-key-input" data-knowledge-kind aria-label="Source type">
          <option value="file">File</option>
          <option value="project">Project</option>
          <option value="notebook">Notebook</option>
        </select>
        <select class="provider-key-input" data-knowledge-ref aria-label="Source"></select>
        <button type="button" class="btn-secondary btn-sm" data-knowledge-attach>Attach</button>
      </div>
      <p class="settings-hint">Attached sources are read into the agent's runs as context.</p>
    </fieldset>`;
  const list = container.querySelector('[data-knowledge-list]');
  const kindSel = container.querySelector('[data-knowledge-kind]');
  const refSel = container.querySelector('[data-knowledge-ref]');

  async function loadOptions(kind) {
    const endpoints = {
      file: ['/files', (d) => (d.files || []).map((f) => [f.id, f.filename])],
      project: ['/projects', (d) => (d.projects || []).map((p) => [p.id, p.name])],
      notebook: ['/notebooks', (d) => (d.notebooks || []).map((n) => [n.id, n.name])],
    };
    const [path, pick] = endpoints[kind];
    try {
      const data = await (await apiFetch(path)).json();
      const options = pick(data);
      refSel.replaceChildren(...options.map(([id, label]) => new Option(label, id)));
      if (!options.length) refSel.replaceChildren(new Option(`No ${kind}s yet`, ''));
    } catch {
      refSel.replaceChildren(new Option(`Could not load ${kind}s`, ''));
    }
  }

  async function refresh() {
    try {
      const { knowledge_sources: sources } = await (await apiFetch(`/agents/${encodeURIComponent(agentId)}/knowledge-sources`)).json();
      if (!sources.length) {
        list.innerHTML = '<p class="settings-hint">No knowledge sources attached yet.</p>';
      } else {
        list.innerHTML = sources.map((s) => `
          <div class="lib-card" data-id="${escapeHtml(s.id)}">
            <div class="lib-card-head"><strong>${escapeHtml(s.kind)}</strong><span class="lib-kind">${escapeHtml(s.ref)}</span></div>
            <div class="lib-card-foot">
              <button type="button" class="btn-secondary btn-sm hub-danger" data-knowledge-remove aria-label="Remove knowledge source ${escapeHtml(s.kind)} ${escapeHtml(s.ref)}">Remove</button>
            </div>
          </div>`).join('');
        list.querySelectorAll('.lib-card').forEach((card) => {
          card.querySelector('[data-knowledge-remove]')?.addEventListener('click', async () => {
            try {
              await apiFetch(`/agents/${encodeURIComponent(agentId)}/knowledge-sources/${encodeURIComponent(card.dataset.id)}`, { method: 'DELETE' });
              showToast({ type: 'success', title: 'Knowledge source removed' });
              await refresh();
            } catch (err) {
              showToast({ type: 'error', title: 'Remove failed', message: err?.message });
            }
          });
        });
      }
    } catch (err) {
      list.innerHTML = `<p class="settings-hint" role="alert">Could not load knowledge sources: ${escapeHtml(err?.message || err)}</p>
        <button type="button" class="btn-secondary btn-sm" data-knowledge-retry>Try again</button>`;
      list.querySelector('[data-knowledge-retry]')?.addEventListener('click', refresh);
    }
  }

  kindSel.addEventListener('change', () => loadOptions(kindSel.value));
  container.querySelector('[data-knowledge-attach]')?.addEventListener('click', async () => {
    const ref = refSel.value;
    if (!ref) {
      showToast({ type: 'error', title: 'Choose a source to attach' });
      markInvalid(refSel);
      return;
    }
    try {
      await apiFetch(`/agents/${encodeURIComponent(agentId)}/knowledge-sources`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ kind: kindSel.value, ref }),
      });
      showToast({ type: 'success', title: 'Knowledge source attached' });
      await refresh();
    } catch (err) {
      showToast({ type: 'error', title: 'Attach failed', message: err?.message });
    }
  });
  await loadOptions(kindSel.value);
  await refresh();
}

async function openRunPanel(bodyEl, target) {
  const wrap = bodyEl.querySelector('#hubRunWrap');
  const previousRun = activeRunPanels.get(wrap);
  if (previousRun) {
    const approvedStop = await showConfirmDialog({
      title: 'Stop the current Agent run?',
      message: 'The current Agent run will be stopped and a new one opened.',
      confirmLabel: 'Stop run',
    });
    if (!approvedStop) return;
    previousRun.abort();
  } else if (wrap.dataset.workspaceDraft === 'true') {
    const approvedDiscard = await showConfirmDialog({
      title: 'Discard the unsaved Agent task?',
      message: 'Your unsaved Agent task will be permanently removed.',
      confirmLabel: 'Discard task',
    });
    if (!approvedDiscard) return;
  }
  setWorkspaceDraftStatus(wrap, false);
  // SG-0045 (D-P0X-5/D-P0X-6): the run panel picks the model for the run
  // from the caller's own models (GET /models, owner-scoped) and blocks
  // the run up front when no model can run it — the backend 422 stays as
  // the safety net, this picker + pre-check is the UX close.
  const runTools = target.agentId
    ? (target.tools || [])
    : (target.builtin?.tools || []);
  const needsTools = runTools.length > 0;
  wrap.innerHTML = `
    <div class="hub-run">
      <h4><i class="fa-solid fa-play" aria-hidden="true"></i> Run: ${escapeHtml(target.name)}</h4>
      <div class="hub-run-input">
        <input type="text" id="hubTask" class="provider-key-input" placeholder="Describe the task…" aria-label="Task" value="${escapeHtml(target.task || '')}">
        <button class="btn-primary btn-sm" id="hubRunBtn" aria-label="Run ${escapeHtml(target.name)}">Run</button>
        <button class="btn-secondary btn-sm hidden" id="hubStopBtn" aria-label="Stop ${escapeHtml(target.name)}"><i class="fa-solid fa-stop" aria-hidden="true"></i> Stop</button>
      </div>
      <label class="settings-hint">Model
        <select id="hubRunModel" class="provider-key-input" aria-label="Model for this run" disabled aria-busy="true">
          <option value="">Loading models…</option>
        </select>
      </label>
      <p class="settings-hint" id="hubRunModelNote" role="status">Loading models…</p>
      <div class="hub-log" id="hubLog"></div>
    </div>`;
  const logEl = wrap.querySelector('#hubLog');
  const taskEl = wrap.querySelector('#hubTask');
  const runBtn = wrap.querySelector('#hubRunBtn');
  const stopBtn = wrap.querySelector('#hubStopBtn');
  const modelSelect = wrap.querySelector('#hubRunModel');
  const modelNote = wrap.querySelector('#hubRunModelNote');
  let runModels = [];
  const usable = (m) => !needsTools || modelSupportsTools(m);
  const describeModel = (m) => {
    if (!m) return '';
    const label = `${m.name || m.id} (${m.provider || 'model'})`;
    return needsTools
      ? `${label} — ${modelSupportsTools(m) ? 'can use tools' : 'cannot use tools'}`
      : label;
  };
  const syncModelNote = () => {
    const selected = runModels.find((m) => m.id === modelSelect.value);
    const partial = getModelsPartialProviders();
    const parts = [];
    if (!runModels.length) {
      parts.push('No model is available. Link a provider key in Settings or start Ollama, then reopen this run panel.');
    } else if (selected) {
      parts.push(`Model: ${describeModel(selected)}.`);
      if (needsTools && !modelSupportsTools(selected)) {
        parts.push('This run needs tools — choose a model that can use them.');
      }
    } else if (modelSelect.value) {
      parts.push(`Model ${modelSelect.value} is no longer available. Choose another model.`);
    }
    if (partial.length) {
      parts.push(`Some provider catalogs could not refresh (${partial.join(', ')}) — models from those providers may be missing.`);
    }
    if (modelNote) modelNote.textContent = parts.join(' ');
  };
  // Fill the model list after the panel is visible — discovery can be
  // slow or blocked, and the panel must never wait on it to appear.
  getModels().then((models) => {
    if (!modelSelect?.isConnected) return;
    runModels = models;
    const savedModel = target.agentId ? (target.modelId || null) : null;
    const stale = savedModel && !models.some((m) => m.id === savedModel);
    if (!models.length) {
      modelSelect.replaceChildren(
        new Option('No model available — link a provider or start Ollama', ''));
    } else {
      const options = models.map((m) => {
        const opt = new Option(
          `${m.name || m.id} (${m.provider || 'model'})${usable(m) ? '' : ' — cannot use tools'}`,
          m.id);
        if (!usable(m)) opt.disabled = true;
        return opt;
      });
      if (stale) {
        // The agent's saved model is gone: show it, disabled, selected —
        // the pre-check blocks the run until another model is picked.
        const staleOpt = new Option(`Unavailable: ${savedModel}`, savedModel);
        staleOpt.disabled = true;
        options.unshift(staleOpt);
      }
      modelSelect.replaceChildren(...options);
      if (stale) {
        modelSelect.value = savedModel;
      } else if (savedModel) {
        // The agent's saved model is its identity: keep it selected even
        // when it cannot call tools — the pre-check blocks the run with
        // the reason instead of silently switching models.
        modelSelect.value = savedModel;
      } else {
        const first = models.find(usable) || models[0];
        if (first) modelSelect.value = first.id;
      }
    }
    modelSelect.disabled = !models.length;
    modelSelect.removeAttribute('aria-busy');
    syncModelNote();
  }).catch(() => {
    if (!modelSelect?.isConnected) return;
    runModels = [];
    modelSelect.replaceChildren(
      new Option('No model available — link a provider or start Ollama', ''));
    modelSelect.removeAttribute('aria-busy');
    syncModelNote();
  });
  modelSelect.addEventListener('change', syncModelNote);
  let abort = null;
  let completedTask = '';
  // P33-AUTO-AGENT: one idempotency key per run intent (scoped to
  // the exact task+model), kept while the outcome is unknown so a
  // lost stream retried by hand re-shows the original run instead
  // of spending again; rotated after a definitive answer or stop.
  let runIntent = null;
  const syncDraft = () => {
    if (taskEl.isConnected) {
      const task = taskEl.value.trim();
      setWorkspaceDraftStatus(wrap, Boolean(task) && task !== completedTask);
    }
  };
  taskEl.addEventListener('input', syncDraft);

  runBtn.addEventListener('click', async () => {
    if (abort) return;
    const task = taskEl.value.trim();
    if (!task) { showToast({ type: 'info', message: 'Describe the task first.' }); markInvalid(taskEl); return; }
    // SG-0045 (D-P0X-6): pre-check — block before any request when no
    // model can run this task. The backend 422 stays as the safety net.
    const modelId = modelSelect.value;
    const selectedModel = runModels.find((m) => m.id === modelId);
    const blockRun = (message) => {
      appendStep(logEl, { kind: 'error', content: message });
      showToast({ type: 'error', title: 'Cannot start run', message });
    };
    if (!modelId) {
      blockRun('Choose a model before starting the run.');
      return;
    }
    if (!selectedModel) {
      blockRun(`Model ${modelId} is no longer available. Choose another model.`);
      return;
    }
    if (needsTools && !modelSupportsTools(selectedModel)) {
      blockRun(`Model ${modelId} cannot use tools. Choose a model that can use tools for Agent mode.`);
      return;
    }
    const intentScope = JSON.stringify([target.agentId || 'builtin', task, modelId]);
    if (!runIntent || runIntent.scope !== intentScope) {
      runIntent = { scope: intentScope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    runBtn.classList.add('hidden');
    stopBtn.classList.remove('hidden');
    clearLog(logEl);
    const controller = new AbortController();
    abort = controller;
    activeRunPanels.set(wrap, controller);
    const jobId = startJob({
      kind: 'agent',
      title: task.slice(0, 60),
      workspaceId: bodyEl.closest('.tool-tab-body')?.id,
      abort: () => controller.abort(),
    });
    try {
      let url, body;
      if (target.agentId) {
        url = `/agents/${target.agentId}/run`;
        // SG-0045 (D-P0X-7): the picker override rides in the new
        // AgentRunIn.model field; the backend falls back to the agent's
        // saved model (then the default) when it is absent.
        body = { task, model: modelId, idempotency_key: runIntent.key };
      } else {
        // Built-in: map to the generic agent endpoint with the builtin's tools
        url = '/agent/run';
        // SG-0045: honour the "Default max steps" setting instead of the
        // old hardcoded 8. Clamped to the /agent/run backend limit of 15.
        body = { message: task, tools: target.builtin.tools, model: modelId,
          idempotency_key: runIntent.key,
          max_steps: Math.max(1, Math.min(15, Number(getSetting('agentMaxSteps')) || 8)) };
      }
      const res = await apiFetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      let completed = false;
      let ended = false;
      let failure = '';
      for await (const { event, data } of parseSSE(res.body)) {
        if (event === 'error') throw new Error(data);
        if (!data) continue;
        const step = JSON.parse(data);
        if (step.kind === 'end') {
          ended = true;
          break;
        }
        if (step.kind === 'answer' || step.kind === 'done') completed = true;
        if (step.kind === 'error') failure = step.content || 'The Agent run failed.';
        appendStep(logEl, step, { signal: controller.signal });
      }
      if (controller.signal.aborted) {
        runIntent = null;
        finishJob(jobId, 'stopped');
      } else if (!ended) {
        throw new Error('The Agent stream ended before completion.');
      } else if (!completed) {
        runIntent = null;
        if (!failure) throw new Error('The Agent run ended without a result.');
        finishJob(jobId, 'failed', failure);
      } else {
        runIntent = null;
        finishJob(jobId, 'done');
        completedTask = task;
        syncDraft();
      }
    } catch (err) {
      if (controller.signal.aborted) {
        runIntent = null;
        finishJob(jobId, 'stopped');
      } else {
        // Definitive HTTP answer rotates; a network failure
        // (status === 0) or a dropped stream keeps the key.
        if (err?.status && err.status !== 0) runIntent = null;
        controller.abort();
        const message = String(err?.message || err);
        appendStep(logEl, { kind: 'error', content: message });
        finishJob(jobId, 'failed', message);
      }
    } finally {
      if (activeRunPanels.get(wrap) === controller) activeRunPanels.delete(wrap);
      runBtn.classList.remove('hidden');
      stopBtn.classList.add('hidden');
      abort = null;
    }
  });
  stopBtn.addEventListener('click', () => abort?.abort());
  taskEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); runBtn.click(); }
  });
  wrap.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'nearest' });
  taskEl.focus();
}

// ---------------------------------------------------------------------------
// Merged Agents page (Phase 8 B7 + D2).
//
// Sub-views: Agents (hub) | Teams | Compare | Runs | Approvals.
// Teams and Compare were separate tabs; Runs is now only a link to the
// Runs (no duplicate list); Approvals shows the policy.
// P4-A4 (F-P2-31): the Runs sub-view is labelled "Agent runs" — Work's
// Runs tab is the same word for a different destination.
// ---------------------------------------------------------------------------

const AGENT_SUBVIEWS = [
  { id: 'agents',    label: 'Your agents', icon: 'fa-robot' },
  { id: 'tasks',     label: 'Tasks',     icon: 'fa-list-check' },
  { id: 'teams',     label: 'Teams',     icon: 'fa-users' },
  { id: 'compare',   label: 'Compare',   icon: 'fa-scale-balanced' },
  // P3-32: Prompt IDE lives here, next to Compare — it runs through
  // the compare seam, so it is a sub-view of this page, not a new
  // feature tab (feature-tab count stays 25).
  { id: 'prompt-ide', label: 'Prompt studio', icon: 'fa-flask' },
  { id: 'runs',      label: 'Agent runs', icon: 'fa-clock-rotate-left' },
  { id: 'approvals', label: 'Approvals', icon: 'fa-shield-halved' },
];

/** Merged Agents page — the rail 'Agents' entry renders this. */
export async function renderAgentsPage(bodyEl) {
  bodyEl.innerHTML = `
    <div class="agents-page">
      <div class="library-tabs" role="tablist" aria-label="Agents sections">
        ${AGENT_SUBVIEWS.map((t, i) => `
          <button class="library-tab${i === 0 ? ' active' : ''}" role="tab"
            data-agentsub="${t.id}" aria-selected="${i === 0}">
            <i class="fa-solid ${t.icon}" aria-hidden="true"></i> ${t.label}
          </button>`).join('')}
      </div>
      <div class="agents-subbody" id="agentsSubBody"></div>
    </div>`;
  const subBody = bodyEl.querySelector('#agentsSubBody');
  const loads = new Map();
  const show = (id) => {
    tabs.select(id);
    if (!loads.has(id)) loads.set(id, renderAgentSubview(tabs.panel(id), id));
    return loads.get(id);
  };
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), subBody, 'agentsub', show);
  await show('agents');
}

async function renderAgentSubview(container, id) {
  container.setAttribute('aria-busy', 'true');
  container.innerHTML = '<p class="settings-hint">Loading…</p>';
  try {
    if (id === 'agents') {
      await renderAgentHub(container);
    } else if (id === 'tasks') {
      await renderTasksView(container);
    } else if (id === 'teams') {
      const { renderTeamsTab } = await import('../teams/teams.js');
      if (!container.isConnected) return;
      await renderTeamsTab(container);
    } else if (id === 'compare') {
      const { renderCompareTab } = await import('../compare/compare.js');
      if (!container.isConnected) return;
      await renderCompareTab(container);
    } else if (id === 'prompt-ide') {
      const { renderPromptIdeTab } = await import('../work/prompt-ide.js');
      if (!container.isConnected) return;
      await renderPromptIdeTab(container);
    } else if (id === 'runs') {
      await renderRunsHistory(container);
    } else if (id === 'approvals') {
      renderApprovalsView(container);
    }
  } catch (err) {
    container.innerHTML = `<p class="team-error" role="alert">Could not load: ${escapeHtml(err?.message || String(err))}</p>`;
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-secondary btn-sm';
    retry.textContent = `Retry ${AGENT_SUBVIEWS.find((view) => view.id === id).label}`;
    retry.addEventListener('click', () => renderAgentSubview(container, id));
    container.appendChild(retry);
  } finally {
    container.setAttribute('aria-busy', 'false');
  }
}

// --- Tasks sub-view (SG-0092, D-WS2-4) ---
//
// The "Tasks" half of the Agents/Tasks workspace: the caller's own
// tasks across goals and projects (GET /tasks), with a per-row status
// advance (PATCH /tasks/{id}) and a new-task form that creates into a
// project (POST /projects/{id}/tasks, SG-0093). Nothing here runs an
// agent; live-agent execution stays BLOCKED (needs a live model).
//
// REF-12 (D-REF-11, M-P10): the Goals list/create view lives inside
// this sub-view, on the existing /goals API only — list goals, create
// a goal, select a goal to see its tasks. Each task row links its goal
// (when it has one) to that goal. No new backend capability, no new
// destination, no goal analytics.

const TASK_STATUSES = ['backlog', 'todo', 'in_progress', 'in_review', 'blocked', 'done', 'cancelled'];
// RI-A: plain words for stored status codes (values unchanged).
const TASK_STATUS_LABELS = { backlog: 'Waiting to start', todo: 'To do',
  in_progress: 'In progress', in_review: 'Being checked', blocked: 'Blocked',
  done: 'Done', cancelled: 'Cancelled' };
const GOAL_STATUSES = ['planned', 'active', 'done', 'cancelled'];
const GOAL_STATUS_LABELS = { planned: 'Planned', active: 'Being worked on',
  done: 'Done', cancelled: 'Cancelled' };

async function renderTasksView(container) {
  container.innerHTML = `
    <div class="hub-tasks">
      <h3 class="sp-section-title"><i class="fa-solid fa-list-check" aria-hidden="true"></i> Tasks</h3>
      <p class="settings-hint">Your tasks across goals and projects. Changing a status here updates the task itself — it never starts a run.</p>
      <label>Search goals and tasks
        <input type="search" class="provider-key-input" data-goal-task-search
          placeholder="Search by title or description…" maxlength="200">
      </label>
      <div class="hub-goals">
        <h3 class="sp-section-title"><i class="fa-solid fa-bullseye" aria-hidden="true"></i> Goals</h3>
        <p class="settings-hint">Goals group your tasks. Select a goal to see only its tasks.</p>
        <form class="lib-prompt-controls" data-goal-create>
          <label>New goal
            <input type="text" class="provider-key-input" data-goal-title maxlength="200" required placeholder="Goal title" aria-label="New goal title">
          </label>
          <label>Description
            <input type="text" class="provider-key-input" data-goal-description maxlength="500" placeholder="Optional description" aria-label="New goal description">
          </label>
          <button type="submit" class="btn-secondary btn-sm">Add goal</button>
        </form>
        <p class="settings-hint" data-goal-status role="status">Loading goals…</p>
        <ul data-goal-list></ul>
        <button type="button" class="btn-secondary btn-sm" data-goal-more hidden>Show more goals</button>
      </div>
      <p class="settings-hint" data-goal-filter hidden>Showing tasks for goal “<span data-goal-filter-name></span>”. <button type="button" class="btn-secondary btn-sm" data-goal-clear>Show all tasks</button></p>
      <form class="lib-prompt-controls" data-task-filter>
        <label>Show
          <select class="provider-key-input" data-task-show aria-label="Which tasks to show">
            <option value="open">Open tasks</option>
            <option value="all">All tasks</option>
            <option value="todo">To do</option>
            <option value="in_progress">In progress</option>
            <option value="in_review">In review</option>
            <option value="blocked">Blocked</option>
            <option value="done">Done</option>
            <option value="cancelled">Cancelled</option>
          </select>
        </label>
        <button type="button" class="btn-secondary btn-sm" data-task-refresh aria-label="Refresh tasks">Refresh</button>
      </form>
      <form class="lib-prompt-controls" data-task-create>
        <label>New task
          <input type="text" class="provider-key-input" data-task-title maxlength="200" required placeholder="Task title" aria-label="New task title">
        </label>
        <label>Project
          <select class="provider-key-input" data-task-project aria-label="Project for the new task"></select>
        </label>
        <button type="submit" class="btn-secondary btn-sm" aria-describedby="hubTaskStatus">Add task</button>
      </form>
      <p class="settings-hint" id="hubTaskStatus" data-task-status role="status">Loading tasks…</p>
      <ul data-task-list></ul>
      <button type="button" class="btn-secondary btn-sm" data-task-more hidden>Show more tasks</button>
    </div>`;
  const statusEl = container.querySelector('[data-task-status]');
  const list = container.querySelector('[data-task-list]');
  const showSel = container.querySelector('[data-task-show]');
  const createForm = container.querySelector('[data-task-create]');
  const titleInput = container.querySelector('[data-task-title]');
  const projectSel = container.querySelector('[data-task-project]');
  const goalStatusEl = container.querySelector('[data-goal-status]');
  const goalList = container.querySelector('[data-goal-list]');
  const goalCreateForm = container.querySelector('[data-goal-create]');
  const goalTitleInput = container.querySelector('[data-goal-title]');
  const goalDescInput = container.querySelector('[data-goal-description]');
  const goalFilterEl = container.querySelector('[data-goal-filter]');
  const goalFilterName = container.querySelector('[data-goal-filter-name]');
  const searchInput = container.querySelector('[data-goal-task-search]');
  let tasks = [];
  let goals = [];
  // P15-CAPABILITY: search filters both lists server-side; this map
  // remembers every goal seen so a matching task still names its
  // goal even when the goal itself does not match the search.
  const knownGoals = new Map();
  let selectedGoalId = null;
  let request = 0;
  // P19-EVERYDAY: paged lists with exact totals; status/goal/search
  // filter on the server so a page is never filtered after the fact.
  let goalLimit = 100;
  let taskLimit = 100;
  let goalTotal = 0;
  let taskTotal = 0;
  let hasProjects = true;

  function goalById(id) {
    return knownGoals.get(id) || goals.find((g) => g.id === id) || null;
  }
  const searchQuery = () => {
    const needle = searchInput.value.trim();
    return needle ? `q=${encodeURIComponent(needle)}` : '';
  };

  function visibleTasks() {
    return tasks; // already filtered server-side (P19-EVERYDAY)
  }

  function renderGoalFilter() {
    const goal = selectedGoalId ? goalById(selectedGoalId) : null;
    goalFilterEl.hidden = !goal;
    if (goal) goalFilterName.textContent = goal.title;
  }

  function selectGoal(goalId) {
    selectedGoalId = goalId;
    taskLimit = 100;
    renderGoalFilter();
    renderGoals();
    void loadTasks();
  }

  const goalEditDisarms = new Map();
  function renderGoals() {
    const more = container.querySelector('[data-goal-more]');
    if (more) more.hidden = !(goals.length < goalTotal);
    if (goals.length) {
      goalStatusEl.textContent = `Showing ${goals.length} of ${goalTotal} goals.`;
    }
    // RX-C: a reload/selection used to destroy an open goal
    // editor and its typed words; carry it over to the new row.
    const openEdits = [...goalList.querySelectorAll('[data-goal-edit-form]')];
    if (!goals.length) {
      for (const form of openEdits) {
        goalEditDisarms.get(form.dataset.goalId)?.();
        goalEditDisarms.delete(form.dataset.goalId);
      }
      goalList.innerHTML = `<li><p class="settings-hint">${searchInput.value.trim()
        ? 'No goals match that search.'
        : 'No goals yet. Create one above to group your tasks.'}</p></li>`;
      return;
    }
    goalList.replaceChildren(...goals.map((goal) => {
      const item = document.createElement('li');
      item.className = 'hub-goal-item';
      item.dataset.goalId = goal.id;
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'hub-goal-title';
      button.textContent = goal.title;
      button.setAttribute('aria-pressed', String(goal.id === selectedGoalId));
      button.addEventListener('click', () => selectGoal(
        goal.id === selectedGoalId ? null : goal.id));
      const badge = document.createElement('span');
      badge.className = 'lib-kind';
      badge.textContent = GOAL_STATUS_LABELS[goal.status] || goal.status;
      const counts = document.createElement('span');
      counts.className = 'settings-hint';
      const total = goal.task_count ?? 0;
      const open = goal.open_task_count ?? 0;
      counts.textContent = total ? `${open} open of ${total} task${total === 1 ? '' : 's'}` : 'No tasks yet';
      item.append(button, ' ', badge, ' ', counts);
      if (goal.description) {
        const desc = document.createElement('span');
        desc.className = 'settings-hint';
        // FIX43-D: list description is a 201-char preview.
        desc.textContent = goal.description
          + (goal.description_truncated ? '…' : '');
        item.append(' ', desc);
      }
      // RI-A: a goal could be created and selected, never edited,
      // completed or deleted from this screen (the API already
      // supported all three, delete with a journaled Undo).
      const mkBtn = (label, aria) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn-secondary btn-sm';
        b.textContent = label;
        b.setAttribute('aria-label', aria);
        return b;
      };
      const patchGoal = async (body, doneTitle) => {
        await (await apiFetch(`/goals/${encodeURIComponent(goal.id)}`, {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        })).json();
        showToast({ type: 'success', title: doneTitle });
        await loadGoals();
        renderGoalFilter();
      };
      const editBtn = mkBtn('Edit', `Edit goal ${goal.title}`);
      editBtn.addEventListener('click', async () => {
        if (item.querySelector('[data-goal-edit-form]')) return;
        editBtn.disabled = true;
        let full;
        try {
          // The list description is a preview; edit the full text
          // so saving never truncates it.
          full = await (await apiFetch(
            `/goals/${encodeURIComponent(goal.id)}`)).json();
        } catch (err) {
          showToast({ type: 'error', title: 'Could not open this goal',
            message: err?.message });
          editBtn.disabled = false;
          return;
        }
        const form = document.createElement('form');
        form.className = 'lib-prompt-controls';
        form.setAttribute('data-goal-edit-form', '');
        const titleLabel = document.createElement('label');
        titleLabel.textContent = 'Goal ';
        const titleIn = document.createElement('input');
        titleIn.className = 'provider-key-input';
        titleIn.maxLength = 200;
        titleIn.value = full.title || goal.title;
        titleIn.setAttribute('aria-label', 'Goal title');
        titleLabel.appendChild(titleIn);
        const descLabel = document.createElement('label');
        descLabel.textContent = 'Description ';
        const descIn = document.createElement('input');
        descIn.className = 'provider-key-input';
        descIn.maxLength = 10000;
        descIn.value = full.description || '';
        descIn.setAttribute('aria-label', 'Goal description');
        descLabel.appendChild(descIn);
        const statusLabel = document.createElement('label');
        statusLabel.textContent = 'Where it stands ';
        const statusSel = document.createElement('select');
        statusSel.className = 'provider-key-input';
        statusSel.setAttribute('aria-label', 'Goal status');
        statusSel.replaceChildren(...GOAL_STATUSES.map(
          (st) => new Option(GOAL_STATUS_LABELS[st], st)));
        statusSel.value = full.status || goal.status;
        statusLabel.appendChild(statusSel);
        const saveBtn = mkBtn('Save', `Save goal ${goal.title}`);
        saveBtn.type = 'submit';
        const cancelBtn = mkBtn('Cancel', 'Cancel editing goal');
        form.dataset.goalId = goal.id;
        let baseline = null;
        const closeGoalEditor = () => {
          goalEditDisarms.get(goal.id)?.();
          goalEditDisarms.delete(goal.id);
          form.remove();
          const edit = goalList.querySelector(
            `[data-goal-id="${CSS.escape(goal.id)}"] [aria-label^="Edit goal"]`);
          if (edit) { edit.disabled = false; edit.focus(); }
        };
        const cancelGoalEditor = async (rearm) => {
          if (saveBtn.disabled) { rearm?.(); return; }
          if (await confirmDiscardInline(form, baseline, 'goal')) {
            closeGoalEditor();
          } else if (form.isConnected) rearm?.();
        };
        cancelBtn.addEventListener('click',
          () => void cancelGoalEditor(null));
        form.append(titleLabel, descLabel, statusLabel, saveBtn, cancelBtn);
        baseline = inlineFormWords(form);
        form.addEventListener('submit', async (event) => {
          event.preventDefault();
          const title = titleIn.value.trim();
          if (!title) {
            showToast({ type: 'error', title: 'Name the goal first.' });
            markInvalid(titleIn);
            return;
          }
          saveBtn.disabled = true;
          try {
            await patchGoal({ title, description: descIn.value.trim(),
              status: statusSel.value }, 'Goal saved');
            closeGoalEditor();
          } catch (err) {
            saveBtn.disabled = false;
            showToast({ type: 'error', title: 'Could not save goal',
              message: err?.message });
          }
        });
        item.appendChild(form);
        goalEditDisarms.set(goal.id, armInlineBack(form, cancelGoalEditor));
        titleIn.focus();
      });
      item.append(' ', editBtn);
      if (goal.status !== 'done' && goal.status !== 'cancelled') {
        const doneBtn = mkBtn('Mark done', `Mark goal done: ${goal.title}`);
        doneBtn.addEventListener('click', async () => {
          doneBtn.disabled = true;
          try { await patchGoal({ status: 'done' }, 'Goal done'); }
          catch (err) {
            doneBtn.disabled = false;
            showToast({ type: 'error', title: 'Could not finish goal',
              message: err?.message });
          }
        });
        item.append(' ', doneBtn);
      } else if (goal.status === 'done') {
        const reopenBtn = mkBtn('Reopen', `Reopen goal: ${goal.title}`);
        reopenBtn.addEventListener('click', async () => {
          reopenBtn.disabled = true;
          try { await patchGoal({ status: 'active' }, 'Goal reopened'); }
          catch (err) {
            reopenBtn.disabled = false;
            showToast({ type: 'error', title: 'Could not reopen goal',
              message: err?.message });
          }
        });
        item.append(' ', reopenBtn);
      }
      const delBtn = mkBtn('Delete', `Delete goal ${goal.title}`);
      delBtn.addEventListener('click', async () => {
        const ok = await showConfirmDialog({
          title: 'Delete this goal?',
          message: `"${goal.title}" will be removed. Its tasks are kept, `
            + 'just no longer grouped under it. You can undo straight after.',
          confirmLabel: 'Delete',
        });
        if (!ok) return;
        delBtn.disabled = true;
        try {
          const deleted = await (await apiFetch(
            `/goals/${encodeURIComponent(goal.id)}`,
            { method: 'DELETE' })).json();
          if (selectedGoalId === goal.id) selectedGoalId = null;
          knownGoals.delete(goal.id);
          const refresh = async () => {
            renderGoalFilter();
            await loadGoals();
            await loadTasks();
          };
          showToast({ type: 'success', title: 'Goal deleted',
            message: deleted.undo_journal_id ? 'Undo brings it back.' : '',
            ...(deleted.undo_journal_id ? { action: {
              label: 'Undo', run: async () => {
                await apiFetch(
                  `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                  { method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: '{}' });
                showToast({ type: 'success', title: 'Goal restored' });
                await refresh();
              } } } : {}) });
          await refresh();
        } catch (err) {
          delBtn.disabled = false;
          showToast({ type: 'error', title: 'Could not delete goal',
            message: err?.message });
        }
      });
      item.append(' ', delBtn);
      return item;
    }));
    for (const form of openEdits) {
      const item = goalList.querySelector(
        `[data-goal-id="${CSS.escape(form.dataset.goalId || '')}"]`);
      if (item) {
        item.appendChild(form);
        const edit = item.querySelector('[aria-label^="Edit goal"]');
        if (edit) edit.disabled = true;
      } else {
        goalEditDisarms.get(form.dataset.goalId)?.();
        goalEditDisarms.delete(form.dataset.goalId);
      }
    }
  }

  async function loadGoals() {
    goalStatusEl.textContent = 'Loading goals…';
    try {
      const qs = searchQuery();
      const data = await (await apiFetch(
        `/goals?limit=${goalLimit}${qs ? `&${qs}` : ''}`)).json();
      if (!container.isConnected) return;
      goals = data.goals || [];
      goalTotal = data.total ?? goals.length;
      goals.forEach((g) => knownGoals.set(g.id, g));
      goalStatusEl.textContent = '';
      renderGoals();
    } catch (err) {
      if (container.isConnected) goalStatusEl.textContent = `Could not load goals: ${err?.message || err}`;
    }
  }

  function render() {
    const rows = visibleTasks();
    const more = container.querySelector('[data-task-more]');
    if (more) more.hidden = !(rows.length < taskTotal);
    if (rows.length) {
      statusEl.textContent = `Showing ${rows.length} of ${taskTotal} tasks.`;
    }
    if (!rows.length) {
      // RI-A: one empty message, in the list. The status line used
      // to repeat a second, different one above it.
      statusEl.textContent = hasProjects ? ''
        : 'Create a project first to add tasks here.';
      list.innerHTML = `<li><p class="settings-hint">${searchInput.value.trim()
        ? 'No tasks match that search.'
        : selectedGoalId ? 'No tasks in this goal yet.'
          : 'No tasks match this filter.'}</p></li>`;
      return;
    }
    list.replaceChildren(...rows.map((task) => {
      const item = document.createElement('li');
      const title = document.createElement('strong');
      title.textContent = task.title;
      const badge = document.createElement('span');
      badge.className = 'lib-kind';
      badge.textContent = TASK_STATUS_LABELS[task.status] || task.status;
      const priority = document.createElement('span');
      priority.className = 'settings-hint';
      priority.textContent = task.priority || '';
      const select = document.createElement('select');
      select.className = 'provider-key-input';
      select.setAttribute('aria-label', `Status for ${task.title}`);
      select.replaceChildren(...TASK_STATUSES.map(
        (s) => new Option(TASK_STATUS_LABELS[s] || s, s)));
      select.value = task.status;
      select.addEventListener('change', async () => {
        const next = select.value;
        const previous = task.status;
        select.disabled = true;
        try {
          const updated = await (await apiFetch(`/tasks/${encodeURIComponent(task.id)}`, {
            method: 'PATCH', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ status: next }),
          })).json();
          task.status = updated.status;
          badge.textContent = TASK_STATUS_LABELS[updated.status] || updated.status;
          showToast({ type: 'success',
            title: `Task: ${TASK_STATUS_LABELS[updated.status] || updated.status}` });
          render();
        } catch (err) {
          select.value = previous;
          showToast({ type: 'error', title: 'Could not update task', message: err?.message });
        } finally {
          select.disabled = false;
        }
      });
      item.append(title, ' ', badge, ' ', priority);
      const goal = task.goal_id ? goalById(task.goal_id) : null;
      if (goal) {
        const goalLink = document.createElement('button');
        goalLink.type = 'button';
        goalLink.className = 'hub-goal-link';
        goalLink.textContent = goal.title;
        goalLink.setAttribute('aria-label', `Show tasks for goal ${goal.title}`);
        goalLink.addEventListener('click', () => selectGoal(goal.id));
        item.append(' ', goalLink);
      }
      item.append(' ', select);
      return item;
    }));
  }

  async function loadTasks() {
    const current = ++request;
    statusEl.textContent = 'Loading tasks…';
    try {
      const params = new URLSearchParams({ limit: String(taskLimit) });
      const show = showSel.value;
      params.set('open_only', show === 'open' ? 'true' : 'false');
      if (!['open', 'all'].includes(show)) params.set('status', show);
      if (selectedGoalId) params.set('goal_id', selectedGoalId);
      const needle = searchInput.value.trim();
      if (needle) params.set('q', needle);
      const data = await (await apiFetch(`/tasks?${params}`)).json();
      if (current !== request || !container.isConnected) return;
      tasks = data.tasks || [];
      taskTotal = data.total ?? tasks.length;
      render();
    } catch (err) {
      if (current === request && container.isConnected) statusEl.textContent = `Could not load tasks: ${err?.message || err}`;
    }
  }

  async function loadProjects() {
    try {
      const data = await (await apiFetch('/projects')).json();
      const projects = data.projects || [];
      hasProjects = projects.length > 0;
      projectSel.replaceChildren(...projects.map((p) => new Option(p.name, p.id)));
      createForm.querySelector('button[type="submit"]').disabled = !projects.length;
    } catch {
      projectSel.replaceChildren(new Option('Could not load projects', ''));
      createForm.querySelector('button[type="submit"]').disabled = true;
    }
  }

  showSel.addEventListener('change', () => { taskLimit = 100; void loadTasks(); });
  container.querySelector('[data-goal-more]')?.addEventListener('click', () => {
    goalLimit += 100; void loadGoals();
  });
  container.querySelector('[data-task-more]')?.addEventListener('click', () => {
    taskLimit += 100; void loadTasks();
  });
  let searchTimer = null;
  searchInput.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      goalLimit = 100; taskLimit = 100;
      void loadGoals(); void loadTasks();
    }, 250);
  });
  container.querySelector('[data-task-refresh]')?.addEventListener('click', loadTasks);
  container.querySelector('[data-goal-clear]')?.addEventListener('click', () => selectGoal(null));
  goalCreateForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const title = goalTitleInput.value.trim();
    if (!title) {
      showToast({ type: 'error', title: 'Name the goal first.' });
      markInvalid(goalTitleInput);
      return;
    }
    const button = goalCreateForm.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      const created = await (await apiFetch('/goals', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, description: goalDescInput.value.trim() }),
      })).json();
      goalTitleInput.value = '';
      goalDescInput.value = '';
      showToast({ type: 'success', title: 'Goal added' });
      await loadGoals();
      selectGoal(created.id);
    } catch (err) {
      showToast({ type: 'error', title: 'Could not add goal', message: err?.message });
    } finally {
      button.disabled = false;
    }
  });
  createForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const title = titleInput.value.trim();
    const projectId = projectSel.value;
    if (!title) {
      showToast({ type: 'error', title: 'Name the task first.' });
      markInvalid(titleInput);
      return;
    }
    if (!projectId) return;
    const button = createForm.querySelector('button[type="submit"]');
    button.disabled = true;
    // P46 milestone seam: same per-intent idempotency key the
    // Projects workspace sends, so a lost response retries the
    // same intent instead of duplicating the task.
    const scope = `task:${projectId}:${title}`;
    if (!createForm._intentKeys) createForm._intentKeys = new Map();
    if (!createForm._intentKeys.has(scope)) {
      createForm._intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
    }
    try {
      await apiFetch(`/projects/${encodeURIComponent(projectId)}/tasks`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title, idempotency_key: createForm._intentKeys.get(scope) }),
      });
      createForm._intentKeys.delete(scope);
      titleInput.value = '';
      showToast({ type: 'success', title: 'Task added' });
      await loadTasks();
    } catch (err) {
      if (!err?.status || err.status !== 409) createForm._intentKeys.delete(scope);
      showToast({ type: 'error', title: 'Could not add task', message: err?.message });
    } finally {
      button.disabled = false;
    }
  });
  await loadProjects();
  await loadGoals();
  await loadTasks();
}

/** Runs sub-view (REF-2, D-REF-1 + D-REF-17): a labelled filtered view
 *  of Runs — agent runs only, read from the same GET /runs endpoint the
 *  Runs tab's history uses (kind=agent), so the state shown here can
 *  never drift from Runs. The full history lives in Runs; this view
 *  links there. */
async function renderRunsHistory(container) {
  container.innerHTML = `
    <h3>Agent runs</h3>
    <p class="settings-hint">Agent activity only. The full history lives in Work › Activity.</p>
    <button type="button" class="btn-primary btn-sm" id="hubSeeAllRuns">See all runs</button>
    <div data-agent-runs role="region" aria-label="Agent runs"><p class="settings-hint">Loading agent runs…</p></div>`;
  container.querySelector('#hubSeeAllRuns')?.addEventListener('click', () => {
    import('../tabs/tabs.js').then((m) => m.showToolSection('work', 'activity'));
  });
  const list = container.querySelector('[data-agent-runs]');
  try {
    const data = await (await apiFetch('/runs?kind=agent&limit=20')).json();
    if (!container.isConnected) return;
    const runs = Array.isArray(data.runs) ? data.runs : [];
    if (!runs.length) {
      list.innerHTML = '<p class="settings-hint">No agent runs yet — run an agent to see it here.</p>';
      return;
    }
    list.innerHTML = `<ul role="list">${runs.map((run) => {
      const when = run.created_at ? new Date(run.created_at) : null;
      const date = when && Number.isFinite(when.getTime()) ? ` · ${escapeHtml(when.toLocaleString())}` : '';
      return `<li role="listitem"><strong>${escapeHtml(run.title || 'Untitled run')}</strong> <span class="lib-kind">${escapeHtml(run.status || 'unknown')}</span>${date}</li>`;
    }).join('')}</ul>`;
  } catch (err) {
    if (container.isConnected) list.innerHTML = `<p class="settings-hint" role="status">Could not load agent runs: ${escapeHtml(err?.message || String(err))}</p>`;
  }
}

/** Approvals: policy overview + the async "Needs you" tray (Batch 10).

The tray is the the approvals tray pattern on Sangam's approval backend: a risky
call waits here while its run continues with independent work, and it
can be approved from here or from a paired device — it no longer has
to block inside the chat stream. */
function renderApprovalsView(container) {
  container.innerHTML = `
    <div class="sp-custom-section">
      <h3 class="sp-section-title"><i class="fa-solid fa-shield-halved" aria-hidden="true"></i> Approval policy</h3>
      <p class="settings-hint">When an agent wants to use a gated tool, it pauses and asks
        you to approve inline in the run. Configure which tools need approval in
        Settings → Agents &amp; Safety.</p>
      <div class="sp-section-body" data-approval-policy><p class="settings-hint">Loading…</p></div>
    </div>
    <div class="sp-custom-section">
      <h3 class="sp-section-title"><i class="fa-solid fa-bell" aria-hidden="true"></i> Needs you</h3>
      <p class="settings-hint">Risky calls waiting for a decision. The run keeps working on
        independent tasks while these wait — approving here (or from a paired device)
        releases exactly one waiting call.</p>
      <div data-approval-tray><p class="settings-hint">Loading tray…</p></div>
      <button class="btn-secondary btn-sm" data-tray-refresh><i class="fa-solid fa-rotate" aria-hidden="true"></i> Refresh tray</button>
    </div>
    <div class="sp-custom-section">
      <h3 class="sp-section-title"><i class="fa-solid fa-circle-check" aria-hidden="true"></i> Always allowed</h3>
      <p class="settings-hint">Tools you chose "Always" for in the approval strip. Revoking returns the tool to asking. Denied-by-rule calls stay denied either way.</p>
      <div data-always-list><p class="settings-hint">Loading…</p></div>
    </div>
    <div class="sp-custom-section">
      <h3 class="sp-section-title"><i class="fa-solid fa-chart-simple" aria-hidden="true"></i> Insights</h3>
      <div data-insights><p class="settings-hint">Loading…</p></div>
    </div>
    <div class="sp-custom-section">
      <h3 class="sp-section-title"><i class="fa-solid fa-users" aria-hidden="true"></i> Team lead report</h3>
      <p class="settings-hint">One consolidated report for a team run: verdicts, findings, unmet goals.</p>
      <label class="settings-hint">Team run id <input class="provider-key-input" data-lead-run-id></label>
      <button class="btn-secondary btn-sm" data-lead-load>Load lead report</button>
      <div data-lead-report></div>
    </div>`;
  const trayEl = container.querySelector('[data-approval-tray]');
  async function loadTray() {
    try {
      const data = await (await apiFetch('/agent/runtime/approvals/tray')).json();
      const items = (data.tray || []).filter((t) => t.status === 'pending');
      // RI-B: inbox approvals wait in the strip at the top, not in
      // this tray — saying "Nothing needs you" under a visible
      // strip of waiting approvals contradicted itself.
      let inboxWaiting = 0;
      try {
        const strip = await (await apiFetch('/approvals/strip')).json();
        inboxWaiting = (strip.pending || [])
          .filter((i) => i.source === 'inbox').length;
      } catch { /* pointer is best-effort; tray still renders */ }
      const pointer = inboxWaiting
        ? `<p class="settings-hint">${inboxWaiting} approval${inboxWaiting === 1 ? '' : 's'} waiting in the strip at the top of Sangam — decide there.</p>`
        : '';
      if (!items.length) {
        trayEl.innerHTML = pointer
          + '<p class="settings-hint">No parked calls in this tray. When an agent parks a risky call here, it appears with Approve / Deny buttons.</p>';
        return;
      }
      trayEl.innerHTML = pointer + items.map((t) => {
        const subject = plainToolSubject(t.args_preview);
        return `
        <div class="run-row" data-tray-id="${escapeHtml(t.id)}">
          <div class="run-main"><strong>Allow Sangam to ${escapeHtml(plainToolName(t.tool))}${subject ? ` — ${escapeHtml(subject)}` : ''}?</strong>
            <span class="settings-hint">Nothing runs until you approve it. Deny stops this step; approving covers this one call only.</span></div>
          <button class="btn-primary btn-sm" data-tray-decide="approve" aria-label="Approve: ${escapeHtml(plainToolName(t.tool))}">Approve</button>
          <button class="btn-secondary btn-sm" data-tray-decide="deny" aria-label="Deny: ${escapeHtml(plainToolName(t.tool))}">Deny</button>
        </div>`;
      }).join('');
      trayEl.querySelectorAll('[data-tray-id]').forEach((row) => {
        row.querySelectorAll('[data-tray-decide]').forEach((btn) => {
          btn.addEventListener('click', async () => {
            if (row.dataset.trayBusy) return;
            row.dataset.trayBusy = '1';
            row.querySelectorAll('button').forEach((b) => { b.disabled = true; });
            const approved = btn.dataset.trayDecide === 'approve';
            try {
              await apiFetch(`/agent/runtime/approvals/${encodeURIComponent(row.dataset.trayId)}/decide`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ approved, source: 'chat' }),
              });
              showToast({ type: 'success', title: approved ? 'Approved.' : 'Denied.' });
              await loadTray();
            } catch (err) {
              showToast({ type: 'error', title: 'Could not decide', message: err?.message || String(err) });
              delete row.dataset.trayBusy;
              row.querySelectorAll('button').forEach((b) => { b.disabled = false; });
            }
          });
        });
      });
    } catch (err) {
      trayEl.innerHTML = `<p class="team-error">Could not load tray: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  }
  container.querySelector('[data-tray-refresh]')?.addEventListener('click', loadTray);
  loadTray();
  const body = container.querySelector('[data-approval-policy]');
  import('../../shared/settings_store.js').then(({ getSetting }) => {
    const req = getSetting('requireApproval') || [];
    body.innerHTML = req.length
      ? `<ul class="lib-risks">${req.map((t) => `<li><i class="fa-solid fa-check" aria-hidden="true"></i> ${escapeHtml(t)}</li>`).join('')}</ul>`
      : '<p class="settings-hint">No tools require approval right now.</p>';
  }).catch(() => {
    body.innerHTML = '<p class="settings-hint">Could not load policy.</p>';
  });
  loadAlwaysList(container);
  loadInsights(container);
  container.querySelector('[data-lead-load]')?.addEventListener('click', async () => {
    const runId = container.querySelector('[data-lead-run-id]')?.value.trim();
    const out = container.querySelector('[data-lead-report]');
    if (!runId || !out) return;
    try {
      const r = await (await apiFetch(`/teams/pipeline/${encodeURIComponent(runId)}/lead-report`)).json();
      out.innerHTML = `<p><strong>${escapeHtml(r.headline || '')}</strong></p>
        <p class="settings-hint">Status ${escapeHtml(r.status || '')} · fix iterations ${r.fix_iterations}/${r.fix_bound}${Object.keys(r.verdicts || {}).length ? ` · verdicts: ${escapeHtml(Object.entries(r.verdicts).map(([k, v]) => `${k}: ${v}`).join(', '))}` : ''}</p>
        ${(r.findings || []).map((f) => `<p class="settings-hint">${escapeHtml(f.severity || '')} ${escapeHtml(f.summary || '')} (${escapeHtml(f.reviewer_role || '')})</p>`).join('')}
        ${(r.unmet_goals || []).length ? `<p class="settings-hint">Unmet goals: ${escapeHtml(r.unmet_goals.join('; '))}</p>` : ''}`;
    } catch (err) {
      out.innerHTML = `<p class="team-error">Could not load lead report: ${escapeHtml(err?.message || String(err))}</p>`;
    }
  });
}

/** P3-72: stored always-allow choices with revoke. */
async function loadAlwaysList(container) {
  const el = container.querySelector('[data-always-list]');
  if (!el) return;
  try {
    const data = await (await apiFetch('/permissions/tools')).json();
    const stored = (data.tools || []).filter((t) => t.choice !== 'ask');
    if (!stored.length) {
      el.innerHTML = '<p class="settings-hint">No stored always-allow or always-deny choices.</p>';
      return;
    }
    el.innerHTML = stored.map((t) => `
      <div class="run-row" data-always-tool="${escapeHtml(t.tool)}">
        <div class="run-main"><strong>${escapeHtml(plainToolName(t.tool))}</strong>
          <span class="settings-hint">${t.choice === 'allow_always'
            ? 'Always allowed — runs without asking. Recognised delete, publish, spend and send calls still always ask; a program under Always can itself delete or send.'
            : 'Always denied — never runs.'}</span></div>
        <button class="btn-secondary btn-sm" data-always-revoke aria-label="Revoke stored choice for ${escapeHtml(plainToolName(t.tool))}">Revoke</button>
      </div>`).join('');
    el.querySelectorAll('[data-always-revoke]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const tool = btn.closest('[data-always-tool]')?.dataset.alwaysTool;
        btn.disabled = true;
        try {
          await apiFetch(`/permissions/tools/${encodeURIComponent(tool)}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ choice: 'ask' }),
          });
          showToast({ type: 'success', title: `${plainToolName(tool)} will ask again.` });
          await loadAlwaysList(container);
        } catch (err) {
          btn.disabled = false;
          showToast({ type: 'error', title: 'Could not revoke', message: err?.message || String(err) });
        }
      });
    });
  } catch (err) {
    el.innerHTML = `<p class="team-error">Could not load: ${escapeHtml(err?.message || String(err))}</p>`;
  }
}

/** P3-72: repeated-task proposals, memory ranking, weekly recap. */
async function loadInsights(container) {
  const el = container.querySelector('[data-insights]');
  if (!el) return;
  try {
    const [repeated, memory, recap] = await Promise.all([
      apiFetch('/insights/repeated-tasks').then((r) => r.json()),
      apiFetch('/insights/memory-effectiveness').then((r) => r.json()),
      apiFetch('/insights/weekly-recap').then((r) => r.json()),
    ]);
    const proposals = (repeated.proposals || []).map((p) => `
      <p><strong>${escapeHtml(p.name)}</strong> <span class="settings-hint">asked ${p.count} times — ${escapeHtml(p.proposal)}</span></p>`).join('')
      || '<p class="settings-hint">No repeated task found yet (needs the same kind of ask at least 3 times).</p>';
    const memories = (memory.memories || []).slice(0, 5).map((m) => `
      <p class="settings-hint">${escapeHtml(m.content)} — ${escapeHtml(m.basis)}</p>`).join('')
      || '<p class="settings-hint">No memories recorded yet.</p>';
    el.innerHTML = `
      <h4>Tasks you keep asking for</h4>${proposals}
      <p class="settings-hint">${escapeHtml(repeated.note || '')}</p>
      <h4>Memories that help most</h4>${memories}
      ${(memory.memories || []).length > 5 ? `<p class="settings-hint">Showing the 5 memories that help most of ${(memory.memories || []).length}.</p>` : ''}
      <h4>Your week</h4>
      <p class="settings-hint">${recap.runs} runs · $${Number(recap.cost_usd || 0).toFixed(2)} estimated cost · ${recap.approvals_decided} approvals decided · ${recap.chats} chats, ${recap.messages} messages${recap.busiest_day ? ` · busiest day ${escapeHtml(recap.busiest_day.date)} (${recap.busiest_day.runs} runs)` : ''}${recap.top_model ? ` · top model ${escapeHtml(recap.top_model.model)}` : ''}</p>`;
  } catch (err) {
    el.innerHTML = `<p class="team-error">Could not load insights: ${escapeHtml(err?.message || String(err))}</p>`;
  }
}
