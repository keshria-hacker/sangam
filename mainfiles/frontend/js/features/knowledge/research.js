import { apiGet, apiPost } from '../../shared/http.js';
import { setWorkspaceDraftStatus, webLink } from '../../shared/utils.js';

const PROVIDER_LABELS = new Map([['duckduckgo', 'DuckDuckGo'], ['brave', 'Brave Search'], ['tavily', 'Tavily']]);

export const RESEARCH_RECIPIENT_DISCLOSURE = `
  <p class="settings-hint" data-search-provider aria-live="polite">Checking the web search provider…</p>
  <button type="button" class="btn-secondary btn-sm" data-search-refresh hidden>Refresh search setup</button>`;

export function wireResearchRecipient(form, { manualTest = false } = {}) {
  const run = form.querySelector('[type="submit"]');
  const status = form.querySelector('[data-search-provider]');
  const retry = form.querySelector('[data-search-refresh]');
  let recipient = null;
  let pending = false;
  const sync = () => { run.disabled = pending || !recipient; };

  async function refresh() {
    const restoreFocus = document.activeElement === retry;
    recipient = null;
    sync();
    retry.disabled = true;
    status.textContent = 'Checking the web search provider…';
    try {
      const data = await (await apiGet('/research/search-provider')).json();
      if (!form.isConnected) return;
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
      if (form.isConnected) status.textContent = 'Could not check the web search provider.';
    } finally {
      if (form.isConnected) {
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
      <h2>Research</h2>
      <form class="field-stack" data-research-form>
        <label>Research question <textarea class="provider-key-input" rows="3" maxlength="2000" required></textarea></label>
        <label>Depth <select class="provider-key-input"><option value="1">Quick</option><option value="2" selected>Standard</option><option value="4">Deep</option></select></label>
        ${RESEARCH_RECIPIENT_DISCLOSURE}
        <button type="submit" class="btn-primary" disabled>Run research</button>
      </form>
      <label>Recent research <select class="provider-key-input" data-jobs><option value="">Choose a job</option></select></label>
      <p role="status"></p>
      <section data-results aria-label="Research results"></section>
    </section>`;
  const form = body.querySelector('form');
  const question = form.querySelector('textarea');
  const depth = form.querySelector('select');
  const run = form.querySelector('[type="submit"]');
  const recipient = wireResearchRecipient(form);
  const jobs = body.querySelector('[data-jobs]');
  const status = body.querySelector('[role="status"]');
  const results = body.querySelector('[data-results]');
  let revision = 0;
  let retryJob;
  let lastSaved = '';
  const signature = () => JSON.stringify([question.value.trim(), depth.value]);
  const syncDraft = () => setWorkspaceDraftStatus(form, Boolean(question.value.trim()) && signature() !== lastSaved);
  form.addEventListener('input', syncDraft);
  form.addEventListener('change', syncDraft);

  function section(title, contents) {
    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = title;
    details.append(summary, contents);
    results.append(details);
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
    results.replaceChildren();
    status.textContent = job.error || `Research status · ${job.status}`;
    const title = document.createElement('h3');
    title.textContent = job.question;
    results.append(title);
    if (job.queries?.length) section('Search log', textList(job.queries));
    if (job.sources?.length) {
      const sources = document.createElement('ol');
      for (const source of job.sources) {
        const item = document.createElement('li');
        const url = webLink(source.url);
        const label = document.createElement(url ? 'a' : 'span');
        label.textContent = source.title || source.source_id;
        if (url) {
          label.href = url;
          label.target = '_blank';
          label.rel = 'noopener noreferrer';
        }
        const excerpt = document.createElement('p');
        excerpt.textContent = source.snippet || source.text?.slice(0, 600) || '';
        item.append(label, excerpt);
        sources.append(item);
      }
      section('Sources', sources);
    }
    if (job.learnings?.length) section('Source notes', textList(
      job.learnings.map((item) => `[${item.source_id}] ${item.text}`)
    ));
    if (job.report) {
      const report = document.createElement('pre');
      report.textContent = job.report;
      // Wide reports are keyboard-scrollable like the tool-call <pre> regions:
      // the <pre> itself is the focusable named scroll region, so a keyboard
      // user can reach lines that run past the viewport and scroll them with
      // the arrow keys. The global :focus-visible ring names the region.
      report.tabIndex = 0;
      report.setAttribute('role', 'region');
      report.setAttribute('aria-label', 'Scrollable cited report');
      section('Cited report', report);
    }
  }

  async function loadJobs(selected = '', owner = revision) {
    try {
      const { jobs: items } = await (await apiGet('/research/jobs')).json();
      if (!body.isConnected || owner !== revision) return;
      jobs.replaceChildren(new Option('Choose a job', ''),
        ...items.map((job) => new Option(`${job.question} (${job.status})`, job.id)));
      jobs.value = selected;
    } catch {
      if (body.isConnected && owner === revision) jobs.replaceChildren(new Option('Research history unavailable', ''));
    }
  }

  jobs.addEventListener('change', async () => {
    const id = jobs.value;
    const request = ++revision;
    results.replaceChildren();
    status.textContent = id ? 'Loading research…' : '';
    if (!id) return;
    try {
      const job = await (await apiGet(`/research/jobs/${encodeURIComponent(id)}`)).json();
      if (revision === request) display(job);
    } catch (error) {
      if (revision === request) status.textContent = error.message;
    }
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const text = question.value.trim();
    const expectedProvider = recipient.read();
    if (run.disabled || !expectedProvider || !text) return;
    const submitted = signature();
    const selectedDepth = Number(depth.value);
    const request = ++revision;
    recipient.setPending(true);
    jobs.disabled = true;
    form.setAttribute('aria-busy', 'true');
    form.setAttribute('data-workspace-pending-action', '');
    results.replaceChildren();
    status.textContent = 'Searching and reading sources…';
    try {
      const job = retryJob?.signature === submitted ? retryJob.job
        : await (await apiPost('/research/jobs', { question: text, depth: selectedDepth })).json();
      if (!body.isConnected) return;
      retryJob = { job, signature: submitted };
      lastSaved = submitted;
      syncDraft();
      const completed = await (await apiPost(`/research/jobs/${encodeURIComponent(job.id)}/run`, {
        expected_search_provider: expectedProvider,
      })).json();
      if (!body.isConnected || revision !== request) return;
      if (completed.status !== 'failed') retryJob = undefined;
      display(completed);
      await loadJobs(job.id, request);
    } catch (error) {
      if (body.isConnected && revision === request) {
        status.textContent = `Research could not complete: ${error.message || String(error)}`;
        if (error.status === 409 || error.status === 403) await recipient.refresh();
      }
    } finally {
      form.removeAttribute('aria-busy');
      form.removeAttribute('data-workspace-pending-action');
      recipient.setPending(false);
      jobs.disabled = false;
    }
  });
  await Promise.all([loadJobs(), recipient.refresh()]);
}
