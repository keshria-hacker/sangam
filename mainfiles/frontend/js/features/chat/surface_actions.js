/**
 * surface_actions.js — visible execution for the assistant
 * (P47-SURFACE-SETTINGS, REQ-C P0).
 *
 * The assistant does not only work in the backend: when a live tool
 * result carries a `visible_action` directive (open_surface,
 * set_setting, switch_model), this module executes it in front of
 * the user — opens the tab/section, highlights the target, applies
 * the setting/model at once. History replay never re-executes a
 * directive; only the live stream handler calls executeVisibleAction.
 *
 * It also owns deterministic "open X" routing: a pure open intent is
 * consumed before any model call (works with a weak model or no
 * model at all); a compound intent ("open image tab and create a
 * cat") opens visibly first, then the model does the rest.
 *
 * Surface ids/aliases mirror backend/capability_manifest.py exactly;
 * a drift test pins the two tables together.
 */
import { setSetting } from '../../shared/settings_store.js';
import { showToast } from '../../shared/toast.js';
import { prefersReducedMotion } from '../../shared/utils.js';

export const SURFACE_ALIASES = {
  "chat": ["chat", "conversation"],
  "home": ["overview", "home", "start page"],
  "work": ["work"],
  "create": ["create"],
  "knowledge": ["knowledge"],
  "library": ["library"],
  "settings": ["settings", "preferences", "options"],
  "work.agents": ["agents", "agent"],
  "work.tasks": ["tasks", "task list"],
  "work.teams": ["teams", "agent teams"],
  "work.compare": ["compare", "compare models"],
  "work.prompts": ["prompt studio", "prompt ide"],
  "work.history": ["agent runs", "agent history"],
  "work.approvals": ["approvals", "agent permissions"],
  "work.spec": ["spec wizard", "specification", "spec"],
  "work.code": ["code", "coding", "code editor"],
  "work.workflows": ["workflows", "workflow", "workflow builder"],
  "work.activity": ["activity", "runs", "run history", "jobs"],
  "work.artifacts": ["saved outputs", "artifacts", "saved work", "outputs"],
  "work.security": ["security", "security checks"],
  "work.engineering": ["engineering", "build process"],
  "work.calendar": ["calendar", "schedule"],
  "work.email": ["email", "mail", "inbox"],
  "work.automations": ["automations", "automation", "scheduled tasks"],
  "work.night": ["night work", "night", "overnight", "morning report", "while i sleep"],
  "work.devqa": ["quality", "quality and checks", "checks", "evals"],
  "create.documents": ["documents", "document", "docs", "notes"],
  "create.writing": ["writing", "writing studio"],
  "create.motion": ["motion", "motion explainers"],
  "create.diagrams": ["diagrams", "diagram"],
  "create.image": ["image", "images", "photo", "photos", "picture", "pictures"],
  "create.voice": ["voice", "audio", "speech", "text to speech"],
  "create.design": ["design", "design studio"],
  "create.poster": ["poster", "posters", "flyer"],
  "create.media": ["video", "videos", "media", "video and audio", "music"],
  "create.studio": ["multi-step media", "media studio", "studio"],
  "create.data": ["data", "spreadsheet data", "data analysis"],
  "knowledge.files": ["files", "my files", "uploaded files"],
  "knowledge.research": ["research"],
  "knowledge.projects": ["projects", "project"],
  "settings.models": ["models", "model", "providers"],
  "settings.computer": ["computer control", "mouse and keyboard"],
  "library.skills": ["skills", "skill"],
  "library.mcp": ["tool servers", "mcp", "connectors"],
  "library.extensions": ["extensions", "extension"],
  "library.templates": ["prompts", "prompt templates", "templates"],
  "library.reference": ["reference", "reference catalogue", "catalogue"],
};
export const SURFACE_TITLES = {
  "chat": "Chat",
  "home": "Overview",
  "work": "Work",
  "create": "Create",
  "knowledge": "Knowledge",
  "library": "Library",
  "settings": "Settings",
  "work.agents": "Agents",
  "work.tasks": "Tasks",
  "work.teams": "Teams",
  "work.compare": "Compare models",
  "work.prompts": "Prompt studio",
  "work.history": "Agent runs",
  "work.approvals": "Approvals",
  "work.spec": "Spec wizard",
  "work.code": "Code",
  "work.workflows": "Workflows",
  "work.activity": "Activity",
  "work.artifacts": "Saved outputs",
  "work.security": "Security",
  "work.engineering": "Engineering",
  "work.calendar": "Calendar",
  "work.email": "Email",
  "work.automations": "Automations",
  "work.night": "Night work",
  "work.devqa": "Quality & checks",
  "create.documents": "Documents",
  "create.writing": "Writing",
  "create.motion": "Motion",
  "create.diagrams": "Diagrams",
  "create.image": "Image",
  "create.voice": "Voice",
  "create.design": "Design",
  "create.poster": "Poster",
  "create.media": "Video & audio",
  "create.studio": "Multi-step media",
  "create.data": "Data",
  "knowledge.files": "Files",
  "knowledge.research": "Research",
  "knowledge.projects": "Projects",
  "settings.models": "Models",
  "settings.computer": "Computer control",
  "library.skills": "Skills",
  "library.mcp": "Tool servers",
  "library.extensions": "Extensions",
  "library.templates": "Prompts",
  "library.reference": "Reference",
};

