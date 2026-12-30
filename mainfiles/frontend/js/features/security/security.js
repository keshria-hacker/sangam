/**
 * Security section page for the Work hub — Batch 2 (security).
 *
 * Own-systems-only testing: runs need an allowlist entry first, are
 * created PENDING, and only execute after a separate approval. The
 * report button shows the validation gate error honestly (it lists
 * the findings that block the report) instead of hiding it.
 * Catalog entries are data only: nothing here installs or runs tools.
 */
import { apiDelete, apiGet, apiPost, getApiBaseUrl } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { wireGuardedDownloadLinks } from '../../shared/downloads.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';


function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}

const PHASES = ['recon', 'vuln-hunter', 'validator', 'reporter'];

function errText(err) {
  if (err && err.detail && typeof err.detail === 'object') {
    const blocked = (err.detail.unvalidated || []).map((f) => f.title).join(', ');
    return `${err.detail.error || 'Report refused'}${blocked ? `: ${blocked}` : ''}`;
  }
  // FIX5-SCREENS: err.message is the plain wording http.js already
  // chose (generic for 5xx); a string err.detail is raw server text
  // and must never reach the screen ahead of it.
  return (err && err.message) || 'Something went wrong. Try again.';
}

export async function renderSecurityPage(bodyEl) {
  bodyEl.innerHTML = `
    <section class="library">
      <p class="settings-hint">1 Allow &rarr; 2 Create &rarr; 3 Approve &rarr; 4 Report</p>
      <p class="settings-hint">Test only systems you own: add the target to the allowlist, create a run (it stays pending), then approve it. High-risk catalog tools are disabled by default and are data only — Sangam does not install or run them for you.</p>
      <h3>Allowlist</h3>
      <form id="secAllowForm" class="field-stack">
        <label>Host pattern <input type="text" id="secAllowHost" placeholder="example.com or *.example.com" aria-label="Allowlist host pattern" required></label>
        <label>Note <input type="text" id="secAllowNote" placeholder="My own staging site" aria-label="Allowlist note"></label>
        <button type="submit" class="btn" aria-label="Add target: add to the allowlist">Add target</button>
      </form>
      <div id="secAllowList" role="region" aria-label="Allowlist targets"><p class="settings-hint" role="status">Loading allowed targets…</p></div>
      <h3>Scope check</h3>
      <p class="settings-hint">Check a target against a scope file first. In scope still
      needs its own per-run approval; out of scope is rejected, not warned about.</p>
      <div class="kn-mem-controls">
        <input type="text" id="secScopeTarget" class="provider-key-input flex-1" placeholder="Target host, e.g. example.com" aria-label="Target host">
        <input type="text" id="secScopeDomains" class="provider-key-input flex-1" placeholder="In-scope domains, comma-separated" aria-label="In-scope domains">
        <button type="button" class="btn-secondary" id="secScopeBtn">Check scope</button>
      </div>
      <div id="secScopeOut" class="kn-mem-list"><p class="settings-hint">No scope checked yet.</p></div>
      <h3>Tool catalog (data only)</h3>
      <div id="secCatalog" role="region" aria-label="Security tool catalog"><p class="settings-hint">Loading…</p></div>
      <h3>New run</h3>
      <form id="secRunForm" class="field-stack">
        <label>Target <input type="text" id="secRunTarget" class="provider-key-input" placeholder="https://staging.example.com" aria-label="Run target" required></label>
        <label>Scope <input type="text" id="secRunScope" class="provider-key-input" placeholder="Staging only, no production" aria-label="Run scope"></label>
        <label>Tool class
          <select id="secRunClass" class="provider-key-input" aria-label="Tool class">
            <option value="recon">recon (passive only)</option>
            <option value="scan">scan (catalogued, not auto-run in v1)</option>
            <option value="browser-automation">browser-automation</option>
            <option value="browser-security-test">browser-security-test</option>
          </select>
        </label>
        <label><input type="checkbox" id="secBrowserAuto"> Approve browser automation for this run</label>
        <label><input type="checkbox" id="secBrowserSec"> Approve browser security-test for this run</label>
        <button type="submit" class="btn" aria-label="Create run (pending): create a security run">Create run (pending)</button>
      </form>
      <h3>Past checks</h3>
      <div id="secRuns" role="region" aria-label="Past security checks"><p class="settings-hint" role="status">Loading past checks…</p></div>
    </section>`;

  const allowEl = bodyEl.querySelector('#secAllowList');
  const catalogEl = bodyEl.querySelector('#secCatalog');
  const runsEl = bodyEl.querySelector('#secRuns');

  // SG-0009: the allowlist, run and scope-check inputs hold unsaved
  // (unsubmitted) text until their form is submitted. Track each group
  // against its own baseline so a successful submit clears only that
  // group's dirty state; a failed submit keeps the text dirty. Wiring
  // this into setWorkspaceDraftStatus gives the tab dot, the close
  // confirm and beforeunload protection for free (tabs.js / utils.js).
  const readAllow = () => JSON.stringify([
    bodyEl.querySelector('#secAllowHost').value,
    bodyEl.querySelector('#secAllowNote').value,
  ]);
  const readRun = () => JSON.stringify([
    bodyEl.querySelector('#secRunTarget').value,
    bodyEl.querySelector('#secRunScope').value,
    bodyEl.querySelector('#secRunClass').value,
    bodyEl.querySelector('#secBrowserAuto').checked,
    bodyEl.querySelector('#secBrowserSec').checked,
  ]);
  const readScope = () => JSON.stringify([
    bodyEl.querySelector('#secScopeTarget').value,
    bodyEl.querySelector('#secScopeDomains').value,
  ]);
  let allowBaseline = readAllow();
  let runBaseline = readRun();
  let scopeBaseline = readScope();
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl,
    readAllow() !== allowBaseline || readRun() !== runBaseline || readScope() !== scopeBaseline);
  bodyEl.querySelector('#secAllowForm').addEventListener('input', syncDraft);
  bodyEl.querySelector('#secRunForm').addEventListener('input', syncDraft);
  bodyEl.querySelector('#secRunForm').addEventListener('change', syncDraft);
  bodyEl.querySelector('#secScopeTarget').addEventListener('input', syncDraft);
  bodyEl.querySelector('#secScopeDomains').addEventListener('input', syncDraft);

  async function loadAllowlist() {
    try {
      const data = await (await apiGet('/security/allowlist')).json();
      allowEl.innerHTML = (data.targets || []).length ? `<ul>${data.targets.map((t) => `
        <li>${escapeHtml(t.host_pattern)}${t.note ? ` — ${escapeHtml(t.note)}` : ''}
        <button type="button" class="btn" data-del-allow="${escapeHtml(t.id)}" aria-label="Delete allowlist target ${escapeHtml(t.host_pattern)}">Delete</button></li>`).join('')}</ul>`
        : '<p class="settings-hint">No allowlist targets yet. Nothing can run until you add one.</p>';
      allowEl.querySelectorAll('[data-del-allow]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try {
          await apiDelete(`/security/allowlist/${b.dataset.delAllow}`);
          showToast({ message: 'Allowlist target deleted' });
          await loadAllowlist();
        } catch (err) {
          showToast({ type: 'error', title: 'Allowlist target could not be deleted',
            message: errText(err) });
          b.disabled = false;
        }
      }));
    } catch (err) {
      allowEl.innerHTML = `<p class="settings-hint" role="alert">${escapeHtml(errText(err))}
        <button type="button" class="btn-secondary btn-sm" data-allow-retry>Try again</button></p>`;
      allowEl.querySelector('[data-allow-retry]')?.addEventListener('click', loadAllowlist);
    }
  }

  async function loadCatalog() {
    try {
      const data = await (await apiGet('/security/catalog')).json();
      catalogEl.innerHTML = `<ul>${(data.tools || []).map((t) => `
        <li><strong>${escapeHtml(t.name)}</strong> (${escapeHtml(t.category)}, risk ${escapeHtml(t.risk)})
        — ${escapeHtml(t.description)}
        <button type="button" class="btn" data-tool-cat="${escapeHtml(t.name)}" data-enabled="${t.enabled ? 'false' : 'true'}" aria-label="${t.enabled ? 'Disable' : 'Enable'} ${escapeHtml(t.name)}">${t.enabled ? 'Disable' : 'Enable'}</button></li>`).join('')}</ul>
        <p class="settings-hint">Never offered here: ${(data.exclusions || []).join(', ')}.</p>`;
      catalogEl.querySelectorAll('[data-tool-cat]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try {
          await apiPost(`/security/catalog/${b.dataset.toolCat}/enable`, { enabled: b.dataset.enabled === 'true' });
          await loadCatalog();
        } catch (err) {
          showToast({ type: 'error', title: 'That tool could not be changed',
            message: errText(err) });
          b.disabled = false;
        }
      }));
    } catch (err) {
      catalogEl.innerHTML = `<p class="settings-hint" role="alert">${escapeHtml(errText(err))}
        <button type="button" class="btn-secondary btn-sm" data-catalog-retry>Try again</button></p>`;
      catalogEl.querySelector('[data-catalog-retry]')?.addEventListener('click', loadCatalog);
    }
  }

  async function loadRuns() {
    try {
      const data = await (await apiGet('/security/runs')).json();
      if (!(data.runs || []).length) {
        runsEl.innerHTML = '<p class="settings-hint">No security runs yet.</p>';
        return;
      }
      runsEl.innerHTML = await Promise.all(data.runs.map(async (r) => {
        let findingsHtml = '';
        try {
          const f = await (await apiGet(`/security/runs/${r.id}/findings`)).json();
          findingsHtml = (f.findings || []).map((x) => `
            <li>${escapeHtml(x.title)} [${escapeHtml(x.severity)}] — ${escapeHtml(x.status)}${x.validation_verdict ? ` (${escapeHtml(x.validation_verdict)})` : ''}
            <button type="button" class="btn" data-validate="${escapeHtml(x.id)}" aria-label="Validate PASS: finding ${escapeHtml(x.title)}">Validate PASS</button></li>`).join('');
        } catch { findingsHtml = ''; }
        // SG-0656 (D-BR2-5): the handoff for a detected barrier — kind
        // + blocked URL + what the user can do next. Credentials are
        // never filled in automatically; the review flow is the only
        // credential path, and abandoning needs nothing (the run is
        // already finished).
        let barrierHtml = '';
        try {
          const b = await (await apiGet(`/security/runs/${r.id}/browser/barrier`)).json();
          if (b.barrier) {
            barrierHtml = `<p><strong>Access blocked: ${escapeHtml(b.barrier.kind)}</strong>${b.barrier.url ? ` at ${escapeHtml(b.barrier.url)}` : ''}</p>
              <p>The run stopped here — no credentials were entered, nothing was retried, and the barrier was not bypassed.</p>
              <p>What you can do next:</p>
              <ul><li>Provide credentials through the review flow: run the browser again on this run with a reviewed action list (review first, then run it with the review_id) — credentials are supplied through that review, never filled in automatically.</li>
              <li>Abandon this run — it is already finished; nothing further runs.</li></ul>`;
          }
        } catch { barrierHtml = ''; }
        // P3-17: the post-run judge verdict — success/failure, the
        // injection / bot-block flags, and gotchas (lessons for the
        // next run). The unavailable state renders honestly instead
        // of inventing a verdict.
        let judgeHtml = '';
        try {
          const j = await (await apiGet(`/security/runs/${r.id}/browser/judge`)).json();
          if (j.judge) {
            const v = j.judge;
            const verdict = !v.available ? 'Judge unavailable'
              : v.success ? 'Judge: passed' : 'Judge: failed';
            judgeHtml = `<p><strong>${escapeHtml(verdict)}</strong>${v.available && v.failure_reason ? ` — ${escapeHtml(v.failure_reason)}` : ''}</p>
              <p>${escapeHtml(v.description || '')}</p>
              ${v.model ? `<p>Model: ${escapeHtml(v.model)}</p>` : ''}
              ${v.prompt_injection_detected ? '<p><strong>Prompt injection detected in page content.</strong></p>' : ''}
              ${v.bot_block_or_captcha_detected ? '<p><strong>Bot block or CAPTCHA detected.</strong></p>' : ''}
              ${(v.gotchas || []).length ? `<p>Lessons for the next run:</p><ul>${v.gotchas.map((g) => `<li>${escapeHtml(g)}</li>`).join('')}</ul>` : ''}`;
          }
        } catch { judgeHtml = ''; }
        // P3-42: the verified-action replay report — the latest
        // `browser.replayed` audit row carries the compact report
        // (status + per-step outcomes + model calls). Rendered next
        // to the judge block; a missing/parsable row renders nothing.
        let replayHtml = '';
        try {
          const a = await (await apiGet(`/security/runs/${r.id}/audit`)).json();
          const rows = (a.audit || []).filter((x) => x.action === 'browser.replayed');
          const last = rows[rows.length - 1];
          if (last && last.poc_reference) {
            const rep = JSON.parse(last.poc_reference);
            const label = { replayed: 'Replay: all steps replayed',
              healed: 'Replay: a renamed control healed',
              needs_agent: 'Replay: the agent is needed',
              failed: 'Replay: failed' }[rep.status] || `Replay: ${rep.status}`;
            replayHtml = `<p><strong>${escapeHtml(label)}</strong> — recording ${escapeHtml(rep.recording || '')} · ${Number(rep.model_calls || 0)} model calls</p>
              <ul>${(rep.steps || []).map((s) => `<li>Step ${Number(s.index) + 1}${s.target ? ` (${escapeHtml(s.target)})` : ''}: ${escapeHtml(s.status)}</li>`).join('')}</ul>
              ${rep.fingerprint_changed ? '<p>The app changed since this recording was made (fingerprint differs) — the live page check is what decided each step.</p>' : ''}`;
          }
        } catch { replayHtml = ''; }
        const next = PHASES[PHASES.indexOf(r.phase) + 1];
        return `<article>
          <h4>${escapeHtml(r.target)}</h4>
          <p>Status: ${escapeHtml(r.status)} · Phase: ${escapeHtml(r.phase)} · Tool: ${escapeHtml(r.tool_class)} · Isolation: ${escapeHtml(r.isolation || 'not run yet')}</p>
          ${r.isolation_warning ? `<p class="settings-hint"><strong>Isolation warning:</strong> ${escapeHtml(r.isolation_warning)}</p>` : ''}
          ${r.status === 'pending' ? `<button type="button" class="btn" data-approve="${escapeHtml(r.id)}" aria-label="Approve &amp; run: run for ${escapeHtml(r.target)}">Approve &amp; run</button>` : ''}
          ${next ? `<button type="button" class="btn" data-phase="${escapeHtml(r.id)}" data-next="${escapeHtml(next)}" aria-label="Advance to ${escapeHtml(next)}">Advance to ${escapeHtml(next)}</button>` : ''}
          <button type="button" class="btn" data-report="${escapeHtml(r.id)}" aria-label="Build report for ${escapeHtml(r.target)}">Build report</button>
          <ul>${findingsHtml}</ul>
          <div data-report-out="${escapeHtml(r.id)}" role="region" aria-label="Report output"></div>
          ${barrierHtml ? `<div data-barrier="${escapeHtml(r.id)}" role="region" aria-label="Access barrier for ${escapeHtml(r.target)}">${barrierHtml}</div>` : ''}
          ${judgeHtml ? `<div data-judge="${escapeHtml(r.id)}" role="region" aria-label="Browser judge verdict for ${escapeHtml(r.target)}">${judgeHtml}</div>` : ''}
          ${replayHtml ? `<div data-replay="${escapeHtml(r.id)}" role="region" aria-label="Browser replay report for ${escapeHtml(r.target)}">${replayHtml}</div>` : ''}
          <div data-downloads="${escapeHtml(r.id)}" role="region" aria-label="Downloads for ${escapeHtml(r.target)}">
            <button type="button" class="btn" data-show-downloads="${escapeHtml(r.id)}" aria-expanded="false" aria-controls="security-downloads-${escapeHtml(r.id)}" aria-label="Show downloads for ${escapeHtml(r.target)}">Show downloads</button>
            <div data-downloads-list="${escapeHtml(r.id)}" id="security-downloads-${escapeHtml(r.id)}" hidden></div>
          </div>
        </article>`;
      })).then((parts) => parts.join(''));
      runsEl.querySelectorAll('[data-approve]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try { await apiPost(`/security/runs/${b.dataset.approve}/approve`, {}); showToast({ message: 'Run approved and executed' }); }
        catch (err) { showToast({ type: 'error', message: errText(err) }); }
        await loadRuns();
      }));
      runsEl.querySelectorAll('[data-phase]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try { await apiPost(`/security/runs/${b.dataset.phase}/phase`, { phase: b.dataset.next }); }
        catch (err) { showToast({ type: 'error', message: errText(err) }); }
        await loadRuns();
      }));
      runsEl.querySelectorAll('[data-report]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        const out = runsEl.querySelector(`[data-report-out="${b.dataset.report}"]`);
        try {
          const rep = await (await apiPost(`/security/runs/${b.dataset.report}/report`, {})).json();
          out.innerHTML = `<pre>${escapeHtml(rep.report_markdown || '')}</pre>`;
        } catch (err) { out.innerHTML = `<p class="settings-hint">${escapeHtml(errText(err))}</p>`; }
        finally { b.disabled = false; }
      }));
      runsEl.querySelectorAll('[data-validate]').forEach((b) => b.addEventListener('click', async () => {
        if (b.disabled) return;
        b.disabled = true;
        try {
          await apiPost(`/security/findings/${b.dataset.validate}/validate`, { verdict: 'PASS', notes: 'Validated from Security page' });
          await loadRuns();
        } catch (err) {
          showToast({ type: 'error', title: 'Could not validate that finding', message: errText(err) });
          b.disabled = false;
        }
      }));
      // SG-0652 (D-BR2-3): per-run downloads — the owner-checked list
      // endpoint, same-origin links to the serve endpoint (never a
      // server path). Fetched on demand, not with the run list.
      runsEl.querySelectorAll('[data-show-downloads]').forEach((b) => b.addEventListener('click', async () => {
        const list = runsEl.querySelector(`[data-downloads-list="${b.dataset.showDownloads}"]`);
        if (!list) return;
        const open = list.hidden;
        b.setAttribute('aria-expanded', String(open));
        if (!open) { list.hidden = true; return; }
        list.hidden = false;
        list.innerHTML = '<p class="settings-hint">Loading downloads…</p>';
        try {
          const data = await (await apiGet(`/security/runs/${b.dataset.showDownloads}/downloads`)).json();
          const files = data.downloads || [];
          list.innerHTML = files.length
            ? `<ul>${files.map((f) => `<li><a class="media-download-link" href="${getApiBaseUrl()}/security/runs/${encodeURIComponent(b.dataset.showDownloads)}/downloads/${encodeURIComponent(f.filename)}" download="${escapeHtml(f.filename)}">${escapeHtml(f.filename)}</a> · ${Number(f.size_bytes).toLocaleString()} bytes</li>`).join('')}</ul>`
            : '<p class="settings-hint">No downloads saved for this run yet.</p>';
          // RAJ judge: a gone file / ended sign-in saved the
          // error reply as the download (the RAJ-D media fix).
          wireGuardedDownloadLinks(list, (message) => showToast(
            { type: 'error', title: 'Download failed', message }));
        } catch (err) {
          list.innerHTML = `<p class="settings-hint">Could not load downloads: ${escapeHtml(errText(err))}</p>`;
        }
      }));
    } catch (err) { runsEl.innerHTML = `<p class="settings-hint">${escapeHtml(errText(err))}</p>`; }
  }

  // Scope check, moved here from Dev & QA so Security is the single home
  // for security work (same endpoint, same wording, same approval note).
  bodyEl.querySelector('#secScopeBtn').addEventListener('click', async () => {
    const out = bodyEl.querySelector('#secScopeOut');
    const targetEl = bodyEl.querySelector('#secScopeTarget');
    const domainsEl = bodyEl.querySelector('#secScopeDomains');
    const target = targetEl.value.trim();
    const domains = domainsEl.value.split(',').map((s) => s.trim()).filter(Boolean);
    if (!target || !domains.length) {
      out.innerHTML = '<p class="settings-hint">Enter a target host and at least one in-scope domain.</p>';
      markInvalid(target ? domainsEl : targetEl);
      return;
    }
    try {
      const data = await (await apiPost('/devqa/security/scope/check', { target, scope: { domains } })).json();
      out.innerHTML = data.allowed
        ? `<p class="settings-hint">In scope: ${escapeHtml(target)} matches the scope file. A run still needs its own per-run approval.</p>`
        : `<p class="settings-hint">OUT OF SCOPE: ${escapeHtml(target)} does not match the scope file. A run against it would be rejected, not warned about.</p>`;
    } catch (e) { out.innerHTML = `<p class="settings-hint">Scope check failed: ${escapeHtml(e?.message || 'Sangam did not say why. Try again.')}</p>`; }
  });

  bodyEl.querySelector('#secAllowForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const submitBtn = e.target.querySelector('[type="submit"]');
    if (submitBtn.disabled) return;
    const hostInput = bodyEl.querySelector('#secAllowHost');
    if (!hostInput.value.trim()) {
      showToast({ type: 'error', title: 'Enter a host pattern first' });
      markInvalid(hostInput);
      return;
    }
    submitBtn.disabled = true;
    try {
      await apiPost('/security/allowlist', {
        host_pattern: hostInput.value.trim(),
        note: bodyEl.querySelector('#secAllowNote').value,
      });
      showToast({ message: 'Allowlist target added' });
      allowBaseline = readAllow();
      syncDraft();
    } catch (err) { showToast({ type: 'error', message: errText(err) }); }
    finally { submitBtn.disabled = false; }
    await loadAllowlist();
  });
  bodyEl.querySelector('#secRunForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const submitBtn = e.target.querySelector('[type="submit"]');
    if (submitBtn.disabled) return;
    const runTarget = bodyEl.querySelector('#secRunTarget');
    if (!runTarget.value.trim()) {
      showToast({ type: 'error', title: 'Enter a target first' });
      markInvalid(runTarget);
      return;
    }
    submitBtn.disabled = true;
    try {
      await apiPost('/security/runs', {
        target: runTarget.value.trim(),
        scope: bodyEl.querySelector('#secRunScope').value,
        tool_class: bodyEl.querySelector('#secRunClass').value,
        browser_automation_approved: bodyEl.querySelector('#secBrowserAuto').checked,
        browser_security_approved: bodyEl.querySelector('#secBrowserSec').checked,
      });
      showToast({ message: 'Run created (pending — approve it to execute)' });
      runBaseline = readRun();
      syncDraft();
    } catch (err) { showToast({ type: 'error', message: errText(err) }); }
    finally { submitBtn.disabled = false; }
    await loadRuns();
  });

  await Promise.all([loadAllowlist(), loadCatalog(), loadRuns()]);
}
