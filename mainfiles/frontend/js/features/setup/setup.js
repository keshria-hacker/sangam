/**
 * Guided first-run setup — Batch 1 UX consolidation, stepped in the
 * UX-refine wave.
 *
 * Shown inside Chat (never a separate wizard page) when no provider is
 * ready. The old layout showed three cards at once — three competing
 * "next actions" plus a form — which is exactly the confusion the UX
 * work targets. The stepped version shows exactly one obvious next
 * action per step, with visible progress:
 *
 *   Step 1 of 2 — pick ONE path (cloud key / local Ollama / look around)
 *   Step 2 of 2 — only that path's single action (save+test a key,
 *                  check Ollama, or confirm exploring)
 *
 * The skip path for power users is kept on both steps ("I'll configure
 * later" → dismissible banner, never a dead chat box). Completion is
 * per-device localStorage, not a server setting: the settings schema
 * rejects unknown keys, and first-run state is about this browser, not
 * the account.
 *
 * The "demo" path is deliberately NOT a fake model: a mock provider only
 * exists when the server is started with it (smoke tests), and pretending
 * otherwise would be the same lie the old onboarding card told. The tour
 * path says plainly that chat needs a provider to answer.
 *
 * REF-3 (D-REF-19, first-run honesty):
 * - One persisted dismissal: the banner × IS the wizard dismissal
 *   (sangam:setup-dismissed). Once dismissed it never returns, on
 *   reload or otherwise. The skip path shows the banner once as the
 *   reminder; dismissing the banner ends setup.
 * - The wizard re-evaluates provider-readiness whenever the chat view
 *   is shown (sangam:tab-changed) and whenever the model catalogue
 *   changes, and disappears once a provider is ready — so connecting
 *   a provider in Settings (not through the wizard) still leaves the
 *   wizard behind. A working answer implies a ready provider, so the
 *   wizard is gone by the time the user is chatting.
 * - A cloud key is TESTED before it is persisted: POST
 *   /settings/providers/{id}/key/test first; only a key that passes
 *   is PUT. A rejected key is never stored and never writes an audit
 *   row. The step links to each provider's keys page and explains
 *   what a key is, that it is stored locally (encrypted), and that
 *   use may incur provider charges.
 * - Ollama failure text names the in-app path (Model Fit to download
 *   a model, Doctor to check the connection) instead of terminal
 *   commands alone.
 */
import { apiFetch, plainApiMessage } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { showToolSection } from '../tabs/tabs.js';
import { escapeHtml } from '../../shared/utils.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { WELCOME_LANGUAGES, applyWelcomeLang, storedWelcomeLang,
         firstPromptFor, greetingFor } from '../auth/welcome.js';
import { getModels, getProviders } from '../../core/state.js';
import { getModelCatalogState } from '../models/models.js';
import { popOverlayHistory, pushOverlayHistory } from '../../shared/focus_trap.js';


// P29-UI22: validation marks and focuses the blamed field, clearing
// as the person types (the pattern from rounds 17-21).
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  field.addEventListener('input', () => field.removeAttribute('aria-invalid'), { once: true });
  field.focus();
}

// RAE-B: Show/Hide beside the key box (sign-in passwords got it
// in RAC-B) — a beginner pasting a long key could not check it.
// Reuses the sign-in classes; the stored key is never shown back.
function addKeyShowHide(input) {
  const wrap = document.createElement('span');
  wrap.className = 'auth-pw-wrap';
  input.replaceWith(wrap);
  wrap.append(input);
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'auth-pw-toggle';
  btn.textContent = 'Show';
  btn.setAttribute('aria-label', 'Show key');
  btn.setAttribute('aria-pressed', 'false');
  btn.addEventListener('click', () => {
    const show = input.type === 'password';
    input.type = show ? 'text' : 'password';
    btn.textContent = show ? 'Hide' : 'Show';
    btn.setAttribute('aria-label', show ? 'Hide key' : 'Show key');
    btn.setAttribute('aria-pressed', String(show));
    input.focus({ preventScroll: true });
  });
  wrap.append(btn);
}

const DONE_KEY = 'sangam:setup-done';
const DISMISSED_KEY = 'sangam:setup-dismissed';