const ALIAS_TO_SURFACE = new Map();
for (const [surfaceId, aliases] of Object.entries(SURFACE_ALIASES)) {
  ALIAS_TO_SURFACE.set(surfaceId, surfaceId);
  for (const alias of aliases) {
    if (!ALIAS_TO_SURFACE.has(alias)) ALIAS_TO_SURFACE.set(alias, surfaceId);
  }
}

/** Surface id for an id or plain alias, else null. */
export function resolveSurfaceId(raw) {
  if (typeof raw !== 'string') return null;
  if (Object.hasOwn(SURFACE_ALIASES, raw.trim())) return raw.trim();
  const exact = raw.trim().toLowerCase().replaceAll('_', ' ')
    .replace(/\s+/g, ' ');
  // FIX7-JARVIS mirror: exact alias before the suffix strip
  // ("start page" is home; stripping "page" left "start").
  if (ALIAS_TO_SURFACE.has(exact)) return ALIAS_TO_SURFACE.get(exact);
  const key = exact.replace(/\s+(tab|page|section|surface|screen)$/, '');
  if (ALIAS_TO_SURFACE.has(key)) return ALIAS_TO_SURFACE.get(key);
  // FIX5-JARVIS mirror: create_image / "create image tab" dotted
  // spellings resolved in the backend but not here (drift).
  const dotted = key.replaceAll(' ', '.');
  return Object.hasOwn(SURFACE_ALIASES, dotted) ? dotted : null;
}

// FIX8-CHAT mirror: natural spoken forms ('can you open…?',
// 'hey Sangam, open…') reach the deterministic floor too.
const OPEN_PREFIX_RE = /^\s*(?:please\s+)?(?:hey\s+)?(?:sangam[,!\s]+)?(?:please\s+)?(?:(?:can|could|will|would)\s+you\s+(?:please\s+)?)?(?:open(?:\s+up)?|show(?:\s+me)?|go to|take me to|launch|bring up|switch to)\s+(?:the\s+|my\s+)?(.+?)\s*$/i;

// FIX7-JARVIS mirror: longest known alias wins, so "video and
// audio" / "quality and checks" open purely instead of splitting
// into a surface plus a model "rest".
const OPEN_CANDIDATES = (() => {
  const forms = new Map();
  for (const [surfaceId, aliases] of Object.entries(SURFACE_ALIASES)) {
    const all = [surfaceId, surfaceId.replaceAll('.', ' '),
      surfaceId.replaceAll('.', '_'),
      (SURFACE_TITLES[surfaceId] || '').toLowerCase(), ...aliases];
    for (const form of all) {
      if (form && !forms.has(form.toLowerCase())) {
        forms.set(form.toLowerCase(), surfaceId);
      }
    }
  }
  return [...forms.entries()].sort((a, b) => b[0].length - a[0].length);
})();

