/**
 * Runs — Phase 1 one-workspace surface.
 *
 * One tab for everything long-running plus the artifacts those runs
 * produced: live runs (Phase 0 RunStore, via GET /api/runs/live),
 * the "Needs you" permission inbox (GET /api/approvals/pending —
 * durable rows, decidable after a restart), durable run history
 * (GET /api/runs) with Resume/Cancel for interrupted or failed runs,
 * and artifacts (GET /api/artifacts)
 * with preview, signed download (POST /artifacts/{id}/signed-url then
 * GET /api/artifacts/download?token=…), delete, and explicit retention
 * pruning. Nothing here invents a run or an artifact: empty states say
 * so, and every action hits a real endpoint.
 *
 * Accessibility: semantic headings, labelled buttons, list roles, and
 * text empty states (no icon-only controls). Live-run transitions
 * (needs-you, terminal) are announced once in the sr-only
 * #runsLiveStatus region — see diffLiveRuns; a bare 5s poll refresh
 * announces nothing.
 */
import { apiDelete, apiFetch, apiGet, apiPost, getApiBaseUrl, parseSSE, plainApiMessage } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { wireGuardedDownloadLinks } from '../../shared/downloads.js';
import { copyTextToClipboard, escapeHtml, formatBytes, plural } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { finalizeMarkdownRender, renderMarkdown } from '../../shared/markdown.js';
import { renderCodePreview, renderDiagram, saveRenderedDiagram } from '../../shared/artifact_preview.js';
import { renderDataChart } from '../chat/data_chart.js';
import { renderReactArtifact } from '../../shared/react_artifact.js';
import { getActiveJobs, getJobs, onJobsChange } from '../../core/jobs.js';
import { onLiveEvent } from '../../shared/live_events.js';


/* FIX31-D: Activity loading reserves matched a filled account
 * (#liveRuns 9rem, #needsYou 3.5rem) while the settled empty
 * panels measure 19px desktop — every empty open collapsed
 * 113px+ and CLS measured 0.051 desktop / 0.071 phone. Reserve
 * the remembered settled height for this width instead (the
 * remembered-shape pattern from surface.js): first visit
 * reserves the empty state, a filled account remembers its
 * real height for the next open. */
function activityShapeKey(name) {
  return `sg-activity-${name}-${window.innerWidth <= 760 ? 'm' : 'd'}`;
}
function reserveActivityShape(el, name, fallbackPx) {
  if (!el) return;
  let h = fallbackPx;
  try {
    const saved = Number(localStorage.getItem(activityShapeKey(name)));
    if (Number.isFinite(saved) && saved > 0) h = saved;
  } catch { /* private mode: empty-state reserve */ }
  el.style.minHeight = `${Math.min(640, Math.max(fallbackPx, h))}px`;
}
function settleActivityShape(el, name) {
  if (!el) return;
  el.style.minHeight = '';
  try {
    localStorage.setItem(activityShapeKey(name),
      String(Math.round(el.getBoundingClientRect().height)));
  } catch { /* shape lasts for this view only */ }
}

const liveSnapshots = new WeakMap();
const historyViews = new WeakMap();
const activeServerStates = new Set(['pending', 'running']);

function stateBadge(state) {
  const s = (state || 'unknown').toLowerCase();
  return `<span class="lib-kind">${escapeHtml(s)}</span>`;
}

function signedDownloadUrl(path) {
  // Backend returns "/api/artifacts/download?token=…"; apiBase already
  // ends in "/api", so strip it to get the backend origin first.
  return `${getApiBaseUrl().replace(/\/api$/, '')}${path}`;
}

export async function renderArtifactsTab(bodyEl) {
  bodyEl.innerHTML = `
    <section class="library">
      <h3 class="sr-only">Saved outputs</h3>
      <form class="artifact-filters" aria-label="Filter saved outputs">
        <label>Search saved outputs
          <input class="provider-key-input" type="search" name="query" maxlength="150">
        </label>
        <label>Type
          <select class="provider-key-input" name="type">
            <option value="">All types</option>
            <option value="doc">Documents</option>
            <option value="diagram">Diagrams</option>
            <option value="chart">Charts</option>
            <option value="code">Code files</option>
            <option value="html">HTML pages</option>
            <option value="design">Design systems</option>
            <option value="spec">Specs</option>
            <option value="sheet">Spreadsheets</option>
            <option value="slides">Slide decks</option>
            <option value="poster">Posters</option>
            <option value="react">React apps</option>
            <option value="figure">Figures</option>
          </select>
        </label>
        <label><input type="checkbox" name="content"> Include saved content</label>
        <button type="submit" class="btn-secondary" aria-label="Search saved outputs">Search</button>
        <button type="reset" class="btn-secondary">Clear filters</button>
        <button type="button" class="btn-secondary" data-refresh>Refresh list</button>
      </form>
      <div data-artifact-panel role="region" aria-label="Saved outputs"></div>
      <div class="runs-prune">
        <h4>Tidy up old saved outputs</h4>
        <p class="settings-hint">Deleting is permanent and asks first. Only outputs not updated for longer than this are removed.</p>
        <div class="runs-prune-row">
          <label for="pruneDays">Delete saved outputs not updated in</label>
          <input id="pruneDays" type="number" min="1" value="90" required aria-label="Days before old saved outputs are deleted" class="runs-prune-days">
          <span>days</span>
          <button type="button" class="btn-danger" id="pruneArtifacts">Delete old saved outputs</button>
        </div>
      </div>
    </section>`;
  const form = bodyEl.querySelector('.artifact-filters');
  let filters = {};
  const load = () => loadArtifacts(bodyEl, { paging: true, filters });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    filters = {
      query: form.elements.query.value.trim(), type: form.elements.type.value,
      searchContent: form.elements.content.checked,
    };
    void load();
  });
  form.addEventListener('reset', () => {
    filters = {};
    void load();
  });
  bodyEl.querySelector('[data-refresh]').addEventListener('click', load);
  // REF-9 (D-REF-17): pruning is artifact management, so it lives with
  // the canonical artifacts list — it moved here from the Runs tab.
  const artifactPanel = bodyEl.querySelector('[data-artifact-panel]');
  const artifactState = artifactList(artifactPanel);
  const retentionDays = bodyEl.querySelector('#pruneDays');
  artifactState.prune = bodyEl.querySelector('#pruneArtifacts');
  artifactState.prune.addEventListener('click', async () => {
    if (!retentionDays.reportValidity()) return;
    const days = retentionDays.valueAsNumber;
    const approved = await showConfirmDialog({
      title: 'Delete old saved outputs?',
      message: `Permanently delete your saved outputs that were last updated more than ${days} days ago?`,
      confirmLabel: 'Delete them',
    });
    if (!approved) return;
    void trackArtifactWrite(artifactPanel, artifactState, async () => {
      try {
        const data = await (await apiPost('/artifacts/retention/prune', { days })).json();
        if (!artifactPanel.isConnected) return;
        showToast({ type: 'info', title: `Deleted ${plural(data.deleted, 'saved output')} older than ${days} days` });
        await load();
      } catch (err) {
        if (artifactPanel.isConnected) showToast({ type: 'error', title: 'Could not delete old saved outputs', message: err?.message || String(err) });
      }
    });
  });
  await load();
}

// P3-74 (#55 K7): host resource strip beside the live run board —
// CPU / memory / disk / health, honest "unavailable" when unmeasured.
async function loadOpsStrip(bodyEl) {
  const strip = bodyEl.querySelector('#opsStrip');
  if (!strip) return;
  // P44-PERF: single-flight on the 15 s tick (slow links stacked
  // checks), and an identical rounded render is not repainted.
  if (strip.dataset.opsInFlight) return;
  strip.dataset.opsInFlight = '1';
  try {
    const d = await (await apiFetch('/ops/resources')).json();
    if (!strip.isConnected) return;
    const gb = (n) => (n == null ? 'unavailable' : `${(n / 1073741824).toFixed(1)} GB`);
    const pct = (n) => (n == null ? 'unavailable' : `${Number(n).toFixed(0)}%`);
    const cpu = d.cpu || {}; const mem = d.memory || {}; const disk = d.disk || {};
    // P14-UI7: plain first — load average and core count are
    // developer depth, kept in the tooltip one hover deeper.
    // FIX37-C: health itself was tooltip-only too, so a sick
    // computer looked the same as a healthy one without hover.
    // It now reads in the line, in plain words.
    const healthWord = { ok: 'good', healthy: 'good' }[d.health?.status]
      || d.health?.status || 'unknown';
    const html = `<p class="settings-hint" data-ops-strip title="Health ${escapeHtml(d.health?.status || 'unknown')}${cpu.load_1m != null ? ` · load ${escapeHtml(String(cpu.load_1m))}${cpu.cores ? ` / ${escapeHtml(String(cpu.cores))} cores` : ''}` : ''}">
      This computer · health ${escapeHtml(healthWord)} · processor ${escapeHtml(pct(cpu.used_percent))} busy
      · memory ${escapeHtml(pct(mem.used_percent))} used (${escapeHtml(gb(mem.available_bytes))} free)
      · storage ${escapeHtml(pct(disk.used_percent))} used (${escapeHtml(gb(disk.free_bytes))} free)</p>`;
    if (strip.dataset.opsHtml !== html) {
      strip.dataset.opsHtml = html;
      strip.innerHTML = html;
    }
  } catch {
    const html = '<p class="settings-hint">Computer resources unavailable.</p>';
    if (strip.isConnected && strip.dataset.opsHtml !== html) {
      strip.dataset.opsHtml = html;
      strip.innerHTML = html;
    }
  } finally {
    delete strip.dataset.opsInFlight;
  }
}

export function renderRunsTab(bodyEl) {
  liveSnapshots.get(bodyEl)?.dispose?.();
  // P7-UI-1: one panel per job, lists first, creation forms collapsed.
  bodyEl.innerHTML = `
    <section class="library">
      <p class="sr-only" id="runsLiveStatus" role="status"></p>
      <div class="sg-panel">
        <div class="sg-panel-head">
          <h3 class="sg-panel-title" id="liveRunsTitle">Live runs</h3>
          <div class="sg-panel-actions">
            <button type="button" class="btn-secondary btn-sm" id="runsRefresh" aria-label="Refresh runs">Refresh</button>
          </div>
        </div>
        <div id="liveRuns" role="region" aria-labelledby="liveRunsTitle"><p class="settings-hint" role="status">Loading what is running…</p></div>
        <div id="opsStrip" role="region" aria-label="Computer resources"><p class="settings-hint" role="status">Loading computer resources…</p></div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title" id="needsYouTitle">Needs you</h3></div>
        <div id="needsYou" role="region" aria-labelledby="needsYouTitle"><p class="settings-hint" role="status">Loading what needs you…</p></div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title" id="crewTitle">Crew runs</h3></div>
        <div id="crewRuns" role="region" aria-labelledby="crewTitle">
          <div data-crew-list></div>
          <div data-crew-detail></div>
          <details class="advanced-section" data-crew-create>
            <summary>Start a crew run</summary>
            <p class="settings-hint">Crew: one coding task split across helpers, each working in separate copies of your code, then merged back. Best for code in a repository below.</p>
            <form class="artifact-filters" aria-label="Start a crew run" data-crew-form>
              <label>Task
                <input type="text" name="task" id="crewTask" class="provider-key-input" maxlength="4000" required placeholder="e.g. Add a farewell helper">
              </label>
              <label>Code folder in your workspace
                <input type="text" name="repo" id="crewRepo" class="provider-key-input" maxlength="500" required placeholder="demo-repo">
              </label>
              <label>Sub-tasks, one per line
                <textarea name="subtasks" id="crewSubtasks" class="provider-key-input" rows="3" placeholder="Write the farewell helper&#10;Add a test for it"></textarea>
              </label>
              <label><input type="checkbox" name="keep"> Keep the helpers’ separate copies after merging</label>
              <button type="button" class="btn-secondary" id="crewSplit">Split with AI</button>
              <button type="submit" class="btn-primary" id="crewStart">Start crew run</button>
            </form>
            <p class="settings-hint" data-crew-status role="status"></p>
          </details>
        </div>
      </div>
      <details class="sg-panel sg-panel-collapse">
        <summary id="teamTitle">Start a team run</summary>
        <div id="teamRuns" role="region" aria-labelledby="teamTitle">
          <p class="settings-hint">Team: helpers plan, build and check a bigger job step by step (plan → build → check → fix). A safety scan runs first.</p>
          <form class="artifact-filters" aria-label="Start a team run" data-team-form>
            <label>Briefing
              <textarea name="briefing" id="teamBriefing" class="provider-key-input" rows="3" maxlength="8000" required placeholder="e.g. Add a farewell helper"></textarea>
            </label>
            <label>Team
              <select name="team" id="teamSelect" class="provider-key-input" aria-label="Team for the pipeline run">
                <option value="code">Code</option>
              </select>
            </label>
            <label>Most fix rounds
              <input type="number" name="fix_bound" id="teamFixBound" class="provider-key-input" min="1" max="10" value="3">
            </label>
            <label><input type="checkbox" name="persistent"> Persistent mode (keep going until the goal is met or you stop it)</label>
            <label>Evidence goals — persistent mode only, one per line
              <textarea name="criteria" id="teamCriteria" class="provider-key-input" rows="2" maxlength="4000" placeholder="e.g. Add helper -&gt; verify: test passes"></textarea>
            </label>
            <p class="settings-hint">Persistent mode needs a goal written as “Step -&gt; verify: check”.</p>
            <label><input type="checkbox" name="lookout_confirmed"> Proceed even if Lookout blocks this briefing</label>
            <button type="submit" class="btn-primary" id="teamStart">Start team run</button>
          </form>
          <p class="settings-hint" data-team-status role="status"></p>
          <div data-team-result></div>
        </div>
      </details>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title" id="historyTitle">Run history</h3></div>
        <form class="artifact-filters" aria-label="Filter run history" data-history-filter>
          <label>Search run title
            <input type="search" name="query" class="provider-key-input" maxlength="150">
          </label>
          <label>Task type
            <select name="kind" class="provider-key-input" aria-label="Filter run history by task type">
              <option value="">All task types</option>
              <option value="agent">Agent</option>
              <option value="code-agent">Code agent</option>
              <option value="team">Team</option>
              <option value="crew">Crew</option>
            </select>
          </label>
          <button type="submit" class="btn-secondary">Search runs</button>
          <button type="reset" class="btn-secondary">Clear search</button>
        </form>
        <div id="runHistory" role="region" aria-labelledby="historyTitle">
          <p class="settings-hint" role="status" data-history-status>Loading run history…</p>
          <button type="button" class="btn-secondary" data-history-retry hidden>Retry run history</button>
          <div data-history-results></div>
        </div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title" id="approachesTitle">Successful approaches</h3></div>
        <div id="runApproaches" role="region" aria-labelledby="approachesTitle">
          <p class="settings-hint">What worked on finished runs, searchable by task goal.</p>
          <form class="artifact-filters" aria-label="Find successful approaches" data-approaches-form>
            <label>Task goal
              <input type="search" name="goal" class="provider-key-input" maxlength="500" required placeholder="Add a greeting helper">
            </label>
            <button type="submit" class="btn-secondary">Find approaches</button>
          </form>
          <p class="settings-hint" data-approaches-guard role="status"></p>
          <div data-approaches-results></div>
        </div>
      </div>
      <div class="sg-panel">
        <div class="sg-panel-head"><h3 class="sg-panel-title" id="qualityTitle">Quality loop</h3></div>
        <div id="qualityLoop" role="region" aria-labelledby="qualityTitle"><p class="settings-hint">Quality checks load when you scroll here.</p></div>
      </div>
      <!-- P4-A4 (F-P2-33): the runs themselves first; the cross-links are a
           footer, not the top of the page. (F-P2-34): no tautologies — the
           destination is named once. -->
      <div class="runs-links">
        <span class="settings-hint">Also in:</span>
        <button type="button" class="btn-secondary" data-runs-link="artifacts">See saved outputs</button>
        <button type="button" class="btn-secondary" data-runs-link="media">See media jobs</button>
        <button type="button" class="btn-secondary" data-runs-link="workflows">See workflow runs</button>
      </div>
    </section>`;
  reserveActivityShape(bodyEl.querySelector('#liveRuns'), 'live',
    window.innerWidth <= 760 ? 37 : 19);
  reserveActivityShape(bodyEl.querySelector('#needsYou'), 'needs', 19);
  bodyEl.querySelector('#runsRefresh').addEventListener('click', () => loadAll(bodyEl));
  const history = { query: '', kind: '', offset: 0, controller: null, detailController: new AbortController() };
  historyViews.set(bodyEl, history);
  const historyRetry = bodyEl.querySelector('[data-history-retry]');
  historyRetry.addEventListener('click', () => {
    if (!history.controller) void loadHistory(bodyEl, historyRetry);
  });
  const filter = bodyEl.querySelector('[data-history-filter]');
  filter.addEventListener('submit', (event) => {
    event.preventDefault();
    history.query = filter.elements.query.value.trim();
    // SG-0092 (D-WS2-4): filter history by task type, composing with
    // the title search — both travel as query params to GET /runs.
    history.kind = filter.elements.kind.value;
    history.offset = 0;
    void loadHistory(bodyEl);
  });
  filter.addEventListener('reset', () => {
    history.query = '';
    history.kind = '';
    history.offset = 0;
    void loadHistory(bodyEl);
  });
  // Phase 3 P3-64: successful-approaches lookup + embedding-guard
  // warning. The guard fetch is best-effort — a failed fetch leaves
  // the line blank rather than blocking the lookup.
  const approachesForm = bodyEl.querySelector('[data-approaches-form]');
  const approachesGuard = bodyEl.querySelector('[data-approaches-guard]');
  const approachesResults = bodyEl.querySelector('[data-approaches-results]');
  void (async () => {
    try {
      const guard = await (await apiFetch('/memory/embedding-consistency')).json();
      if (guard?.status === 'model_changed' && guard?.message) {
        approachesGuard.textContent = `Memory search warning: ${guard.message}`;
      } else if (guard?.status === 'never_recorded') {
        approachesGuard.textContent = 'Memory search: no re-index recorded yet.';
      }
    } catch { /* guard is advisory; the lookup still works */ }
  })();
  // P32-UI25: sequenced + capped; a slow earlier search must not
  // overwrite a newer one, cut text says so, errors retry in place.
  let approachesSeq = 0;
  approachesResults.style.overflowWrap = 'anywhere';
  const cut = (text, max) => {
    const value = String(text || '');
    return escapeHtml(value.slice(0, max)) + (value.length > max ? '…' : '');
  };
  approachesForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const goalField = approachesForm.elements.goal;
    const goal = goalField.value.trim();
    if (!goal) {
      approachesResults.innerHTML = '<p class="settings-hint" role="status">Type a task goal first.</p>';
      goalField.focus();
      return;
    }
    const submit = approachesForm.querySelector('[type="submit"]');
    const seq = ++approachesSeq;
    submit.disabled = true;
    approachesResults.innerHTML = '<p class="settings-hint" role="status">Finding approaches…</p>';
    try {
      const data = await (await apiFetch(`/runs/approaches?goal=${encodeURIComponent(goal)}`)).json();
      if (seq !== approachesSeq) return;
      const list = Array.isArray(data?.approaches) ? data.approaches : [];
      const warning = data?.embedding_warning ? `<p class="settings-hint">Memory search warning: ${cut(data.embedding_warning, 500)}</p>` : '';
      const note = list.length > 20
        ? `<p class="settings-hint">Showing the first 20 of ${list.length} approaches.</p>` : '';
      approachesResults.innerHTML = warning + note + (list.length
        ? `<ol>${list.slice(0, 20).map((a) => `<li><strong>${cut(a.goal, 200)}</strong> — ${cut(a.what_worked, 300)}<br><span class="settings-hint">From run ${escapeHtml(String(a.source_run_id || ''))} · reused ${plural(Number(a.reuse_count) || 0, 'time')}${a.last_outcome ? ` · last outcome: ${escapeHtml(String(a.last_outcome))}` : ''}${a.needs_review ? ' · flagged for review' : ''}${a.reflector_note ? `<br>${cut(a.reflector_note, 300)}` : ''}</span><br><label class="settings-hint">Reuse on run <input type="text" class="provider-key-input" data-reuse-run="${escapeHtml(String(a.id || ''))}" placeholder="run id" maxlength="64"></label> <button type="button" class="btn-secondary btn-sm" data-reuse-approach="${escapeHtml(String(a.id || ''))}">Mark reused</button> <span role="status" data-reuse-status="${escapeHtml(String(a.id || ''))}"></span></li>`).join('')}</ol>`
        : '<p class="settings-hint">No similar approach found.</p>');
    } catch (err) {
      if (seq !== approachesSeq) return;
      approachesResults.innerHTML = `<p class="settings-hint" role="alert">Could not find approaches: ${escapeHtml(err?.message || String(err))}</p>`
        + '<button type="button" class="btn-secondary btn-sm" data-approaches-retry>Try again</button>';
      approachesResults.querySelector('[data-approaches-retry]')
        ?.addEventListener('click', () => approachesForm.requestSubmit());
    } finally {
      if (seq === approachesSeq) submit.disabled = false;
    }
  });
  approachesResults.addEventListener('click', async (event) => {
    const btn = event.target.closest('[data-reuse-approach]');
    if (!btn) return;
    const approachId = btn.dataset.reuseApproach;
    const runField = approachesResults.querySelector(`[data-reuse-run="${CSS.escape(approachId)}"]`);
    const runId = runField?.value.trim();
    const status = approachesResults.querySelector(`[data-reuse-status="${CSS.escape(approachId)}"]`);
    if (!runId) {
      if (status) status.textContent = 'Enter the run id to mark this approach reused on.';
      runField?.focus();
      return;
    }
    btn.disabled = true;
    try {
      await apiPost(`/runs/${encodeURIComponent(runId)}/reuse-approach`, { approach_id: approachId });
      if (status) status.textContent = `Marked reused on ${runId}; its outcome will update this approach.`;
      // P32-UI25: marking twice double-counts the reuse.
      btn.textContent = 'Already marked reused';
    } catch (err) {
      if (status) status.textContent = `Could not mark reused: ${err?.message || String(err)}`;
      btn.disabled = false;
    }
  });
  // REF-9 (D-REF-17): artifacts, media jobs, and workflow runs live
  // in exactly one place each — these are labelled links to those
  // homes, never second lists.
  bodyEl.querySelectorAll('[data-runs-link]').forEach((button) => {
    button.addEventListener('click', () => {
      const target = button.dataset.runsLink;
      import('../tabs/tabs.js').then((m) => {
        if (target === 'artifacts') m.showToolSection('work', 'artifacts');
        else if (target === 'media') m.showToolSection('create', 'media-track');
        else if (target === 'workflows') m.showToolSection('work', 'workflows');
      }).catch(() => {
        showToast({ type: 'error', title: 'Could not open that section', message: 'Try again in a moment.' });
      });
    });
  });
  // Phase 3 P3-16: crew runs — coordinator + workers in isolated git
  // worktrees. The crew list refreshes on the same 5 s poll as live
  // runs, so a crew started (here or elsewhere) shows its workers
  // appearing while it runs; an open crew detail refreshes while the
  // crew is running.
  initCrewView(bodyEl);
  // Phase 3 P3-65-F1: team-run start form (same surface as the crew
  // form, wired to POST /teams/pipeline).
  initTeamView(bodyEl);
  const snapshot = { runs: [], ready: false, error: '', controller: new AbortController() };
  liveSnapshots.set(bodyEl, snapshot);
  let animationFrame = 0;
  const stopListening = onJobsChange(() => {
    if (animationFrame) return;
    animationFrame = requestAnimationFrame(() => {
      animationFrame = 0;
      renderLive(bodyEl, snapshot);
    });
  });
  // P3-76: live push refresh; the 5s poll below is the fallback.
  const stopLive = onLiveEvent((event) => {
    if (!bodyEl.isConnected) return;
    if (event?.type === 'run_transition' || event?.type === 'run_created'
        || event?.type === 'approvals_changed') {
      void loadLive(bodyEl);
      void loadNeedsYou(bodyEl);
    }
  });
  const timer = window.setInterval(() => {
    if (!bodyEl.isConnected) snapshot.dispose();
    else if (!document.hidden && bodyEl.getClientRects().length) {
      void loadLive(bodyEl);
      void refreshOpenCrewDetail(bodyEl);
    }
  }, 5000);
  snapshot.dispose = () => {
    stopLive();
    window.clearInterval(timer);
    cancelAnimationFrame(animationFrame);
    stopListening();
    snapshot.controller.abort();
    history.controller?.abort();
    history.detailController.abort();
    crewViews.delete(bodyEl);
    teamViews.delete(bodyEl);
  };
  renderLive(bodyEl, snapshot);
  void loadOpsStrip(bodyEl);
  const opsTimer = window.setInterval(() => {
    if (!bodyEl.isConnected) window.clearInterval(opsTimer);
    else if (!document.hidden && bodyEl.getClientRects().length) void loadOpsStrip(bodyEl);
  }, 15000);
  void loadAll(bodyEl);
  // Phase 3 P3-63: the quality-loop panel (capability graph, datasets,
  // compare-models, measurements) lives in its own module; a failed
  // panel load never breaks the Runs tab.
  const qualityEl = bodyEl.querySelector('#qualityLoop');
  if (qualityEl) {
    const loadQuality = () => {
      qualityEl.innerHTML = '<p class="settings-hint" role="status">Loading the quality summary…</p>';
      import('./quality.js').then((m) => m.renderQualityPanel(qualityEl)).catch(() => {
        if (!qualityEl.isConnected) return;
        qualityEl.innerHTML = '<p class="settings-hint" role="alert">Quality loop could not load.</p>'
          + '<button type="button" class="btn-secondary btn-sm" data-quality-retry>Try again</button>';
        qualityEl.querySelector('[data-quality-retry]')?.addEventListener('click', loadQuality);
      });
    };
    // FIX7-SCREENS: the quality panel sits far below the fold and
    // fired 4 requests on every Activity open (12 total — slow on a
    // phone). Load it when it approaches the viewport instead; the
    // placeholder above reserves its place in plain words.
    if (typeof IntersectionObserver === 'function') {
      const watcher = new IntersectionObserver((entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        watcher.disconnect();
        if (qualityEl.isConnected) loadQuality();
      }, { rootMargin: '600px' });
      watcher.observe(qualityEl);
    } else {
      loadQuality();
    }
  }
  return snapshot.dispose;
}

