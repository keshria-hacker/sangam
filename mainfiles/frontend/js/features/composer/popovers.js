/**
 * Composer popovers — Mode / Tools / Tune (Sangam-native, Phase 2).
 *
 * Replaces the scattered pill controls with three intent-grouped popovers:
 * - Mode: Chat, Think, Agent, Research, Code, Image
 * - Tools: web search, memory recall, image gen, voice reply, documents, MCP, code tools
 * - Tune: reasoning effort, token cap, temperature, output style, streaming, context %
 */
import { t } from '../../shared/i18n.js';
import { syncScrollFade } from '../../shared/utils.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { OUTPUT_STYLE_OPTIONS } from '../../shared/settings_core.js';
import { getApiBaseUrl } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import {
  getReasoningEffort, setReasoningEffort, subscribeReasoningEffort,
  getMaxTokens, setMaxTokens, subscribeMaxTokens,
  getTemperature, setTemperature, subscribeTemperature, getAgentModeEnabled, setAgentModeEnabled,
  getThinkingDisplay, setThinkingDisplayPref,
  getWebSearchEnabled, setWebSearchEnabled, subscribeWebSearchEnabled,
  getSelectedModel, subscribeSelectedModel,
} from '../../core/state.js';
import { getModelReasoningEfforts, modelReasoningIsOff, modelSupportsChatTools, REASONING_EFFORT_LABELS } from '../models/models.js';
import { wireModelToolSelection } from './model_tool_selection.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';


export const MODES = [
  { id: 'chat',     label: 'Chat',     icon: 'fa-comment',            desc: 'Normal conversation' },
  { id: 'think',    label: 'Think',    icon: 'fa-brain',              desc: 'Enable the model’s adjustable reasoning' },
  { id: 'agent',    label: 'Agent',    icon: 'fa-robot',              desc: 'Uses tools to get things done' },
  { id: 'research', label: 'Research', icon: 'fa-magnifying-glass',   desc: 'Web research with citations' },
  { id: 'analyze',  label: 'Analyze',  icon: 'fa-chart-simple',      desc: 'Look closely at the facts, the reasons, and what is still unsure' },
  { id: 'code',     label: 'Code',     icon: 'fa-code',               desc: 'Opens the Code workspace (Work › Code) to run a coding task and review the result', tool: 'work.code' },
  { id: 'write',    label: 'Write',    icon: 'fa-file-lines',         desc: 'Opens Documents (Create › Documents) for drafting and revision', tool: 'create.documents' },
  { id: 'create',   label: 'Create',   icon: 'fa-palette',            desc: 'Opens the Create hub — documents, diagrams, images, voice, design, media and data', tool: 'create' },
  { id: 'image',    label: 'Image', icon: 'fa-image',          desc: 'Opens Create › Image to generate and edit images', tool: 'create.image' },
  { id: 'council',  label: 'Council (one model, three views)',  icon: 'fa-users', desc: 'One-off, not a team — the same model answers as Skeptic, Builder and Pragmatist over 3 rounds (about 9 calls, so slower and costlier than one reply), then votes; the agreed answer lands in this chat' },
];

let currentMode = 'chat';
// P19-PLAN: opt-in "Plan first" for Agent mode — the agent shows
// numbered steps for approval before changing anything. Session
// state like the mode itself; applies only while Agent mode is on.
let agentPlanFirst = false;
export function getAgentPlanFirst() { return agentPlanFirst; }
export function setAgentPlanFirst(value) { agentPlanFirst = Boolean(value); }
let tunePresetPrefix = null;
let pinnedSampling = {};
let skipModelTools = false;
let modelToolSelection = null;
let syncPinnedToolSelection;
// P3-40: the chat search-depth dial (Speed / Balanced / Deep) —
// the Tools popover's radio group writes here; chat.js reads it
// when web search is on. Balanced is the default (the route's
// default when no depth is sent).
let searchDepth = 'balanced';
const PROVIDER_TUNE_DEFAULTS = { tokens: 'auto', temperature: null, effort: 'none', sampling: {} };
const MAX_CHAT_REPLY_TOKENS = 128_000;
export const CHAT_CONTEXT_SAFETY_MARGIN = 256;
const SAMPLING_FIELDS = [
  { key: 'top_p', label: 'Nucleus sampling (top-p)', min: 0, max: 1, step: 'any' },
  { key: 'top_k', label: 'Token candidates (top-k)', min: 1, max: Number.MAX_SAFE_INTEGER, step: '1' },
  { key: 'frequency_penalty', label: 'Frequency penalty', min: -2, max: 2, step: 'any' },
  { key: 'presence_penalty', label: 'Presence penalty', min: -2, max: 2, step: 'any' },
  { key: 'repeat_penalty', label: 'Repetition penalty', min: 0, step: 'any', exclusiveMin: true },
];
const TUNE_HELP = [
  ['#tuneEffort, [data-tune="effort"]', 'Thinking depth', 'Higher settings can spend more time and tokens on difficult tasks. Auto uses the model’s default.'],
  ['#tuneTokens, [data-tune="tokens"]', 'Longest reply', 'Caps how much the model can write. A shorter cap leaves more room for input. Auto lets the provider choose.'],
  ['[data-tune="temperature"]', 'Creativity', 'Lower values favor more predictable wording. Higher values allow more variation. Auto uses the provider’s default.'],
  ['[data-sampling="top_p"]', 'Nucleus sampling', 'Lower values narrow the set of likely next words the model can choose from.'],
  ['[data-sampling="top_k"]', 'Token candidates', 'Limits how many likely next words the model can choose from at each step.'],
  ['[data-sampling="frequency_penalty"]', 'Frequency penalty', 'Higher values reduce repeated words in proportion to how often they have appeared.'],
  ['[data-sampling="presence_penalty"]', 'Presence penalty', 'Higher values steer the model toward words it has yet to use.'],
  ['[data-sampling="repeat_penalty"]', 'Repetition penalty', 'Higher values discourage the model from repeating recent wording.'],
  ['#tuneStyle, [data-tune="style"]', 'Output style', 'Asks for a tone or level of detail. Normal adds no style instruction.'],
  ['#tuneThinking', 'Thinking block', 'Controls how the app displays reasoning returned by the provider.'],
];
const outputStyleOptions = OUTPUT_STYLE_OPTIONS.map(({ v, l }) => `<option value="${v}">${l}</option>`).join('');

function focusFirstControl(panel) {
  const control = Array.from(panel.querySelectorAll('input:enabled, select:enabled, button:enabled, summary'))
    .find((element) => !element.classList.contains('popover-back') && element.getClientRects().length > 0);
  control?.focus();
}

function attachTuneHelp(panel) {
  const details = document.createElement('details');
  details.className = 'tune-help';
  const summary = document.createElement('summary');
  summary.textContent = 'About these settings';
  const list = document.createElement('dl');
  for (const [index, [selector, label, explanation]] of TUNE_HELP.entries()) {
    const control = panel.querySelector(selector);
    if (!control) continue;
    const term = document.createElement('dt');
    term.textContent = label;
    const description = document.createElement('dd');
    description.id = `${panel.id}-help-${index}`;
    description.textContent = explanation;
    control.setAttribute('aria-describedby', description.id);
    list.append(term, description);
  }
  details.append(summary, list);
  panel.append(details);
}

