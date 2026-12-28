/**
 * Create Hub — documents, diagrams, code snippets, HTML pages (Sangam-native, Phase 4).
 *
 * Exports renderCreateHub(bodyEl). Parent wires it as a tab renderer.
 * Backend: /api/artifacts (CRUD + version history).
 */
import { apiFetch, apiGet, apiPost, apiPut, apiDelete, plainApiMessage } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, formatTime, debounce, syncRovingTabStops } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { finalizeMarkdownRender, renderMarkdown } from '../../shared/markdown.js';
import { wireSectionTabs, wireMoreGroup } from '../../shared/section_tabs.js';
import { renderCodePreview, renderDiagram, validArtifactRevisionId } from '../../shared/artifact_preview.js';
import {
  ARTIFACT_TWEAKS_MANIFEST,
  DIAGRAM_TWEAKS_MANIFEST,
  applyTweaksToElement,
  getLiveTweaks,
  mountTweaksPanel,
  setLiveTweaks,
  tweakDefaults,
} from '../../shared/tweaks.js';
import { renderDataChart } from '../chat/data_chart.js';
import { attachArtifactKV, buildArtifactSrcdoc, guardArtifactFrame, newKVNonce } from '../../shared/artifact_kv_bridge.js';
import { renderReactArtifact } from '../../shared/react_artifact.js';
import { discardDocumentDraft, getDocumentDraft, rememberDocumentDraft, saveDocumentDrafts } from './document_drafts.js';
import { exportNoteText, wireChangeReview, wireRevisionDiff } from './revision_diff.js';
import { mountSlideEditor } from './slide_editor.js';
import { registerSectionActivator } from '../tabs/tabs.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';
import {
  armInlineEditorBack, disarmInlineEditorBack, editorVisible,
  saveExtraDraft, wireAllDetailsBack, wireExtraDraft,
} from '../../shared/inline_editor_back.js';
import { mountSpreadsheet } from './spreadsheet.js';
import { evaluateWorkbook, formatValue, parseWorkbook, serializeWorkbook, sheetTemplate } from './spreadsheet_core.js';


const TYPE_META = {
  doc:     { label: 'Document',    icon: 'fa-file-lines',     placeholder: 'Untitled document' },
  diagram: { label: 'Diagram',     icon: 'fa-diagram-project', placeholder: 'Untitled diagram' },
  chart:   { label: 'Bar chart',   icon: 'fa-chart-bar',       placeholder: 'Untitled chart' },
  code:    { label: 'Code file', icon: 'fa-code',           placeholder: 'Untitled code file' },
  html:    { label: 'HTML page',   icon: 'fa-globe',           placeholder: 'Untitled page' },
  react:   { label: 'React component', icon: 'fa-brands fa-react', placeholder: 'Untitled React component' },
  design:  { label: 'Design system', icon: 'fa-palette',       placeholder: 'Untitled design system' },
  spec:    { label: 'Spec',            icon: 'fa-scroll',         placeholder: 'Untitled spec' },
  // P3-23 (#89 anatomy, SVG-only): an isometric explainer figure — the
  // artifact content is the figure's JSON model.
  sheet:   { label: 'Spreadsheet', icon: 'fa-table-cells', placeholder: 'Untitled spreadsheet' },
  slides:  { label: 'Slides', icon: 'fa-person-chalkboard', placeholder: 'Untitled slides' },
  figure:  { label: 'Figure',          icon: 'fa-cube',           placeholder: 'Untitled figure' },
  poster:  { label: 'Poster',          icon: 'fa-image',          placeholder: 'Untitled poster' },
};

const CODE_LANGUAGES = [
  'plaintext', 'javascript', 'typescript', 'python', 'html', 'css',
  'json', 'bash', 'sql', 'java', 'go', 'rust', 'cpp', 'yaml', 'markdown',
];

// Lane D: a code file must download as its own file (hello.py),
// not only as office documents. Source export is client-side from
// the current editor text, unsaved drafts included.
const SOURCE_EXTENSIONS = {
  javascript: 'js', typescript: 'ts', python: 'py', html: 'html',
  css: 'css', json: 'json', bash: 'sh', sql: 'sql', java: 'java',
  go: 'go', rust: 'rs', cpp: 'cpp', yaml: 'yaml', markdown: 'md',
  plaintext: 'txt',
};
function sourceExtension(a) {
  if (a.type === 'code') return SOURCE_EXTENSIONS[a.language] || 'txt';
  if (a.type === 'chart' || a.type === 'figure' || a.type === 'poster') return 'json';
  if (a.type === 'react') return 'jsx';
  if (a.type === 'design') return 'md';
  return 'txt';
}

// REF-13 (M-P31/C11): the editor used to show raw markdown with no guidance.
// One line per editable type that needs it, shown above the editor.
const EDITOR_HINTS = {
  sheet: 'Spreadsheet — click a cell and type. Start with = for a formula, like =SUM(B2:B5). Export as Excel or CSV when done. No AI needed.',
  slides: 'Slides — drag slides to reorder (or use the arrow buttons), drag blocks to move them (arrow keys work too), double-click text to type (or press Enter on it). Present, or export as PowerPoint or PDF. No AI needed.',
  doc: 'Document — write plainly; # makes a heading, - a list, - [ ] a checklist (Markdown). The preview updates as you type.',
  diagram: 'Flowchart lines — A[Start] for a box, A --> B for an arrow, C{Decision?} for a decision. The preview updates as you type.',
  spec: 'Spec document — the plan and task list for a piece of work, written in Markdown. The preview updates as you type.',
  // Lane D: chart source is JSON; without the shape named here the
  // blank editor was a dead end ("Chart data is unavailable.").
  chart: 'Bar chart — write the data as JSON: a title, then rows of label and value, like {"title":"Fruit","rows":[{"label":"Apple","value":5}]}. The preview updates as you type. For spreadsheet-style data, Create → Data charts CSV for you.',
  // P3-23: figure models are JSON — state variables, box parts, readouts.
  // The preview audits the model: an intersecting part or a readout that
  // disagrees with the model fails here, before it can be saved.
  html: 'HTML page — runs safely on its own (sandboxed). It can remember small values for this page only with sangam.kv (get / set / delete / list).',
  poster: 'Poster design data — easier to edit by hand in Create → Poster; this view is the raw data underneath.',
  figure: 'Figure model — the parts and measurements behind a 3D-style figure. The preview checks it first: parts that overlap, or a measurement that disagrees, stop it saving.',
};
const EDITOR_PLACEHOLDERS = {
  sheet: 'Item,Cost\nTrain,500\nHotel,2000\nTotal,=SUM(B2:B3)',
  slides: '# My talk\n- First point\n\n---\n\n# Next slide\n- Another point',
  doc: 'Write in Markdown — # Heading, - list item, - [ ] checklist…',
  diagram: 'One line per step — A[Start], A --> B, C{Decision?}…',
  spec: 'Spec Markdown — # Title, ## Principles, - FR-001: …',
  chart: '{"title": "Fruit", "rows": [{"label": "Apple", "value": 5}, {"label": "Banana", "value": 9}]}',
};

const TEMPLATES = [
  {
    name: 'Meeting notes', icon: 'fa-clipboard-list', type: 'doc',
    title: 'Meeting notes',
    content: `# Meeting notes — ${new Date().toLocaleDateString()}\n\n## Attendees\n- \n\n## Agenda\n1. \n\n## Decisions\n- \n\n## Action items\n- [ ] `,
  },
  {
    name: 'Project plan', icon: 'fa-list-check', type: 'doc',
    title: 'Project plan',
    content: `# Project plan\n\n## Goal\n\n## Milestones\n1. \n2. \n\n## Risks\n- \n\n## Timeline\n| Milestone | Owner | Due |\n|-----------|-------|-----|\n|           |       |     |`,
  },
  {
    name: 'API doc', icon: 'fa-plug', type: 'doc',
    title: 'API doc',
    content: `# API reference\n\n## \`GET /endpoint\`\n\n**Description:** \n\n**Parameters**\n| Name | Type | Required | Description |\n|------|------|----------|-------------|\n|      |      |          |             |\n\n**Response**\n\`\`\`json\n{}\n\`\`\``,
  },
  {
    name: 'Blog post', icon: 'fa-pen-nib', type: 'doc',
    title: 'Blog post draft',
    content: `# Title\n\n> One-line hook.\n\n## Intro\n\n## Body\n\n## Takeaways\n- \n- `,
  },
  {
    name: 'Diagram starter', icon: 'fa-diagram-project', type: 'diagram',
    title: 'Flow diagram',
    content: `A[Start]\nB[Process]\nC{Decision?}\nD[End]\nA --> B\nB --> C\nC -- yes --> D\nC -- no --> B`,
  },
  {
    name: 'HTML starter', icon: 'fa-globe', type: 'html',
    title: 'Landing page',
    content: `<!DOCTYPE html>\n<html>\n<head><meta charset="utf-8"><title>Page</title>\n<style>body{font-family:system-ui;max-width:640px;margin:40px auto;padding:0 16px}</style></head>\n<body>\n<h1>Hello</h1>\n<p>Start here.</p>\n</body>\n</html>`,
  },
  {
    name: 'React starter', icon: 'fa-brands fa-react', type: 'react',
    title: 'Counter',
    content: `function App() {\n  const [count, setCount] = useState(0);\n  return (\n    <div>\n      <h1>Count: {count}</h1>\n      <button onClick={() => setCount(count + 1)}>Increment</button>\n    </div>\n  );\n}`,
  },
  {
    name: 'DESIGN.md', icon: 'fa-palette', type: 'design',
    title: 'DESIGN.md',
    content: `# Design System\n\n> Single source of truth for UI tokens, components, and patterns.\n\n## Tokens\n\n### Color\n| Token | Light | Dark | Usage |\n|-------|-------|------|-------|\n| \`--bg-base\` | #F4F2ED | #121315 | Page ground |\n| \`--bg-surface\` | #FBFAF7 | #191A1D | Chrome |\n| \`--accent\` | #3A342B | #E6E4DE | Ink |\n\n### Typography\n| Token | Value | Usage |\n|-------|-------|-------|\n| \`--font-display\` | Sora | Headings |\n| \`--font-body\` | Inter | Body |\n| \`--font-mono\` | JetBrains Mono | Code |\n\n### Spacing\n- Base unit: 4px\n- Scale: 4 / 8 / 12 / 16 / 24 / 32 / 48\n\n### Radius\n- sm: 6px, md: 8px, lg: 12px, full: 999px\n\n## Components\n\n### Button\n- Primary: ink background, paper text\n- Secondary: transparent, bordered\n- Sizes: sm / md / lg\n\n### Card\n- Surface: --bg-elevated\n- Border: 1px var(--border-soft)\n- Radius: var(--radius-sm)\n\n## Patterns\n- No pure #FFF / #000\n- Color is semantic only (success/warning/danger)\n- 120ms / 200ms micro-interactions\n`,
  },
  {
    name: 'Pin-tumbler lock', icon: 'fa-cube', type: 'figure',
    title: 'Pin-tumbler lock — a cache key',
    // P3-23: the built-in example figure is served by the backend, not
    // duplicated here — the click handler fetches it once (loadFrom)
    // and caches the model JSON on the template.
    loadFrom: '/figures/examples/pin-tumbler-lock',
  },
  {
    name: 'Monthly budget', icon: 'fa-table-cells', type: 'sheet',
    title: 'Monthly budget',
    content: serializeWorkbook(sheetTemplate('budget')),
  },
  {
    name: 'Marks sheet', icon: 'fa-graduation-cap', type: 'sheet',
    title: 'Marks sheet',
    content: serializeWorkbook(sheetTemplate('marks')),
  },
  {
    name: 'Inventory', icon: 'fa-boxes-stacked', type: 'sheet',
    title: 'Inventory',
    content: serializeWorkbook(sheetTemplate('inventory')),
  },
  {
    name: 'Letter', icon: 'fa-envelope', type: 'doc',
    title: 'Letter',
    content: `Your name\nYour address\nPhone · Email\n\nDate: ${new Date().toLocaleDateString('en-IN')}\n\nTo,\nName / Office\nAddress\n\nSubject: \n\nRespected Sir/Madam,\n\nI am writing to …\n\nThank you for your time.\n\nYours faithfully,\nYour name`,
  },
  {
    name: 'Leave application', icon: 'fa-calendar-day', type: 'doc',
    title: 'Leave application',
    content: `To,\nThe Principal / Manager\nSchool / Office name\n\nDate: ${new Date().toLocaleDateString('en-IN')}\n\nSubject: Application for leave\n\nRespected Sir/Madam,\n\nI request leave from ___ to ___ because ___. I will complete the missed work after I return.\n\nKindly grant me leave for these days.\n\nYours obediently,\nYour name\nClass / Department: \nRoll / ID: `,
  },
  {
    name: 'Notice', icon: 'fa-bullhorn', type: 'doc',
    title: 'Notice',
    content: `# NOTICE\n\n**Date:** ${new Date().toLocaleDateString('en-IN')}\n\nAll students / members are informed that …\n\n| What | When | Where |\n|------|------|-------|\n|      |      |       |\n\nFor questions, contact ___.\n\n— Name, Designation`,
  },
  {
    name: 'Resume', icon: 'fa-id-card', type: 'doc',
    title: 'My resume',
    content: `# Your name\nCity · Phone · Email\n\n## About me\nTwo lines about what you do well and what work you want.\n\n## Education\n| Course | School / College | Year | Marks |\n|--------|------------------|------|-------|\n|        |                  |      |       |\n\n## Skills\n- \n- \n\n## Experience / Projects\n- **What:** \n  - What you did and the result\n\n## Languages\nHindi, English`,
  },
  {
    name: 'Lesson slides', icon: 'fa-chalkboard-user', type: 'slides',
    title: 'Lesson',
    content: `# Lesson title\n- What we will learn today\n\n---\n\n# Remember first\n- Yesterday we learnt…\n\n---\n\n# New idea\n- Point one\n- Point two\n\n---\n\n# Try it yourself\n- Question 1\n- Question 2\n\n---\n\n# Summary\n- The one line to remember`,
  },
  {
    name: 'Project report slides', icon: 'fa-diagram-project', type: 'slides',
    title: 'Project report',
    content: `# Project name\n- Your name · Class / Team\n\n---\n\n# The problem\n- What was not working\n\n---\n\n# What we made\n- Main parts\n\n---\n\n# Result\n- What changed, with numbers\n\n---\n\n# Thank you\n- Questions?`,
  },
  {
    name: 'Talk slides', icon: 'fa-person-chalkboard', type: 'slides',
    title: 'My talk',
    content: `# My talk\n- What this is about\n- Why it matters\n\n---\n\n# The main idea\n- Point one\n- Point two\n\n---\n\n# Thank you\n- Questions?`,
  },
  {
    name: 'Spec doc', icon: 'fa-scroll', type: 'doc',
    title: 'Feature spec',
    content: `# Spec: <feature name>\n\n## Problem\n\n> Who has this problem, and why is it worth solving?\n\n## Scope\n\n## In scope\n- \n\n## Out of scope\n- \n\n## Acceptance criteria\n1. [ ] \n2. [ ] \n3. [ ] \n\n## Open questions\n- `,
  },
];