async function loadAll(bodyEl) {
  await Promise.all([
    loadLive(bodyEl), loadNeedsYou(bodyEl), loadHistory(bodyEl),
    loadCrews(bodyEl),
  ]);
}

// ---------------------------------------------------------------------------
// Phase 3 P3-16: crew runs — coordinator + workers in isolated git
// worktrees (reference #6 orca, idea-level). The list + detail read the
// crew endpoints only; the merge is the coordinator run's transcript,
// rendered here chat-style (coordinator synthesis first, then one
// attributed message per worker). Worktrees are shown with their branch;
// after the merge they read "removed after merge" unless the crew kept
// them, and a removed worktree's diff still shows from the crew record.
// ---------------------------------------------------------------------------

const crewViews = new WeakMap();

function crewView(bodyEl) {
  let view = crewViews.get(bodyEl);
  if (!view) {
    view = { openId: null, openStatus: null, busy: false, intent: null };
    crewViews.set(bodyEl, view);
  }
  return view;
}

function crewStatusText(bodyEl, message) {
  const el = bodyEl.querySelector('[data-crew-status]');
  if (el) el.textContent = message || '';
}

function initCrewView(bodyEl) {
  const form = bodyEl.querySelector('[data-crew-form]');
  if (!form) return;
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void submitCrewRun(bodyEl, form);
  });
  bodyEl.querySelector('#crewSplit')?.addEventListener('click', () => {
    void splitCrewTask(bodyEl, form);
  });
  bodyEl.querySelector('[data-crew-list]')?.addEventListener('click', (event) => {
    const button = event.target.closest('[data-crew-open]');
    if (button) void openCrewDetail(bodyEl, button.dataset.crewOpen);
  });
  bodyEl.querySelector('[data-crew-detail]')?.addEventListener('click', (event) => {
    const review = event.target.closest('[data-crew-review]');
    if (review) {
      void submitCrewReview(bodyEl, review.dataset.crewReview,
        review.dataset.crewWorker);
      return;
    }
    const cancel = event.target.closest('[data-crew-cancel]');
    if (cancel) void cancelCrewRun(bodyEl, cancel.dataset.crewCancel);
  });
}

async function splitCrewTask(bodyEl, form) {
  const view = crewView(bodyEl);
  // P32-UI25: no guard meant a double-click spent twice, and the
  // late result overwrote sub-tasks typed while waiting.
  if (view.splitBusy || view.busy) return;
  const task = form.elements.task.value.trim();
  if (!task) {
    crewStatusText(bodyEl, 'Type a task first — the split needs something to split.');
    form.elements.task.focus();
    return;
  }
  const subtasksAtStart = form.elements.subtasks.value;
  const splitButton = bodyEl.querySelector('#crewSplit');
  view.splitBusy = true;
  if (splitButton) splitButton.disabled = true;
  crewStatusText(bodyEl, 'Asking the coordinator to split the task…');
  try {
    const data = await (await apiPost('/crew/decompose', { task })).json();
    const subtasks = Array.isArray(data.subtasks) ? data.subtasks : [];
    if (!subtasks.length) {
      crewStatusText(bodyEl, 'The model did not return a numbered list — type the sub-tasks yourself, one per line.');
      return;
    }
    if (form.elements.task.value.trim() !== task) {
      crewStatusText(bodyEl, 'The task changed while splitting, so that split was not used — split again when ready.');
      return;
    }
    if (form.elements.subtasks.value !== subtasksAtStart) {
      crewStatusText(bodyEl, `Split into ${plural(subtasks.length, 'sub-task')}, but kept your typed sub-tasks — clear them and split again to use the model's list.`);
      return;
    }
    form.elements.subtasks.value = subtasks.join('\n');
    crewStatusText(bodyEl, `Split into ${plural(subtasks.length, 'sub-task')} — edit them, then start the crew run.`);
  } catch (err) {
    crewStatusText(bodyEl, `Split failed: ${err?.message || err}`);
  } finally {
    view.splitBusy = false;
    if (splitButton) splitButton.disabled = false;
  }
}

async function submitCrewRun(bodyEl, form) {
  const view = crewView(bodyEl);
  if (view.busy) return;
  const task = form.elements.task.value.trim();
  const repo = form.elements.repo.value.trim();
  const subtasks = form.elements.subtasks.value.split('\n')
    .map((line) => line.trim()).filter(Boolean);
  if (!task || !repo) {
    crewStatusText(bodyEl, 'A crew run needs a task and a repo in the workspace.');
    form.elements[!task ? 'task' : 'repo'].focus();
    return;
  }
  // P32-AUTO-AGENT: one idempotency key per crew-start intent
  // (scoped to the exact form), kept while the outcome is
  // unknown so a lost response retried by hand returns the crew
  // that already started; rotated after a definitive answer.
  const scope = JSON.stringify([task, repo, subtasks,
    form.elements.keep.checked]);
  if (!view.intent || view.intent.scope !== scope) {
    view.intent = { scope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
  }
  view.busy = true;
  const crewStart = bodyEl.querySelector('#crewStart');
  const crewSplit = bodyEl.querySelector('#crewSplit');
  if (crewStart) crewStart.disabled = true;
  if (crewSplit) crewSplit.disabled = true;
  crewStatusText(bodyEl, 'Starting crew run — separate copies are made first, then the workers start…');
  try {
    const crew = await (await apiPost('/crew/runs', {
      task, repo, subtasks: subtasks.length ? subtasks : null,
      keep_worktrees: form.elements.keep.checked,
      idempotency_key: view.intent.key,
    })).json();
    view.intent = null;
    crewStatusText(bodyEl, crew.deduplicated
      ? `That crew already started (${crew.status}) — not started twice.`
      : `Crew ${crew.status === 'done' ? 'finished' : crew.status} — ${plural(crew.workers?.length || 0, 'worker')}.`);
    await loadCrews(bodyEl);
    // A deduplicated placeholder (crew still decomposing, no row
    // yet) carries a detail note instead of a loadable record.
    if (crew.id && !crew.detail) await openCrewDetail(bodyEl, crew.id);
  } catch (err) {
    // Network failure (status === 0): outcome unknown, keep
    // the intent key for the retry. A definitive HTTP answer
    // rotates it, so deliberately starting again still runs.
    if (err?.status !== 0) view.intent = null;
    crewStatusText(bodyEl, `Crew run failed: ${err?.message || err}`);
    showToast({ type: 'error', title: 'Crew run failed', message: err?.message || String(err) });
  } finally {
    view.busy = false;
    if (crewStart) crewStart.disabled = false;
    if (crewSplit) crewSplit.disabled = false;
  }
}

const teamViews = new WeakMap();

function teamView(bodyEl) {
  let view = teamViews.get(bodyEl);
  if (!view) {
    view = { busy: false };
    teamViews.set(bodyEl, view);
  }
  return view;
}

function teamStatusText(bodyEl, message) {
  const el = bodyEl.querySelector('[data-team-status]');
  if (el) el.textContent = message || '';
}

// P3-63-68-F1 (D-S1-1): one evidence-goal line → `{step, verify}`.
// Mirrors `behaviour_contract._parse_criterion` (`Step -> verify:
// check`, `→` accepted, `verify:`-only fallback) — a line that does
// not parse to a non-empty step AND a non-empty verify is skipped,
// never sent as a criterion with an empty check.
function parseTeamCriteria(text) {
  const criteria = [];
  let unparsedCriteria = 0;
  for (const raw of String(text || '').split('\n')) {
    const line = raw.trim().replace(/^[-*]\s+/, '');
    if (!line) continue;
    const match = line.match(/^(.*?)\s*(?:→|->)\s*verify\s*:\s*(.+)$/i)
      || line.match(/^(.*?)\s*verify\s*:\s*(.+)$/i);
    if (!match) { unparsedCriteria += 1; continue; }
    const step = match[1].trim();
    const verify = match[2].trim();
    if (step && verify) criteria.push({ step, verify });
    else unparsedCriteria += 1;
  }
  criteria.unparsedCriteria = unparsedCriteria;
  return criteria;
}

function initTeamView(bodyEl) {
  const form = bodyEl.querySelector('[data-team-form]');
  if (!form) return;
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void submitTeamRun(bodyEl, form);
  });
  // Populate the team select from GET /teams; the static "code"
  // option above stays as the fallback when teams are unavailable
  // (flag off) — the backend then reports the real error on submit.
  void (async () => {
    try {
      const teams = await (await apiGet('/teams')).json();
      const select = form.elements.team;
      if (!select || !Array.isArray(teams) || !teams.length) return;
      const current = select.value || 'code';
      select.innerHTML = teams.map((team) => `<option value="${escapeHtml(String(team?.id || ''))}">${escapeHtml(String(team?.name || team?.id || ''))}</option>`).join('');
      if (teams.some((team) => team?.id === current)) select.value = current;
    } catch { /* fallback option stands; submit reports the error */ }
  })();
}