export function initTunePresetAccount(username) {
  const prefix = username ? `sangam:tuning:${encodeURIComponent(getApiBaseUrl())}:${encodeURIComponent(username)}:` : null;
  if (prefix !== tunePresetPrefix || !prefix) pinnedSampling = {};
  tunePresetPrefix = prefix;
}

export function getPinnedSampling() { return pinnedSampling; }

function validSamplingValue(value, { min, max = Infinity, step, exclusiveMin = false }) {
  return Number.isFinite(value) && (exclusiveMin ? value > min : value >= min)
    && value <= max && (step !== '1' || Number.isSafeInteger(value));
}

function reasoningAllowsSampling(model, effort) {
  const capabilities = model?.capabilities;
  if (!capabilities?.sampling_requires_reasoning_off) return true;
  return modelReasoningIsOff(model, effort);
}

export function canAdjustTemperature(model, effort) {
  return hasAdjustableParameter(model, 'temperature_adjustable') && reasoningAllowsSampling(model, effort);
}

function hasAdjustableParameter(model, key) {
  const advertised = model?.capabilities?.[key];
  const usesPublishedControls = model?.provider === 'openrouter' || model?.provider === 'mistral';
  return Boolean(model) && (usesPublishedControls ? advertised === true : advertised !== false);
}

function maximumReplyLimit(model) {
  const capabilities = model?.capabilities;
  const contextWindow = model?.context_window;
  const sharedWindow = capabilities?.separate_output_budget !== true
    && Number.isSafeInteger(contextWindow) && contextWindow > 0;
  const contextLimit = sharedWindow ? Math.max(0, contextWindow - CHAT_CONTEXT_SAFETY_MARGIN - 1) : MAX_CHAT_REPLY_TOKENS;
  return Math.min(capabilities?.max_output_tokens || MAX_CHAT_REPLY_TOKENS, MAX_CHAT_REPLY_TOKENS, contextLimit);
}

export function replyLimitForModel(model, selected) {
  const limit = Number(selected);
  return hasAdjustableParameter(model, 'max_tokens_adjustable') && Number.isSafeInteger(limit)
    && limit > 0 && limit <= maximumReplyLimit(model)
    ? limit : null;
}

function samplingFieldForModel(field, model, effort, temperature) {
  const capabilities = model?.capabilities;
  if (field.key === 'top_p' && Number.isFinite(capabilities?.thinking_top_p_min)
    && !modelReasoningIsOff(model, effort)) {
    return { ...field, min: capabilities.thinking_top_p_min };
  }
  if (!Array.isArray(capabilities?.sampling_parameters) || !capabilities.sampling_parameters.includes(field.key)
      || !reasoningAllowsSampling(model, effort)) return null;
  return field.key === 'top_p' && capabilities.greedy_requires_full_top_p && temperature === 0
    ? { ...field, min: 1, hint: 'Top-p must be 1 at temperature 0.' } : field;
}

export function samplingForModel(model, sampling, effort, temperature) {
  const values = {};
  for (const field of SAMPLING_FIELDS) {
    const constraint = samplingFieldForModel(field, model, effort, temperature);
    if (constraint && validSamplingValue(sampling?.[field.key], constraint)) values[field.key] = sampling[field.key];
  }
  return values;
}

function samplingMarkup() {
  return SAMPLING_FIELDS.map(({ key, label, min, max, step }) => `
    <label class="tune-row" hidden>${label}
      <input type="number" min="${min}" ${max === undefined ? '' : `max="${max}"`} step="${step}" placeholder="Auto" data-sampling="${key}">
    </label>`).join('');
}

function wireSampling(root, { getModel, getEffort, getTemperature, read, apply, signal }) {
  const fields = [...root.querySelectorAll('[data-sampling]')];
  const topP = root.querySelector('[data-sampling="top_p"]');
  const topPDescription = document.getElementById(topP?.getAttribute('aria-describedby'));
  const topPHelp = topPDescription?.textContent;
  const getConstraint = (input) => samplingFieldForModel(
    SAMPLING_FIELDS.find(({ key }) => key === input.dataset.sampling), getModel(), getEffort(), getTemperature(),
  );
  const sync = () => {
    const values = read();
    for (const field of fields) {
      const constraint = getConstraint(field);
      field.disabled = !constraint;
      field.closest('.tune-row').hidden = field.disabled;
      if (constraint) field.min = String(constraint.min);
      field.placeholder = constraint?.hint ? 'Auto (1)' : 'Auto';
      if (field === topP && topPDescription) {
        topPDescription.textContent = constraint?.hint ? `${topPHelp} ${constraint.hint}` : topPHelp;
      }
      const value = values[field.dataset.sampling];
      field.value = constraint && validSamplingValue(value, constraint) ? value : '';
    }
  };
  for (const field of fields) {
    const key = field.dataset.sampling;
    field.addEventListener('input', () => {
      const constraint = getConstraint(field);
      if (!constraint || field.disabled || !field.validity.valid) return;
      if (field.value !== '' && !validSamplingValue(field.valueAsNumber, constraint)) return;
      const values = { ...read() };
      if (field.value === '') delete values[key];
      else values[key] = field.valueAsNumber;
      apply(values);
    }, { signal });
    field.addEventListener('change', sync, { signal });
  }
  return sync;
}

export function validatedTuneValues(value) {
  if (!value || typeof value !== 'object') return null;
  const { tokens, temperature, effort, style } = value;
  const validTokens = tokens === 'auto' || (typeof tokens === 'string' && /^\d{1,6}$/.test(tokens)
    && Number(tokens) > 0 && Number(tokens) <= MAX_CHAT_REPLY_TOKENS);
  const validTemperature = temperature === null || (Number.isFinite(temperature) && temperature >= 0 && temperature <= 2);
  if (!validTokens || !validTemperature
    || (effort !== 'none' && !REASONING_EFFORT_LABELS.has(effort))
    || !OUTPUT_STYLE_OPTIONS.some(({ v }) => v === style)) return null;
  const sampling = Object.fromEntries(SAMPLING_FIELDS
    .filter((field) => validSamplingValue(value.sampling?.[field.key], field))
    .map(({ key }) => [key, value.sampling[key]]));
  return { tokens, temperature, effort, style, sampling };
}

function syncEffortControl(select, model, selected, disabled = false) {
  const levels = getModelReasoningEfforts(model);
  select.replaceChildren(new Option('Auto', 'none'),
    ...levels.map((level) => new Option(REASONING_EFFORT_LABELS.get(level), level)));
  select.value = levels.includes(selected) ? selected : 'none';
  select.disabled = !levels.length || disabled;
  select.closest('.tune-row').hidden = !levels.length;
  const hint = select.closest('.composer-popover').querySelector('[data-reasoning-hint]');
  hint.hidden = Boolean(levels.length || disabled);
}

function temperatureMarkup(id) {
  return `<div class="tune-row"><label for="${id}">Creativity (temperature)</label>
    <span class="tune-temp">
      <span data-tune-temperature-value aria-hidden="true"></span>
      <input type="range" id="${id}" min="0" max="2" step="0.1" data-tune="temperature">
      <label><input type="checkbox" data-tune-temperature-auto aria-label="Use provider temperature"> Auto</label>
    </span>
    <span class="settings-hint tune-temperature-unavailable" data-temperature-unavailable hidden>Provider default</span>
  </div>`;
}