// Where to get an API key for each cloud provider. These are the
// providers' own keys/signup pages (public, stable URLs).
const PROVIDER_KEY_LINKS = {
  openai: 'https://platform.openai.com/api-keys',
  anthropic: 'https://console.anthropic.com/settings/keys',
  gemini: 'https://aistudio.google.com/app/apikey',
  deepseek: 'https://platform.deepseek.com/api_keys',
  groq: 'https://console.groq.com/keys',
  mistral: 'https://console.mistral.ai/api-keys',
  openrouter: 'https://openrouter.ai/keys',
  together: 'https://api.together.xyz/settings/api-keys',
  nvidia: 'https://build.nvidia.com/account/api-keys',
};

function keyLinkFor(providerId, label) {
  const url = PROVIDER_KEY_LINKS[providerId];
  if (!url) return '';
  const name = label || providerId;
  const article = /^[aeiou]/i.test(name) ? 'an' : 'a';
  return ` <a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">Get ${article} ${escapeHtml(name)} key</a>`;
}

/**
 * REF-3: is chat able to answer yet? A provider is ready when /providers
 * reports one online/local, OR when the model catalogue lists a model.
 * The second check matters for the mock provider (smoke tests): it
 * serves models via /models but never appears in /providers, so
 * checking /providers alone would keep the wizard pinned over a
 * working chat. Either signal means a working answer is possible.
 */
function readyFromState() {
  return getProviders().some(
    (p) => p.state === 'online' || p.state === 'local')
    || getModels().length > 0;
}
async function providerReady() {
  // RL-E speed: boot already probes /providers + /models for the
  // composer; setup re-probed both on every recheck trigger
  // (catalogue state, model change, tab change — measured 4x each
  // on first open, each probe hundreds of ms on a weak laptop).
  // Trust that answer while it is loading or settled-ready; only a
  // settled-empty catalogue earns one fresh probe (an Ollama that
  // started outside Sangam since boot).
  if (readyFromState()) return true;
  if (getModelCatalogState() === 'loading') {
    await new Promise((resolve) => {
      const done = () => {
        if (getModelCatalogState() !== 'loading') {
          window.removeEventListener('sangam:model-catalog-state', done);
          resolve();
        }
      };
      window.addEventListener('sangam:model-catalog-state', done);
      setTimeout(resolve, 10000); // never pin the panel on a stuck probe
    });
    if (readyFromState()) return true;
    if (getModelCatalogState() !== 'loading') return false;
  }
  // RJ-B: both probes together — in series they kept the first-run
  // panel waiting behind two round trips before it could appear.
  const [providers, catalog] = await Promise.all([
    apiFetch('/providers').then((r) => r.json()).catch(() => null),
    apiFetch('/models').then((r) => r.json()).catch(() => null),
  ]);
  if (Array.isArray(providers)
      && providers.some((p) => p.state === 'online' || p.state === 'local')) return true;
  const models = Array.isArray(catalog) ? catalog : catalog?.models;
  return Array.isArray(models) && models.length > 0;
}

let setupStepBack = null;
function removeSetup() {
  // RAC-B: panel gone (skip/done/tour) — its Step-2 Back entry too.
  if (setupStepBack) popOverlayHistory(setupStepBack);
  document.getElementById('firstRunSetup')?.remove();
  document.getElementById('setupBanner')?.remove();
  // Q1-CALM: setup stopped being the one "no model" message — let
  // the welcome card take over if still no model is connected.
  window.dispatchEvent(new Event('sangam:setup-settled'));
}

function markDone() {
  try { localStorage.setItem(DONE_KEY, '1'); } catch {}
  removeSetup();
}

function dismissSetup() {
  try { localStorage.setItem(DISMISSED_KEY, '1'); } catch {}
  // P51B97-C: dismissing the banner removes the button that had
  // focus, dropping a keyboard user to <body>. Land where the
  // skip path lands: the chat welcome heading.
  const banner = document.getElementById('setupBanner');
  const hadFocus = Boolean(banner?.contains(document.activeElement));
  removeSetup();
  if (hadFocus) {
    const welcome = document.querySelector('#welcomeScreen:not(.hidden) h1');
    if (welcome) {
      welcome.tabIndex = -1;
      welcome.focus({ preventScroll: true });
    } else {
      document.getElementById('messageInput')?.focus({ preventScroll: true });
    }
  }
}

