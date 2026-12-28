import { apiDelete, apiFetch, apiGet, apiPost } from '../../shared/http.js';
import { downloadBlob, downloadText } from '../../shared/downloads.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { showToast } from '../../shared/toast.js';
import { plural, setWorkspaceDraftStatus, webLink } from '../../shared/utils.js';
import { pushOverlayHistory } from '../../shared/focus_trap.js';
import {
  armInlineEditorBack, disarmInlineEditorBack, editorVisible,
  readExtraDraft, saveExtraDraft, wireDetailsBack, wireFormDraft,
} from '../../shared/inline_editor_back.js';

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

const PROVIDER_LABELS = new Map([['duckduckgo', 'DuckDuckGo'], ['brave', 'Brave Search'], ['tavily', 'Tavily']]);

// RQ-D: past-research list and status line showed raw codes
// ("planned", "done"); say the state in plain words.
const STATUS_LABELS = { planned: 'Not started yet', running: 'Searching…',
  done: 'Finished', failed: 'Did not finish', cancelled: 'Cancelled' };
const statusLabel = (status) => STATUS_LABELS[status]
  || String(status || '').replaceAll('_', ' ');

/* RAB-D: a finished report could not leave Sangam — no
   download, no copy, no save-as-document; the only way out
   was selecting text in the report box by hand, losing the
   source list. The export carries everything the page shows:
   report, per-question findings, claim backing, full source
   excerpts with addresses, source notes and the search log.
   Nothing shown is silently dropped from the file. */
export function researchReportMarkdown(job) {
  const lines = [`# ${job.question || 'Research report'}`, '',
    String(job.report || '').trim(), ''];
  // RAC-D: the file claimed to carry everything the page
  // shows, but the run lines above the report — depth, scope,
  // mode, passages kept, evidence, cost — were dropped, and a
  // screenshot-read source lost that note. Carry them whole,
  // in the same plain words as the page.
  const about = [];
  const depthMode = typeof job.depth_mode === 'string' && job.depth_mode
    ? job.depth_mode : 'balanced';
  const depthCfg = job.depth_config || {};
  const depthLabel = depthMode.charAt(0).toUpperCase() + depthMode.slice(1);
  about.push(depthCfg.breadth
    ? `Depth: ${depthLabel} — ${depthCfg.breadth} questions, up to ${depthCfg.max_results} results each, ${depthCfg.max_sources} pages read, ${depthCfg.report_detail === 'summary' ? 'summary' : 'full'} report.`
    : `Depth: ${depthLabel}.`);
  about.push(job.domains?.length
    ? `Search limited to: ${job.domains.join(', ')}.`
    : 'Search scope: All web.');
  if (job.mode) {
    about.push(`Mode: ${job.mode === 'deep' ? 'Deep research' : 'Standard'}${job.planner === 'llm' ? ' · searches planned by the model' : ' · searches planned from a fixed pattern'}`);
  }
  if (job.plan_status && job.plan_status !== 'unreviewed') {
    about.push(job.plan_status === 'rejected'
      ? 'Plan: rejected by you — this research will not run until you review the plan again.'
      : `Plan: reviewed by you (${job.plan_status.replaceAll('_', ' ')}).`);
  }
  if (job.filter) {
    about.push(job.filter.no_signal
      ? `Passages read: all ${job.filter.total} were kept, because Sangam could not tell which mattered most.`
      : `Passages read: kept the ${job.filter.kept} most relevant of ${job.filter.total} (${job.filter.dropped} set aside).`);
  }
  if (job.adaptive_stop && job.status === 'done') {
    about.push(job.adaptive_stop.enough
      ? `Evidence looks sufficient (${job.adaptive_stop.distinct_domains} domains, ${job.adaptive_stop.learnings} source notes).`
      : `Evidence is still thin (${job.adaptive_stop.distinct_domains} domains, ${job.adaptive_stop.learnings} source notes) — a deeper run may help.`);
  }
  if (job.cost) {
    const tokens = (value) => value != null && Number.isFinite(Number(value))
      ? Number(value).toLocaleString('en-US') : 'not reported';
    const amount = job.cost.cost_usd == null
      || !Number.isFinite(Number(job.cost.cost_usd))
      ? 'cost not reported by the provider'
      : `$${Number(job.cost.cost_usd).toFixed(4)}`;
    about.push(`Cost: ${tokens(job.cost.total_tokens)} tokens (${tokens(job.cost.prompt_tokens)} in / ${tokens(job.cost.completion_tokens)} out${job.cost.model ? `, using ${job.cost.model}` : ''}) — ${amount}.${job.cost.note ? ` ${job.cost.note}` : ''}`);
  }
  lines.push('## About this research', '',
    ...about.map((line) => `- ${line}`), '');
  if (job.sections?.length) {
    lines.push('## Per-question findings', '');
    for (const section of job.sections) {
      lines.push(`### ${section.question || ''}`, '',
        String(section.summary || '').trim(), '');
      lines.push(section.source_ids?.length
        ? `Sources: ${section.source_ids.map((id) => `[${id}]`).join(' ')}`
        : 'No retrieved sources for this sub-question.', '');
    }
  }
  if (job.claim_confidence?.length) {
    const bandWords = { high: 'Well backed', medium: 'Partly backed',
      low: 'Weakly backed' };
    lines.push('## How well each claim is backed', '');
    for (const entry of job.claim_confidence) {
      lines.push(`- ${bandWords[String(entry.band || '').toLowerCase()]
        || 'Backing not rated'} — ${entry.text || ''} — ${entry.reason || ''}`);
    }
    lines.push('');
  }
  if (job.sources?.length) {
    lines.push('## Sources', '');
    for (const source of job.sources) {
      const label = source.source_id || 'Source';
      lines.push(`- [${label}] ${source.title || ''}`.trimEnd());
      if (source.url) lines.push(`  ${source.url}`);
      const excerpt = source.snippet || source.text || '';
      if (excerpt) lines.push(`  ${String(excerpt).trim()}`);
      if (source.pixel?.attempted) {
        lines.push(source.pixel.status === 'ok'
          ? `  Read from a screenshot of the page (${source.pixel.tiles} ${Number(source.pixel.tiles) === 1 ? 'part' : 'parts'}).`
          : '  The screenshot reading did not work for this page, so Sangam used the page text instead.');
      }
    }
    lines.push('');
  }
  if (job.learnings?.length) {
    lines.push('## Source notes', '');
    for (const item of job.learnings) {
      lines.push(`- [${item.source_id || 'Source'}] ${item.text || ''}`);
    }
    lines.push('');
  }
  if (job.queries?.length) {
    lines.push('## Search log', '',
      ...job.queries.map((query) => `- ${query}`), '');
  }
  return lines.join('\n').trimEnd() + '\n';
}

export const RESEARCH_RECIPIENT_DISCLOSURE = `
  <p class="settings-hint" data-search-provider aria-live="polite">Checking which search service will receive your question…</p>
  <button type="button" class="btn-secondary btn-sm" data-search-refresh hidden>Refresh search setup</button>`;