function wireTemperature(root, { read, apply, getModel, getEffort, disabled = false, signal }) {
  const slider = root.querySelector('[data-tune="temperature"]');
  const automatic = root.querySelector('[data-tune-temperature-auto]');
  const label = root.querySelector('[data-tune-temperature-value]');
  const controls = slider.closest('.tune-temp');
  const unavailable = root.querySelector('[data-temperature-unavailable]');
  const sync = () => {
    const value = read();
    const model = getModel();
    const supported = canAdjustTemperature(model, getEffort());
    controls.hidden = !supported;
    unavailable.hidden = supported;
    unavailable.textContent = model?.provider === 'openrouter' && model.capabilities?.temperature_adjustable == null
      ? 'Temperature support is unavailable in the catalog.'
      : model?.capabilities?.sampling_requires_reasoning_off
        ? 'Available with Thinking depth set to Off.' : 'Provider default';
    automatic.checked = value === null;
    automatic.disabled = disabled || !supported;
    slider.disabled = disabled || !supported || automatic.checked;
    slider.value = value ?? 0.7;
    label.textContent = value === null ? '' : value.toFixed(1);
  };
  slider.addEventListener('input', () => {
    apply(Number(slider.value));
    sync();
  }, { signal });
  automatic.addEventListener('change', () => {
    apply(automatic.checked ? null : Number(slider.value));
    sync();
  }, { signal });
  return sync;
}

const reasoningHint = '<p class="settings-hint tune-hint" data-reasoning-hint hidden>This model has no adjustable reasoning setting.</p>';
// REF-4 (M-P33): reset the per-turn values to the Settings defaults they
// shadow — not the provider defaults (automatic temperature). Thinking
// display and output style are settings themselves, not per-turn
// shadows, so the reset leaves them alone.
const tuneResetButton = '<button type="button" class="btn-secondary btn-sm tune-reset" data-tune-reset>Reset to defaults</button>';
const replyLimitUnavailable = '<span class="settings-hint" data-reply-limit-unavailable hidden>Provider sets the limit</span>';
const modelOutputLimit = '<span class="settings-hint" data-model-output-limit hidden></span>';

/**
 * REF-4 (M-P33): which per-turn Tune values differ from the Settings
 * defaults they shadow. Temperature and max tokens have settings defaults
 * (defaultTemperature / defaultMaxTokens, applied to the composer at
 * startup); thinking display is the shared showThinking setting since
 * D-REF-12, so it cannot diverge; effort and sampling have no settings
 * default. A null temperature means "provider default" (Automatic),
 * which differs from a numeric settings default.
 */
function tuneDivergences({ tokens, temperature }) {
  const diffs = [];
  const defTemp = getSetting('defaultTemperature');
  if (typeof defTemp === 'number' && temperature !== defTemp) {
    diffs.push(temperature === null
      ? `temperature automatic (default ${defTemp})`
      : `temperature ${temperature} (default ${defTemp})`);
  }
  const defTokens = getSetting('defaultMaxTokens') || 'auto';
  if (String(tokens) !== String(defTokens)) {
    const fmt = (v) => (v === 'auto' ? 'Auto' : String(v));
    diffs.push(`longest reply ${fmt(tokens)} (default ${fmt(defTokens)})`);
  }
  return diffs;
}

function tuneDivergenceText(values) {
  const diffs = tuneDivergences(values);
  return diffs.length ? `Differs from Settings defaults: ${diffs.join('; ')}.` : '';
}

function syncReplyLimit(control, model, selected, disabled = false) {
  const providerMaximum = model?.capabilities?.max_output_tokens;
  const maximum = maximumReplyLimit(model);
  const unavailable = !hasAdjustableParameter(model, 'max_tokens_adjustable') || maximum === 0;
  const limit = replyLimitForModel(model, selected);
  control.hidden = unavailable;
  control.disabled = unavailable || disabled;
  const row = control.closest('.tune-row');
  const unavailableNote = row.querySelector('[data-reply-limit-unavailable]');
  unavailableNote.hidden = !unavailable;
  unavailableNote.textContent = maximum === 0 ? 'The context window leaves no room for a reply limit'
    : model?.provider === 'openrouter' && model.capabilities?.max_tokens_adjustable == null
      ? 'Reply limit support is unavailable in the catalog.' : 'Provider sets the limit';
  const note = row.querySelector('[data-model-output-limit]');
  const limitedByContext = maximum < Math.min(providerMaximum || MAX_CHAT_REPLY_TOKENS, MAX_CHAT_REPLY_TOKENS);
  note.hidden = (!providerMaximum && !limitedByContext) || unavailable;
  const modelMaximumLabel = model?.provider === 'openrouter' ? 'Listed provider maximum' : 'Model maximum';
  const label = limitedByContext ? 'Maximum within context'
    : providerMaximum > maximum ? 'Sangam maximum' : modelMaximumLabel;
  note.textContent = `${label}: ${maximum.toLocaleString()} tokens`;
  if (control.tagName === 'SELECT') {
    control.querySelector('[data-catalog-maximum]')?.remove();
    if (!note.hidden && !Array.from(control.options).some((option) => option.value === String(maximum))) {
      const maxOption = new Option(`${maximum.toLocaleString()} (maximum)`, String(maximum));
      maxOption.dataset.catalogMaximum = '';
      control.add(maxOption);
    }
    const value = limit ? String(limit) : 'auto';
    if (limit && !Array.from(control.options).some((option) => option.value === value)) {
      control.add(new Option(limit.toLocaleString(), value));
    }
    for (const option of control.options) {
      option.disabled = option.value !== 'auto' && !replyLimitForModel(model, option.value);
    }
    control.value = value;
  } else {
    control.max = String(maximum);
    control.value = limit ?? '';
  }
}

function validTunePreset(preset) {
  return typeof preset?.name === 'string' && preset.name.length > 0 && preset.name.length <= 40
    && Boolean(validatedTuneValues(preset));
}

function tunePresetsMarkup(pinned = false) {
  if (!tunePresetPrefix) return '';
  return `<details class="tune-presets">
    <summary>Saved presets</summary>
    <p class="settings-hint">Saved in this browser for this account.</p>
    <form>
      <label>Preset name
        <input data-preset-name ${pinned ? 'id="tunePresetName"' : ''} class="provider-key-input" maxlength="40" required>
      </label>
      <button type="submit" class="btn-secondary btn-sm">Save current</button>
    </form>
    <div>
      <label>Saved preset <select data-preset-picker ${pinned ? 'id="tunePresetPicker"' : ''}></select></label>
      <button type="button" class="btn-secondary btn-sm" data-preset-apply disabled>Apply</button>
      <button type="button" class="btn-secondary btn-sm" data-preset-remove disabled>Remove</button>
    </div>
    <p class="settings-hint" role="status"></p>
  </details>`;
}

