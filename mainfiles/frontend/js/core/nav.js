/**
 * Nav source of truth — the top-level destinations (Sangam-native).
 *
 * Grouped by intent, not technology. Each item: icon, label, action.
 * D-SB-12: the destinations used to render as a sidebar rail
 * (`renderRail` into `#railNav`); the rail is gone — Abhishek keeps only
 * New chat, Search and the user profile in the sidebar. The destinations
 * themselves are untouched: they open through the command palette
 * (Ctrl+P, "Open Overview" / "Open Work" / …) and the top-bar workspace
 * tabs, each as a singleton tab. NAV_ITEMS stays as the registry those
 * entry points (and `scripts/count_docs_numbers.py`) read from.
 */
import { openToolTab, showTool, switchTab } from '../features/tabs/tabs.js';

console.log('[Module] nav.js loaded');

// Chat is always available in its pinned tab. The destinations below are
// the other top-level views.
// REF-10 (D-REF-16-A / OQ-1): Overview is first — it is the front door.
export const NAV_ITEMS = [
  { id: 'home',      label: 'Overview', i18nKey: 'overview',  icon: 'fa-house',            action: 'view:home' },
  { id: 'work',      label: 'Work', i18nKey: 'work',      icon: 'fa-briefcase',        action: 'view:work' },
  { id: 'create',    label: 'Create', i18nKey: 'create',    icon: 'fa-wand-magic-sparkles', action: 'view:create' },
  { id: 'knowledge', label: 'Knowledge', i18nKey: 'knowledge', icon: 'fa-brain',            action: 'view:knowledge' },
  { id: 'library',   label: 'Library', i18nKey: 'library',   icon: 'fa-book',            action: 'view:library' },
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
