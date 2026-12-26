/**
 * Auth feature - Authentication overlay, login, register, password reset.
 */

import { getApiBaseUrl, apiFetch, apiIsCrossOrigin } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { trapFocus } from '../../shared/focus_trap.js';
import { STORAGE_KEYS } from '../../shared/constants.js';
import { initSettingsAccount, setSetting } from '../../shared/settings_store.js';
import { t } from '../../shared/i18n.js';
import { copyTextToClipboard } from '../../shared/utils.js';
// FIX18-SPEED: the welcome panel lazy-loads (see initializeAuth);
// only its tiny storage helpers are eager, via welcome_store.js.
import { isReturningUser, markKnownUser, storedWelcomeLang } from './welcome_store.js';
import { openSettings } from '../settings/open.js';
import { restoreWorkspaceSession } from '../tabs/tabs.js';
import { clearDraftRecoveryForLogout, initDraftRecovery } from '../chat/draft_recovery.js';
import { initTunePresetAccount } from '../composer/popovers.js';
import { initDocumentDraftRecovery, setDocumentDraftRecoveryEnabled } from '../create/document_drafts.js';


let elements = {};
/** P9-FLOW welcome->sign-in stage controls (welcome.js). */
let _welcomeFlow = null;
/** @type {AbortController|null} — allows cleanup of popup listeners on re-init */
let _popupController = null;
/** @type {Element|null} — stores the element focused before popup opened */
let _prevFocus = null;
let _releasePopupTrap = null;
/** P51B108-C: a finished reset makes the typed sign-in password stale. */
let _resetDone = false;

/**
 * Initialize DOM references.
 */
export function initElements() {
  elements = {
    authOverlay: $('#authOverlay'),
    authLoading: $('#authLoading'),
    authLoadingText: $('#authLoadingText'),
    authLoadingSub: $('#authLoadingSub'),
    authLoadingRetry: $('#authLoadingRetry'),
    authLoadingErrmsg: $('#authLoadingErrmsg'),
    authRetryBtn: $('#authRetryBtn'),
    authForm: $('#authForm'),
    authTitle: $('#authTitle'),
    authDescription: $('#authDescription'),
    authUsername: $('#authUsername'),
    authPassword: $('#authPassword'),
    authPasswordRules: $('#authPasswordRules'),
    authConfirmWrap: $('#authConfirmWrap'),
    authConfirmPassword: $('#authConfirmPassword'),
    authTotpWrap: $('#authTotpWrap'),
    authTotp: $('#authTotp'),
    authError: $('#authError'),
    authSubmit: $('#authSubmit'),
    authNote: $('#authNote'),
    authForgotLink: $('#authForgotLink'),
    authPairLink: $('#authPairLink'),
    authForgotBtn: $('#authForgotBtn'),
    authForgotForm: $('#authForgotForm'),
    authForgotUsername: $('#authForgotUsername'),
    authForgotError: $('#authForgotError'),
    authForgotSubmit: $('#authForgotSubmit'),
    authTokenBox: $('#authTokenBox'),
    authTokenText: $('#authTokenText'),
    authCopyToken: $('#authCopyToken'),
    authContinueReset: $('#authContinueReset'),
    authResetForm: $('#authResetForm'),
    authResetToken: $('#authResetToken'),
    authResetPassword: $('#authResetPassword'),
    authResetConfirm: $('#authResetConfirm'),
    authResetError: $('#authResetError'),
    authResetSuccess: $('#authResetSuccess'),
    authResetSubmit: $('#authResetSubmit'),
    authForgotBack: $('#authForgotBack'),
    authResetBack: $('#authResetBack'),
    profileAvatar: $('#profileAvatar'),
    profileName: $('#profileName'),
    profileSection: $('#profileSection'),
    profilePopup: $('#profilePopup'),
    profilePopupName: $('#profilePopupName'),
    profilePopupAvatar: $('#profilePopupAvatar'),
    profilePopupEmail: $('#profilePopupEmail'),
    logoutBtn: $('#logoutBtn'),
    accountSettingsBtn: $('#accountSettingsBtn'),
    preferencesBtn: $('#preferencesBtn'),
    usageBtn: $('#usageBtn'),
    shortcutsBtn: $('#shortcutsBtn'),
  };
}



/**
 * P6-B: show an auth form error tied to its fields. The error element
 * already announces via role="alert"; this adds the missing half —
 * aria-invalid + aria-describedby on the offending fields and focus on
 * the first one (focus previously fell to <body> on a failed submit,
 * so a keyboard user lost their place). Typing in a field clears its
 * invalid mark.
 */