async function submitTeamRun(bodyEl, form) {
  const view = teamView(bodyEl);
  if (view.busy) return;
  const briefing = form.elements.briefing.value.trim();
  if (!briefing) {
    teamStatusText(bodyEl, 'A team run needs a briefing — say what the team should do.');
    form.elements.briefing.focus();
    return;
  }
  // P3-63-68-F1 (D-S1-1): persistent mode needs at least one evidence
  // goal, so the form collects them in the P3-60 contract line format
  // (`Step -> verify: check`) and refuses — client-side, with the
  // format named — rather than sending a request the backend must
  // reject. A line with no `verify:` part is not a criterion: the
  // backend would score an empty verify as unmet forever.
  const persistent = form.elements.persistent.checked;
  let criteria = null;
  if (persistent) {
    criteria = parseTeamCriteria(form.elements.criteria.value);
    if (!criteria.length) {
      teamStatusText(bodyEl, 'Persistent mode needs at least one evidence goal — add a line like "Add the helper -> verify: the new test passes".');
      form.elements.criteria.focus();
      return;
    }
    // P32-UI25: lines that did not parse were silently dropped, so
    // the run judged fewer goals than the user wrote.
    if (criteria.unparsedCriteria) {
      teamStatusText(bodyEl, `${plural(criteria.unparsedCriteria, 'evidence-goal line')} were not used because they are not in "Step -> verify: check" form — fix or remove them, then start again.`);
      form.elements.criteria.focus();
      return;
    }
  }
  const fixBound = Number(form.elements.fix_bound.value);
  view.busy = true;
  const teamStart = bodyEl.querySelector('#teamStart');
  if (teamStart) teamStart.disabled = true;
  teamStatusText(bodyEl, 'Starting team run — Lookout scan first, then plan → spec → execute → verify → fix…');
  try {
    const summary = await (await apiPost('/teams/pipeline', {
      briefing,
      team_id: form.elements.team.value || 'code',
      fix_bound: Number.isFinite(fixBound) ? Math.min(10, Math.max(1, Math.trunc(fixBound))) : 3,
      persistent,
      ...(criteria ? { criteria } : {}),
      lookout_confirmed: form.elements.lookout_confirmed.checked,
    })).json();
    const verdicts = Array.isArray(summary.verdicts) ? summary.verdicts : [];
    teamStatusText(bodyEl, `Team run ${summary.status || 'finished'} — fix loop ${Number(summary.fix_iterations) || 0} of ${Number(summary.fix_bound) || 0}, ${plural(verdicts.length, 'verdict')}.`);
    const result = bodyEl.querySelector('[data-team-result]');
    if (result) {
      result.innerHTML = summary.run_id
        ? `<p class="settings-hint">Run ${escapeHtml(String(summary.run_id))} — find it in Run history below (kind: team) and open it for the team pipeline block, verdicts and goal artifact.</p>`
        : '';
    }
    // The new run is a normal run row (kind "team") — reload history
    // so it appears without a manual refresh.
    await loadHistory(bodyEl);
  } catch (err) {
    // A 409 is Lookout blocking the briefing: the detail carries the
    // scan, so tell the user what blocked it and how to proceed
    // explicitly instead of a bare failure.
    if (err?.status === 409) {
      const signals = Array.isArray(err?.detail?.lookout?.signals)
        ? err.detail.lookout.signals.map((s) => `${s?.pattern || s?.severity || 'blocked'}${s?.matched_text_redacted ? `: ${s.matched_text_redacted}` : ''}`).filter(Boolean).join('; ')
        : '';
      teamStatusText(bodyEl, `Lookout blocked this briefing${signals ? ` — ${signals}` : ''}. Tick "Proceed even if Lookout blocks this briefing" and start again to run it anyway.`);
    } else {
      teamStatusText(bodyEl, `Team run failed: ${err?.message || err}`);
      showToast({ type: 'error', title: 'Team run failed', message: err?.message || String(err) });
    }
  } finally {
    view.busy = false;
    if (teamStart) teamStart.disabled = false;
  }
}

async function loadCrews(bodyEl) {
  const list = bodyEl.querySelector('[data-crew-list]');
  if (!list) return;
  const view = crewView(bodyEl);
  const seq = (view.listSeq = (view.listSeq || 0) + 1);
  list.style.overflowWrap = 'anywhere';
  try {
    const data = await (await apiGet('/crew/runs?limit=20')).json();
    if (seq !== view.listSeq || !list.isConnected) return;
    const crews = Array.isArray(data.crews) ? data.crews : [];
    if (!crews.length) {
      list.innerHTML = '<p class="settings-hint">No crew runs yet.</p>';
      return;
    }
    const focusedId = list.contains(document.activeElement)
      ? document.activeElement.dataset?.crewOpen : null;
    list.innerHTML = (crews.length >= 20
      ? '<p class="settings-hint">Showing the 20 most recent crew runs.</p>' : '')
      + `<ul role="list">${crews.map((crew) => {
      const workers = Array.isArray(crew.workers) ? crew.workers : [];
      const done = workers.filter((w) => w.status === 'done').length;
      return `<li data-crew-item="${escapeHtml(crew.id)}">
        <button type="button" class="btn-secondary btn-sm" data-crew-open="${escapeHtml(crew.id)}">${escapeHtml(crew.task || 'Crew run')}</button>
        ${stateBadge(crew.status)} ${done}/${plural(workers.length, 'worker')} done
        ${crew.partial ? `<span class="settings-hint">partial — ${escapeHtml(crew.partial_reason || '')}</span>` : ''}
      </li>`;
    }).join('')}</ul>`;
    // Long unbroken task names must wrap inside the button, not
    // push the page sideways on phones (measured 794px at 375px).
    for (const btn of list.querySelectorAll('[data-crew-open]')) {
      btn.style.maxWidth = '100%';
      btn.style.whiteSpace = 'normal';
      btn.style.overflowWrap = 'anywhere';
      btn.style.textAlign = 'start';
    }
    if (focusedId) {
      list.querySelector(`[data-crew-open="${CSS.escape(focusedId)}"]`)?.focus();
    }
  } catch (err) {
    if (seq !== view.listSeq || !list.isConnected) return;
    list.innerHTML = `<p class="settings-hint" role="alert">Could not load crew runs: ${escapeHtml(err?.message || String(err))}</p>`
      + '<button type="button" class="btn-secondary btn-sm" data-crew-retry>Try again</button>';
    list.querySelector('[data-crew-retry]')?.addEventListener('click', () => void loadCrews(bodyEl));
  }
}

async function openCrewDetail(bodyEl, crewId) {
  const view = crewView(bodyEl);
  view.openId = crewId;
  await loadCrewDetail(bodyEl);
}

// P32-UI25: the 5s poll re-renders a running crew's detail, which
// wiped review notes being typed for an already-finished worker
// (and dropped focus). Capture drafts + focus, restore after.
function captureCrewDrafts(detail) {
  const drafts = new Map();
  let focusKey = null;
  for (const form of detail.querySelectorAll('[data-crew-review-form]')) {
    const workerId = form.closest('[data-crew-worker]')?.dataset.crewWorker;
    if (!workerId) continue;
    drafts.set(workerId, {
      file: form.elements.file.value,
      line: form.elements.line.value,
      comment: form.elements.comment.value,
      rerun: form.elements.rerun.checked,
    });
    if (form.contains(document.activeElement) && document.activeElement.name) {
      focusKey = [workerId, document.activeElement.name];
    }
  }
  return { drafts, focusKey };
}

function restoreCrewDrafts(detail, { drafts, focusKey }) {
  for (const [workerId, draft] of drafts) {
    const form = detail.querySelector(
      `[data-crew-worker="${CSS.escape(workerId)}"] [data-crew-review-form]`);
    if (!form) continue;
    // Only restore over the fresh defaults when the user had typed
    // something the re-render would otherwise lose.
    if (draft.comment || draft.rerun) {
      form.elements.file.value = draft.file;
      form.elements.line.value = draft.line;
      form.elements.comment.value = draft.comment;
      form.elements.rerun.checked = draft.rerun;
    }
  }
  if (focusKey) {
    const [workerId, name] = focusKey;
    detail.querySelector(
      `[data-crew-worker="${CSS.escape(workerId)}"] [data-crew-review-form] [name="${name}"]`)?.focus();
  }
}

async function loadCrewDetail(bodyEl) {
  const view = crewView(bodyEl);
  const detail = bodyEl.querySelector('[data-crew-detail]');
  if (!detail || !view.openId) return;
  const crewId = view.openId;
  const seq = (view.crewDetailSeq = (view.crewDetailSeq || 0) + 1);
  detail.style.overflowWrap = 'anywhere';
  view.crewDetailInFlight = (view.crewDetailInFlight || 0) + 1;
  try {
    // P44-PERF: conditional poll — an unchanged crew (the common
    // case between worker transitions) answers 304/0 B instead of
    // every worker's result + diff, and the render below is skipped
    // entirely, so review-note drafts and focus are never churned.
    // The ETag is per crew: opening another crew starts unconditional.
    const etag = view.crewEtagId === crewId ? view.crewEtag : null;
    const res = await apiFetch(`/crew/runs/${encodeURIComponent(crewId)}`, {
      headers: etag ? { 'X-Sangam-If-None-Match': etag } : {},
    });
    if (seq !== view.crewDetailSeq || view.openId !== crewId || !detail.isConnected) return;
    if (res.status === 304) return; // unchanged: keep the render
    view.crewEtag = res.headers.get('etag') || null;
    view.crewEtagId = crewId;
    const crew = await res.json();
    if (seq !== view.crewDetailSeq || view.openId !== crewId || !detail.isConnected) return;
    view.openStatus = crew.status;
    const captured = captureCrewDrafts(detail);
    detail.innerHTML = crewDetailHtml(crew);
    restoreCrewDrafts(detail, captured);
  } catch (err) {
    if (seq !== view.crewDetailSeq || view.openId !== crewId || !detail.isConnected) return;
    detail.innerHTML = `<p class="settings-hint" role="alert">Could not load the crew: ${escapeHtml(err?.message || String(err))}</p>`
      + '<button type="button" class="btn-secondary btn-sm" data-crew-detail-retry>Try again</button>';
    detail.querySelector('[data-crew-detail-retry]')
      ?.addEventListener('click', () => void loadCrewDetail(bodyEl));
  } finally {
    view.crewDetailInFlight -= 1;
  }
}

async function refreshOpenCrewDetail(bodyEl) {
  const view = crewViews.get(bodyEl);
  if (!view || !view.openId) return;
  // Only poll a crew that is still running — a finished crew's detail
  // is static, and re-rendering it would wipe a review form mid-type.
  if (view.openStatus !== 'running' && view.openStatus !== 'cancelling') return;
  // P44-PERF: single-flight — on a link slower than the 5 s tick,
  // polls stacked and each shipped the full crew payload. Explicit
  // loads (open, review, cancel) still run immediately.
  if (view.crewDetailInFlight) return;
  await loadCrewDetail(bodyEl);
}

function crewWorkerHtml(crew, worker) {
  const wt = worker.worktree || {};
  const cleanup = worker.cleanup || {};
  const worktreeLine = wt.path
    ? (cleanup.removed
      ? `${escapeHtml(wt.rel || wt.path)} — removed after merge`
      : `${escapeHtml(wt.rel || wt.path)} (branch ${escapeHtml(wt.branch || '')})`)
    : 'no separate copy';
  const diff = worker.diff || {};
  const files = Array.isArray(diff.files) ? diff.files : [];
  const notes = Array.isArray(worker.review_notes) ? worker.review_notes : [];
  const canReview = (worker.status === 'done' || worker.status === 'error') && files.length > 0;
  return `<li data-crew-worker="${escapeHtml(worker.id)}">
    <strong>Worker ${worker.index + 1} — ${escapeHtml(worker.subtask || '')}</strong>
    ${stateBadge(worker.status)}<br>
    <span class="settings-hint">Separate copy: ${worktreeLine}</span><br>
    <span class="settings-hint">Changed: ${files.length ? files.map((f) => escapeHtml(f)).join(', ') : 'no file changes'}</span>
    ${worker.result ? `<p>${escapeHtml(worker.result)}</p>` : ''}
    ${worker.error ? `<p class="settings-hint">Error: ${escapeHtml(worker.error)}</p>` : ''}
    ${notes.length ? `<p class="settings-hint">Review notes (${notes.length}): ${notes.map((n) => `${escapeHtml(n.file)}:${escapeHtml(String(n.line))}`).join(', ')}</p>` : ''}
    ${worker.reruns ? `<p class="settings-hint">Re-ran ${plural(worker.reruns, 'time')} after review notes.</p>` : ''}
    ${canReview ? `<form class="artifact-filters" aria-label="Review notes for worker ${worker.index + 1}" data-crew-review-form>
      <label>File
        <input type="text" name="file" class="provider-key-input" maxlength="500" required value="${escapeHtml(files[0])}">
      </label>
      <label>Line
        <input type="number" name="line" class="provider-key-input" min="1" required value="1">
      </label>
      <label>Note
        <input type="text" name="comment" class="provider-key-input" maxlength="2000" required placeholder="What should change on this line?">
      </label>
      <label><input type="checkbox" name="rerun"> Re-run this worker in its separate copy with the note</label>
      <button type="button" class="btn-secondary btn-sm" data-crew-review="${escapeHtml(crew.id)}" data-crew-worker="${escapeHtml(worker.id)}">Send review note</button>
    </form>` : ''}
  </li>`;
}

function crewDetailHtml(crew) {
  const workers = Array.isArray(crew.workers) ? crew.workers : [];
  const spent = `Tokens ${Number(crew.tokens || 0).toLocaleString()}`
    + (crew.token_budget > 0 ? ` of ${Number(crew.token_budget).toLocaleString()} budgeted` : '')
    + (Number(crew.cost_usd || 0) > 0 ? ` · $${Number(crew.cost_usd).toFixed(4)}` : '');
  return `<div data-crew-detail-body>
    <h4>Crew — ${escapeHtml(crew.task || '')}</h4>
    <p>${stateBadge(crew.status)} ${escapeHtml(crew.decomposition || '')} · ${escapeHtml(spent)}</p>
    ${crew.partial ? `<p class="settings-hint">Partial result — ${escapeHtml(crew.partial_reason || '')}</p>` : ''}
    ${crew.error ? `<p class="settings-hint">Error: ${escapeHtml(crew.error)}</p>` : ''}
    ${crew.synthesis ? `<h5>Coordinator merge</h5><p data-crew-synthesis>${escapeHtml(crew.synthesis)}</p>` : ''}
    <h5>Workers</h5>
    <ul role="list">${workers.map((w) => crewWorkerHtml(crew, w)).join('')}</ul>
    ${crew.status === 'running' || crew.status === 'cancelling'
      ? `<button type="button" class="btn-secondary" data-crew-cancel="${escapeHtml(crew.id)}">Cancel crew</button>` : ''}
  </div>`;
}