let docClickWired = false;

function closeAllMenus() {
  popOverlayHistory(closeMenusForBack);
  document.querySelectorAll('.create-new-menu').forEach((menu) => {
    menu.classList.add('hidden');
    // P22-UI15: every opener, not only History — clicking elsewhere
    // used to leave Export claiming aria-expanded="true" while shut.
    menu.parentElement?.querySelector('[aria-expanded]')
      ?.setAttribute('aria-expanded', 'false');
  });
}

// RQ-A: New blank / History / Export were never Back-registered, so
// phone Back left Create (or the editor) instead of closing the menu.
// One stable closer for whichever menu is open, like RP-E's popovers:
// Back closes only the menu and returns focus to its button; every
// other close path unregisters through closeAllMenus / close().
function closeMenusForBack() {
  const open = document.querySelector('.create-new-menu:not(.hidden)');
  const btn = open?.parentElement?.querySelector('[aria-expanded]');
  closeAllMenus();
  btn?.focus({ preventScroll: true });
}

// P22-UI15: one menu keyboard pattern for Create (the History menu
// already had it; New/Export claimed role=menu without it). Arrows
// open and move, Home/End jump, Escape closes back to the button,
// and tabbing away closes instead of leaving a menu floating open.
// A menu anchored to a button that wrapped to the screen edge must
// still land fully on screen (360px probe: right:0 from a left-edge
// Export button pushed the menu off the left).
function clampMenuToScreen(menu) {
  menu.style.transform = '';
  const rect = menu.getBoundingClientRect();
  const shift = rect.left < 8 ? 8 - rect.left
    : rect.right > window.innerWidth - 8
      ? window.innerWidth - 8 - rect.right : 0;
  if (shift) menu.style.transform = `translateX(${shift}px)`;
}

function wireMenuKeyboard(btn, menu, itemSelector) {
  if (!btn || !menu) return;
  const items = () => [...menu.querySelectorAll(itemSelector)]
    .filter((el) => !el.disabled);
  const isOpen = () => !menu.classList.contains('hidden');
  const close = () => {
    popOverlayHistory(closeMenusForBack);
    menu.classList.add('hidden');
    btn.setAttribute('aria-expanded', 'false');
  };
  const open = (edge) => {
    closeAllMenus();
    menu.classList.remove('hidden');
    pushOverlayHistory(closeMenusForBack);
    btn.setAttribute('aria-expanded', 'true');
    clampMenuToScreen(menu);
    items().at(edge === 'ArrowUp' ? -1 : 0)?.focus();
  };
  btn.parentElement.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isOpen()) {
      event.preventDefault();
      event.stopPropagation();
      close();
      btn.focus();
    } else if (event.target === btn
        && ['ArrowDown', 'ArrowUp'].includes(event.key)) {
      event.preventDefault();
      if (isOpen()) items().at(event.key === 'ArrowUp' ? -1 : 0)?.focus();
      else open(event.key);
    } else if (menu.contains(event.target)
        && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
      const list = items();
      const index = list.indexOf(event.target);
      if (index < 0) return;
      event.preventDefault();
      const step = event.key === 'ArrowUp' ? -1 : 1;
      const next = event.key === 'Home' ? 0
        : event.key === 'End' ? list.length - 1
          : (index + step + list.length) % list.length;
      list[next].focus();
    }
  });
  btn.parentElement.addEventListener('focusout', (event) => {
    if (isOpen() && !btn.parentElement.contains(event.relatedTarget)) close();
  });
}

function wireDocClickOnce() {
  if (docClickWired) return;
  docClickWired = true;
  document.addEventListener('click', closeAllMenus);
  window.addEventListener('beforeunload', (event) => {
    const unsaved = [...document.querySelectorAll('[data-document-dirty="true"]')];
    if (!unsaved.length || (unsaved.every((root) => root.dataset.documentRecoverable === 'true') && saveDocumentDrafts())) return;
    event.preventDefault();
    event.returnValue = '';
  });
  window.addEventListener('pagehide', saveDocumentDrafts);
}

async function renderSavedRevision(root, artifactId, revisionId) {
  const query = new URLSearchParams({ revision_id: revisionId });
  const artifact = await (await apiFetch(`/artifacts/${encodeURIComponent(artifactId)}?${query}`)).json();
  if (!root.isConnected) return;
  if (artifact.revision_id !== revisionId || artifact.id !== artifactId) {
    throw new Error('The saved revision did not match this request.');
  }
  const supported = Object.hasOwn(TYPE_META, artifact.type);
  const type = supported ? TYPE_META[artifact.type] : TYPE_META.doc;
  const sourceOnly = !supported || artifact.type === 'html' || artifact.type === 'slides';
  root.innerHTML = `
    <section class="create-editor create-saved-revision">
      <header class="create-ed-bar">
        <h2></h2>
        <span class="settings-hint">Version ${escapeHtml(String(artifact.version))} · Read-only</span>
        <button type="button" class="btn-secondary btn-sm" data-open-current>Open document editor</button>
      </header>
      <details class="revision-diff">
        <summary>Compare revisions</summary>
        <form class="revision-diff-controls" hidden>
          <label>Compare with <select class="provider-key-input" required></select></label>
          <button class="btn-secondary btn-sm" type="submit">Show changes</button>
        </form>
        <p role="status" class="settings-hint"></p>
        <button class="btn-secondary btn-sm" type="button" data-retry-versions hidden>Retry version list</button>
        <pre class="artifact-source" role="region" aria-label="Source changes" tabindex="0" hidden></pre>
      </details>
      <div class="${sourceOnly ? '' : 'create-ed-split'}">
        <textarea class="create-ed-input" readonly aria-label="${type.label} revision source" spellcheck="false"></textarea>
        ${sourceOnly ? '' : `<div class="create-ed-preview-col"><div class="create-ed-preview" role="region" aria-label="${type.label} revision preview"></div><div data-tweaks-slot></div></div>`}
      </div>
    </section>`;
  root.querySelector('h2').textContent = artifact.title || type.placeholder;
  root.querySelector('textarea').value = artifact.content || '';
  if (artifact.type === 'sheet') {
    // P10-SHEET: a saved revision reads as a grid, not raw workbook JSON.
    root.querySelector('textarea').hidden = true;
    mountSpreadsheet(root.querySelector('.create-ed-preview'),
      { content: artifact.content || '', readOnly: true });
  } else {
    if (artifact.type === 'slides') {
      const holder = document.createElement('div');
      root.querySelector('textarea').after(holder);
      mountSlideEditor(holder, { content: artifact.content || '', readOnly: true });
    }
    if (!sourceOnly) updatePreview(artifact.type, artifact.content || '', root.querySelector('.create-ed-preview'), artifact.language);
  }
  wireRevisionDiff(root.querySelector('.revision-diff'), artifact);
  wireAllDetailsBack(root); // RX-B: Back closes Compare revisions
  const open = root.querySelector('[data-open-current]');
  open.addEventListener('click', async () => {
    const { openArtifactWorkspace } = await import('../tabs/tabs.js');
    if (!open.getClientRects().length) return;
    const id = openArtifactWorkspace(artifactId);
    if (id) {
      document.getElementById(`tabbody-${id}`)?.dispatchEvent(new Event('sangam:open-document-editor'));
      document.getElementById(`tab-${id}`)?.focus();
    }
  });
}

// P3-55: render-gate verdict text — "not-converged" is a first-class
// verdict and is never rendered as a pass; the done state follows the
// gate (passed = done, anything else = not done).
function renderCheckVerdictText(check) {
  const rounds = check.rounds ?? 0;
  const roundWord = rounds === 1 ? 'round' : 'rounds';
  const failing = (check.failing_rules || []).join(', ');
  if (check.verdict === 'passed') return `Render check passed — this page is done (${rounds} ${roundWord}).`;
  if (check.verdict === 'not-converged') {
    return `Render check not converged after ${rounds} ${roundWord} — this page is not done.`
      + (failing ? ` Failing: ${failing}.` : '')
      + (check.reason ? ` ${check.reason}` : '');
  }
  return `Render check ${check.verdict || 'failed'} — this page is not done.`
    + (failing ? ` Failing: ${failing}.` : '');
}

function showRenderCheck(resultEl, reportEl, data) {
  if (!resultEl || !data) return;
  const counts = data.report?.counts || data.render_check?.counts || data.counts || {};
  const countText = counts.PASS !== undefined
    ? ` (${counts.PASS} PASS, ${counts.WARN} WARN, ${counts.FAIL} FAIL)` : '';
  resultEl.textContent = renderCheckVerdictText(data) + countText;
  if (!reportEl) return;
  const table = data.report?.table;
  if (!table) { reportEl.innerHTML = ''; return; }
  const widths = [...new Set(table.map((row) => row.width))].sort((x, y) => y - x);
  const rules = [...new Set(table.map((row) => row.rule))];
  reportEl.innerHTML = `<table class="render-check-table"><thead><tr><th scope="col">Rule</th>${widths.map((w) => `<th scope="col">${w}px wide</th>`).join('')}</tr></thead><tbody>${
    rules.map((rule) => `<tr><th scope="row">${escapeHtml(rule)}</th>${widths.map((w) => {
      const row = table.find((r) => r.rule === rule && r.width === w);
      const status = row?.status || 'PASS';
      const title = (row?.findings || []).join('; ');
      return `<td data-status="${status}" title="${escapeHtml(title)}">${status}</td>`;
    }).join('')}</tr>`).join('')
  }</tbody></table>`;
}