function showBanner() {
  const chatColumn = document.getElementById('chatColumn');
  if (!chatColumn || document.getElementById('setupBanner')) return;
  const banner = document.createElement('div');
  banner.id = 'setupBanner';
  banner.className = 'setup-banner';
  banner.innerHTML = `<span>No model connected yet. Try “open calendar” or “10 + 5” in chat. Notes, documents and automations work without AI.</span>
    <button type="button" class="btn-primary btn-sm" id="setupBannerBtn">Connect a provider</button>
    <button type="button" class="icon-btn" id="setupBannerDismiss" aria-label="Dismiss setup banner"><i class="fa-solid fa-xmark" aria-hidden="true"></i></button>`;
  chatColumn.prepend(banner);
  window.dispatchEvent(new Event('sangam:setup-settled'));
  banner.querySelector('#setupBannerBtn').addEventListener('click', () => {
    // RJ-B: "Connect a provider" lands on the keys themselves, not
    // the model catalogue a beginner cannot use yet.
    showToolSection('settings', 'provider-keys');
  });
  // REF-3: the banner × is the wizard dismissal, persisted — it never
  // returns after this, on reload or otherwise.
  banner.querySelector('#setupBannerDismiss').addEventListener('click', dismissSetup);
}

function skipSetup() {
  try { localStorage.setItem(DISMISSED_KEY, '1'); } catch {}
  removeSetup();
  showBanner();
  const welcome = document.querySelector('#welcomeScreen:not(.hidden) h1');
  if (welcome) {
    document.getElementById('chatScroll')?.scrollTo({ top: 0, behavior: 'instant' });
    welcome.tabIndex = -1;
    welcome.focus({ preventScroll: true });
  }
}

/**
 * REF-3: re-evaluate provider-readiness and drop the wizard once a
 * provider is ready. Called whenever the chat view is shown and
 * whenever the model catalogue changes, so a provider connected
 * anywhere else (Settings, Model Fit) still leaves the wizard behind.
 * If the wizard is absent, not dismissed, and no provider is ready,
 * it is shown — the same as the first run.
 */
let _rechecking = null;
export function recheckFirstRunSetup() {
  // RL-E: catalogue-state + model-changed + tab-changed can fire
  // together; one recheck at a time, not one probe pair per trigger.
  _rechecking ??= (async () => {
    try {
      if (localStorage.getItem(DONE_KEY)
          || localStorage.getItem(DISMISSED_KEY)) return;
    } catch { return; }
    if (await providerReady()) { markDone(); return; }
    if (!document.getElementById('firstRunSetup')
        && !document.getElementById('setupBanner')) {
      await maybeShowFirstRunSetup();
    }
  })().finally(() => { _rechecking = null; });
  return _rechecking;
}

let recheckWired = false;
function wireRecheckListeners() {
  if (recheckWired) return;
  recheckWired = true;
  // Chat view shown (pinned Chat or a Chat workspace tab).
  document.addEventListener('sangam:tab-changed', (event) => {
    const tabId = event?.detail?.tabId || '';
    if (tabId === 'main' || tabId.startsWith('chat-workspace')
      || event?.detail?.destination === 'chat') {
      void recheckFirstRunSetup();
    }
  });
  // A model was selected or the catalogue reloaded (e.g. a key was
  // saved in Settings, or Ollama came up) — re-evaluate.
  window.addEventListener('sangam:model-changed', () => void recheckFirstRunSetup());
  window.addEventListener('sangam:model-catalog-state', () => void recheckFirstRunSetup());
}

let _setupShowing = null;
export function maybeShowFirstRunSetup() {
  // RJ-B: boot now starts setup early and the late boot call may
  // race it — one panel, one set of probes.
  if (!_setupShowing) {
    _setupShowing = showFirstRunSetup()
      .catch(() => {})
      .finally(() => { _setupShowing = null; });
  }
  return _setupShowing;
}