function showAuthError(errorEl, fields, message) {
  errorEl.textContent = message;
  errorEl.classList.remove('hidden');
  for (const field of fields) {
    if (!field) continue;
    field.setAttribute('aria-invalid', 'true');
    // Keep any standing description (e.g. the password rules) and
    // add the error beside it instead of replacing it.
    const described = (field.getAttribute('aria-describedby') || '')
      .split(/\s+/).filter(Boolean);
    if (!described.includes(errorEl.id)) described.push(errorEl.id);
    field.setAttribute('aria-describedby', described.join(' '));
    field.addEventListener('input', () => {
      field.removeAttribute('aria-invalid');
      const rest = (field.getAttribute('aria-describedby') || '')
        .split(/\s+/).filter((id) => id && id !== errorEl.id);
      if (rest.length) field.setAttribute('aria-describedby', rest.join(' '));
      else field.removeAttribute('aria-describedby');
    }, { once: true });
  }
  fields.find(Boolean)?.focus();
}

/** Plain words for a failed auth request. The sign-in submit used
 *  to show the raw server detail verbatim — "Failed to fetch", a
 *  bare status text, or "[object Object]" for a validation array.
 *  Authored 4xx messages still win; everything else speaks plainly
 *  (the same rule http.js applies to the rest of Sangam). */
function plainAuthMessage(err, status, detail) {
  // P51B120-H usability: beginners read "Invalid" as jargon; say it plain.
  if (detail === 'Invalid username or password') {
    return 'That username or password is not right. Check both and try again.';
  }
  if (typeof detail === 'string' && detail.trim()
      && status >= 400 && status < 500
      && !['totp_required', 'device_revoked', 'device_expired',
        'lan_disabled', 'token_revoked', 'token_expired'].includes(detail)) {
    return detail;
  }
  if (status === 429) return 'Too many attempts just now. Wait a moment and try again.';
  if (status >= 500) return 'Something went wrong in Sangam. Try again.';
  if (status) return 'That could not be accepted. Check what you entered and try again.';
  const raw = String(err?.message || '');
  if (/failed to fetch|network|load failed/i.test(raw)) {
    return "Can't reach Sangam. Make sure it is still running, then try again.";
  }
  // apiFetch appends the browser's own wording in parentheses;
  // beginners get the plain sentence without it.
  return raw.replace(/\s*\([^)]*\)\s*$/, '')
    || 'Something went wrong. Try again.';
}

/** Hide an auth error and clear its fields' invalid marks. */
function clearAuthError(errorEl, fields) {
  errorEl.classList.add('hidden');
  for (const field of fields) {
    if (!field) continue;
    field.removeAttribute('aria-invalid');
    const rest = (field.getAttribute('aria-describedby') || '')
      .split(/\s+/).filter((id) => id && id !== errorEl.id);
    if (rest.length) field.setAttribute('aria-describedby', rest.join(' '));
    else field.removeAttribute('aria-describedby');
  }
}

/**
 * Logout the current user.
 */
export async function logout() {
  try {
    const res = await apiFetch('/auth/logout', {
      method: 'POST',
      credentials: 'include',
    });

    if (res.ok) {
      initSettingsAccount(null);
      clearDraftRecoveryForLogout();
      setDocumentDraftRecoveryEnabled(false);
      initTunePresetAccount(null);
      localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
      // Reload the page to show the auth screen
      window.location.reload();
    } else {
      throw new Error('Sign out failed');
    }
  } catch (err) {
    showToast({ type: 'error', title: 'Sign out failed', message: err.message });
  }
}

/**
 * Initialize profile popup (positioned near the sidebar profile section).
 * Uses AbortController so re-initialization cleans up prior listeners.
 */