export function wireResearchRecipient(form, { manualTest = false } = {}) {
  const run = form.querySelector('[type="submit"]');
  const status = form.querySelector('[data-search-provider]');
  const retry = form.querySelector('[data-search-refresh]');
  let recipient = null;
  let pending = false;
  let refreshRevision = 0;
  const sync = () => { run.disabled = pending || !recipient;
    run.title = pending ? 'Research is already running'
      : !recipient ? 'Web search must be on first — see the note above' : ''; };

  async function refresh() {
    const revision = ++refreshRevision;
    const restoreFocus = document.activeElement === retry;
    recipient = null;
    sync();
    retry.disabled = true;
    status.textContent = 'Checking which search service will receive your question…';
    try {
      const data = await (await apiGet('/research/search-provider')).json();
      if (!form.isConnected || revision !== refreshRevision) return;
      const label = PROVIDER_LABELS.get(data.provider);
      if (!label || typeof data.enabled !== 'boolean') throw new Error('Unknown search setup');
      if (manualTest || data.enabled) {
        recipient = data.provider;
        status.textContent = manualTest ? `${label} receives the test query you submit.`
          : `${label} receives your question and follow-up search queries. Sangam opens result pages to gather sources.`;
      } else {
        status.textContent = 'Web search is off. Enable it in Research settings to run a new search.';
      }
    } catch {
      if (form.isConnected && revision === refreshRevision) status.textContent = 'Could not check the search service. Try Refresh search setup.';
    } finally {
      if (form.isConnected && revision === refreshRevision) {
        retry.hidden = Boolean(recipient);
        retry.disabled = false;
        sync();
        if (restoreFocus && (document.activeElement === retry || document.activeElement === document.body)) {
          if (!run.disabled) run.focus();
          else if (!retry.hidden) retry.focus();
        }
      }
    }
  }

  retry.addEventListener('click', refresh);
  return {
    refresh,
    read: () => recipient,
    setPending(value) { pending = value; sync(); },
  };
}