/**
 * Parse a deterministic open intent. Returns
 * { surfaceId, pure, rest } or null when the text is not an open
 * intent for a known surface — never guess a destination.
 */
export function parseOpenIntent(text) {
  if (typeof text !== 'string' || text.length > 500) return null;
  const match = OPEN_PREFIX_RE.exec(text.trim());
  if (!match) return null;
  const remainder = match[1].trim().replace(/[.!?]+$/, '').trim();
  const lowered = remainder.toLowerCase();
  for (const [form, surfaceId] of OPEN_CANDIDATES) {
    if (!lowered.startsWith(form)) continue;
    let tail = remainder.slice(form.length);
    if (tail && !/\s/.test(tail[0]) && tail[0] !== ',') continue;
    tail = tail.trim()
      .replace(/^(?:tab|page|section|surface|screen)\b\s*/i, '')
      .trim();
    if (!tail || ['please', 'now', 'please now', 'now please']
        .includes(tail.toLowerCase())) {
      return { surfaceId, pure: true, rest: '' };
    }
    const restMatch = /^(?:and|then|&|,)\s+(.+)$/is.exec(tail);
    if (!restMatch) continue;
    let rest = restMatch[1].trim()
      .replace(/^(?:and|then)\s+/i, '').replace(/[\s.!]+$/, '');
    if (rest.toLowerCase().endsWith(' please')) {
      rest = rest.slice(0, -' please'.length).replace(/[\s.!]+$/, '');
    }
    if (rest) return { surfaceId, pure: false, rest };
    return { surfaceId, pure: true, rest: '' };
  }
  return null;
}

/** The visible workspace panel a highlight should search in. */
function visiblePanel() {
  const bodies = [...document.querySelectorAll('.tool-tab-body')];
  const visible = bodies.find((el) => !el.hidden
    && el.offsetParent !== null);
  return visible || document.getElementById('chatView') || document.body;
}

const FOCUS_WORDS = {
  create: ['create', 'generate', 'make', 'new', 'speak', 'render'],
  prompt: ['prompt', 'describe', 'what do you want'],
  search: ['search'],
  title: ['title'],
};

/**
 * Highlight the target inside the opened surface: the item with a
 * matching data id, else a control whose label/placeholder matches
 * the focus words, else the surface heading. Calm outline, removed
 * after a few seconds; focus moves only to a real control.
 */