function wireTunePresets(popover, { read, applyValues }) {
  const panel = popover.querySelector('.tune-presets');
  if (!panel || !tunePresetPrefix) return;
  const prefix = tunePresetPrefix;
  const nameField = panel.querySelector('[data-preset-name]');
  const picker = panel.querySelector('[data-preset-picker]');
  const status = panel.querySelector('[role="status"]');
  const apply = panel.querySelector('[data-preset-apply]');
  const remove = panel.querySelector('[data-preset-remove]');
  const updateActions = () => {
    apply.disabled = remove.disabled = !picker.value;
    // FIX39-C: disabled Apply/Remove said nothing about why.
    const why = picker.value ? '' : 'Choose a saved preset first';
    apply.title = why; remove.title = why;
  };
  const refresh = (selected = picker.value) => {
    picker.replaceChildren(new Option('Choose a preset', ''));
    for (const key of Object.keys(localStorage).filter((entry) => entry.startsWith(prefix)).sort()) {
      try {
        const preset = JSON.parse(localStorage.getItem(key));
        if (validTunePreset(preset)) picker.add(new Option(preset.name, key));
      } catch { /* A malformed entry is skipped. */ }
    }
    picker.value = selected;
    updateActions();
  };
  const handle = (action) => {
    try { action(); }
    catch { status.textContent = 'Browser storage is unavailable.'; }
  };
  handle(refresh);
  panel.addEventListener('toggle', () => { if (panel.open) handle(refresh); });
  picker.addEventListener('change', updateActions);
  panel.querySelector('form').addEventListener('submit', (event) => {
    event.preventDefault();
    handle(() => {
      const name = nameField.value.trim();
      const key = `${prefix}${encodeURIComponent(name.toLowerCase())}`;
      const preset = { ...read(), name };
      if (!validTunePreset(preset)) { status.textContent = 'Enter a name and choose valid tuning values.'; return; }
      if (localStorage.getItem(key) !== null) { status.textContent = 'A preset already uses this name.'; return; }
      if (Object.keys(localStorage).filter((entry) => entry.startsWith(prefix)).length >= 12) {
        status.textContent = 'Remove a preset before saving another.';
        return;
      }
      localStorage.setItem(key, JSON.stringify(preset));
      nameField.value = '';
      refresh(key);
      status.textContent = `Saved ${name}.`;
    });
  });
  apply.addEventListener('click', () => handle(() => {
    if (!picker.value.startsWith(prefix)) return;
    const preset = JSON.parse(localStorage.getItem(picker.value));
    if (!validTunePreset(preset)) { refresh(); status.textContent = 'This preset is unavailable.'; return; }
    applyValues(preset);
    status.textContent = `Applied ${preset.name}.`;
  }));
  remove.addEventListener('click', () => handle(() => {
    if (!picker.value.startsWith(prefix)) return;
    localStorage.removeItem(picker.value);
    refresh('');
    picker.focus();
    status.textContent = 'Preset removed.';
  }));
}

export function wireWorkspaceTune(root, getModel, signal, { initialValues, onChange = () => {} } = {}) {
  if (!root) return null;
  const panelId = `${root.closest('.tool-tab-body').id}-tune`;
  root.innerHTML = `
    <button type="button" class="pill-control" aria-expanded="false" aria-controls="${panelId}">Tune</button>
    <div id="${panelId}" class="composer-popover workspace-tune-panel" role="group" aria-label="Generation tuning" hidden>
      <label class="tune-row" data-workspace-reasoning>Thinking depth (reasoning effort)
        <select data-tune="effort"></select>
      </label>
      ${reasoningHint}
      <div class="tune-row"><label for="${panelId}-tokens">Longest reply (max tokens)</label>
        <input id="${panelId}-tokens" type="number" min="1" max="${MAX_CHAT_REPLY_TOKENS}" step="1" placeholder="Auto" data-tune="tokens">
        ${replyLimitUnavailable}${modelOutputLimit}
      </div>
      ${temperatureMarkup(`${panelId}-temperature`)}
      ${samplingMarkup()}
      <label class="tune-row">Output style
        <select data-tune="style">
          ${outputStyleOptions}
        </select>
      </label>
      <p class="settings-hint" data-tune-divergence role="status" hidden></p>
      ${tuneResetButton}
      ${tunePresetsMarkup()}
    </div>`;
  const button = root.firstElementChild;
  const panel = button.nextElementSibling;
  const setOpen = (open) => {
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
  };
  attachTuneHelp(panel);
  button.addEventListener('click', (event) => {
    setOpen(panel.hidden);
    if (!panel.hidden && event.detail === 0) focusFirstControl(panel);
  }, { signal });
  const fields = Object.fromEntries([...root.querySelectorAll('[data-tune]')].map((field) => [field.dataset.tune, field]));
  let values = validatedTuneValues(initialValues) || { tokens: 'auto', temperature: getTemperature(), effort: getReasoningEffort(),
    style: getSetting('outputStyle') || 'normal', sampling: {} };
  const sync = () => {
    syncModel();
    fields.style.value = values.style;
    updateDivergence();
  };
  const setValues = (next) => {
    values = next;
    onChange(values);
    updateDivergence();
  };
  const updateDivergence = () => {
    const el = root.querySelector('[data-tune-divergence]');
    if (!el) return;
    const text = tuneDivergenceText(values);
    el.textContent = text;
    el.hidden = !text;
  };
  const syncModel = () => {
    const model = getModel();
    syncEffortControl(fields.effort, model, values.effort);
    syncReplyLimit(fields.tokens, model, values.tokens);
    syncTemperature();
    syncSampling();
  };
  const syncTemperature = wireTemperature(root, {
    read: () => values.temperature,
    apply(temperature) {
      setValues({ ...values, temperature });
      syncSampling();
    },
    signal,
    getModel, getEffort: () => values.effort,
  });
  const syncSampling = wireSampling(root, {
    getModel, getEffort: () => values.effort, getTemperature: () => values.temperature, read: () => values.sampling,
    apply: (sampling) => setValues({ ...values, sampling }), signal,
  });
  root.querySelector('[data-tune-reset]').addEventListener('click', () => {
    // REF-4 (M-P33): back to the Settings defaults, not the provider
    // defaults. Style is a per-tab override and is left alone.
    const defTemp = getSetting('defaultTemperature');
    setValues({
      ...values,
      tokens: getSetting('defaultMaxTokens') || 'auto',
      temperature: typeof defTemp === 'number' ? defTemp : PROVIDER_TUNE_DEFAULTS.temperature,
      effort: PROVIDER_TUNE_DEFAULTS.effort,
      sampling: {},
    });
    sync();
  }, { signal });
  fields.tokens.addEventListener('input', () => {
    if (!fields.tokens.validity.valid) return;
    const tokens = fields.tokens.value ? String(Number(fields.tokens.value)) : 'auto';
    setValues({ ...values, tokens });
  }, { signal });
  fields.tokens.addEventListener('change', () => {
    syncReplyLimit(fields.tokens, getModel(), values.tokens);
  }, { signal });
  fields.effort.addEventListener('change', () => {
    setValues({ ...values, effort: fields.effort.value });
    syncTemperature();
    syncSampling();
  }, { signal });
  fields.style.addEventListener('change', () => setValues({ ...values, style: fields.style.value }), { signal });
  root.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || panel.hidden) return;
    event.stopPropagation();
    setOpen(false);
    button.focus();
  }, { signal });
  document.addEventListener('pointerdown', (event) => {
    if (!panel.hidden && !root.contains(event.target)) setOpen(false);
  }, { signal });
  wireTunePresets(root, {
    read: () => values,
    applyValues(preset) {
      setValues(validatedTuneValues(preset));
      sync();
    },
  });
  sync();
  return {
    syncModel,
    applyThinkPreset() {
      const effort = thinkEffort(getModelReasoningEfforts(getModel()), values.effort);
      if (!effort || effort === values.effort) return;
      setValues({ ...values, effort });
      syncModel();
    },
    // P7-6 mode dial: Fast drops reasoning effort to off/lowest,
    // Heavy raises it to the model's highest. Only efforts the
    // selected model actually offers are ever set.
    applyModePreset(mode) {
      const efforts = getModelReasoningEfforts(getModel());
      if (!efforts.length) return;
      let effort = null;
      if (mode === 'fast') {
        effort = efforts.includes('off') ? 'off'
          : efforts.find((entry) => entry !== 'off') || null;
      } else if (mode === 'heavy') {
        effort = [...efforts].reverse().find((entry) => entry !== 'off') || null;
      } else if (mode === 'think') {
        effort = thinkEffort(efforts, values.effort);
      }
      if (!effort || effort === values.effort) return;
      setValues({ ...values, effort });
      syncModel();
    },
    open() {
      setOpen(true);
      button.focus();
    },
    read: () => values,
  };
}

