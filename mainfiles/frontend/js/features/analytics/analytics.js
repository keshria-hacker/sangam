/**
 * Analytics dashboard UI — private, local-first usage stats (the analytics feed-style).
 *
 * Shown only when the backend `analytics` feature flag is on. All data is
 * per-user aggregates; raw events never leave the backend.
 */

import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { refreshAnalyticsAvailability } from './stream_metrics.js';
import { getSetting } from '../../shared/settings_store.js';

export const initAnalytics = refreshAnalyticsAvailability;

const currency = new Intl.NumberFormat(undefined, {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 6,
});

function countLabel(value) {
  return Number.isFinite(value) ? value.toLocaleString() : 'Unavailable';
}

function costLabel(value) {
  if (!Number.isFinite(value)) return 'Unavailable';
  if (value > 0 && value < 0.000001) return '&lt;$0.000001';
  return currency.format(value);
}

function durationLabel(value) {
  return Number.isFinite(value) ? `${value.toLocaleString()} ms` : 'Unavailable';
}

function renderUsage(summary, providers) {
  if (!summary?.messages) return '<p class="analytics-empty">No completed Chat requests recorded in this period.</p>';
  const table = providers.length ? `<div class="analytics-table-scroll" role="region" aria-label="Scroll provider usage" tabindex="0">
    <table class="cmp-lb">
      <caption>Chat usage by provider</caption>
      <thead><tr><th scope="col">Provider</th><th scope="col">Requests</th><th scope="col">Tokens</th>
        <th scope="col">Estimated cost</th><th scope="col">Average first text</th><th scope="col">Average reply time</th></tr></thead>
      <tbody>${providers.slice(0, 20).map((provider) => `<tr><th scope="row">${escapeHtml(provider.provider)}</th>
        <td>${countLabel(provider.messages)}</td><td>${countLabel(provider.tokens)}</td>
        <td>${costLabel(provider.cost_usd)}</td><td>${durationLabel(provider.average_first_text_ms)}</td>
        <td>${durationLabel(provider.average_duration_ms)}</td></tr>`).join('')}</tbody>
    </table></div>${providers.length > 20 ? `<p class="settings-hint">Showing the first 20 of ${providers.length} providers.</p>` : ''}` : '';
  return `<dl class="analytics-usage">
      <div><dt>Completed Chat requests</dt><dd>${countLabel(summary.messages)}</dd></div>
      <div><dt>Input tokens</dt><dd>${countLabel(summary.input_tokens)}</dd></div>
      <div><dt>Output tokens</dt><dd>${countLabel(summary.output_tokens)}</dd></div>
      <div><dt>Estimated cost</dt><dd>${costLabel(summary.cost_usd)}</dd></div>
      <div><dt>Average time to first reply text</dt><dd>${durationLabel(summary.average_first_text_ms)}</dd></div>
      <div><dt>Average reply time</dt><dd>${durationLabel(summary.average_duration_ms)}</dd></div>
    </dl>
    <p class="settings-hint">Measured requests out of ${countLabel(summary.messages)}:
      ${countLabel(summary.token_samples)} with token counts, ${countLabel(summary.cost_samples)} with price estimates,
      ${countLabel(summary.first_text_samples)} with first-text timing and
      ${countLabel(summary.duration_samples)} with reply timing. The server measures timing from the start of streaming.</p>${table}`;
}

/**
 * P3-26 usage ledger: tokens + estimated cost per provider and model,
 * plus the turns the router moved to a fallback provider. Rows come
 * from the account's own recorded Chat requests; a model with no
 * reported tokens shows "Unavailable", never a guessed number.
 */