export function initProfilePopup() {
  // Teardown previous listeners if re-initializing
  _popupController?.abort();
  _popupController = new AbortController();
  const sig = _popupController.signal;

  if (!elements.profileSection || !elements.profilePopup) return;

  // Toggle popup on profile section click
  elements.profileSection.addEventListener('click', (e) => {
    e.preventDefault();
    toggleProfilePopup();
  }, { signal: sig });

  // Keyboard support: Enter/Space on profile section
  elements.profileSection.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      toggleProfilePopup();
    }
  }, { signal: sig });

  // Close when clicking outside
  document.addEventListener('click', (e) => {
    if (elements.profilePopup.classList.contains('show') &&
        !elements.profilePopup.contains(e.target) &&
        e.target !== elements.profileSection &&
        !elements.profileSection.contains(e.target)) {
      hideProfilePopup();
    }
  }, { signal: sig });

  // Close on Escape + focus trap on Tab
  document.addEventListener('keydown', (e) => {
    if (!elements.profilePopup.classList.contains('show')) return;
    if (e.key === 'Escape') {
      hideProfilePopup();
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp'
        || e.key === 'Home' || e.key === 'End') {
      // P6-B: the popup is a short action list — arrows move through
      // it like the other menus, Tab still traps inside the dialog.
      const items = [...elements.profilePopup.querySelectorAll('button')];
      if (!items.length) return;
      e.preventDefault();
      const index = items.indexOf(document.activeElement);
      const next = e.key === 'Home' ? 0
        : e.key === 'End' ? items.length - 1
        : (index + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items[next].focus();
    }
    // Tab trapping is the shared trapFocus registered in
    // showProfilePopup: as the newest trap it supersedes the phone
    // drawer's, which used to yank Tab out of this aria-modal popup
    // to "Close menu" behind it (P51B100-C).
  }, { signal: sig });

  // Reposition on scroll/resize while open
  window.addEventListener('scroll', () => {
    if (elements.profilePopup.classList.contains('show')) positionProfilePopup();
  }, { signal: sig, capture: true });
  window.addEventListener('resize', () => {
    if (elements.profilePopup.classList.contains('show')) positionProfilePopup();
  }, { signal: sig });

  // Logout button
  elements.logoutBtn?.addEventListener('click', async () => {
    hideProfilePopup();
    const approvedLogout = await showConfirmDialog({
      title: 'Sign out?',
      message: 'You will need to sign in again to use Sangam on this device.',
      confirmLabel: 'Sign out',
      danger: false,
    });
    if (approvedLogout) {
      await logout();
    }
  }, { signal: sig });

  // REF-5 (D-REF-5-A6): one Settings destination. Account Settings opens
  // rail Settings at the most account-like home — Privacy & Data's Data
  // overview (your data, connected services, draft retention). There is
  // no account/profile editor anywhere to link to instead.
  elements.accountSettingsBtn?.addEventListener('click', () => {
    hideProfilePopup();
    import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'privacy-overview')).catch(() => {});
  }, { signal: sig });

  // Preferences opens the schema-driven Settings page (General category).
  elements.preferencesBtn?.addEventListener('click', () => {
    hideProfilePopup();
    openSettings();
  }, { signal: sig });

  // D-SB-19: Usage and Keyboard shortcuts live behind the profile click
  // too (Claude/ChatGPT pattern) — same targets as the palette actions,
  // for mouse-only users. No new destinations.
  elements.usageBtn?.addEventListener('click', () => {
    hideProfilePopup();
    import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'usage')).catch(() => {});
  }, { signal: sig });
  elements.shortcutsBtn?.addEventListener('click', () => {
    hideProfilePopup();
    window.sangamApp?.openShortcuts?.();
  }, { signal: sig });
}

/** Position the popup — above profile section, fully in viewport */
function positionProfilePopup() {
  if (!elements.profileSection || !elements.profilePopup) return;
  const rect = elements.profileSection.getBoundingClientRect();
  const popup = elements.profilePopup;
  const gap = 8;
  const viewportPad = 10;

  // Show momentarily to measure actual height (no paint flicker — synchronous JS).
  // P51B117-C: preserve an already-open popup — resize/scroll
  // repositioning removed 'show', leaving aria-expanded=true, the
  // trap registered, and focus dropped to <body>.
  const wasShown = popup.classList.contains('show');
  popup.classList.add('show');
  const popupH = popup.offsetHeight;
  if (!wasShown) popup.classList.remove('show');

  // Default: position above the profile section
  let top = rect.top - popupH - gap;

  // If not enough room above, flip to below
  if (top < viewportPad) {
    top = rect.bottom + gap;
  }

  // If even below would overflow bottom, clamp to viewport bottom
  if (top + popupH + viewportPad > window.innerHeight) {
    top = window.innerHeight - popupH - viewportPad;
  }

  // FIX13-UITABS: align the popup's left edge with the profile row's
  // left edge (one deliberate column edge). The old centre formula
  // subtracted a hard-coded 130px for a 232px card, landing the menu
  // 14px off-centre at a random-looking offset.
  let left = Math.max(viewportPad, Math.min(rect.left,
    window.innerWidth - popup.offsetWidth - viewportPad));

  popup.style.left = left + 'px';
  popup.style.top = top + 'px';
}

/** Toggle popup visibility */
function toggleProfilePopup() {
  if (!elements.profilePopup) return;
  if (elements.profilePopup.classList.contains('show')) {
    hideProfilePopup();
  } else {
    showProfilePopup();
  }
}

/** Show the popup with focus management */
function showProfilePopup() {
  if (!elements.profilePopup) return;
  // Save currently focused element to restore later
  _prevFocus = document.activeElement;
  positionProfilePopup();
  elements.profilePopup.classList.add('show');
  _releasePopupTrap = trapFocus(elements.profilePopup,
    { focusOnOpen: false, restoreFocus: false });
  elements.profileSection?.setAttribute('aria-expanded', 'true');
  // Focus first button inside popup
  const firstBtn = elements.profilePopup.querySelector('button');
  if (firstBtn) firstBtn.focus();
}

/** Hide the popup and restore focus */
function hideProfilePopup() {
  _releasePopupTrap?.();
  _releasePopupTrap = null;
  elements.profileSection?.setAttribute('aria-expanded', 'false');
  elements.profilePopup.classList.remove('show');
  // Restore focus to the profile section trigger
  if (_prevFocus && _prevFocus !== document.body) {
    _prevFocus.focus();
  } else {
    elements.profileSection?.focus();
  }
  _prevFocus = null;
}

