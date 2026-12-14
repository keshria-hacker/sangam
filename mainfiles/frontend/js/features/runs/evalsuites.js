/**
 * Eval suites — Phase 8 P8-EVAL-1.
 *
 * Plain-language panel inside the Runs quality area: test suites made
 * of cases, runs against models you name, a regression check against
 * a pinned baseline, and improvement proposals that are never applied
 * without your approval. Nothing here calls a model until you approve
 * a suite and press Run; a judge model is a separate opt-in because it
 * receives each prompt, reply, and rubric.
 */
import { apiFetch, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml } from '../../shared/utils.js';

console.log('[Module] evalsuites.js loaded');

async function jsonOrThrow(res) {
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data?.detail || `HTTP ${res.status}`);
  return data;
}

function pct(value) {
  return `${Math.round(Number(value || 0) * 100)}%`;
}

function runLine(run) {
  const overall = run.summary?.overall || {};
  return `<li><strong>${escapeHtml(String(run.variant_label || run.kind || 'run'))}</strong>`
    + ` · suite v${Number(run.suite_version) || 0}`
    + ` · pass ${pct(overall.pass_rate)} (${Number(overall.passes) || 0}/${Number(overall.results) || 0})`
    + ` · avg score ${pct(overall.avg_score)}`
    + (overall.avg_latency_ms ? ` · avg ${Number(overall.avg_latency_ms)} ms` : '')
    + ` <button type="button" class="btn-secondary" data-eval-baseline="${escapeHtml(run.id)}">Pin as baseline</button>`
    + ` <button type="button" class="btn-secondary" data-eval-gate="${escapeHtml(run.id)}">Check against baseline</button></li>`;
}

function proposalLine(p) {
  const buttons = [];
  if (p.status === 'proposed' || p.status === 'evaluated') {
    buttons.push(`<button type="button" class="btn-secondary" data-eval-proposal-evaluate="${escapeHtml(p.id)}">Evaluate (A/B)</button>`);
    buttons.push(`<button type="button" class="btn-secondary" data-eval-proposal-approve="${escapeHtml(p.id)}">Approve</button>`);
    buttons.push(`<button type="button" class="btn-secondary" data-eval-proposal-reject="${escapeHtml(p.id)}">Reject</button>`);
  }
  if (p.status === 'approved') {
    buttons.push(`<button type="button" class="btn-secondary" data-eval-proposal-apply="${escapeHtml(p.id)}">Apply</button>`);
  }
  if (p.status === 'applied') {
    buttons.push(`<button type="button" class="btn-secondary" data-eval-proposal-rollback="${escapeHtml(p.id)}">Roll back</button>`);
  }
  return `<li><strong>${escapeHtml(String(p.title))}</strong> · ${escapeHtml(String(p.status))}`
    + (p.gate_verdict ? ` · gate ${escapeHtml(String(p.gate_verdict))}` : '')
    + ` ${buttons.join(' ')}</li>`;
}

