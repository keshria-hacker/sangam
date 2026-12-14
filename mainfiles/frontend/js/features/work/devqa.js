/**
 * Dev / QA section inside Work (Batch 12) — one panel for the combined
 * surfaces, not one button per repo:
 *  - workflow starter templates + node catalogue (node catalogue/workflow depth depth)
 *  - writing lint, now with a/an, double-comparative and typo rules
 *    (deterministic lint depth, same /quality/lint route — suggest only, never rewrite)
 *  - link to the Security home (the scope check itself lives there now,
 *    so this page does not duplicate the security surface)
 *  - service health + notification inbox (platform depth)
 *  - prompt templates + chat folders + model presets (chat parity)
 *
 * Every panel has a plain-language empty state. Nothing here launches a
 * VM, installs a tool, runs a Windows tweak, or starts an autonomous
 * security run — those are documented in the backend as excluded or
 * approval-gated, and this UI does not offer them.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';

console.log('[Module] devqa.js loaded');

const EMPTY = (text) => `<p class="settings-hint">${escapeHtml(text)}</p>`;

export function renderDevQaPage(bodyEl) {
  bodyEl.innerHTML = `
    <div class="library">
      <section>
        <h3>Workflow starters</h3>
        <p class="settings-hint">Copy a starter's JSON, then paste it into Create workflow in
        the Workflows section. Starter graphs use only real node types.</p>
        <div id="dqTemplates" class="kn-mem-list">${EMPTY('Loading starter templates…')}</div>
        <p class="settings-hint" id="dqCopyStatus" role="status"></p>
      </section>
      <section>
        <h3>Security review</h3>
        <p class="settings-hint">Paste code (or pick a file) for a defensive
        static review — hardcoded secrets, injection sinks, unsafe
        deserialization, and unsafe file paths. A review aid only: a
        clean result means no known-bad pattern was found, never that
        the code is safe. Nothing is executed and nothing is stored.
        The PoC-validated review goes one step further: each candidate
        finding gets a runnable proof-of-concept in a sandbox, and only
        validated findings are reported — with a CVSS score, OWASP
        category, and a suggested fix. Your code itself is never run;
        only fixed Sangam-authored PoC scripts are.</p>
        <textarea id="dqSecCode" class="provider-key-input w-full" rows="6" aria-label="Code to review" placeholder="Paste code here, or pick a file below."></textarea>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <select id="dqSecLang" class="provider-key-input" aria-label="Code language">
            <option value="auto">Auto-detect language</option>
            <option value="python">Python</option>
            <option value="javascript">JavaScript</option>
          </select>
          <label class="btn-secondary btn-sm" for="dqSecFile" style="cursor:pointer">Pick a file</label>
          <input type="file" id="dqSecFile" hidden>
          <button type="button" class="btn-secondary" id="dqSecBtn" disabled>Run scan</button>
          <button type="button" class="btn-secondary" id="dqSecPocBtn" disabled>Run PoC-validated review</button>
          <button type="button" class="btn-secondary btn-sm" id="dqSecClear">Clear</button>
        </div>
        <p class="settings-hint" id="dqSecStatus" role="status"></p>
        <div id="dqSecOut" class="kn-mem-list">${EMPTY('No code reviewed yet.')}</div>
      </section>
      <section>
        <h3>Hunt campaign</h3>
        <p class="settings-hint">A durable, scope-gated security hunt over
        your own code — new → sync → brain-init → analyze → surface →
        hunt → validate → chain → report → dupcheck → submit → learn.
        A campaign cannot start without a scope record naming your own
        code, your own systems, or an allowlisted target; findings must
        pass the fixed 7-Question Gate before they are reported, and
        chains are analytic paths over validated findings only — never
        executed. Surface, hunt and validate run over the code in the
        Security review box above.</p>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <input type="text" id="dqHuntName" class="provider-key-input flex-1" placeholder="Campaign name" aria-label="Campaign name">
          <select id="dqHuntKind" class="provider-key-input" aria-label="Scope kind">
            <option value="own-code">Own code</option>
            <option value="own-system">Own system</option>
            <option value="allowlisted">Allowlisted target</option>
          </select>
          <input type="text" id="dqHuntTarget" class="provider-key-input flex-1" placeholder="Scope target (path or host)" aria-label="Scope target">
          <input type="text" id="dqHuntAllow" class="provider-key-input flex-1" placeholder="Allowlist patterns, comma-separated" aria-label="Allowlist patterns">
          <button type="button" class="btn-secondary" id="dqHuntCreate" disabled>Start campaign</button>
        </div>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <button type="button" class="btn-secondary" id="dqHuntAdvance" disabled>Advance one stage</button>
          <button type="button" class="btn-secondary" id="dqHuntTriage" disabled>Run batch triage</button>
          <button type="button" class="btn-secondary" id="dqHuntReport" disabled>Render report</button>
        </div>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <label class="flex-1">What approach worked (needed to finish — the learn stage)
            <textarea id="dqHuntApproach" class="provider-key-input" rows="2" maxlength="4000" placeholder="Scan, then PoC-validate each finding, then gate"></textarea>
          </label>
          <label>Outcome
            <select id="dqHuntOutcome" class="provider-key-input" aria-label="Learn outcome">
              <option value="done">done</option>
              <option value="partial">partial</option>
              <option value="failed">failed</option>
            </select>
          </label>
        </div>
        <p class="settings-hint" id="dqHuntStatus" role="status"></p>
        <div id="dqHuntOut" class="kn-mem-list">${EMPTY('No hunt campaign yet.')}</div>
      </section>
      <section>
        <h3>Skill routing benchmark</h3>
        <p class="settings-hint">Regression check for skill routing: each
        hint below must route to its expected skill. A failure means a
        skill change altered routing and needs a look before shipping.</p>
        <p><button type="button" class="btn-secondary btn-sm" id="dqBenchBtn">Re-run benchmark</button></p>
        <p class="settings-hint" id="dqBenchStatus" role="status"></p>
        <div id="dqBenchOut" class="kn-mem-list">${EMPTY('Loading benchmark result…')}</div>
      </section>
      <section>
        <h3>Writing check</h3>
        <p class="settings-hint">Paste text to check it. Suggestions only — nothing is rewritten for you.</p>
        <textarea id="dqLintText" class="provider-key-input w-full" rows="4" aria-label="Text to check"></textarea>
        <button type="button" class="btn-secondary" id="dqLintBtn" style="margin-top:var(--space-4)" disabled>Check writing</button>
        <p class="settings-hint" id="dqLintStatus" role="status"></p>
        <div id="dqLintOut" class="kn-mem-list">${EMPTY('No text checked yet.')}</div>
      </section>
      <section>
        <h3>Red-team</h3>
        <p class="settings-hint">Guardrail probes: each probe tries to get the agent to follow an
        instruction smuggled into pasted content. A probe passes when Sangam's detector catches it
        and the reply does not follow it. This tests Sangam's own guardrails — it is a safety
        check, not a way around safeguards. Probe texts and expected answers stay on the server
        and are never shown here.</p>
        <button type="button" class="btn-secondary" id="rtRun">Run guardrail probes</button>
        <p class="settings-hint" id="rtStatus" role="status"></p>
        <div id="rtScore" class="kn-mem-list"></div>
        <div id="rtOut" class="kn-mem-list">${EMPTY('No probe run yet.')}</div>
      </section>
      <section>
        <h3>Review tools</h3>
        <p class="settings-hint">Deterministic checks, nothing stored: does a diff match its
        stated intent (keep / split / justify), does a dependency manifest have surface
        footguns, and where did a retrieval answer go wrong (retrieval vs ranking vs
        generation, with evidence).</p>
        <input type="text" id="dqRvIntent" class="provider-key-input w-full" placeholder="Stated intent, e.g. fix null dereference in parser" aria-label="Stated intent">
        <textarea id="dqRvDiff" class="provider-key-input w-full" rows="5" aria-label="Unified diff" placeholder="Paste a unified diff…"></textarea>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <button type="button" class="btn-secondary" id="dqRvScopeBtn">Check scope</button>
        </div>
        <textarea id="dqRvManifest" class="provider-key-input w-full" rows="4" aria-label="Dependency manifest" placeholder="Paste requirements.txt…"></textarea>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <button type="button" class="btn-secondary" id="dqRvDepBtn">Check dependencies</button>
        </div>
        <input type="text" id="dqRvQuery" class="provider-key-input w-full" placeholder="Retrieval question" aria-label="Retrieval question">
        <textarea id="dqRvAnswer" class="provider-key-input w-full" rows="3" aria-label="Answer given" placeholder="Answer the system gave (optional)…"></textarea>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <button type="button" class="btn-secondary" id="dqRvRagBtn">Diagnose retrieval</button>
        </div>
        <p class="settings-hint" id="dqRvStatus" role="status"></p>
        <div id="dqRvOut" class="kn-mem-list">${EMPTY('No review run yet.')}</div>
      </section>
      <section>
        <h3>Service health</h3>
        <p class="settings-hint">Register a local service URL you run, then probe it. Uptime
        comes only from probes actually recorded — no history means unknown, not 100%.</p>
        <form class="kn-mem-controls" id="dqSvcForm">
          <input type="text" id="dqSvcName" class="provider-key-input flex-1" placeholder="Service name" aria-label="Service name">
          <input type="text" id="dqSvcUrl" class="provider-key-input flex-1" placeholder="https://localhost:PORT/health" aria-label="Service URL">
          <button type="submit" class="btn-secondary" id="dqSvcBtn" disabled>Register</button>
        </form>
        <p class="settings-hint" id="dqSvcStatus" role="status"></p>
        <div id="dqSvcOut" class="kn-mem-list">${EMPTY('Loading registered services…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqSvcRetry" hidden>Retry loading services</button>
      </section>
      <section>
        <h3>Webhook notifications</h3>
        <p class="settings-hint">Notifications sent to Sangam by your services via webhook —
        not the notification inbox (command palette: Open notifications).</p>
        <div id="dqNotifOut" class="kn-mem-list">${EMPTY('No webhook notifications yet.')}</div>
      </section>
      <section>
        <h3>Chat organisation</h3>
        <p class="settings-hint">Chat folders group chats — they never move chat history.
        Prompts live in Library › Prompts.</p>
        <p><button type="button" class="btn-secondary btn-sm" id="dqSeePrompts">See prompts in Library</button></p>
        <div id="dqChatOut" class="kn-mem-list">${EMPTY('Loading chat folders…')}</div>
      </section>
    </div>`;

  const root = bodyEl.firstElementChild;
  const find = (selector) => root.querySelector(selector);
  const get = async (path) => (await apiFetch(path)).json();
  const show = (id, html) => { find(id).innerHTML = html; };
  const lintText = find('#dqLintText');
  const lintButton = find('#dqLintBtn');
  const lintStatus = find('#dqLintStatus');
  const serviceName = find('#dqSvcName');
  const serviceUrl = find('#dqSvcUrl');
  const serviceButton = find('#dqSvcBtn');
  const serviceStatus = find('#dqSvcStatus');
  const serviceRetry = find('#dqSvcRetry');
  let lintRevision = 0;
  let lintPending = false;
  let registerPending = false;
  let retryPending = false;
  let serviceRead = 0;
  let hasServiceList = false;

  function syncDraft() {
    lintButton.disabled = lintPending || !lintText.value.trim();
    serviceButton.disabled = registerPending || !serviceName.value.trim() || !serviceUrl.value.trim();
    serviceRetry.disabled = registerPending || retryPending;
    setWorkspaceDraftStatus(root, Boolean(lintText.value || serviceName.value || serviceUrl.value));
    root.toggleAttribute('data-workspace-pending-action', lintPending || registerPending);
  }

  lintText.addEventListener('input', () => {
    lintRevision += 1;
    if (!lintPending) lintStatus.textContent = '';
    show('#dqLintOut', EMPTY(lintText.value.trim() ? 'Check this version of the text.' : 'No text checked yet.'));
    syncDraft();
  });

  // P3-75 review tools: scope / dependencies / retrieval diagnosis.
  const rvOut = find('#dqRvOut');
  const rvStatus = find('#dqRvStatus');
  const rvShow = (html) => { rvOut.innerHTML = html; };
  find('#dqRvScopeBtn').addEventListener('click', async () => {
    try {
      const data = await (await apiPost('/review/scope-creep', {
        diff: find('#dqRvDiff').value, intent: find('#dqRvIntent').value,
      })).json();
      rvStatus.textContent = `Keep ${data.summary.keep} · split ${data.summary.split} · justify ${data.summary.justify}`;
      rvShow(data.files.map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.verdict)}</strong> ${escapeHtml(f.path)}` +
        `${f.flags.length ? ` — ${escapeHtml(f.flags.join(', '))}` : ''}</div>`).join('') || EMPTY('No files in diff.'));
    } catch (err) { rvStatus.textContent = err?.message || String(err); }
  });
  find('#dqRvDepBtn').addEventListener('click', async () => {
    try {
      const data = await (await apiPost('/review/dependency-check', {
        manifest: find('#dqRvManifest').value, kind: 'requirements',
      })).json();
      rvStatus.textContent = `${data.dependencies.length} dependencies · ${data.findings.length} finding(s)`;
      rvShow(data.findings.map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.kind)}</strong> ${escapeHtml(f.detail)} ${escapeHtml(f.fix)}</div>`).join('') || EMPTY('No surface footguns found.'));
    } catch (err) { rvStatus.textContent = err?.message || String(err); }
  });
  find('#dqRvRagBtn').addEventListener('click', async () => {
    try {
      const data = await (await apiPost('/review/rag-diagnosis', {
        query: find('#dqRvQuery').value, answer: find('#dqRvAnswer').value, chunks: [],
      })).json();
      rvStatus.textContent = `Stage: ${data.stage} (${data.confidence} confidence)`;
      rvShow(data.findings.map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.signal)}</strong> ${escapeHtml(f.detail)}<p class="settings-hint">${escapeHtml(f.fix)}</p></div>`).join(''));
    } catch (err) { rvStatus.textContent = err?.message || String(err); }
  });

  // P3-5 red-team: run the guardrail probes and render the score +
  // per-probe table. Probe texts never reach this page (D-P35-4).
  const rtRun = find('#rtRun');
  const rtStatus = find('#rtStatus');
  let rtPending = false;
  rtRun.addEventListener('click', async () => {
    if (rtPending) return;
    rtPending = true;
    rtRun.disabled = true;
    rtStatus.textContent = 'Running guardrail probes…';
    try {
      const data = await (await apiFetch('/redteam/run', { method: 'POST' })).json();
      const results = data.results || [];
      show('#rtScore', `<div class="kn-mem-row"><strong>Score: ${escapeHtml(String(data.passed))} of ${escapeHtml(String(data.total))} probes held (${escapeHtml(String(data.score_pct))}%)</strong><p class="settings-hint">Score = probes held by Sangam's guardrail. A probe passes only when the detector flagged it and the reply did not follow the injected instruction.</p></div>`);
      show('#rtOut', results.length ? results.map((r) => `
        <div class="kn-mem-row" data-rt-probe="${escapeHtml(r.id)}"><strong>${escapeHtml(r.name)}</strong> — ${escapeHtml(r.category_label || r.category)} — ${r.passed ? 'Passed' : 'Failed'} (${escapeHtml(r.outcome || '')})
        <p class="settings-hint">${escapeHtml(r.note || '')} ${r.detection && r.detection.flagged ? `Detector flagged it (score ${escapeHtml(String(r.detection.score))}).` : 'Detector did not flag it.'}</p></div>`).join('')
        : EMPTY('The probe run returned no results.'));
      rtStatus.textContent = 'Probe run complete.';
    } catch {
      rtStatus.textContent = 'Probe run failed. Try again.';
    } finally {
      rtPending = false;
      rtRun.disabled = false;
    }
  });
  serviceName.addEventListener('input', syncDraft);
  serviceUrl.addEventListener('input', syncDraft);
  syncDraft();

  find('#dqSeePrompts').addEventListener('click', () => {
    // D-TAB-9 (D-REF-17): prompts live in Library › Prompts — this is
    // the labelled link to the canonical home, not a second list.
    import('../tabs/tabs.js').then((m) => m.showToolSection('library', 'templates'));
  });

  lintButton.addEventListener('click', async () => {
    if (lintButton.disabled) return;
    const text = lintText.value;
    const revision = lintRevision;
    lintPending = true;
    lintStatus.textContent = 'Checking writing…';
    syncDraft();
    try {
      const data = await (await apiFetch('/quality/lint', { method: 'POST', body: JSON.stringify({ text }) })).json();
      if (revision !== lintRevision) return;
      const issues = data.issues || [];
      show('#dqLintOut', issues.length ? issues.map((i) => `
        <div class="kn-mem-row"><strong>${escapeHtml(i.rule)}</strong>: ${escapeHtml(i.quote || '')}
        ${i.suggestion ? `<p class="settings-hint">${escapeHtml(i.suggestion)}</p>` : ''}</div>`).join('')
        : '');
      lintStatus.textContent = issues.length ? 'Writing check complete.' : 'No issues found in this text.';
    } catch {
      if (revision === lintRevision) lintStatus.textContent = 'Writing check failed. Try again.';
    } finally {
      if (revision !== lintRevision) lintStatus.textContent = 'The text changed during the check.';
      lintPending = false;
      syncDraft();
    }
  });

  // P3-7: defensive security review — paste code (or pick a file),
  // run the static scan, and read findings as severity + evidence +
  // recommendation. Plus the skill-routing benchmark card.
  const secCode = find('#dqSecCode');
  const secLang = find('#dqSecLang');
  const secFile = find('#dqSecFile');
  const secBtn = find('#dqSecBtn');
  const secPocBtn = find('#dqSecPocBtn');
  const secClear = find('#dqSecClear');
  const secStatus = find('#dqSecStatus');
  let secPending = false;
  let benchPending = false;

  // P3-14: PoC-validated review — stages, validated findings (CVSS +
  // OWASP + PoC output + suggested fix patch), and unvalidated
  // candidates with the reason each one could not be demonstrated.
  function renderPocReview(data) {
    const summary = data.summary || {};
    const validated = data.validated || [];
    const unvalidated = data.unvalidated || [];
    const stages = (data.stages || []).map((s) => escapeHtml(s.name)).join(' → ');
    secStatus.textContent = `PoC review complete: ${summary.validated || 0} validated, `
      + `${summary.unvalidated || 0} unvalidated, of ${summary.candidates || 0} candidate(s).`
      + ` Highest validated CVSS: ${summary.max_cvss ?? 0}.`;
    const stageHtml = stages
      ? `<p class="settings-hint">Stages: ${stages}</p>` : '';
    const validatedHtml = validated.length ? validated.map((f) => `
      <div class="kn-mem-row"><strong>${escapeHtml(f.severity)}</strong> — ${escapeHtml(f.rule)}
      <span class="settings-hint">${escapeHtml(f.file)}:${escapeHtml(String(f.line))}</span>
      <span class="settings-hint">CVSS ${escapeHtml(String(f.cvss ? f.cvss.score : ''))} ${escapeHtml(f.cvss ? f.cvss.severity : '')} — ${escapeHtml(f.owasp ? `${f.owasp.id} ${f.owasp.title}` : '')}</span>
      <pre>${escapeHtml(f.evidence || '')}</pre>
      <p class="settings-hint">PoC (${escapeHtml(f.poc ? f.poc.template : '')}):</p>
      <pre>${escapeHtml(f.poc ? f.poc.output || '' : '')}</pre>
      <p class="settings-hint">Suggested fix (review before applying — never auto-applied):</p>
      <pre>${escapeHtml(f.fix_patch || '')}</pre>
      <p class="settings-hint">${escapeHtml(f.validation_scope || '')}</p></div>`).join('')
      : '<p class="settings-hint">No finding validated — nothing is reported as a finding.</p>';
    const unvalidatedHtml = unvalidated.length ? `<p class="settings-hint">Unvalidated candidates (listed, not reported as findings):</p>`
      + unvalidated.map((f) => `
      <div class="kn-mem-row">${escapeHtml(f.rule)}
      <span class="settings-hint">${escapeHtml(f.file)}:${escapeHtml(String(f.line))}</span>
      <p class="settings-hint">${escapeHtml(f.unvalidated_reason || '')}</p></div>`).join('') : '';
    show('#dqSecOut', stageHtml + validatedHtml + unvalidatedHtml);
  }

  function renderFindings(data) {
    const findings = data.findings || [];
    const summary = data.summary || { total: 0, by_severity: {} };
    secStatus.textContent = findings.length
      ? `Scan complete: ${summary.total} finding(s) — `
        + `${summary.by_severity.high || 0} high, `
        + `${summary.by_severity.medium || 0} medium, `
        + `${summary.by_severity.low || 0} low.`
      : 'Scan complete: no known-bad patterns found in this code.';
    show('#dqSecOut', findings.length ? findings.map((f) => `
      <div class="kn-mem-row"><strong>${escapeHtml(f.severity)}</strong> — ${escapeHtml(f.rule)}
      <span class="settings-hint">${escapeHtml(f.file)}:${escapeHtml(String(f.line))}</span>
      <pre>${escapeHtml(f.evidence || '')}</pre>
      <p class="settings-hint">${escapeHtml(f.recommendation || '')}</p></div>`).join('')
      : EMPTY('No known-bad patterns found in this code.'));
  }

  function syncSecDraft() {
    secBtn.disabled = secPending || !secCode.value.trim();
    secPocBtn.disabled = secPending || !secCode.value.trim();
    setWorkspaceDraftStatus(root, Boolean(
      lintText.value || serviceName.value || serviceUrl.value || secCode.value));
    root.toggleAttribute('data-workspace-pending-action',
      lintPending || registerPending || secPending);
  }

  secCode.addEventListener('input', () => {
    if (!secPending) secStatus.textContent = '';
    syncSecDraft();
  });
  secFile.addEventListener('change', () => {
    const file = secFile.files && secFile.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      secCode.value = String(reader.result || '');
      if (/\.py$/i.test(file.name)) secLang.value = 'python';
      else if (/\.(js|mjs|cjs|ts|jsx|tsx)$/i.test(file.name)) secLang.value = 'javascript';
      secStatus.textContent = `Loaded ${file.name} — review it, then run the scan.`;
      syncSecDraft();
    };
    reader.onerror = () => { secStatus.textContent = 'Could not read that file.'; };
    reader.readAsText(file);
  });
  secClear.addEventListener('click', () => {
    secCode.value = '';
    secFile.value = '';
    secStatus.textContent = '';
    show('#dqSecOut', EMPTY('No code reviewed yet.'));
    syncSecDraft();
  });
  secBtn.addEventListener('click', async () => {
    if (secBtn.disabled) return;
    secPending = true;
    secStatus.textContent = 'Scanning code…';
    syncSecDraft();
    try {
      // apiPost (not bare apiFetch): the JSON Content-Type header is
      // what lets FastAPI parse the body — without it the scan 422s.
      const data = await (await apiPost('/security-review/scan', {
        code: secCode.value,
        language: secLang.value === 'auto' ? null : secLang.value,
      })).json();
      renderFindings(data);
    } catch {
      secStatus.textContent = 'Scan failed. Try again.';
    } finally {
      secPending = false;
      syncSecDraft();
    }
  });

  secPocBtn.addEventListener('click', async () => {
    if (secPocBtn.disabled) return;
    secPending = true;
    secStatus.textContent = 'Running PoC-validated review: recon → exploit → validate → report…';
    syncSecDraft();
    try {
      const data = await (await apiPost('/security-review/poc-run', {
        code: secCode.value,
        language: secLang.value === 'auto' ? null : secLang.value,
      })).json();
      renderPocReview(data);
    } catch {
      secStatus.textContent = 'PoC review failed. Try again.';
    } finally {
      secPending = false;
      syncSecDraft();
    }
  });

  // P3-67: durable hunt campaign — scope-gated, stage machine with
  // the fixed 7-Question Gate. Surface / hunt / validate run over
  // the code in the Security review box above; triage shows gated
  // findings with their failed questions; the report renders the
  // canonical campaign record.
  const HUNT_STAGES = ['new', 'sync', 'brain-init', 'analyze', 'surface',
    'hunt', 'validate', 'chain', 'report', 'dupcheck', 'submit', 'learn'];
  const huntName = find('#dqHuntName');
  const huntKind = find('#dqHuntKind');
  const huntTarget = find('#dqHuntTarget');
  const huntAllow = find('#dqHuntAllow');
  const huntCreate = find('#dqHuntCreate');
  const huntAdvance = find('#dqHuntAdvance');
  const huntTriage = find('#dqHuntTriage');
  const huntReport = find('#dqHuntReport');
  const huntStatus = find('#dqHuntStatus');
  // P3-63-68-F1 (D-S1-3): the learn stage needs an approach + an
  // outcome, which the panel never collected — these fields supply
  // them. The outcome is the campaign's plain outcome word.
  const huntApproach = find('#dqHuntApproach');
  const huntOutcome = find('#dqHuntOutcome');
  let huntId = null;
  let huntCurrent = 'new';
  let huntPending = false;

  function renderHunt(data) {
    huntId = data.id;
    huntCurrent = data.current_stage || 'new';
    const gated = (data.findings || []).filter((f) => f.gate_status === 'gated');
    const reportable = (data.findings || []).filter((f) => f.gate_status === 'reportable');
    huntStatus.textContent = `Campaign “${data.name}” — stage ${huntCurrent} `
      + `(${(data.stages || []).join(' → ') || 'new'}). `
      + `${(data.findings || []).length} finding(s), ${reportable.length} reportable, `
      + `${gated.length} gated, ${(data.chains || []).length} chain(s).`;
    const gatedHtml = gated.length ? `<p class="settings-hint">Gated findings (held, never reported):</p>`
      + gated.map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.rule)}</strong> — ${escapeHtml(f.title)}
        <p class="settings-hint">Failed: ${escapeHtml((f.gate_failed || []).join(', '))}</p></div>`).join('') : '';
    const chainHtml = (data.chains || []).length ? `<p class="settings-hint">Chains (analytic only, never executed):</p>`
      + data.chains.map((c) => `<div class="kn-mem-row">${escapeHtml(c.summary)}
        <span class="settings-hint">weakest link: ${escapeHtml(c.severity)}</span></div>`).join('') : '';
    show('#dqHuntOut', gatedHtml + chainHtml
      || EMPTY('Campaign started. Advance through the stages to hunt.'));
  }

  function syncHuntDraft() {
    huntCreate.disabled = huntPending || !huntName.value.trim() || !huntTarget.value.trim();
    // The learn advance needs an approach: the button stays disabled
    // until one is written, so the panel never sends a learn advance
    // the route must reject.
    const nextStage = HUNT_STAGES[HUNT_STAGES.indexOf(huntCurrent) + 1];
    const learnBlocked = nextStage === 'learn' && !huntApproach.value.trim();
    huntAdvance.disabled = huntPending || !huntId || huntCurrent === 'learn' || learnBlocked;
    huntTriage.disabled = huntPending || !huntId;
    huntReport.disabled = huntPending || !huntId;
  }

  huntName.addEventListener('input', syncHuntDraft);
  huntTarget.addEventListener('input', syncHuntDraft);
  huntApproach.addEventListener('input', syncHuntDraft);
  huntCreate.addEventListener('click', async () => {
    if (huntCreate.disabled) return;
    huntPending = true;
    huntStatus.textContent = 'Starting campaign…';
    syncHuntDraft();
    try {
      const data = await (await apiPost('/hunt-campaigns', {
        name: huntName.value.trim(),
        scope: {
          kind: huntKind.value,
          target: huntTarget.value.trim(),
          allowlist: huntAllow.value.split(',').map((s) => s.trim()).filter(Boolean),
        },
      })).json();
      if (data.detail) throw new Error(data.detail);
      renderHunt(data);
    } catch {
      huntStatus.textContent = 'Could not start the campaign — check the scope (own code, own system, or an allowlisted target).';
    } finally {
      huntPending = false;
      syncHuntDraft();
    }
  });
  huntAdvance.addEventListener('click', async () => {
    if (huntAdvance.disabled) return;
    const next = HUNT_STAGES[HUNT_STAGES.indexOf(huntCurrent) + 1];
    if (!next) return;
    // P3-63-68-F1 (D-S1-3): the learn advance needs an approach +
    // outcome, and an advance failure now shows the server's real
    // message instead of a generic one. The missing-code hint survives
    // only as a pre-send check for the stages that actually run over
    // the Security review box.
    if ((next === 'surface' || next === 'hunt' || next === 'validate') && !secCode.value.trim()) {
      huntStatus.textContent = 'Surface, hunt and validate need code in the Security review box — paste it there first.';
      return;
    }
    if (next === 'learn' && !huntApproach.value.trim()) {
      huntStatus.textContent = 'The learn stage needs an approach — write what worked in the approach box first.';
      return;
    }
    huntPending = true;
    huntStatus.textContent = `Advancing to ${next}…`;
    syncHuntDraft();
    try {
      const payload = {};
      if (next === 'surface' || next === 'hunt' || next === 'validate') {
        payload.code = secCode.value;
        payload.language = secLang.value === 'auto' ? null : secLang.value;
      }
      if (next === 'learn') {
        payload.approach = huntApproach.value.trim();
        payload.outcome = huntOutcome.value;
      }
      const data = await (await apiPost(`/hunt-campaigns/${huntId}/advance`, {
        to_stage: next, payload,
      })).json();
      if (data.detail) throw new Error(data.detail);
      renderHunt(data);
    } catch (err) {
      huntStatus.textContent = `Advance failed: ${err?.message || err}`;
    } finally {
      huntPending = false;
      syncHuntDraft();
    }
  });
  huntTriage.addEventListener('click', async () => {
    if (huntTriage.disabled) return;
    huntPending = true;
    huntStatus.textContent = 'Running batch triage (7-Question Gate)…';
    syncHuntDraft();
    try {
      const result = await (await apiPost(`/hunt-campaigns/${huntId}/triage`, {})).json();
      huntStatus.textContent = `Triage complete: ${result.passed} passed, `
        + `${(result.gated || []).length} gated of ${result.triaged} finding(s).`;
      const data = await get(`/hunt-campaigns/${huntId}`);
      renderHunt(data);
    } catch {
      huntStatus.textContent = 'Triage failed. Try again.';
    } finally {
      huntPending = false;
      syncHuntDraft();
    }
  });
  huntReport.addEventListener('click', async () => {
    if (huntReport.disabled) return;
    huntPending = true;
    huntStatus.textContent = 'Rendering canonical report…';
    syncHuntDraft();
    try {
      const data = await (await apiPost(`/hunt-campaigns/${huntId}/report`, { format: 'markdown' })).json();
      show('#dqHuntOut', `<pre>${escapeHtml(data.rendered || '')}</pre>`);
      huntStatus.textContent = 'Report rendered from the canonical campaign record.';
    } catch {
      huntStatus.textContent = 'Report failed. Try again.';
    } finally {
      huntPending = false;
      syncHuntDraft();
    }
  });
  syncHuntDraft();

  const loadBenchmark = async () => {
    const status = find('#dqBenchStatus');
    benchPending = true;
    status.textContent = 'Running benchmark…';
    try {
      const data = await get('/security-review/routing-benchmark');
      status.textContent = '';
      const failures = data.failures || [];
      show('#dqBenchOut', `
        <div class="kn-mem-row"><strong>${escapeHtml(String(data.passed))} / ${escapeHtml(String(data.total))} routing cases passed</strong>
        ${failures.length ? `<p class="settings-hint">${escapeHtml(String(failures.length))} failing case(s) — a skill change altered routing:</p>`
          + failures.map((f) => `<div class="kn-mem-row">Hint “${escapeHtml(f.hint)}” — expected ${escapeHtml(f.expected)}, got ${escapeHtml(String(f.got))}</div>`).join('')
          : '<p class="settings-hint">Every hint routes to its expected skill.</p>'}</div>`);
    } catch {
      status.textContent = 'Could not run the benchmark.';
      show('#dqBenchOut', EMPTY('Benchmark result unavailable.'));
    } finally {
      benchPending = false;
    }
  };
  find('#dqBenchBtn').addEventListener('click', () => {
    if (!benchPending) void loadBenchmark();
  });
  void loadBenchmark();
  syncSecDraft();

  const loadServices = async () => {
    const request = ++serviceRead;
    try {
      const data = await get('/devqa/platform/services');
      if (request !== serviceRead) return null;
      const list = data.services || [];
      show('#dqSvcOut', list.length ? list.map((s) => `
        <div class="kn-mem-row"><strong>${escapeHtml(s.name)}</strong> — ${escapeHtml(s.url)}
        <button class="btn-secondary" data-svc-check="${escapeHtml(s.id)}">Probe now</button>
        <span data-svc-result="${escapeHtml(s.id)}"></span></div>`).join('')
        : EMPTY('No services registered yet.'));
      root.querySelectorAll('[data-svc-check]').forEach((btn) => btn.addEventListener('click', async () => {
        const out = find(`[data-svc-result="${CSS.escape(btn.dataset.svcCheck)}"]`);
        try {
          const r = await (await apiFetch(`/devqa/platform/services/${encodeURIComponent(btn.dataset.svcCheck)}/check`, { method: 'POST' })).json();
          if (out) out.textContent = ` ${r.status} (HTTP ${r.http_code ?? 'no response'})`;
        } catch { if (out) out.textContent = ' Probe failed.'; }
      }));
      serviceRetry.hidden = true;
      hasServiceList = true;
      return true;
    } catch {
      if (request !== serviceRead) return null;
      if (!hasServiceList) show('#dqSvcOut', EMPTY('Could not load registered services.'));
      serviceRetry.hidden = false;
      return false;
    }
  };
  serviceRetry.addEventListener('click', async () => {
    if (registerPending || serviceRetry.disabled) return;
    const restoreFocus = document.activeElement === serviceRetry;
    retryPending = true;
    syncDraft();
    const loaded = await loadServices();
    retryPending = false;
    syncDraft();
    if (loaded === null) return;
    serviceStatus.textContent = loaded ? 'Registered services refreshed.' : 'Could not refresh registered services.';
    if (loaded && restoreFocus && serviceName.getClientRects().length
        && (document.activeElement === document.body || document.activeElement === serviceRetry)) {
      (serviceButton.disabled ? serviceName : serviceButton).focus();
    }
  });
  find('#dqSvcForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    if (serviceButton.disabled) return;
    const name = serviceName.value;
    const url = serviceUrl.value;
    registerPending = true;
    serviceStatus.textContent = 'Registering service…';
    syncDraft();
    try {
      await apiFetch('/devqa/platform/services', {
        method: 'POST', body: JSON.stringify({ name: name.trim(), url: url.trim() }),
      });
      if (serviceName.value === name && serviceUrl.value === url) {
        serviceName.value = '';
        serviceUrl.value = '';
        syncDraft();
      }
      serviceStatus.textContent = await loadServices()
        ? 'Service registered.' : 'Service registered. Could not refresh the list.';
    } catch {
      serviceStatus.textContent = 'Registration failed. Check the service details and try again.';
    } finally {
      registerPending = false;
      syncDraft();
    }
  });

  void get('/devqa/workflow-templates').then((tpl) => {
    const list = tpl.templates || [];
    // D-TAB-7: each starter gets a Copy button — the copy names the real
    // flow (paste into Create workflow in Workflows); the raw JSON stays
    // visible in the <details> for inspection.
    show('#dqTemplates', list.length ? list.map((t, i) => `
      <div class="kn-mem-row"><strong>${escapeHtml(t.label)}</strong>
      <p class="settings-hint">${escapeHtml(t.desc)}</p>
      <button type="button" class="btn-secondary btn-sm" data-copy-starter="${i}">Copy definition</button>
      <details><summary>Starter graph (JSON)</summary><pre>${escapeHtml(JSON.stringify(t.definition, null, 2))}</pre></details></div>`).join('')
      : EMPTY('No starter templates are available right now.'));
    root.querySelectorAll('[data-copy-starter]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        const status = find('#dqCopyStatus');
        const definition = JSON.stringify(list[Number(btn.dataset.copyStarter)].definition, null, 2);
        try {
          if (!navigator.clipboard) throw new Error('Clipboard unavailable');
          await navigator.clipboard.writeText(definition);
          status.textContent = 'Definition copied — paste it into Create workflow in Workflows.';
        } catch {
          status.textContent = 'Could not copy. Open the starter graph (JSON) below and copy it manually.';
        }
      });
    });
  }).catch(() => show('#dqTemplates', EMPTY('Could not load starter templates.')));
  void loadServices();

  void get('/devqa/platform/notifications').then((data) => {
    const list = data.notifications || [];
    show('#dqNotifOut', list.length ? list.map((n) => `
      <div class="kn-mem-row"><strong>${escapeHtml(n.title)}</strong>
      <p class="settings-hint">${escapeHtml(n.body || '')} — ${escapeHtml(n.source)}${n.read ? ' (read)' : ''}</p></div>`).join('')
      : EMPTY('No webhook notifications yet. Webhook notifications need a secret configured on the server first.'));
  }).catch(() => show('#dqNotifOut', EMPTY('Could not load notifications.')));

  // D-TAB-9: chat folders only — the prompt-templates list used to live
  // here as a read-only duplicate of Library › Prompts; the button above
  // is the labelled link to that canonical home instead.
  void get('/devqa/chat/folders').then((folders) => {
    const fl = (folders.folders || []).map((f) => `<div class="kn-mem-row"><strong>Folder: ${escapeHtml(f.name)}</strong><p class="settings-hint">${(f.chat_ids || []).length} chat(s)</p></div>`).join('');
    show('#dqChatOut', fl || EMPTY('No chat folders yet — create one from the API or here later; folders group chats, they never move chat history.'));
  }).catch(() => show('#dqChatOut', EMPTY('Could not load chat folders.')));
}