/** Close popup from outside (e.g. sidebar navigation) */
export function closeProfilePopup() {
  if (elements.profilePopup?.classList.contains('show')) {
    hideProfilePopup();
  }
}

async function fetchAuthProbe(path, timeout, token = null) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    const response = await fetch(`${getApiBaseUrl()}${path}`,
      { headers, credentials: 'include', signal: controller.signal });
    let data = null;
    try { data = await response.json(); } catch { data = null; }
    return { status: response.status, ok: response.ok,
             data: response.ok ? data : null, detail: data?.detail || null };
  } finally {
    clearTimeout(timer);
  }
}

function showAuthConnectionRetry(title, detail) {
  elements.authLoadingText.classList.add('auth-loading-text--done');
  elements.authLoadingText.textContent = title;
  elements.authLoadingSub.textContent = '';
  elements.authLoadingErrmsg.textContent = detail;
  elements.authLoadingRetry.classList.remove('hidden');
  elements.authRetryBtn?.focus();
}

/** P11-UI4: the auth overlay claims aria-modal="true", so the app
 * behind it must really be unreachable — Tab used to walk through the
 * whole workspace behind the welcome screen. `inert` on the shell and
 * mobile topbar makes the claim true; removed the moment sign-in
 * completes. index.html ships both inert (overlay is up first). */
function syncAuthInert() {
  const modal = !elements.authOverlay.classList.contains('hidden');
  document.querySelectorAll('.app-shell, .mobile-topbar, .skip-link').forEach((el) => {
    el.toggleAttribute('inert', modal);
  });
}

function showAuthOverlay() {
  elements.authOverlay.classList.remove('hidden');
  syncAuthInert();
}

function hideAuthOverlay() {
  elements.authOverlay.classList.add('hidden');
  syncAuthInert();
}