export function highlightSurfaceTarget({ itemId = null, focus = null } = {}) {
  const panel = visiblePanel();
  let target = null;
  if (itemId) {
    target = panel.querySelector(
      `[data-id="${CSS.escape(itemId)}"], `
      + `[data-artifact-id="${CSS.escape(itemId)}"], `
      + `[data-item-id="${CSS.escape(itemId)}"]`);
  }
  if (!target && focus) {
    const words = FOCUS_WORDS[String(focus).toLowerCase()]
      || [String(focus).toLowerCase()];
    const controls = panel.querySelectorAll(
      'button, input, textarea, select, [role="button"]');
    target = [...controls].find((el) => {
      if (el.offsetParent === null) return false;
      // Section navigation is not the work target.
      if (el.hasAttribute('data-createsub')
          || el.hasAttribute('data-worksection')
          || el.hasAttribute('data-libtab')
          || el.hasAttribute('data-knsection')) return false;
      const label = `${el.getAttribute('aria-label') || ''} `
        + `${el.getAttribute('placeholder') || ''} `
        + `${el.textContent || ''}`.toLowerCase();
      return words.some((word) => label.includes(word));
    }) || null;
  }
  if (!target) {
    // Destination sections title themselves with h3s and mark the
    // active section button; either is an honest "you are here".
    target = panel.querySelector(
      'h1, h2, h3, [data-surface-heading], '
      + '[data-createsub][aria-selected="true"], '
      + '[data-worksection][aria-selected="true"]');
  }
  if (!target) return false;
  target.classList.add('surface-highlight');
  target.scrollIntoView({ block: 'nearest',
    behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
  if (/^(BUTTON|INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) {
    target.focus({ preventScroll: true });
  }
  setTimeout(() => target.classList.remove('surface-highlight'), 2600);
  return true;
}

/** Open a surface visibly (tab/section + highlight). */
export async function openSurfaceVisibly(surfaceId, { itemId = null, focus = null } = {}) {
  const resolved = resolveSurfaceId(surfaceId);
  if (!resolved) return false;
  const tabs = await import('../tabs/tabs.js');
  if (resolved === 'chat') {
    tabs.switchTab('main');
  } else if (itemId && (resolved === 'create.documents'
      || resolved === 'work.artifacts')) {
    // A saved document opens as itself (side panel by default).
    if (!tabs.openArtifactPreferred(itemId)) {
      tabs.openToolTab(resolved);
    }
  } else {
    tabs.openToolTab(resolved);
  }
  // The section renderer mounts async; highlight after it settles,
  // with one retry for slower surfaces (mobile, weak laptop).
  const attempt = () => highlightSurfaceTarget({ itemId, focus });
  setTimeout(attempt, 350);
  setTimeout(attempt, 1100);
  return true;
}

async function applyModelSelection(modelId) {
  if (!modelId) return false;
  const [{ getModels, selectModel }] = await Promise.all([
    import('../../core/state.js'),
  ]);
  const model = getModels().find((m) => m.id === modelId);
  if (!model) return false;
  selectModel(model);
  return true;
}

/**
 * Execute one live visible_action directive from a tool result.
 * Returns true when something visibly happened.
 */
export async function executeVisibleAction(action) {
  if (!action || typeof action !== 'object') return false;
  if (action.kind === 'open_surface') {
    const opened = await openSurfaceVisibly(action.surface_id, {
      itemId: action.item_id || null,
      focus: action.focus || null,
    });
    if (opened) {
      showToast({ type: 'info',
        title: `Opened ${action.title || SURFACE_TITLES[action.surface_id] || 'surface'}` });
    }
    return opened;
  }
  if (action.kind === 'setting_changed') {
    // Apply at once so the screen matches the stored value and the
    // settings store's whole-blob save cannot clobber the change.
    return setSetting(action.key, action.value);
  }
  if (action.kind === 'model_switched') {
    setSetting('defaultModel', action.model_id);
    const selected = await applyModelSelection(action.model_id);
    showToast({ type: 'success',
      title: `Now using ${action.model_name || 'the new model'}`,
      message: selected ? undefined
        : 'It will be used for new chats.' });
    return true;
  }
  return false;
}

/** Undo one setting/model change from its result card. */
export async function undoVisibleAction(undoAction) {
  if (!undoAction || typeof undoAction !== 'object') return false;
  if (undoAction.kind === 'setting') {
    return setSetting(undoAction.key, undoAction.value);
  }
  if (undoAction.kind === 'model') {
    setSetting('defaultModel', undoAction.value || '');
    if (undoAction.value) await applyModelSelection(undoAction.value);
    return true;
  }
  return false;
}

/** Create tools whose finished work can be highlighted in place. */
const CREATE_RESULT_SURFACES = {
  generate_image: 'create.image',
  edit_photo: 'create.image',
  speak_text: 'create.voice',
  render_motion_scene: 'create.media',
  create_automation: 'work.automations',
  set_automation_enabled: 'work.automations',
};

/**
 * When a create finishes while the user is already watching that
 * surface (the compound "open X and create..." flow), highlight the
 * new work there instead of leaving them hunting for it. Returns
 * false when the tool has no surface or nothing was highlighted.
 */
export function highlightCreateResult(toolName, data) {
  let surfaceId = CREATE_RESULT_SURFACES[toolName] || null;
  if (toolName === 'create_artifact' || toolName === 'update_artifact') {
    const type = data?.artifact?.type;
    surfaceId = type === 'poster' ? 'create.poster'
      : type === 'design' ? 'create.design'
        : type === 'diagram' ? 'create.diagrams'
          : 'create.documents';
  }
  if (!surfaceId) return false;
  const itemId = data?.artifact?.id || data?.automation?.id
    || data?.media_id || null;
  return highlightSurfaceTarget({ itemId, focus: null });
}