export function getMode() { return currentMode; }

export function isChatPreset(mode) {
  // P7-6 mode dial: Fast/Heavy join Chat/Think/Analyze/Research.
  // With an Auto model selected they also bias routing (fast ->
  // fastest recorded, heavy -> reasoning+tools capable); with a
  // concrete model they set reasoning effort via the Tune preset.
  return mode === 'chat' || mode === 'fast' || mode === 'think'
    || mode === 'heavy' || mode === 'analyze' || mode === 'research';
}

export function modeUnavailableReason(mode, model = getSelectedModel()) {
  if ((mode === 'think' || mode === 'heavy')
      && !getModelReasoningEfforts(model).some((effort) => effort !== 'off')) {
    return 'Choose a model with adjustable reasoning.';
  }
  if (mode === 'research' && getSetting('webSearchEnabled') === false) {
    return 'Enable web search in Research settings.';
  }
  if (mode === 'agent' || mode === 'council') {
    // SG-0045: Agent/Council are tool-using modes, so they need a model
    // that supports tool calling — the same check normal Chat uses for
    // model tools (modelSupportsChatTools), not just "any model exists".
    if (!model) return 'Choose an available model first.';
    if (!modelSupportsChatTools(model, getReasoningEffort())) {
      if (model?.capabilities?.chat_tools_requires_reasoning_off
        && !modelReasoningIsOff(model, getReasoningEffort())) {
        return 'Set Thinking depth to Off to use Agent mode.';
      }
      return 'Choose a model that supports tool calling.';
    }
  }
  return '';
}

function thinkEffort(efforts, current) {
  if (efforts.includes(current) && current !== 'off') return current;
  return efforts.includes('medium') ? 'medium' : efforts.find((effort) => effort !== 'off');
}

export function setMode(mode) {
  const selection = MODES.find((entry) => entry.id === mode);
  if (!selection || modeUnavailableReason(mode)) return;
  if (selection.tool) return import('../tabs/tabs.js').then(({ openToolTab }) => openToolTab(selection.tool));
  const efforts = getModelReasoningEfforts(getSelectedModel());
  currentMode = mode;
  // Map modes to underlying state
  setAgentModeEnabled(mode === 'agent');
  resetMessageTools({ preserveModelTools: true });
  if (mode === 'think') {
    const effort = thinkEffort(efforts, getReasoningEffort());
    if (effort) setReasoningEffort(effort);
  }
  document.dispatchEvent(new CustomEvent('sangam:mode-changed', { detail: { mode } }));
  renderModeButton();
}

// RQ-B: plain guidance shown outside More while a mode is on —
// /analyze used to vanish into a dot, with nothing saying what
// happened or how to turn it off.
export const MODE_GUIDANCE = {
  analyze: 'Analyze is on — type what to look closely at, then Send. Type /chat to turn it off.',
  think: 'Think is on — replies reason more first. Type /chat to turn it off.',
  research: 'Research is on — replies search the web and cite sources. Type /chat to turn it off.',
  fast: 'Fast is on — quicker, shorter replies. Type /chat to turn it off.',
  heavy: 'Heavy is on — the strongest, slowest replies. Type /chat to turn it off.',
  agent: 'Agent is on — Sangam can use tools for your next message. Type /chat to turn it off.',
  council: 'Council is on — one model, three views, slower and costlier. Type /chat to turn it off.',
};

function renderModeButton() {
  const btn = document.getElementById('modeBtn');
  const m = MODES.find((x) => x.id === currentMode);
  if (btn && m) {
    btn.innerHTML = `<i class="fa-solid ${m.icon}" aria-hidden="true"></i><span>${m.label}</span><i class="fa-solid fa-chevron-down" aria-hidden="true"></i>`;
    btn.dataset.mode = currentMode;
  }
  const status = document.getElementById('modeStatus');
  if (status) {
    status.textContent = MODE_GUIDANCE[currentMode] || '';
    status.hidden = !status.textContent;
  }
}

function webSearchAvailable() {
  return getSetting('webSearchEnabled') !== false && !getAgentModeEnabled() && getMode() !== 'council';
}

export function resetMessageTools({ preserveModelTools = false } = {}) {
  setWebSearchEnabled(getMode() === 'research' && webSearchAvailable());
  if (!preserveModelTools) {
    skipModelTools = false;
    // P51B113-C: the hidden Tools checkbox stayed checked, so the
    // More dot kept claiming an option was on after it reset.
    const skipBox = document.querySelector('[data-skip-model-tools]');
    if (skipBox) skipBox.checked = false;
    modelToolSelection = null;
  }
  const panel = document.getElementById('toolsPopover');
  const webToggle = panel?.querySelector('[data-tool="web_search"]');
  if (webToggle) webToggle.checked = isToolEnabled('web_search');
  syncPinnedToolSelection?.();
}

export function getModelToolsSkipped() { return skipModelTools; }
// P3-40: the chat search-depth dial value (speed / balanced / deep).
export function getSearchDepth() { return searchDepth; }
export function setSearchDepth(value) {
  if (['speed', 'balanced', 'deep'].includes(value)) searchDepth = value;
}
export function getModelToolSelection() { return modelToolSelection; }
export function setModelToolSelection(selection) {
  modelToolSelection = selection;
  syncPinnedToolSelection?.();
}
export function syncPinnedToolControl() { syncPinnedToolSelection?.(); }
export function isToolEnabled(id) {
  if (id === 'skip_model_tools') return modelToolsAvailable() && skipModelTools;
  return id === 'web_search' && webSearchAvailable() && getWebSearchEnabled();
}
function modelToolsAvailable() {
  return modelSupportsChatTools(getSelectedModel(), getReasoningEffort()) && !getAgentModeEnabled() && getMode() !== 'council'
    && !document.getElementById('composer')?.hasAttribute('data-project-tools-disabled');
}
export function setToolEnabled(id, on) {
  if (id === 'skip_model_tools') {
    skipModelTools = Boolean(on);
    syncPinnedToolSelection?.();
    return modelToolsAvailable();
  }
  if (id !== 'web_search' || !webSearchAvailable()) return false;
  setWebSearchEnabled(on);
  return true;
}