export async function renderDocumentsView(bodyEl, { artifactId = null, revisionId = null } = {}) {
  if (artifactId && revisionId) return renderSavedRevision(bodyEl, artifactId, revisionId);
  const root = bodyEl;
  const workspace = root.closest('.tool-tab-body')?.id;
  let editing = null;   // {id, title, type, language, content, version, dirty}
  let viewVersion = null; // when viewing an old version: {version, content}
  let revision = 0;
  const pendingSaves = new Map(); // artifact id -> in-flight save response
  let navigationRequest = 0;
  let historyRequest = 0;
  // P37-UI30: one create/delete/export at a time, visibly.
  let creatingArtifact = false;
  let templateBusy = false; // RAU-D: one template preview at a time
  let deletingArtifact = false;
  let exportingArtifact = false;
  let importingSheet = false;
  let pendingSheetImport = null; // RAS-D: {fileKey, key} retry intent
  // RAG-D: page size/margins reset to A4/Normal on every
  // reopen/reload beside the kept document draft. Keep the
  // print picks on this device, account-scoped like drafts;
  // the editor re-renders its selects, so render the kept
  // pick back as the selected option each time.
  const pagePicks = { size: 'A4', margin: '18mm' };
  wireExtraDraft(root, 'document-page', (saved) => {
    if (saved && ['A4', 'Letter'].includes(saved.size)) {
      pagePicks.size = saved.size;
    }
    if (saved && ['18mm', '10mm', '25mm'].includes(saved.margin)) {
      pagePicks.margin = saved.margin;
    }
    const sizeEl = root.querySelector('[data-page-size]');
    if (sizeEl) sizeEl.value = pagePicks.size;
    const marginEl = root.querySelector('[data-page-margin]');
    if (marginEl) marginEl.value = pagePicks.margin;
  });
  root.addEventListener('change', (event) => {
    if (event.target.matches?.('[data-page-size]')) {
      pagePicks.size = event.target.value;
    } else if (event.target.matches?.('[data-page-margin]')) {
      pagePicks.margin = event.target.value;
    } else return;
    saveExtraDraft('document-page', { ...pagePicks });
  });
  const captureDraft = () => {
    root.dataset.documentRecoverable = String(rememberDocumentDraft(workspace, editing));
  };
  root.addEventListener('sangam:capture-document-draft', captureDraft);
  root.addEventListener('sangam:open-document-editor', () => {
    if (!viewVersion) return;
    viewVersion = null;
    renderEditor();
  });

  function syncDirty() {
    captureDraft();
    const dirty = String(Boolean(editing?.dirty));
    if (root.dataset.documentDirty !== dirty) {
      root.dataset.documentDirty = dirty;
      root.dispatchEvent(new Event('sangam:document-dirty-changed', { bubbles: true }));
    }
    root.dataset.documentRevision = String(revision);
    const editingId = editing?.id;
    if (root.dataset.editingArtifact !== editingId) {
      if (editingId) root.dataset.editingArtifact = editingId;
      else delete root.dataset.editingArtifact;
      root.dispatchEvent(new Event('sangam:document-selection-changed', { bubbles: true }));
    }
  }

  async function mount() {
    syncDirty();
    bodyEl.innerHTML = `
      <div class="create-hub">
        <div class="hub-header create-hub-header">
          <h3 class="hub-section-title create-hub-title">Start from a template</h3>
          <div class="create-new-wrap">
            <button type="button" class="btn-primary btn-sm" id="createNewBtn" aria-haspopup="menu" aria-expanded="false" aria-controls="createNewMenu"><i class="fa-solid fa-plus" aria-hidden="true"></i> New blank <i class="fa-solid fa-chevron-down" aria-hidden="true"></i></button>
            <div class="create-new-menu hidden" id="createNewMenu" role="menu" aria-label="New blank">
              <div class="settings-hint create-new-menu-head">Blank — start empty. Templates below are pre-filled starters.</div>
              ${Object.entries(TYPE_META).filter(([k]) => k !== 'poster').map(([k, m]) => `
                <button type="button" role="menuitem" data-newtype="${k}"><i class="fa-solid ${m.icon}" aria-hidden="true"></i> ${m.label}</button>`).join('')}
            </div>
          </div>
        </div>
        <div id="createEditorWrap"></div>
        <div id="createListWrap">
          <div class="hub-grid" id="createTemplates"></div>
          <h3 class="hub-section-title">Saved documents</h3>
          <div class="create-saved-row">
            <p class="settings-hint">Documents and other saved outputs live in Work › Saved outputs.</p>
            <button type="button" class="btn-secondary" id="createSeeArtifacts">See saved outputs</button>
          </div>
        </div>
      </div>`;

    wireNewMenu();
    renderTemplates();
    root.querySelector('#createSeeArtifacts').addEventListener('click', () => {
      import('../tabs/tabs.js').then((m) => m.showToolSection('work', 'artifacts'));
    });
    if (artifactId && navigationRequest === 0 && root.isConnected) await openEditor(artifactId);
  }

  function wireNewMenu() {
    wireDocClickOnce();
    const btn = root.querySelector('#createNewBtn');
    const menu = root.querySelector('#createNewMenu');
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const wasHidden = menu.classList.contains('hidden');
      closeAllMenus();
      if (wasHidden) {
        menu.classList.remove('hidden');
        btn.setAttribute('aria-expanded', 'true');
        pushOverlayHistory(closeMenusForBack);
        clampMenuToScreen(menu);
      }
    });
    wireMenuKeyboard(btn, menu, '[data-newtype]');
    menu.querySelectorAll('[data-newtype]').forEach((b) => {
      b.addEventListener('click', async (e) => {
        e.stopPropagation();
        closeAllMenus();
        await createArtifact(b.dataset.newtype, '', '');
      });
    });
  }

  // P11-UI4: plain, everyday templates first; developer starters
  // (API doc, React, DESIGN.md, the figure example) last — a beginner
  // should meet Letter/Resume/Monthly budget before Pin-tumbler lock.
  const TEMPLATE_ORDER = [
    'Letter', 'Leave application', 'Resume', 'Notice',
    'Monthly budget', 'Marks sheet', 'Inventory',
    'Lesson slides', 'Project report slides', 'Talk slides',
    'Meeting notes', 'Project plan', 'Blog post',
    'Diagram starter', 'Spec doc', 'API doc', 'HTML starter',
    'React starter', 'DESIGN.md', 'Pin-tumbler lock',
  ];
  function renderTemplates() {
    const wrap = root.querySelector('#createTemplates');
    const ordered = TEMPLATES
      .map((t, i) => ({ t, i }))
      .sort((a, b) => TEMPLATE_ORDER.indexOf(a.t.name) - TEMPLATE_ORDER.indexOf(b.t.name));
    wrap.innerHTML = ordered.map(({ t, i }) => {
      const label = escapeHtml(TYPE_META[t.type].label);
      return `
      <button type="button" class="hub-card create-tpl" data-tpl="${i}">
        <div class="hub-card-head"><i class="fa-solid ${t.icon}" aria-hidden="true"></i><strong>${escapeHtml(t.name)}</strong></div>
        <span class="settings-hint">${label}</span>
      </button>`;
    }).join('');
    wrap.querySelectorAll('[data-tpl]').forEach((b) => {
      b.addEventListener('click', async () => {
        if (creatingArtifact || templateBusy) return;
        // RAU-D: guard before the preview confirm — a
        // double-click opened two previews and could create
        // the template twice.
        templateBusy = true;
        try {
        // REF-13 (M-P30/C10): every template creates its thing, including
        // Diagram starter — it used to navigate to the Diagrams tab instead,
        // and its card described itself by pointing at that tab.
        // FIN-5 (M-P31): the click previews first (below) and only creates
        // on confirm; the "+ New blank" path has no content to preview and
        // is unchanged.
        const t = TEMPLATES[Number(b.dataset.tpl)];
        // P3-23: templates with loadFrom fetch their content once from
        // the backend (the figure example lives there, not in this file).
        if (t.loadFrom && !t.content) {
          b.disabled = true;
          try {
            const data = await (await apiGet(t.loadFrom)).json();
            t.content = JSON.stringify(data.model, null, 2);
            t.title = data.model.title || t.title;
          } catch (err) {
            showToast({ type: 'error', title: 'Could not load that template',
              message: `${err?.message || String(err)} Nothing was created — try again.` });
            return;
          } finally { b.disabled = false; }
        }
        if (!await previewTemplate(t)) return;
        await createArtifact(t.type, t.title, t.content);
        } finally { templateBusy = false; }
      });
    });
    // FIX27-C: 20 template cards were 20 Tab stops; a repeated card
    // wall is one stop with arrow/Home/End movement (DESIGN.md).
    syncRovingTabStops(wrap, '[data-tpl]');
  }

  // FIN-5 (M-P31): a template click previews before it creates — type,
  // title and the start of the template's content — through the one
  // confirmation pattern (D-REF-20). Long lines are clipped so the preview
  // cannot overflow the 380px dialog.
  const TEMPLATE_PREVIEW_LINES = 6;
  const TEMPLATE_PREVIEW_LINE_CHARS = 60;
  function templatePreview(content) {
    // P11-UI4: structured starters (spreadsheet/figure JSON) preview
    // in plain words — the dialog used to show raw
    // {"sangam_sheet":1,...} to a beginner.
    const trimmed = (content || '').trim();
    if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
      try {
        const data = JSON.parse(trimmed);
        const sheet = data?.sheets?.[0];
        if (sheet) {
          const byRow = new Map();
          for (const [ref, cell] of Object.entries(sheet.cells || {})) {
            const m = /^([A-Z]+)(\d+)$/.exec(ref);
            const value = String(cell?.v ?? '').trim();
            if (!m || !value || value.startsWith('=')) continue;
            const row = Number(m[2]);
            if (!byRow.has(row)) byRow.set(row, []);
            byRow.get(row).push(value);
          }
          const rows = [...byRow.entries()].sort((a, b) => a[0] - b[0])
            .map(([, values]) => values.join(' · ')).slice(0, 4);
          return [`Sheet: ${sheet.name || 'Sheet'}`, ...rows].join('\n');
        }
        if (data?.title) return String(data.title);
        return 'Ready-made starter content, filled in for you.';
      } catch { return 'Ready-made starter content, filled in for you.'; }
    }
    const lines = (content || '').split('\n');
    const shown = lines.slice(0, TEMPLATE_PREVIEW_LINES).map((line) => (line.length > TEMPLATE_PREVIEW_LINE_CHARS
      ? `${line.slice(0, TEMPLATE_PREVIEW_LINE_CHARS)}…` : line));
    if (lines.length > TEMPLATE_PREVIEW_LINES) shown.push('…');
    return shown.join('\n');
  }

  async function previewTemplate(template) {
    const label = TYPE_META[template.type].label;
    return showConfirmDialog({
      title: `Create from template "${template.name}"?`,
      message: `Type: ${label}\nTitle: ${template.title || label}\n\nPreview:\n${templatePreview(template.content)}`,
      confirmLabel: `Create ${label}`,
      danger: false,
    });
  }

  // REF-9 (D-REF-17): the "My documents" grid was the artifacts list
  // mirrored a third time (Work › Artifacts is canonical; the Runs
  // section was the second). It is gone — the link above is the way
  // back to the list, and "Open in Documents" there is the way in.
  async function createArtifact(type, title, content) {
    if (creatingArtifact) return;
    creatingArtifact = true;
    try {
    if (editing?.dirty) {
      const beforeRevision = revision;
      const approvedDiscard = await showConfirmDialog({
        title: 'Discard unsaved changes?',
        message: 'Your unsaved changes will be permanently removed.',
        confirmLabel: 'Discard changes',
      });
      if (!approvedDiscard) return;
      if (revision !== beforeRevision) {
        showToast({ type: 'info', title: 'Your document changed while you were deciding, so nothing was discarded.' });
        return;
      }
    }
    const request = ++navigationRequest;
    const startedRevision = revision;
    try {
      const data = await (await apiPost('/artifacts', {
        title: title || TYPE_META[type].placeholder,
        type, content, language: type === 'code' ? 'plaintext' : null,
      })).json();
      // REF-13 (M-P31/D-REF-7): the toast names the thing by its type, so a
      // document template says "Document created" — the same name the
      // Documents view and its heading use.
      // RAZ-D: typing more while it created left the new
      // document unopened under a plain "created" — name
      // the earlier words kept here and where it lives.
      const keptHere = startedRevision !== revision;
      showToast({ type: 'success', title: `${TYPE_META[type].label} created`,
        ...(keptHere ? { message: 'It was made from the earlier words — your newer words here are kept, so the new document was not opened. Find it in Saved outputs.' } : {}) });
      if (request === navigationRequest && startedRevision === revision && root.isConnected) {
        await openEditor(data.id, request, { focusTitle: true });
      }
    } catch (err) {
      showToast({ type: 'error', title: 'Create failed', message: `${err?.message || String(err)} Nothing was created.` });
    }
    } finally { creatingArtifact = false; }
  }

  // ---------------------------------------------------------------- editor ---

  async function openEditor(id, request = ++navigationRequest, { restoreDraft = true, focusTitle = false } = {}) {
    const startedRevision = revision;
    try {
      // A reopened artifact must be read after its submitted save settles.
      // Save errors are reported by the submitting editor; reopening still
      // reads the last successfully persisted version.
      await pendingSaves.get(id)?.catch(() => {});
      if (request !== navigationRequest || startedRevision !== revision || !root.isConnected) return;
      const a = await (await apiFetch(`/artifacts/${id}`)).json();
      if (request !== navigationRequest || startedRevision !== revision || !root.isConnected) return;
      if (editing && editing.id !== id) discardDocumentDraft(workspace, editing.id);
      editing = { id: a.id, title: a.title, type: a.type, language: a.language || 'plaintext',
                  content: a.content || '', version: a.version, revisionId: a.revision_id, dirty: false,
                  reproduce: a.reproduce || null, render_check: a.render_check || null };
      const draft = restoreDraft ? getDocumentDraft(workspace, a.id) : null;
      if (draft) {
        const { title, content, language, version, revisionId } = draft;
        const conflict = version !== a.version || Boolean(revisionId && revisionId !== a.revision_id);
        editing = { ...editing, title, content, language, version, revisionId, dirty: true, conflict };
      }
      viewVersion = null;
      renderEditor();
      // FIX33-C: creating/importing a document opened the editor but
      // left keyboard focus on the Create tab, far from the work.
      // Land on the title (the first field); deep-link opens keep
      // focus where the page put it.
      if (focusTitle) root.querySelector('#ceTitle')?.focus();
    } catch (err) {
      if (request !== navigationRequest || !root.isConnected) return;
      showToast({ type: 'error', title: 'Could not open document', message: err?.message || String(err) });
    }
  }

  function renderEditor() {
    closeAllMenus(); // RQ-A: a re-render must not strand a Back entry
    historyRequest += 1;
    syncDirty();
    const wrap = root.querySelector('#createEditorWrap');
    const listWrap = root.querySelector('#createListWrap');
    const a = editing;
    // FIX13-UIDOCS: while editing, the home chrome (New blank, the
    // job line) steps aside — one primary action (Save) per screen.
    const homeHeader = root.querySelector('.create-hub-header');
    const jobLine = root.closest('.create-page')
      ?.querySelector('#createSubviewJob');
    if (!a) {
      disarmInlineEditorBack(root);
      wrap.innerHTML = ''; listWrap.classList.remove('hidden');
      homeHeader?.classList.remove('hidden');
      jobLine?.classList.remove('hidden');
      return;
    }
    listWrap.classList.add('hidden');
    homeHeader?.classList.add('hidden');
    jobLine?.classList.add('hidden');
    const m = TYPE_META[a.type] || TYPE_META.doc;

    wrap.innerHTML = `
      <div class="create-editor">
        <div class="create-ed-bar">
          <button class="icon-btn" id="ceBack" title="Back to list" aria-label="Back to list"><i class="fa-solid fa-arrow-left" aria-hidden="true"></i></button>
          <input class="provider-key-input create-ed-title" id="ceTitle" value="${escapeHtml(a.title || '')}" placeholder="${m.placeholder}" aria-label="Title">
          <span class="settings-hint create-ed-version">Version ${a.version}</span>
          <button type="button" class="btn-secondary btn-sm hub-danger create-ed-delete" id="ceDelete" aria-label="Delete ${escapeHtml(a.title || 'document')}"><i class="fa-solid fa-trash" aria-hidden="true"></i> Delete</button>
          <span class="create-ed-sep" aria-hidden="true"></span>
          <div class="create-ver-wrap">
            <button type="button" class="btn-secondary btn-sm" id="ceVersions" aria-expanded="false" aria-controls="ceVersionsMenu"><i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> History</button>
            <div class="create-new-menu hidden" id="ceVersionsMenu" role="group" aria-label="Saved versions"></div>
          </div>
          ${a.reproduce ? '<button type="button" class="btn-secondary btn-sm" id="ceReproduce"><i class="fa-solid fa-rotate" aria-hidden="true"></i> Reproduce</button>' : ''}
          ${a.type === 'html' ? '<button type="button" class="btn-secondary btn-sm" id="ceRenderCheck"><i class="fa-solid fa-eye" aria-hidden="true"></i> Render check</button>' : ''}
          <div class="create-ver-wrap">
            <button type="button" class="btn-secondary btn-sm" id="ceExport" aria-label="Export this document" aria-expanded="false" aria-haspopup="menu" aria-controls="ceExportMenu"><i class="fa-solid fa-file-export" aria-hidden="true"></i> Export</button>
            <div class="create-new-menu hidden" id="ceExportMenu" role="menu" aria-label="Export as">
              ${['code', 'chart', 'diagram', 'react', 'figure', 'poster', 'design'].includes(a.type) ? `<button type="button" role="menuitem" data-export-source>Source file (.${sourceExtension(a)})</button>` : ''}
              ${a.type === 'poster' ? '<p class="settings-hint">PNG, JPG or SVG: open it in Create → Poster and use Download there.</p>' : [['pdf','PDF'],['docx','Word (.docx)'],['xlsx','Excel (.xlsx)'],['pptx','PowerPoint (.pptx)'],['odt','OpenDocument text (.odt)'],['ods','OpenDocument sheet (.ods)'],['odp','OpenDocument slides (.odp)'],['html','Web page (.html)'],['md','Markdown (.md)'],['txt','Text (.txt)'],['csv','CSV (.csv)'],...(a.type === 'slides' ? [['handout','Handout (PDF, 2 slides a page)']] : [])].map(([f,l]) => `<button type="button" role="menuitem" data-export="${f}">${l}</button>`).join('')}
            </div>
          </div>
          <button type="button" class="btn-primary btn-sm" id="ceSave" disabled title="Save — available after you make a change" aria-label="Save this document"><i class="fa-solid fa-floppy-disk" aria-hidden="true"></i> Save</button>
        </div>
        ${a.reproduce ? `<details class="create-ed-reproduce">
          <summary>Reproduce manifest — the recorded recipe for this artifact</summary>
          <dl>
            <div><dt>Prompt</dt><dd>${escapeHtml(a.reproduce.prompt || 'unknown')}</dd></div>
            <div><dt>Model</dt><dd>${escapeHtml(a.reproduce.model || 'unknown')}</dd></div>
            <div><dt>Seed</dt><dd>${a.reproduce.seed ?? 'unknown'}</dd></div>
            <div><dt>Parameters</dt><dd>${escapeHtml(Object.entries(a.reproduce.params || {}).map(([k, v]) => `${k}: ${v}`).join(', ') || 'unknown')}</dd></div>
            <div><dt>Source version</dt><dd>${escapeHtml(a.reproduce.source_version || 'unknown')}</dd></div>
          </dl>
          <p class="settings-hint" id="ceReproduceResult" role="status"></p>
        </details>` : ''}
        ${a.type === 'html' ? `<section class="create-ed-render-check" aria-label="Render check">
          <p class="settings-hint" id="ceRenderCheckResult" role="status"></p>
          <div id="ceRenderCheckReport"></div>
        </section>` : ''}
        ${a.type === 'code' ? `
        <div class="create-ed-tools">
          <label class="settings-hint">Language
            <select id="ceLang" class="provider-key-input">
              ${CODE_LANGUAGES.map((l) => `<option value="${l}"${a.language === l ? ' selected' : ''}>${l}</option>`).join('')}
            </select>
          </label>
        </div>` : ''}
        ${a.conflict ? `<div class="create-ver-banner">
          <span role="alert">A saved version changed while you were editing. Your draft is still here.</span>
          <button type="button" class="btn-secondary btn-sm" id="ceLoadLatest">Load latest version</button></div>` : ''}
        ${viewVersion ? `<div class="create-ver-banner"><i class="fa-solid fa-eye" aria-hidden="true"></i> Viewing version ${viewVersion.version} (read-only)
          ${validArtifactRevisionId(viewVersion.revisionId) ? '<button type="button" class="btn-secondary btn-sm" id="ceOpenRevision">Open revision in tab</button>' : ''}
          <button type="button" class="btn-secondary btn-sm" id="ceRestore"${pendingSaves.has(a.id) ? ' disabled' : ''}>Restore source as draft</button>
          <button class="btn-secondary btn-sm" id="ceBackToCurrent">Back to current</button></div>` : ''}
        ${a.restoreUndo && !viewVersion ? `<div class="create-ver-banner" data-restore-draft>
          <span>${escapeHtml(a.restoreUndo.label || `Version ${a.restoreUndo.version} is in the draft. Save to restore it as a new version.`)}</span>
          <button type="button" class="btn-secondary btn-sm" id="ceUndoRestore"${pendingSaves.has(a.id) ? ' disabled' : ''}>${a.restoreUndo.label ? 'Undo' : 'Undo restore'}</button></div>` : ''}
        ${EDITOR_HINTS[a.type] ? `<p class="settings-hint create-ed-hint">${EDITOR_HINTS[a.type]}</p>` : ''}
        ${['doc', 'spec'].includes(a.type) ? `
        <div class="create-ed-tools" role="toolbar" aria-label="Document tools">
          <span class="create-tool-group" role="group" aria-label="Insert">
            <button type="button" class="btn-secondary btn-sm" data-doc-insert="heading">Heading</button>
            <button type="button" class="btn-secondary btn-sm" data-doc-insert="bold">Bold</button>
            <button type="button" class="btn-secondary btn-sm" data-doc-insert="list">List</button>
            <button type="button" class="btn-secondary btn-sm" data-doc-insert="table">Insert table</button>
            <button type="button" class="btn-secondary btn-sm" data-doc-outline aria-expanded="false" aria-controls="ceDocOutline">Contents</button>
          </span>
          <span class="create-ed-sep" aria-hidden="true"></span>
          <span class="create-tool-group" role="group" aria-label="Page">
            <label class="settings-hint">Page
              <select class="provider-key-input" data-page-size aria-label="Page size">
                <option value="A4"${pagePicks.size === 'A4' ? ' selected' : ''}>A4</option><option value="Letter"${pagePicks.size === 'Letter' ? ' selected' : ''}>Letter</option>
              </select></label>
            <label class="settings-hint">Margins
              <select class="provider-key-input" data-page-margin aria-label="Page margins">
                <option value="18mm"${pagePicks.margin === '18mm' ? ' selected' : ''}>Normal</option><option value="10mm"${pagePicks.margin === '10mm' ? ' selected' : ''}>Narrow</option><option value="25mm"${pagePicks.margin === '25mm' ? ' selected' : ''}>Wide</option>
              </select></label>
            <button type="button" class="btn-secondary btn-sm" data-doc-print>Print</button>
          </span>
          <span class="create-tool-group create-tool-group-end" role="group" aria-label="Review">
            <button type="button" class="btn-secondary btn-sm" data-doc-review aria-expanded="false" aria-controls="ceChangeReview">Review changes</button>
            <span class="settings-hint create-word-count" data-doc-word-count role="status"></span>
          </span>
        </div>` : ''}
        ${['doc', 'spec'].includes(a.type)
          ? '<nav class="create-doc-outline" id="ceDocOutline" data-doc-outline-nav hidden aria-label="Document contents"></nav>' : ''}
        ${['doc', 'spec'].includes(a.type)
          ? '<section class="change-review" id="ceChangeReview" data-change-review hidden aria-label="Review changes"></section>' : ''}
        ${a.type === 'sheet' ? `
        <div id="ceSheetGrid" class="create-sheet-grid-host"></div>
        <textarea id="ceContent" hidden spellcheck="false"
          aria-label="Spreadsheet source">${escapeHtml(viewVersion ? viewVersion.content : a.content)}</textarea>
        <div id="cePreview" hidden></div>` : a.type === 'slides' ? '<div id="ceSlideEditor"></div>' : `
        <div class="create-ed-split">
          <textarea id="ceContent" class="create-ed-input" spellcheck="false"
            aria-label="${m.label} source"
            placeholder="${EDITOR_PLACEHOLDERS[a.type] || 'Write here…'}">${escapeHtml(viewVersion ? viewVersion.content : a.content)}</textarea>
          <div class="create-ed-preview-col">
            <div id="cePreview" class="create-ed-preview" role="region" aria-label="${m.label} preview"></div>
            <div data-tweaks-slot></div>
          </div>
        </div>`}
        ${a.type === 'slides' ? `<textarea id="ceContent" hidden aria-hidden="true">${escapeHtml(viewVersion ? viewVersion.content : a.content)}</textarea>` : ''}
      </div>`;

    const textarea = wrap.querySelector('#ceContent');
    const preview = wrap.querySelector('#cePreview');
    const saveBtn = wrap.querySelector('#ceSave');
    saveBtn.disabled = pendingSaves.has(a.id) || !a.dirty || Boolean(viewVersion) || Boolean(a.conflict);
    // P9-EXIST: Export makes a real file locally (no AI needed), from
    // the current editor text — unsaved drafts export too.
    const exportBtn = wrap.querySelector('#ceExport');
    const exportMenu = wrap.querySelector('#ceExportMenu');
    exportBtn?.addEventListener('click', (e) => {
      e.stopPropagation();
      // Lane D: the source label follows the language picked since
      // the editor rendered (plaintext -> python means .txt -> .py).
      const sourceBtn = exportMenu.querySelector('[data-export-source]');
      if (sourceBtn) sourceBtn.textContent = `Source file (.${sourceExtension(
        { ...a, language: wrap.querySelector('#ceLang')?.value || a.language })})`;
      const wasHidden = exportMenu.classList.contains('hidden');
      closeAllMenus();
      if (wasHidden) { exportMenu.classList.remove('hidden'); exportBtn.setAttribute('aria-expanded', 'true'); pushOverlayHistory(closeMenusForBack); clampMenuToScreen(exportMenu); }
    });
    wireMenuKeyboard(exportBtn, exportMenu, '[data-export], [data-export-source]');
    exportMenu?.querySelector('[data-export-source]')?.addEventListener('click', async (e) => {
      e.stopPropagation();
      // RAL-D: the source export bypassed the one-export guard
      // the format exports beside it share, so it could run
      // twice or alongside a format export.
      if (exportingArtifact) return;
      exportingArtifact = true;
      closeAllMenus();
      const ext = sourceExtension(
        { ...a, language: wrap.querySelector('#ceLang')?.value || a.language });
      const rawTitle = (wrap.querySelector('#ceTitle').value || a.title || 'source').trim();
      const base = rawTitle.replace(new RegExp(`\\.${ext}$`, 'i'), '')
        .replace(/[^\p{L}\p{N}_-]+/gu, '-').replace(/^-+|-+$/g, '') || 'source';
      const name = `${base}.${ext}`;
      const exportedContent = textarea.value;
      const exportedTitle = wrap.querySelector('#ceTitle').value;
      const exportedLanguage = wrap.querySelector('#ceLang')?.value || a.language;
      // RAT-D: an empty source downloaded as an "Exported"
      // success; format exports refuse empty plainly.
      if (!exportedContent.trim()) {
        exportingArtifact = false;
        showToast({ type: 'info', title: 'There is nothing to export yet',
          message: 'Write something first — nothing was downloaded.' });
        exportBtn.focus();
        return;
      }
      try {
        const { downloadText } = await import('../../shared/downloads.js');
        downloadText(exportedContent, name);
        // RAN-D: a title/language pick changed while exporting
        // was never named, unlike the words beside it.
        const staleParts = [
          textarea.value !== exportedContent
            ? 'It holds the earlier words — you typed more while it exported.' : '',
          wrap.querySelector('#ceTitle').value !== exportedTitle
            ? 'It holds the earlier title — export again for the title now on screen.' : '',
          (wrap.querySelector('#ceLang')?.value || a.language) !== exportedLanguage
            ? 'It holds the earlier language pick — export again for the language now picked.' : '',
        ].filter(Boolean);
        showToast({ type: 'success', title: `Exported ${name}`,
          message: staleParts.join(' ') || undefined });
      } catch {
        showToast({ type: 'error', title: 'Export failed',
          message: 'Nothing was downloaded.' });
      } finally {
        exportingArtifact = false;
      }
      exportBtn.focus();
    });
    exportMenu?.querySelectorAll('[data-export]').forEach((b) => {
      b.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (exportingArtifact) return;
        exportingArtifact = true;
        closeAllMenus();
        const formatButtons = [...exportMenu.querySelectorAll('[data-export]')];
        formatButtons.forEach((item) => { item.disabled = true; });
        exportBtn.disabled = true;
        // P51B106-F: a slow export only greyed the button and said
        // nothing. Name the wait on the button itself.
        const exportBtnHtml = exportBtn.innerHTML;
        exportBtn.setAttribute('aria-busy', 'true');
        exportBtn.textContent = 'Exporting…';
        const exportedContent = textarea.value;
        const exportedTitle = wrap.querySelector('#ceTitle').value;
        const exportedVersion = viewVersion?.version;
        try {
          const res = await apiFetch(`/artifacts/${a.id}/export`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ format: b.dataset.export,
              content: exportedContent,
              title: wrap.querySelector('#ceTitle').value || a.title }),
          });
          if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(plainApiMessage(res.status, err.detail));
          }
          const blob = await res.blob();
          // RAF-D: an empty reply was saved with an "Exported"
          // success message (poster downloads already refuse).
          if (blob.size === 0) {
            throw new Error('The export came back empty, so nothing was downloaded. Try again.');
          }
          // RAV-D: a 200 error page saved under the export
          // name; HTML/JSON are real formats here, not errors.
          // RAX-D: cross-type too — a JSON error page saved
          // as the .html export (RAW judge, downloads.js);
          // problem/xhtml/plain-XML shapes saved as any.
          if ((blob.type.startsWith('text/html')
              && b.dataset.export !== 'html'
              && b.dataset.export !== 'htm')
              || ((blob.type.startsWith('application/json')
                || blob.type.startsWith('text/json')
                || /\+json(;|$)/.test(blob.type)  // RAX judge
                || blob.type.startsWith(
                  'application/problem+json'))
                && b.dataset.export !== 'json')
              || blob.type.startsWith('application/problem+xml')
              || blob.type.startsWith('application/xhtml+xml')
              || blob.type.startsWith('application/xml')
              || blob.type.startsWith('text/xml')
              || /\+xml(;|$)/.test(blob.type)
              // RAZ-D: a text/plain error body saved as the
              // PDF/Word/Excel/slides/HTML file (plain is
              // genuine only for Markdown/Text/CSV), and a
              // type-less body saved as any of them.
              || (blob.type.startsWith('text/plain')
                && !['md', 'txt', 'csv'].includes(
                  b.dataset.export))
              || blob.type === '') {
            throw new Error('The export came back as an error page, so nothing was downloaded. Sign in again, then retry.');
          }
          const disposition = res.headers.get('Content-Disposition') || '';
          // RAW-D: no server name saved as bare "document"
          // with no extension, and a malformed encoded name
          // failed the whole export. Fall back to the
          // exported title with the format's extension.
          const encodedName = disposition
            .match(/filename\*=UTF-8''([^;]+)/i)?.[1] || '';
          let decodedName = '';
          try { decodedName = decodeURIComponent(encodedName); }
          catch { decodedName = ''; }
          const fallbackBase = (exportedTitle || a.title || 'document')
            .trim().replace(/[^\p{L}\p{M}\p{N}_-]+/gu, '-')
            .replace(/^-+|-+$/g, '') || 'document';
          // RAX-D: a nameless handout is a PDF; the pick's
          // own word saved it as name.handout, opening nowhere.
          const fallbackExt = b.dataset.export === 'handout'
            ? 'pdf' : b.dataset.export;
          const name = decodedName
            || disposition.match(/filename="([^"]+)"/)?.[1]
            || `${fallbackBase}.${fallbackExt}`;
          const url = URL.createObjectURL(blob);
          const link = document.createElement('a');
          link.href = url; link.download = name; link.click();
          setTimeout(() => URL.revokeObjectURL(url), 1000);
          const note = exportNoteText(res);
          const stale = [
            textarea.value !== exportedContent
              ? 'It holds the earlier words — you typed more while it exported.' : '',
            // RAN-D: title changed while exporting was unnamed.
            wrap.querySelector('#ceTitle').value !== exportedTitle
              ? 'It holds the earlier title — export again for the title now on screen.' : '',
            exportedVersion
              ? `It holds version ${exportedVersion}, the one you are viewing.` : '',
          ].filter(Boolean).join(' ') || null;
          showToast({ type: 'success', title: `Exported ${name}`,
            message: [stale, note].filter(Boolean).join(' ') || undefined });
        } catch (err) {
          const reason = err?.message || String(err);
          showToast({ type: 'error', title: 'Export failed',
            message: reason.includes('Nothing was downloaded')
              ? reason : `${reason} Nothing was downloaded.` });
        } finally {
          exportingArtifact = false;
          formatButtons.forEach((item) => { item.disabled = false; });
          if (exportBtn.isConnected) {
            exportBtn.disabled = false;
            exportBtn.removeAttribute('aria-busy');
            exportBtn.innerHTML = exportBtnHtml;
            // P51B127-H: disabling Export dropped focus to <body>
            // (measured both widths); give it back to Export.
            if (document.activeElement === document.body) exportBtn.focus();
          }
        }
      });
    });
    wrap.querySelector('#ceLoadLatest')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (btn.disabled) return;
      // RAU-D: guard before the confirm — a double-click
      // opened two discard confirms.
      btn.disabled = true;
      const beforeRevision = revision;
      const approvedLoad = await showConfirmDialog({
        title: 'Discard this draft?',
        message: 'Your draft will be permanently removed and the latest saved version loaded.',
        confirmLabel: 'Discard draft',
      });
      if (!approvedLoad) { btn.disabled = false; return; }
      if (revision !== beforeRevision) {
        btn.disabled = false;
        showToast({ type: 'info', title: 'Your draft changed while you were deciding, so it was kept.' });
        return;
      }
      discardDocumentDraft(workspace, a.id);
      openEditor(a.id, undefined, { restoreDraft: false });
    });
    if (viewVersion) textarea.setAttribute('readonly', '');
    wrap.querySelector('#ceTitle').readOnly = Boolean(viewVersion);
    if (wrap.querySelector('#ceLang')) wrap.querySelector('#ceLang').disabled = Boolean(viewVersion);

    const markDirty = () => {
      if (viewVersion) return;
      editing.dirty = true;
      if (a.restoreUndo) {
        delete a.restoreUndo;
        wrap.querySelector('[data-restore-draft]')?.remove();
      }
      revision += 1;
      historyRequest += 1;
      syncDirty();
      saveBtn.disabled = pendingSaves.has(a.id) || Boolean(a.conflict);
    };

    if (a.type === 'slides') {
      const editor = mountSlideEditor(wrap.querySelector('#ceSlideEditor'), {
        content: viewVersion ? viewVersion.content : a.content,
        readOnly: Boolean(viewVersion),
        onChange: (content) => {
          if (viewVersion) return;
          editing.content = content;
          textarea.value = content;
          markDirty();
        },
      });
      if (!viewVersion) {
        editing.content = editor.getContent();
        textarea.value = editing.content;
      }
    }

    // RX-B: phone Back is this editor's Back-to-list. It used to
    // switch tab underneath and leave the editor open unseen,
    // dirty words and all, with focus on <body> (measured
    // 390 + 1280). Layered like the screen: an open Contents/
    // Review panel closes first (its own arm, above this one),
    // then an old version returns to the current one, then the
    // list — asking about unsaved words exactly as Back-to-list
    // does, keeping newer words typed while deciding, and
    // refusing while a save/delete/export is in flight.
    const closeEditorToList = () => {
      disarmInlineEditorBack(root);
      discardDocumentDraft(workspace, editing.id);
      editing = null; viewVersion = null;
      navigationRequest += 1;
      historyRequest += 1;
      syncDirty();
      wrap.innerHTML = '';
      listWrap.classList.remove('hidden');
      root.querySelector('.create-hub-header')?.classList.remove('hidden');
      root.closest('.create-page')?.querySelector('#createSubviewJob')
        ?.classList.remove('hidden');
      // P51B127-H: Back removed the focused button and focus fell
      // to <body> (measured both widths); land on New blank, the
      // list's primary action.
      root.querySelector('#createNewBtn')?.focus();
    };
    // RAV-D: a double Back opened two discard confirms.
    let closeConfirmOpen = false;
    const closeEditor = async (closer) => {
      if (closeConfirmOpen) { if (closer) pushOverlayHistory(closer); return false; }
      const rearm = () => { if (closer) pushOverlayHistory(closer); };
      if (editing !== a) { rearm(); return false; }
      if (pendingSaves.has(a.id) || deletingArtifact
          || exportingArtifact) {
        showToast({ type: 'info',
          title: 'Wait for that to finish, then go back.' });
        rearm();
        return false;
      }
      if (editing.dirty) {
        const beforeRevision = revision;
        closeConfirmOpen = true;
        let approvedDiscard;
        try {
          approvedDiscard = await showConfirmDialog({
            title: 'Discard unsaved changes?',
            message: 'Your unsaved changes will be permanently removed.',
            confirmLabel: 'Discard changes',
          });
        } finally { closeConfirmOpen = false; }
        if (!approvedDiscard) { rearm(); return false; }
        if (revision !== beforeRevision) {
          showToast({ type: 'info', title: 'Your document changed while you were deciding, so it was kept.' });
          rearm();
          return false;
        }
      }
      closeEditorToList();
      return true;
    };
    wrap.querySelector('#ceBack').addEventListener('click',
      () => void closeEditor(null));
    armInlineEditorBack(root, {
      visible: () => editing === a
        && editorVisible(wrap.querySelector('.create-editor')),
      close: async (closer) => {
        if (viewVersion) {
          viewVersion = null;
          renderEditor(); // re-arms for the current version
          wrap.querySelector('#ceContent')?.focus();
          return;
        }
        await closeEditor(closer);
      },
    });
    wireAllDetailsBack(wrap);

    wrap.querySelector('#ceTitle').addEventListener('input', (e) => {
      editing.title = e.target.value;
      e.target.removeAttribute('aria-invalid');
      markDirty();
    });

    let renderedContent;
    let renderedLanguage;
    const refreshPreview = (force = false) => {
      if (!preview || !preview.isConnected
        || (!force && preview.contains(document.activeElement))
        || (renderedContent === textarea.value && renderedLanguage === a.language)) return;
      renderedContent = textarea.value;
      renderedLanguage = a.language;
      updatePreview(a.type, renderedContent, preview, renderedLanguage, a.id);
    };
    const doPreview = debounce(refreshPreview, 250);
    const wordCount = wrap.querySelector('[data-doc-word-count]');
    const syncWordCount = () => {
      if (!wordCount) return;
      const words = (textarea.value.match(/\S+/g) || []).length;
      wordCount.textContent = `${words} word${words === 1 ? '' : 's'}`;
    };
    syncWordCount();
    textarea.addEventListener('input', () => {
      if (viewVersion) return;
      editing.content = textarea.value;
      markDirty();
      syncWordCount();
      doPreview();
      const nav = wrap.querySelector('[data-doc-outline-nav]');
      if (nav && !nav.hidden) buildOutline(nav);
    });
    textarea.addEventListener('keydown', (event) => {
      if (event.key === 'Tab' && !event.shiftKey) refreshPreview();
    });
    preview?.addEventListener('focusout', (event) => {
      if (!preview.contains(event.relatedTarget)) doPreview();
    });
    refreshPreview();

    // P11-OFFICE document tools: insert at the cursor, print with the
    // chosen page setup. Plain markdown in, paper out — no AI needed.
    wrap.querySelectorAll('[data-doc-insert]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (viewVersion) return;
        const start = textarea.selectionStart ?? textarea.value.length;
        const end = textarea.selectionEnd ?? start;
        const selected = textarea.value.slice(start, end);
        const kind = btn.dataset.docInsert;
        const insert = kind === 'heading' ? `## ${selected || 'Heading'}`
          : kind === 'bold' ? `**${selected || 'bold text'}**`
            : kind === 'list' ? `- ${selected || 'First point'}\n- Second point`
              : '| Column 1 | Column 2 | Column 3 |\n|----------|----------|----------|\n|          |          |          |\n|          |          |          |';
        const before = textarea.value.slice(0, start);
        const pad = before && !before.endsWith('\n') ? '\n\n' : '';
        textarea.value = before + pad + insert
          + textarea.value.slice(end);
        editing.content = textarea.value;
        markDirty();
        syncWordCount();
        doPreview();
        textarea.focus();
        const cursor = before.length + pad.length + insert.length;
        textarea.setSelectionRange(cursor, cursor);
      });
    });
    // P12-OFFICE Contents: jump to any heading in a long document.
    // Rebuilt from the current text each time it opens — no AI, no
    // saved state to go stale.
    const buildOutline = (nav) => {
      const headings = [];
      let offset = 0;
      textarea.value.split('\n').forEach((line) => {
        const m = /^(#{1,6})\s+(.*)$/.exec(line.trim());
        if (m) headings.push({ level: m[1].length, text: m[2], offset });
        offset += line.length + 1;
      });
      nav.innerHTML = headings.length
        ? headings.map((h, i) => `<button type="button" class="create-doc-outline-item"
            data-outline-jump="${i}" style="padding-left:${(h.level - 1) * 14 + 8}px">${escapeHtml(h.text)}</button>`).join('')
        : '<p class="settings-hint">No headings yet — use the Heading button to add one, then Contents will list it here.</p>';
      nav.querySelectorAll('[data-outline-jump]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const h = headings[Number(btn.dataset.outlineJump)];
          textarea.focus();
          textarea.setSelectionRange(h.offset, h.offset);
        });
      });
    };
    wrap.querySelector('[data-doc-outline]')?.addEventListener('click', (event) => {
      const nav = wrap.querySelector('[data-doc-outline-nav]');
      if (!nav) return;
      const opening = nav.hidden;
      nav.hidden = !opening;
      event.currentTarget.setAttribute('aria-expanded', String(opening));
      if (opening) {
        buildOutline(nav);
        // RX-B: Back closes Contents before the editor.
        armInlineEditorBack(nav, {
          visible: () => editorVisible(nav),
          close: () => {
            nav.hidden = true;
            const btn = wrap.querySelector('[data-doc-outline]');
            btn?.setAttribute('aria-expanded', 'false');
            btn?.focus({ preventScroll: true });
          },
        });
      } else disarmInlineEditorBack(nav);
    });
    wrap.querySelector('[data-doc-print]')?.addEventListener('click', () => {
      // RAU-D: printing an empty document opened a blank
      // page in silence; exports refuse empty plainly.
      if (!textarea.value.trim()) {
        showToast({ type: 'info', title: 'There is nothing to print yet',
          message: 'Write something first — no print window was opened.' });
        textarea.focus();
        return;
      }
      refreshPreview(true);
      const printTitle = wrap.querySelector('#ceTitle')?.value || a.title || 'Document';
      const size = wrap.querySelector('[data-page-size]')?.value || 'A4';
      const margin = wrap.querySelector('[data-page-margin]')?.value || '18mm';
      const win = window.open('', '_blank');
      if (!win) {
        showToast({ type: 'error', title: 'Print window blocked',
          message: 'Allow pop-ups for Sangam, or Export as PDF.' });
        return;
      }
      win.document.write(`<!DOCTYPE html><html><head><meta charset="utf-8">
        <title>${escapeHtml(printTitle)}</title><style>
        body{font-family:Georgia,serif;color:#262019;line-height:1.65;max-width:720px;margin:24px auto;padding:0 16px}
        table{border-collapse:collapse;width:100%} th,td{border:1px solid #CBBFA5;padding:6px 9px;text-align:left}
        th{background:#F3EDE0} @page{size:${size};margin:${margin}}
        @media print{body{margin:0;max-width:none}}
        </style></head><body>${viewVersion
          // RAV-D: printing an earlier viewed version said
          // nothing; the export beside it names the version.
          ? `<p><strong>Version ${viewVersion.version} — an earlier version, not the current one.</strong></p>`
          : ''}${preview?.innerHTML || ''}</body></html>`);
      // FIX6-SEC: no inline script in the print document (it
      // inherits this page's CSP); the opener arms print itself.
      win.onload = () => win.print();
      win.document.close();
    });

    if (a.type === 'sheet') {
      // P10-SHEET: the grid is the editor; it serializes the workbook
      // into the same content the save/export/draft flow already owns.
      mountSpreadsheet(wrap.querySelector('#ceSheetGrid'), {
        content: viewVersion ? viewVersion.content : a.content,
        readOnly: Boolean(viewVersion),
        onChange: (serialized) => {
          if (viewVersion) return;
          editing.content = serialized;
          textarea.value = serialized;
          markDirty();
        },
        onImport: async (file) => {
          // RAQ-D: a second import pick raced the first, and
          // edits made while the import uploaded were discarded
          // when the imported sheet opened — the discard confirm
          // only ran before the upload. One at a time, and the
          // revision at pick time is re-checked after it.
          if (importingSheet) return;
          importingSheet = true;
          try {
          if (editing?.dirty) {
            const beforeRevision = revision;
            const approvedDiscard = await showConfirmDialog({
              title: 'Discard unsaved changes?',
              message: 'Importing opens the imported spreadsheet as a new document. Your unsaved changes here will be permanently removed.',
              confirmLabel: 'Discard changes',
            });
            if (!approvedDiscard) return;
            if (revision !== beforeRevision) {
              showToast({ type: 'info', title: 'Your spreadsheet changed while you were deciding, so it was kept and nothing was imported.' });
              return;
            }
          }
          const importRevision = revision;
          const importEditingId = editing?.id;
          try {
            const form = new FormData();
            form.append('file', file);
            // P50-AUTO: one intent per import file — a lost
            // response replays instead of importing twice.
            // RAS-D: keep that intent across attempts; minting
            // a fresh key per try imported the file twice.
            const fileKey = `${file.name}:${file.size}:${file.lastModified}`;
            if (pendingSheetImport?.fileKey !== fileKey) {
              pendingSheetImport = { fileKey,
                key: globalThis.crypto?.randomUUID?.()
                  || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
            }
            const importKey = pendingSheetImport.key;
            const res = await apiFetch('/artifacts/import-sheet', {
              method: 'POST', body: form,
              headers: { 'X-Idempotency-Key': importKey } });
            if (!res.ok) {
              const err = await res.json().catch(() => ({}));
              throw new Error(plainApiMessage(res.status, err.detail));
            }
            const data = await res.json();
            pendingSheetImport = null;
            if (revision !== importRevision
                || editing?.id !== importEditingId) {
              showToast({ type: 'success', title: `Imported ${data.title}`,
                message: 'Your spreadsheet changed while it imported, so it was kept on screen and the imported sheet was not opened. Find it in Saved outputs.' });
              return;
            }
            showToast({ type: 'success', title: `Imported ${data.title}` });
            discardDocumentDraft(workspace, editing.id);
            await openEditor(data.id, undefined, { focusTitle: true });
          } catch (err) {
            showToast({ type: 'error', title: 'Import failed', message: err?.message || String(err) });
          }
          } finally { importingSheet = false; }
        },
      });
    }

    wrap.querySelector('#ceLang')?.addEventListener('change', (e) => {
      editing.language = e.target.value;
      markDirty();
      refreshPreview();
    });

    saveBtn.addEventListener('click', async () => {
      if (pendingSaves.has(a.id) || a.conflict) return;
      // P51B103-C: a blank title used to travel to the server and
      // come back as a 422 toast naming an "artifact", focus lost
      // to the body. Mark and focus the exact field instead; the
      // typed words stay, nothing is sent.
      // RX-B: a title over 200 characters was silently cut to
      // 200 on save — the screen kept showing the full title
      // until reopen. Refuse plainly, words kept.
      if (String(a.title || '').length > 200) {
        const titleEl = wrap.querySelector('#ceTitle');
        showToast({ type: 'info', title: 'That title is too long',
          message: `Titles can be up to 200 characters — this is ${String(a.title).length}. Shorten it, then Save. Nothing was saved yet.` });
        titleEl?.setAttribute('aria-invalid', 'true');
        titleEl?.focus();
        return;
      }
      if (!String(a.title || '').trim()) {
        const titleEl = wrap.querySelector('#ceTitle');
        showToast({ type: 'info', title: 'Add a title first',
          message: 'Your words are kept — give it a title, then Save.' });
        titleEl?.setAttribute('aria-invalid', 'true');
        titleEl?.focus();
        return;
      }
      const savedRevision = revision;
      // Disabling the focused Save button drops focus to the body;
      // remember it was here so the re-render can give it back.
      const hadFocus = root.contains(document.activeElement);
      saveBtn.disabled = true;
      const undoRestore = wrap.querySelector('#ceUndoRestore');
      if (undoRestore) undoRestore.disabled = true;
      // P51-AUTO-AGENT: one intent per save; kept on the
      // artifact while the outcome is unknown so a retry after
      // a lost response replays instead of appending a version.
      a.saveIntentKey = a.saveIntentKey
        || globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`;
      const pending = apiPut(`/artifacts/${a.id}`, {
        title: a.title, content: a.content, expected_version: a.version,
        idempotency_key: a.saveIntentKey,
        ...(a.type === 'code' ? { language: a.language } : {}),
      }).then((response) => response.json());
      pendingSaves.set(a.id, pending);
      try {
        const res = await pending;
        a.saveIntentKey = null;
        pendingSaves.delete(a.id);
        if (editing !== a || !root.isConnected) return;
        a.version = res.version;
        a.revisionId = res.revision_id;
        a.dirty = revision !== savedRevision;
        delete a.restoreUndo;
        viewVersion = null;
        // RAQ-D: edits while saving stay unsaved, but the
        // toast said a plain "Saved" — name the earlier
        // version, like poster/diagram saves do.
        showToast({ type: 'success', title: `Saved as version ${res.version}`,
          ...(a.dirty ? { message: 'Saved as it was when you pressed Save — your newer changes are not saved yet.' } : {}) });
        renderEditor();
        if (hadFocus) {
          const nextSave = root.querySelector('#ceSave');
          (nextSave && !nextSave.disabled ? nextSave
            : root.querySelector('#ceContent'))?.focus();
        }
      } catch (err) {
        if (err?.status === 409 && editing === a && root.isConnected) {
          a.conflict = true;
          renderEditor();
        } else {
          showToast({ type: 'error', title: 'Save failed', message: `${a.title || 'Untitled artifact'}: ${err?.message || String(err)}` });
        }
      } finally {
        pendingSaves.delete(a.id);
        if (editing === a && root.isConnected) {
          root.querySelector('#ceSave').disabled = !a.dirty || Boolean(viewVersion) || Boolean(a.conflict);
          if (undoRestore?.isConnected) undoRestore.disabled = false;
          // P51B103-C: the success path hands focus back, but a
          // failed save left it on the body (Save was disabled
          // under the keyboard). Return it to Save, or the text.
          if (hadFocus && document.activeElement === document.body) {
            const nextSave = root.querySelector('#ceSave');
            (nextSave && !nextSave.disabled ? nextSave
              : root.querySelector('#ceContent'))?.focus();
          }
        }
      }
    });

    wrap.querySelector('#ceDelete').addEventListener('click', async (event) => {
      if (deletingArtifact) return;
      if (pendingSaves.has(a.id)) {
        showToast({ type: 'info', title: 'Wait for the save to finish, then delete.' });
        return;
      }
      const deleteBtn = event.currentTarget;
      const beforeRevision = revision;
      // RAS-D: guard before the confirm — a double-click
      // opened two confirms and deleted twice.
      deletingArtifact = true;
      deleteBtn.disabled = true;
      const approvedDelete = await showConfirmDialog({
        title: `Delete "${editing.title || 'artifact'}" and all its versions?`,
        message: 'You can undo this straight after deleting — the document and its versions come back.',
        confirmLabel: 'Delete',
      });
      if (!approvedDelete) {
        deletingArtifact = false;
        deleteBtn.disabled = false;
        return;
      }
      if (revision !== beforeRevision) {
        deletingArtifact = false;
        deleteBtn.disabled = false;
        showToast({ type: 'info', title: 'Your document changed while you were deciding, so it was not deleted.' });
        return;
      }
      try {
        const deleted = await (await apiDelete(`/artifacts/${a.id}`)).json().catch(() => ({}));
        discardDocumentDraft(workspace, a.id);
        showToast({ type: 'success', title: 'Deleted',
          ...(deleted.undo_journal_id ? {} : { message: 'It was too large to keep an undo copy.' }),
          ...(deleted.undo_journal_id ? { action: { label: 'Undo', run: async () => {
            try {
              const result = await (await apiFetch(
                `/undo/${encodeURIComponent(deleted.undo_journal_id)}`,
                { method: 'POST', headers: { 'Content-Type': 'application/json' },
                  body: '{}' })).json();
              showToast({ type: 'success', title: 'Undone',
                message: result.message || '' });
              if (root.isConnected && !editing) void openEditor(a.id);
            } catch (err) {
              showToast({ type: 'error', title: 'Could not undo',
                message: err?.message });
            }
          } } } : {}) });
        if (editing !== a || !root.isConnected) return;
        // RX-B: deleting left the New blank header and job line
        // hidden and focus on <body> — the list came back
        // headless. Close like Back-to-list does.
        disarmInlineEditorBack(root);
        editing = null; viewVersion = null;
        navigationRequest += 1;
        historyRequest += 1;
        syncDirty();
        wrap.innerHTML = '';
        listWrap.classList.remove('hidden');
        root.querySelector('.create-hub-header')?.classList.remove('hidden');
        root.closest('.create-page')?.querySelector('#createSubviewJob')
          ?.classList.remove('hidden');
        root.querySelector('#createNewBtn')?.focus();
      } catch (err) {
        showToast({ type: 'error', title: 'Delete failed', message: `${err?.message || String(err)} Nothing was deleted.` });
      } finally {
        deletingArtifact = false;
        if (deleteBtn.isConnected) deleteBtn.disabled = false;
      }
    });

    wireVersionsMenu(wrap);
    // P15-OFFICE: review changes between an older saved version and the
    // version on screen; the reviewed text lands as a draft with undo.
    const reviewBtn = wrap.querySelector('[data-doc-review]');
    const reviewPanel = wrap.querySelector('[data-change-review]');
    let reviewWired = false;
    reviewBtn?.addEventListener('click', () => {
      const opening = reviewPanel.hidden;
      reviewPanel.hidden = !opening;
      reviewBtn.setAttribute('aria-expanded', String(opening));
      // RX-B: Back closes Review changes before the editor.
      if (opening) {
        armInlineEditorBack(reviewPanel, {
          visible: () => editorVisible(reviewPanel),
          close: () => {
            reviewPanel.hidden = true;
            reviewBtn.setAttribute('aria-expanded', 'false');
            reviewBtn.focus({ preventScroll: true });
          },
        });
      } else disarmInlineEditorBack(reviewPanel);
      if (!opening || reviewWired) return;
      reviewWired = true;
      wireChangeReview(reviewPanel, {
        id: a.id,
        version: viewVersion ? viewVersion.version : a.version,
        revisionId: viewVersion ? viewVersion.revisionId : a.revisionId,
      }, {
        onClose: () => {
          disarmInlineEditorBack(reviewPanel);
          reviewBtn.setAttribute('aria-expanded', 'false');
          reviewBtn.focus();
        },
        onUseDraft: async (data) => {
          if (pendingSaves.has(a.id) || editing !== a) return;
          if (a.dirty) {
            const beforeRevision = revision;
            const approved = await showConfirmDialog({
              title: 'Replace unsaved draft?',
              message: 'Your unsaved draft will be replaced with the reviewed text. You can undo this until you save or type.',
              confirmLabel: 'Use reviewed text', danger: false,
            });
            if (!approved) return;
            if (revision !== beforeRevision) {
              showToast({ type: 'info', title: 'Your draft changed while you were deciding, so it was kept.' });
              return;
            }
          }
          a.restoreUndo = {
            content: a.content, dirty: a.dirty,
            label: `Reviewed text is in the draft (${data.kept} change${data.kept === 1 ? '' : 's'} kept, ${data.undone} undone, version ${data.from_version} to ${data.to_version}). Save to keep it as a new version.`,
          };
          a.content = data.content;
          viewVersion = null;
          a.dirty = true;
          revision += 1;
          renderEditor();
          wrap.querySelector('#ceContent').focus();
        },
      });
    });
    // P3-48: Reproduce — re-run the recorded recipe and report whether
    // the rebuild matches the stored artifact (never claims a match
    // that did not happen). Read-only: no new version is created.
    wrap.querySelector('#ceReproduce')?.addEventListener('click', async () => {
      const button = wrap.querySelector('#ceReproduce');
      const resultEl = wrap.querySelector('#ceReproduceResult');
      if (!button) return;
      button.disabled = true;
      if (resultEl) resultEl.textContent = 'Reproducing…';
      try {
        const res = await (await apiPost(`/artifacts/${a.id}/reproduce`, {})).json();
        const summary = res.diff_summary && (res.diff_summary.added_lines || res.diff_summary.removed_lines)
          ? ` (+${res.diff_summary.added_lines} / −${res.diff_summary.removed_lines} lines${res.diff_summary.truncated ? ', diff truncated' : ''})`
          : '';
        if (resultEl) {
          resultEl.textContent = (res.match
            ? `Match — the rebuild is byte-identical to v${res.version}.`
            : `Differs — ${res.reason || 'the rebuild differs.'}${summary}`)
            + (a.dirty ? ' This checked the saved version; your unsaved words were not checked.' : '');
        }
        showToast({ type: res.match ? 'success' : 'info',
                    title: res.match ? 'Reproduce: match' : 'Reproduce: differs',
                    message: res.reason || '' });
      } catch (err) {
        if (resultEl) resultEl.textContent = `Reproduce failed: ${err?.message || String(err)}`;
        showToast({ type: 'error', title: 'Reproduce failed', message: err?.message || String(err) });
      } finally {
        if (button.isConnected) button.disabled = false;
      }
    });
    // P3-55: Render check — explicit action on HTML artifacts only.
    // Runs the server-side render gate and shows the report + verdict;
    // "not-converged" is shown honestly, never as a pass.
    const renderCheckResultEl = wrap.querySelector('#ceRenderCheckResult');
    const renderCheckReportEl = wrap.querySelector('#ceRenderCheckReport');
    if (a.render_check) showRenderCheck(renderCheckResultEl, renderCheckReportEl, a.render_check);
    wrap.querySelector('#ceRenderCheck')?.addEventListener('click', async () => {
      const button = wrap.querySelector('#ceRenderCheck');
      if (!button || !renderCheckResultEl) return;
      button.disabled = true;
      renderCheckResultEl.textContent = 'Running render check…';
      try {
        const res = await (await apiPost(`/artifacts/${a.id}/render-check`, {})).json();
        if (editing !== a || !root.isConnected) return;
        a.render_check = res.render_check || null;
        showRenderCheck(renderCheckResultEl, renderCheckReportEl, res);
        if (a.dirty) {
          renderCheckResultEl.textContent += ' This checked the saved version; your unsaved words were not checked.';
        }
        showToast({ type: res.done ? 'success' : 'info',
                    title: res.done ? 'Render check passed' : 'Render check: not converged',
                    message: res.reason || '' });
      } catch (err) {
        if (renderCheckResultEl.isConnected) renderCheckResultEl.textContent = `Render check failed: ${err?.message || String(err)}`;
        showToast({ type: 'error', title: 'Render check failed', message: err?.message || String(err) });
      } finally {
        if (button.isConnected) button.disabled = false;
      }
    });
    wrap.querySelector('#ceOpenRevision')?.addEventListener('click', async (event) => {
      const button = event.currentTarget;
      const { openArtifactWorkspace } = await import('../tabs/tabs.js');
      if (!button.getClientRects().length || !viewVersion?.revisionId) return;
      const id = openArtifactWorkspace(a.id, { revisionId: viewVersion.revisionId });
      if (id) document.getElementById(`tab-${id}`)?.focus();
    });
    wrap.querySelector('#ceRestore')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      if (pendingSaves.has(a.id) || btn.disabled) return;
      // RAU-D: guard before the confirm, as Load latest.
      btn.disabled = true;
      if (a.dirty) {
        const beforeRevision = revision;
        const approvedReplace = await showConfirmDialog({
          title: 'Replace unsaved source?',
          message: 'Your unsaved source will be permanently removed and replaced with this saved version.',
          confirmLabel: 'Replace',
          danger: false,
        });
        if (!approvedReplace) { btn.disabled = false; return; }
        if (revision !== beforeRevision) {
          btn.disabled = false;
          showToast({ type: 'info', title: 'Your source changed while you were deciding, so it was kept.' });
          return;
        }
      }
      a.restoreUndo = { content: a.content, dirty: a.dirty, version: viewVersion.version };
      a.content = viewVersion.content;
      viewVersion = null;
      a.dirty = true;
      revision += 1;
      renderEditor();
      wrap.querySelector('#ceContent').focus();
    });
    wrap.querySelector('#ceUndoRestore')?.addEventListener('click', () => {
      if (pendingSaves.has(a.id) || !a.restoreUndo) return;
      a.content = a.restoreUndo.content;
      a.dirty = a.restoreUndo.dirty;
      delete a.restoreUndo;
      revision += 1;
      renderEditor();
      wrap.querySelector('#ceContent').focus();
    });
    wrap.querySelector('#ceBackToCurrent')?.addEventListener('click', () => {
      viewVersion = null;
      renderEditor();
      wrap.querySelector('#ceContent').focus();
    });
  }

  function wireVersionsMenu(wrap) {
    wireDocClickOnce();
    const btn = wrap.querySelector('#ceVersions');
    const menu = wrap.querySelector('#ceVersionsMenu');
    const documentState = editing;
    let listRequest = 0;
    const isOpen = () => !menu.classList.contains('hidden');
    const choices = () => [...menu.querySelectorAll('[data-ver]')];
    const close = () => {
      popOverlayHistory(closeMenusForBack);
      menu.classList.add('hidden');
      btn.setAttribute('aria-expanded', 'false');
    };
    const focusEdge = (key) => choices().at(key === 'ArrowUp' ? -1 : 0)?.focus();
    async function open(initialKey) {
      closeAllMenus();
      const request = ++listRequest;
      menu.innerHTML = '<span class="settings-hint" role="status" style="padding:var(--space-4)">Loading versions…</span>';
      menu.classList.remove('hidden');
      btn.setAttribute('aria-expanded', 'true');
      pushOverlayHistory(closeMenusForBack);
      clampMenuToScreen(menu);
      try {
        const data = await (await apiFetch(`/artifacts/${documentState.id}/versions`)).json();
        if (request !== listRequest || editing !== documentState || !btn.isConnected || !isOpen()) return;
        const vers = data.versions || [];
        const isCurrent = (v) => v.revision_id && documentState.revisionId
          ? v.revision_id === documentState.revisionId
          : v.version === documentState.version;
        menu.innerHTML = vers.length ? vers.map((v, index) => `
          <button type="button" data-ver="${v.version}" data-index="${index}"${isCurrent(v) ? ' class="selected" aria-current="true"' : ''}>
            <i class="fa-solid fa-clock-rotate-left" aria-hidden="true"></i> v${v.version}
            <span class="settings-hint">${escapeHtml(formatTime(v.created_at))}</span>
          </button>`).join('')
          : '<span class="settings-hint" style="padding:var(--space-4)">No versions</span>';
        choices().forEach((b) => {
          b.addEventListener('click', async (ev) => {
            ev.stopPropagation();
            close();
            btn.focus();
            const v = vers[Number(b.dataset.index)];
            const request = ++historyRequest;
            if (isCurrent(v)) {
              viewVersion = null;
              renderEditor();
              wrap.querySelector('#ceVersions').focus();
              return;
            }
            const query = new URLSearchParams(v.revision_id ? { revision_id: v.revision_id } : { version: v.version });
            try {
              const a = await (await apiFetch(`/artifacts/${documentState.id}?${query}`)).json();
              if (request !== historyRequest || editing !== documentState || !btn.isConnected) return;
              viewVersion = { version: v.version, revisionId: a.revision_id || v.revision_id, content: a.content || '' };
              const restoreFocus = document.activeElement === btn;
              renderEditor();
              if (restoreFocus) wrap.querySelector('#ceContent').focus();
            } catch (err) {
              if (request !== historyRequest || editing !== documentState || !btn.isConnected) return;
              showToast({ type: 'error', title: 'Could not load that version',
                message: 'Your document is unchanged. Open History to try again.' });
              btn.focus();
            }
          });
        });
        if (initialKey && document.activeElement === btn) focusEdge(initialKey);
      } catch {
        if (request !== listRequest || !btn.isConnected || !isOpen()) return;
        menu.innerHTML = `<span class="settings-hint" role="status" style="padding:var(--space-4)">Could not load versions.</span>
          <button type="button" data-ver-retry>Try again</button>`;
        menu.querySelector('[data-ver-retry]').addEventListener('click', (event) => {
          event.stopPropagation();
          void open();
        });
      }
    }
    btn.addEventListener('click', (event) => {
      event.stopPropagation();
      if (isOpen()) close();
      else void open();
    });
    btn.parentElement.addEventListener('focusout', (event) => {
      if (isOpen() && !btn.parentElement.contains(event.relatedTarget)) close();
    });
    btn.parentElement.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && isOpen()) {
        event.preventDefault();
        event.stopPropagation();
        close();
        btn.focus();
      } else if (event.target === btn && ['ArrowDown', 'ArrowUp'].includes(event.key)) {
        event.preventDefault();
        if (isOpen()) focusEdge(event.key);
        else void open(event.key);
      } else if (menu.contains(event.target) && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
        const items = choices();
        const index = items.indexOf(event.target);
        if (index < 0) return;
        event.preventDefault();
        const step = event.key === 'ArrowUp' ? -1 : 1;
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1 : (index + step + items.length) % items.length;
        items[next].focus();
      }
    });
  }

  await mount();
}

// --------------------------------------------------------------- previews ---

// P3-46: the Tweaks panel is a sibling of the preview (in the
// [data-tweaks-slot] beside it), never inside it — updatePreview
// replaces previewEl's children on every render, and the panel must
// survive. Last-rendered args per preview element, so a panel change
// can re-render the same content with new tweak values.
const previewState = new WeakMap();
const previewKVDispose = new WeakMap(); // P7-11 bridge listener per preview

function tweakSurfaceFor(type) {
  return type === 'diagram' ? 'diagram' : type === 'code' ? 'artifact' : null;
}

function tweakManifestFor(type) {
  return type === 'diagram' ? DIAGRAM_TWEAKS_MANIFEST
    : type === 'code' ? ARTIFACT_TWEAKS_MANIFEST : null;
}

function syncTweaksPanel(previewEl, type) {
  const slot = previewEl.parentElement?.querySelector('[data-tweaks-slot]');
  if (!slot) return;
  const surfaceId = tweakSurfaceFor(type);
  if (!surfaceId) {
    // Not a tweakable surface: drop any panel a previous type mounted.
    if (slot.dataset.tweaksSurface) {
      slot.replaceChildren();
      delete slot.dataset.tweaksSurface;
    }
    return;
  }
  if (slot.dataset.tweaksSurface === surfaceId) return; // already mounted
  slot.dataset.tweaksSurface = surfaceId;
  const manifest = tweakManifestFor(type);
  mountTweaksPanel(slot, {
    surfaceId,
    onApply: (values) => {
      setLiveTweaks(previewEl, surfaceId, values);
      const state = previewState.get(previewEl);
      if (state) updatePreview(state.type, state.content, previewEl, state.language, state.artifactId);
    },
  }).catch(() => {
    delete slot.dataset.tweaksSurface;
    slot.replaceChildren();
  });
}

function updatePreview(type, content, previewEl, language, artifactId = null) {
  previewState.set(previewEl, { type, content, language, artifactId });
  previewKVDispose.get(previewEl)?.();
  previewKVDispose.delete(previewEl);
  // P3-46: live tweak values for this surface (panel-owned; defaults
  // until the panel mounts and applies saved values). Tweaks only ever
  // restyle / re-lay-out the render — the artifact content is untouched.
  const live = getLiveTweaks(previewEl);
  const manifest = tweakManifestFor(type);
  const tweakValues = live ? live.values : manifest ? tweakDefaults(manifest) : {};
  try {
    if (type === 'doc' || type === 'spec') {
      previewEl.classList.add('assistant-response');
      previewEl.innerHTML = renderMarkdown(content || '*Nothing to preview*');
      finalizeMarkdownRender(previewEl);
    } else if (type === 'sheet') {
      // P10-SHEET: preview shows computed values (formulas resolved).
      const wb = parseWorkbook(content || '');
      const sheet = wb.sheets[wb.active || 0];
      const values = evaluateWorkbook(wb)[wb.active || 0];
      const refs = Object.keys(sheet.cells);
      if (!refs.length) {
        previewEl.innerHTML = '<p class="settings-hint">Nothing to preview yet — add some values.</p>';
      } else {
        const maxRow = Math.max(...refs.map((r) => Number(r.replace(/^[A-Z]+/, ''))));
        const maxCol = Math.max(...refs.map((r) => {
          let n = 0;
          for (const ch of r.replace(/\d+$/, '')) n = n * 26 + (ch.charCodeAt(0) - 64);
          return n;
        }));
        const letters = (col) => {
          let out = ''; let c = col;
          while (c > 0) { out = String.fromCharCode(65 + ((c - 1) % 26)) + out; c = Math.floor((c - 1) / 26); }
          return out;
        };
        let table = '<table class="create-sheet-preview">';
        for (let row = 1; row <= maxRow; row += 1) {
          table += '<tr>';
          for (let col = 1; col <= maxCol; col += 1) {
            const ref = `${letters(col)}${row}`;
            const cell = sheet.cells[ref];
            const text = cell ? formatValue(values[ref], cell.fmt || 'general') : '';
            table += `<${row === 1 ? 'th' : 'td'}>${escapeHtml(text)}</${row === 1 ? 'th' : 'td'}>`;
          }
          table += '</tr>';
        }
        previewEl.innerHTML = `${table}</table>`;
      }
    } else if (type === 'slides') {
      const decks = (content || '').split(/^\s*---\s*$/m).filter((s) => s.trim());
      previewEl.innerHTML = decks.length
        ? decks.map((s, i) => `<section class="create-slide-preview"><p class="settings-hint">Slide ${i + 1} of ${decks.length}</p>${renderMarkdown(s)}</section>`).join('')
        : '<p class="settings-hint">Nothing to preview — start with # Title</p>';
      finalizeMarkdownRender(previewEl);
    } else if (type === 'diagram') {
      previewEl.innerHTML = renderDiagram(content, { tweaks: tweakValues });
    } else if (type === 'chart') {
      // Lane D: in the editor, empty/invalid source needs guidance,
      // not the chat surface's bare "Chart data is unavailable."
      if (!(content || '').trim()) {
        previewEl.innerHTML = '<p class="settings-hint">Nothing to preview yet — add a title and rows, like {"title":"Fruit","rows":[{"label":"Apple","value":5}]}.</p>';
      } else if (!renderDataChart(previewEl, content)) {
        previewEl.innerHTML = '<p class="settings-hint">This could not be read as chart data. Use JSON with a title and rows of label and value, like {"title":"Fruit","rows":[{"label":"Apple","value":5}]}.</p>';
      }
    } else if (type === 'code') {
      renderCodePreview(previewEl, content, language);
      applyTweaksToElement(previewEl, ARTIFACT_TWEAKS_MANIFEST, tweakValues);
    } else if (type === 'react') {
      renderReactArtifact(previewEl, content);
    } else if (type === 'figure') {
      // P3-23: a figure artifact is its JSON model — project it to
      // interactive SVG in the preview. An invalid model renders its
      // audit failure in place (renderFigureArtifact never throws).
      import('../../shared/figure_artifact.js').then((mod) => {
        if (previewEl.isConnected) mod.renderFigureArtifact(previewEl, content);
      }).catch(() => { previewEl.textContent = content; });
    } else if (type === 'html') {
      previewEl.innerHTML = '';
      const frame = document.createElement('iframe');
      frame.className = 'create-html-frame';
      frame.setAttribute('sandbox', 'allow-scripts');
      frame.setAttribute('title', 'HTML preview');
      // P7-11: saved pages get the KV bridge (parent-mediated,
      // bound to this artifact id); the sandbox/CSP are unchanged.
      if (artifactId) {
        const nonce = newKVNonce();
        frame.srcdoc = buildArtifactSrcdoc(content, nonce);
        previewEl.appendChild(frame);
        const disposeKV = attachArtifactKV(frame, artifactId, nonce);
        const disposeGuard = guardArtifactFrame(frame);
        previewKVDispose.set(previewEl, () => { disposeKV(); disposeGuard(); });
      } else {
        frame.srcdoc = buildArtifactSrcdoc(content, null);
        previewEl.appendChild(frame);
        previewKVDispose.set(previewEl, guardArtifactFrame(frame));
      }
    }
  } catch (err) {
    previewEl.innerHTML = `<p class="settings-hint">Preview error: ${escapeHtml(err?.message || String(err))}</p>`;
  }
  // P3-46: mount (once) / clear the Tweaks panel beside the preview.
  syncTweaksPanel(previewEl, type);
}


// ---------------------------------------------------------------------------
// Merged Create page (Phase 8 B7).
//
// Sub-views: Documents (artifacts hub) | Image | Voice | Design.
// Image/Voice/Design were separate rail tabs; now they live here.
// ---------------------------------------------------------------------------

// P7-UI-2 lanes: six primary lanes on one row, the rest behind More.
// Media jobs + Pipeline merged into the one Media lane (mode switch
// inside); 'studio'/'pipeline' deep links land there (activator below).
const CREATE_SUBVIEWS = [
  { id: 'documents', label: 'Documents', icon: 'fa-file-lines', group: 'primary' },
  { id: 'image',     label: 'Image',     icon: 'fa-image', group: 'primary' },
  { id: 'voice',     label: 'Voice',     icon: 'fa-microphone', group: 'primary' },
  { id: 'design',    label: 'Design',    icon: 'fa-palette', group: 'primary' },
  { id: 'poster',    label: 'Poster',    icon: 'fa-image', group: 'primary' },
  { id: 'media',     label: 'Media',     icon: 'fa-photo-film', group: 'primary' },
  { id: 'data',      label: 'Data',      icon: 'fa-table', group: 'primary' },
  { id: 'diagrams',  label: 'Diagrams',  icon: 'fa-diagram-project', group: 'more' },
  { id: 'writing',   label: 'Writing',   icon: 'fa-pen', group: 'more' },
  { id: 'motion',    label: 'Motion',    icon: 'fa-film', group: 'more' },
];

// REF-13 (M-P30/C10): one line per making-surface, stating the job it does,
// so a new user can tell Diagrams from Design from Pipeline from Media jobs
// from Data without opening each one.
const CREATE_SUBVIEW_JOBS = {
  documents: 'Write documents, spreadsheets, slides, code and pages yourself — then export as PDF, Word, Excel or PowerPoint. No AI needed.',
  diagrams: 'Draw flowcharts and system diagrams — pick a type, edit the source, check the lint.',
  image: 'Generate images from a prompt, then edit and keep them in the gallery.',
  voice: 'Turn text into speech, and speech into text.',
  design: 'Describe a page and generate it, then refine it from the live preview.',
  poster: 'Make a poster by hand — words, shapes and pictures on a page, then download a PNG. No AI needed.',
  media: 'Make audio and video: one job, or several steps with approvals. Results collect in the gallery.',
  data: 'Explore CSV data — clean it, analyse it and chart it.',
  writing: 'Clean text, rewrite in a tone, build citations.',
  motion: 'Motion explainers: write a scene, render video, review storyboard frames.',
};

/** Merged Create page — the rail 'Create' entry renders this. */
export async function renderCreateHub(bodyEl) {
  bodyEl.innerHTML = `
    <div class="create-page">
      <div class="library-tabs sg-tabs-grouped" role="tablist" aria-label="Create sections">
        ${CREATE_SUBVIEWS.filter((t) => t.group === 'primary').map((t) => `
          <button class="library-tab${t.id === 'documents' ? ' active' : ''}" role="tab"
            data-createsub="${t.id}" data-tab-group="primary" aria-selected="${t.id === 'documents'}">
            <i class="fa-solid ${t.icon}" aria-hidden="true"></i> ${t.label}
          </button>`).join('')}
        <button class="library-tab sg-tab-more" type="button" data-create-more
          aria-expanded="false" aria-label="More Create sections">
          <span data-more-label>More</span> <i class="fa-solid fa-chevron-down" aria-hidden="true"></i>
        </button>
        ${CREATE_SUBVIEWS.filter((t) => t.group === 'more').map((t) => `
          <button class="library-tab" role="tab"
            data-createsub="${t.id}" data-tab-group="more" aria-selected="false">
            <i class="fa-solid ${t.icon}" aria-hidden="true"></i> ${t.label}
          </button>`).join('')}
      </div>
      <p class="settings-hint create-subview-job" id="createSubviewJob">${CREATE_SUBVIEW_JOBS.documents}</p>
      <div class="create-subbody" id="createSubBody"></div>
    </div>`;
  const subBody = bodyEl.querySelector('#createSubBody');
  const sections = new Map();
  const disposers = new Set();
  let current = 'documents';
  function mount(id) {
    const container = document.createElement('div');
    container.dataset.createPanel = id;
    tabs.panel(id).append(container);
    sections.set(id, container);
    return renderCreateSubview(container, id).then((dispose) => {
      if (typeof dispose !== 'function') return;
      if (container.isConnected) disposers.add(dispose);
      else dispose();
    });
  }
  // RAV-D: a double tab press opened two discard confirms
  // and the first answer could switch over the second pick.
  let showConfirmOpen = false;
  const show = async (id) => {
    if (showConfirmOpen) return;
    if (id === current) {
      tabs.select(id);
      moreGroup.sync(id);
      return;
    }
    const previous = sections.get(current);
    if (current === 'documents') {
      const draft = previous.matches('[data-document-dirty="true"]')
        ? previous : previous.querySelector('[data-document-dirty="true"]');
      if (draft) {
        // REF-9 (D-REF-20): leaving a dirty document confirms through
        // the shared overlay. show() is async now; the tab switch
        // below only happens after the answer, so declining stays.
        const beforeRevision = draft.dataset.documentRevision;
        showConfirmOpen = true;
        let approvedDiscard;
        try {
          approvedDiscard = await showConfirmDialog({
            title: 'Discard unsaved changes?',
            message: 'Your unsaved changes will be permanently removed.',
            confirmLabel: 'Discard changes',
          });
        } finally { showConfirmOpen = false; }
        if (!approvedDiscard) return;
        if (draft.dataset.documentRevision !== beforeRevision) {
          showToast({ type: 'info', title: 'Your document changed while you were deciding, so it was kept.' });
          return;
        }
        discardDocumentDraft(bodyEl.closest('.tool-tab-body')?.id, draft.dataset.editingArtifact);
      }
      previous.remove();
      sections.delete(current);
      subBody.dispatchEvent(new Event('sangam:document-dirty-changed', { bubbles: true }));
    }
    current = id;
    tabs.select(id);
    moreGroup.sync(id);
    // FIX28-C: returning to Media with Multi-step still showing
    // keeps the Multi-step media screen name (see renderMediaLane).
    if (id === 'media' && sections.get('media')
        ?.querySelector('[data-media-mode="pipeline"][aria-pressed="true"]')) {
      subBody.dispatchEvent(new CustomEvent('sangam:section-selected', {
        bubbles: true, detail: { id: 'studio', label: 'Multi-step media' },
      }));
    }
    const jobLine = bodyEl.querySelector('#createSubviewJob');
    if (jobLine) jobLine.textContent = CREATE_SUBVIEW_JOBS[id] || '';
    if (!sections.has(id)) mount(id);
  };
  const tabs = wireSectionTabs(bodyEl.querySelector('[role="tablist"]'), subBody, 'createsub', show);
  const moreGroup = wireMoreGroup(bodyEl.querySelector('[role="tablist"]'),
    bodyEl.querySelector('[data-create-more]'), (tab) => tab.dataset.createsub);
  // REF-9 (D-REF-17): the Runs tab links to media tracking, not just
  // to Media jobs — 'media-track' opens the media sub-view and then
  // selects its Track tab (the media panel mounts async, so poll for
  // the tab button the same way tabs.js polls for a section).
  // FIX3 seam: section intent is last-one-wins. Frame-fast section
  // polling (FIX3-SCREENS-SMOOTH) let a stale studio poll click
  // Pipeline mode after the person had already re-opened Media,
  // hiding the Create job form; and re-opening Media itself must
  // land on the single-job form, not whatever mode was last used.
  let sectionIntent = 0;
  registerSectionActivator('create', bodyEl, (section) => {
    const intent = ++sectionIntent;
    const pollMode = (mode) => {
      let attempts = 0;
      const tryMode = () => {
        if (intent !== sectionIntent) return;
        const button = sections.get('media')
          ?.querySelector(`[data-media-mode="${mode}"]`);
        if (button) { button.click(); return; }
        if (++attempts <= 25) setTimeout(tryMode, 120);
      };
      tryMode();
    };
    // P7-UI-2: Pipeline merged into Media — old deep links (palette
    // create.studio, 'studio', 'pipeline') land on the Media lane in
    // Pipeline mode instead of a separate sub-tab.
    if (section === 'studio' || section === 'pipeline') {
      show('media');
      pollMode('pipeline');
      return;
    }
    if (section === 'media') {
      show('media');
      pollMode('single');
      return;
    }
    if (section === 'media-track') {
      show('media');
      let attempts = 0;
      const tryTrack = () => {
        if (intent !== sectionIntent) return;
        const panel = sections.get('media');
        const gallery = panel?.querySelector('[data-mj-gallery]');
        if (gallery) { gallery.scrollIntoView({ block: 'start' }); return; }
        if (++attempts <= 25) setTimeout(tryTrack, 120);
      };
      tryTrack();
      return;
    }
    show(section);
  });
  await mount('documents');
  return () => {
    for (const dispose of disposers) dispose();
    disposers.clear();
  };
}

async function renderCreateSubview(container, id) {
  container.innerHTML = '<p class="settings-hint">Loading…</p>';
  try {
    if (id === 'documents') {
      await renderDocumentsView(container);
    } else if (id === 'diagrams') {
      const { renderDiagramsSection } = await import('./diagrams.js');
      if (!container.isConnected) return;
      await renderDiagramsSection(container);
    } else if (id === 'image') {
      const { renderImageTab } = await import('../image/image.js');
      if (!container.isConnected) return;
      await renderImageTab(container);
    } else if (id === 'voice') {
      const { renderVoiceStudio } = await import('../voice/studio.js');
      if (!container.isConnected) return;
      return renderVoiceStudio(container);
    } else if (id === 'design') {
      const { renderDesignTab } = await import('../design/design-studio.js');
      if (!container.isConnected) return;
      return renderDesignTab(container);
    } else if (id === 'poster') {
      const { renderPosterSection } = await import('../design/poster-canvas.js');
      if (!container.isConnected) return;
      return renderPosterSection(container);
    } else if (id === 'media') {
      await renderMediaLane(container);
    } else if (id === 'data') {
      const { renderDataSection } = await import('./data_analysis.js');
      if (!container.isConnected) return;
      return renderDataSection(container);
    } else if (id === 'writing') {
      const { renderWritingStudio } = await import('./writing_studio.js');
      if (!container.isConnected) return;
      await renderWritingStudio(container);
    } else if (id === 'motion') {
      const { renderMotionSection } = await import('./motion.js');
      if (!container.isConnected) return;
      return renderMotionSection(container);
    }
  } catch (err) {
    container.innerHTML = `<p class="team-error">Could not load this section: ${escapeHtml(err?.message || String(err))}</p>
      <button type="button" class="btn-secondary btn-sm" data-create-retry>Try again</button>`;
    container.querySelector('[data-create-retry]').addEventListener('click', (event) => {
      event.currentTarget.disabled = true;
      void renderCreateSubview(container, id);
    });
  }
}


/** P7-UI-2 merged Media lane: Media jobs + Pipeline on one prompt-first
 *  surface. A segmented mode switch (Single job | Pipeline) swaps the
 *  two existing renderers, both kept mounted so drafts/jobs survive.
 *  The gallery lives inside each mode (recent/all jobs as cards). */
async function renderMediaLane(container) {
  container.innerHTML = `
    <div class="sg-lane">
      <div class="sg-segmented" role="group" aria-label="Media mode">
        <button type="button" class="sg-segment" data-media-mode="single" aria-pressed="true">One job</button>
        <button type="button" class="sg-segment" data-media-mode="pipeline" aria-pressed="false">Multi-step</button>
      </div>
      <div data-media-host="single"></div>
      <div data-media-host="pipeline" hidden></div>
    </div>`;
  const hosts = {
    single: container.querySelector('[data-media-host="single"]'),
    pipeline: container.querySelector('[data-media-host="pipeline"]'),
  };
  const mounted = new Set();
  async function mountMode(mode) {
    if (mounted.has(mode)) return;
    mounted.add(mode);
    try {
      if (mode === 'single') {
        const { renderMediaTab } = await import('../media/media.js');
        if (container.isConnected) await renderMediaTab(hosts.single);
      } else {
        const { renderStudioSection } = await import('../media/studio.js');
        if (container.isConnected) await renderStudioSection(hosts.pipeline);
      }
    } catch (err) {
      mounted.delete(mode);
      const host = hosts[mode];
      host.innerHTML = `<p class="team-error">Could not load: ${escapeHtml(err?.message || String(err))}</p>
        <button type="button" class="btn-secondary btn-sm" data-media-retry>Try again</button>`;
      host.querySelector('[data-media-retry]').addEventListener('click', (event) => {
        event.currentTarget.disabled = true;
        void mountMode(mode);
      });
    }
  }
  function selectMode(mode) {
    for (const btn of container.querySelectorAll('[data-media-mode]')) {
      btn.setAttribute('aria-pressed', String(btn.dataset.mediaMode === mode));
    }
    hosts.single.hidden = mode !== 'single';
    hosts.pipeline.hidden = mode !== 'pipeline';
    // FIX28-C: the screen name follows the mode. Opening
    // Multi-step media raced the section label and the title
    // read "Media" on desktop, "Multi-step media" on phone.
    container.dispatchEvent(new CustomEvent('sangam:section-selected', {
      bubbles: true,
      detail: mode === 'pipeline'
        ? { id: 'studio', label: 'Multi-step media' }
        : { id: 'media', label: 'Media' },
    }));
    void mountMode(mode);
  }
  container.querySelectorAll('[data-media-mode]').forEach((btn) => {
    btn.addEventListener('click', () => selectMode(btn.dataset.mediaMode));
  });
  await mountMode('single');
}