function renderProviderLedger(rows, fallbacks) {
  const table = rows.length ? `<div class="analytics-table-scroll" role="region" aria-label="Scroll provider and model usage" tabindex="0">
    <table class="cmp-lb">
      <caption>Chat usage by provider and model</caption>
      <thead><tr><th scope="col">Provider</th><th scope="col">Model</th><th scope="col">Requests</th>
        <th scope="col">Input tokens</th><th scope="col">Output tokens</th><th scope="col">Estimated cost</th></tr></thead>
      <tbody>${rows.slice(0, 30).map((row) => `<tr><th scope="row">${escapeHtml(row.provider)}</th>
        <td>${escapeHtml(row.model)}</td><td>${countLabel(row.messages)}</td>
        <td>${countLabel(row.input_tokens)}</td><td>${countLabel(row.output_tokens)}</td>
        <td>${costLabel(row.cost_usd)}</td></tr>`).join('')}</tbody>
    </table></div>${rows.length > 30 ? `<p class="settings-hint">Showing the first 30 of ${rows.length} provider and model rows.</p>` : ''}`
    : '<p class="analytics-empty">No per-model usage recorded in this period.</p>';
  const recent = (fallbacks?.recent || []).slice(0, 10).map((entry) => {
    const why = entry.reason === 'quota_exceeded' ? 'quota exhausted'
      : entry.reason === 'rate_limit' ? 'rate limit' : (entry.reason || 'provider error');
    return `<li>${escapeHtml(entry.from_model || '?')} → ${escapeHtml(entry.to_model || '?')} (${escapeHtml(why)})</li>`;
  }).join('');
  const fallbackNote = fallbacks?.count
    ? `<p class="settings-hint">${countLabel(fallbacks.count)} request${fallbacks.count === 1 ? '' : 's'} switched to a fallback provider in this period.</p>${recent ? `<ul>${recent}</ul>` : ''}${(fallbacks.recent || []).length > 10 ? `<p class="settings-hint">Showing the first 10 of ${fallbacks.recent.length} recent switches.</p>` : ''}`
    : '<p class="settings-hint">No provider fallbacks in this period.</p>';
  return `<h4>Usage by provider and model</h4>${table}${fallbackNote}`;
}

function renderStreamHealth(health) {  if (!health?.numbered_streams && !health?.render_updates) {
    return '<p class="analytics-empty">No Chat stream measurements recorded in this period.</p>';
  }
  return `<dl class="analytics-usage">
      <div><dt>Numbered Chat streams measured</dt><dd>${countLabel(health.numbered_streams)}</dd></div>
      <div><dt>Streams with an observed gap</dt><dd>${countLabel(health.streams_with_gaps)}</dd></div>
      <div><dt>Missing events observed</dt><dd>${countLabel(health.missing_events)}</dd></div>
      <div><dt>Visible reply updates measured</dt><dd>${countLabel(health.render_updates)}</dd></div>
      <div><dt>Updates taking at least 16 ms</dt><dd>${countLabel(health.slow_render_updates)}</dd></div>
      <div><dt>Next-frame callbacks measured</dt><dd>${countLabel(health.frame_samples)}</dd></div>
      <div><dt>Next-frame waits taking at least 33 ms</dt><dd>${countLabel(health.delayed_frames)}</dd></div>
    </dl>
    <p class="settings-hint">A later numbered event can reveal a gap. A visible reply update is timed through Markdown rendering and, when available, through the next frame callback.</p>`;
}

/**
 * Render the Analytics dashboard into a tab body (replaces the old modal).
 */
export function renderAnalyticsTab(bodyEl) {
  void refreshAnalyticsAvailability();
  // P43-UI36: the opening range is the user's choice (default 14).
  const defaultDays = ['7', '14', '30'].includes(String(getSetting('analyticsDefaultRange')))
    ? String(getSetting('analyticsDefaultRange')) : '14';
  bodyEl.innerHTML = `
    <div class="analytics-tab">
      <div class="analytics-controls">
        <label for="analyticsDays">Usage date range</label>
        <select id="analyticsDays" class="provider-key-input">
          <option value="7"${defaultDays === '7' ? ' selected' : ''}>Last 7 days</option>
          <option value="14"${defaultDays === '14' ? ' selected' : ''}>Last 14 days</option>
          <option value="30"${defaultDays === '30' ? ' selected' : ''}>Last 30 days</option>
        </select>
        <button class="btn-secondary" type="button" data-analytics-refresh>Refresh usage</button>
      </div>
      <p class="analytics-note">Usage is stored on this server for your account when you opt in.</p>
      <p data-analytics-status role="status"></p>
      <div id="analyticsContent"></div>
    </div>`;
  const range = bodyEl.querySelector('#analyticsDays');
  const status = bodyEl.querySelector('[data-analytics-status]');
  const content = bodyEl.querySelector('#analyticsContent');
  let current;
  const state = { shownDays: null };
  const refresh = () => {
    current?.abort();
    current = new AbortController();
    return loadStats(content, status, range.value, current.signal, refresh, bodyEl.querySelector('[data-analytics-refresh]'), state);
  };
  range.addEventListener('change', refresh);
  bodyEl.querySelector('[data-analytics-refresh]').addEventListener('click', refresh);
  return refresh();
}