function renderToolsButton() {
  const btn = document.getElementById('toolsBtn');
  if (btn) {
    // REF-13 (M-P26/C6): web search is one-shot, so the composer strip says so
    // while it is on — "Web once" is the persistent indicator, and the title
    // states the one-shot rule in plain language. The "Tools · Web" prefix is
    // kept so existing checks for the enabled state still match.
    const webOn = isToolEnabled('web_search');
    btn.dataset.webOn = String(webOn); // P51B113-C: More dot truth
    btn.innerHTML = `<i class="fa-solid fa-wrench" aria-hidden="true"></i><span>Tools${webOn ? ' · Web once' : ''}</span><i class="fa-solid fa-chevron-down" aria-hidden="true"></i>`;
    btn.title = webOn
      ? 'Web search is on for the next reply only. It turns off after that reply — open Tools to turn it on again.'
      : 'Tools for the next reply. Web search is one-shot: it applies to the next reply only, then turns off.';
  }
}

// FIX21-CHAT: Mode/Tools/Tune open as a drill-in sheet over the
// More menu (desktop), so each carries a Back row to the menu list;
// Escape already did this for keyboards. Hidden on phones, where
// the sub-popovers still expand in flow (owner: mobile okay).
const popoverBackRow = (btnId, label) => `
        <button type="button" class="popover-back" data-popover-back="${btnId}"
          aria-label="Back to More options">
          <i class="fa-solid fa-arrow-left" aria-hidden="true"></i><span>${label}</span>
        </button>`;

const syncFade = (pop) => syncScrollFade(pop);

function closeAllPopovers() {
  popOverlayHistory(closeSubPopoverForBack);
  document.querySelectorAll('#modePopover, #toolsPopover, #tunePopover').forEach((p) => p.classList.add('hidden'));
  document.getElementById('modeBtn')?.setAttribute('aria-expanded', 'false');
  document.getElementById('tuneBtn')?.setAttribute('aria-expanded', 'false');
  document.getElementById('toolsBtn')?.setAttribute('aria-expanded', 'false');
}
// RP-E: Mode/Tools/Tune are the top overlay inside More, so phone
// Back closes only the sub-popover (like Escape) and keeps More
// open; before, Back closed both layers at once.
function closeSubPopoverForBack() {
  const open = document.querySelector('.composer-popover:not(.hidden)');
  const btnId = { modePopover: 'modeBtn', toolsPopover: 'toolsBtn',
    tunePopover: 'tuneBtn' }[open?.id];
  closeAllPopovers();
  if (btnId) document.getElementById(btnId)?.focus({ preventScroll: true });
}
export function closeComposerPopovers() { closeAllPopovers(); }

