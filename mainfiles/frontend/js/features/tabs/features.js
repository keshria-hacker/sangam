/**
 * Each Work or Create entry owns one independently loaded workspace.
 * The other destinations use section navigation. Keep renderer imports
 * lazy so browsing a directory never starts an editor or a background job.
 */
export const FEATURES = [
  // --- Work ---
  { id: 'work.agents',      dest: 'work',  title: 'Agents',      icon: 'fa-robot',              load: async () => (await import('../agents/hub.js')).renderAgentHub },
  { id: 'work.tasks', dest: 'work', title: 'Tasks', icon: 'fa-list-check', load: async () => (await import('../agents/hub.js')).renderTasksView },
  { id: 'work.teams', dest: 'work', title: 'Teams', icon: 'fa-users', load: async () => (await import('../teams/teams.js')).renderTeamsTab },
  { id: 'work.compare', dest: 'work', title: 'Compare models', icon: 'fa-scale-balanced', load: async () => (await import('../compare/compare.js')).renderCompareTab },
  { id: 'work.prompts', dest: 'work', title: 'Prompt studio', icon: 'fa-flask', load: async () => (await import('../work/prompt-ide.js')).renderPromptIdeTab },
  { id: 'work.history', dest: 'work', title: 'Agent runs', icon: 'fa-clock-rotate-left', load: async () => (await import('../agents/hub.js')).renderRunsHistory },
  { id: 'work.approvals', dest: 'work', title: 'Approvals', icon: 'fa-clipboard-check', load: async () => (await import('../agents/hub.js')).renderApprovalsView },
  { id: 'work.spec', dest: 'work', title: 'Spec wizard', icon: 'fa-clipboard-list', load: async () => (await import('../code-agent/code-agent.js')).renderSpecWizard },
  { id: 'work.code',        dest: 'work',  title: 'Code',        icon: 'fa-code',               load: async () => (await import('../code-agent/code-agent.js')).renderCodeAgentView },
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
  { id: 'create.writing', dest: 'create', title: 'Writing', icon: 'fa-pen', load: async () => (await import('../create/writing_studio.js')).renderWritingStudio },
  { id: 'create.motion', dest: 'create', title: 'Motion', icon: 'fa-film', load: async () => (await import('../create/motion.js')).renderMotionSection },
  { id: 'create.diagrams',  dest: 'create', title: 'Diagrams',   icon: 'fa-shapes',             load: async () => (await import('../create/diagrams.js')).renderDiagramsSection },
  { id: 'create.image',     dest: 'create', title: 'Image',      icon: 'fa-image',              load: async () => (await import('../image/image.js')).renderImageTab },
  { id: 'create.voice',     dest: 'create', title: 'Voice',      icon: 'fa-microphone',         load: async () => (await import('../voice/studio.js')).renderVoiceStudio },
  { id: 'create.design',    dest: 'create', title: 'Design',     icon: 'fa-palette',            load: async () => (await import('../design/design-studio.js')).renderDesignTab },
  { id: 'create.poster',    dest: 'create', title: 'Poster',      icon: 'fa-layer-group',              load: async () => (await import('../design/poster-canvas.js')).renderPosterSection },
  { id: 'create.media',     dest: 'create', title: 'Video & audio', icon: 'fa-photo-film',       load: async () => (await import('../media/media.js')).renderMediaTab },
  { id: 'create.studio',    dest: 'create', title: 'Multi-step media', icon: 'fa-clapperboard', load: async () => (await import('../media/studio.js')).renderStudioSection },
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
  ['teams',   'work.teams'],
  ['compare', 'work.compare'],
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