export async function renderEvalSuites(container) {
  if (!container) return;
  container.innerHTML = '<p class="settings-hint" role="status">Loading test suites…</p>';
  let suites = [];
  let presets = [];
  try {
    const [suiteRes, presetRes] = await Promise.all([
      apiFetch('/eval-suites'), apiFetch('/eval-suites/presets'),
    ]);
    suites = (await jsonOrThrow(suiteRes)).suites || [];
    presets = (await jsonOrThrow(presetRes)).presets || [];
  } catch (err) {
    container.innerHTML = `<p class="settings-hint">Test suites unavailable: ${escapeHtml(err?.message || String(err))}</p>`;
    return;
  }
  container.innerHTML = `
    <h4>Test suites</h4>
    <p class="settings-hint">A suite is a set of test cases with checks. Creating or importing one never calls a model — you approve a suite first, then choose models and press Run. Those models receive the case prompts.</p>
    ${presets.length ? `<p>${presets.map((p) => `<button type="button" class="btn-secondary" data-eval-preset="${escapeHtml(p.id)}">Import: ${escapeHtml(p.name)} (${Number(p.case_count) || 0} cases)</button>`).join(' ')}</p>` : ''}
    <form data-eval-create aria-label="Create a test suite">
      <label>Suite name <input type="text" name="name" class="provider-key-input" maxlength="120" required placeholder="My checks"></label>
      <label>Improvement mode
        <select name="improvement_mode" class="provider-key-input">
          <option value="off">Off — no proposals</option>
          <option value="lite">Lite — drafts only</option>
          <option value="full" selected>Full — evaluate, then approve</option>
          <option value="ultra">Ultra — gate must pass, no override</option>
        </select>
      </label>
      <button type="submit" class="btn-secondary">Create suite</button>
    </form>
    ${suites.length ? `<ul>${suites.map((s) => `<li><strong>${escapeHtml(String(s.name))}</strong> · v${Number(s.version) || 0} · ${Number(s.case_count) || 0} case(s) · ${s.approved ? 'approved for runs' : 'not approved'} · mode ${escapeHtml(String(s.improvement_mode))} <button type="button" class="btn-secondary" data-eval-open="${escapeHtml(s.id)}" aria-label="Open test suite ${escapeHtml(String(s.name))}">Open</button></li>`).join('')}</ul>`
      : '<p class="settings-hint">No suites yet. Import a preset above or create your own.</p>'}
    <div data-eval-detail role="region" aria-label="Suite detail"></div>
    <div data-eval-depth role="region" aria-label="Calibration, imports, templates and trained models"></div>`;

  const rerender = () => renderEvalSuites(container);
  container.querySelector('[data-eval-create]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    try {
      await jsonOrThrow(await apiPost('/eval-suites', {
        name: form.elements.name.value.trim(),
        improvement_mode: form.elements.improvement_mode.value,
      }));
      showToast({ type: 'success', title: 'Suite created', message: 'It starts unapproved — no model calls yet.' });
      await rerender();
    } catch (err) {
      showToast({ type: 'error', title: 'Could not create suite', message: err.message });
    }
  });
  container.querySelectorAll('[data-eval-preset]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await jsonOrThrow(await apiPost(`/eval-suites/presets/${encodeURIComponent(btn.dataset.evalPreset)}/import`, {}));
        showToast({ type: 'success', title: 'Preset imported', message: 'Approve it before running.' });
        await rerender();
      } catch (err) {
        showToast({ type: 'error', title: 'Import failed', message: err.message });
      }
    });
  });
  renderEvalDepth(container.querySelector('[data-eval-depth]'), suites);
  container.querySelectorAll('[data-eval-open]').forEach((btn) => {
    btn.addEventListener('click', () => renderSuiteDetail(
      container.querySelector('[data-eval-detail]'), btn.dataset.evalOpen, rerender));
  });
}