export async function renderResearchWorkspace(body) {
  body.innerHTML = `
    <section class="library">
      <h3>Research</h3>
      <p class="settings-hint">Ask a question, and Sangam searches the web and writes a report with sources you can check.</p>
      <form class="field-stack" data-research-form>
        <label>Research question <textarea name="question" class="provider-key-input" rows="3" maxlength="2000" required></textarea></label>
        <fieldset data-depth-fieldset>
          <legend>Search depth</legend>
          <label><input type="radio" name="research-depth" value="speed"> Speed</label>
          <label><input type="radio" name="research-depth" value="balanced" checked> Balanced</label>
          <label><input type="radio" name="research-depth" value="deep"> Deep</label>
          <span class="settings-hint" data-depth-hint>Speed: 2 questions, up to 3 results each, 4 pages read, summary report. Balanced: 4 questions, up to 5 results each, 10 pages read, full report. Deep: 6 questions, up to 8 results each, 20 pages read, follow-up searches where needed, full report.</span>
        </fieldset>
        <label>Source focus <select class="provider-key-input" data-focus>
          <option value="web" selected>All web</option>
          <option value="discussions">Discussions</option>
          <option value="academic">Academic</option>
          <option value="news">News</option>
          <option value="docs">Docs</option>
        </select><span class="settings-hint">Steers the search toward that kind of source. It is still ordinary web search.</span></label>
        <p class="settings-hint" data-clarify aria-live="polite"></p>
        <label>Only these websites (optional) <input type="text" class="provider-key-input" data-domains placeholder="example.com, docs.example.com" maxlength="500"><span class="settings-hint">Website names separated by commas, like example.com. Only these sites are read; a name Sangam cannot use is reported, not ignored. Leave empty to search the whole web.</span></label>
        <label><input type="checkbox" data-pixel-read> Read thin pages as screenshots <span class="settings-hint">When a page gives Sangam very little text, it takes a screenshot and reads the table or layout from the picture. Turn this on in Settings, Research first.</span></label>
        ${RESEARCH_RECIPIENT_DISCLOSURE}
        <button type="submit" class="btn-primary" disabled>Run research</button>
        <button type="button" class="btn-secondary" data-review-plan>Review the plan first</button>
        <span class="settings-hint">See the searches first — edit, note, or skip any of them before anything runs.</span>
      </form>
      <label>Search past research <input type="search" class="provider-key-input" data-jobs-search maxlength="200" placeholder="Search question, report, or source…"></label>
      <label>Recent research <select class="provider-key-input" data-jobs><option value="">Choose past research</option></select></label>
      <button type="button" class="btn-secondary btn-sm" data-jobs-more hidden>Load older research</button>
      <span class="settings-hint" data-jobs-status role="status"></span>
      <button type="button" class="btn-secondary btn-sm hub-danger" data-jobs-delete disabled title="Choose past research first">Delete chosen research</button>
      <button type="button" class="btn-secondary btn-sm" data-jobs-retry hidden>Try loading research history again</button>
      <p role="status"></p>
      <section data-results aria-label="Research results"></section>
    </section>`;
  const form = body.querySelector('form');
  const question = form.querySelector('textarea');
  const domainsInput = form.querySelector('[data-domains]');
  const run = form.querySelector('[type="submit"]');
  const recipient = wireResearchRecipient(form);
  const jobs = body.querySelector('[data-jobs]');
  const jobsSearch = body.querySelector('[data-jobs-search]');
  const jobsMore = body.querySelector('[data-jobs-more]');
  const jobsStatus = body.querySelector('[data-jobs-status]');
  const jobsDelete = body.querySelector('[data-jobs-delete]');
  const jobsRetry = body.querySelector('[data-jobs-retry]');
  // The jobs-history status span also has role=status and sits earlier
  // in the DOM; the run status is the section's own <p role=status>.
  const status = body.querySelector('p[role="status"]');
  const results = body.querySelector('[data-results]');
  let revision = 0;
  let displayedJobId = '';
  let planDirty = false;
  let activePlanCard = null; // RX-B: Back-armed plan editor
  let activePlanDraftKey = null; // RAF-D: kept plan edits for that card
  let retryJob;
  let lastSaved = '';
  // P3-40: the depth dial (Speed / Balanced / Deep) + domain scope
  // are part of the draft signature, so changing the dial marks the
  // draft unsaved — the dial is the run, not a label.
  const selectedDepth = () => form.querySelector('input[name="research-depth"]:checked')?.value || 'balanced';
  const readDomains = () => domainsInput.value.split(',').map((d) => d.trim()).filter(Boolean);
  const selectedFocus = () => form.querySelector('[data-focus]')?.value || 'web';
  const signature = () => JSON.stringify([question.value.trim(), selectedDepth(),
    readDomains(), form.querySelector('[data-pixel-read]')?.checked ?? false,
    selectedFocus()]);
  const syncDraft = () => setWorkspaceDraftStatus(form, Boolean(question.value.trim()) && signature() !== lastSaved);
  form.addEventListener('input', syncDraft);
  // RAAD: the typed question (and site limit) vanished on reload
  // with no warning (measured in Chromium). Keep the words on this
  // device, account-scoped like chat drafts. RAE-D: the depth
  // pick and screenshot switch reset beside the kept question
  // (Deep came back Balanced, measured desktop + 390px) — keep
  // the whole run pick, like the focus beside it.
  wireFormDraft(form, 'research', {
    only: 'textarea[name="question"], [data-domains], [data-focus], '
      + 'input[name="research-depth"], [data-pixel-read]',
    onRestore: syncDraft,
  });
  let clarifyRevision = 0;
  let clarifiedText = '';
  question.addEventListener('input', () => {
    clarifyRevision += 1;
    // RAS-D: the sharpening hint was for the earlier question;
    // editing it left that hint standing as current.
    if (question.value.trim() !== clarifiedText) {
      const hint = form.querySelector('[data-clarify]');
      if (hint) hint.textContent = '';
    }
  });
  question.addEventListener('blur', async () => {
    const text = question.value.trim();
    const hint = form.querySelector('[data-clarify]');
    if (!text || !hint || text === clarifiedText) return;
    const mine = ++clarifyRevision;
    try {
      const data = await (await apiPost('/research/clarify', { question: text })).json();
      if (mine !== clarifyRevision || question.value.trim() !== text) return;
      clarifiedText = text;
      hint.textContent = data.ready ? ''
        : `Optional, to sharpen the search: ${data.questions.map((q) => q.question).join(' ')}`;
    } catch {
      if (mine === clarifyRevision && question.value.trim() === text) {
        hint.textContent = 'Could not check whether the question needs sharpening — you can still run it.';
      }
    }
  });
  form.addEventListener('change', syncDraft);

  function section(title, contents) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = title;
    details.append(summary, contents);
    results.append(details);
    wireDetailsBack(details); // RX-B: Back closes the section
    return details;
  }

  function textList(items) {
    const list = document.createElement('ul');
    for (const text of items) {
      const item = document.createElement('li');
      item.textContent = text;
      list.append(item);
    }
    return list;
  }

  function display(job) {
    displayedJobId = job.id || '';
    planDirty = false;
    if (activePlanCard) disarmInlineEditorBack(activePlanCard);
    activePlanCard = null;
    results.replaceChildren();
    status.textContent = job.error || `Research: ${statusLabel(job.status)}`;
    const title = document.createElement('h3');
    title.textContent = job.question;
    results.append(title);
    // P3-49 (D-P49-5): per-run cost ledger line (tokens + cost,
    // from the run's ledger). The cost is shown ONLY when the
    // provider reported one — otherwise the line says the cost was
    // not reported, never "$0.00" (which would claim a free run
    // nobody verified). Same for the model: shown only when a
    // model actually did work in the run.
    if (job.cost) {
      const cost = document.createElement('p');
      cost.setAttribute('data-cost-line', '');
      // Round W-C: the raw model id read as a machine code.
      const modelPart = job.cost.model ? `, using ${job.cost.model}` : '';
      const amount = job.cost.cost_usd == null
        || !Number.isFinite(Number(job.cost.cost_usd))
        ? 'cost not reported by the provider'
        : `$${Number(job.cost.cost_usd).toFixed(4)}`;
      // RX-B: a cost line missing its token counts crashed the
      // whole report render; name what is known, plainly.
      const tokens = (value) => value != null && Number.isFinite(Number(value))
        ? Number(value).toLocaleString() : 'not reported';
      cost.textContent = `Cost: ${tokens(job.cost.total_tokens)} tokens `
        + `(${tokens(job.cost.prompt_tokens)} in / ${tokens(job.cost.completion_tokens)} out${modelPart}) — ${amount}. ${job.cost.note || ''}`;
      results.append(cost);
    }
    if (job.filter) {
      const filter = document.createElement('p');
      filter.setAttribute('data-filter-line', '');
      filter.textContent = job.filter.no_signal
        ? `Passages read: all ${job.filter.total} were kept, because Sangam could not tell which mattered most.`
        : `Passages read: kept the ${job.filter.kept} most relevant of ${job.filter.total} (${job.filter.dropped} set aside).`;
      results.append(filter);
    }
    if (job.mode) {
      const mode = document.createElement('p');
      mode.setAttribute('data-research-mode', '');
      mode.textContent = `Mode: ${job.mode === 'deep' ? 'Deep research' : 'Standard'}${job.planner === 'llm' ? ' · searches planned by the model' : ' · searches planned from a fixed pattern'}`;
      results.append(mode);
    }
    // P3-40: the dial + scope as the run actually did them — the
    // depth label with its mapping, and the domain allow-list (or
    // "All web"). The job output always carries these (older fixture
    // jobs without them degrade to Balanced / All web).
    const depthLine = document.createElement('p');
    depthLine.setAttribute('data-research-depth', '');
    const depthMode = typeof job.depth_mode === 'string' && job.depth_mode
      ? job.depth_mode : 'balanced';
    const depthCfg = job.depth_config || {};
    const depthLabel = depthMode.charAt(0).toUpperCase() + depthMode.slice(1);
    depthLine.textContent = depthCfg.breadth
      ? `Depth: ${depthLabel} — ${depthCfg.breadth} questions, up to ${depthCfg.max_results} results each, ${depthCfg.max_sources} pages read, ${depthCfg.report_detail === 'summary' ? 'summary' : 'full'} report.`
      : `Depth: ${depthLabel}.`;
    results.append(depthLine);
    const scopeLine = document.createElement('p');
    scopeLine.setAttribute('data-research-scope', '');
    scopeLine.textContent = job.domains?.length
      ? `Search limited to: ${job.domains.join(', ')}.`
      : 'Search scope: All web.';
    results.append(scopeLine);
    // P18-PLAN: say plainly whether the user reviewed this plan.
    if (job.plan_status && job.plan_status !== 'unreviewed') {
      const planLine = document.createElement('p');
      planLine.setAttribute('data-research-plan-status', '');
      planLine.textContent = job.plan_status === 'rejected'
        ? 'Plan: rejected by you — this research will not run until you review the plan again.'
        : `Plan: reviewed by you (${job.plan_status.replaceAll('_', ' ')}).`;
      results.append(planLine);
    }
    // RK-C: citations must be checkable. The source list showed
    // titles with no [S#] label, so a report's [S4] could not be
    // matched to its source; and citation markers were plain
    // text. Link a marker only when that source exists and its
    // URL is a safe web link — an invented [S99] stays plain
    // text, never a link dressed as evidence.
    const sourceById = new Map((job.sources || [])
      .map((source) => [String(source.source_id), source]));
    const citationNode = (id) => {
      const source = sourceById.get(String(id));
      const url = source ? webLink(source.url) : '';
      if (!url) return document.createTextNode(`[${id}]`);
      const link = document.createElement('a');
      link.href = url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = `[${id}]`;
      link.setAttribute('aria-label',
        `Source ${id}: ${source.title || url} (opens in new tab)`);
      return link;
    };
    const citedText = (text) => {
      const frag = document.createDocumentFragment();
      const parts = String(text || '').split(/\[([A-Za-z][\w-]*)\]/g);
      parts.forEach((part, index) => {
        if (index % 2) frag.append(citationNode(part));
        else if (part) frag.append(document.createTextNode(part));
      });
      return frag;
    };
    // RK-C: a failed run also showed "Evidence is still thin —
    // a deeper run may help", blaming depth when search itself
    // was blocked. The evidence line is for finished runs only.
    if (job.adaptive_stop && job.status === 'done') {
      const line = document.createElement('p');
      line.setAttribute('data-adaptive-stop', '');
      line.textContent = job.adaptive_stop.enough
        ? `Evidence looks sufficient (${job.adaptive_stop.distinct_domains} domains, ${job.adaptive_stop.learnings} source notes).`
        : `Evidence is still thin (${job.adaptive_stop.distinct_domains} domains, ${job.adaptive_stop.learnings} source notes) — a deeper run may help.`;
      results.append(line);
    }
    // RAM-D: double-check verdicts shown here were missing
    // from every download below (built from the job alone),
    // so the file silently dropped part of the page. Keep
    // the shown lines for this report and carry them whole.
    let doubleCheckLines = null;
    let doubleCheckBusy = false;
    if (job.report) {
      const check = document.createElement('button');
      check.type = 'button';
      check.className = 'btn-secondary btn-sm';
      check.textContent = 'Double-check report claims';
      check.addEventListener('click', async () => {
        if (check.disabled) return;
        check.disabled = true;
        doubleCheckBusy = true;
        // RAP-D: re-running left the earlier verdicts standing
        // unlabelled while the new check ran.
        const earlierBlock = results.querySelector('[data-double-check]');
        if (earlierBlock && doubleCheckLines) {
          let note = earlierBlock.querySelector(
            '[data-double-check-stale]');
          if (!note) {
            note = document.createElement('p');
            note.className = 'settings-hint';
            note.dataset.doubleCheckStale = '';
            earlierBlock.append(note);
          }
          note.textContent = 'Checking again — this is the earlier check until the new one finishes.';
        }
        try {
          const data = await (await apiPost('/research/double-check',
            { text: job.report, job_id: job.id })).json();
          if (!body.isConnected || displayedJobId !== job.id) return;
          results.querySelector('[data-double-check]')?.remove();
          const verdictWords = { supported: 'Backed by a source',
            unsupported: 'No source backs this', unclear: 'Not clear from the sources',
            contradicted: 'A source disagrees' };
          const claims = Array.isArray(data?.claims) ? data.claims : [];
          doubleCheckLines = claims.length
            ? claims.map((c) => `${verdictWords[c?.verdict] || String(c?.verdict || 'not clear').replaceAll('_', ' ')}: ${c?.text || ''} — ${c?.reason || ''}`)
            : ['No claims came back to check — the report above is unchanged.'];
          const block = section('Double-check', textList(doubleCheckLines));
          block.dataset.doubleCheck = '';
          block.open = true;
        } catch (error) {
          if (displayedJobId === job.id) {
            status.textContent = `Double-check failed: ${error.message || error}`;
            const note = results.querySelector(
              '[data-double-check-stale]');
            if (note) {
              note.textContent = 'The new check failed — this earlier check is still shown.';
            }
          }
        } finally { check.disabled = false; doubleCheckBusy = false; }
      });
      results.append(check);
    }
    if (job.report) {
      // RAB-D: download the whole report (see
      // researchReportMarkdown). Word/PDF go through a saved
      // document so the file is a real export and the report
      // also stays in Create → Documents; the toast says so.
      const row = document.createElement('div');
      const buttons = [];
      let exporting = false;
      // RAL-D: Word then PDF (or a retry after a failed
      // export) created a brand-new saved document every
      // click, piling duplicate copies of this report into
      // Create -> Documents. Remember the one saved copy for
      // this report and reuse it; only recreate if it is gone.
      let savedArtifactId = '';
      let pendingSaveKey = null; // RAT-D saved-document intent
      const setExporting = (busy) => {
        exporting = busy;
        buttons.forEach((btn) => { btn.disabled = busy; });
      };
      const slug = String(job.question || 'research-report')
        .replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-+|-+$/g, '')
        .slice(0, 60) || 'research-report';
      const makeButton = (label, format) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'btn-secondary btn-sm';
        btn.textContent = label;
        btn.addEventListener('click', async () => {
          if (exporting) return;
          // RAM judge: remember which double-check this file
          // holds; one finishing or re-running while a Word/PDF
          // export fetches must be named, not silently missing
          // or stale in the file (RAM-D carried shown verdicts).
          const exportedCheck = doubleCheckLines;
          const exportedCheckBusy = doubleCheckBusy;
          const markdown = researchReportMarkdown(job)
            + (doubleCheckLines
              ? `\n## Double-check\n\n${doubleCheckLines.map((line) => `- ${line}`).join('\n')}\n`
              : '');
          if (format === 'md') {
            downloadText(markdown, `${slug}.md`, 'text/markdown');
            // RAO-D: a double-check still running was silently
            // missing from the file.
            showToast({ type: 'success',
              title: `Downloaded ${slug}.md`,
              message: 'It holds the report, findings and every source.'
                + (exportedCheckBusy
                  ? ' The double-check is still running, so it is '
                    + 'not in the file — download again once it finishes.'
                  : '') });
            return;
          }
          setExporting(true);
          let savedTitle = '';
          try {
            savedTitle = `Research — ${String(job.question || 'report')}`
              .slice(0, 180);
            const exportFrom = (id) => apiFetch(
              `/artifacts/${encodeURIComponent(id)}/export`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ format, content: markdown,
                  title: savedTitle }),
              });
            let res = savedArtifactId
              ? await exportFrom(savedArtifactId).catch((err) => {
                if (err?.status !== 404) throw err;
                savedArtifactId = '';
                return null;
              }) : null;
            if (!res) {
              // RAT-D: one intent for the saved copy — a lost
              // response retried into a duplicate document.
              pendingSaveKey = pendingSaveKey
                || globalThis.crypto?.randomUUID?.()
                || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
              const artifact = await (await apiPost('/artifacts', {
                title: savedTitle, type: 'document', content: markdown,
                idempotency_key: pendingSaveKey,
              })).json();
              pendingSaveKey = null;
              if (!artifact?.id) {
                throw new Error('The report could not be saved as a document. Try again.');
              }
              savedArtifactId = artifact.id;
              res = await exportFrom(savedArtifactId);
            }
            const blob = await res.blob();
            if (blob.size === 0) {
              throw new Error('The export came back empty. Try again.');
            }
            // RAV-D: a 200 error page saved as the Word/PDF.
            if (blob.type.startsWith('text/html')
                || blob.type.startsWith('application/json')
                || blob.type.startsWith('application/problem+json')
                || blob.type.startsWith('application/problem+xml')
                || blob.type.startsWith('application/xhtml+xml')
                || blob.type.startsWith('application/xml')
                || blob.type.startsWith('text/xml')
              || blob.type.startsWith('text/json')  // RAX judge +json/+xml suffix error pages
              || /\+json(;|$)/.test(blob.type)
              || /\+xml(;|$)/.test(blob.type)
              || blob.type.startsWith('text/plain')
              || blob.type === '') {
              throw new Error('The export came back as an error page. Sign in again, then retry.');
            }
            const disposition = res.headers.get('Content-Disposition') || '';
            // RAW-D: a malformed encoded name failed the
            // whole export instead of falling back.
            const encodedName = disposition
              .match(/filename\*=UTF-8''([^;]+)/i)?.[1] || '';
            let decodedName = '';
            try { decodedName = decodeURIComponent(encodedName); }
            catch { decodedName = ''; }
            const name = decodedName
              || disposition.match(/filename="([^"]+)"/)?.[1]
              || `${slug}.${format}`;
            downloadBlob(blob, name);
            const rawNote = res.headers.get('X-Sangam-Export-Note');
            let note = '';
            if (rawNote) {
              try { note = decodeURIComponent(rawNote); } catch { note = rawNote; }
            }
            const checkNote = doubleCheckLines !== exportedCheck
              ? (exportedCheck
                ? ' The double-check changed while it exported, so the file holds the earlier check — download again for the check now shown.'
                : ' The double-check finished while it exported, so it is not in the file — download again to include it.')
              // RAO-D: still running when the export landed —
              // the file holds no (or the earlier) check, unnamed.
              : (doubleCheckBusy || exportedCheckBusy)
                ? (exportedCheck
                  ? ' The double-check is still running again, so the file holds the earlier check — download again once it finishes.'
                  : ' The double-check is still running, so it is not in the file — download again once it finishes.')
                : '';
            showToast({ type: 'success', title: `Downloaded ${name}`,
              message: `The report is also saved in Create → Documents `
                + `as "${savedTitle}".${note ? ` ${note}` : ''}${checkNote}` });
          } catch (err) {
            showToast({ type: 'error', title: 'Export failed',
              message: `${err?.message || String(err)} Nothing was `
                + `downloaded.${savedTitle
                  ? ` The report may still be saved in Create → `
                    + `Documents as "${savedTitle}".` : ''}` });
          } finally {
            setExporting(false);
            if (document.activeElement === document.body) btn.focus();
          }
        });
        buttons.push(btn);
        row.append(btn);
      };
      makeButton('Download report (Markdown)', 'md');
      makeButton('Download report (Word)', 'docx');
      makeButton('Download report (PDF)', 'pdf');
      results.append(row);
    }
    if (job.sections?.length) {
      const perQuestion = document.createElement('ol');
      for (const section of job.sections) {
        const item = document.createElement('li');
        const heading = document.createElement('strong');
        heading.textContent = section.question;
        const summary = document.createElement('p');
        summary.append(citedText(section.summary));
        const cites = document.createElement('p');
        if (section.source_ids?.length) {
          cites.append(document.createTextNode('Sources: '));
          section.source_ids.forEach((id, index) => {
            if (index) cites.append(document.createTextNode(' '));
            cites.append(citationNode(id));
          });
        } else {
          cites.textContent = 'No retrieved sources for this sub-question.';
        }
        item.append(heading, summary, cites);
        perQuestion.append(item);
      }
      section('Per-question findings', perQuestion);
    }
    if (job.claim_confidence?.length) {
      // Round W-C: "HIGH (0.87)" is a score, not words a
      // beginner can act on.
      const bandWords = { high: 'Well backed', medium: 'Partly backed',
        low: 'Weakly backed' };
      section('How well each claim is backed', textList(
        job.claim_confidence.map((entry) =>
          `${bandWords[String(entry.band || '').toLowerCase()]
            || 'Backing not rated'} — ${entry.text} — ${entry.reason}`)));
    }
    if (job.queries?.length) section('Search log', textList(job.queries));
    if (job.sources?.length) {
      const sources = document.createElement('ol');
      for (const source of job.sources) {
        const item = document.createElement('li');
        const url = webLink(source.url);
        const label = document.createElement(url ? 'a' : 'span');
        // RK-C: the [S#] label the report cites, beside the title.
        const sourceLabel = source.source_id || 'Source';
        label.textContent = source.title
          ? `[${sourceLabel}] ${source.title}` : `[${sourceLabel}]`;
        if (url) {
          label.href = url;
          label.target = '_blank';
          label.rel = 'noopener noreferrer';
        }
        const excerpt = document.createElement('p');
        // Round W-C: a long excerpt ended mid-sentence with no
        // sign it was cut.
        const excerptText = source.snippet || source.text || '';
        excerpt.textContent = excerptText.length > 600
          ? `${excerptText.slice(0, 600)}… (excerpt cut short — open the source for the rest)`
          : excerptText;
        item.append(label, excerpt);
        // P3-27: one-line pixel-read status per source when attempted.
        if (source.pixel?.attempted) {
          const pixel = document.createElement('p');
          pixel.textContent = source.pixel.status === 'ok'
            ? `Read from a screenshot of the page (${plural(source.pixel.tiles, 'part')}).`
            : 'The screenshot reading did not work for this page, so Sangam used the page text instead.';
          item.append(pixel);
        }
        sources.append(item);
      }
      section('Sources', sources);
    }
    if (job.learnings?.length) {
      const notes = document.createElement('ul');
      for (const item of job.learnings) {
        const li = document.createElement('li');
        li.append(citationNode(item.source_id),
          document.createTextNode(` ${item.text || ''}`));
        notes.append(li);
      }
      section('Source notes', notes);
    }
    if (job.report) {
      const report = document.createElement('pre');
      report.append(citedText(job.report));
      // Wide reports are keyboard-scrollable like the tool-call <pre> regions:
      // the <pre> itself is the focusable named scroll region, so a keyboard
      // user can reach lines that run past the viewport and scroll them with
      // the arrow keys. The global :focus-visible ring names the region.
      report.tabIndex = 0;
      report.setAttribute('role', 'region');
      report.setAttribute('aria-label', 'Scrollable cited report');
      section('Cited report', report);
    }
    // P18-PLAN: a job that has not run yet can still be reviewed.
    if ((job.status === 'planned' || job.status === 'failed')
        && job.plan_steps?.length) {
      renderPlanCard(job);
    }
  }

  // P15-CAPABILITY: history pages past the first 50 (offset), with
  // an honest count; searching resets to the first page.
  let jobsOffset = 0;
  let jobsRevision = 0;
  let jobsLoading = false;
  async function loadJobs(selected = '', owner = revision, append = false) {
    if (append && jobsLoading) return;
    const mine = ++jobsRevision;
    jobsLoading = true;
    jobsMore.disabled = true;
    try {
      const needle = jobsSearch.value.trim();
      if (!append) jobsOffset = 0;
      const params = new URLSearchParams({
        limit: '50', offset: String(jobsOffset),
      });
      if (needle) params.set('q', needle);
      const data = await (await apiGet(`/research/jobs?${params}`)).json();
      if (!body.isConnected || owner !== revision || mine !== jobsRevision) return;
      // RAT-D: read the pick after the fetch — refreshing reset
      // it to "Choose a job", losing a pick made meanwhile.
      const chosenBefore = jobs.value;
      jobsRetry.hidden = true;
      const seen = new Set(append ? [...jobs.options].map((o) => o.value) : []);
      const items = (data.jobs || []).filter((job) => !seen.has(job.id));
      const options = items.map(
        (job) => new Option(`${job.question} (${statusLabel(job.status)})`, job.id));
      if (append) jobs.append(...options);
      else {
        jobs.replaceChildren(new Option(
          needle && !items.length ? 'No research matches' : 'Choose a job', ''),
          ...options);
      }
      jobsOffset += (data.jobs || []).length;
      jobsMore.hidden = !data.has_more;
      jobsStatus.textContent = data.total
        ? `Showing ${jobsOffset} of ${data.total}.` : '';
      if (selected) jobs.value = selected;
      else if (chosenBefore
          && [...jobs.options].some((o) => o.value === chosenBefore)) {
        jobs.value = chosenBefore;
      }
      jobsDelete.disabled = !jobs.value;
    } catch {
      if (body.isConnected && owner === revision && mine === jobsRevision) {
        // Keep whatever history is already listed; a failed refresh
        // must not pretend there is no past research.
        jobsStatus.textContent = jobs.options.length > 1
          ? 'Could not refresh research history — the list above may be out of date.'
          : 'Research history could not be loaded.';
        jobsRetry.hidden = false;
      }
    } finally {
      if (mine === jobsRevision) { jobsLoading = false; jobsMore.disabled = false; }
    }
  }
  jobsRetry.addEventListener('click', () => { void loadJobs(jobs.value); });
  jobsMore.addEventListener('click', () => { void loadJobs(jobs.value, revision, true); });

  // RAG-D: the past-research search reset on reload beside the
  // kept question (diagram saved-search already survives).
  wireFormDraft(jobsSearch.parentElement, 'research-jobs-search', {
    only: '[data-jobs-search]',
    onRestore: () => { void loadJobs(); },
  });
  let jobsSearchTimer = null;
  jobsSearch.addEventListener('input', () => {
    clearTimeout(jobsSearchTimer);
    jobsSearchTimer = setTimeout(() => loadJobs(), 250);
  });

  let deletingJob = false;
  jobsDelete.addEventListener('click', async () => {
    const id = jobs.value;
    if (!id || jobsDelete.disabled || deletingJob) return;
    deletingJob = true;
    jobs.disabled = true;
    jobsDelete.disabled = true;
    const label = jobs.selectedOptions[0]?.textContent || 'this research';
    try {
      const approved = await showConfirmDialog({
        title: 'Delete this research?',
        message: `“${label}” and its report will be removed. You can undo straight after.`,
        confirmLabel: 'Delete',
      });
      if (!approved || !body.isConnected || jobs.value !== id) return;
      const deleted = await (await apiDelete(
        `/research/jobs/${encodeURIComponent(id)}`)).json();
      if (displayedJobId === id) {
        results.replaceChildren();
        displayedJobId = '';
        planDirty = false;
      }
      status.textContent = 'Research deleted.';
      // Round T-B: the delete journals an Undo (whole job +
      // ledger); offer it here like calendar/life deletes.
      // Undo restores the record only — it never re-runs.
      showToast({ type: 'success', title: 'Research deleted',
        message: deleted.undo_journal_id
          ? 'Undo brings it back. It will not run again on its own.'
          : 'It was too large to keep an undo copy.',
        ...(deleted.undo_journal_id ? { action: {
          label: 'Undo', run: async () => {
            try {
              const result = await (await apiPost(
                `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                {})).json();
              showToast({ type: 'success', title: 'Undone',
                message: result.message || '' });
              if (!body.isConnected) return;
              await loadJobs(id);
              const job = await (await apiGet(
                `/research/jobs/${encodeURIComponent(id)}`)).json();
              if (body.isConnected && jobs.value === id) display(job);
            } catch (err) {
              showToast({ type: 'error', title: 'Could not undo',
                message: err?.message || String(err) });
            }
          } } } : {}) });
      await loadJobs();
    } catch (error) {
      status.textContent = `Could not delete: ${error.message || String(error)}`;
    } finally {
      deletingJob = false;
      if (body.isConnected) {
        jobs.disabled = false;
        jobsDelete.disabled = !jobs.value;
      }
    }
  });

  jobs.addEventListener('change', async () => {
    const id = jobs.value;
    if (planDirty && id !== displayedJobId) {
      // RAV-D: guard before the confirm — a second pick
      // while deciding opened a second confirm and the
      // first answer loaded over it; plan words typed
      // while deciding were discarded unnamed.
      const planBefore = activePlanDraftKey
        ? JSON.stringify(readExtraDraft(activePlanDraftKey)) : '';
      jobs.disabled = true;
      let approved;
      try {
        approved = await showConfirmDialog({
          title: 'Discard your plan edits?',
          message: 'The searches, notes and skips you typed in the plan have not been approved yet.',
          confirmLabel: 'Discard plan edits',
        });
      } finally { jobs.disabled = false; }
      const planNow = activePlanDraftKey
        ? JSON.stringify(readExtraDraft(activePlanDraftKey)) : '';
      if (!approved || planNow !== planBefore) {
        jobs.value = displayedJobId;
        if (approved) {
          status.textContent = 'Your plan changed while you were deciding, so it was kept.';
        }
        return;
      }
      planDirty = false;
      if (activePlanDraftKey) saveExtraDraft(activePlanDraftKey, null);
    }
    jobsDelete.disabled = !id;
    const request = ++revision;
    results.replaceChildren();
    displayedJobId = '';
    status.textContent = id ? 'Loading research…' : '';
    if (!id) return;
    try {
      const job = await (await apiGet(`/research/jobs/${encodeURIComponent(id)}`)).json();
      if (revision === request) display(job);
    } catch (error) {
      if (revision === request) {
        status.textContent = `Could not load that research: ${error.message || error} Pick it again to retry.`;
        jobs.value = '';
        jobsDelete.disabled = true;
      }
    }
  });

  // P18-PLAN: run a created job (shared by Run research and by
  // approving a reviewed plan), then write + show the cited report.
  async function runCreatedJob(job, { expectedProvider, pixelRead, focus, request }) {
    // P3-40/P8-RESEARCH-1: the run body stays exactly
    // {expected_search_provider, focus} (+ pixel_read when on) —
    // the job already carries the depth dial and the domain scope,
    // and the run resolves its mode from the dial. No mode key.
    const completed = await (await apiPost(`/research/jobs/${encodeURIComponent(job.id)}/run`, {
      expected_search_provider: expectedProvider,
      ...(pixelRead ? { pixel_read: true } : {}),
      focus: focus ?? selectedFocus(),
    })).json();
    if (!body.isConnected || revision !== request) return;
    if (completed.status !== 'failed') retryJob = undefined;
    // P3-8: write the cited report right after the run, so the
    // report — per-question sections, cost line, claim confidence —
    // renders here. Claims are derived from the run's own
    // learnings, each citing its own source, so the uncited-claim
    // rule still holds; a report failure never hides the run.
    let shown = completed;
    if (completed.status === 'done' && completed.learnings?.length) {
      try {
        const claims = completed.learnings.slice(0, 8).map((item) => ({
          text: (item.text || '').split(/(?<=[.!?])\s/)[0].slice(0, 200) || item.title || item.source_id,
          citations: [item.source_id],
        }));
        await apiPost(`/research/jobs/${encodeURIComponent(job.id)}/report`, { claims });
        shown = await (await apiGet(`/research/jobs/${encodeURIComponent(job.id)}`)).json();
      } catch {
        shown = completed;
        status.textContent = 'The research finished, but its cited report could not be written — the findings below are still shown.';
      }
    }
    const reportNote = status.textContent.includes('report could not be written')
      ? status.textContent : '';
    display(shown);
    if (reportNote) status.textContent = reportNote;
    await loadJobs(job.id, request);
  }

  function setBusy(busy) {
    recipient.setPending(busy);
    jobs.disabled = busy;
    form.querySelector('[data-review-plan]').disabled = busy;
    if (busy) {
      form.setAttribute('aria-busy', 'true');
      form.setAttribute('data-workspace-pending-action', '');
    } else {
      form.removeAttribute('aria-busy');
      form.removeAttribute('data-workspace-pending-action');
    }
  }

  // P18-PLAN: inline plan annotation for research. Each planned
  // search can be edited, noted (the note joins that search), or
  // skipped before anything runs. One primary action; native
  // labelled controls throughout.
  function renderPlanCard(job, anchor = null) {
    const steps = Array.isArray(job.plan_steps) ? job.plan_steps : [];
    if (!steps.length || !job.id) return;
    const card = document.createElement('section');
    card.className = 'ca-plan-card';
    card.setAttribute('aria-label', 'Review the research plan');
    const heading = document.createElement('h4');
    // Round O-B: a failed job re-shows its plan as the retry path;
    // say so plainly instead of presenting it as a fresh review.
    const failed = job.status === 'failed';
    heading.textContent = failed ? 'Try this research again' : 'Review the plan';
    const hint = document.createElement('p');
    hint.className = 'settings-hint';
    hint.textContent = (failed
      ? 'The last run did not finish. Edit any search, add a note (it joins that search, e.g. “only India”), or skip a search. Each search and note can be up to 500 characters. Approving runs this plan again — skipped searches are not searched.'
      : 'Edit any search, add a note (it joins that search, e.g. “only India”), or skip a search. Each search and note can be up to 500 characters. Approving runs exactly this plan — skipped searches are not searched.');
    const list = document.createElement('ol');
    list.className = 'ca-plan-steps';
    const rows = steps.map((step, i) => {
      const original = step.original_text || step.text || '';
      const li = document.createElement('li');
      li.className = 'ca-plan-step';
      const textLabel = document.createElement('label');
      textLabel.textContent = `Search ${i + 1}`;
      const text = document.createElement('textarea');
      text.rows = 2;
      // Round W-C: searches/notes over 500 characters were
      // refused with a generic "too long" that named no field.
      text.value = step.text || original;
      text.setAttribute('aria-label', `Search ${i + 1} text`);
      textLabel.append(text);
      const comment = document.createElement('input');
      comment.type = 'text';
      comment.value = step.comment || '';
      comment.placeholder = 'Note added to this search (optional)';
      comment.setAttribute('aria-label', `Comment on search ${i + 1}`);
      const skipLabel = document.createElement('label');
      skipLabel.className = 'ca-plan-skip';
      const skip = document.createElement('input');
      skip.type = 'checkbox';
      skip.checked = Boolean(step.skipped);
      skipLabel.append(skip, document.createTextNode(' Skip this search'));
      li.append(textLabel, comment, skipLabel);
      list.append(li);
      return { step, original, text, comment, skip,
        initial: { text: text.value, comment: comment.value,
          skipped: skip.checked } };
    });
    // RAF-D: plan edits (search/note/skip) lived only in this
    // card — a reload brought the plan back unedited with no
    // warning. Keep them on this device, account-scoped like
    // chat drafts, keyed to this job; deciding clears them
    // (the server then holds the decision). Only rows whose
    // step id still matches are restored, over the loaded plan.
    const planDraftKey = `research-plan:${job.id}`;
    activePlanDraftKey = planDraftKey;
    const keptPlan = readExtraDraft(planDraftKey);
    if (Array.isArray(keptPlan)) {
      for (const row of rows) {
        const kept = keptPlan.find((entry) => entry
          && entry.step_id === row.step.id
          && typeof entry.text === 'string'
          && typeof entry.comment === 'string'
          && typeof entry.skipped === 'boolean');
        if (!kept) continue;
        // RAG-D: restore whole — cutting to 500 here silently
        // changed the person's words; Approve already refuses
        // over-long searches in plain words.
        row.text.value = kept.text;
        row.comment.value = kept.comment;
        row.skip.checked = kept.skipped;
      }
    }
    const cardStatus = document.createElement('p');
    cardStatus.className = 'settings-hint';
    cardStatus.setAttribute('role', 'status');
    const actions = document.createElement('div');
    actions.className = 'ca-plan-actions';
    const approveBtn = document.createElement('button');
    approveBtn.type = 'button';
    approveBtn.className = 'btn-primary';
    approveBtn.textContent = 'Approve and run';
    const rejectBtn = document.createElement('button');
    rejectBtn.type = 'button';
    rejectBtn.className = 'btn-secondary';
    rejectBtn.textContent = 'Reject plan';
    actions.append(approveBtn, rejectBtn);
    // Round S-B: "changed" meant "differs from the first draft",
    // so reopening a plan you had already edited/skipped/noted
    // read as dirty untouched — the button said "Approve with
    // changes" and switching jobs asked to discard edits nobody
    // had just made. Compare against the plan as loaded.
    const rowChanged = ({ text, comment, skip, initial }) =>
      skip.checked !== initial.skipped
      || text.value.trim() !== initial.text.trim()
      || comment.value.trim() !== initial.comment.trim();
    const isChanged = () => rows.some(rowChanged);
    const syncLabel = () => {
      planDirty = isChanged();
      // RAP-D: plan edits that could not be kept on this
      // device were silent, unlike poster/motion drafts — a
      // reload then brought the plan back unedited unnamed.
      const planKept = saveExtraDraft(planDraftKey, planDirty ? rows.map(
        ({ step, text, comment, skip }) => ({
          step_id: step.id, text: text.value,
          comment: comment.value, skipped: skip.checked,
        })) : null);
      if (planDirty && !planKept) {
        cardStatus.textContent = 'Your plan edits could not be kept on this device — approve or reject before you leave, or they will be lost on reload.';
      } else if (cardStatus.textContent.startsWith(
          'Your plan edits could not be kept')) {
        cardStatus.textContent = '';
      }
      approveBtn.textContent = isChanged()
        ? (failed ? 'Approve with changes and run again' : 'Approve with changes and run')
        : (failed ? 'Approve and run again' : 'Approve and run');
    };
    card.addEventListener('input', syncLabel);
    card.addEventListener('change', syncLabel);
    syncLabel();
    let deciding = false;
    let planCloseConfirmOpen = false; // RAV-D: double Back, two confirms
    const decide = async (decision) => {
      const expectedProvider = recipient.read();
      if (decision === 'approve' && !expectedProvider) {
        cardStatus.textContent = 'Web search is not ready yet — check the search setup above, then approve.';
        return;
      }
      // RAQ-D: rejecting was refused over a too-long edit,
      // with words telling the person to shorten then approve.
      // Only approving needs the length check.
      const tooLong = decision === 'approve'
        ? rows.findIndex(({ text, comment }) =>
          text.value.length > 500 || comment.value.length > 500)
        : -1;
      if (tooLong >= 0) {
        const row = rows[tooLong];
        cardStatus.textContent = `Search ${tooLong + 1} is too long — each search and note can be up to 500 characters. Shorten it, then approve. Nothing was searched yet.`;
        markInvalid(row.text.value.length > 500 ? row.text : row.comment);
        return;
      }
      const blank = rows.find(({ text, skip }) => !skip.checked && !text.value.trim());
      if (decision === 'approve' && blank) {
        cardStatus.textContent = 'One search is empty — write it, or tick Skip for that search.';
        markInvalid(blank.text);
        return;
      }
      if (decision === 'approve' && rows.every(({ skip }) => skip.checked)) {
        cardStatus.textContent = 'Every search is skipped, so there is nothing to run. Untick at least one.';
        return;
      }
      // RAS-D: capture the run picks at approve time — reading
      // them after the decide call let picks changed while
      // approving silently join the run.
      const pixelRead = form.querySelector('[data-pixel-read]')?.checked ?? false;
      const focus = selectedFocus();
      deciding = true;
      approveBtn.disabled = true;
      rejectBtn.disabled = true;
      for (const row of rows) row.text.disabled = row.comment.disabled = row.skip.disabled = true;
      cardStatus.textContent = decision === 'approve' ? 'Approving…' : 'Rejecting…';
      const request = ++revision;
      try {
        const annotations = rows
          .filter(rowChanged)
          .map(({ step, text, comment, skip }) => ({
            step_id: step.id, text: text.value, comment: comment.value,
            skipped: skip.checked,
          }));
        const decided = await (await apiPost(
          `/research/jobs/${encodeURIComponent(job.id)}/plan/decide`,
          { decision, annotations })).json();
        if (!body.isConnected || revision !== request) return;
        saveExtraDraft(planDraftKey, null);
        // Keep the retry handle truthful: Run after a rejection
        // must show the plan again, not try to run it.
        if (retryJob?.job.id === job.id) retryJob = { ...retryJob, job: decided };
        if (decided.plan_status === 'rejected') {
          deciding = false;
          cardStatus.textContent = 'Plan rejected. Nothing was searched. You can review it again or change the question.';
          status.textContent = 'Research plan rejected — nothing was searched.';
          approveBtn.disabled = false;
          rejectBtn.disabled = false;
          for (const row of rows) row.text.disabled = row.comment.disabled = row.skip.disabled = false;
          return;
        }
        cardStatus.textContent = 'Approved — running the plan you reviewed.';
        setBusy(true);
        disarmInlineEditorBack(card);
        if (activePlanCard === card) activePlanCard = null;
        results.replaceChildren();
        status.textContent = 'Searching and reading sources…';
        try {
          planDirty = false;
          await runCreatedJob(decided, {
            expectedProvider,
            // Captured at approve time above (Round S-B/RAS-D).
            pixelRead,
            focus,
            request,
          });
        } finally {
          setBusy(false);
        }
      } catch (error) {
        deciding = false;
        if (body.isConnected && revision === request) {
          cardStatus.textContent = `Could not decide: ${error.message || String(error)} You can fix it and try again.`;
          approveBtn.disabled = false;
          rejectBtn.disabled = false;
          for (const row of rows) row.text.disabled = row.comment.disabled = row.skip.disabled = false;
        }
      }
    };
    approveBtn.addEventListener('click', () => decide('approve'));
    rejectBtn.addEventListener('click', () => decide('reject'));
    card.append(heading, hint, list, actions, cardStatus);
    if (anchor?.isConnected) anchor.replaceWith(card);
    else results.append(card);
    heading.setAttribute('tabindex', '-1');
    heading.focus();
    // RX-B: phone Back closes only the plan editor — it used
    // to switch tab underneath and leave the edited plan open
    // unseen. Back never approves or rejects (no server
    // decision): dirty edits ask the same discard question as
    // re-reviewing, newer words typed while deciding are
    // kept, a decision in flight refuses, and a plain
    // "Show the plan again" note stays where the card was so
    // the plan is never stranded.
    if (activePlanCard && activePlanCard !== card) {
      disarmInlineEditorBack(activePlanCard);
    }
    activePlanCard = card;
    armInlineEditorBack(card, {
      visible: () => editorVisible(card),
      close: async (closer) => {
        const rearm = () => pushOverlayHistory(closer);
        if (deciding || planCloseConfirmOpen) {
          cardStatus.textContent = 'Wait for that decision to finish, then go back.';
          rearm();
          return;
        }
        if (isChanged()) {
          const before = JSON.stringify(rows.map(
            (r) => [r.text.value, r.comment.value, r.skip.checked]));
          planCloseConfirmOpen = true;
          let approved;
          try {
            approved = await showConfirmDialog({
              title: 'Discard your plan edits?',
              message: 'The searches, notes and skips you typed in the plan have not been approved yet.',
              confirmLabel: 'Discard plan edits',
            });
          } finally { planCloseConfirmOpen = false; }
          const now = JSON.stringify(rows.map(
            (r) => [r.text.value, r.comment.value, r.skip.checked]));
          if (!approved || now !== before) {
            if (approved) {
              cardStatus.textContent = 'Your newer plan words were kept.';
            }
            rearm();
            return;
          }
        }
        planDirty = false;
        saveExtraDraft(planDraftKey, null);
        if (activePlanCard === card) activePlanCard = null;
        const note = document.createElement('p');
        note.className = 'settings-hint';
        note.dataset.planHidden = '';
        note.textContent = 'Plan hidden — nothing was searched, '
          + 'approved or rejected. ';
        const again = document.createElement('button');
        again.type = 'button';
        again.className = 'btn-secondary btn-sm';
        again.textContent = 'Show the plan again';
        again.addEventListener('click', () => renderPlanCard(job, note));
        note.append(again);
        card.replaceWith(note);
        again.focus({ preventScroll: true });
      },
    });
  }

  form.querySelector('[data-review-plan]').addEventListener('click', async (event) => {
    if (event.currentTarget.disabled) return;
    // RAU-D: guard and snapshot before the confirm — a
    // double-click opened two confirms, and words edited
    // while deciding joined the plan unnamed.
    const submitted = signature();
    setBusy(true);
    if (planDirty) {
      const approved = await showConfirmDialog({
        title: 'Discard your plan edits?',
        message: 'The searches, notes and skips you typed in the plan have not been approved yet.',
        confirmLabel: 'Discard plan edits',
      });
      if (!approved) { setBusy(false); return; }
      if (signature() !== submitted) {
        setBusy(false);
        status.textContent = 'Your question changed while you were deciding, so no plan was prepared and your newer words are kept. Press Review plan again when ready.';
        return;
      }
      planDirty = false;
      if (activePlanDraftKey) saveExtraDraft(activePlanDraftKey, null);
    }
    const text = question.value.trim();
    if (!text) {
      setBusy(false);
      status.textContent = 'Write the research question first, then review the plan.';
      markInvalid(question);
      return;
    }
    const request = ++revision;
    results.replaceChildren();
    status.textContent = 'Preparing the plan…';
    try {
      const job = retryJob?.signature === submitted
          && retryJob.job.status !== 'done'
        ? retryJob.job
        : await (await apiPost('/research/jobs', {
          question: text, depth_mode: selectedDepth(), domains: readDomains(),
        })).json();
      if (!body.isConnected || revision !== request) return;
      retryJob = { job, signature: submitted };
      lastSaved = submitted;
      syncDraft();
      // Round R-B: planning is idempotent — say so plainly instead
      // of pretending a fresh copy was made.
      status.textContent = job.reused_existing
        ? 'You already had this plan waiting — showing that one. No duplicate was made, and nothing has been searched yet.'
        : 'Review the plan — nothing has been searched yet.';
      const title = document.createElement('h3');
      title.textContent = job.question;
      results.append(title);
      renderPlanCard(job);
      await loadJobs(job.id, request);
    } catch (error) {
      if (body.isConnected && revision === request) {
        status.textContent = `Could not prepare the plan: ${error.message || String(error)}`;
      }
    } finally {
      setBusy(false);
    }
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = question.value.trim();
    const expectedProvider = recipient.read();
    if (run.disabled || !expectedProvider) return;
    if (!text) {
      status.textContent = 'Write the research question first, then run the research.';
      markInvalid(question);
      return;
    }
    const submitted = signature();
    const depthMode = selectedDepth();
    const domains = readDomains();
    const pixelRead = form.querySelector('[data-pixel-read]')?.checked ?? false;
    const request = ++revision;
    setBusy(true);
    results.replaceChildren();
    status.textContent = 'Searching and reading sources…';
    try {
      const job = retryJob?.signature === submitted ? retryJob.job
        : await (await apiPost('/research/jobs', { question: text, depth_mode: depthMode, domains })).json();
      if (!body.isConnected) return;
      retryJob = { job, signature: submitted };
      lastSaved = submitted;
      syncDraft();
      if (job.plan_status === 'rejected') {
        // A waiting plan the user rejected must not run (or fail
        // with a bare error) — show it for review again.
        display(job);
        status.textContent = 'You already had this plan waiting, and you rejected it earlier — review it again below. Nothing was searched.';
        await loadJobs(job.id, request);
        return;
      }
      await runCreatedJob(job, { expectedProvider, pixelRead, request });
      if (job.reused_existing && body.isConnected && revision === request) {
        status.textContent += ' (Ran the plan you already had waiting — no duplicate was made.)';
      }
    } catch (error) {
      if (body.isConnected && revision === request) {
        status.textContent = `Research could not complete: ${error.message || String(error)}`;
        if (error.status === 409 || error.status === 403) await recipient.refresh();
      }
    } finally {
      setBusy(false);
      syncDraft();
    }
  });
  await Promise.all([loadJobs(), recipient.refresh()]);
}
