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
import { copyTextToClipboard, escapeHtml, plural, setWorkspaceDraftStatus } from '../../shared/utils.js';


const EMPTY = (text) => `<p class="settings-hint">${escapeHtml(text)}</p>`;
// UI round 27: capped lists say how many they show; validation marks
// and focuses the exact field instead of only naming it in a status.
const capNote = (shown, total, noun) => (total > shown
  ? `<p class="settings-hint">Showing the first ${shown} of ${total} ${noun}.</p>` : '');
function markInvalid(field, status, message) {
  status.textContent = message;
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  field.focus();
  field.addEventListener('input', () => field.removeAttribute('aria-invalid'),
    { once: true });
}

export function renderDevQaPage(bodyEl) {
  bodyEl.innerHTML = `
    <div class="library" style="overflow-wrap:anywhere">
      <section>
        <h3>Workflow starters</h3>
        <p class="settings-hint">Copy a starter, then paste it into Create workflow in
        the Workflows section. Starter graphs use only real node types.</p>
        <div id="dqTemplates" class="kn-mem-list">${EMPTY('Loading starter templates…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqTplRetry" hidden>Retry loading starters</button>
        <p class="settings-hint" id="dqCopyStatus" role="status"></p>
      </section>
      <section>
        <h3>Security review</h3>
        <p class="settings-hint">Paste code (or pick a file) for a defensive
        static review — hardcoded secrets, injection sinks, unsafe
        deserialization, and unsafe file paths. A review aid only: a
        clean result means no known-bad pattern was found, never that
        the code is safe. Nothing is executed and nothing is stored.
        The proof-checked review goes one step further: each possible
        finding gets a small runnable proof in a safe sandbox, and only
        proven findings are reported — with a severity score, category,
        and a suggested fix. Your code itself is never run; only fixed
        Sangam-written proof scripts are.</p>
        <textarea id="dqSecCode" class="provider-key-input w-full" rows="6" spellcheck="false" autocapitalize="off" aria-label="Code to review" placeholder="Paste code here, or pick a file below."></textarea>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <select id="dqSecLang" class="provider-key-input" aria-label="Code language">
            <option value="auto">Auto-detect language</option>
            <option value="python">Python</option>
            <option value="javascript">JavaScript</option>
          </select>
          <label class="btn-secondary btn-sm" style="cursor:pointer">Pick a file
            <input type="file" id="dqSecFile" class="sr-only"></label>
          <button type="button" class="btn-secondary" id="dqSecBtn" disabled title="Paste code above first">Run scan</button>
          <button type="button" class="btn-secondary" id="dqSecPocBtn" disabled title="Paste code above first">Run proof-checked review</button>
          <button type="button" class="btn-secondary btn-sm" id="dqSecClear" aria-label="Clear the security check results">Clear</button>
        </div>
        <p class="settings-hint" id="dqSecStatus" role="status"></p>
        <div id="dqSecOut" class="kn-mem-list">${EMPTY('No code reviewed yet.')}</div>
      </section>
      <section>
        <h3>Hunt campaign</h3>
        <p class="settings-hint">A step-by-step security hunt over your
        own code, saved as it goes. It cannot start until you name what
        is in scope — your own code, your own systems, or a target you
        allow. Findings must pass a fixed seven-question check before
        they are reported, and linked findings are only ever analysed,
        never run. The hunt uses the code in the Security review box
        above.</p>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <input type="text" id="dqHuntName" class="provider-key-input flex-1" placeholder="Campaign name" aria-label="Campaign name">
          <select id="dqHuntKind" class="provider-key-input" aria-label="Scope kind">
            <option value="own-code">Own code</option>
            <option value="own-system">Own system</option>
            <option value="allowlisted">Allowlisted target</option>
          </select>
          <input type="text" id="dqHuntTarget" class="provider-key-input flex-1" placeholder="Scope target (path or host)" aria-label="Scope target">
          <input type="text" id="dqHuntAllow" class="provider-key-input flex-1" placeholder="Allowlist patterns, comma-separated" aria-label="Allowlist patterns">
          <button type="button" class="btn-secondary" id="dqHuntCreate" disabled title="Give the campaign a name and a scope target first">Start campaign</button>
        </div>
        <div style="margin-top:var(--space-4)">
          <p class="settings-hint">Before any check runs, confirm the
          rules and approve the plan. Sangam only checks your own code
          to find problems to fix — never anyone else's system.</p>
          <label><input type="checkbox" id="dqHuntRoeOwn"> This is my own
          Sangam, my own code, or a system I am allowed to test</label><br>
          <label><input type="checkbox" id="dqHuntRoeNoThird"> No other
          person's system, account or data is in scope</label><br>
          <label><input type="checkbox" id="dqHuntRoeDefensive"> This is
          only to find and fix problems in my own setup</label>
          <div class="kn-mem-controls" style="margin-top:var(--space-4)">
            <input type="text" id="dqHuntStop" class="provider-key-input flex-1" maxlength="500" placeholder="Stop rule — e.g. stop at the first confirmed problem and report it" aria-label="Stop rule">
            <button type="button" class="btn-secondary" id="dqHuntPlan" disabled title="Start a campaign first">Show plan</button>
            <button type="button" class="btn-secondary" id="dqHuntApprove" disabled title="Show the plan first">Approve plan</button>
            <button type="button" class="btn-secondary" id="dqHuntFixVerify" disabled title="Approve the plan first">Verify my fix</button>
          </div>
        </div>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <button type="button" class="btn-secondary" id="dqHuntAdvance" disabled title="Start a campaign first">Advance one stage</button>
          <button type="button" class="btn-secondary" id="dqHuntTriage" disabled title="Start a campaign first">Sort findings</button>
          <button type="button" class="btn-secondary" id="dqHuntReport" disabled title="Start a campaign first">Make report</button>
        </div>
        <div class="kn-mem-controls" style="margin-top:var(--space-4)">
          <label class="flex-1">What approach worked (needed to finish — the learn stage)
            <textarea id="dqHuntApproach" class="provider-key-input" rows="2" maxlength="4000" placeholder="Scan, then prove each finding, then check it"></textarea>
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
        <p class="settings-hint">Checks skill routing still works: each
        hint below must reach its expected skill. A failure means a
        skill change altered routing and needs a look before shipping.</p>
        <p><button type="button" class="btn-secondary btn-sm" id="dqBenchBtn">Re-run benchmark</button></p>
        <p class="settings-hint" id="dqBenchStatus" role="status"></p>
        <div id="dqBenchOut" class="kn-mem-list">${EMPTY('Loading benchmark result…')}</div>
      </section>
      <section>
        <h3>Writing check</h3>
        <p class="settings-hint">Paste text to check it. Suggestions only — nothing is rewritten for you.</p>
        <textarea id="dqLintText" class="provider-key-input w-full" rows="4" aria-label="Text to check"></textarea>
        <button type="button" class="btn-secondary" id="dqLintBtn" style="margin-top:var(--space-4)" disabled title="Paste text above first">Check writing</button>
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
          <input type="url" inputmode="url" id="dqSvcUrl" class="provider-key-input flex-1" placeholder="https://localhost:PORT/health" aria-label="Service URL">
          <button type="submit" class="btn-secondary" id="dqSvcBtn" disabled title="Give the service a name and address first">Register</button>
        </form>
        <p class="settings-hint" id="dqSvcStatus" role="status"></p>
        <div id="dqSvcOut" class="kn-mem-list">${EMPTY('Loading registered services…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqSvcRetry" hidden>Retry loading services</button>
      </section>
      <section>
        <h3>Webhook notifications</h3>
        <p class="settings-hint">Messages your other apps or services send to Sangam
        at a special web address (called a webhook) — not the notification
        inbox (command palette: Open notifications).</p>
        <div id="dqNotifOut" class="kn-mem-list">${EMPTY('Loading webhook notifications…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqNotifRetry" hidden>Retry loading notifications</button>
      </section>
      <section>
        <h3>Chat organisation</h3>
        <p class="settings-hint">Chat folders group chats — they never move chat history.
        Prompts live in Library › Prompts.</p>
        <p><button type="button" class="btn-secondary btn-sm" id="dqSeePrompts">See prompts in Library</button></p>
        <div id="dqChatOut" class="kn-mem-list">${EMPTY('Loading chat folders…')}</div>
        <button type="button" class="btn-secondary btn-sm" id="dqChatRetry" hidden>Retry loading folders</button>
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

  // Every typed field on the page counts as a draft, so closing the
  // tab warns instead of silently dropping hunt/review words too.
  const anyDraft = () => [...root.querySelectorAll('textarea, input[type="text"]')]
    .some((field) => field.value);
  // FIX28-C: a greyed button says why (title), and stops saying
  // it once it works again.
  const why = (btn, reason) => { btn.title = btn.disabled ? reason : ''; };
  function syncDraft() {
    lintButton.disabled = lintPending || !lintText.value.trim();
    why(lintButton, lintPending ? 'Checking your text…' : 'Paste text above first');
    serviceButton.disabled = registerPending || !serviceName.value.trim() || !serviceUrl.value.trim();
    why(serviceButton, registerPending ? 'Registering…' : 'Give the service a name and address first');
    serviceRetry.disabled = registerPending || retryPending;
    setWorkspaceDraftStatus(root, anyDraft());
    root.toggleAttribute('data-workspace-pending-action', lintPending || registerPending);
  }

  lintText.addEventListener('input', () => {
    lintRevision += 1;
    if (!lintPending) lintStatus.textContent = '';
    show('#dqLintOut', EMPTY(lintText.value.trim() ? 'Check this version of the text.' : 'No text checked yet.'));
    syncDraft();
  });

  // P3-75 review tools: scope / dependencies / retrieval diagnosis.
  // UI round 27: one check at a time (a slow earlier answer cannot
  // overwrite a newer one), empty inputs mark their field, and
  // editing after a result labels it as the earlier inputs' result.
  const rvOut = find('#dqRvOut');
  const rvStatus = find('#dqRvStatus');
  const rvShow = (html) => { rvOut.innerHTML = html; };
  const rvButtons = [find('#dqRvScopeBtn'), find('#dqRvDepBtn'), find('#dqRvRagBtn')];
  let rvBusy = false;
  let rvHasResult = false;
  const rvFields = ['#dqRvIntent', '#dqRvDiff', '#dqRvManifest', '#dqRvQuery', '#dqRvAnswer']
    .map((id) => find(id));
  rvFields.forEach((field) => field.addEventListener('input', () => {
    if (rvHasResult && !rvBusy) {
      rvStatus.textContent = 'Your inputs changed — the result below is for your earlier inputs. Run the check again for these words.';
    }
  }));
  async function runReview(button, validate, request, render) {
    if (rvBusy) return;
    if (!validate()) return;
    rvBusy = true;
    rvButtons.forEach((btn) => { btn.disabled = true; });
    rvStatus.textContent = 'Checking…';
    const snapshot = rvFields.map((field) => field.value).join('\n');
    try {
      const data = await request();
      render(data);
      rvHasResult = true;
      if (rvFields.map((field) => field.value).join('\n') !== snapshot) {
        rvStatus.textContent += ' Your inputs changed during the check — this result is for your earlier inputs.';
      }
    } catch (err) {
      rvStatus.textContent = err?.message || String(err);
    } finally {
      rvBusy = false;
      rvButtons.forEach((btn) => { btn.disabled = false; });
    }
  }
  rvButtons[0].addEventListener('click', () => runReview(rvButtons[0], () => {
    if (!find('#dqRvIntent').value.trim()) {
      markInvalid(find('#dqRvIntent'), rvStatus, 'Type the stated intent first.');
      return false;
    }
    if (!find('#dqRvDiff').value.trim()) {
      markInvalid(find('#dqRvDiff'), rvStatus, 'Paste the diff first.');
      return false;
    }
    return true;
  }, async () => (await apiPost('/review/scope-creep', {
    diff: find('#dqRvDiff').value, intent: find('#dqRvIntent').value,
  })).json(), (data) => {
    const summary = data.summary || {};
    const files = Array.isArray(data.files) ? data.files : [];
    rvStatus.textContent = `Keep ${summary.keep ?? 0} · split ${summary.split ?? 0} · justify ${summary.justify ?? 0}`;
    rvShow((files.slice(0, 50).map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.verdict)}</strong> ${escapeHtml(f.path)}` +
      `${(f.flags || []).length ? ` — ${escapeHtml(f.flags.join(', '))}` : ''}</div>`).join('')
      || EMPTY('No files in diff.')) + capNote(Math.min(50, files.length), files.length, 'files'));
  }));
  rvButtons[1].addEventListener('click', () => runReview(rvButtons[1], () => {
    if (!find('#dqRvManifest').value.trim()) {
      markInvalid(find('#dqRvManifest'), rvStatus, 'Paste the manifest first.');
      return false;
    }
    return true;
  }, async () => (await apiPost('/review/dependency-check', {
    manifest: find('#dqRvManifest').value, kind: 'requirements',
  })).json(), (data) => {
    const findings = Array.isArray(data.findings) ? data.findings : [];
    rvStatus.textContent = `${(data.dependencies || []).length} dependencies · ${plural(findings.length, 'finding')}`;
    rvShow((findings.slice(0, 50).map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.kind)}</strong> ${escapeHtml(f.detail)} ${escapeHtml(f.fix)}</div>`).join('')
      || EMPTY('No surface footguns found.')) + capNote(Math.min(50, findings.length), findings.length, 'findings'));
  }));
  rvButtons[2].addEventListener('click', () => runReview(rvButtons[2], () => {
    if (!find('#dqRvQuery').value.trim()) {
      markInvalid(find('#dqRvQuery'), rvStatus, 'Type the retrieval question first.');
      return false;
    }
    return true;
  }, async () => (await apiPost('/review/rag-diagnosis', {
    query: find('#dqRvQuery').value, answer: find('#dqRvAnswer').value, chunks: [],
  })).json(), (data) => {
    const findings = Array.isArray(data.findings) ? data.findings : [];
    rvStatus.textContent = `Stage: ${data.stage} (${data.confidence} confidence)`;
    rvShow((findings.slice(0, 50).map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.signal)}</strong> ${escapeHtml(f.detail)}<p class="settings-hint">${escapeHtml(f.fix)}</p></div>`).join('')
      || EMPTY('No retrieval problem signals found.')) + capNote(Math.min(50, findings.length), findings.length, 'findings'));
  }));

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
      show('#rtOut', (results.length ? results.slice(0, 50).map((r) => `
        <div class="kn-mem-row" data-rt-probe="${escapeHtml(r.id)}"><strong>${escapeHtml(r.name)}</strong> — ${escapeHtml(r.category_label || r.category)} — ${r.passed ? 'Passed' : 'Failed'} (${escapeHtml(r.outcome || '')})
        <p class="settings-hint">${escapeHtml(r.note || '')} ${r.detection && r.detection.flagged ? `Detector flagged it (score ${escapeHtml(String(r.detection.score))}).` : 'Detector did not flag it.'}</p></div>`).join('')
        : EMPTY('The probe run returned no results.')) + capNote(Math.min(50, results.length), results.length, 'probes'));
      rtStatus.textContent = 'Probe run complete.';
    } catch {
      rtStatus.textContent = find('#rtScore').textContent.trim()
        ? 'Probe run failed. Try again — the score below is from the previous run.'
        : 'Probe run failed. Try again.';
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
      show('#dqLintOut', issues.length ? issues.slice(0, 50).map((i) => `
        <div class="kn-mem-row"><strong>${escapeHtml(i.rule)}</strong>: ${escapeHtml(i.quote || '')}
        ${i.suggestion ? `<p class="settings-hint">${escapeHtml(i.suggestion)}</p>` : ''}</div>`).join('')
        : '');
      if (issues.length > 50) {
        find('#dqLintOut').insertAdjacentHTML('beforeend',
          capNote(50, issues.length, 'issues'));
      }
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
  // UI round 27: a scan belongs to the exact code sent. Editing,
  // picking a file, or clearing during the check means the returning
  // findings are for earlier code and must not pose as current.
  let secRevision = 0;

  // P3-14: PoC-validated review — stages, validated findings (CVSS +
  // OWASP + PoC output + suggested fix patch), and unvalidated
  // candidates with the reason each one could not be demonstrated.
  function renderPocReview(data) {
    const summary = data.summary || {};
    const validated = data.validated || [];
    const unvalidated = data.unvalidated || [];
    const stages = (data.stages || []).map((s) => escapeHtml(s.name)).join(' → ');
    secStatus.textContent = `Proof-checked review complete: ${summary.validated || 0} proven, `
      + `${summary.unvalidated || 0} not proven, of ${plural(summary.candidates || 0, 'possible finding')}.`
      + ` Highest proven severity score: ${summary.max_cvss ?? 0}.`;
    const stageHtml = stages
      ? `<p class="settings-hint">Stages: ${stages}</p>` : '';
    const validatedHtml = validated.length ? validated.slice(0, 50).map((f) => `
      <div class="kn-mem-row"><strong>${escapeHtml(f.severity)}</strong> — ${escapeHtml(f.rule)}
      <span class="settings-hint">${escapeHtml(f.file)}:${escapeHtml(String(f.line))}</span>
      <span class="settings-hint">CVSS ${escapeHtml(String(f.cvss ? f.cvss.score : ''))} ${escapeHtml(f.cvss ? f.cvss.severity : '')} — ${escapeHtml(f.owasp ? `${f.owasp.id} ${f.owasp.title}` : '')}</span>
      <pre>${escapeHtml(f.evidence || '')}</pre>
      <p class="settings-hint">Proof (${escapeHtml(f.poc ? f.poc.template : '')}):</p>
      <pre>${escapeHtml(f.poc ? f.poc.output || '' : '')}</pre>
      <p class="settings-hint">Suggested fix (review before applying — never auto-applied):</p>
      <pre>${escapeHtml(f.fix_patch || '')}</pre>
      <p class="settings-hint">${escapeHtml(f.validation_scope || '')}</p></div>`).join('')
      : '<p class="settings-hint">No finding validated — nothing is reported as a finding.</p>';
    const validatedCap = capNote(Math.min(50, validated.length), validated.length, 'validated findings');
    const unvalidatedHtml = unvalidated.length ? `<p class="settings-hint">Unvalidated candidates (listed, not reported as findings):</p>`
      + unvalidated.slice(0, 50).map((f) => `
      <div class="kn-mem-row">${escapeHtml(f.rule)}
      <span class="settings-hint">${escapeHtml(f.file)}:${escapeHtml(String(f.line))}</span>
      <p class="settings-hint">${escapeHtml(f.unvalidated_reason || '')}</p></div>`).join('') : '';
    show('#dqSecOut', stageHtml + validatedHtml + validatedCap + unvalidatedHtml
      + capNote(Math.min(50, unvalidated.length), unvalidated.length, 'unvalidated candidates'));
  }

  function renderFindings(data) {
    const findings = data.findings || [];
    const summary = data.summary || { total: 0, by_severity: {} };
    secStatus.textContent = findings.length
      ? `Scan complete: ${plural(summary.total, 'finding')} — `
        + `${summary.by_severity.high || 0} high, `
        + `${summary.by_severity.medium || 0} medium, `
        + `${summary.by_severity.low || 0} low.`
      : 'Scan complete: no known-bad patterns found in this code.';
    show('#dqSecOut', (findings.length ? findings.slice(0, 50).map((f) => `
      <div class="kn-mem-row"><strong>${escapeHtml(f.severity)}</strong> — ${escapeHtml(f.rule)}
      <span class="settings-hint">${escapeHtml(f.file)}:${escapeHtml(String(f.line))}</span>
      <pre>${escapeHtml(f.evidence || '')}</pre>
      <p class="settings-hint">${escapeHtml(f.recommendation || '')}</p></div>`).join('')
      : EMPTY('No known-bad patterns found in this code.'))
      + capNote(Math.min(50, findings.length), findings.length, 'findings'));
  }

  function syncSecDraft() {
    secBtn.disabled = secPending || !secCode.value.trim();
    secPocBtn.disabled = secPending || !secCode.value.trim();
    why(secBtn, secPending ? 'Review running…' : 'Paste code above first');
    why(secPocBtn, secPending ? 'Review running…' : 'Paste code above first');
    setWorkspaceDraftStatus(root, anyDraft());
    root.toggleAttribute('data-workspace-pending-action',
      lintPending || registerPending || secPending);
  }

  secCode.addEventListener('input', () => {
    secRevision += 1;
    if (!secPending) secStatus.textContent = '';
    syncSecDraft();
  });
  secFile.addEventListener('change', () => {
    const file = secFile.files && secFile.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      secRevision += 1;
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
    secRevision += 1;
    secCode.value = '';
    secFile.value = '';
    secStatus.textContent = '';
    show('#dqSecOut', EMPTY('No code reviewed yet.'));
    syncSecDraft();
  });
  secBtn.addEventListener('click', async () => {
    if (secBtn.disabled) return;
    secPending = true;
    const revision = secRevision;
    secStatus.textContent = 'Scanning code…';
    syncSecDraft();
    try {
      // apiPost (not bare apiFetch): the JSON Content-Type header is
      // what lets FastAPI parse the body — without it the scan 422s.
      const data = await (await apiPost('/security-review/scan', {
        code: secCode.value,
        language: secLang.value === 'auto' ? null : secLang.value,
      })).json();
      if (revision !== secRevision) {
        secStatus.textContent = 'The code changed during the check, so that result was for your earlier code and is not shown. Run the check again for this code.';
      } else renderFindings(data);
    } catch {
      secStatus.textContent = revision !== secRevision
        ? 'The code changed during the check and the check did not finish. Run it again for this code.'
        : 'Scan failed. Try again.';
    } finally {
      secPending = false;
      syncSecDraft();
    }
  });

  secPocBtn.addEventListener('click', async () => {
    if (secPocBtn.disabled) return;
    secPending = true;
    const revision = secRevision;
    secStatus.textContent = 'Running proof-checked review — checking each possible finding…';
    syncSecDraft();
    try {
      const data = await (await apiPost('/security-review/poc-run', {
        code: secCode.value,
        language: secLang.value === 'auto' ? null : secLang.value,
      })).json();
      if (revision !== secRevision) {
        secStatus.textContent = 'The code changed during the check, so that result was for your earlier code and is not shown. Run the check again for this code.';
      } else renderPocReview(data);
    } catch {
      secStatus.textContent = revision !== secRevision
        ? 'The code changed during the check and the check did not finish. Run it again for this code.'
        : 'Proof-checked review failed. Try again.';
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
  // FIX28-C: stage ids are backend words; people see plain ones.
  const HUNT_STAGE_LABELS = { new: 'new', sync: 'gathering',
    'brain-init': 'preparing', analyze: 'analysing', surface: 'surfacing',
    hunt: 'hunting', validate: 'checking', chain: 'linking',
    report: 'reporting', dupcheck: 'de-duplicating', submit: 'submitting',
    learn: 'learning' };
  const stageLabel = (stage) => HUNT_STAGE_LABELS[stage] || stage;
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
  const huntRoeOwn = find('#dqHuntRoeOwn');
  const huntRoeNoThird = find('#dqHuntRoeNoThird');
  const huntRoeDefensive = find('#dqHuntRoeDefensive');
  const huntStop = find('#dqHuntStop');
  const huntPlan = find('#dqHuntPlan');
  const huntApprove = find('#dqHuntApprove');
  const huntFixVerify = find('#dqHuntFixVerify');
  let huntPlanHash = '';
  let huntPlanApproved = false;
  let huntId = null;
  let huntCurrent = 'new';
  let huntPending = false;

  function renderHunt(data) {
    huntId = data.id;
    huntCurrent = data.current_stage || 'new';
    const engagement = (data.scope || {}).engagement || {};
    huntPlanHash = engagement.plan_hash || '';
    huntPlanApproved = engagement.status === 'approved';
    const gated = (data.findings || []).filter((f) => f.gate_status === 'gated');
    const reportable = (data.findings || []).filter((f) => f.gate_status === 'reportable');
    huntStatus.textContent = `Campaign “${data.name}” — stage ${stageLabel(huntCurrent)} `
      + `(${(data.stages || []).map(stageLabel).join(' → ') || 'new'}). `
      + `${plural((data.findings || []).length, 'finding')}, ${reportable.length} reportable, `
      + `${gated.length} gated, ${plural((data.chains || []).length, 'chain')}.`;
    const gatedHtml = gated.length ? `<p class="settings-hint">Gated findings (held, never reported):</p>`
      + gated.slice(0, 50).map((f) => `<div class="kn-mem-row"><strong>${escapeHtml(f.rule)}</strong> — ${escapeHtml(f.title)}
        <p class="settings-hint">Failed: ${escapeHtml((f.gate_failed || []).join(', '))}</p></div>`).join('') : '';
    const chainHtml = (data.chains || []).length ? `<p class="settings-hint">Chains (analytic only, never executed):</p>`
      + data.chains.slice(0, 50).map((c) => `<div class="kn-mem-row">${escapeHtml(c.summary)}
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
    const roeOk = huntRoeOwn.checked && huntRoeNoThird.checked
      && huntRoeDefensive.checked && huntStop.value.trim();
    huntPlan.disabled = huntPending || !huntId || !roeOk;
    huntApprove.disabled = huntPending || !huntId || !huntPlanHash
      || huntPlanApproved;
    huntFixVerify.disabled = huntPending || !huntId
      || !huntPlanApproved || !secCode.value.trim();
    why(huntPlan, !huntId ? 'Start a campaign first'
      : !roeOk ? 'Tick all three rules and write the stop rule first' : 'Working…');
    why(huntApprove, huntPlanApproved ? 'Plan already approved'
      : !huntPlanHash ? 'Show the plan first' : 'Working…');
    why(huntFixVerify, !huntPlanApproved ? 'Approve the plan first'
      : !secCode.value.trim() ? 'Paste the fixed code in the Security review box first' : 'Working…');
    huntReport.disabled = huntPending || !huntId;
    why(huntCreate, huntPending ? 'Starting…' : 'Give the campaign a name and a scope target first');
    why(huntAdvance, !huntId ? 'Start a campaign first'
      : learnBlocked ? 'Write what approach worked first'
        : huntCurrent === 'learn' ? 'This is the last stage' : 'Working…');
    why(huntTriage, huntPending ? 'Working…' : 'Start a campaign first');
    why(huntReport, huntPending ? 'Working…' : 'Start a campaign first');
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
      secCode.focus();
      return;
    }
    if (next === 'learn' && !huntApproach.value.trim()) {
      huntStatus.textContent = 'The learn stage needs an approach — write what worked in the approach box first.';
      huntApproach.focus();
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
      const done = `Triage complete: ${result.passed} passed, `
        + `${(result.gated || []).length} gated of ${plural(result.triaged, 'finding')}.`;
      try {
        const data = await get(`/hunt-campaigns/${huntId}`);
        renderHunt(data);
        huntStatus.textContent = `${done} ${huntStatus.textContent}`;
      } catch {
        // Triage itself finished; saying it failed would invite a
        // duplicate run. Name the refresh as the part that failed.
        huntStatus.textContent = `${done} Sangam could not refresh the campaign view — advance or render the report to see it.`;
      }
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
      show('#dqHuntOut', data.rendered
        ? `<pre>${escapeHtml(data.rendered)}</pre>`
        : EMPTY('The report came back empty. Advance the campaign, then render it again.'));
      huntStatus.textContent = data.rendered
        ? 'Report rendered from the canonical campaign record.'
        : 'The report was empty — nothing is shown as a report.';
    } catch {
      huntStatus.textContent = 'Report failed. Try again.';
    } finally {
      huntPending = false;
      syncHuntDraft();
    }
  });

  [huntRoeOwn, huntRoeNoThird, huntRoeDefensive].forEach((box) =>
    box.addEventListener('change', syncHuntDraft));
  huntStop.addEventListener('input', syncHuntDraft);
  secCode.addEventListener('input', syncHuntDraft);
  huntPlan.addEventListener('click', async () => {
    if (huntPlan.disabled) return;
    huntPending = true; syncHuntDraft();
    try {
      const data = await (await apiPost(`/hunt-campaigns/${huntId}/engagement-plan`, {
        confirm_own_or_authorized: huntRoeOwn.checked,
        confirm_no_third_party: huntRoeNoThird.checked,
        confirm_defensive_only: huntRoeDefensive.checked,
        checks: ['static-scan', 'poc-validate'],
        stop_conditions: huntStop.value.trim(),
      })).json();
      if (data.detail) throw new Error(data.detail);
      huntPlanHash = data.engagement.plan_hash;
      huntPlanApproved = false;
      huntStatus.textContent = 'Plan shown — nothing has run. '
        + 'Approve this exact plan to allow the checks.';
    } catch (err) {
      huntStatus.textContent = `Could not show the plan: ${err?.message || err}`;
    } finally { huntPending = false; syncHuntDraft(); }
  });
  huntApprove.addEventListener('click', async () => {
    if (huntApprove.disabled) return;
    huntPending = true; syncHuntDraft();
    try {
      const data = await (await apiPost(
        `/hunt-campaigns/${huntId}/engagement-plan/approve`,
        { confirm: true, plan_hash: huntPlanHash })).json();
      if (data.detail) throw new Error(data.detail);
      huntPlanApproved = true;
      huntStatus.textContent = 'Plan approved. The checking stages '
        + 'may now run on code you paste in.';
    } catch (err) {
      huntStatus.textContent = `Could not approve: ${err?.message || err}`;
    } finally { huntPending = false; syncHuntDraft(); }
  });
  huntFixVerify.addEventListener('click', async () => {
    if (huntFixVerify.disabled) return;
    huntPending = true; syncHuntDraft();
    try {
      const data = await (await apiPost(`/hunt-campaigns/${huntId}/fix-verify`, {
        code: secCode.value,
        language: secLang.value === 'auto' ? null : secLang.value,
      })).json();
      if (data.detail) throw new Error(data.detail);
      huntStatus.textContent = data.fix_verification.summary;
    } catch (err) {
      huntStatus.textContent = `Fix check failed: ${err?.message || err}`;
    } finally { huntPending = false; syncHuntDraft(); }
  });
  syncHuntDraft();
  root.querySelectorAll('textarea, input[type="text"]').forEach((field) => {
    field.addEventListener('input', () => setWorkspaceDraftStatus(root, anyDraft()));
  });

  const benchBtn = find('#dqBenchBtn');
  let benchHasResult = false;
  const loadBenchmark = async () => {
    const status = find('#dqBenchStatus');
    benchPending = true;
    benchBtn.disabled = true;
    benchBtn.title = 'Check running…';
    status.textContent = 'Running benchmark…';
    try {
      const data = await get('/security-review/routing-benchmark');
      status.textContent = '';
      benchHasResult = true;
      const failures = data.failures || [];
      show('#dqBenchOut', `
        <div class="kn-mem-row"><strong>${escapeHtml(String(data.passed))} / ${escapeHtml(String(data.total))} routing cases passed</strong>
        ${failures.length ? `<p class="settings-hint">${escapeHtml(plural(failures.length, 'failing case'))} — a skill change altered routing:</p>`
          + failures.slice(0, 50).map((f) => `<div class="kn-mem-row">Hint “${escapeHtml(f.hint)}” — expected ${escapeHtml(f.expected)}, got ${escapeHtml(String(f.got))}</div>`).join('')
          : '<p class="settings-hint">Every hint routes to its expected skill.</p>'}
        ${capNote(Math.min(50, failures.length), failures.length, 'failing cases')}</div>`);
    } catch {
      if (benchHasResult) {
        status.textContent = 'Could not re-run the benchmark — showing the previous result below.';
      } else {
        status.textContent = 'Could not run the benchmark.';
        show('#dqBenchOut', EMPTY('Benchmark result unavailable. Use Re-run benchmark to try again.'));
      }
    } finally {
      benchPending = false;
      benchBtn.disabled = false;
      benchBtn.title = '';
    }
  };
  benchBtn.addEventListener('click', () => {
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
      show('#dqSvcOut', (list.length ? list.slice(0, 50).map((s) => `
        <div class="kn-mem-row"><strong>${escapeHtml(s.name)}</strong> — ${escapeHtml(s.url)}
        <button class="btn-secondary" data-svc-check="${escapeHtml(s.id)}">Probe now</button>
        <span data-svc-result="${escapeHtml(s.id)}"></span></div>`).join('')
        : EMPTY('No services registered yet.'))
        + capNote(Math.min(50, list.length), list.length, 'services'));
      root.querySelectorAll('[data-svc-check]').forEach((btn) => btn.addEventListener('click', async () => {
        if (btn.dataset.probeBusy) return;
        btn.dataset.probeBusy = '1';
        btn.disabled = true;
        const out = find(`[data-svc-result="${CSS.escape(btn.dataset.svcCheck)}"]`);
        if (out) out.textContent = ' Probing…';
        try {
          const r = await (await apiFetch(`/devqa/platform/services/${encodeURIComponent(btn.dataset.svcCheck)}/check`, { method: 'POST' })).json();
          if (out) out.textContent = ` ${r.status} (HTTP ${r.http_code ?? 'no response'})`;
        } catch { if (out) out.textContent = ' Probe failed. Try again.'; }
        finally { delete btn.dataset.probeBusy; btn.disabled = false; }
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

  // UI round 27: starters / notifications / folders load with a
  // retry in place (not a dead end), capped lists with showing
  // notes, and focus kept when the retry button hides on success.
  async function loadList({ path, out, retry, loading, failed, render }) {
    if (retry.dataset.busy) return;
    retry.dataset.busy = '1';
    retry.disabled = true;
    const hadFocus = document.activeElement === retry;
    if (!find(out).dataset.loaded) show(out, EMPTY(loading));
    try {
      const data = await get(path);
      render(data);
      find(out).dataset.loaded = '1';
      retry.hidden = true;
      if (hadFocus && (document.activeElement === document.body
          || document.activeElement === retry)) {
        (find(out).querySelector('button') || retry.closest('section')
          .querySelector('h3')).focus?.();
      }
    } catch {
      if (!find(out).dataset.loaded) show(out, EMPTY(failed));
      retry.hidden = false;
      if (hadFocus) retry.focus();
    } finally {
      delete retry.dataset.busy;
      retry.disabled = false;
    }
  }
  const tplRetry = find('#dqTplRetry');
  const loadTemplates = () => loadList({
    path: '/devqa/workflow-templates', out: '#dqTemplates', retry: tplRetry,
    loading: 'Loading starter templates…',
    failed: 'Could not load starter templates.',
    render: (tpl) => {
      const list = tpl.templates || [];
      // D-TAB-7: each starter gets a Copy button — the copy names the real
      // flow (paste into Create workflow in Workflows); the raw JSON stays
      // visible in the <details> for inspection.
      show('#dqTemplates', (list.length ? list.slice(0, 24).map((t, i) => `
      <div class="kn-mem-row"><strong>${escapeHtml(t.label)}</strong>
      <p class="settings-hint">${escapeHtml(t.desc)}</p>
      <button type="button" class="btn-secondary btn-sm" data-copy-starter="${i}" aria-label="Copy definition of ${escapeHtml(t.label)}">Copy definition</button>
      <details><summary aria-label="Starter definition (JSON) for ${escapeHtml(t.label)}">Starter definition (JSON)</summary><pre tabindex="0" role="region" aria-label="Starter definition for ${escapeHtml(t.label)}">${escapeHtml(JSON.stringify(t.definition, null, 2))}</pre></details></div>`).join('')
      : EMPTY('No starter templates are available right now.'))
      + capNote(Math.min(24, list.length), list.length, 'starters'));
      root.querySelectorAll('[data-copy-starter]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          if (btn.dataset.busy) return;
          btn.dataset.busy = '1';
          btn.disabled = true;
          const status = find('#dqCopyStatus');
          const definition = JSON.stringify(list[Number(btn.dataset.copyStarter)].definition, null, 2);
          try {
            await copyTextToClipboard(definition);
            status.textContent = 'Definition copied — paste it into Create workflow in Workflows.';
          } catch {
            status.textContent = 'Could not copy. Open the starter graph (JSON) below and copy it manually.';
          } finally {
            delete btn.dataset.busy;
            btn.disabled = false;
          }
        });
      });
    },
  });
  tplRetry.addEventListener('click', loadTemplates);
  void loadTemplates();
  void loadServices();

  const notifRetry = find('#dqNotifRetry');
  const loadNotifications = () => loadList({
    path: '/devqa/platform/notifications', out: '#dqNotifOut', retry: notifRetry,
    loading: 'Loading webhook notifications…',
    failed: 'Could not load notifications.',
    render: (data) => {
      const list = data.notifications || [];
      show('#dqNotifOut', (list.length ? list.slice(0, 50).map((n) => `
      <div class="kn-mem-row"><strong>${escapeHtml(n.title)}</strong>
      <p class="settings-hint">${escapeHtml(n.body || '')} — ${escapeHtml(n.source)}${n.read ? ' (read)' : ''}</p></div>`).join('')
      : EMPTY('No messages from your other apps yet. They need a secret code set up on the server first, so only your apps can send them.'))
      + capNote(Math.min(50, list.length), list.length, 'notifications'));
    },
  });
  notifRetry.addEventListener('click', loadNotifications);
  void loadNotifications();

  // D-TAB-9: chat folders only — the prompt-templates list used to live
  // here as a read-only duplicate of Library › Prompts; the button above
  // is the labelled link to that canonical home instead.
  const chatRetry = find('#dqChatRetry');
  const loadFolders = () => loadList({
    path: '/devqa/chat/folders', out: '#dqChatOut', retry: chatRetry,
    loading: 'Loading chat folders…',
    failed: 'Could not load chat folders.',
    render: (folders) => {
      const list = folders.folders || [];
      const fl = list.slice(0, 50).map((f) => `<div class="kn-mem-row"><strong>Folder: ${escapeHtml(f.name)}</strong><p class="settings-hint">${plural((f.chat_ids || []).length, 'chat')}</p></div>`).join('');
      show('#dqChatOut', (fl || EMPTY('No chat folders yet — create one from the API or here later; folders group chats, they never move chat history.'))
        + capNote(Math.min(50, list.length), list.length, 'folders'));
    },
  });
  chatRetry.addEventListener('click', loadFolders);
  void loadFolders();
}
