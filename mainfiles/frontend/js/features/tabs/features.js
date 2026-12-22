/**
 * Feature registry — every tool section, grouped by destination.
 *
 * D-P4-A2-2 (F-P1-17) — ONE tab model: grouped sections. Each feature is a
 * section of its destination tab (Work, Create, Knowledge, Library,
 * Settings): opening one focuses the destination tab and activates the
 * section there. Sections are NOT their own tabs — the per-feature tabs
 * this registry used to open are gone, because the same action opened a
 * section inside the destination tab or a new tab depending on what
 * happened to be open. Each feature still reuses the SAME leaf renderer
 * the destination page uses, so there is exactly one implementation — this
 * module only wires navigation.
 *
 * Per-item tabs are the exception and stay: a document opened by artifact
 * gets its own tab (openArtifactWorkspace), as do chat workspaces and
 * attachments — those are instances of a thing, not sections.
 *
 * Renderer contract: load() resolves an async (container) => void that draws
 * a full tab body. Renderers are mounted once per feature and hidden/shown on
 * switch, so in-flight work survives tab switches.
 */

export const FEATURES = [
  // --- Work ---
  { id: 'work.agents',      dest: 'work',  title: 'Agents',      icon: 'fa-robot',              load: async () => (await import('../agents/hub.js')).renderAgentsPage },
  { id: 'work.code',        dest: 'work',  title: 'Code',        icon: 'fa-code',               load: async () => (await import('../code-agent/code-agent.js')).renderCodePage },
  { id: 'work.workflows',   dest: 'work',  title: 'Workflows',   icon: 'fa-diagram-project',    load: async () => (await import('../workflows/workflows.js')).renderWorkflowsTab },
  { id: 'work.activity',    dest: 'work',  title: 'Activity', icon: 'fa-wave-square',       load: async () => (await import('../runs/runs.js')).renderRunsTab },
  { id: 'work.artifacts',   dest: 'work',  title: 'Saved outputs', icon: 'fa-box-archive',   load: async () => (await import('../runs/runs.js')).renderArtifactsTab },
  { id: 'work.security',    dest: 'work',  title: 'Security',    icon: 'fa-shield-halved',      load: async () => (await import('../security/security.js')).renderSecurityPage },
  { id: 'work.engineering', dest: 'work',  title: 'Engineering', icon: 'fa-cogs',               load: async () => (await import('../work/engineering.js')).renderEngineeringPage },
  { id: 'work.calendar',    dest: 'work', title: 'Calendar', icon: 'fa-calendar-days', load: async () => (await import('../calendar/calendar.js')).renderCalendarPage },
  { id: 'work.email',       dest: 'work', title: 'Email',    icon: 'fa-envelope',      load: async () => (await import('../email/email.js')).renderEmailPage },
  { id: 'work.automations', dest: 'work', title: 'Automations', icon: 'fa-clock', load: async () => (await import('../automations/ui.js')).renderAutomations },
  { id: 'work.night',       dest: 'work', title: 'Night work',  icon: 'fa-moon', load: async () => (await import('../night/night.js')).renderNightWork },
  { id: 'work.devqa',       dest: 'work',  title: 'Quality & checks', icon: 'fa-bug-slash',     load: async () => (await import('../work/devqa.js')).renderDevQaPage },

  // --- Create ---
  { id: 'create.documents', dest: 'create', title: 'Documents',  icon: 'fa-file-lines',         load: async () => (await import('../create/hub.js')).renderDocumentsView },
  { id: 'create.diagrams',  dest: 'create', title: 'Diagrams',   icon: 'fa-shapes',             load: async () => (await import('../create/diagrams.js')).renderDiagramsSection },
  { id: 'create.image',     dest: 'create', title: 'Image',      icon: 'fa-image',              load: async () => (await import('../image/image.js')).renderImageTab },
  { id: 'create.voice',     dest: 'create', title: 'Voice',      icon: 'fa-microphone',         load: async () => (await import('../voice/studio.js')).renderVoiceStudio },
  { id: 'create.design',    dest: 'create', title: 'Design',     icon: 'fa-palette',            load: async () => (await import('../design/design-studio.js')).renderDesignTab },
  { id: 'create.poster',    dest: 'create', title: 'Poster',      icon: 'fa-image',              load: async () => (await import('../design/poster-canvas.js')).renderPosterSection },
  { id: 'create.media',     dest: 'create', title: 'Video & audio', icon: 'fa-photo-film',       load: async () => (await import('../media/media.js')).renderMediaTab },
  { id: 'create.studio',    dest: 'create', title: 'Multi-step media', icon: 'fa-clapperboard', load: async () => (await import('../media/studio.js')).renderStudioSection },
  // REF-10 (D-REF-16-B / OQ-3): Data analysis promoted from a Create
  // sub-view to a registry tab, so the workbench is palette/slash
  // reachable. The Create destination keeps its Data sub-view on the same
  // renderer, exactly like every other feature/destination pair.
  { id: 'create.data',      dest: 'create', title: 'Data',       icon: 'fa-table',               load: async () => (await import('../create/data_analysis.js')).renderDataSection },

  // --- Knowledge ---
  { id: 'knowledge.files',    dest: 'knowledge', title: 'Files', icon: 'fa-folder-open', load: async () => (await import('../knowledge/files.js')).renderFilesWorkspace },
  { id: 'knowledge.research', dest: 'knowledge', title: 'Research', icon: 'fa-magnifying-glass', load: async () => (await import('../knowledge/research.js')).renderResearchWorkspace },
  { id: 'knowledge.projects', dest: 'knowledge', title: 'Projects', icon: 'fa-folder-tree', load: async () => (await import('../knowledge/projects.js')).renderProjectsWorkspace },

  // --- Settings ---
  { id: 'settings.models', dest: 'settings', title: 'Models', icon: 'fa-cubes', load: async () => (await import('../models/catalog.js')).renderModelsWorkspace },

  // --- Library ---
  { id: 'library.skills',      dest: 'library', title: 'Skills',     icon: 'fa-wand-magic-sparkles', load: () => loadLibrarySection('skills') },
  { id: 'library.mcp',         dest: 'library', title: 'Tool servers', icon: 'fa-plug',             load: () => loadLibrarySection('mcp') },
  { id: 'library.extensions',  dest: 'library', title: 'Extensions',  icon: 'fa-puzzle-piece',     load: () => loadLibrarySection('extensions') },
  { id: 'library.templates',   dest: 'library', title: 'Prompts',     icon: 'fa-file-lines',        load: () => loadLibrarySection('templates') },
  // D-TAB-4: Reference catalogue moved here from Knowledge — reference
  // entries for MCP servers and AI app patterns.
  { id: 'library.reference',   dest: 'library', title: 'Reference',   icon: 'fa-book-open',         load: () => loadLibrarySection('reference') },
];