export function initPopovers() {
  renderModeButton();
  renderToolsButton();
  subscribeWebSearchEnabled(renderToolsButton);
  // Phase 1 remainder: one click from chat to Runs, so a
  // user can start in chat, invoke a capability, and monitor its run
  // without hunting through the tab picker.
  document.getElementById('runsBtn')?.addEventListener('click', async () => {
    const { openToolTab } = await import('../tabs/tabs.js');
    openToolTab('runs');
  });
  let webSearchSetting = getSetting('webSearchEnabled');
  document.addEventListener('sangam:settings-changed', (event) => {
    if (event.detail?.key !== 'webSearchEnabled' && event.detail?.key !== '*') return;
    const next = getSetting('webSearchEnabled');
    if (next === webSearchSetting) return;
    webSearchSetting = next;
    if (getMode() === 'research' && modeUnavailableReason('research')) setMode('chat');
    else resetMessageTools({ preserveModelTools: true });
    renderToolsButton();
    closeAllPopovers();
  });

  // Mode popover
  const modeBtn = document.getElementById('modeBtn');
  const modePop = document.getElementById('modePopover');
  let syncPinnedTemperature;
  let syncPinnedReplyLimit;
  let syncPinnedSampling;
  subscribeSelectedModel((model) => {
    if (getMode() === 'think') {
      if (modeUnavailableReason('think', model)) setMode('chat');
      else if (getReasoningEffort() === 'off' || !getModelReasoningEfforts(model).includes(getReasoningEffort())) setMode('think');
    }
    // SG-0045: like Think above, Agent/Council fall back to Chat when the
    // new model cannot call tools — the mode must not survive a model change.
    if ((getMode() === 'agent' || getMode() === 'council')
      && modeUnavailableReason(getMode(), model)) setMode('chat');
    if (modePop && !modePop.classList.contains('hidden')) {
      const restoreFocus = modePop.contains(document.activeElement);
      closeAllPopovers();
      if (restoreFocus) modeBtn.focus();
    }
    const effort = document.getElementById('tuneEffort');
    if (effort) {
      syncEffortControl(effort, model, getReasoningEffort(), getAgentModeEnabled() || getMode() === 'council');
    }
    syncPinnedTemperature?.();
    syncPinnedReplyLimit?.();
    syncPinnedSampling?.();
  });
  modeBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    const wasHidden = modePop.classList.contains('hidden');
    closeAllPopovers();
    if (wasHidden) {
      modePop.innerHTML = popoverBackRow('modeBtn', 'Mode') + MODES.map((m) => {
        const unavailable = modeUnavailableReason(m.id);
        return `
        <button type="button" class="popover-option${m.id === currentMode ? ' selected' : ''}" data-mode="${m.id}" aria-pressed="${m.id === currentMode}" aria-disabled="${Boolean(unavailable)}">
          <i class="fa-solid ${m.icon}" aria-hidden="true"></i>
          <span><strong>${m.label}</strong><small>${unavailable || m.desc}</small></span>
          ${m.id === currentMode ? '<i class="fa-solid fa-check" aria-hidden="true"></i>' : ''}
        </button>`;
      }).join('') + `
        <label class="popover-check">
          <input type="checkbox" data-agent-plan-first aria-label="Plan first" aria-describedby="planFirstHint"${agentPlanFirst ? ' checked' : ''}>
          <i class="fa-solid fa-list-check" aria-hidden="true"></i>
          <span><strong>Plan first</strong><small id="planFirstHint">In Agent mode, show the steps for your approval before changing anything.</small></span>
        </label>`;
      modePop.querySelector('[data-agent-plan-first]')?.addEventListener('change', (event) => {
        setAgentPlanFirst(event.target.checked);
      });
      modePop.classList.remove('hidden');
      pushOverlayHistory(closeSubPopoverForBack);
      syncFade(modePop);
      modeBtn.setAttribute('aria-expanded', 'true');
      if (e.detail === 0) {
        const selected = modePop.querySelector('.selected[aria-disabled="false"]');
        if (selected) selected.focus();
        else focusFirstControl(modePop);
      }
      modePop.querySelectorAll('[data-mode]').forEach((b) => {
        b.addEventListener('click', async () => {
          if (modeUnavailableReason(b.dataset.mode)) return;
          const ownedFocus = modePop.contains(document.activeElement);
          closeAllPopovers();
          if (ownedFocus) modeBtn.focus();
          try { await setMode(b.dataset.mode); }
          catch { showToast({ type: 'error', title: 'Could not open the selected workspace', message: 'Try again in a moment. Your message is kept.' }); }
        });
      });
    }
  });

  // P6-B: arrows move between mode options, like the model dropdown
  // and the chat-item menu. Focus only — Enter/Space still activates
  // (the options are aria-pressed toggle buttons, Tab also works).
  for (const pop of [modePop, document.getElementById('toolsPopover'), document.getElementById('tunePopover')]) {
    pop?.addEventListener('scroll', () => syncFade(pop), { passive: true });
  }
  modePop?.addEventListener('keydown', (e) => {
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(e.key)) return;
    const options = [...modePop.querySelectorAll('.popover-option')];
    if (!options.length) return;
    e.preventDefault();
    const index = options.indexOf(document.activeElement);
    const next = e.key === 'Home' ? 0
      : e.key === 'End' ? options.length - 1
      : (index + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length;
    options[next].focus();
  });

  // Tools popover
  const toolsBtn = document.getElementById('toolsBtn');
  const toolsPop = document.getElementById('toolsPopover');
  toolsBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    const wasHidden = toolsPop.classList.contains('hidden');
    closeAllPopovers();
    if (wasHidden) {
      const allowed = webSearchAvailable();
      const description = allowed ? 'One-shot: searches the web for the next Chat reply only, then turns off.'
        : getSetting('webSearchEnabled') === false ? 'Enable web search in Research settings.'
          : 'This mode uses its own tools.';
      toolsPop.innerHTML = popoverBackRow('toolsBtn', 'Tools') + `
        <label class="popover-check">
          <input type="checkbox" data-tool="web_search" aria-label="Web search" aria-describedby="webSearchHint"${isToolEnabled('web_search') ? ' checked' : ''}${allowed ? '' : ' disabled'}>
          <i class="fa-solid fa-globe" aria-hidden="true"></i>
          <span><strong>Web search</strong><small id="webSearchHint">${description}</small></span>
        </label>
        <fieldset data-search-depth-fieldset>
          <legend>Search depth</legend>
          <label><input type="radio" name="search-depth" value="speed"${searchDepth === 'speed' ? ' checked' : ''}> Speed</label>
          <label><input type="radio" name="search-depth" value="balanced"${searchDepth === 'balanced' ? ' checked' : ''}> Balanced</label>
          <label><input type="radio" name="search-depth" value="deep"${searchDepth === 'deep' ? ' checked' : ''}> Deep</label>
          <span class="settings-hint">Speed keeps 3 results, Balanced 5, Deep 8 per search.</span>
        </fieldset>
        <label class="popover-check" data-skip-model-tools-label>
          <input type="checkbox" data-skip-model-tools aria-label="Skip model tools for next reply">
          <span><strong>Skip model tools for next reply</strong><small>Web search has its own switch.</small></span>
        </label>
        <div data-model-tool-selection hidden></div>
        <p class="settings-hint" data-thinking-tool-hint hidden>Set Thinking depth to Off in Tune to use model tools.</p>`;
      toolsPop.classList.remove('hidden');
      pushOverlayHistory(closeSubPopoverForBack);
      syncFade(toolsPop);
      toolsBtn.setAttribute('aria-expanded', 'true');
      const skip = toolsPop.querySelector('[data-skip-model-tools]');
      const hint = toolsPop.querySelector('[data-thinking-tool-hint]');
      const syncSelection = wireModelToolSelection(toolsPop.querySelector('[data-model-tool-selection]'), {
        read: getModelToolSelection,
        write: (selection) => { modelToolSelection = selection; },
        model: getSelectedModel,
        available: modelToolsAvailable,
        skipped: getModelToolsSkipped,
        focusFallback: () => skip.disabled ? toolsBtn : skip,
      });
      syncPinnedToolSelection = () => {
        if (toolsPop.classList.contains('hidden')) return;
        const available = modelToolsAvailable();
        if (!available && document.activeElement === skip) toolsBtn.focus();
        skip.parentElement.hidden = !available;
        skip.disabled = !available;
        skip.checked = skipModelTools;
        const model = getSelectedModel();
        hint.hidden = available || !model?.capabilities?.chat_tools_requires_reasoning_off
          || modelReasoningIsOff(model, getReasoningEffort());
        syncSelection();
      };
      syncPinnedToolSelection();
      if (e.detail === 0) focusFirstControl(toolsPop);
      toolsPop.querySelectorAll('[data-tool]').forEach((cb) => {
        cb.addEventListener('change', () => setToolEnabled(cb.dataset.tool, cb.checked));
      });
      toolsPop.querySelectorAll('input[name="search-depth"]').forEach((radio) => {
        radio.addEventListener('change', () => setSearchDepth(radio.value));
      });
      skip.addEventListener('change', () => setToolEnabled('skip_model_tools', skip.checked));
    }
  });

  // Tune popover
  const tuneBtn = document.getElementById('tuneBtn');
  const tunePop = document.getElementById('tunePopover');
  const tuneSummary = tuneBtn?.querySelector('[data-tune-summary]');
  if (tuneSummary) {
    const compact = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 });
    const updateSummary = () => {
      const tokens = replyLimitForModel(getSelectedModel(), getMaxTokens());
      const hasLimit = tokens !== null;
      const automaticTemperature = getTemperature() === null || !canAdjustTemperature(getSelectedModel(), getReasoningEffort());
      const temperature = automaticTemperature ? 'automatic' : getTemperature().toFixed(1);
      const levels = getModelReasoningEfforts(getSelectedModel());
      const effort = levels.includes(getReasoningEffort()) ? REASONING_EFFORT_LABELS.get(getReasoningEffort()) : 'automatic';
      const limit = hasLimit ? `${tokens.toLocaleString()} tokens` : 'automatic reply limit';
      tuneSummary.textContent = `${t('tune')} · ${hasLimit ? compact.format(tokens) : 'Auto'}`;
      tuneBtn.title = `Tune generation. ${limit}, temperature ${temperature}${levels.length ? `, reasoning ${effort.toLowerCase()}` : ''}.`;
    };
    updateSummary();
    subscribeMaxTokens(updateSummary);
    subscribeTemperature(updateSummary);
    subscribeReasoningEffort(updateSummary);
    subscribeSelectedModel(updateSummary);
  }
  tuneBtn?.addEventListener('click', (e) => {
    e.stopPropagation();
    const wasHidden = tunePop.classList.contains('hidden');
    closeAllPopovers();
    if (wasHidden) {
      const runsOutsideChat = getAgentModeEnabled() || getMode() === 'council';
      // SG-0054: disclose the actual fixed parameters instead of the generic
      // "uses its own settings" line — there is nothing to tune in these
      // modes, and the old sentence implied tunable settings that do not exist.
      const agentSteps = Math.max(1, Math.min(15, Number(getSetting('agentMaxSteps')) || 8));
      const outsideChatHint = getMode() === 'council'
        ? 'Council is one model with three lenses (Skeptic, Builder, Pragmatist) — not multi-model, not a team. About 9 calls to that one model in 3 rounds (extra if a view is re-asked), so it takes longer and costs more than one reply. Fixed: temperature 0.7, Round 1 up to 400 words, final up to 100 words, 2/3 consensus bar, no chairman.'
        : `Agent mode uses provider-default temperature and reply limit. Fixed: up to ${agentSteps} tool steps; tools web search, read/list files, run code, code map.`;
      tunePop.innerHTML = popoverBackRow('tuneBtn', 'Tune') + `
        ${runsOutsideChat ? `<p class="settings-hint">${outsideChatHint}</p>` : ''}
        <div class="tune-row"><label for="tuneEffort">Thinking depth (reasoning effort)</label>
          <select id="tuneEffort"></select></div>
        ${reasoningHint}
        <div class="tune-row"><label for="tuneTokens">Longest reply (max tokens)</label>
          <select id="tuneTokens">
            <option value="auto">Auto</option><option value="512">512</option>
            <option value="1024">1,024</option><option value="2048">2,048</option>
            <option value="4096">4,096</option><option value="8192">8,192</option>
          </select>${replyLimitUnavailable}${modelOutputLimit}</div>
        ${temperatureMarkup('tuneTemp')}
        ${runsOutsideChat ? '' : samplingMarkup()}
        <div class="tune-row"><label for="tuneStyle">Output style</label>
          <select id="tuneStyle">
            ${outputStyleOptions}
          </select></div>
        <div class="tune-row"><label for="tuneThinking">Thinking block</label>
          <select id="tuneThinking">
            <option value="expand">Always expand</option><option value="collapse">Collapsed</option>
            <option value="hide">Hide</option>
          </select></div>
        ${!runsOutsideChat ? `<p class="settings-hint" data-tune-divergence role="status" hidden></p>` + tuneResetButton + tunePresetsMarkup(true) : ''}`;
      attachTuneHelp(tunePop);
      tunePop.classList.remove('hidden');
      pushOverlayHistory(closeSubPopoverForBack);
      syncFade(tunePop);
      tuneBtn.setAttribute('aria-expanded', 'true');
      const tokenSelect = tunePop.querySelector('#tuneTokens');
      syncPinnedSampling = wireSampling(tunePop, {
        getModel: getSelectedModel, getEffort: getReasoningEffort, getTemperature,
        read: getPinnedSampling, apply: (sampling) => { pinnedSampling = sampling; },
      });
      syncPinnedReplyLimit = () => syncReplyLimit(tokenSelect, getSelectedModel(), getMaxTokens(), runsOutsideChat);
      syncPinnedTemperature = wireTemperature(tunePop, {
        read: getTemperature,
        apply(temperature) {
          setTemperature(temperature);
          syncPinnedSampling();
          updateDivergence();
        },
        disabled: runsOutsideChat,
        getModel: getSelectedModel, getEffort: getReasoningEffort,
      });
      const updateDivergence = () => {
        const el = tunePop.querySelector('[data-tune-divergence]');
        if (!el) return;
        const text = tuneDivergenceText({ tokens: getMaxTokens(), temperature: getTemperature() });
        el.textContent = text;
        el.hidden = !text;
      };
      const syncFields = () => {
        syncEffortControl(tunePop.querySelector('#tuneEffort'), getSelectedModel(), getReasoningEffort(), runsOutsideChat);
        syncPinnedReplyLimit();
        syncPinnedTemperature();
        syncPinnedSampling();
        tunePop.querySelector('#tuneStyle').value = getSetting('outputStyle') || 'normal';
        tunePop.querySelector('#tuneThinking').value = getThinkingDisplay();
        updateDivergence();
      };
      syncFields();
      tunePop.querySelector('[data-tune-reset]')?.addEventListener('click', () => {
        // REF-4 (M-P33): reset the per-turn values to the Settings
        // defaults they shadow. Thinking display and output style are
        // settings themselves (shared store / setSetting), not per-turn
        // shadows, so the reset leaves them alone. Effort has no
        // settings default; 'none' is its untouched value.
        const defTemp = getSetting('defaultTemperature');
        setMaxTokens(getSetting('defaultMaxTokens') || 'auto');
        setTemperature(typeof defTemp === 'number' ? defTemp : PROVIDER_TUNE_DEFAULTS.temperature);
        setReasoningEffort(PROVIDER_TUNE_DEFAULTS.effort);
        pinnedSampling = {};
        syncFields();
      });
      wireTunePresets(tunePop, {
        read: () => ({
          tokens: String(getMaxTokens()), temperature: getTemperature(),
          effort: getReasoningEffort(), style: getSetting('outputStyle') || 'normal', sampling: pinnedSampling,
        }),
        applyValues(preset) {
          setMaxTokens(preset.tokens);
          setTemperature(preset.temperature);
          setReasoningEffort(preset.effort);
          setSetting('outputStyle', preset.style);
          pinnedSampling = validatedTuneValues(preset).sampling;
          syncFields();
        },
      });
      if (runsOutsideChat) {
        for (const control of tunePop.querySelectorAll('#tuneTokens, #tuneStyle')) {
          control.disabled = true;
        }
      }
      // Wire
      tunePop.querySelector('#tuneEffort').addEventListener('change', (e) => {
        setReasoningEffort(e.target.value);
        if (e.target.value === 'off' && getMode() === 'think') setMode('chat');
        syncPinnedTemperature();
        syncPinnedSampling();
        updateDivergence();
      });
      tokenSelect.addEventListener('change', (e) => { setMaxTokens(e.target.value); updateDivergence(); });
      tunePop.querySelector('#tuneStyle').addEventListener('change', (e) => setSetting('outputStyle', e.target.value));
      tunePop.querySelector('#tuneThinking').addEventListener('change', (e) => setThinkingDisplayPref(e.target.value));
      if (e.detail === 0) focusFirstControl(tunePop);
    }
  });

  document.addEventListener('click', (e) => {
    const back = e.target.closest?.('[data-popover-back]');
    if (!back) return;
    closeAllPopovers();
    document.getElementById(back.dataset.popoverBack)?.focus();
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('.composer-popover') && !e.target.closest('#modeBtn,#toolsBtn,#tuneBtn')) {
      closeAllPopovers();
    }
  });
  // FIX29-A: Mode/Tools/Tune are drill-in rows inside More, but
  // ArrowRight (the submenu key) was dead — only Enter opened them,
  for (const [btn, pop] of [[modeBtn, modePop], [toolsBtn, toolsPop], [tuneBtn, tunePop]]) {
    btn?.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight') return;
      e.preventDefault();
      if (pop.classList.contains('hidden')) btn.click();
      else focusFirstControl(pop);
    });
    pop?.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowLeft' || e.target.tagName !== 'BUTTON') return;
      e.preventDefault();
      closeAllPopovers();
      btn.focus();
    });
  }
  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape') return;
    const restoreTuneFocus = tunePop?.contains(document.activeElement);
    const restoreToolsFocus = toolsPop?.contains(document.activeElement);
    const restoreModeFocus = modePop?.contains(document.activeElement);
    closeAllPopovers();
    if (restoreTuneFocus) tuneBtn?.focus();
    if (restoreToolsFocus) toolsBtn?.focus();
    if (restoreModeFocus) modeBtn?.focus();
  });
}