/** Check the backend and open the saved account or the sign-in form. */
export async function initializeAuth() {
  initElements();
  initProfilePopup();

  // Show loading overlay
  elements.authOverlay.setAttribute('aria-labelledby', 'authLoadingText');
  showAuthOverlay();
  // FIX18-SPEED: first-run / signed-out visitors will see the welcome
  // panel — start its download now, in parallel with the status
  // probe, so first paint is unchanged. A returning user (known-user
  // mark set) most likely has a live session and never downloads it;
  // if the session has expired it loads on demand below instead.
  const welcomePromise = isReturningUser()
    ? null
    : import('./welcome.js').catch(() => null);
  elements.authLoading.classList.remove('hidden');
  elements.authLoadingRetry.classList.add('hidden');
  elements.authLoadingText.classList.remove('auth-loading-text--done');
  elements.authForm.classList.add('hidden');
  elements.authError.classList.add('hidden');

  let status;
  let lastError;


  // WB-STARTUP: a cold backend takes 13-22 s to answer (measured;
  // slower on a Windows laptop after an update). The old 3 quick
  // attempts gave up in ~3 s when the page was opened or refreshed
  // while Sangam was still starting, leaving a dead "Could not reach
  // Sangam" screen. Keep trying patiently for 90 s with plain words;
  // the manual Retry screen remains after that.
  if (!apiIsCrossOrigin()) localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
  const deadline = Date.now() + 90000;
  let attempt = 0;
  let httpErrorAttempts = 0;
  while (true) {
    attempt += 1;
    try {
      if (attempt === 1) {
        elements.authLoadingText.textContent = 'Opening Sangam';
        elements.authLoadingSub.textContent = 'One moment…';
      } else {
        elements.authLoadingText.textContent = 'Opening Sangam';
        elements.authLoadingSub.textContent =
          'Sangam is still starting — this can take a minute after an update. Keep the start window open.';
      }


      const response = await fetchAuthProbe('/auth/status', 4000,
        localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN));


      if (response.status === 401) {
        // User is not authenticated, show login screen
        status = { authenticated: false, registration_open: false };
        lastError = null;
        break;
      } else if (!response.ok || typeof response.data?.registration_open !== 'boolean') {
        // Backend answered with an error: not a cold start — a few
        // quick retries, then the retry screen (FIX7 final seam).
        const httpError = new Error('Authentication service is unavailable');
        httpError.httpStatus = response.status;
        throw httpError;
      }
      status = response.data;
      lastError = null;
      break;
    } catch (err) {
      lastError = err;
      if (err.httpStatus && ++httpErrorAttempts >= 3) break;
      if (Date.now() >= deadline) break;
      const delay = Math.min(1000 * attempt, 5000);
      await new Promise(r => setTimeout(r, delay));
    }
  }

  if (lastError) {
    // All retries exhausted
    const detail = lastError.name === 'AbortError'
      ? 'Sangam took too long to respond. Make sure Sangam is running, then click Retry.'
      : `Could not connect: ${lastError.message}`;
    showAuthConnectionRetry(
      localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN)
        ? 'Could not verify the saved session' : 'Could not reach Sangam',
      detail);
    return;
  }

  // FIX7-SUBMIT: /auth/status already reports a valid session (stored
  // token or paired-device cookie) in its 200 answer, so first open
  // never probes /auth/me into a red 401 console error. An expired
  // stored token is dropped; a device detail keeps its plain message.
  const token = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
  if (status.authenticated && typeof status.username === 'string' && status.username) {
    const { username } = status;
    setProfile(username);
    markKnownUser();
    hideAuthOverlay();
    initSettingsAccount(username);
    initDraftRecovery(username);
    initDocumentDraftRecovery(username);
    initTunePresetAccount(username);
    restoreWorkspaceSession(username);
    startApplication();
    return;
  }
  if (token) localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
  if (['device_revoked', 'device_expired', 'lan_disabled'].includes(status.device_detail)) {
    window.__sangamDeviceAuthDetail = status.device_detail;
  }

  // Transition to auth form
  elements.authLoading.classList.add('hidden');
  elements.authLoadingRetry.classList.add('hidden');
  elements.authOverlay.setAttribute('aria-labelledby', 'authTitle');
  const registering = status.registration_open;
  const deviceDetail = window.__sangamDeviceAuthDetail;
  // P9-FLOW: first screen is pure welcome (artwork, Namaste/shloka,
  // language, Begin — no fields); click/tap/Enter shows sign-in with
  // the language carried through. Greeting off = plain sign-in. A
  // device warning must be seen at once, so it starts at sign-in.
  const welcomeModule = await (welcomePromise
    ?? import('./welcome.js').catch(() => null));
  if (welcomeModule) {
    _welcomeFlow = welcomeModule.initWelcomePanel(elements.authForm, {
      registering, startAtSignin: Boolean(deviceDetail),
    });
  } else {
    // Panel files unreachable (stale copy): plain sign-in still works.
    _welcomeFlow = null;
    document.getElementById('authWelcomeStage')?.classList.add('hidden');
    document.getElementById('authSigninStage')?.classList.remove('hidden');
  }
  const paintAuthWords = () => {
    elements.authTitle.textContent = t(registering ? 'welcome_create_account' : 'welcome_sign_in');
    elements.authSubmit.textContent = t(registering ? 'welcome_create' : 'welcome_signin_btn');
  };
  elements.authForm.addEventListener('sangam:welcome-lang', paintAuthWords);
  paintAuthWords();
  elements.authDescription.textContent = registering
    ? 'Create your account on this device to protect your chats and settings.'
    : 'Sign in to pick up your chats on this device.';
  elements.authConfirmWrap.classList.toggle('hidden', !registering);
  elements.authConfirmPassword.required = registering;
  // P7-2: the code field starts hidden; it appears only when the
  // server answers totp_required after a correct password.
  elements.authTotpWrap?.classList.add('hidden');
  if (elements.authTotp) elements.authTotp.value = '';
  // REF-3 (M-P22): the password rules are visible on the form before
  // submit, not discovered from the first failed submit.
  elements.authPasswordRules?.classList.toggle('hidden', !registering);
  if (registering) {
    elements.authPassword.setAttribute('aria-describedby', 'authPasswordRules');
  } else if (elements.authPassword.getAttribute('aria-describedby') === 'authPasswordRules') {
    elements.authPassword.removeAttribute('aria-describedby');
  }
  elements.authPassword.autocomplete = registering ? 'new-password' : 'current-password';
  elements.authForm.dataset.mode = registering ? 'register' : 'login';
  elements.authForgotLink.classList.toggle('hidden', registering);
  // P7-2b: on a LAN address, pairing is the no-password path in.
  const onLan = !['localhost', '127.0.0.1', '::1'].includes(window.location.hostname);
  elements.authPairLink?.classList.toggle('hidden', !onLan || registering);
  if (deviceDetail) {
    const messages = {
      device_revoked: 'This device was revoked on the laptop — pair again from Settings → Devices there.',
      device_expired: "This device's access expired — pair again from Settings → Devices on the laptop.",
      lan_disabled: 'LAN access is off on your laptop — turn it on in Settings → Devices.',
    };
    if (messages[deviceDetail]) {
      showAuthError(elements.authError, [elements.authUsername], messages[deviceDetail]);
    }
  }
  elements.authForm.classList.remove('hidden');
  // Focus lives with the stage (welcome.js): Begin on the welcome
  // step, username once sign-in shows — never scroll past the art.
  _welcomeFlow?.present();
}

/**
 * Set user profile in UI.
 */
function setProfile(username) {
  if (elements.profileName) elements.profileName.textContent = username;
  if (elements.profileAvatar) elements.profileAvatar.textContent = username.slice(0, 1).toUpperCase();

  // Update popup profile info from cache
  if (elements.profilePopupName) elements.profilePopupName.textContent = username;
  if (elements.profilePopupAvatar) elements.profilePopupAvatar.textContent = username.slice(0, 1).toUpperCase();
  if (elements.profilePopupEmail) elements.profilePopupEmail.textContent = 'Personal workspace';
}

