/**
 * Nav source of truth — defines the studio rail (Sangam-native).
 *
 * Grouped by intent, not technology. Each item: icon, label, badge,
 * action. Feeds the rail, command palette, and deep links.
 * Features that are off show as muted with "Turn on" (never invisible).
 */
import { openToolTab, showTool, switchTab, getActiveViewTool } from '../features/tabs/tabs.js';
import { apiPost } from '../shared/http.js';
import { updateFeaturesCache } from '../shared/features.js';
import { showToast } from '../shared/toast.js';

console.log('[Module] nav.js loaded');

// Chat is always available in its pinned tab. The rail opens the other
// top-level destinations.
// REF-10 (D-REF-16-A / OQ-1): Overview is first — it is the front door.
// D-SB-6: Settings is NOT a rail item any more — it is app chrome, so it
// lives in the sidebar footer (#sidebarSettingsBtn, wired by
// initFooterSettingsButton below) with the same view:settings action.
// The old NAV_BOTTOM array is deleted, not kept as dead weight.
export const NAV_ITEMS = [
  { id: 'home',      label: 'Overview',  icon: 'fa-house',            action: 'view:home' },
  { id: 'work',      label: 'Work',      icon: 'fa-briefcase',        action: 'view:work' },
  { id: 'create',    label: 'Create',    icon: 'fa-wand-magic-sparkles', action: 'view:create' },
  { id: 'knowledge', label: 'Knowledge', icon: 'fa-brain',            action: 'view:knowledge' },
  { id: 'library',   label: 'Library',   icon: 'fa-book',            action: 'view:library' },
];

let handlers = {};

export function registerNavHandler(action, fn) {
  handlers[action] = fn;
}

export function navigate(action) {
  if (handlers[action]) {
    handlers[action]();
    return;
  }
  if (action === 'chat') {
    switchTab('main');
    return;
  }
  // Legacy view actions now open/focus the destination's singleton tab.
  if (action.startsWith('view:')) {
    showTool(action.slice(5));
    return;
  }
  // Feature actions use the same tab owner.
  if (action.startsWith('tab:')) {
    openToolTab(action.slice(4));
  }
}

/** Mark one rail item active (visual + aria-current) and move focus into
 *  the newly shown view so keyboard/screen-reader users land on content. */
export function markRailActive(container, itemId, moveFocus = true) {
  container.querySelectorAll('.rail-item').forEach((b) => {
    b.classList.remove('active');
    b.removeAttribute('aria-current');
  });
  const btn = container.querySelector(`.rail-item[data-nav="${itemId}"]`);
  if (btn) {
    btn.classList.add('active');
    btn.setAttribute('aria-current', 'page');
  }
  if (!moveFocus) return;
  const toolHidden = document.getElementById('toolView')?.classList.contains('hidden');
  const title = document.getElementById('toolViewTitle');
  const target = (!toolHidden && title) ? title : document.getElementById('chatView');
  if (target) {
    if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
    target.focus({ preventScroll: true });
  }
}

/** Build the rail DOM into a container. */
export function renderRail(container, features = {}) {
  if (!container.dataset.tabSync) {
    container.dataset.tabSync = '1';
    document.addEventListener('sangam:tab-changed', (event) => {
      markRailActive(container, event.detail.destination, false);
    });
  }
  container.innerHTML = '';
  const all = [...NAV_ITEMS];
  for (const item of all) {
    const off = item.feature && !features[item.feature];
    const btn = document.createElement('button');
    btn.className = 'rail-item' + (off ? ' rail-off' : '');
    btn.dataset.nav = item.id;
    btn.title = off ? `${item.label} — enable in Settings → Features` : item.label;
    btn.setAttribute('aria-label', item.label);
    btn.innerHTML = `<i class="fa-solid ${item.icon}"></i><span class="rail-label">${item.label}</span>`
      + (off ? '<span class="rail-turnon">Turn on</span>' : '')
      + `<span class="rail-badge hidden"></span>`;
    btn.addEventListener('click', () => {
      if (off) {
        // A5: "Turn on" enables the feature, then opens it — never
        // sends the user to Settings instead.
        enableAndOpen(item, btn, container);
      } else {
        navigate(item.action);
        markRailActive(container, item.id);
      }
    });
    container.appendChild(btn);
  }
  markRailActive(container, getActiveViewTool() || 'chat', false);
}

/** D-SB-6: wire the footer's Settings button (static HTML in index.html)
 *  to the same view:settings action the rail item used to carry. The
 *  button keeps data-nav="settings" so palette / Ctrl+, / profile-popup
 *  and test entry points keep resolving to it. Idempotent — app.js
 *  initRail() calls this once at startup. */
export function initFooterSettingsButton() {
  const btn = document.getElementById('sidebarSettingsBtn');
  if (!btn || btn.dataset.sbWired) return;
  btn.dataset.sbWired = '1';
  btn.addEventListener('click', () => navigate('view:settings'));
}

/**
 * A5: Enable a feature via the backend, refresh the rail, then open it.
 * The rail item said "Turn on" — so clicking turns it on.
 */
async function enableAndOpen(item, btn, container) {
  btn.disabled = true;
  try {
    const res = await apiPost(`/features/${encodeURIComponent(item.feature)}`, { enabled: true });
    const data = await res.json();
    showToast({ type: 'success', title: `${item.label} turned on` });
    // Re-render the rail with fresh feature state, then navigate.
    const features = data.features || {};
    // OPT-8: seed the shared cache from the toggle response.
    updateFeaturesCache(data.features);
    renderRail(container, features);
    navigate(item.action);
    markRailActive(container, item.id);
  } catch (err) {
    showToast({ type: 'error', title: `Could not turn on ${item.label}`, message: err?.message || String(err) });
    btn.disabled = false;
  }
}

/** Set a live badge on a rail item (e.g. running count). */
export function setRailBadge(itemId, text) {  const btn = document.querySelector(`.rail-item[data-nav="${itemId}"]`);
  const badge = btn?.querySelector('.rail-badge');
  if (badge) {
    badge.textContent = text || '';
    badge.classList.toggle('hidden', !text);
  }
}
