import { apiFetch } from '../../shared/http.js';
import { validArtifactRevisionId } from '../../shared/artifact_preview.js';

export function wireRevisionDiff(panel, artifact) {
  const form = panel.querySelector('form');
  const choice = form.querySelector('select');
  const submit = form.querySelector('button');
  const retry = panel.querySelector('[data-retry-versions]');
  const status = panel.querySelector('[role="status"]');
  const output = panel.querySelector('pre');
  const base = `/artifacts/${encodeURIComponent(artifact.id)}`;
  let versionsLoaded = false;
  let loadingVersions = false;
  let comparison;

  async function loadVersions() {
    if (!panel.open || versionsLoaded || loadingVersions) return;
    loadingVersions = true;
    retry.hidden = true;
    status.textContent = 'Loading saved revisions…';
    try {
      const { versions } = await (await apiFetch(`${base}/versions`)).json();
      if (!panel.isConnected) return;
      const alternatives = versions.filter(({ revision_id, version }) =>
        revision_id !== artifact.revision_id && validArtifactRevisionId(revision_id) && Number.isSafeInteger(version));
      const versionCounts = new Map([[artifact.version, 1]]);
      for (const { version } of alternatives) versionCounts.set(version, (versionCounts.get(version) || 0) + 1);
      for (const version of alternatives) {
        const suffix = versionCounts.get(version.version) > 1 ? ` (${version.revision_id})` : '';
        const option = new Option(`Version ${version.version}${suffix}`, version.revision_id);
        choice.add(option);
      }
      form.hidden = alternatives.length === 0;
      status.textContent = alternatives.length ? '' : 'There are no other saved revisions.';
      versionsLoaded = true;
    } catch (error) {
      if (!panel.isConnected) return;
      status.textContent = `Could not load revisions. ${error?.message || String(error)}`;
      retry.hidden = false;
    } finally {
      loadingVersions = false;
    }
  }

  function clearComparison() {
    comparison?.abort();
    comparison = null;
    submit.removeAttribute('aria-disabled');
    output.hidden = true;
    output.textContent = '';
    status.textContent = '';
  }

  panel.addEventListener('toggle', () => {
    if (panel.open) void loadVersions();
    else if (comparison) clearComparison();
  });
  retry.addEventListener('click', () => {
    panel.querySelector('summary').focus();
    void loadVersions();
  });
  choice.addEventListener('change', clearComparison);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (comparison || !panel.open) return;
    const target = choice.value;
    const request = new AbortController();
    comparison = request;
    submit.setAttribute('aria-disabled', 'true');
    output.hidden = true;
    status.textContent = 'Comparing saved source…';
    try {
      const query = new URLSearchParams({ from_revision_id: artifact.revision_id, to_revision_id: target });
      const diff = await (await apiFetch(`${base}/diff?${query}`, { signal: request.signal })).json();
      if (request.signal.aborted || !panel.isConnected) return;
      if (diff.from_revision_id !== artifact.revision_id || diff.to_revision_id !== target) {
        throw new Error('The compared revisions did not match this request.');
      }
      const direction = `Version ${diff.from_version} to version ${diff.to_version}.`;
      status.textContent = direction + (diff.truncated ? ' Showing the first changes.' : diff.diff ? '' : ' Source is unchanged.');
      output.textContent = diff.diff;
      output.hidden = !diff.diff;
    } catch (error) {
      if (request.signal.aborted || !panel.isConnected) return;
      status.textContent = `Could not compare revisions. ${error?.message || String(error)}`;
    } finally {
      if (comparison === request) {
        comparison = null;
        submit.removeAttribute('aria-disabled');
      }
    }
  });
}