/**
 * Start the main application after auth.
 * This will be overridden by main app.
 */
let startApplication = () => {
  // No-op — overridden by setStartApplicationCallback
};

/**
 * Set the startApplication callback.
 */
export function setStartApplicationCallback(fn) {
  startApplication = fn;
}

/**
 * Submit login/register form.
 */
async function submitAuthForm(event) {
  event.preventDefault();
  // Enter on the pure-welcome step means "Begin", never a submit.
  if (elements.authForm.dataset.stage === 'welcome') {
    _welcomeFlow?.advance();
    return;
  }
  const registering = elements.authForm.dataset.mode === 'register';
  const username = elements.authUsername.value.trim();
  const password = elements.authPassword.value;

  clearAuthError(elements.authError,
    [elements.authUsername, elements.authPassword, elements.authConfirmPassword,
     elements.authTotp]);

  if (registering && password !== elements.authConfirmPassword.value) {
    showAuthError(elements.authError,
      [elements.authConfirmPassword, elements.authPassword],
      'Passwords do not match.');
    return;
  }

  elements.authSubmit.disabled = true;
  elements.authSubmit.setAttribute('aria-busy', 'true');
  elements.authSubmit.textContent = registering ? 'Creating account…' : 'Signing in…';

  try {
    const payload = { username, password };
    const totpCode = elements.authTotp?.value.trim();
    if (!registering && totpCode) payload.totp_code = totpCode;
    const response = await fetch(`${getApiBaseUrl()}/auth/${registering ? 'register' : 'login'}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    let data = {};
    try { data = await response.json(); } catch { data = {}; }
    if (!response.ok && data.detail === 'totp_required') {
      // P7-2: password was right; this account also needs a code.
      elements.authTotpWrap?.classList.remove('hidden');
      showAuthError(elements.authError, [elements.authTotp],
        'Enter the 6-digit code from your authenticator app (or a recovery code).');
      return;
    }
    if (!response.ok) {
      const err = new Error(plainAuthMessage(null, response.status, data.detail));
      err.httpStatus = response.status;
      err.detail = data.detail;
      throw err;
    }

    if (apiIsCrossOrigin()) localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, data.access_token);
    else localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
    setProfile(data.username);
    markKnownUser();
    hideAuthOverlay();
    initSettingsAccount(data.username);
    // Carry the welcome language choice into a NEW account when the
    // settings schema has that option; otherwise it stays stored on
    // this device until its pack lands (honest, never dropped).
    // FIX14-E2E: never on a returning login — the welcome default
    // (navigator language, persisted on first paint) overwrote the
    // account's saved language (hi -> en) on every fresh-device
    // sign-in. The saved account language is the source of truth;
    // Settings is where a returning user changes it.
    if (registering) setSetting('language', storedWelcomeLang());
    initDraftRecovery(data.username);
    initDocumentDraftRecovery(data.username);
    initTunePresetAccount(data.username);
    restoreWorkspaceSession(data.username);
    showToast({ type: 'success', title: registering ? 'Account created' : 'Signed in', message: `Welcome, ${data.username}.` });
    startApplication();
  } catch (err) {
    // Focus the field the person must change: a weak password is a
    // password problem, not a username problem (measured: focus
    // landed on Username and the password sat untouched).
    // P51B108-C: mark only the field the message actually names.
    // A weak-password error also marked the (fine) username
    // aria-invalid; "Invalid username or password" names both.
    const msg = err.message || '';
    const fields = /authentication code|totp|recovery code/i.test(msg)
      && !elements.authTotpWrap?.classList.contains('hidden')
      ? [elements.authTotp]
      : /username or password/i.test(msg)
      // P51B120-H: both marked, but focus the password — the username
      // is visible to check, the password is the one to retype.
      ? [elements.authPassword, elements.authUsername]
      : /password/i.test(msg) ? [elements.authPassword]
      : /username/i.test(msg) ? [elements.authUsername]
      : [elements.authUsername, elements.authPassword];
    showAuthError(elements.authError, fields,
      plainAuthMessage(err, err.httpStatus, err.detail));
  } finally {
    elements.authSubmit.disabled = false;
    elements.authSubmit.removeAttribute('aria-busy');
    elements.authSubmit.textContent = t(registering ? 'welcome_create' : 'welcome_signin_btn');
  }
}

/**
 * Show login form (from forgot/reset forms).
 */
function showLoginForm() {
  elements.authForm.classList.remove('hidden');
  _welcomeFlow?.showSignin();
  // P51B117-C: Back landed on the already-filled username; the next
  // word needed is the password (empty username still lands there).
  if (!_resetDone && elements.authUsername.value.trim()) {
    elements.authPassword.focus();
  }
  clearAuthError(elements.authResetError,
    [elements.authResetToken, elements.authResetPassword,
     elements.authResetConfirm]);
  if (_resetDone) {
    // P51B108-C: the old (wrong) password sat in the sign-in field
    // after a successful reset — typing the new one appended to it
    // and failed. Clear it and land focus where the next word goes.
    _resetDone = false;
    elements.authPassword.value = '';
    if (elements.authConfirmPassword) elements.authConfirmPassword.value = '';
    if (elements.authTotp) elements.authTotp.value = '';
    elements.authPassword.focus();
  }
  elements.authForgotForm.classList.add('hidden');
  elements.authResetForm.classList.add('hidden');
  elements.authForgotError.classList.add('hidden');
  elements.authResetError.classList.add('hidden');
  elements.authResetSuccess.classList.add('hidden');
  elements.authTokenBox.classList.add('hidden');
}

/**
 * Initialize auth event listeners.
 */
export function initAuth() {
  elements.authForm?.addEventListener('submit', submitAuthForm);

  // The overlay claims aria-modal="true" and the shell behind it is
  // inert, but Tab still escaped to <body> (measured on the welcome
  // step: Begin -> BODY -> Language). Cycle Tab inside the overlay.
  // Refine E: tabIndex >= 0 — the hidden language select counted
  // as "first", so Tab landed on an invisible control.
  elements.authOverlay?.addEventListener('keydown', (e) => {
    if (e.key !== 'Tab') return;
    const focusable = [...elements.authOverlay.querySelectorAll(
      'button:not([disabled]), a[href], input:not([disabled]), '
      + 'select:not([disabled]), textarea:not([disabled]), '
      + '[tabindex]:not([tabindex="-1"])')]
      .filter((el) => el.tabIndex >= 0 && el.offsetParent !== null
        && !el.closest('.hidden'));
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    } else if (!focusable.includes(document.activeElement)) {
      e.preventDefault();
      first.focus();
    }
  });

  // Forgot password button
  elements.authForgotBtn?.addEventListener('click', () => {
    elements.authForm.classList.add('hidden');
    elements.authForgotForm.classList.remove('hidden');
    elements.authOverlay.setAttribute('aria-labelledby', 'authForgotTitle');
    // P51B108-C: the username just typed on sign-in is the one to
    // reset — carry it instead of making the person type it again.
    elements.authForgotUsername.value = elements.authUsername.value.trim();
    elements.authForgotUsername.disabled = false;
    clearAuthError(elements.authForgotError, [elements.authForgotUsername]);
    elements.authTokenBox.classList.add('hidden');
    elements.authTokenText.textContent = '';
    elements.authForgotSubmit.classList.remove('hidden');
    elements.authForgotSubmit.textContent = 'Show my reset code';
    elements.authForgotSubmit.disabled = false;
    elements.authForgotUsername.focus();
  });

  // Back to sign in from forgot form
  elements.authForgotBack?.addEventListener('click', showLoginForm);

  // Back to sign in from reset form
  elements.authResetBack?.addEventListener('click', showLoginForm);

  // Submit forgot password
  elements.authForgotSubmit?.addEventListener('click', async () => {
    const username = elements.authForgotUsername.value.trim();
    if (!username) {
      showAuthError(elements.authForgotError,
        [elements.authForgotUsername], 'Please enter your username.');
      return;
    }
    elements.authForgotError.classList.add('hidden');
    elements.authForgotSubmit.disabled = true;
    elements.authForgotSubmit.textContent = 'Making your code…';

    try {
      const res = await apiFetch('/auth/forgot-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username }),
      });
      const data = await res.json();
      if (data.reset_token) {
        // P51B124-C: a corrected username (the sign-in one was
        // wrong) must carry back — Back/re-forgot restored the
        // stale wrong name, and sign-in after the reset failed.
        if (elements.authUsername.value.trim() !== username) {
          elements.authUsername.value = username;
          clearAuthError(elements.authError,
            [elements.authUsername, elements.authPassword]);
        }
        elements.authTokenText.textContent = data.reset_token;
        elements.authTokenBox.classList.remove('hidden');
        elements.authForgotSubmit.classList.add('hidden');
        // P51B108-C: the code belongs to this username. Lock the
        // field so editing it (or Enter, which re-clicked the
        // hidden submit) cannot silently mint a new code, burn the
        // 3-per-hour forgot limit, and invalidate the saved one.
        elements.authForgotUsername.disabled = true;
        clearAuthError(elements.authForgotError,
          [elements.authForgotUsername]);
        elements.authContinueReset?.focus();
      } else {
        // Username didn't exist — stay vague (no enumeration), but
        // in plain words a beginner can act on.
        const vague = /would be issued/i.test(data.message || '');
        showAuthError(elements.authForgotError,
          [elements.authForgotUsername],
          vague
            ? 'No reset code was made for that username. Check it and try again.'
            : data.message || 'Could not process request.');
      }
    } catch (err) {
      showAuthError(elements.authForgotError,
        [elements.authForgotUsername],
        plainAuthMessage(err, err.status, err.detail));
    } finally {
      elements.authForgotSubmit.disabled = false;
      elements.authForgotSubmit.textContent = 'Show my reset code';
    }
  });

  // Copy reset token. P51B117-C: a second click captured the
  // transient label as the "original" and restored to it forever
  // ("Selected — long-press to copy" stuck). One timer, fixed label.
  let copyTimer;
  const copyLabel = elements.authCopyToken?.innerHTML;
  const flashCopy = (html, ms) => {
    elements.authCopyToken.innerHTML = html;
    clearTimeout(copyTimer);
    copyTimer = setTimeout(() => {
      elements.authCopyToken.innerHTML = copyLabel;
    }, ms);
  };
  elements.authCopyToken?.addEventListener('click', async () => {
    try {
      await copyTextToClipboard(elements.authTokenText.textContent);
      flashCopy('<i class="fa-solid fa-check" aria-hidden="true"></i> Copied!', 2000);
    } catch {
      // Fallback: select the text
      const range = document.createRange();
      range.selectNodeContents(elements.authTokenText);
      const sel = window.getSelection();
      sel?.removeAllRanges();
      sel?.addRange(range);
      // P51B108-C: on a phone (LAN http has no clipboard API)
      // there is no Ctrl+C — say the gesture that exists there.
      flashCopy(window.matchMedia?.('(pointer: coarse)').matches
        ? 'Selected — long-press to copy' : 'Selected — press Ctrl+C', 2500);
    }
  });

  // Continue to reset form
  elements.authContinueReset?.addEventListener('click', () => {
    elements.authForgotForm.classList.add('hidden');
    elements.authResetForm.classList.remove('hidden');
    elements.authOverlay.setAttribute('aria-labelledby', 'authResetTitle');
    elements.authResetToken.value = elements.authTokenText.textContent;
    elements.authResetPassword.value = '';
    elements.authResetConfirm.value = '';
    // P51B117-C: a finished reset disabled every field and hid the
    // submit; a second reset in the same visit was a dead form
    // (focus <body>, stale success text). Re-arm it whole.
    for (const el of [elements.authResetToken, elements.authResetPassword,
        elements.authResetConfirm]) el.disabled = false;
    elements.authResetSubmit.classList.remove('hidden');
    clearAuthError(elements.authResetError,
      [elements.authResetToken, elements.authResetPassword,
       elements.authResetConfirm]);
    elements.authResetSuccess.textContent = '';
    elements.authResetSuccess.classList.add('hidden');
    elements.authResetPassword.focus();
  });

  // Submit reset password
  elements.authResetSubmit?.addEventListener('click', async () => {
    const token = elements.authResetToken.value.trim();
    const password = elements.authResetPassword.value;
    const confirm = elements.authResetConfirm.value;

    elements.authResetError.classList.add('hidden');
    elements.authResetSuccess.classList.add('hidden');

    if (!token) {
      showAuthError(elements.authResetError,
        [elements.authResetToken], 'Please enter the reset code.');
      return;
    }
    if (password.length < 10) {
      showAuthError(elements.authResetError,
        [elements.authResetPassword],
        'Password must be at least 10 characters.');
      return;
    }
    if (password !== confirm) {
      showAuthError(elements.authResetError,
        [elements.authResetConfirm, elements.authResetPassword],
        'Passwords do not match.');
      return;
    }

    elements.authResetSubmit.disabled = true;
    elements.authResetSubmit.textContent = 'Resetting…';

    try {
      const res = await apiFetch('/auth/reset-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reset_token: token, new_password: password }),
      });
      const data = await res.json();
      elements.authResetSuccess.textContent = data.message || 'Password reset successfully!';
      elements.authResetSuccess.classList.remove('hidden');
      _resetDone = true;
      elements.authResetSubmit.classList.add('hidden');
      elements.authResetToken.disabled = true;
      elements.authResetPassword.disabled = true;
      elements.authResetConfirm.disabled = true;
      elements.authResetBack?.focus();
    } catch (err) {
      // A weak new password belongs to the password field; a bad
      // token belongs to the token field.
      const field = /password/i.test(err.message || '')
        ? elements.authResetPassword : elements.authResetToken;
      showAuthError(elements.authResetError, [field],
        plainAuthMessage(err, err.status, err.detail));
    } finally {
      elements.authResetSubmit.disabled = false;
      elements.authResetSubmit.textContent = 'Reset password';
    }
  });

  // FIX18-CONTENT: forgot/reset are not <form>s, so Enter in a
  // field did nothing. Enter means the step's main button.
  for (const [form, submit] of [[elements.authForgotForm, elements.authForgotSubmit],
      [elements.authResetForm, elements.authResetSubmit]]) {
    form?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.matches('input')) {
        e.preventDefault();
        // P51B108-C: a hidden submit (code already issued, reset
        // already done) must not fire again from Enter.
        if (submit && !submit.disabled
            && !submit.classList.contains('hidden')) submit.click();
      }
    });
  }

  // Retry auth connection
  elements.authRetryBtn?.addEventListener('click', () => { initializeAuth(); });
}