async function loadStats(content, status, days, signal, onRetry, focusTarget, state = { shownDays: null }) {
  // P43-UI36: never blank shown usage while loading or on failure —
  // that read as "no usage". Shown numbers stay, labelled by period.
  const hasShown = state.shownDays !== null && content.childElementCount > 0;
  status.textContent = hasShown
    ? `Loading usage… Showing the last ${state.shownDays} days, which may be out of date.`
    : 'Loading usage…';
  content.setAttribute('aria-busy', 'true');
  const hadContentFocus = content.contains(document.activeElement);
  try {
    const stats = await (await apiFetch(`/analytics/stats?days=${encodeURIComponent(days)}`, { signal })).json();
    if (signal.aborted || !content.isConnected) return;
    if (!stats.enabled) {
      state.shownDays = null;
      content.replaceChildren();
      // P31-UI24: disabled was a dead end. Name where to turn it on
      // and take the person there in one click.
      status.textContent = 'Usage analytics is off, so nothing is being recorded. ';
      const enable = document.createElement('button');
      enable.type = 'button';
      enable.className = 'btn-secondary btn-sm';
      enable.setAttribute('data-analytics-enable', '');
      enable.textContent = 'Open Privacy & Data settings';
      enable.addEventListener('click', () => {
        import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'privacy-overview'))
          .catch(() => { status.textContent = 'Could not open settings. Reload Sangam and try again.'; });
      });
      status.append(enable);
      return;
    }
    if (!Array.isArray(stats.per_day)) throw new Error('Usage data came back in an unexpected shape.');
    const dayRows = stats.per_day.map((d) => ({ day: String(d?.day ?? ''), count: Number.isFinite(d?.count) ? d.count : 0 }));
    const maxDay = Math.max(1, ...dayRows.map((d) => d.count));
    // D-OPT9-11: the bars are visual divs — no role, no label, 0
    // tabbables. 14 tab stops (one per bar) would be keyboard noise
    // for data already available in one place, so the chart itself
    // carries one labelled image role summarising the data (total +
    // peak day) and the <details> table below stays the full text
    // alternative. Bars stay non-tabbable by design.
    const totalDay = dayRows.reduce((sum, d) => sum + d.count, 0);
    const peakDay = dayRows.length
      ? dayRows.reduce((best, d) => (d.count > best.count ? d : best), dayRows[0])
      : null;
    const chartAttrs = peakDay ? ` role="img" aria-label="${escapeHtml(
      `Requests chart, ${dayRows.length} days, ${countLabel(totalDay)} requests in total, most on ${peakDay.day} with ${countLabel(peakDay.count)}`,
    )}"` : '';
    const bars = dayRows.map((d) => `
      <div class="abar-row">
        <span class="abar-label">${escapeHtml(d.day.slice(5) || d.day)}</span>
        <div class="abar-track"><div class="abar-fill" style="width:${Math.round((d.count / maxDay) * 100)}%"></div></div>
        <span class="abar-count">${countLabel(d.count)}</span>
      </div>`).join('');
    const types = (stats.by_type || []).slice(0, 20).map((t) => `
      <div class="astat-row"><span style="overflow-wrap:anywhere;min-width:0">${escapeHtml(String(t?.type ?? 'Unknown').replace(/_/g, ' '))}</span><strong>${countLabel(t.count)}</strong></div>`).join('');
    const models = (stats.top_models || []).slice(0, 20).map((m) => `
      <div class="astat-row"><span style="overflow-wrap:anywhere;min-width:0">${escapeHtml(m?.model ?? 'Unknown')}</span><strong>${countLabel(m.count)}</strong></div>`).join('');
    const activityText = dayRows.length ? `<details class="create-diagram-text"><summary>Read requests</summary>
      <table class="cmp-lb">
        <caption>Requests by day</caption>
        <thead><tr><th scope="col">Day</th><th scope="col">Requests</th></tr></thead>
        <tbody>${dayRows.map((d) => `<tr><th scope="row">${escapeHtml(d.day)}</th><td>${countLabel(d.count)}</td></tr>`).join('')}</tbody>
      </table></details>` : '';
    content.innerHTML = `
      <h4>Chat usage</h4>
      ${renderUsage(stats.summary, stats.by_provider || [])}
      ${renderProviderLedger(stats.by_provider_model || [], stats.fallbacks || null)}
      <h4>Chat stream health</h4>
      ${renderStreamHealth(stats.stream_health)}
      <div class="astat-total"><strong>${countLabel(stats.total_events)}</strong><span>events in ${countLabel(stats.days)} days</span></div>
      <h4>Requests</h4>
      <div class="abar-chart"${chartAttrs}>${bars || '<p class="analytics-empty">No requests yet.</p>'}</div>
      ${activityText}
      <div class="analytics-cols">
        <div><h4>By type</h4>${types || '<p class="analytics-empty">No activity by type yet.</p>'}${(stats.by_type || []).length > 20 ? `<p class="settings-hint">Showing the first 20 of ${stats.by_type.length} types.</p>` : ''}</div>
        <div><h4>Top models</h4>${models || '<p class="analytics-empty">No models used yet.</p>'}${(stats.top_models || []).length > 20 ? `<p class="settings-hint">Showing the first 20 of ${stats.top_models.length} models.</p>` : ''}</div>
      </div>
      <div id="arenaSection"><h4>Arena leaderboard</h4><div class="loading">Loading…</div></div>`;
    state.shownDays = days;
    status.textContent = '';
    if (hadContentFocus) focusTarget?.focus();
    void loadArena(content.querySelector('#arenaSection'), signal);
  } catch (err) {
    if (!signal.aborted && content.isConnected) {
      status.textContent = `Could not load usage: ${err?.message || String(err)} `
        + (hasShown ? `Showing the last ${state.shownDays} days, which may be out of date. ` : '');
      const retry = document.createElement('button');
      retry.type = 'button';
      retry.className = 'btn-secondary btn-sm';
      retry.setAttribute('data-analytics-retry', '');
      retry.textContent = 'Try again';
      retry.addEventListener('click', () => onRetry?.());
      status.append(retry);
    }
  } finally {
    if (!signal.aborted) content.removeAttribute('aria-busy');
  }
}