async function showFirstRunSetup() {
  wireRecheckListeners();
  try {
    // REF-3: one persisted dismissal — done or dismissed means nothing
    // is shown again, including the banner on reload.
    if (localStorage.getItem(DONE_KEY) || localStorage.getItem(DISMISSED_KEY)) return;
  } catch { return; }
  const chatColumn = document.getElementById('chatColumn');
  if (!chatColumn || document.getElementById('firstRunSetup')) return;
  // RJ-B: provider list and readiness together, not in series.
  const optionsPromise = apiFetch('/settings/providers')
    .then((r) => r.json()).catch(() => null);
  if (await providerReady()) { markDone(); return; }
  if (document.getElementById('firstRunSetup')) return;

  let providerOptions = [];
  const keys = await optionsPromise;
  if (Array.isArray(keys)) providerOptions = keys;
  if (!providerOptions.length) {
    const names = { openai: 'OpenAI', anthropic: 'Anthropic', gemini: 'Gemini',
      deepseek: 'DeepSeek', groq: 'Groq', mistral: 'Mistral',
      openrouter: 'OpenRouter', together: 'Together', nvidia: 'NVIDIA' };
    providerOptions = Object.entries(names)
      .map(([pid, label]) => ({ provider_id: pid, label }));
  }
  // RM-B: beginner default — providers with a free starter key
  // first (Gemini, then Groq), the rest in their listed order.
  // The backend list starts with OpenAI (paid), which was the
  // preselected provider a no-money beginner landed on.
  const FREE_STARTER_PROVIDERS = ['gemini', 'groq'];
  const freeRank = (pid) => {
    const i = FREE_STARTER_PROVIDERS.indexOf(pid);
    return i < 0 ? FREE_STARTER_PROVIDERS.length : i;
  };
  providerOptions = providerOptions
    .map((k, i) => [freeRank(k.provider_id), i, k])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1])
    .map(([, , k]) => k);
  const defaultProvider = providerOptions
    .find((k) => FREE_STARTER_PROVIDERS.includes(k.provider_id))
    || providerOptions[0];

  const panel = document.createElement('div');
  panel.id = 'firstRunSetup';
  panel.className = 'setup-panel';
  panel.innerHTML = `
    <div class="setup-progress" role="progressbar" aria-valuemin="1" aria-valuemax="2" aria-valuenow="1" aria-label="Setup progress">
      <div class="setup-progress-bar" id="setupProgressBar" style="width:50%"></div>
    </div>
    <p class="setup-step-label" id="setupStepLabel">Step 1 of 2 — choose how to connect</p>
    <h2 id="setupGreeting">Let's get your first answer</h2>
    <p class="settings-hint">Sangam is your all-in-one AI workspace on this device. Every part here is skippable.</p>
    <div class="setup-personal" id="setupPersonal">
      <label>Your name <input type="text" id="setupName" class="provider-key-input" maxlength="80" autocomplete="name" placeholder="What should Sangam call you?"></label>
      <label>Language <select id="setupLang" class="provider-key-input" aria-label="Language"></select></label>
      <label>Theme <select id="setupTheme" class="provider-key-input" aria-label="Theme">
        <option value="light">Paper (light)</option><option value="dark">Ink (dark)</option><option value="system">System</option><option value="contrast">High contrast</option><option value="oled">OLED black</option>
      </select></label>
      <button type="button" class="btn-secondary" id="setupFirstPrompt"></button>
    </div>
    <div id="setupStepBody"></div>
    <button type="button" class="btn-secondary setup-skip" id="setupSkipLink">I'll configure later</button>`;
  chatColumn.prepend(panel);
  window.dispatchEvent(new Event('sangam:setup-settled'));

  const body = panel.querySelector('#setupStepBody');
  const label = panel.querySelector('#setupStepLabel');
  const bar = panel.querySelector('#setupProgressBar');
  // RAD judge: what a skip can honestly promise depends on
  // the phase — mid-test/check nothing from it is saved, but a
  // save already in flight cannot be unsent by skipping.
  let setupSkipped = false;
  let stepPhase = '';
  panel.querySelector('#setupSkipLink').addEventListener('click', () => {
    // RAD-B: skipping mid key-test used to save the key anyway
    // when the test finished, overriding the newer "later" tap.
    setupSkipped = true;
    if (stepBusy) {
      showToast({ type: 'info', title: 'Setup skipped',
        message: stepPhase === 'saving'
          ? 'The key is already being saved, so skipping setup will not undo that save. You can remove it later in Settings.'
          : 'The check will finish in the background, but nothing from it will be saved. You can connect a provider later in Settings.' });
    }
    skipSetup();
  });

  // P9-WELCOME: short friendly setup after sign-up — name, language
  // confirm, theme — all optional, applied as you choose, then the
  // provider step below. Ends in chat with a first prompt in the
  // chosen language (fills the composer; sending stays your choice).
  const nameInput = panel.querySelector('#setupName');
  const langSelect = panel.querySelector('#setupLang');
  const themeSelect = panel.querySelector('#setupTheme');
  const promptBtn = panel.querySelector('#setupFirstPrompt');
  const greetingEl = panel.querySelector('#setupGreeting');
  nameInput.value = getSetting('displayName') || '';
  for (const l of WELCOME_LANGUAGES) {
    const opt = document.createElement('option');
    opt.value = l.code; opt.textContent = l.name; opt.lang = l.code;
    langSelect.append(opt);
  }
  langSelect.value = storedWelcomeLang();
  themeSelect.value = ['dark', 'light', 'system', 'contrast', 'oled']
    .includes(getSetting('theme')) ? getSetting('theme') : 'light';
  const paintSetupWords = () => {
    const code = langSelect.value;
    const name = nameInput.value.trim();
    greetingEl.textContent = name
      ? `${greetingFor(code)}, ${name} — let's get your first answer`
      : `${greetingFor(code)} — let's get your first answer`;
    promptBtn.textContent = `Try asking: “${firstPromptFor(code)}”`;
  };
  paintSetupWords();
  // RJ-B: the greeting follows the name as it is typed, not only
  // after leaving the field. RAD-B: save as typed too — a reload
  // before leaving the field used to throw the name away.
  nameInput.addEventListener('input', () => {
    setSetting('displayName', nameInput.value.trim().slice(0, 80));
    paintSetupWords();
  });
  nameInput.addEventListener('change', () => {
    setSetting('displayName', nameInput.value.trim().slice(0, 80));
    paintSetupWords();
  });
  langSelect.addEventListener('change', () => {
    applyWelcomeLang(langSelect.value);
    setSetting('language', langSelect.value); // no-op until pack option exists
    paintSetupWords();
  });
  themeSelect.addEventListener('change', () => setSetting('theme', themeSelect.value));
  promptBtn.addEventListener('click', () => {
    const input = document.querySelector('[data-chat-field="messageInput"]')
      || document.getElementById('messageInput');
    if (!input) return;
    // Never overwrite words the person already typed (standing rule:
    // the typed prompt is never lost).
    if (input.value.trim() && input.value.trim() !== firstPromptFor(langSelect.value)) {
      showToast({ type: 'info', title: 'Your typed message is still there',
        message: 'Clear it first if you want the suggested first prompt instead.' });
      input.focus();
      return;
    }
    input.value = firstPromptFor(langSelect.value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus();
  });

  function setStep(step, labelText) {
    label.textContent = labelText;
    bar.style.width = step === 1 ? '50%' : '100%';
    panel.querySelector('.setup-progress').setAttribute('aria-valuenow', String(step));
  }

  // Step changes replace the body, so the clicked button vanishes
  // and keyboard focus would drop to <body>. Land on the step's
  // first control instead.
  // P51B124-H: the old guard consumed its one "first render" pass
  // whenever focus was still in the message box at first render, so
  // the step-2 render then skipped focusing and keyboard focus fell
  // to <body>. Track the person's own step change instead.
  let stepped = false;
  function focusStepStart() {
    if (!stepped) return;
    body.querySelector('input, select, .setup-path, button')?.focus();
  }

  function backButton() {
    return `<button type="button" class="btn-secondary setup-back" id="setupBack">← Back</button>`;
  }

  // RAC-B: phone Back on Step 2 used to leave Sangam entirely
  // (no history entry); it now returns to Step 1, like the
  // on-screen Back. Busy (key test / Ollama check) refuses Back
  // and stays armed; a jump to Settings suspends until chat is
  // showing again, so Back there still switches tabs.
  let stepBusy = false;
  const stepBack = () => {
    if (stepBusy) {
      // RAD-B: a silent refusal read as a dead Back button for
      // the whole check (measured ~45s unreachable provider).
      pushOverlayHistory(stepBack);
      showToast({ type: 'info', title: 'Still checking',
        message: 'Wait a moment for this check to finish, then Back works. Or tap “I’ll configure later”.' });
      return;
    }
    if (!panel.isConnected) return;
    if (panel.offsetParent === null) return 'suspend';
    popOverlayHistory(stepBack);
    stepped = true;
    renderStep1();
  };
  setupStepBack = stepBack;

  // --- Step 1: one choice, three buttons, each the only action on it.
  // RM-B: free on this computer first (the no-money beginner path);
  // online was primary and defaulted to a paid provider.
  function renderStep1() {
    popOverlayHistory(stepBack); // manual Back consumes the entry
    setStep(1, 'Step 1 of 2 — choose how to connect');
    body.innerHTML = `
      <div class="setup-paths">
        <button type="button" class="btn-primary setup-path" data-path="ollama">Use a free model on this computer</button>
        <button type="button" class="btn-secondary setup-path" data-path="cloud">Use an online provider</button>
        <button type="button" class="btn-secondary setup-path" data-path="tour">Look around first</button>
      </div>
      <p class="settings-hint">Free on this computer needs Ollama — a free app Sangam can download models through; it is not ready until Sangam checks it on the next step. Online needs one API key (a password-like code from the provider). A key is optional: you can start free here, or look around first — notes, documents and automations already work without AI, and chat answers once a model is connected.</p>`;
    body.querySelectorAll('[data-path]').forEach((btn) => {
      btn.addEventListener('click', () => { stepped = true; renderStep2(btn.dataset.path); });
    });
    focusStepStart();
  }

  // RJ-B: going Back to compare paths used to throw away the
  // chosen provider and the pasted key. Kept in memory only for
  // this panel — never stored anywhere.
  const cloudDraft = { provider: '', key: '' };

  // --- Step 2: only the chosen path's single action.
  function renderStep2(path) {
    pushOverlayHistory(stepBack); // RAC-B: Back returns to Step 1
    setStep(2, `Step 2 of 2 — ${path === 'cloud' ? 'paste one API key' : path === 'ollama' ? 'check Ollama' : 'start exploring'}`);
    if (path === 'cloud') {
      const labelFor = (pid) => providerOptions.find((k) => k.provider_id === pid)?.label || pid;
      const optionLabel = (k) => `${k.label || k.provider_id}`
        + (FREE_STARTER_PROVIDERS.includes(k.provider_id)
          ? ' — free starter key' : '');
      body.innerHTML = `
        <p class="settings-hint">Paste one API key for the provider you choose — only this online path needs one; go Back for the free model on this computer. Sangam tests the key before saving it — a key the provider rejects is never stored. Paste it as you copied it: quotes, a “Bearer” word, or a NAME= line around it are cleaned off.</p>
        <p class="settings-hint">An API key is the provider's password for your account: it is stored encrypted on this server, never sent anywhere except to that provider, and using it may incur charges on the provider's side. Gemini and Groq (listed first) offer a free starter key; others may charge from the first use — check the price on the provider's page before adding a card.</p>
        <label>Provider <select id="setupProvider" class="provider-key-input" aria-label="Provider">
          ${providerOptions.map((k) => `<option value="${escapeHtml(k.provider_id)}"${k.provider_id === defaultProvider?.provider_id ? ' selected' : ''}>${escapeHtml(optionLabel(k))}</option>`).join('')}
        </select></label>
        <p class="settings-hint" id="setupKeyLink"></p>
        <label>API key <input type="password" id="setupKey" class="provider-key-input setup-key-input" placeholder="Paste API key…" aria-label="API key (needed for this online path)" aria-required="true"></label>
        <div class="setup-step-actions">
          ${backButton()}
          <button type="button" class="btn-primary" id="setupSaveKey">Test key &amp; save it</button>
        </div>
        <p class="settings-hint" id="setupKeyStatus" role="status"></p>`;
      const providerSelect = body.querySelector('#setupProvider');
      if (cloudDraft.provider
          && [...providerSelect.options].some((o) => o.value === cloudDraft.provider)) {
        providerSelect.value = cloudDraft.provider;
      }
      const linkEl = body.querySelector('#setupKeyLink');
      const refreshLink = () => {
        linkEl.innerHTML = keyLinkFor(providerSelect.value, labelFor(providerSelect.value))
          || 'This provider needs no key page — see its own docs for where keys live.';
      };
      providerSelect.addEventListener('change', () => {
        cloudDraft.provider = providerSelect.value;
        refreshLink();
      });
      refreshLink();
      body.querySelector('#setupBack').addEventListener('click', () => { stepped = true; renderStep1(); });
      const saveBtn = body.querySelector('#setupSaveKey');
      const keyInput = body.querySelector('#setupKey');
      addKeyShowHide(keyInput);
      keyInput.value = cloudDraft.key;
      keyInput.addEventListener('input', () => { cloudDraft.key = keyInput.value; });
      keyInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); saveBtn.click(); }
      });
      saveBtn.addEventListener('click', async () => {
        if (saveBtn.disabled) return;
        const pid = providerSelect.value;
        const key = keyInput.value.trim();
        const status = body.querySelector('#setupKeyStatus');
        if (!key) { status.textContent = 'Paste a key first.'; markInvalid(keyInput); return; }
        // One test + save at a time; Back is disabled too, so a
        // late reply cannot finish setup after the person left.
        saveBtn.disabled = true; stepBusy = true; stepPhase = 'testing';
        body.querySelector('#setupBack').disabled = true;
        status.textContent = 'Testing the key…';
        try {
          // REF-3: test BEFORE persisting. A rejected key is never saved.
          const test = await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/key/test`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ api_key: key }),
          });
          const result = await test.json().catch(() => ({}));
          if (!test.ok) throw new Error(plainApiMessage(test.status, result.detail));
          if (result.key_invalid) {
            status.innerHTML = `That key was rejected by ${escapeHtml(labelFor(pid))}. It was <strong>not saved</strong> — check for a missing character, or get a new key.${keyLinkFor(pid, labelFor(pid))}`;
            markInvalid(keyInput);
            return;
          }
          if (!result.success) {
            // RK-B: name the real failure — an empty balance is not
            // a connection problem, and neither is provider trouble.
            status.textContent = {
              no_credits: `That key has no credits left, or hit its billing limit, at ${labelFor(pid)}. It was not saved — add credits there, or use a key from another provider.`,
              rate_limited: `${labelFor(pid)} is limiting requests right now, so the key could not be checked. It was not saved — wait a moment and try again.`,
              provider_error: `${labelFor(pid)} had trouble checking the key — that is on their side, not your connection. It was not saved — try again in a moment.`,
            }[result.reason]
              || `Sangam couldn't reach ${labelFor(pid)} to check the key. It was not saved — check your connection and try again.`;
            return;
          }
          if (!result.count) {
            // Accepted key, but no model to chat with: saving it and
            // saying "connected" would strand the first chat.
            status.textContent = `${labelFor(pid)} accepted the key but lists no models for it yet, so there is nothing to chat with. It was not saved — try another provider, or check the account has a model enabled.`;
            return;
          }
          // RAD-B: skipped while testing — the newer tap wins,
          // the key is not saved behind the person's back.
          if (setupSkipped || !panel.isConnected) return;
          stepPhase = 'saving';
          const save = await apiFetch(`/settings/providers/${encodeURIComponent(pid)}/key`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ api_key: key }),
          });
          if (!save.ok) throw new Error(plainApiMessage(save.status, (await save.json().catch(() => ({}))).detail));
          // Reload the model catalogue so the composer enables at once.
          window.dispatchEvent(new CustomEvent('sangam:models-changed'));
          showToast({ type: 'success', title: 'Provider connected', message: 'Key tested and saved — you can start chatting.' });
          markDone();
        } catch (err) {
          status.textContent = err?.message || String(err);
        } finally {
          saveBtn.disabled = false; stepBusy = false; stepPhase = '';
          const back = body.querySelector('#setupBack');
          if (back) back.disabled = false;
        }
      });
    } else if (path === 'ollama') {
      body.innerHTML = `
        <p class="settings-hint">If Ollama is running on this machine with a downloaded model, Sangam uses it — no key, no cloud.</p>
        <p class="settings-hint">No terminal needed: in Sangam, Settings → Models for this computer downloads a model for you, and Connection check checks the connection. If Ollama is not installed yet, get it free from <a href="https://ollama.com/download" target="_blank" rel="noopener noreferrer">ollama.com/download</a> and open it once — Sangam then finds it by itself.</p>
        <div class="setup-step-actions">
          ${backButton()}
          <button type="button" class="btn-primary" id="setupOllama">Check Ollama</button>
        </div>
        <div class="setup-step-actions">
          <button type="button" class="btn-secondary" id="setupOllamaFit">Download a model in Sangam</button>
          <button type="button" class="btn-secondary" id="setupOllamaDoctor">Check connection</button>
        </div>
        <p class="settings-hint" id="setupOllamaStatus" role="status"></p>`;
      body.querySelector('#setupBack').addEventListener('click', () => { stepped = true; renderStep1(); });
      body.querySelector('#setupOllamaFit').addEventListener('click', () => {
        showToolSection('settings', 'model-fit');
      });
      body.querySelector('#setupOllamaDoctor').addEventListener('click', () => {
        showToolSection('settings', 'doctor');
      });
      const ollamaBtn = body.querySelector('#setupOllama');
      ollamaBtn.addEventListener('click', async () => {
        if (ollamaBtn.disabled) return;
        ollamaBtn.disabled = true; stepBusy = true; stepPhase = 'checking';
        body.querySelector('#setupBack').disabled = true;
        const status = body.querySelector('#setupOllamaStatus');
        status.textContent = 'Checking…';
        try {
          const res = await apiFetch('/models/ollama');
          const data = await res.json().catch(() => ({}));
          const models = data.models || data || [];
          // RJ-B: an empty list alone cannot say whether Ollama is
          // running — the backend now says so in a header. Without
          // it, never claim "reachable".
          const reachable = res.headers.get('x-sangam-ollama-reachable');
          // RAD judge: skipped mid-check — the newer tap wins;
          // no "ready" toast, no setup-done, banner stays.
          if (setupSkipped) return;
          if (res.ok && Array.isArray(models) && models.length) {
            showToast({ type: 'success', title: 'Ollama ready', message: `${models.length} local ${models.length === 1 ? 'model' : 'models'} found.` });
            markDone();
          } else if (res.ok && reachable === '1') {
            status.textContent = 'Ollama is running but has no models yet. Download one in Sangam (Settings → Models for this computer), or pull one with `ollama pull llama3.1`, then check again.';
          } else if (res.ok && reachable === null) {
            status.textContent = 'No local models found yet. Download one in Sangam (Settings → Models for this computer), then check again.';
          } else {
            status.textContent = 'Ollama is not reachable on this machine. If it is not installed yet, get it free from ollama.com/download and open it once. If it is installed, open the Ollama app (or start it with `ollama serve`), then check again — or use a cloud key instead.';
          }
        } catch {
          status.textContent = 'Ollama is not reachable on this machine. If it is not installed yet, get it free from ollama.com/download and open it once. If it is installed, open the Ollama app (or start it with `ollama serve`), then check again — or use a cloud key instead.';
        } finally {
          ollamaBtn.disabled = false; stepBusy = false; stepPhase = '';
          const back = body.querySelector('#setupBack');
          if (back) back.disabled = false;
        }
      });
    } else {
      body.innerHTML = `
        <p class="settings-hint">Explore the app now. Chat won't answer until a provider is connected — the banner at the top will remind you.</p>
        <div class="setup-step-actions">
          ${backButton()}
          <button type="button" class="btn-primary" id="setupTour">Start exploring</button>
        </div>`;
      body.querySelector('#setupBack').addEventListener('click', () => { stepped = true; renderStep1(); });
      // REF-10 (D-REF-16-A / OQ-1): "Look around first" lands on Overview —
      // the surface that shows what exists without needing a provider —
      // instead of the (disabled) composer.
      body.querySelector('#setupTour').addEventListener('click', () => {
        skipSetup();
        import('../tabs/tabs.js').then((m) => m.showTool('home'));
      });
    }
    focusStepStart();
  }

  renderStep1();
}