async function renderSuiteDetail(detail, suiteId, rerender) {
  if (!detail) return;
  detail.innerHTML = '<p class="settings-hint" role="status">Loading suite…</p>';
  let data;
  try {
    data = await jsonOrThrow(await apiFetch(`/eval-suites/${encodeURIComponent(suiteId)}`));
  } catch (err) {
    detail.innerHTML = `<p class="settings-hint">${escapeHtml(err.message)}</p>`;
    return;
  }
  const suite = data.suite;
  const calibration = await apiFetch(`/eval-suites/${encodeURIComponent(suiteId)}/calibration`)
    .then((r) => r.json()).catch(() => null);
  detail.innerHTML = `
    <h5>${escapeHtml(String(suite.name))} (v${Number(suite.version) || 0})</h5>
    <p class="settings-hint">${suite.approved ? 'Approved for model runs.' : 'Not approved — runs are blocked until you approve.'}
    ${suite.baseline_run_id ? ` Baseline run pinned.` : ' No baseline pinned yet.'}</p>
    ${suite.approved ? '' : '<button type="button" class="btn-secondary" data-eval-approve>Approve for model runs</button>'}
    <h6>Cases (${data.cases.length})</h6>
    ${data.cases.length ? `<ul>${data.cases.map((c) => `<li>${escapeHtml(String(c.prompt).slice(0, 120))} <span class="settings-hint">(${c.scorers.map((s) => escapeHtml(String(s.type))).join(', ')})</span></li>`).join('')}</ul>`
      : '<p class="settings-hint">No cases yet.</p>'}
    <form data-eval-case aria-label="Add a case">
      <label>Prompt <input type="text" name="prompt" class="provider-key-input" maxlength="8000" required></label>
      <label>Reply must contain <input type="text" name="contains" class="provider-key-input" maxlength="500" required></label>
      <button type="submit" class="btn-secondary">Add case</button>
    </form>
    <h6>Run</h6>
    <form data-eval-run aria-label="Run this suite">
      <label>Models (comma separated, up to 4) <input type="text" name="models" class="provider-key-input" required placeholder="provider/model"></label>
      <label>Variant label <input type="text" name="variant_label" class="provider-key-input" maxlength="80" placeholder="baseline"></label>
      <label>System prompt override (optional, for A/B) <input type="text" name="system_override" class="provider-key-input" maxlength="8000"></label>
      <label>Judge model (optional) <input type="text" name="judge_model" class="provider-key-input" maxlength="200"></label>
      <label><input type="checkbox" name="confirm_judge_egress"> I understand the judge model receives each prompt, reply, and rubric</label>
      <button type="submit" class="btn-secondary">Run suite</button>
      <p class="settings-hint" data-eval-run-status role="status"></p>
    </form>
    <h6>Runs</h6>
    ${data.runs.length ? `<ul>${data.runs.map(runLine).join('')}</ul>` : '<p class="settings-hint">No runs yet.</p>'}
    <p class="settings-hint" data-eval-gate-status role="status"></p>
    <h6>Judge calibration</h6>
    <p class="settings-hint">${calibration && calibration.labelled
      ? `${Number(calibration.labelled)} labelled result(s) · agreement ${pct(calibration.agreement)} · kappa ${calibration.kappa ?? 'n/a'}`
      : 'No human labels yet — label results through the API to measure how well the checks agree with you.'}</p>
    <p><button type="button" class="btn-secondary" data-eval-tempfit>Fit temperature from labelled results</button>
    <span class="settings-hint" data-eval-tempfit-status role="status"></span></p>
    <h6>Improvement proposals</h6>
    <p class="settings-hint">Proposals rewrite a saved prompt only after evaluation and your approval. Applying keeps a snapshot so you can roll back exactly.</p>
    ${data.proposals.length ? `<ul>${data.proposals.map(proposalLine).join('')}</ul>` : '<p class="settings-hint">No proposals yet.</p>'}
    <form data-eval-draft aria-label="Draft a proposal from failures">
      <label>Saved prompt ID <input type="text" name="prompt_id" class="provider-key-input" maxlength="12" required></label>
      <label>Run with failures <select name="run_id" class="provider-key-input">${data.runs.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(String(r.variant_label || r.kind))} · pass ${pct(r.summary?.overall?.pass_rate)}</option>`).join('')}</select></label>
      <label>Model to evaluate with <input type="text" name="model" class="provider-key-input" placeholder="provider/model"></label>
      <button type="submit" class="btn-secondary">Draft proposal from failures</button>
    </form>`;

  const refresh = async () => { await renderSuiteDetail(detail, suiteId, rerender); };
  const act = async (fn, okTitle) => {
    try {
      const result = await fn();
      showToast({ type: 'success', title: okTitle, message: result?.message || '' });
      await refresh();
      return result;
    } catch (err) {
      showToast({ type: 'error', title: 'Something failed', message: err.message });
      return null;
    }
  };
  detail.querySelector('[data-eval-approve]')?.addEventListener('click', () => act(
    async () => jsonOrThrow(await apiPost(`/eval-suites/${suiteId}/approve`, {})),
    'Suite approved'));
  detail.querySelector('[data-eval-case]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    await act(async () => jsonOrThrow(await apiPost(`/eval-suites/${suiteId}/cases`, {
      prompt: form.elements.prompt.value.trim(),
      scorers: [{ type: 'contains', value: form.elements.contains.value.trim() }],
    })), 'Case added');
  });
  detail.querySelector('[data-eval-run]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    const status = detail.querySelector('[data-eval-run-status]');
    status.textContent = 'Running… models are receiving the case prompts.';
    await act(async () => {
      const result = await jsonOrThrow(await apiPost(`/eval-suites/${suiteId}/run`, {
        models: form.elements.models.value.split(',').map((m) => m.trim()).filter(Boolean),
        variant_label: form.elements.variant_label.value.trim(),
        system_override: form.elements.system_override.value,
        judge_model: form.elements.judge_model.value.trim(),
        confirm_judge_egress: form.elements.confirm_judge_egress.checked,
      }));
      return { message: `Pass rate ${pct(result.run.summary?.overall?.pass_rate)}` };
    }, 'Run finished');
  });
  detail.querySelector('[data-eval-tempfit]')?.addEventListener('click', async () => {
    const status = detail.querySelector('[data-eval-tempfit-status]');
    try {
      const fit = await jsonOrThrow(await apiPost(`/eval-suites/${suiteId}/temperature-fit`, {}));
      status.textContent = `Temperature ${fit.temperature} from ${fit.samples} labelled result(s); error (ECE) ${fit.before.ece} → ${fit.after.ece}.`;
    } catch (err) { status.textContent = err.message; }
  });
  detail.querySelectorAll('[data-eval-baseline]').forEach((btn) => {
    btn.addEventListener('click', () => act(
      async () => jsonOrThrow(await apiPost(`/eval-suites/${suiteId}/baseline`,
        { candidate_run_id: btn.dataset.evalBaseline })), 'Baseline pinned'));
  });
  detail.querySelectorAll('[data-eval-gate]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      const status = detail.querySelector('[data-eval-gate-status]');
      try {
        const gate = await jsonOrThrow(await apiPost(`/eval-suites/${suiteId}/gate`,
          { candidate_run_id: btn.dataset.evalGate }));
        status.textContent = `Regression check: ${gate.verdict.toUpperCase()}`
          + (gate.reasons?.length ? ` — ${gate.reasons.join(' ')}` : ' — no drop beyond tolerance.')
          + (gate.regressions?.length ? ` ${gate.regressions.length} case(s) regressed.` : '');
      } catch (err) {
        status.textContent = err.message;
      }
    });
  });
  detail.querySelector('[data-eval-draft]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    detail.dataset.evalModel = form.elements.model.value.trim();
    await act(async () => jsonOrThrow(await apiPost(
      `/eval-suites/${suiteId}/proposals/draft-from-failures`, {
        prompt_id: form.elements.prompt_id.value.trim(),
        run_id: form.elements.run_id.value,
      })), 'Proposal drafted');
  });
  const proposalAction = (selector, path, body = () => ({}), title) => {
    detail.querySelectorAll(selector).forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = Object.values(btn.dataset)[0];
        act(async () => jsonOrThrow(await apiPost(
          `/eval-suites/${suiteId}/proposals/${id}/${path}`, body())), title);
      });
    });
  };
  proposalAction('[data-eval-proposal-evaluate]', 'evaluate',
    () => ({ model: detail.dataset.evalModel || '' }), 'Proposal evaluated');
  proposalAction('[data-eval-proposal-approve]', 'approve', () => ({}), 'Proposal approved');
  proposalAction('[data-eval-proposal-reject]', 'reject', () => ({}), 'Proposal rejected');
  proposalAction('[data-eval-proposal-apply]', 'apply', () => ({}), 'Proposal applied');
  proposalAction('[data-eval-proposal-rollback]', 'rollback', () => ({}), 'Rolled back');
}


// --- P8-EVAL-2: corpus import, skill gate, visual benchmark, template
// gallery (generated previews, no image assets), trained-model registry.
function previewSvg(preview) {
  const hue = Number(preview?.hue) || 0;
  const shapes = (preview?.shapes || []).map((s) => {
    const fill = `hsl(${(hue + (Number(s.hue_offset) || 0) + 360) % 360} 45% 62%)`;
    const x = Number(s.x) || 0; const y = Number(s.y) || 0; const size = Number(s.size) || 12;
    if (s.kind === 'circle') return `<circle cx="${x}" cy="${y}" r="${size / 2}" fill="${fill}"/>`;
    if (s.kind === 'triangle') return `<polygon points="${x},${y} ${x + size},${y + size} ${x - size},${y + size}" fill="${fill}"/>`;
    return `<rect x="${x}" y="${y}" width="${size}" height="${size}" rx="3" fill="${fill}"/>`;
  }).join('');
  return `<svg viewBox="0 0 100 75" width="100" height="75" role="img" aria-label="Generated preview"><rect width="100" height="75" fill="hsl(${hue} 40% 88%)"/>${shapes}</svg>`;
}

async function renderEvalDepth(el, suites) {
  if (!el) return;
  let templates = [];
  let models = [];
  try {
    const [tplRes, modelRes] = await Promise.all([
      apiFetch('/eval-depth/image-templates'), apiFetch('/eval-depth/trained-models'),
    ]);
    templates = (await jsonOrThrow(tplRes)).templates || [];
    models = (await jsonOrThrow(modelRes)).models || [];
  } catch (err) {
    el.innerHTML = `<p class="settings-hint">Extra checks unavailable: ${escapeHtml(err?.message || String(err))}</p>`;
    return;
  }
  const suiteOptions = suites.map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(String(s.name))}</option>`).join('');
  el.innerHTML = `
    <h4>Calibration, imports and trained models</h4>
    <h5>Import a memory benchmark file</h5>
    <p class="settings-hint">Paste your own LongMemEval-style, LoCoMo-style, or generic JSON/JSONL. It becomes an unapproved suite — no score is claimed until you approve and run it.</p>
    <form data-depth-corpus aria-label="Import corpus">
      <label>Format <select name="format" class="provider-key-input">
        <option value="longmemeval">LongMemEval-style</option>
        <option value="locomo">LoCoMo-style</option>
        <option value="generic">Generic JSON/JSONL</option></select></label>
      <label>Suite name <input type="text" name="name" class="provider-key-input" maxlength="120"></label>
      <label>File content <textarea name="content" class="provider-key-input" rows="4" required></textarea></label>
      <button type="submit" class="btn-secondary">Import as unapproved suite</button>
      <span class="settings-hint" data-depth-corpus-status role="status"></span>
    </form>
    <h5>Skill security + eval gate</h5>
    <form data-depth-gate aria-label="Skill gate">
      <label>Skill ID <input type="text" name="skill_id" class="provider-key-input" required placeholder="web-search"></label>
      <label>Eval suite <select name="suite_id" class="provider-key-input"><option value="">None linked</option>${suiteOptions}</select></label>
      <button type="submit" class="btn-secondary">Check gate</button>
      <span class="settings-hint" data-depth-gate-status role="status"></span>
    </form>
    <h5>Visual vs text retrieval (own fixtures)</h5>
    <p><button type="button" class="btn-secondary" data-depth-visual>Run fixture benchmark</button>
    <span class="settings-hint" data-depth-visual-status role="status"></span></p>
    <h5>Image prompt templates</h5>
    <p class="settings-hint">Original templates; previews are generated here, not image files.</p>
    <div>${templates.map((tpl) => `<figure>${previewSvg(tpl.preview)}<figcaption><strong>${escapeHtml(tpl.title)}</strong><br><span class="settings-hint">${escapeHtml(tpl.category)} · ${escapeHtml(tpl.attribution)}</span><br><button type="button" class="btn-secondary" data-depth-template="${escapeHtml(tpl.id)}">Use template</button></figcaption></figure>`).join('')}</div>
    <p class="settings-hint" data-depth-template-status role="status"></p>
    <h5>Trained models and adapters</h5>
    <p class="settings-hint">Register an adapter you trained elsewhere to version, benchmark, activate, or roll back. Sangam does not train models, and registering alone does not serve one.</p>
    ${models.length ? `<ul>${models.map((m) => `<li><strong>${escapeHtml(m.name)}</strong> v${escapeHtml(m.version)} · ${escapeHtml(m.kind)} · ${escapeHtml(m.status)}${m.serving_model_id ? ` · serves as ${escapeHtml(m.serving_model_id)}` : ''} <button type="button" class="btn-secondary" data-depth-activate="${escapeHtml(m.id)}">Activate</button></li>`).join('')}</ul>` : '<p class="settings-hint">No trained models registered yet.</p>'}
    <form data-depth-model aria-label="Register trained model">
      <label>Name <input type="text" name="name" class="provider-key-input" maxlength="120" required></label>
      <label>Kind <select name="kind" class="provider-key-input">
        <option value="lora">LoRA adapter</option><option value="full">Full model</option>
        <option value="character">Character</option><option value="style">Style</option>
        <option value="concept">Concept</option><option value="pose">Pose</option></select></label>
      <label>Base model <input type="text" name="base_model" class="provider-key-input" maxlength="200"></label>
      <label>Artifact reference <input type="text" name="artifact_ref" class="provider-key-input" maxlength="500" placeholder="folder or file name"></label>
      <label>Version <input type="text" name="version" class="provider-key-input" maxlength="40" value="1"></label>
      <label>Serving model ID <input type="text" name="serving_model_id" class="provider-key-input" maxlength="200" placeholder="as your local engine names it"></label>
      <button type="submit" class="btn-secondary">Register</button>
      <span class="settings-hint" data-depth-model-status role="status"></span>
    </form>`;
  const status = (sel, msg) => { const n = el.querySelector(sel); if (n) n.textContent = msg; };
  el.querySelector('[data-depth-corpus]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    try {
      const out = await jsonOrThrow(await apiPost('/eval-depth/corpus/import', {
        format: form.elements.format.value, name: form.elements.name.value.trim(),
        content: form.elements.content.value,
      }));
      status('[data-depth-corpus-status]', `Imported ${out.imported} case(s), skipped ${out.skipped}. Suite is unapproved.`);
    } catch (err) { status('[data-depth-corpus-status]', err.message); }
  });
  el.querySelector('[data-depth-gate]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    try {
      const out = await jsonOrThrow(await apiPost('/eval-depth/skill-gate', {
        skill_id: form.elements.skill_id.value.trim(), suite_id: form.elements.suite_id.value,
      }));
      status('[data-depth-gate-status]', `Gate: ${out.verdict.toUpperCase()} — ${out.checks.map((c) => `${c.check}: ${c.status}`).join(', ')}`);
    } catch (err) { status('[data-depth-gate-status]', err.message); }
  });
  el.querySelector('[data-depth-visual]')?.addEventListener('click', async () => {
    try {
      const out = await jsonOrThrow(await apiPost('/eval-depth/visual-benchmark', { k: 3 }));
      status('[data-depth-visual-status]',
        `Fixture recall@3 — text ${pct(out.summary.text.recall_at_3)}, visual ${pct(out.summary.visual.recall_at_3)}, combined ${pct(out.summary.combined.recall_at_3)}. Fixtures only.`);
    } catch (err) { status('[data-depth-visual-status]', err.message); }
  });
  el.querySelectorAll('[data-depth-template]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        const out = await jsonOrThrow(await apiPost(
          `/eval-depth/image-templates/${encodeURIComponent(btn.dataset.depthTemplate)}/render`,
          { subject: 'your subject' }));
        status('[data-depth-template-status]', out.prompt);
      } catch (err) { status('[data-depth-template-status]', err.message); }
    });
  });
  el.querySelector('[data-depth-model]')?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.target;
    try {
      await jsonOrThrow(await apiPost('/eval-depth/trained-models', {
        name: form.elements.name.value.trim(), kind: form.elements.kind.value,
        base_model: form.elements.base_model.value.trim(),
        artifact_ref: form.elements.artifact_ref.value.trim(),
        version: form.elements.version.value.trim(),
        serving_model_id: form.elements.serving_model_id.value.trim(),
      }));
      await renderEvalDepth(el, suites);
    } catch (err) { status('[data-depth-model-status]', err.message); }
  });
  el.querySelectorAll('[data-depth-activate]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      try {
        await jsonOrThrow(await apiPost(`/eval-depth/trained-models/${btn.dataset.depthActivate}/activate`, {}));
        await renderEvalDepth(el, suites);
      } catch (err) { status('[data-depth-model-status]', err.message); }
    });
  });
}