async function loadArena(section, signal) {
  if (!section) return;
  try {
    const data = await (await apiFetch('/arena/leaderboard', { signal })).json();
    if (signal.aborted || !section.isConnected) return;
    const board = data.leaderboard || [];
    if (!board.length) {
      section.innerHTML = '<h4>Arena leaderboard</h4><p class="analytics-empty">No Arena votes yet. Use Compare to vote.</p>';
      return;
    }
    section.innerHTML = `<h4>Arena leaderboard</h4>
      <div class="analytics-table-scroll" role="region" aria-label="Scroll Arena leaderboard" tabindex="0">
      <table class="cmp-lb">
        <caption>Arena leaderboard</caption>
        <thead><tr><th scope="col">Model</th><th scope="col">Wins</th><th scope="col">Losses</th><th scope="col">Win rate</th></tr></thead>
        <tbody>${board.slice(0, 30).map((r) => `
          <tr><th scope="row">${escapeHtml(r.model)}</th><td>${countLabel(r.wins)}</td><td>${countLabel(r.losses)}</td>
          <td>${Number.isFinite(r.win_rate) ? `${(r.win_rate * 100).toFixed(1)}%` : 'Unavailable'}</td></tr>`).join('')}
        </tbody>
      </table></div>
      ${board.length > 30 ? `<p class="settings-hint">Showing the first 30 of ${board.length} models.</p>` : ''}
      <p class="cmp-muted">${countLabel(data.total_votes)} votes total</p>`;
  } catch {
    if (!signal.aborted && section.isConnected) {
      section.innerHTML = '<h4>Arena leaderboard</h4><p class="analytics-empty" role="alert">Could not load the leaderboard. '
        + '<button type="button" class="btn-secondary btn-sm" data-arena-retry>Try again</button></p>';
      const arenaRetry = section.querySelector('[data-arena-retry]');
      arenaRetry?.addEventListener('click', () => {
        if (arenaRetry.disabled) return;
        arenaRetry.disabled = true;
        void loadArena(section, signal);
      });
    }
  }
}