async function submitCrewReview(bodyEl, crewId, workerId) {
  const view = crewView(bodyEl);
  // P32-UI25: a double-click sent the note (and optional paid
  // worker re-run) twice.
  if (view.reviewBusy) return;
  const detail = bodyEl.querySelector('[data-crew-detail]');
  const form = detail?.querySelector(`[data-crew-worker="${workerId}"] [data-crew-review-form]`);
  if (!form) return;
  const file = form.elements.file.value.trim();
  const line = form.elements.line.valueAsNumber;
  const comment = form.elements.comment.value.trim();
  if (!file || !Number.isFinite(line) || line < 1 || !comment) {
    crewStatusText(bodyEl, 'A review note needs a file, a line number, and a note.');
    form.elements[!file ? 'file' : (!Number.isFinite(line) || line < 1) ? 'line' : 'comment'].focus();
    return;
  }
  // P33-AUTO-AGENT: one idempotency key per review intent
  // (scoped to the exact note), kept while the outcome is
  // unknown (network failure, status 0) so a retry returns the
  // original outcome instead of appending/rerunning twice.
  const reviewScope = JSON.stringify([crewId, workerId, file, line, comment, form.elements.rerun.checked]);
  if (!view.reviewIntent || view.reviewIntent.scope !== reviewScope) {
    view.reviewIntent = { scope: reviewScope, key: globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
  }
  view.reviewBusy = true;
  const button = form.querySelector('[data-crew-review]');
  if (button) button.disabled = true;
  crewStatusText(bodyEl, 'Sending review note…');
  try {
    const data = await (await apiPost(`/crew/runs/${encodeURIComponent(crewId)}/review-notes`, {
      worker_id: workerId,
      notes: [{ file, line, comment }],
      rerun: form.elements.rerun.checked,
      idempotency_key: view.reviewIntent.key,
    })).json();
    view.reviewIntent = null;
    const kept = (data.kept || []).length;
    const rejected = (data.rejected || []).length;
    crewStatusText(bodyEl, data.deduplicated
      ? 'Review note already landed — not added or run again.'
      : `Review note: ${kept} kept, ${rejected} rejected${data.reran ? ' — worker re-ran in its separate copy.' : '.'}`);
    if (rejected) {
      showToast({ type: 'info', title: 'Review note rejected', message: 'The line is not a changed line in the worker diff.' });
    }
    await loadCrewDetail(bodyEl);
    detail?.querySelector(
      `[data-crew-worker="${CSS.escape(workerId)}"] [data-crew-review]`)?.focus();
  } catch (err) {
    if (err?.status && err.status !== 0) view.reviewIntent = null;
    crewStatusText(bodyEl, `Review note failed: ${err?.message || err}`);
    showToast({ type: 'error', title: 'Review note failed', message: err?.message || String(err) });
    if (button) { button.disabled = false; button.focus(); }
  } finally {
    view.reviewBusy = false;
  }
}

async function cancelCrewRun(bodyEl, crewId) {
  const view = crewView(bodyEl);
  if (view.cancelBusy) return;
  const approved = await showConfirmDialog({
    title: 'Cancel this crew run?',
    message: 'Workers that have not started will not start. Work already done stays in the crew record.',
    confirmLabel: 'Cancel crew',
  });
  if (!approved) return;
  view.cancelBusy = true;
  const button = bodyEl.querySelector('[data-crew-cancel]');
  if (button) button.disabled = true;
  try {
    await apiPost(`/crew/runs/${encodeURIComponent(crewId)}/cancel`, {});
    crewStatusText(bodyEl, 'Crew cancelling — no further workers will start.');
    await loadCrewDetail(bodyEl);
    await loadCrews(bodyEl);
  } catch (err) {
    crewStatusText(bodyEl, `Cancel failed: ${err?.message || err}`);
    if (button) button.disabled = false;
  } finally {
    view.cancelBusy = false;
  }
}

// P3-3 permission inbox: durable AgentApproval rows for runs that
// asked for a decision. The inbox survives a restart (the rows live
// in the database, not the in-memory tray); deciding wakes the live
// gate when the run still waits, and is recorded durably when it
// does not. Rows with no run link are never listed — they cannot be
// attributed to this account.
const needsYouState = new WeakMap();

/** P51-PERF-MOBILE: single-flight + conditional. Live events used to
 * stack overlapping inbox fetches, each shipping every pending
 * approval's args summary; now one request flies, a refresh asked
 * for mid-flight replays exactly once after it (a decide's refresh
 * is never dropped), and an unchanged inbox answers 304/0 B with
 * the render — focus and button state included — left untouched. */
async function loadNeedsYou(bodyEl) {
  let state = needsYouState.get(bodyEl);
  if (!state) { state = { etag: null, inFlight: null, replay: false }; needsYouState.set(bodyEl, state); }
  if (state.inFlight) { state.replay = true; return state.inFlight; }
  state.inFlight = (async () => {
    try {
      do {
        state.replay = false;
        await loadNeedsYouOnce(bodyEl, state);
      } while (state.replay);
    } finally {
      state.inFlight = null;
    }
  })();
  return state.inFlight;
}

async function loadNeedsYouOnce(bodyEl, state) {
  const wrap = bodyEl.querySelector('#needsYou');
  if (!wrap) return;
  wrap.style.overflowWrap = 'anywhere';
  try {
    const res = await apiFetch('/approvals/pending', {
      headers: state.etag ? { 'X-Sangam-If-None-Match': state.etag } : {},
    });
    if (!wrap.isConnected) return;
    if (res.status === 304) return; // unchanged: keep the render
    const data = await res.json();
    if (!wrap.isConnected) return;
    state.etag = res.headers.get('etag') || state.etag;
    const approvals = Array.isArray(data.approvals) ? data.approvals : [];
    if (!approvals.length) {
      wrap.innerHTML = '<p class="settings-hint">Nothing needs your decision right now.</p>';
      settleActivityShape(wrap, 'needs');
      return;
    }
    const focusedId = wrap.contains(document.activeElement)
      ? document.activeElement.dataset?.approve : null;
    const cutArgs = (text) => {
      const value = String(text || '');
      return escapeHtml(value.slice(0, 300)) + (value.length > 300 ? '…' : '');
    };
    wrap.innerHTML = (approvals.length > 20
      ? `<p class="settings-hint">Showing the first 20 of ${approvals.length} decisions waiting.</p>` : '')
      + `<ul role="list">${approvals.slice(0, 20).map((a) => `
      <li role="listitem">
        <strong>${escapeHtml(a.tool || 'Approval')}</strong>
        ${a.run_title ? ` · run “${escapeHtml(a.run_title)}”` : ''}
        ${a.args_summary ? `<br><span class="settings-hint">${cutArgs(a.args_summary)}</span>` : ''}
        <button type="button" class="btn-primary btn-sm" data-approve="${escapeHtml(a.id)}" data-approved="true">Allow</button>
        <button type="button" class="btn-secondary btn-sm" data-approve="${escapeHtml(a.id)}" data-approved="false">Deny</button>
      </li>`).join('')}</ul>`;
    settleActivityShape(wrap, 'needs');
    if (focusedId) {
      wrap.querySelector(`[data-approve="${CSS.escape(focusedId)}"]`)?.focus();
    }
    for (const button of wrap.querySelectorAll('[data-approve]')) {
      button.addEventListener('click', async () => {
        const approved = button.dataset.approved === 'true';
        // P32-UI25: disabling only the clicked button left its pair
        // live — Allow then Deny could both fire contradictory
        // decisions for the same approval.
        const pair = [...wrap.querySelectorAll(
          `[data-approve="${CSS.escape(button.dataset.approve)}"]`)];
        pair.forEach((b) => { b.disabled = true; });
        try {
          const res = await apiPost(`/approvals/${encodeURIComponent(button.dataset.approve)}/decide`, { approved });
          const data = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
          showToast({ type: 'success', title: approved ? 'Allowed' : 'Denied', message: data.live_run_woken ? 'The waiting run was woken.' : 'Recorded — the run is gone, so nothing was woken.' });
          await loadNeedsYou(bodyEl);
          if (!wrap.contains(document.activeElement)) {
            wrap.querySelector('[data-approve]')?.focus();
          }
        } catch (err) {
          showToast({ type: 'error', title: 'Could not record the decision', message: err?.message || String(err) });
          pair.forEach((b) => { b.disabled = false; });
          button.focus();
        }
      });
    }
  } catch (error) {
    if (!wrap.isConnected) return;
    // The error render replaces the list, so the held ETag no longer
    // describes what is on screen: the retry must fetch in full.
    state.etag = null;
    wrap.innerHTML = `<p class="settings-hint" role="alert">Could not load approvals: ${escapeHtml(error?.message || error)}</p>`
      + '<button type="button" class="btn-secondary btn-sm" data-needs-retry>Try again</button>';
    settleActivityShape(wrap, 'needs');
    wrap.querySelector('[data-needs-retry]')
      ?.addEventListener('click', () => void loadNeedsYou(bodyEl));
  }
}

// P3-3 resumable runs: an interrupted / failed run is re-issued as a
// NEW run (the old run keeps its checkpointed steps and terminal
// status — resume never mutates it back to live, and never claims to
// continue mid-loop). The client holds the SSE stream open while the
// new run executes; progress shows in Live runs above.
// P33-AUTO-AGENT: one idempotency key per resume intent, kept
// while the outcome is unknown so a lost stream retried by hand
// re-shows the resumed run instead of starting another.
const resumeIntents = new Map();

async function resumeRun(bodyEl, runId, button) {
  button.disabled = true;
  const label = button.textContent;
  button.textContent = 'Resuming…';
  try {
    const res = await apiPost(`/runs/${encodeURIComponent(runId)}/resume`, {});
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(plainApiMessage(res.status, payload.detail));
    const { kind, task, agent_name: agentName, model } = payload;
    let url;
    let body;
    if (kind === 'code-agent') {
      url = '/code-agent/run';
      body = { task, model: model || undefined, resumed_from: runId };
    } else if (kind === 'agent') {
      const agents = await (await apiFetch('/agents')).json();
      const agent = (Array.isArray(agents) ? agents : []).find((a) => a.name === agentName);
      if (!agent) throw new Error(`Agent “${agentName}” no longer exists — start a fresh run instead.`);
      url = `/agents/${encodeURIComponent(agent.id)}/run`;
      body = { task, model: model || undefined, resumed_from: runId };
    } else {
      showToast({ type: 'info', title: 'This run cannot be resumed here', message: payload.note || 'Start a fresh run instead.' });
      return;
    }
    const resumeScope = JSON.stringify([runId, task]);
    if (!resumeIntents.get(runId) || resumeIntents.get(runId).scope !== resumeScope) {
      resumeIntents.set(runId, { scope: resumeScope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` });
    }
    body.idempotency_key = resumeIntents.get(runId).key;
    const stream = await apiFetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    });
    if (!stream.ok) throw new Error(plainApiMessage(stream.status));
    let failure = '';
    let completed = false;
    for await (const { data } of parseSSE(stream.body)) {
      if (!data) continue;
      const step = JSON.parse(data);
      if (step.kind === 'end') { resumeIntents.delete(runId); break; }
      if (step.kind === 'answer' || step.kind === 'done') completed = true;
      if (step.kind === 'error') failure = step.content || 'The resumed run failed.';
    }
    if (completed) showToast({ type: 'success', title: 'Resumed run finished' });
    else showToast({ type: 'error', title: 'Resumed run did not finish', message: failure || 'The stream ended early.' });
    await loadHistory(bodyEl);
  } catch (err) {
    if (err?.status && err.status !== 0) resumeIntents.delete(runId);
    showToast({ type: 'error', title: 'Could not resume run', message: err?.message || String(err) });
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

async function cancelRun(bodyEl, runId, button) {
  button.disabled = true;
  try {
    const res = await apiPost(`/runs/${encodeURIComponent(runId)}/cancel`, {});
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
    showToast({ type: 'info', title: 'Run cancelled' });
    await loadHistory(bodyEl);
  } catch (err) {
    showToast({ type: 'error', title: 'Could not cancel run', message: err?.message || String(err) });
    button.disabled = false;
  }
}

function listHtml(items, emptyText, row) {
  if (!items.length) return `<p class="settings-hint">${escapeHtml(emptyText)}</p>`;
  return `<ul role="list">${items.map((item) => `<li role="listitem">${row(item)}</li>`).join('')}</ul>`;
}

async function loadLive(bodyEl) {
  let snapshot = liveSnapshots.get(bodyEl);
  if (!snapshot) {
    snapshot = { runs: [], ready: false, error: '', controller: new AbortController() };
    liveSnapshots.set(bodyEl, snapshot);
  }
  if (snapshot.request) return snapshot.request;
  snapshot.request = refreshLive(bodyEl, snapshot).finally(() => { snapshot.request = null; });
  return snapshot.request;
}

async function refreshLive(bodyEl, snapshot) {
  try {
    // P41-PERF: conditional poll — unchanged live list is 304/0 B.
    const res = await apiFetch('/runs/live?active_only=true', {
      signal: snapshot.controller.signal,
      headers: snapshot.etag ? { 'X-Sangam-If-None-Match': snapshot.etag } : {},
    });
    if (res.status === 304) { renderLive(bodyEl, snapshot); return; }
    snapshot.etag = res.headers.get('etag') || snapshot.etag;
    const data = await res.json();
    if (!Array.isArray(data.runs)) throw new Error('Invalid live runs response.');
    snapshot.ready = true;
    snapshot.runs = data.runs.filter((run) => activeServerStates.has(run.state) || run.browser_running || run.browser_paused);
    snapshot.error = '';
  } catch (err) {
    if (snapshot.controller.signal.aborted) return;
    snapshot.error = String(err?.message || err);
  }
  renderLive(bodyEl, snapshot);
}

// SG-0033: Runs poll announcements. The 5s poll refreshes the
// live list, but a screen-reader user hears nothing when a run
// finishes: the live endpoint only returns non-terminal records
// (active_only=true), so a run reaching a terminal state simply
// disappears from the next poll, and the poll response carries no
// terminal status for it. renderLive diffs the rendered list against
// the previous one and announces each transition once, in the tab's
// persistent sr-only #runsLiveStatus region (mirroring media.js
// announceJobOutcome / #mjCreateStatus and Design's
// #dsRunStatus) plus a toast — never from a bare list refresh, which
// returns the same list and announces nothing. The first render seeds
// the previous list silently: runs already live before the tab opened
// are not transitions. Only the region's text changes, so focus is
// never moved. Announced, once each:
// - a still-live run moving to needs-you ("needs attention");
// - a local job leaving the live list: its literal terminal status
//   (done / failed / stopped) is read from the jobs store, no fetch;
// - a server run leaving the live list: one GET /runs/{id} lookup
//   resolves its literal durable status; a run with no durable row
//   (e.g. a RunStore-only security run) falls back to the
//   disappearance itself — the live endpoint drops only terminal
//   records and ended browser runs, so a requested cancel means
//   cancelled, otherwise finished. New runs appearing and
//   pending→running progress are deliberately silent.
const TERMINAL_LOCAL_STATUSES = new Set(['done', 'failed', 'stopped']);

function announceRunOutcome(bodyEl, title, key, statusText, toastType, toastTitle) {
  const region = bodyEl.querySelector('#runsLiveStatus');
  const text = `Run ${title} (${key}) ${statusText}.`;
  if (region) region.textContent = text;
  showToast({ type: toastType, title: toastTitle, message: text });
}

async function resolveServerTerminal(bodyEl, snapshot, key, title, browserCancelRequested) {
  let statusText = null;
  try {
    const run = await (await apiFetch(`/runs/${encodeURIComponent(key)}`, { signal: snapshot.controller.signal })).json();
    if (typeof run?.status === 'string' && run.status) statusText = run.status;
  } catch { /* fall through to the disappearance fallback below */ }
  if (!bodyEl.isConnected || liveSnapshots.get(bodyEl) !== snapshot) return;
  if (statusText) {
    announceRunOutcome(bodyEl, title, key, statusText,
      statusText === 'failed' ? 'error' : 'success',
      statusText === 'failed' ? 'Run failed' : 'Run finished');
  } else if (browserCancelRequested) {
    announceRunOutcome(bodyEl, title, key, 'cancelled', 'info', 'Browser run cancelled');
  } else {
    announceRunOutcome(bodyEl, title, key, 'finished', 'success', 'Run finished');
  }
}

function diffLiveRuns(bodyEl, snapshot, runs) {
  const current = new Map();
  for (const run of runs) {
    const key = run.run_id || run.id;
    if (!key) continue;
    current.set(key, {
      title: run.title || run.kind || 'Run',
      state: run.state,
      browserCancelRequested: Boolean(run.browser_cancel_requested),
    });
  }
  const previous = snapshot.prevLive;
  if (!previous) { snapshot.prevLive = current; return; }
  snapshot.announcedTerminal ??= new Set();
  for (const [key, prev] of previous) {
    const now = current.get(key);
    if (now) {
      // Still live: only a move to needs-you is announcement-worthy
      // (it needs the user); pending→running progress is not.
      if (now.state === 'needs-you' && prev.state !== 'needs-you') {
        announceRunOutcome(bodyEl, now.title, key, 'needs attention', 'info', 'Run needs attention');
      }
      continue;
    }
    if (snapshot.announcedTerminal.has(key)) continue;
    snapshot.announcedTerminal.add(key);
    // A local job that finished stays in the jobs store with its
    // literal terminal status — no fetch needed.
    const local = getJobs().find((job) => job.id === key);
    if (local && TERMINAL_LOCAL_STATUSES.has(local.status)) {
      announceRunOutcome(bodyEl, prev.title, key, local.status,
        local.status === 'failed' ? 'error' : local.status === 'done' ? 'success' : 'info',
        local.status === 'failed' ? 'Run failed' : local.status === 'done' ? 'Run finished' : 'Run stopped');
      continue;
    }
    if (local) continue; // Local job left the live list without a
    // terminal status in the store: nothing honest to name.
    void resolveServerTerminal(bodyEl, snapshot, key, prev.title, prev.browserCancelRequested);
  }
  snapshot.prevLive = current;
}

function renderLive(bodyEl, snapshot) {
  if (!bodyEl.isConnected || snapshot.controller.signal.aborted || liveSnapshots.get(bodyEl) !== snapshot) return;
  const wrap = bodyEl.querySelector('#liveRuns');
  if (!wrap) return;
  const local = getActiveJobs().map((job) => ({ ...job, state: job.status, cost_usd: job.cost }));
  const runs = [...local, ...snapshot.runs];
  // SG-0033: announce live-run transitions once (see diffLiveRuns).
  diffLiveRuns(bodyEl, snapshot, runs);
  const renderRun = (run) => {
    const title = escapeHtml(run.title || run.kind || 'Run');
    const progress = Number(run.progress);
    // SG-0654: a security run is already terminal (succeeded) before
    // browsing starts, so a browser run in flight is shown by its
    // browser_running flag, not its state. Mode word only, never an
    // action, URL, or typed/extracted text. The screenshot refreshes
    // via the existing 5s poll — no new timer.
    const liveBadge = run.browser_running
      ? ` <span class="lib-kind" role="status">Live — browser running${run.browser_mode ? ` (${escapeHtml(run.browser_mode)})` : ''}</span>` : '';
    // SG-0654 (D-BR-4): per-action progress from the driver's progress
    // file, via the runs/live enrichment — step count + action kind
    // only, never a URL or typed/extracted text.
    const liveProgress = run.browser_running && run.browser_progress
      && Number.isFinite(Number(run.browser_progress.completed))
      && Number.isFinite(Number(run.browser_progress.total))
      ? ` <span class="settings-hint">Step ${Number(run.browser_progress.completed)}/${Number(run.browser_progress.total)}: ${escapeHtml(String(run.browser_progress.action || ''))}</span>` : '';
    const liveShot = run.browser_running && run.browser_latest_screenshot
      ? ` <img src="${getApiBaseUrl()}/security/runs/${encodeURIComponent(run.run_id)}/browser/screenshots/${encodeURIComponent(run.browser_latest_screenshot)}?v=${encodeURIComponent(run.updated_at || '')}" alt="Live browser view">` : '';
    // SG-0655: Cancel is offered only for a server record with a
    // browser run in flight (run_id + browser_running); local jobs
    // from getActiveJobs() have neither and never get one. Once a
    // cancel has been requested the button is disabled and reads
    // "Cancelling…" until the next poll drops the row.
    const cancelButton = run.browser_running && run.run_id
      ? ` <button type="button" class="btn-secondary btn-sm" data-browser-cancel="${escapeHtml(run.run_id)}" aria-label="Cancel browser run ${title}"${run.browser_cancel_requested ? ' disabled' : ''}>${run.browser_cancel_requested ? 'Cancelling…' : 'Cancel browser run'}</button>` : '';
    // SG-0655 (D-BR2-4): Pause is offered for the same in-flight
    // server records as Cancel (no confirm — pausing is reversible
    // via Resume). Once requested it disables to "Pausing…" until
    // the next poll reports the run paused. A paused run shows its
    // remaining count with Resume + Abandon.
    const pauseButton = run.browser_running && run.run_id
      ? ` <button type="button" class="btn-secondary btn-sm" data-browser-pause="${escapeHtml(run.run_id)}" aria-label="Pause browser run ${title}"${run.browser_pause_requested ? ' disabled' : ''}>${run.browser_pause_requested ? 'Pausing…' : 'Pause browser run'}</button>` : '';
    const pausedLine = run.browser_paused && run.run_id
      ? ` <span class="lib-kind" role="status">Paused — ${Number(run.browser_paused_remaining) || 0} action${Number(run.browser_paused_remaining) === 1 ? '' : 's'} left</span> <button type="button" class="btn-secondary btn-sm" data-browser-resume="${escapeHtml(run.run_id)}" aria-label="Resume browser run ${title}">Resume browser run</button> <button type="button" class="btn-secondary btn-sm" data-browser-abandon="${escapeHtml(run.run_id)}" aria-label="Abandon paused run: browser run ${title}">Abandon paused run</button>` : '';
    // SG-0652 (D-BR2-3): downloads for this run, listed inline from
    // the owner-checked list endpoint (same-origin links, never a
    // server path). Offered while the run is in flight or paused;
    // the Security page runs list is the durable home.
    const downloadsToggle = (run.browser_running || run.browser_paused) && run.run_id
      ? ` <button type="button" class="btn-secondary btn-sm" data-browser-downloads-toggle="${escapeHtml(run.run_id)}" aria-expanded="false" aria-controls="browser-downloads-${escapeHtml(run.run_id)}" aria-label="Show browser downloads for ${title}">Browser downloads</button><div data-browser-downloads="${escapeHtml(run.run_id)}" id="browser-downloads-${escapeHtml(run.run_id)}" role="region" aria-label="Browser downloads for ${title}" hidden></div>` : '';
    return `${title} ${stateBadge(run.state === 'needs-you' ? 'needs attention' : run.state)}
      · ${escapeHtml(run.kind || 'run')}${run.tokens > 0 ? ` · ${Number(run.tokens).toLocaleString()} tokens` : ''}
      ${run.cost_usd > 0 ? ` · $${Number(run.cost_usd).toFixed(4)}` : ''}
      ${progress > 0 && progress <= 1 ? ` <progress max="1" value="${progress}" aria-label="Progress for ${title}"></progress>` : ''}${liveBadge}${liveProgress}${liveShot}${cancelButton}${pauseButton}${pausedLine}${downloadsToggle}`;
  };
  let html = '';
  if (snapshot.error) html += `<p class="settings-hint" role="status">Could not refresh server runs: ${escapeHtml(snapshot.error)}</p>`;
  if (runs.length) html += listHtml(runs, '', renderRun);
  else if (snapshot.ready && !snapshot.error) html += '<p class="settings-hint">No live runs right now. Finished runs are in Run history below.</p>';
  else if (!snapshot.error) html += '<p class="settings-hint" role="status">Loading…</p>';
  if (html === snapshot.html) return;
  snapshot.html = html;
  wrap.dataset.empty = String(snapshot.ready && !snapshot.error && !runs.length);
  // SG-0655: the innerHTML wipe drops focus; remember a focused
  // browser control (Cancel / Pause / Resume / Abandon / Downloads
  // toggle, by run id) so it can be restored below, copying the
  // SG-0033 media-job / loadHistory focus-restore pattern.
  const focusedBrowser = (() => {
    const el = document.activeElement;
    if (!el || !wrap.contains(el)) return null;
    for (const [key, attr] of [['browserCancel', 'data-browser-cancel'], ['browserPause', 'data-browser-pause'], ['browserResume', 'data-browser-resume'], ['browserAbandon', 'data-browser-abandon'], ['browserDownloadsToggle', 'data-browser-downloads-toggle']]) {
      if (el.dataset?.[key]) return { attr, value: el.dataset[key] };
    }
    return null;
  })();
  wrap.innerHTML = html;
  if (snapshot.ready || snapshot.error) settleActivityShape(wrap, 'live');
  attachBrowserCancelButtons(wrap);
  attachBrowserPauseButtons(wrap);
  attachBrowserResumeButtons(wrap);
  attachBrowserDownloadsToggles(wrap);
  if (focusedBrowser && document.activeElement === document.body) {
    const same = wrap.querySelector(`[${focusedBrowser.attr}="${CSS.escape(focusedBrowser.value)}"]`);
    if (same && !same.disabled) same.focus({ preventScroll: true });
    else {
      // The row is gone, or its button is now disabled ("Cancelling…"
      // / "Pausing…" — a disabled button cannot take focus): fall
      // back to the next enabled Cancel button, then to the stable
      // Refresh control.
      const next = wrap.querySelector('[data-browser-cancel]:not([disabled])');
      if (next) next.focus({ preventScroll: true });
      else bodyEl.querySelector('#runsRefresh')?.focus({ preventScroll: true });
    }
  }
}

// SG-0655: Cancel buttons are rendered as HTML strings by renderRun
// (like the artifact [data-art-delete] buttons), so listeners are
// attached after each innerHTML render. Confirm → POST the cancel
// endpoint → toast; the next 5s poll removes the badge/button — no
// manual DOM surgery.
function attachBrowserCancelButtons(wrap) {
  for (const button of wrap.querySelectorAll('[data-browser-cancel]')) {
    button.addEventListener('click', async () => {
      const runId = button.dataset.browserCancel;
      if (!runId) return;
      const approvedCancel = await showConfirmDialog({
        title: 'Stop this browser run?',
        message: 'Stop this browser run after the current action? Partial results and screenshots will be kept.',
        confirmLabel: 'Stop run',
      });
      if (!approvedCancel) return;
      try {
        const data = await (await apiPost(`/security/runs/${encodeURIComponent(runId)}/browser/cancel`, {})).json();
        if (!wrap.isConnected) return;
        if (data.cancelled_requested) showToast({ type: 'info', title: 'Browser run cancel requested — stopping after the current action' });
        else showToast({ type: 'info', title: 'Browser run already finished' });
      } catch (err) {
        if (wrap.isConnected) showToast({ type: 'error', title: 'Could not cancel browser run', message: err?.message || String(err) });
      }
    });
  }
}

// SG-0655 (D-BR2-4): Pause buttons, same attach-after-render pattern
// as Cancel. No confirm — pausing is reversible via Resume. The next
// 5s poll shows the "Paused — N actions left" line with Resume.
function attachBrowserPauseButtons(wrap) {
  for (const button of wrap.querySelectorAll('[data-browser-pause]')) {
    button.addEventListener('click', async () => {
      const runId = button.dataset.browserPause;
      if (!runId) return;
      try {
        const data = await (await apiPost(`/security/runs/${encodeURIComponent(runId)}/browser/pause`, {})).json();
        if (!wrap.isConnected) return;
        if (data.pause_requested) showToast({ type: 'info', title: 'Browser run pause requested — stopping after the current action' });
        else showToast({ type: 'info', title: 'Browser run already finished' });
      } catch (err) {
        if (wrap.isConnected) showToast({ type: 'error', title: 'Could not pause browser run', message: err?.message || String(err) });
      }
    });
  }
}

// SG-0655 (D-BR2-4): Resume + Abandon for a paused run. Resume
// posts an empty body (the server holds the remaining plan); Abandon
// confirms first, then posts {"abandon": true} — the remaining
// actions never run and the browser profile is cleaned up.
function attachBrowserResumeButtons(wrap) {
  for (const button of wrap.querySelectorAll('[data-browser-resume]')) {
    button.addEventListener('click', async () => {
      const runId = button.dataset.browserResume;
      if (!runId) return;
      try {
        const data = await (await apiPost(`/security/runs/${encodeURIComponent(runId)}/browser/resume`, {})).json();
        if (!wrap.isConnected) return;
        if (data.resumed) showToast({ type: 'info', title: 'Browser run resumed' });
        else showToast({ type: 'info', title: 'Browser run already finished' });
      } catch (err) {
        if (wrap.isConnected) showToast({ type: 'error', title: 'Could not resume browser run', message: err?.message || String(err) });
      }
    });
  }
  for (const button of wrap.querySelectorAll('[data-browser-abandon]')) {
    button.addEventListener('click', async () => {
      const runId = button.dataset.browserAbandon;
      if (!runId) return;
      const approvedAbandon = await showConfirmDialog({
        title: 'Abandon this paused browser run?',
        message: 'The remaining actions will not run and the browser profile will be cleaned up.',
        confirmLabel: 'Abandon run',
      });
      if (!approvedAbandon) return;
      try {
        const data = await (await apiPost(`/security/runs/${encodeURIComponent(runId)}/browser/resume`, { abandon: true })).json();
        if (!wrap.isConnected) return;
        if (data.abandoned) showToast({ type: 'info', title: 'Paused browser run abandoned' });
        else showToast({ type: 'info', title: 'Browser run already finished' });
      } catch (err) {
        if (wrap.isConnected) showToast({ type: 'error', title: 'Could not abandon browser run', message: err?.message || String(err) });
      }
    });
  }
}

// SG-0652 (D-BR2-3): Downloads toggle for a live/paused browser run.
// Fetched on demand from the owner-checked list endpoint; links are
// same-origin to the serve endpoint (never a server path).
function attachBrowserDownloadsToggles(wrap) {
  for (const button of wrap.querySelectorAll('[data-browser-downloads-toggle]')) {
    button.addEventListener('click', async () => {
      const runId = button.dataset.browserDownloadsToggle;
      if (!runId) return;
      const panel = wrap.querySelector(`[data-browser-downloads="${CSS.escape(runId)}"]`);
      if (!panel) return;
      const open = panel.hidden;
      button.setAttribute('aria-expanded', String(open));
      if (!open) { panel.hidden = true; return; }
      panel.hidden = false;
      panel.innerHTML = '<p class="settings-hint" role="status">Loading downloads…</p>';
      try {
        const data = await (await apiGet(`/security/runs/${encodeURIComponent(runId)}/downloads`)).json();
        if (!panel.isConnected) return;
        const files = data.downloads || [];
        panel.innerHTML = files.length
          ? `<ul>${files.map((f) => `<li><a class="media-download-link" href="${getApiBaseUrl()}/security/runs/${encodeURIComponent(runId)}/downloads/${encodeURIComponent(f.filename)}" download="${escapeHtml(f.filename)}">${escapeHtml(f.filename)}</a> · ${Number(f.size_bytes).toLocaleString()} bytes</li>`).join('')}</ul>`
          : '<p class="settings-hint">No downloads saved for this run yet.</p>';
        // RAJ judge: a gone file / ended sign-in saved the
        // error reply as the download (the RAJ-D media fix).
        wireGuardedDownloadLinks(panel, (message) => showToast(
          { type: 'error', title: 'Download failed', message }));
      } catch (err) {
        if (panel.isConnected) panel.innerHTML = `<p class="settings-hint">Could not load downloads: ${escapeHtml(err?.message || String(err))}</p>`;
      }
    });
  }
}

const runDateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' });

function runDate(value) {
  if (typeof value !== 'string') return '';
  const timestamp = new Date(/T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(value) ? `${value}Z` : value);
  return Number.isFinite(timestamp.getTime())
    ? `<time datetime="${timestamp.toISOString()}">${escapeHtml(runDateFormat.format(timestamp))}</time>` : '';
}

// P3-11 live run board: stage cards derived from the run's recorded
// steps (the same derivation the backend does in run_board.py), the
// open approval gate, and a replay slider over the recorded step
// timestamps. The backend board is authoritative for the full run;
// the slider re-derives stages client-side from the already-fetched
// steps so scrubbing needs no per-position request.
const BOARD_STAGE_ORDER = ['clarify', 'design', 'plan', 'build', 'test', 'review', 'finish'];
const BOARD_LOOP_ORDER = ['think', 'act', 'answer'];
const BOARD_TERMINAL = new Set(['done', 'error', 'cancelled', 'denied', 'interrupted']);
const BOARD_LOOP_KIND = { thought: 'think', tool_call: 'act', tool_result: 'act', answer: 'answer', done: 'answer' };

function boardStripOutput(text) {
  return String(text || '')
    .replace(/^Stage (started|completed|skipped):\s*\S+\s*—?\s*/, '')
    .replace(/^Lifecycle started:\s*\S+\s*/, '').trim().slice(0, 500);
}

function boardStageItems(stages) {
  return stages.map((s) => `<li data-board-stage="${escapeHtml(s.id)}" data-board-status="${escapeHtml(s.status)}">`
    + `<strong>${escapeHtml(s.title)}</strong> · ${escapeHtml(s.status)}`
    + (s.provider ? ` · ${escapeHtml(s.provider)}` : '')
    + (typeof s.cost_usd_so_far === 'number' && s.cost_usd_so_far > 0 ? ` · $${Number(s.cost_usd_so_far).toFixed(4)} so far` : '')
    + (s.quality && s.quality.test_status ? ` · tests ${escapeHtml(String(s.quality.test_status))}` : '')
    + (s.inputs ? `<br><span class="settings-hint">In: ${escapeHtml(String(s.inputs).slice(0, 300))}</span>` : '')
    + (s.outputs ? `<br><span class="settings-hint">Out: ${escapeHtml(String(s.outputs).slice(0, 300))}</span>` : '')
    + '</li>').join('');
}

// Stages as of the first `upTo` recorded steps — the replay view.
// Mirrors backend run_board.py: lifecycle stages from the latest
// stage step, loop stages from the loop step kinds. The SHAPE comes
// from the full run (a lifecycle run stays a lifecycle board even at
// position 0, where the prefix holds no stage step yet); only the
// statuses come from the prefix.
function deriveReplayStages(steps, upTo, run, band) {
  const slice = steps.slice(0, upTo);
  const terminal = BOARD_TERMINAL.has((run.status || '').toLowerCase()) && upTo >= steps.length;
  const isLifecycle = steps.some((s) => s?.kind === 'stage' && typeof s?.stage === 'string' && s.stage);
  const cost = Number(run.cost_usd) || 0;
  if (isLifecycle) {
    const latest = new Map();
    for (const step of slice) {
      if (step?.kind === 'stage' && typeof step?.stage === 'string') latest.set(step.stage, step);
    }
    let previousOutput = null;
    return BOARD_STAGE_ORDER.map((id) => {
      const step = latest.get(id);
      let status = 'pending';
      let outputs = null;
      if (step) {
        const stageStatus = step.stage_status || 'started';
        if (stageStatus === 'completed') { status = 'done'; outputs = boardStripOutput(step.content) || null; }
        else if (stageStatus === 'skipped') { status = 'skipped'; outputs = boardStripOutput(step.content) || null; }
        else status = terminal ? 'interrupted' : 'active';
      } else if (terminal) status = 'skipped'; // P4-A4 (F-P2-27): never started in a finished run
      const quality = id === 'test' && band && band.test_status && band.test_status !== 'unknown'
        ? { test_status: band.test_status } : null;
      const card = { id, title: id.charAt(0).toUpperCase() + id.slice(1), status, inputs: previousOutput, outputs, provider: run.model, cost_usd_so_far: cost, quality };
      if (outputs) previousOutput = outputs;
      return card;
    });
  }
  const appeared = new Map();
  let lastStage = null;
  for (const step of slice) {
    const stage = BOARD_LOOP_KIND[step?.kind];
    if (stage) { appeared.set(stage, step); lastStage = stage; }
  }
  return BOARD_LOOP_ORDER.map((id) => {
    const last = appeared.get(id);
    let status = 'pending';
    let outputs = null;
    if (last) {
      outputs = String(last.content || '').slice(0, 500) || null;
      status = terminal || id !== lastStage ? 'done' : 'active';
    } else if (terminal) status = 'skipped'; // P4-A4 (F-P2-27): never reached in a finished run
    return { id, title: id.charAt(0).toUpperCase() + id.slice(1), status, inputs: null, outputs, provider: run.model, cost_usd_so_far: cost, quality: null };
  });
}

function gatePanelHtml(waiting) {
  // P3-63-68-F1 (D-S1-2): the typed decision behind the wait — the
  // question, the probability distribution, confidence vs threshold,
  // and the routing (routed-to-human / acted) with the abstained
  // flag. Display-only; the approval semantics are untouched.
  const decision = waiting.decision && typeof waiting.decision === 'object' ? waiting.decision : null;
  const probs = decision && decision.probabilities && typeof decision.probabilities === 'object' ? decision.probabilities : null;
  const probLine = probs ? Object.entries(probs).map(([answer, p]) => `${answer} ${Number(p).toFixed(2)}`).join(' · ') : '';
  const decisionLine = decision ? `<div data-board-decision>
    <p><strong>Typed decision</strong>${decision.id ? ` ${escapeHtml(String(decision.id))}` : ''}: ${escapeHtml(String(decision.question || '').slice(0, 500))}</p>
    ${probLine ? `<p class="settings-hint">${escapeHtml(probLine)}; confidence ${Number(decision.confidence || 0).toFixed(2)} vs threshold ${Number(decision.threshold_applied || 0).toFixed(2)} → ${escapeHtml(String(decision.outcome || ''))}${decision.abstained ? ' — abstained' : ''}${decision.engine ? ` (engine: ${escapeHtml(String(decision.engine))})` : ''}</p>` : ''}
  </div>` : '';
  // P18-PLAN: a build-stage gate carrying plan steps gets inline
  // annotation (edit / note / skip per step) instead of the
  // free-text edit — the annotated plan is the direction.
  const planSteps = Array.isArray(waiting.plan_steps) ? waiting.plan_steps : [];
  const planHtml = planSteps.length ? `<div data-gate-plan>
    <p><strong>Review the plan</strong></p>
    <p class="settings-hint">Edit any step, add a note for the agent, or skip a step. Approving builds exactly this version — skipped steps are not done.</p>
    <ol class="ca-plan-steps">${planSteps.map((step, i) => `<li class="ca-plan-step" data-plan-step="${escapeHtml(String(step.id || ''))}" data-plan-original="${escapeHtml(String(step.text || ''))}">
      <label>Step ${i + 1}<textarea data-plan-text rows="2" aria-label="Step ${i + 1} text">${escapeHtml(String(step.text || ''))}</textarea></label>
      <input type="text" data-plan-comment placeholder="Note for the agent (optional)" aria-label="Comment on step ${i + 1}">
      <label class="ca-plan-skip"><input type="checkbox" data-plan-skip> Skip this step</label>
    </li>`).join('')}</ol>
  </div>` : '';
  return `<div data-board-gate>
    <p><strong>Waiting for approval</strong>${waiting.stage ? ` before the ${escapeHtml(waiting.stage)} stage` : ''}${waiting.reason ? `: ${escapeHtml(String(waiting.reason).slice(0, 500))}` : ''}</p>
    ${waiting.detail && !planSteps.length ? `<p class="settings-hint">Previous stage: ${escapeHtml(String(waiting.detail).slice(0, 300))}</p>` : ''}
    ${decisionLine}
    ${planHtml}
    ${planSteps.length ? '' : `<label>Edit before continuing
      <textarea data-gate-edit rows="2" class="provider-key-input" placeholder="Optional direction for the next stage…"></textarea>
    </label>`}
    <button type="button" class="btn-primary btn-sm" data-gate-decide="approve">${planSteps.length ? 'Approve and build' : 'Approve'}</button>
    ${planSteps.length ? '' : '<button type="button" class="btn-secondary btn-sm" data-gate-decide="approve-edits">Approve with edits</button>'}
    <button type="button" class="btn-secondary btn-sm" data-gate-decide="reject">${planSteps.length ? 'Reject plan' : 'Reject'}</button>
  </div>`;
}

function boardSectionHtml(board, run) {
  const stages = Array.isArray(board.stages) ? board.stages : [];
  const waiting = board.waiting && typeof board.waiting === 'object' ? board.waiting : null;
  const timeline = Array.isArray(board.timeline) ? board.timeline : [];
  const replayable = board.replayable === true && timeline.length > 0;
  return `<div class="run-board" data-run-board>
    <h4>Run board</h4>
    <p>${run.model ? `Model ${escapeHtml(run.model)} · ` : ''}${Number(board.cost_usd) > 0 ? `$${Number(board.cost_usd).toFixed(4)} so far · ` : ''}${Number(board.tokens) > 0 ? `${Number(board.tokens).toLocaleString()} tokens` : 'tokens unknown'}</p>
    <ol data-board-stages>${boardStageItems(stages)}</ol>
    ${waiting ? gatePanelHtml(waiting) : ''}
    ${replayable ? `<div data-board-replay>
      <label>Replay <input type="range" min="0" max="${timeline.length}" step="1" value="${timeline.length}" data-replay-slider aria-label="Replay run timeline"></label>
      <span data-replay-label>Step ${timeline.length} of ${timeline.length}</span>
    </div>` : ''}
    <button type="button" class="btn-secondary btn-sm" data-board-refresh>Refresh board</button>
  </div>`;
}

// Wire the gate buttons, replay slider, and refresh on one rendered
// board section. `reload` re-renders the section from a fresh board
// fetch (used after a decision, when the wait is over).
function attachBoardControls(boardEl, { id, run, board, steps, signal, reload }) {
  const refresh = boardEl.querySelector('[data-board-refresh]');
  refresh?.addEventListener('click', () => void reload());
  // P18-PLAN: the primary action names what will happen.
  const planApprove = boardEl.querySelector('[data-gate-decide="approve"]');
  if (planApprove && boardEl.querySelector('[data-plan-step]')) {
    const syncPlanLabel = () => {
      const changed = [...boardEl.querySelectorAll('[data-plan-step]')]
        .some((row) => row.querySelector('[data-plan-skip]')?.checked
          || (row.querySelector('[data-plan-text]')?.value || '').trim()
            !== (row.dataset.planOriginal || '')
          || (row.querySelector('[data-plan-comment]')?.value || '').trim());
      planApprove.textContent = changed
        ? 'Approve with changes and build' : 'Approve and build';
    };
    boardEl.addEventListener('input', syncPlanLabel);
    boardEl.addEventListener('change', syncPlanLabel);
  }
  for (const button of boardEl.querySelectorAll('[data-gate-decide]')) {
    button.addEventListener('click', async () => {
      const mode = button.dataset.gateDecide;
      const waiting = board.waiting || {};
      if (!waiting.approval_id) return;
      const editEl = boardEl.querySelector('[data-gate-edit]');
      const edited = (editEl?.value || '').trim();
      if (mode === 'approve-edits' && !edited) {
        showToast({ type: 'info', title: 'Write the edit first', message: 'Add direction for the next stage, or use Approve.' });
        editEl?.focus();
        return;
      }
      // P18-PLAN: changed plan steps ride as annotations; an
      // unchanged plan approves as written.
      const planAnnotations = [...boardEl.querySelectorAll('[data-plan-step]')]
        .map((row) => ({
          step_id: row.dataset.planStep,
          text: row.querySelector('[data-plan-text]')?.value || '',
          comment: row.querySelector('[data-plan-comment]')?.value || '',
          skipped: Boolean(row.querySelector('[data-plan-skip]')?.checked),
          original: row.dataset.planOriginal || '',
        }))
        .filter((a) => a.skipped || a.text.trim() !== a.original || a.comment.trim())
        .map(({ original, ...a }) => a);
      button.disabled = true;
      try {
        const body = mode === 'reject'
          ? { approved: false }
          : mode === 'approve-edits'
            ? { approved: true, edited_instruction: edited }
            : { approved: true,
                ...(planAnnotations.length
                  ? { plan_annotations: planAnnotations } : {}) };
        const res = await apiPost(`/approvals/${encodeURIComponent(waiting.approval_id)}/decide`, body);
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(plainApiMessage(res.status, data.detail));
        showToast({ type: 'success', title: mode === 'reject' ? 'Rejected — run stopped' : 'Approved', message: data.live_run_woken ? 'The waiting run was woken.' : 'Recorded.' });
        await reload();
      } catch (err) {
        showToast({ type: 'error', title: 'Could not record the decision', message: err?.message || String(err) });
        button.disabled = false;
      }
    });
  }
  const slider = boardEl.querySelector('[data-replay-slider]');
  if (slider) {
    const label = boardEl.querySelector('[data-replay-label]');
    const list = boardEl.querySelector('[data-board-stages]');
    const timeline = Array.isArray(board.timeline) ? board.timeline : [];
    slider.addEventListener('input', () => {
      const upTo = Number(slider.value) || 0;
      list.innerHTML = boardStageItems(deriveReplayStages(steps, upTo, run, board.band));
      const at = upTo > 0 ? timeline[upTo - 1] : null;
      const when = at?.ts ? ` · ${escapeHtml(new Date(at.ts).toLocaleTimeString())}` : '';
      label.innerHTML = `Step ${upTo} of ${timeline.length}${when}`;
    });
  }
}

async function loadRunDetails(details, id, signal) {
  if (details.dataset.loaded || details.getAttribute('aria-busy') === 'true') return;
  details.setAttribute('aria-busy', 'true');
  const body = details.querySelector('[data-run-detail-body]');
  body.innerHTML = '<p class="settings-hint" role="status">Loading run details…</p>';
  try {
    const run = await (await apiFetch(`/runs/${encodeURIComponent(id)}`, { signal })).json();
    if (signal.aborted || !details.isConnected) return;
    // P3-11: the live run board, derived from the recorded steps.
    // A failed board fetch falls back to the step-derived stage
    // list below — the detail never goes blank for a board error.
    let board = null;
    try {
      board = await (await apiFetch(`/runs/${encodeURIComponent(id)}/board`, { signal })).json();
    } catch {
      board = null;
    }
    if (signal.aborted || !details.isConnected) return;
    const steps = Array.isArray(run.steps) ? run.steps : [];
    // Phase 3 P3-4: run lifecycle + cost/reuse band, rendered from the
    // stored steps and the band the endpoint computed — never estimated.
    // A stage's latest step wins (started → completed/skipped); the
    // output is the text after the "Stage …: <id> — " prefix.
    const stageOrder = ['clarify', 'design', 'plan', 'build', 'test', 'review', 'finish'];
    const latestStage = new Map();
    for (const step of steps) {
      if (step?.kind !== 'stage' || typeof step?.stage !== 'string') continue;
      latestStage.set(step.stage, step);
    }
    const stageRows = stageOrder.filter((id) => latestStage.has(id)).map((id) => {
      const step = latestStage.get(id);
      const status = typeof step?.stage_status === 'string' && step.stage_status
        ? step.stage_status : 'started';
      const output = String(step?.content || '')
        .replace(/^Stage (started|completed|skipped):\s*\S+\s*—?\s*/, '')
        .replace(/^Lifecycle started:\s*\S+\s*/, '').slice(0, 500);
      return `<li><strong>${escapeHtml(id)}</strong> · ${escapeHtml(status)}`
        + (output ? ` — ${escapeHtml(output)}` : '') + '</li>';
    }).join('');
    const band = run.band && typeof run.band === 'object' ? run.band : null;
    const bandLine = band ? `<p>Cost/reuse: `
      + `${Number(band.cost_usd) > 0 ? `$${Number(band.cost_usd).toFixed(4)}` : 'cost unknown'}`
      + ` · ${Number(band.tokens) > 0 ? `${Number(band.tokens).toLocaleString()} tokens` : 'tokens unknown'}`
      + ` · ${band.agent_time_s == null ? 'time not recorded' : `${Number(band.agent_time_s).toFixed(0)}s`}`
      + ` · ${band.reuse_rate == null ? 'no code written' : `${Math.round(Number(band.reuse_rate) * 100)}% reused (${Number(band.files_reused) || 0}/${Number(band.files_written) || 0} files)`}`
      + ` · ${Number(band.reuse_seeking_calls) || 0} reuse-seeking calls`
      + ` · tests ${escapeHtml(String(band.test_status || 'unknown'))}</p>` : '';
    const summaries = steps.slice(0, 100).map((step, index) => {
      // Phase 4 P4-E3: a test_gate step's label IS its verdict — the
      // generic "Step N" label would hide the evidence the gate
      // exists to show (command, verdict, exit code, first line).
      if (step?.kind === 'test_gate') {
        const verdict = String(step?.content || '').split('\n')[0].slice(0, 200);
        return `<li>${escapeHtml(verdict || 'Test gate')}</li>`;
      }
      const label = [step?.name, step?.tool, step?.type].find((value) => typeof value === 'string' && value.trim());
      const status = typeof step?.status === 'string' ? step.status.slice(0, 80) : '';
      const sources = Number.isSafeInteger(step?.sources) && step.sources >= 0 ? ` · ${step.sources} sources` : '';
      return `<li>${escapeHtml(label?.slice(0, 120) || `Step ${index + 1}`)}${status ? ` · ${escapeHtml(status)}` : ''}${sources}</li>`;
    }).join('');
    // Phase 3 P3-37: the fresh-context review verdict recorded on
    // the run (None when never reviewed), plus the manual review /
    // remember actions for a finished run.
    const reviewVerdict = run.review_verdict && typeof run.review_verdict === 'object' ? run.review_verdict : null;
    const reviewFindings = Array.isArray(reviewVerdict?.findings) ? reviewVerdict.findings : [];
    const reviewLine = reviewVerdict ? `<p>Fresh-context review: ${escapeHtml(String(reviewVerdict.verdict))}`
      + (reviewFindings.length ? ` — ${plural(reviewFindings.length, 'finding')}: ${reviewFindings.slice(0, 3).map((f) => escapeHtml(`${f?.severity || ''}: ${f?.text || ''}`.slice(0, 160))).join('; ')}` : ' — no findings recorded')
      + '</p>' : '';
    const reviewActions = `<p><button type="button" class="btn-secondary" data-run-fresh-review="${escapeHtml(id)}">Fresh review</button> `
      + `<button type="button" class="btn-secondary" data-run-remember="${escapeHtml(id)}">Remember lessons</button> `
      + `<button type="button" class="btn-secondary" data-run-verify="${escapeHtml(id)}">Verify run</button></p>`;
    // Phase 4 P4-E1: the file-restore rewind — shown only when there
    // is something to rewind (a file snapshot, a conversation
    // checkpoint, or both). The choice is files only, conversation
    // only, or both; the button is danger-styled and arms on the
    // first click (a restore overwrites live files), executing on
    // the second.
    const snapshot = run.file_snapshot && typeof run.file_snapshot === 'object' ? run.file_snapshot : null;
    const snapshotCount = Number(snapshot?.count) || 0;
    const snapshotFiles = Array.isArray(snapshot?.files) ? snapshot.files : [];
    const hasCheckpoint = run.has_conversation_checkpoint === true;
    const restoreBlock = (snapshotCount > 0 || hasCheckpoint) ? `<h4>Restore to before this run</h4>`
      + `<p>${snapshotCount ? `${plural(snapshotCount, 'file')} snapshotted before this run's first edit${snapshotFiles.length ? `: ${snapshotFiles.slice(0, 5).map((f) => escapeHtml(String(f?.path || ''))).join(', ')}${snapshotFiles.length > 5 ? `, +${snapshotFiles.length - 5} more` : ''}` : ''}.` : 'This run changed no files.'}`
      + `${hasCheckpoint ? ' A saved conversation checkpoint exists for this run.' : ' No saved conversation checkpoint for this run.'}</p>`
      + `<p><label><input type="radio" name="restore-scope-${escapeHtml(id)}" value="code" checked> Files only</label> `
      + `<label><input type="radio" name="restore-scope-${escapeHtml(id)}" value="conversation"> Conversation only</label> `
      + `<label><input type="radio" name="restore-scope-${escapeHtml(id)}" value="both"> Files and conversation</label></p>`
      + `<p><button type="button" class="btn-danger" data-run-restore="${escapeHtml(id)}">Restore files to before this run</button> <span data-run-restore-result role="status"></span></p>` : '';
    // Phase 3 P3-43: the independent post-run verification verdict
    // recorded on the run (None when never verified), scanned from
    // the run's diff — never from the run's own claims.
    const verifyVerdict = run.verification_verdict && typeof run.verification_verdict === 'object' ? run.verification_verdict : null;
    const verifyFindings = Array.isArray(verifyVerdict?.findings) ? verifyVerdict.findings : [];
    const verifyLine = verifyVerdict ? `<p>Run verification: ${escapeHtml(String(verifyVerdict.verdict))}`
      + (verifyFindings.length ? ` — ${plural(verifyFindings.length, 'finding')}: ${verifyFindings.slice(0, 3).map((f) => escapeHtml(`${f?.rule || ''}${f?.file ? ` (${f.file}${f?.line ? `:${f.line}` : ''})` : ''}: ${f?.detail || f?.evidence || ''}`.slice(0, 160))).join('; ')}` : ' — no findings recorded')
      + (verifyVerdict.diff_truncated ? ' (partial diff)' : '')
      + (verifyVerdict.ci && verifyVerdict.ci.status ? ` — CI: ${escapeHtml(String(verifyVerdict.ci.status))}` : '')
      + '</p>' : '';
    // Phase 3 P3-64: the stored two-level run summary + successful
    // approach for this run (null when never recorded — never a
    // default summary). The reflector note is labelled as a
    // suggestion, never as fact.
    const runSummary = run.run_summary && typeof run.run_summary === 'object' ? run.run_summary : null;
    const approach = run.approach && typeof run.approach === 'object' ? run.approach : null;
    const turnLines = Array.isArray(runSummary?.turn_summaries) ? runSummary.turn_summaries : [];
    const memoryLine = runSummary ? `<h4>Run summary</h4><p>${escapeHtml(String(runSummary.summary_text || '').slice(0, 1000))}</p>`
      + (runSummary.llm_summary ? `<p>LLM summary: ${escapeHtml(String(runSummary.llm_summary).slice(0, 1000))}</p>` : '')
      + (turnLines.length ? `<ol>${turnLines.map((t) => `<li>Turn ${Number(t?.turn_index ?? 0) + 1} · ${escapeHtml(String(t?.outcome || ''))} · ${plural(Number(t?.step_count ?? 0), 'step')}${Array.isArray(t?.tools_used) && t.tools_used.length ? ` · ${t.tools_used.map((tool) => escapeHtml(String(tool))).join(', ')}` : ''}${t?.goal_fragment ? ` — ${escapeHtml(String(t.goal_fragment).slice(0, 160))}` : ''}</li>`).join('')}</ol>` : '')
      + (runSummary.reflector_note ? `<p>${escapeHtml(String(runSummary.reflector_note).slice(0, 500))}</p>` : '') : '';
    const approachLine = approach ? `<h4>Successful approach from this run</h4><p>${escapeHtml(String(approach.what_worked || '').slice(0, 500))}</p>`
      + `<p>Reused ${plural(Number(approach.reuse_count) || 0, 'time')}${approach.last_outcome ? ` · last outcome: ${escapeHtml(String(approach.last_outcome))}` : ''}${approach.needs_review ? ' · flagged for review — its recent reuses keep failing' : ''}</p>` : '';
    // Phase 3 P3-65: the team-pipeline record for this run — structured
    // reviewer verdicts (with findings + evidence), the fix-loop count
    // and bound, and the durable goal artifact with its checkpoints.
    // A checkpoint with no evidence is shown as unverified, never done.
    const teamFix = run.team_fix && typeof run.team_fix === 'object' ? run.team_fix : null;
    const teamVerdicts = Array.isArray(run.team_verdicts) ? run.team_verdicts : [];
    const teamGoal = run.team_goal_artifact && typeof run.team_goal_artifact === 'object' ? run.team_goal_artifact : null;
    const teamLine = (teamFix || teamVerdicts.length) ? `<h4>Team pipeline</h4>`
      + (teamFix ? `<p>Status ${escapeHtml(String(teamFix.status))} · fix loop ${Number(teamFix.iterations) || 0} of ${Number(teamFix.bound) || 0}${Array.isArray(teamFix.unmet_goals) && teamFix.unmet_goals.length ? ` · ${plural(teamFix.unmet_goals.length, 'unmet evidence goal')}: ${teamFix.unmet_goals.slice(0, 3).map((g) => escapeHtml(String(g?.step || '')).slice(0, 120)).join('; ')}` : ''}</p>` : '')
      + (teamVerdicts.length ? `<ol>${teamVerdicts.map((v) => `<li>${escapeHtml(String(v?.verdict || ''))} (${escapeHtml(String(v?.stage || ''))} · ${escapeHtml(String(v?.reviewer_role || ''))})${Array.isArray(v?.findings) && v.findings.length ? ` — ${v.findings.slice(0, 3).map((f) => escapeHtml(`${f?.severity || ''}: ${f?.claim || ''} (evidence: ${f?.evidence || 'no_evidence'})`.slice(0, 180))).join('; ')}` : ' — no findings'}</li>`).join('')}</ol>` : '') : '';
    // Phase 4 P4-E1: the latest restore recorded on the run (the
    // step list below shows labels only, so a restore would otherwise
    // leave no visible trace after the detail reloads).
    const restoreSteps = steps.filter((s) => s?.kind === 'restore');
    const latestRestore = restoreSteps.length ? restoreSteps[restoreSteps.length - 1] : null;
    const restoreLine = latestRestore ? `<p>Restore: ${escapeHtml(String(latestRestore.content || '').slice(0, 500))}</p>` : '';
    // Phase D P3-69 (D-P3-69-1): hunk-by-hunk review — each hunk of
    // each snapshotted file (pre-run snapshot vs the file now) can be
    // accepted (decision recorded, file untouched) or rejected (that
    // hunk alone reverts to its pre-run lines). Files that cannot be
    // diffed say why instead of showing a fabricated diff.
    const hunkFiles = Array.isArray(run.hunk_review) ? run.hunk_review : [];
    const hunkBlock = hunkFiles.length ? `<h4>Review changes hunk by hunk</h4>`
      + `<p class="settings-hint">Accept keeps the hunk; reject reverts only that hunk.</p>`
      + hunkFiles.map((file) => {
        const hunks = Array.isArray(file?.hunks) ? file.hunks : [];
        if (!hunks.length) {
          return `<p>${escapeHtml(String(file?.path || ''))} — ${escapeHtml(file?.state === 'ok' ? 'no differences from before this run.' : String(file?.reason || 'not reviewable.'))}</p>`;
        }
        return `<p><strong>${escapeHtml(String(file.path))}</strong> — ${plural(hunks.length, 'hunk')}${file.hunks_truncated ? ' (first 50 shown)' : ''}</p>`
          + hunks.map((hunk) => {
            const lines = (Array.isArray(hunk?.lines) ? hunk.lines : []).map((line) => {
              const sign = line?.type === 'add' ? '+' : line?.type === 'del' ? '-' : ' ';
              return `<span class="hunk-line hunk-${escapeHtml(String(line?.type || 'context'))}">${sign}${escapeHtml(String(line?.text ?? ''))}</span>`;
            }).join('\n');
            const decision = hunk?.decision ? ` <span class="settings-hint" data-hunk-decision>${escapeHtml(String(hunk.decision))}</span>` : '';
            return `<div class="ca-diff" data-hunk="${escapeHtml(String(hunk.id))}" data-hunk-path="${escapeHtml(String(file.path))}">`
              + `<p>${escapeHtml(String(hunk.header || ''))}${decision}</p>`
              + `<pre>${lines}${hunk.lines_truncated ? '\n… (hunk truncated for display)' : ''}</pre>`
              + `<p><button type="button" class="btn-secondary btn-sm" data-hunk-accept>Accept hunk</button> `
              + `<button type="button" class="btn-secondary btn-sm" data-hunk-reject>Reject hunk</button> `
              + `<span role="status" data-hunk-result></span></p></div>`;
          }).join('');
      }).join('') : '';
    const goalLine = teamGoal ? `<h4>Goal artifact</h4><p>${escapeHtml(String(teamGoal.goal || '').slice(0, 500))}</p>`
      + (Array.isArray(teamGoal.checkpoints) && teamGoal.checkpoints.length ? `<ol>${teamGoal.checkpoints.map((c) => `<li>${escapeHtml(String(c?.label || ''))} — ${escapeHtml(String(c?.status || ''))}${c?.evidence_ref ? ` · evidence: ${escapeHtml(String(c.evidence_ref).slice(0, 120))}` : ''}</li>`).join('')}</ol>` : '<p class="settings-hint">No checkpoints recorded.</p>') : '';
    body.innerHTML = `
      ${run.model ? `<p>Model ${escapeHtml(run.model)}</p>` : ''}
      ${run.error ? `<p>Error: ${escapeHtml(String(run.error).slice(0, 500))}</p>` : ''}
      ${run.resumed_from ? `<p>Resumed from run ${escapeHtml(String(run.resumed_from))} — the original run keeps its checkpointed steps.</p>` : ''}
      ${Array.isArray(run.resumed_to) && run.resumed_to.length ? `<p>Resumed by ${run.resumed_to.map((id) => escapeHtml(String(id))).join(', ')}</p>` : ''}
      ${bandLine}
      ${reviewLine}
      ${verifyLine}
      ${restoreLine}
      ${memoryLine}
      ${approachLine}
      ${teamLine}
      ${goalLine}
      ${reviewActions}
      ${restoreBlock}
      ${hunkBlock}
      <div data-run-quality><p class="settings-hint" role="status">Loading quality score…</p></div>
      ${board ? boardSectionHtml(board, run) : (stageRows ? `<h4>Run lifecycle</h4><ol>${stageRows}</ol>` : '')}
      ${summaries ? `<ol>${summaries}</ol>` : '<p class="settings-hint">No steps were recorded.</p>'}
      ${steps.length > 100 ? `<p class="settings-hint">Showing the first 100 of ${steps.length} steps.</p>` : ''}
      ${steps.length > 100 ? `<p class="settings-hint">Showing 100 of ${steps.length} steps.</p>` : ''}`;
    // P3-37: wire the manual review / remember actions; after either
    // one the detail reloads so the recorded verdict / stored lesson
    // is visible.
    for (const button of body.querySelectorAll('[data-run-fresh-review]')) {
      button.addEventListener('click', async () => {
        button.disabled = true;
        try {
          const res = await apiPost(`/runs/${encodeURIComponent(id)}/review`, {});
          showToast({ type: 'info', title: `Fresh-context review: ${res?.verdict || 'unknown'}` });
          details.dataset.loaded = '';
          await loadRunDetails(details, id, signal);
        } catch (err) {
          showToast({ type: 'error', title: 'Fresh review failed', message: err?.message || String(err) });
        } finally {
          button.disabled = false;
        }
      });
    }
    for (const button of body.querySelectorAll('[data-run-remember]')) {
      button.addEventListener('click', async () => {
        button.disabled = true;
        try {
          const res = await apiPost(`/runs/${encodeURIComponent(id)}/remember`, {});
          const stored = Array.isArray(res?.stored) ? res.stored.length : 0;
          showToast({ type: 'info', title: stored ? `Remembered ${plural(stored, 'lesson')}` : 'No lessons to remember from this run' });
        } catch (err) {
          showToast({ type: 'error', title: 'Remember failed', message: err?.message || String(err) });
        } finally {
          button.disabled = false;
        }
      });
    }
    // P3-43: wire the independent verification action; after it the
    // detail reloads so the recorded verdict is visible.
    for (const button of body.querySelectorAll('[data-run-verify]')) {
      button.addEventListener('click', async () => {
        button.disabled = true;
        try {
          const res = await apiPost(`/runs/${encodeURIComponent(id)}/verify`, {});
          showToast({ type: 'info', title: `Run verification: ${res?.verdict || 'unknown'}` });
          details.dataset.loaded = '';
          await loadRunDetails(details, id, signal);
        } catch (err) {
          showToast({ type: 'error', title: 'Run verification failed', message: err?.message || String(err) });
        } finally {
          button.disabled = false;
        }
      });
    }
    // P4-E1: wire the file-restore rewind; after a restore the
    // detail reloads so the recorded restore step is visible. The
    // button arms on the first click (a restore overwrites live
    // files) and executes on the second.
    for (const button of body.querySelectorAll('[data-run-restore]')) {
      button.addEventListener('click', async () => {
        if (button.dataset.armed !== 'true') {
          button.dataset.armed = 'true';
          button.textContent = 'Click again to confirm restore';
          return;
        }
        button.disabled = true;
        const scopeInput = body.querySelector(`input[name="restore-scope-${CSS.escape(id)}"]:checked`);
        const scope = scopeInput ? scopeInput.value : 'code';
        const resultEl = body.querySelector('[data-run-restore-result]');
        try {
          const res = await apiPost(`/runs/${encodeURIComponent(id)}/restore`, { scope });
          const done = Array.isArray(res?.files?.restored) ? res.files.restored.length : 0;
          const skipped = Array.isArray(res?.files?.skipped) ? res.files.skipped.length : 0;
          const msg = scope === 'conversation'
            ? (res?.conversation_restored ? 'Conversation rewound to before this run.' : 'No conversation checkpoint to rewind.')
            : `Restored ${plural(done, 'file')}${skipped ? `, ${skipped} skipped` : ''}${res?.conversation_restored ? ' · conversation rewound' : ''}.`;
          showToast({ type: 'info', title: 'Restore complete', message: msg });
          if (resultEl) resultEl.textContent = msg;
          details.dataset.loaded = '';
          await loadRunDetails(details, id, signal);
        } catch (err) {
          showToast({ type: 'error', title: 'Restore failed', message: err?.message || String(err) });
          if (resultEl) resultEl.textContent = `Restore failed: ${err?.message || err}`;
        } finally {
          button.disabled = false;
          button.dataset.armed = '';
        }
      });
    }
    // P3-69: wire hunk accept/reject. Reject arms on first click (it
    // rewrites the live file); either decision reloads the detail so
    // the remaining hunks and recorded decisions are current. A stale
    // hunk (409) says so and reloads instead of pretending.
    for (const wrap of body.querySelectorAll('[data-hunk]')) {
      const decide = async (scope, button) => {
        button.disabled = true;
        const resultEl = wrap.querySelector('[data-hunk-result]');
        try {
          await apiPost(`/runs/${encodeURIComponent(id)}/restore`, {
            scope, path: wrap.dataset.hunkPath, hunk_id: wrap.dataset.hunk,
          });
          showToast({ type: 'info', title: scope === 'hunk_reject' ? 'Hunk rejected — reverted to before this run' : 'Hunk accepted' });
          details.dataset.loaded = '';
          await loadRunDetails(details, id, signal);
        } catch (err) {
          if (resultEl) resultEl.textContent = err?.message || String(err);
          showToast({ type: 'error', title: 'Hunk decision failed', message: err?.message || String(err) });
          button.disabled = false;
          button.dataset.armed = '';
          if (button.dataset.hunkReject !== undefined) button.textContent = 'Reject hunk';
        }
      };
      wrap.querySelector('[data-hunk-accept]')?.addEventListener('click', (event) => {
        void decide('hunk_accept', event.currentTarget);
      });
      wrap.querySelector('[data-hunk-reject]')?.addEventListener('click', (event) => {
        const button = event.currentTarget;
        if (button.dataset.armed !== 'true') {
          button.dataset.armed = 'true';
          button.textContent = 'Click again to revert this hunk';
          return;
        }
        void decide('hunk_reject', button);
      });
    }
    // P3-11: wire the board's gate buttons, replay slider, and
    // refresh. The reload closure re-fetches the board AND the run
    // (the replay slider derives from the run's steps, so a stale
    // snapshot would cap replay at the steps seen when the detail
    // first opened) and swaps the section in place — used after a
    // gate decision, when the run has moved on.
    const boardEl = body.querySelector('[data-run-board]');
    if (boardEl && board) {
      const reloadBoard = async () => {
        if (signal.aborted) return;
        try {
          const [freshRun, fresh] = await Promise.all([
            (await apiFetch(`/runs/${encodeURIComponent(id)}`, { signal })).json(),
            (await apiFetch(`/runs/${encodeURIComponent(id)}/board`, { signal })).json(),
          ]);
          if (signal.aborted || !details.isConnected) return;
          const wrap = body.querySelector('[data-run-board]');
          if (!wrap) return;
          wrap.outerHTML = boardSectionHtml(fresh, freshRun);
          const next = body.querySelector('[data-run-board]');
          if (next) attachBoardControls(next, { id, run: freshRun, board: fresh, steps: Array.isArray(freshRun.steps) ? freshRun.steps : steps, signal, reload: reloadBoard });
        } catch {
          if (!signal.aborted) showToast({ type: 'error', title: 'Could not refresh the board' });
        }
      };
      attachBoardControls(boardEl, { id, run, board, steps, signal, reload: reloadBoard });
    }
    // Phase 3 P3-63: the run's quality score + per-check basis, from
    // the recorded trace only. A failed score fetch leaves the
    // placeholder text; the detail never goes blank for it.
    const qualityEl = body.querySelector('[data-run-quality]');
    if (qualityEl) {
      import('./quality.js').then((m) => m.renderRunQuality(qualityEl, id)).catch(() => {});
    }
    details.dataset.loaded = 'true';
  } catch (error) {
    if (signal.aborted || !details.isConnected) return;
    body.innerHTML = `<p class="settings-hint" role="status">Could not load run details: ${escapeHtml(error?.message || error)}</p>
      <button type="button" class="btn-secondary">Retry run details</button>`;
    body.querySelector('button').addEventListener('click', () => {
      details.querySelector('summary').focus({ preventScroll: true });
      void loadRunDetails(details, id, signal);
    });
  } finally {
    details.removeAttribute('aria-busy');
  }
}

async function loadHistory(bodyEl, trigger) {
  const wrap = bodyEl.querySelector('#runHistory');
  const status = wrap.querySelector('[data-history-status]');
  const retry = wrap.querySelector('[data-history-retry]');
  const results = wrap.querySelector('[data-history-results]');
  const state = historyViews.get(bodyEl);
  const restoreFocus = document.activeElement === trigger;
  state.controller?.abort();
  state.controller = new AbortController();
  const { signal } = state.controller;
  const { query, offset, kind } = state;
  const params = new URLSearchParams({ limit: '50' });
  if (offset) params.set('offset', String(offset));
  if (query) params.set('q', query);
  if (kind) params.set('kind', kind);
  results.setAttribute('aria-busy', 'true');
  status.classList.remove('sr-only');
  status.textContent = 'Loading run history…';
  retry.setAttribute('aria-disabled', 'true');
  const previousNavigation = results.querySelector('nav');
  if (previousNavigation) previousNavigation.hidden = query !== state.renderedQuery;
  try {
    const data = await (await apiFetch(`/runs?${params}`, { signal })).json();
    if (signal.aborted || !wrap.isConnected) return;
    const runs = data.runs;
    if (!Array.isArray(runs)) throw new Error('Invalid run history response.');
    if (offset && !runs.length) {
      state.offset = 0;
      return await loadHistory(bodyEl, trigger);
    }
    wrap.dataset.empty = String(!query && !runs.length);
    state.renderedQuery = query;
    state.detailController.abort();
    state.detailController = new AbortController();
    const empty = query ? 'No runs match this search.' : 'No run history yet.';
    const focused = document.activeElement;
    const resultHadFocus = results.contains(focused);
    const focusedRun = resultHadFocus ? focused.closest('[data-run-detail]')?.dataset.runDetail : null;
    // P3-11: a run detail the user opened stays open across a history
    // re-render. Tab init + Refresh can render twice in a row; without
    // this the opened node is discarded mid-load (its detail fetch is
    // aborted by the new detailController) and the replacement body
    // stays empty with no retry. Restored below, after listeners.
    const openRuns = [...results.querySelectorAll('[data-run-detail][open]')]
      .map((details) => details.dataset.runDetail).filter(Boolean);
    if (!runs.length && !query) {
      // REF-9 (M-P20/D1, principle 4): the empty history state carries
      // the action that fills it, in the empty state itself — the old
      // page-level "Nothing has run yet" block (a second empty state
      // for the same emptiness) is gone.
      results.innerHTML = `<p class="settings-hint">No run history yet — run an agent from Work › Agents and it will appear here.</p>
        <button type="button" class="btn-primary btn-sm" data-history-first-agent>Run your first agent</button>
        <button type="button" class="btn-secondary btn-sm" data-history-first-workflow>Create your first workflow</button>`;
      results.querySelector('[data-history-first-agent]').addEventListener('click', () => {
        import('../tabs/tabs.js').then((m) => m.showToolSection('work', 'agents'));
      });
      results.querySelector('[data-history-first-workflow]').addEventListener('click', () => {
        import('../tabs/tabs.js').then((m) => m.showToolSection('work', 'workflows'));
      });
    } else {
      results.innerHTML = listHtml(runs, empty,
      (run) => {
        const title = escapeHtml(run.title || 'Untitled run');
        const date = runDate(run.created_at);
        // P3-3: an interrupted / failed run is resumable (the list
        // endpoint carries only status, so recoverability is derived
        // from it here — `interrupted` is written by startup
        // reconciliation, `error` by a failed run).
        const resumable = run.status === 'interrupted' || run.status === 'error';
        const resumeButtons = resumable
          ? ` <button type="button" class="btn-primary btn-sm" data-run-resume="${escapeHtml(run.id)}" aria-label="Resume run ${title}">Resume</button>`
            + ` <button type="button" class="btn-secondary btn-sm" data-run-cancel="${escapeHtml(run.id)}" aria-label="Cancel run ${title}">Cancel</button>`
          : '';
        return `<strong>${title}</strong> ${stateBadge(run.status)} · ${escapeHtml(run.kind || 'run')}
          ${date ? ` · ${date}` : ''}
          ${run.tokens > 0 ? ` · ${Number(run.tokens).toLocaleString()} reported tokens` : ''}
          ${run.cost_usd > 0 ? ` · $${Number(run.cost_usd).toFixed(4)} estimated` : ''}
          ${resumable ? ' · interrupted — progress was checkpointed' : ''}${resumeButtons}
          <details data-run-detail="${escapeHtml(run.id)}">
            <summary aria-label="Details for ${title}">Details</summary>
            <div data-run-detail-body></div>
          </details>`;
      });
    }
    for (const details of results.querySelectorAll('[data-run-detail]')) {
      details.addEventListener('toggle', () => {
        if (details.open) void loadRunDetails(details, details.dataset.runDetail, state.detailController.signal);
      });
    }
    // P3-11: re-open details the user had open before this render —
    // setting .open fires toggle, so the listener above loads them.
    for (const runId of openRuns) {
      const details = results.querySelector(`[data-run-detail="${CSS.escape(runId)}"]`);
      if (details) details.open = true;
    }
    for (const button of results.querySelectorAll('[data-run-resume]')) {
      button.addEventListener('click', () => void resumeRun(bodyEl, button.dataset.runResume, button));
    }
    for (const button of results.querySelectorAll('[data-run-cancel]')) {
      button.addEventListener('click', () => void cancelRun(bodyEl, button.dataset.runCancel, button));
    }
    const total = data.pagination?.total || 0;
    if (offset || total > 50) {
      const nav = document.createElement('nav');
      nav.className = 'artifact-pages';
      nav.setAttribute('aria-label', 'Run history pages');
      for (const [label, destination, disabled] of [
        ['Previous runs', Math.max(0, offset - 50), offset === 0],
        ['Next runs', offset + 50, offset + 50 >= total],
      ]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-secondary';
        button.textContent = label;
        button.disabled = disabled;
        button.addEventListener('click', () => {
          if (state.controller) return;
          state.offset = destination;
          void loadHistory(bodyEl, button);
        });
        nav.append(button);
      }
      results.append(nav);
    }
    status.classList.add('sr-only');
    status.textContent = runs.length ? `${runs.length} ${runs.length === 1 ? 'run' : 'runs'} shown.` : empty;
    retry.hidden = true;
    if ((resultHadFocus || focused === retry) && document.activeElement === document.body && wrap.getClientRects().length) {
      const summary = focusedRun ? results.querySelector(`[data-run-detail="${CSS.escape(focusedRun)}"] summary`) : null;
      if (!summary) wrap.tabIndex = -1;
      (summary ?? wrap).focus();
    }
  } catch (error) {
    if (signal.aborted || !wrap.isConnected) return;
    delete wrap.dataset.empty;
    status.textContent = `Could not load run history: ${error?.message || error}.${
      results.hasChildNodes() ? ' Showing the previous results.' : ''}`;
    retry.hidden = false;
    if (restoreFocus && document.activeElement === trigger) retry.focus();
  } finally {
    if (!signal.aborted) {
      state.controller = null;
      retry.removeAttribute('aria-disabled');
      results.removeAttribute('aria-busy');
    }
  }
}

const artifactLists = new WeakMap();
let artifactPreviewNumber = 0;

function openArtifactShare(trigger, artifact) {
  const dialog = document.createElement('dialog');
  dialog.className = 'file-preview-dialog artifact-share-dialog';
  dialog.setAttribute('aria-label', 'Share artifact');
  dialog.innerHTML = `
    <h2>Share artifact</h2>
    <p data-artifact-title></p>
    <p class="settings-hint">Anyone with this link and access to this server can download the saved revision for 15 minutes.</p>
    <label hidden>Download link <input type="url" class="provider-key-input" readonly></label>
    <p role="status"></p>
    <div class="dialog-actions">
      <button type="button" class="btn-secondary" data-close autofocus>Close</button>
      <button type="button" class="btn-primary" data-create-link>Create link</button>
      <button type="button" class="btn-primary" data-copy-link hidden>Copy link</button>
    </div>`;
  const title = dialog.querySelector('[data-artifact-title]');
  title.textContent = artifact.title;
  const input = dialog.querySelector('input');
  const status = dialog.querySelector('[role=status]');
  const create = dialog.querySelector('[data-create-link]');
  const copy = dialog.querySelector('[data-copy-link]');
  dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => {
    dialog.remove();
    if (trigger.isConnected) trigger.focus();
  }, { once: true });
  create.addEventListener('click', async () => {
    if (create.disabled) return;
    create.disabled = true;
    status.textContent = '';
    try {
      const path = `/artifacts/${encodeURIComponent(artifact.id)}/signed-url?pin_revision=true`;
      const result = await (await apiPost(path, {})).json();
      if (!dialog.open) return;
      input.value = new URL(signedDownloadUrl(result.url), window.location.href).href;
      input.parentElement.hidden = false;
      status.textContent = `Link created for revision ${result.version}.`;
      create.hidden = true;
      copy.hidden = false;
      input.focus();
      input.select();
    } catch (error) {
      if (dialog.open) status.textContent = error.message;
    } finally {
      create.disabled = false;
    }
  });
  copy.addEventListener('click', async () => {
    try {
      await copyTextToClipboard(input.value);
      status.textContent = 'Link copied.';
    } catch {
      input.focus();
      input.select();
      status.textContent = 'Copy the selected link with your browser.';
    }
  });
  document.body.append(dialog);
  dialog.showModal();
}

function populateArtifactPreview(preview, art) {
  const source = document.createElement('pre');
  source.className = 'artifact-source';
  source.tabIndex = 0;
  source.setAttribute('role', 'region');
  source.setAttribute('aria-label', 'Artifact source');
  source.textContent = art.content || '';
  const markdown = ['doc', 'markdown', 'document', 'text'].includes(art.type);
  if (!markdown && !['diagram', 'chart', 'code', 'react'].includes(art.type)) {
    preview.replaceChildren(source);
    return;
  }
  const rendered = document.createElement('div');
  if (markdown) {
    rendered.className = 'assistant-response';
    rendered.innerHTML = renderMarkdown(art.content || '');
    finalizeMarkdownRender(rendered);
  } else if (art.type === 'react') {
    renderReactArtifact(rendered, art.content);
  } else if (art.type === 'chart') {
    renderDataChart(rendered, art.content);
  } else if (art.type === 'diagram') {
    rendered.innerHTML = renderDiagram(art.content, { showSyntax: false });
  } else {
    renderCodePreview(rendered, art.content, art.language);
  }
  const details = document.createElement('details');
  const summary = document.createElement('summary');
  summary.textContent = 'View source';
  details.append(summary, source);
  preview.replaceChildren(rendered, details);
  const svg = art.type === 'diagram' && rendered.querySelector('svg.create-diagram-svg');
  if (svg) {
    const exportDiagram = document.createElement('button');
    exportDiagram.type = 'button';
    exportDiagram.className = 'btn-secondary';
    exportDiagram.textContent = 'Export diagram as SVG';
    exportDiagram.addEventListener('click', () => saveRenderedDiagram(svg, art.title || 'diagram'));
    details.before(exportDiagram);
    // P3-10: PNG (2x) export for the same artifact, via the backend
    // import-ir -> export-png path (standalone, tokens resolved). The
    // artifact diagram syntax is the small flowchart subset, which
    // import-ir parses; an unparseable artifact reports the error
    // instead of downloading a broken file.
    const exportPng = document.createElement('button');
    exportPng.type = 'button';
    exportPng.className = 'btn-secondary';
    exportPng.textContent = 'Export diagram as PNG (2×)';
    exportPng.addEventListener('click', async () => {
      try {
        const imported = await (await apiPost('/diagrams/import-ir',
          { format: 'mermaid', content: art.content || '' })).json();
        if (!imported.diagram) {
          const first = (imported.errors || [])[0];
          showToast({ type: 'error', title: 'Could not import diagram for export',
            message: first ? `${first.line != null ? `line ${first.line}: ` : ''}${first.message}` : 'Unknown import error' });
          return;
        }
        if (imported.verification && !imported.verification.valid) {
          showToast({ type: 'error', title: 'Diagram failed verification — not exported',
            message: (imported.verification.findings || []).map((f) => f.message).join('; ') });
          return;
        }
        const res = await apiPost('/diagrams/export-png',
          { diagram: imported.diagram, nodes: imported.nodes });
        const blob = await res.blob();
        // RAY-D: a 200 error page saved as the diagram PNG.
        if (blob.size === 0) throw new Error('The PNG came back empty, so nothing was downloaded. Try again.');
        if (blob.type.startsWith('text/html')
            || blob.type.startsWith('application/json')
            || blob.type.startsWith('text/json')
            || /\+json(;|$)/.test(blob.type)
            || blob.type.startsWith('application/problem+json')
            || blob.type.startsWith('application/problem+xml')
            || blob.type.startsWith('application/xhtml+xml')
            || blob.type.startsWith('application/xml')
            || blob.type.startsWith('text/xml')
            || /\+xml(;|$)/.test(blob.type)
            || blob.type.startsWith('text/plain')
            || blob.type === '') {
          throw new Error('The PNG came back as an error page, so nothing was downloaded. Sign in again, then retry.');
        }
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${(art.title || 'diagram').replace(/[^\p{L}\p{N}_-]+/gu, '-').slice(0, 80) || 'diagram'}.png`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      } catch (err) {
        showToast({ type: 'error', title: 'PNG export failed', message: err?.message || String(err) });
      }
    });
    details.before(exportPng);
  }
}

function artifactList(wrap) {
  if (!artifactLists.has(wrap)) {
    wrap.innerHTML = `
      <p class="settings-hint" role="status" data-artifact-status></p>
      <button type="button" class="btn-secondary btn-sm" data-artifact-retry hidden>Retry artifacts</button>
      <div data-artifact-results></div>`;
    artifactLists.set(wrap, {
      status: wrap.querySelector('[data-artifact-status]'),
      retry: wrap.querySelector('[data-artifact-retry]'),
      results: wrap.querySelector('[data-artifact-results]'),
      disabledButtons: [],
    });
  }
  return artifactLists.get(wrap);
}

function syncArtifactDeleteControls(state) {
  for (const button of state.results.querySelectorAll('[data-art-delete]')) {
    button.disabled = Boolean(state.writing || state.request);
  }
  if (state.prune) state.prune.disabled = Boolean(state.writing);
}

async function trackArtifactWrite(wrap, state, request) {
  if (!wrap.isConnected || state.writing) return;
  state.writing = true;
  wrap.setAttribute('data-workspace-pending-action', '');
  syncArtifactDeleteControls(state);
  try {
    await request();
  } finally {
    state.writing = false;
    wrap.removeAttribute('data-workspace-pending-action');
    syncArtifactDeleteControls(state);
  }
}

async function loadArtifacts(bodyEl, { offset = 0, paging = false, filters = {} } = {}) {
  const wrap = bodyEl.querySelector('[data-artifact-panel]');
  const state = artifactList(wrap);
  const { status, retry, results } = state;
  const request = new AbortController();
  state.request?.abort();
  state.request = request;
  const selection = { offset, paging, filters };
  state.selection = selection;
  const current = () => wrap.isConnected && state.request === request;
  const previousFocus = document.activeElement;
  wrap.setAttribute('aria-busy', 'true');
  status.textContent = 'Loading artifacts…';
  retry.hidden = true;
  const enabledButtons = [...results.querySelectorAll('button:enabled:not([data-art-delete])')];
  enabledButtons.forEach((button) => { button.disabled = true; });
  state.disabledButtons.push(...enabledButtons);
  syncArtifactDeleteControls(state);
  const params = new URLSearchParams({ limit: '50' });
  if (offset) params.set('offset', String(offset));
  if (filters.type) params.set('type', filters.type);
  if (filters.query) {
    params.set('q', filters.query);
    if (filters.searchContent) params.set('search_content', 'true');
  }
  try {
    const data = await (await apiFetch(`/artifacts?${params}`, { signal: request.signal })).json();
    if (!current()) return;
    const arts = data.artifacts || [];
    // RP-B: the person opened Saved outputs/documents — "artifacts"
    // is Sangam's inside word, not theirs.
    const empty = filters.type || filters.query ? 'Nothing saved matches that search. Try different words, or clear the filters.'
      : 'Nothing saved yet. Make something in Create, or ask an agent, and it will land here.';
    results.innerHTML = listHtml(arts, empty,
      (a) => {
        // D-P4-A3-6 (F-P2-03): one primary action per row (Preview); the
        // rest are de-emphasised secondary buttons, Delete an icon-only
        // danger button. Rows carry their updated date + size.
        const meta = [runDate(a.updated_at), formatBytes(a.size_bytes ?? 0)].filter(Boolean).join(' · ');
        return `<span class="artifact-title" title="${escapeHtml(a.title)}">${escapeHtml(a.title)}</span> ${stateBadge(a.type)}
        <span class="settings-hint artifact-meta">${meta}</span>
        <button type="button" class="btn" data-art-view="${escapeHtml(a.id)}" aria-expanded="false" aria-label="Preview artifact ${escapeHtml(a.title)}">Preview</button>
        <button type="button" class="btn-secondary btn-sm" data-art-download="${escapeHtml(a.id)}" aria-label="Download artifact ${escapeHtml(a.title)}">Download</button>
        <button type="button" class="btn-secondary btn-sm" data-art-share="${escapeHtml(a.id)}" aria-label="Share link: ${escapeHtml(a.title)}" aria-haspopup="dialog">Share link</button>
        <button type="button" class="btn-secondary btn-sm" data-art-open="${escapeHtml(a.id)}" aria-label="Open in Documents: ${escapeHtml(a.title)}">Open in Documents</button>
        <button type="button" class="btn-secondary btn-sm hub-danger" data-art-delete="${escapeHtml(a.id)}" aria-label="Delete artifact ${escapeHtml(a.title)}"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>
        <div data-art-preview="${escapeHtml(a.id)}" role="region"
             aria-label="Artifact preview for ${escapeHtml(a.title)}" tabindex="-1" hidden>
          <p class="settings-hint sr-only" role="status" data-preview-status></p>
          <div data-preview-body></div>
          <button type="button" class="btn-secondary btn-sm" data-preview-close>Close preview</button>
        </div>`;
      });
    status.textContent = '';
    results.querySelectorAll('[data-art-view]').forEach((b) => {
      const preview = b.parentElement.querySelector('[data-art-preview]');
      if (!preview) return;
      const body = preview.querySelector('[data-preview-body]');
      const message = preview.querySelector('[data-preview-status]');
      preview.id = `saved-artifact-preview-${++artifactPreviewNumber}`;
      b.setAttribute('aria-controls', preview.id);
      async function loadPreview() {
        body.setAttribute('aria-busy', 'true');
        body.replaceChildren();
        message.classList.remove('sr-only');
        message.textContent = 'Loading artifact…';
        try {
          const art = await (await apiGet(`/artifacts/${encodeURIComponent(b.dataset.artView)}`)).json();
          if (!preview.isConnected) return;
          populateArtifactPreview(body, art);
          message.classList.add('sr-only');
          message.textContent = 'Preview loaded.';
        } catch (err) {
          if (!preview.isConnected) return;
          message.textContent = `Could not load artifact: ${err?.message || err}`;
          const retryPreview = document.createElement('button');
          retryPreview.type = 'button';
          retryPreview.className = 'btn-secondary btn-sm';
          retryPreview.textContent = 'Retry preview';
          retryPreview.addEventListener('click', () => {
            preview.focus();
            void loadPreview();
          });
          body.replaceChildren(retryPreview);
        } finally {
          body.removeAttribute('aria-busy');
        }
      }
      const close = () => {
        preview.hidden = true;
        b.setAttribute('aria-expanded', 'false');
        if (b.disabled) {
          wrap.tabIndex = -1;
          wrap.focus();
        } else b.focus();
      };
      preview.querySelector('[data-preview-close]').addEventListener('click', close);
      preview.addEventListener('keydown', (event) => {
        if (event.key !== 'Escape' || event.defaultPrevented || event.target.closest('input, textarea, select')) return;
        event.stopPropagation();
        close();
      });
      b.addEventListener('click', () => {
        if (!preview.hidden) {
          close();
          return;
        }
        preview.hidden = false;
        b.setAttribute('aria-expanded', 'true');
        preview.focus();
        if (!body.hasChildNodes() && !body.hasAttribute('aria-busy')) void loadPreview();
      });
    });
    wrap.querySelectorAll('[data-art-download]').forEach((b) => b.addEventListener('click', async () => {
      try {
        const data2 = await (await apiPost(`/artifacts/${b.dataset.artDownload}/signed-url`, {})).json();
        if (!window.open(signedDownloadUrl(data2.url), '_blank', 'noopener')) {
          showToast({ type: 'error', title: 'Download window blocked', message: 'Allow pop-ups for Sangam, then try the download again.' });
        }
      } catch (err) {
        showToast({ type: 'error', title: 'Download failed', message: err?.message || String(err) });
      }
    }));
    wrap.querySelectorAll('[data-art-open]').forEach((button) => button.addEventListener('click', async () => {
      const { openArtifactWorkspace } = await import('../tabs/tabs.js');
      if (button.isConnected) openArtifactWorkspace(button.dataset.artOpen);
    }));
    const artifactById = new Map(arts.map((item) => [item.id, item]));
    wrap.querySelectorAll('[data-art-share]').forEach((button) => button.addEventListener('click', () =>
      openArtifactShare(button, artifactById.get(button.dataset.artShare))));
    wrap.querySelectorAll('[data-art-delete]').forEach((b) => b.addEventListener('click', async () => {
      const artifact = artifactById.get(b.dataset.artDelete);
      const approvedDelete = await showConfirmDialog({
        title: `Delete “${artifact.title}”?`,
        message: 'You can undo this straight after deleting — it comes back with its versions.',
        confirmLabel: 'Delete',
      });
      if (!approvedDelete) return;
      const restoreFocus = document.activeElement === b;
      let refreshedSelection;
      await trackArtifactWrite(wrap, state, async () => {
        let deleted;
        try {
          deleted = await (await apiDelete(`/artifacts/${encodeURIComponent(artifact.id)}`)).json().catch(() => ({}));
        } catch (err) {
          if (wrap.isConnected) showToast({ type: 'error', title: 'Delete failed', message: err?.message || String(err) });
          return;
        }
        if (!wrap.isConnected) return;
        showToast({ type: 'info', title: 'Artifact deleted',
          ...(deleted.undo_journal_id ? { action: { label: 'Undo', run: async () => {
            try {
              const result = await (await apiFetch(
                `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                { method: 'POST', headers: { 'Content-Type': 'application/json' },
                  body: '{}' })).json();
              showToast({ type: 'success', title: 'Undone',
                message: result.message || '' });
              if (wrap.isConnected) void loadArtifacts(bodyEl, state.selection);
            } catch (err) {
              showToast({ type: 'error', title: 'Could not undo',
                message: err?.message });
            }
          } } } : {}) });
        const next = state.selection === selection && arts.length === 1
          ? { ...selection, offset: Math.max(0, offset - 50) } : state.selection;
        const refresh = loadArtifacts(bodyEl, next);
        const loadingSelection = state.selection;
        if (await refresh) refreshedSelection = loadingSelection;
      });
      if (!restoreFocus || document.activeElement !== document.body || !wrap.getClientRects().length) return;
      if (b.isConnected) {
        if (!b.disabled) b.focus();
        return;
      }
      if (state.selection !== refreshedSelection) return;
      const previews = results.querySelectorAll('[data-art-view]');
      const neighbor = previews[Math.min(arts.indexOf(artifact), previews.length - 1)];
      if (neighbor) neighbor.focus();
      else {
        wrap.tabIndex = -1;
        wrap.focus();
      }
    }));
    if (paging && (offset || (data.pagination?.total || 0) > 50)) {
      const navigation = document.createElement('nav');
      navigation.className = 'artifact-pages';
      navigation.setAttribute('aria-label', 'Artifact pages');
      for (const [label, nextOffset, disabled] of [
        ['Previous artifacts', Math.max(0, offset - 50), offset === 0],
        ['Next artifacts', offset + 50, offset + 50 >= (data.pagination?.total || 0)],
      ]) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn-secondary';
        button.textContent = label;
        button.disabled = disabled;
        button.addEventListener('click', async () => {
          const current = document.activeElement;
          const updated = await loadArtifacts(bodyEl, { offset: nextOffset, paging, filters });
          if (updated && wrap.isConnected && (document.activeElement === current || document.activeElement === document.body)) {
            wrap.tabIndex = -1;
            wrap.focus();
          }
        });
        navigation.append(button);
      }
      results.append(navigation);
    }
    return true;
  } catch (err) {
    if (current()) {
      const knownResults = results.hasChildNodes();
      status.textContent = `Could not load artifacts: ${err?.message || err}.${
        knownResults ? ' Showing the previous results.' : ''}`;
      retry.hidden = false;
      retry.onclick = async () => {
        const updated = await loadArtifacts(bodyEl, { offset, paging, filters });
        if (updated && wrap.isConnected && document.activeElement === document.body) {
          wrap.tabIndex = -1;
          wrap.focus();
        }
      };
      if (document.activeElement === document.body && (previousFocus === retry || results.contains(previousFocus))) {
        retry.focus();
      }
    }
  } finally {
    if (current()) {
      for (const button of state.disabledButtons) button.disabled = false;
      state.disabledButtons.length = 0;
      state.request = undefined;
      syncArtifactDeleteControls(state);
      wrap.removeAttribute('aria-busy');
    }
  }
}

// Re-exported for the module-link checker and for tests that import it.
export { loadAll };
