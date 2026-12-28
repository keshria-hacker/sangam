/**
 * Prompt {{variables}} (P7-11) — fill-in dialog for saved prompts
 * and templates. Mirrors backend/prompt_variables.py exactly:
 * `{{name}}` required, `{{name=default}}` prefilled, `\{{name}}`
 * literal. The dialog returns the collected values, or null when
 * cancelled; rendering itself stays server-side for saved prompts
 * (the /use endpoint re-renders and refuses missing values).
 */
import { popOverlayHistory, pushOverlayHistory, trapFocus } from './focus_trap.js';
import { lockBodyScroll, unlockBodyScroll } from './utils.js';

const TOKEN = /\\(\{\{[A-Za-z][A-Za-z0-9_-]{0,63}(?:=[^}]*)?\}\})|\{\{([A-Za-z][A-Za-z0-9_-]{0,63})(?:=([^}]*))?\}\}/g;

export function parsePromptVariables(body) {
  const seen = new Map();
  for (const match of String(body || '').matchAll(TOKEN)) {
    const name = match[2];
    if (!name || seen.has(name)) continue;
    seen.set(name, {
      name,
      default: match[3] ?? null,
      required: match[3] === undefined,
    });
    if (seen.size >= 50) break;
  }
  return [...seen.values()];
}

export function renderPromptVariables(body, values = {}) {
  const declared = new Map(parsePromptVariables(body).map((v) => [v.name, v]));
  const missing = [];
  const text = String(body || '').replace(TOKEN, (whole, escaped, name) => {
    if (escaped) return escaped;
    if (Object.hasOwn(values, name)) return values[name];
    const fallback = declared.get(name)?.default;
    if (fallback !== null && fallback !== undefined) return fallback;
    if (!missing.includes(name)) missing.push(name);
    return whole;
  });
  return { text, missing };
}

/**
 * Ask for the variables in `body`. Resolves {} immediately when the
 * body declares none, the values object on submit, null on cancel.
 */
let promptVariablesOpen = false;

export function fillPromptVariables(title, body) {
  const variables = parsePromptVariables(body);
  if (!variables.length) return Promise.resolve({});
  // RBA-D: a double press stacked two fill-in dialogs and
  // could submit twice; one at a time, second cancels.
  if (promptVariablesOpen) return Promise.resolve(null);
  promptVariablesOpen = true;
  return new Promise((resolve) => {
    const overlay = document.createElement('div');
    overlay.className = 'confirm-overlay';
    overlay.dataset.testId = 'prompt-variables-dialog';
    const dialog = document.createElement('div');
    dialog.className = 'confirm-dialog';
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');
    dialog.setAttribute('aria-label', `Fill in prompt variables for ${title}`);
    const heading = document.createElement('h3');
    heading.textContent = title;
    const hint = document.createElement('p');
    hint.textContent = 'Fill in the variables for this prompt.';
    dialog.append(heading, hint);
    const fields = new Map();
    for (const variable of variables) {
      const label = document.createElement('label');
      label.className = 'settings-hint prompt-var-field';
      label.textContent = variable.required
        ? `${variable.name} (required)` : variable.name;
      const input = document.createElement('textarea');
      input.className = 'provider-key-input';
      input.rows = 2;
      input.dataset.promptVariable = variable.name;
      input.value = variable.default ?? '';
      // The aria-label used to override the visible "(required)".
      input.setAttribute('aria-label',
        variable.required ? `${variable.name} (required)` : variable.name);
      if (variable.required) input.setAttribute('aria-required', 'true');
      label.appendChild(input);
      dialog.appendChild(label);
      fields.set(variable.name, input);
    }
    const error = document.createElement('p');
    error.className = 'settings-hint';
    error.id = 'promptVariablesError';
    error.setAttribute('role', 'alert');
    const actions = document.createElement('div');
    actions.className = 'confirm-actions';
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.className = 'btn-secondary';
    cancel.textContent = 'Cancel';
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'btn-primary';
    ok.textContent = 'Use prompt';
    actions.append(cancel, ok);
    dialog.append(error, actions);
    overlay.appendChild(dialog);

    let settled = false;
    let releaseTrap = () => {};
    const backClose = () => close(null);
    const close = (value) => {
      if (settled) return;
      settled = true;
      promptVariablesOpen = false;
      popOverlayHistory(backClose);
      releaseTrap();
      overlay.remove();
      unlockBodyScroll();
      resolve(value);
    };
    cancel.addEventListener('click', () => close(null));
    overlay.addEventListener('click', (event) => {
      if (event.target === overlay) close(null);
    });
    overlay.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        close(null);
      }
    });
    ok.addEventListener('click', () => {
      const values = {};
      const missing = [];
      for (const variable of variables) {
        const value = fields.get(variable.name).value;
        if (variable.required && !value.trim()) missing.push(variable.name);
        else values[variable.name] = value;
      }
      if (missing.length) {
        error.textContent = `Fill in: ${missing.join(', ')}`;
        for (const name of missing) {
          const field = fields.get(name);
          field.setAttribute('aria-invalid', 'true');
          field.setAttribute('aria-describedby', error.id);
        }
        fields.get(missing[0]).focus();
        return;
      }
      close(values);
    });
    for (const field of fields.values()) {
      field.addEventListener('input', () => {
        field.removeAttribute('aria-invalid');
        field.removeAttribute('aria-describedby');
        if (![...fields.values()].some((f) => f.getAttribute('aria-invalid'))) {
          error.textContent = '';
        }
      });
    }
    lockBodyScroll();
    document.body.appendChild(overlay);
    pushOverlayHistory(backClose);
    releaseTrap = trapFocus(dialog);
    fields.values().next().value?.focus();
  });
}