async function loadLibrarySection(section) {
  const { renderLibrarySection } = await import('../library/library.js');
  return (container) => renderLibrarySection(container, section);
}

/** feature id -> entry. */
const BY_ID = new Map(FEATURES.map((f) => [f.id, f]));
/** old tab id -> feature id (legacy deep links keep resolving). */
const LEGACY_MAP = new Map([
  ['agents',  'work.agents'],
  ['teams',   'work.agents'],
  ['compare', 'work.agents'],
  ['code',    'work.code'],
  ['workflows', 'work.workflows'],
  ['runs',    'work.activity'],
  ['media',   'create.media'],
  ['images',  'create.image'],
  ['image',   'create.image'],
  ['voice',   'create.voice'],
  ['design',  'create.design'],
  ['poster',  'create.poster'],
  ['skills',  'library.skills'],
  ['diagrams', 'create.diagrams'],
  ['calendar', 'work.calendar'],
  ['email', 'work.email'],
  ['documents', 'create.documents'],
]);

/** Resolve any tool string (feature id, legacy id, or unknown) to a feature or null. */
export function resolveFeature(tool) {
  if (BY_ID.has(tool)) return BY_ID.get(tool);
  const legacy = LEGACY_MAP.get(tool);
  return legacy ? BY_ID.get(legacy) : null;
}

/** A resolved or in-flight renderer for each feature. */
const rendererCache = new Map();

/** Resolve a feature's renderer once per session. Returns null if unavailable. */
export async function getFeatureRenderer(featureId) {
  if (rendererCache.has(featureId)) return rendererCache.get(featureId);
  const feat = BY_ID.get(featureId);
  if (!feat) return null;
  const loading = Promise.resolve().then(() => feat.load()).then((render) => {
    if (typeof render !== 'function') throw new Error('The workspace module did not provide a renderer.');
    return render;
  });
  rendererCache.set(featureId, loading);
  try {
    return await loading;
  } catch (err) {
    rendererCache.delete(featureId);
    throw err;
  }
}

/**
 * FIX7-SPEED: warm a feature module before the click lands.
 * Hover/focus dwell in the tab picker is dead time the module
 * fetch + parse (workflows/agents hubs are ~120 KB raw each) used
 * to spend after the click on a weak laptop. Prefetch only starts
 * the same load getFeatureRenderer would run on open — the
 * renderer is not called, nothing renders early, and a failed
 * prefetch leaves the cache clean so the click retries honestly.
 * Data-saver connections skip it (phone data is not free).
 */
export function prefetchFeature(featureId) {
  if (!BY_ID.has(featureId) || rendererCache.has(featureId)) return;
  if (typeof navigator !== 'undefined' && navigator.connection?.saveData) return;
  void getFeatureRenderer(featureId).catch(() => {});
}


/** FIX43-D: desc/keywords live in the lazy catalogue; merge them
 * into the registry entries on first picker/palette open. */
let descriptionsLoad = null;
export function loadFeatureDescriptions() {
  if (!descriptionsLoad) {
    descriptionsLoad = import('./features_catalogue.js')
      .then(({ FEATURE_DESCRIPTIONS }) => {
        for (const f of FEATURES) {
          const [desc, keywords] = FEATURE_DESCRIPTIONS[f.id] || [];
          f.desc = desc || '';
          if (keywords) f.keywords = keywords;
        }
      })
      .catch(() => { descriptionsLoad = null; });
  }
  return descriptionsLoad;
}

/** Group features by destination, keeping registry order. Returns [{ dest, feats }]
 *  in the order destinations are encountered, plus 'other' tail for strays. */
export function featuresByGroup() {
  const groups = new Map();
  for (const f of FEATURES) {
    if (!groups.has(f.dest)) groups.set(f.dest, []);
    groups.get(f.dest).push(f);
  }
  return [...groups.entries()].map(([dest, feats]) => ({ dest, feats }));
}

/** Titles of destination groups, shown as picker headers. */
export const GROUP_LABELS = {
  work: 'Work',
  create: 'Create',
  knowledge: 'Knowledge',
  settings: 'Settings',
  library: 'Library',
};
