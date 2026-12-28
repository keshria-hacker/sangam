/**
 * Auth feature - Authentication overlay, login, register, password reset.
 */

import { getApiBaseUrl, apiFetch, apiIsCrossOrigin } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import {
  popOverlayHistory, pushOverlayHistory, trapFocus,
} from '../../shared/focus_trap.js';
import { STORAGE_KEYS } from '../../shared/constants.js';
import { initSettingsAccount, setSetting } from '../../shared/settings_store.js';
import { t } from '../../shared/i18n.js';
import { copyTextToClipboard } from '../../shared/utils.js';
import { addPasswordShowHide } from '../../shared/password_toggle.js';  // RAU-B
// FIX18-SPEED: the welcome panel lazy-loads (see initializeAuth);
import { isReturningUser, markKnownUser, storedWelcomeLang } from './welcome_store.js';
import { restoreWorkspaceSession } from '../tabs/tabs.js';
import { clearDraftRecoveryForLogout, hasSavedDraftsForLogout, initDraftRecovery } from '../chat/draft_recovery.js';
import { initTunePresetAccount } from '../composer/popovers.js';

// Document-draft recovery lazy-loads after sign-in; one shared
// promise keeps init/disable ordered.
let _documentDrafts = null;
function loadDocumentDrafts() {
  _documentDrafts ??= import('../create/document_drafts.js')
    .catch(() => null);
  return _documentDrafts;
}
function initDocumentDraftRecovery(username) {
  void loadDocumentDrafts().then((m) => m?.initDocumentDraftRecovery(username));
}
function clearDocumentDraftsForLogout() {
  if (_documentDrafts) {
    void _documentDrafts.then((m) => m?.clearDocumentDraftsForLogout());
  }
}

// Form words lazy-load like above.
let _formDrafts = null;
function initFormDraftAccount(username) {
  _formDrafts ??= import('../../shared/inline_editor_back.js').catch(() => null);
  void _formDrafts.then((m) => m?.initFormDraftAccount(username));
}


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
/* RJ */
let _authSubmitting = false;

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
    authUsernameRules: $('#authUsernameRules'),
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
  const target = fields.find(Boolean);
  target?.focus();
  // RJ
  try { target?.select?.(); } catch { /* ok */ }
}

/* RJ */
function passwordRuleError(password) {
  // RAH-B/judge: edge space/invisible char traps the account.
  if (password !== password.trim()
      || /^[\u200b-\u200d\ufeff\u2060\u00ad]|[\u200b-\u200d\ufeff\u2060\u00ad]$/.test(password)) {
    return 'Your password starts or ends with a space or '
      + 'invisible character — remove it and try again.';
  }
  // RAI-B: invisible inside / quote-wrapped paste traps too.
  if (/[\u200b-\u200d\ufeff\u2060\u00ad\u200e\u200f\u202a-\u202e\u2066-\u2069\u00a0\u2009\u200a\u202f\u205f\u3000\t\n\r\x00\x07\x1b\x7f]/.test(password)) {
    return 'Your password has an invisible character in it, '
      + 'probably from copying it — type it by hand and try again.';
  }
  if (/^(\*\*|__|~~)[\s\S]+(\*\*|__|~~)$/.test(password)
      || (password.length >= 2
        && ({ '"': '"', "'": "'", '`': '`', '\u201c': '\u201d',
              '\u2018': '\u2019', '(': ')', '[': ']', '{': '}',
              '<': '>', '*': '*', '_': '_' })[password[0]]
          === password[password.length - 1])) {
    return 'Your password looks wrapped in quotes or marks from '
      + 'copying it — remove the wrapping at both ends.';
  }
  const rules = [[password.length >= 10, 'at least 10 characters'],
    [/\p{Lu}/u.test(password), 'at least one uppercase letter'],
    [/\p{Ll}/u.test(password), 'at least one lowercase letter'],
    [/\p{Nd}/u.test(password), 'at least one digit']];
  const bad = rules.find(([ok]) => !ok);
  return bad ? `Password must contain ${bad[1]}.` : null;
}

// RAN-B/judge: one username paste cleaner for sign-in and
// forgot (server mirror).
function cleanUsernamePaste(value) {
  return String(value || '').normalize('NFKC')
    .replace(/[\u200b-\u200d\ufeff\u2060\u00ad\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, '')
    .trim()
    // RAP-B: a markdown table row ("| Username | beginner |")
    // mirrors the server — the name is the last cell.
    .replace(/^\|(?:[^|]*\|)?\s*([^|]+?)\s*\|$/, '$1')
    // RAP judge: "(Username: …)" / "[Username] …" mirror.
    .replace(/^\((.+)\)$/, '$1')
    .replace(/^‹(.+)›$/, '$1')  // RAS-B mirror
    .replace(/^„(.+)“$/, '$1')  // RAT-B low-quote mirror
    .replace(/^‚(.+)‘$/, '$1')
    .replace(/^[’”](.+)[’”]$/, '$1')  // RAU-B closing quotes
    .replace(/^([‘“])(.+)\1$/, '$2')  // RAV-B opening quotes
    // RAW-B wraps mirror.
    .replace(/^»(.+)«$/, '$1').replace(/^›(.+)‹$/, '$1')
    .replace(/^《(.+)》$/, '$1')  // RAW judge double-angle
    // RAX-B wraps mirror.
    .replace(/^〔(.+)〕$/, '$1').replace(/^〖(.+)〗$/, '$1')
    .replace(/^❝(.+)❞$/, '$1').replace(/^⟨(.+)⟩$/, '$1')
    .replace(/^〝(.+)〞$/, '$1')
    .replace(/^[〚〘❮⟦⟪❰❴⦃⦅⁅❲❬❨❪⸢⸤⸨⟬❛（［｛﹙﹛﹝｢﹁﹃＂＇｀＜﹤︵︷︹︻︽︿⁽₍﹇「『](.+)[〛〙❯⟧⟫❱❵⦄⦆⁆❳❭❩❫⸣⸥⸩⟭❜）］｝﹚﹜﹞｣﹂﹄＂＇｀＞﹥︶︸︺︼︾﹀⁾₎﹈」』]$/, '$1')  // RBA-B  // RAY-B, RAZ-B    .replace(/^‚(.+)‚$/, '$1').replace(/^„(.+)„$/, '$1')
    .replace(/^‘(.+)"$/, '$1').replace(/^"(.+)‘$/, '$1')
    .replace(/^“(.+)'$/, '$1').replace(/^'(.+)”$/, '$1')
    .replace(/^•(?=[A-Za-z0-9])/, '')  // RAU-B bullet, space lost
    .replace(/^\[(?:username|user\s+name|user|login\s+id|login|account|handle|id)\]\s*/i, '')
    // RAO-B: heading/bullet/bold/fullwidth-colon labels.
    .replace(/^(?:#{1,6}|[-*+]\s+\[[ xX]\]|[-*+•·→➜>▶⇒»›◦▪–—]|\d+[.)]|[\u{1f300}-\u{1faff}\u2600-\u27ff]\ufe0f?)\s+/u, '')
    .replace(/^(?:\*\*|__|\*)(.+?)(?:\*\*|__|\*)\s*/s, '$1 ')
    // RAP-B: "Sign in as …", semicolon/arrow/tab labels mirror.
    .replace(/^(?:sign(?:ed)?\s+in|log(?:ged)?\s+in|login|registered)\s+as\s+/i, '')  // RAT-B
    // RAQ-B: labels/wrapping mirror the server.
    .replace(/^(?:(?:your|my)\s+)?(?:username|user\s+name|user\s+id|user|login\s+id|login|account|handle|id|account\s+name|login\s+name|sign[- ]in\s+name|full\s+name|profile\s+name|user-?id|email\s*\/\s*username|username\s*\/\s*email|email\s+or\s+username|screen\s+name|display\s+name|member\s+name|account\s+id|sign[-\s]?in\s+id|log-?in\s+name|sangam\s+(?:username|user\s+name|login|account)|login\s+username|account\s+username|member\s+id|profile\s+id|customer\s+name|owner\s+name|user\s+login|login\s+handle|profile\s+username|person\s+name|account\s+holder|registered\s+name|login\s+user|name|enter\s+username|student\s+name|employee\s+name|nickname|user\s+handle|account\s+login|member\s+username|customer\s+id|student\s+id|employee\s+id|roll\s+number|candidate\s+name|applicant\s+name|login\s+account|profile\s+handle|chat\s+name|display\s+username|(?:first|pen|client|teacher|parent|guardian)\s+name|(?:registration|admission|enrollment)\s+number|(?:author|writer|patient|vendor|seller|manager|short|given|nick)\s+name|(?:admin|staff|real|legal|official)\s+name|enrolment\s+number|(?:roll|admission)\s+no|(?:portal|website|app|chat)\s+username|(?:member|profile)\s+login|online\s+id|account\s+holder\s+name|(?:candidate|applicant)\s+id|seat\s+number|(?:exam|student|class)\s+roll|(?:member|customer)\s+number|(?:chosen|preferred)\s+name|(?:teacher|staff|library|exam|application|registration|enrollment)\s+id|application\s+(?:number|no)|(?:employee|customer|owner|admin|school|college|chosen|preferred|new|candidate|applicant|student)\s+username|(?:login|registered|member|account|user)\s+email|(?:display|screen|chat)\s+id|handle\s+name|(?:parent|guardian|mentor|alumni|intern|trainee|scholar|learner|pupil|tutor|coach)\s+id|(?:guest|personal|primary|main|official)\s+username|(?:school|college|work|personal|primary|contact)\s+email|(?:user|employee|staff|library)\s+number|public\s+name)\s*(?:is\s+|\s*(?:->|=>|→|➜|⇒)\s*|[:=：;|]\s*|\s*>\s*|\s+[-–—]\s+|\t\s*)/i, '')
    .trim().replace(/[,;.!?…。]+$/, '')
    .trim().replace(/^(\*\*|__|~~|==|\|\||["'`~\u201c\u2018\u201e\u201a\u2019\u201d(\[{<«‹【「『〈《〔〖❝⟨〝〚〘❮⟦⟪❰❴⦃⦅⁅❲❬❨❪⸢⸤⸨⟬❛（［｛﹙﹛﹝｢])+|(\*\*|__|~~|==|\|\||["'`~\u201d\u2019\u201c\u2018)\]}>»›】」』〉》〕〗❞⟩〞〛〙❯⟧⟫❱❵⦄⦆⁆❳❭❩❫⸣⸥⸩⟭❜）］｝﹚﹜﹞｣])+$/g, '').trim()  // RAT-B low quotes
    .replace(/^@(?=[^@]+$)/, '')
    .replace(/^[.,;:!?…。]+|[.,;:!?…。]+$/g, '');
}

// RAH-B/judge: paste wrapping is not part of the reset code.
// RAN-B: clean the label BEFORE removing spaces — stripping
// spaces first sent "Resetcode:X", a shape no server cleaner
// matches, so an exact code refused.
function cleanResetCode(raw) {
  let text = String(raw || '').trim();
  for (let round = 0; round < 6; round += 1) {
    const before = text;
    text = text
      // RAZ-B: fresh-wrap whole label mirror — strip the
      // wrap so the label below can match.
      .replace(/^[⸢⸤⸨⟬❛（［｛﹙﹛﹝｢﹁﹃＂＇｀＜﹤︵︷︹︻︽︿⁽₍﹇](.+)[⸣⸥⸩⟭❜）］｝﹚﹜﹞｣﹂﹄＂＇｀＞﹥︶︸︺︼︾﹀⁾₎﹈]$/, '$1')  // RBA-B
      // RAP-B: table row, semicolon/arrow labels and
      // "Your code is …" mirror the server shapes.
      .replace(/^\|(?:[^|]*\|)?\s*([^|]+?)\s*\|$/, '$1')
      .replace(/^(?:#{1,6}|[-*+]\s+\[[ xX]\]|[-*+•·→➜>▶⇒»›◦▪–—]|\d+[.)]|[\u{1f300}-\u{1faff}\u2600-\u27ff]\ufe0f?)\s+/u, '')
      .replace(/^(?:\*\*|__|\*)(.+?)(?:\*\*|__|\*)\s*/s, '$1 ')
      .replace(/^•(?=[A-Za-z0-9])/, '')  // RAU-B bullet, space lost
      // RAQ-B: labels/wrapping mirror the server.
      .replace(/^(?:(?:your|my)\s+)?(?:password\s+)?(?:reset[\s-]+code|recovery\s+code|reset\s+token|one[- ]time\s+reset\s+code|forgot[\s-]+password\s+code|reset\s+password\s+code|forgotten\s+password\s+code|account\s+reset\s+code|new\s+password\s+code|password\s+code|change\s+password\s+code|reset\s+pin|recovery\s+pin|forgotten\s+code|temporary\s+password|temp\s+password|unlock\s+code|reset\s+password\s+pin|forgot\s+password\s+pin|change\s+password\s+pin|new\s+password\s+pin|account\s+recovery\s+code|recovery\s+password|forgot\s+pin|reset\s+otp|recovery\s+otp|unlock\s+pin|temporary\s+pin|forgotten\s+pin|new\s+pin|secret\s+pin|one[\s-]+time\s+pin|temporary\s+code|temp\s+pin|new\s+code|change\s+pin|account\s+recovery\s+pin|security\s+pin|verification\s+pin|email\s+code|mail\s+code|inbox\s+code|(?:fresh|account|login|sign-?in|access|entry|auth|confirmation|confirm)\s+(?:pin|code)|temp\s+code|fresh\s+code|(?:security|backup|sms|whatsapp|mobile|phone|device|app|authenticator|2fa|mfa)\s+code|(?:latest|active|working|live)\s+code|(?:latest|active)\s+pin|single[-\s]use\s+(?:code|pin)|(?:current|valid|given|sent|received|message|text|verify|activation|invite|join)\s+code|(?:temporary|temp|one[-\s]time|security|verification|confirm|email|sms|mobile|phone|whatsapp|app|device|authenticator|2fa|mfa|backup|login|sign[-\s]?in|access|entry|auth)\s+otp|(?:current|valid|given|sent|received|message|text|verify|activation|invite|join)\s+pin|given\s+otp|(?:email|sms|mobile|phone|app|backup|authenticator|2fa|mfa|whatsapp)\s+pin|(?:user|member|student|school|college|office|work|home|personal|private|secret|secure|safety|identity)\s+code|recovery\s+token|recovery|reset|token)\s*(?:is\s+|\s*(?:->|=>|→|➜|⇒)\s*|[:=：;|]\s*|\s*>\s*|\s+[-–—]\s+)/i, '')
      .replace(/^(?:your\s+)?code\s*(?:is\s+|\s*(?:->|=>|→|➜|⇒)\s*|[:=：;|]\s*|\s*>\s*|\s+[-–—]\s+)/i, '')
      .trim();
    if (text === before) break;
  }
  text = text
    .replace(/[\s\u200b\ufeff\u2060\u00ad]+/g,'')
    .replace(/([)\]])[.,;]+$/, '$1')
    .replace(/[.,;:!?…。]+$/, '');
  let changed = true;
  while (changed && text.length >= 2) {
    changed = false;
    for (const [opener, closer] of [['**', '**'], ['__', '__'],
        ['"', '"'], ["'", "'"], ['`', '`'], ['\u201c', '\u201d'],
        ['<', '>'], ['(', ')'], ['[', ']'], ['{', '}'],
        ['«', '»'], ['‹', '›'], ['【', '】'], ['~~', '~~'], ['||', '||'],
        ['==', '=='], ['「', '」'], ['『', '』'], ['〈', '〉'],
        ['\u201e', '\u201c'], ['\u201a', '\u2018'],  // RAT-B
        ['\u2019', '\u2019'], ['\u201d', '\u201d'],  // RAU-B
        ['‘', '‘'], ['“', '“'],  // RAV-B opening quotes
        ['»', '«'], ['›', '‹'], ['‚', '‚'], ['„', '„'], ['《', '》'],  // RAW-B/judge
        ['〔', '〕'], ['〖', '〗'], ['❝', '❞'], ['⟨', '⟩'], ['〝', '〞'],  // RAX-B
        ['〚', '〛'], ['〘', '〙'], ['❮', '❯'], ['⟦', '⟧'], ['⟪', '⟫'],
        ['❰', '❱'], ['❴', '❵'], ['⦃', '⦄'], ['⦅', '⦆'], ['⁅', '⁆'], ['❲', '❳'], ['❬', '❭'], ['❨', '❩'], ['❪', '❫'],  // RAY-B
        ['⸢', '⸣'], ['⸤', '⸥'], ['⸨', '⸩'], ['⟬', '⟭'], ['❛', '❜'], ['（', '）'], ['［', '］'], ['｛', '｝'], ['﹙', '﹚'], ['﹛', '﹜'], ['﹝', '﹞'], ['｢', '｣'], ['﹁', '﹂'], ['﹃', '﹄'], ['＂', '＂'], ['＇', '＇'], ['｀', '｀'], ['＜', '＞'], ['﹤', '﹥'], ['︵', '︶'], ['︷', '︸'], ['︹', '︺'], ['︻', '︼'], ['︽', '︾'], ['︿', '﹀'], ['⁽', '⁾'], ['₍', '₎'], ['﹇', '﹈'],  // RAZ-B, RAZ judge, RBA-B
        ['‘', '"'], ['"', '‘'], ['“', "'"], ["'", '”'],
        ['\u2018', '\u2019']]) {
      if (text.startsWith(opener) && text.endsWith(closer)
          && text.length > opener.length + closer.length) {
        text = text.slice(opener.length, -closer.length);
        changed = true;
        break;
      }
    }
  }
  return text.replace(/[.,;:!?…。]+$/, '');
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
      clearDocumentDraftsForLogout();
      initFormDraftAccount(null);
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
      // RAC-B: signing out clears the unsent composer draft
      // (privacy on a shared device) — say so before it happens.
      message: 'You will need to sign in again to use Sangam on this device.'
        + (document.getElementById('messageInput')?.value.trim()
          ? ' Your unsent message in the box will be cleared.'
          : hasSavedDraftsForLogout()
            ? ' Your unsent saved message(s) will be cleared.' : ''),
      confirmLabel: 'Sign out',
      danger: false,
    });
    if (approvedLogout) {
      await logout();
    }
  }, { signal: sig });

  // REF-5 (D-REF-5-A6): one Settings destination. Account Settings opens
  elements.accountSettingsBtn?.addEventListener('click', () => {
    hideProfilePopup();
    import('../tabs/tabs.js').then((m) => m.showToolSection('settings', 'privacy-overview')).catch(() => {});
  }, { signal: sig });

  // Preferences opens the schema-driven Settings page (General category).
  elements.preferencesBtn?.addEventListener('click', () => {
    hideProfilePopup();
    // RL-E speed: settings/open.js lazy-loads on this click instead
    // of riding first load (other entry points already do this).
    import('../settings/open.js').then((m) => m.openSettings());
  }, { signal: sig });

  // D-SB-19: Usage and Keyboard shortcuts live behind the profile click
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
  pushOverlayHistory(hideProfilePopup); // RL-E: Back closes it
  _releasePopupTrap = trapFocus(elements.profilePopup,
    { focusOnOpen: false, restoreFocus: false });
  elements.profileSection?.setAttribute('aria-expanded', 'true');
  // Focus first button inside popup
  const firstBtn = elements.profilePopup.querySelector('button');
  if (firstBtn) firstBtn.focus();
}

/** Hide the popup and restore focus */
function hideProfilePopup() {
  popOverlayHistory(hideProfilePopup);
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
  // RL-E: sign-in done — its Back-to-welcome history entry is spent.
  window.dispatchEvent(new Event('sangam:auth-hidden'));
}

/** Check the backend and open the saved account or the sign-in form. */
export async function initializeAuth() {
  initElements();
  initProfilePopup();

  // Show loading overlay
  elements.authOverlay.setAttribute('aria-labelledby', 'authLoadingText');
  showAuthOverlay();
  // FIX18-SPEED: first-run / signed-out visitors will see the welcome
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
  const token = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
  if (status.authenticated && typeof status.username === 'string' && status.username) {
    const { username } = status;
    setProfile(username);
    markKnownUser();
    hideAuthOverlay();
    initSettingsAccount(username);
    initDraftRecovery(username);
    initDocumentDraftRecovery(username);
    initFormDraftAccount(username);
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
    // Lane A: description repaints with the language (was English-only).
    elements.authDescription.textContent = t(registering
      ? 'create_account_desc' : 'sign_in_desc');
  };
  elements.authForm.addEventListener('sangam:welcome-lang', paintAuthWords);
  paintAuthWords();
  elements.authConfirmWrap.classList.toggle('hidden', !registering);
  elements.authConfirmPassword.required = registering;
  // P7-2: the code field starts hidden; it appears only when the
  elements.authTotpWrap?.classList.add('hidden');
  if (elements.authTotp) elements.authTotp.value = '';
  // REF-3 (M-P22): the password rules are visible on the form before
  elements.authPasswordRules?.classList.toggle('hidden', !registering);
  elements.authUsernameRules?.classList.toggle('hidden', !registering);
  if (registering) {
    elements.authPassword.setAttribute('aria-describedby', 'authPasswordRules');
    elements.authUsername.setAttribute('aria-describedby', 'authUsernameRules');
  } else {
    if (elements.authPassword.getAttribute('aria-describedby') === 'authPasswordRules') {
      elements.authPassword.removeAttribute('aria-describedby');
    }
    if (elements.authUsername.getAttribute('aria-describedby') === 'authUsernameRules') {
      elements.authUsername.removeAttribute('aria-describedby');
    }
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
  if (_authSubmitting) return;
  // Enter on the pure-welcome step means "Begin", never a submit.
  if (elements.authForm.dataset.stage === 'welcome') {
    _welcomeFlow?.advance();
    return;
  }
  const registering = elements.authForm.dataset.mode === 'register';
  // RAI-B: quoted/invisible username paste cleans like the server.
  // RAJ-B: sentence dots glued to the copied name clean too, so
  // registering ".beginner." does not trap the plain name later.
  // RAK-B/RAN-B: a copied label cleans like the server, so the
  // page never refuses what it accepts.
  const username = cleanUsernamePaste(elements.authUsername.value);
  const password = elements.authPassword.value;

  clearAuthError(elements.authError,
    [elements.authUsername, elements.authPassword, elements.authConfirmPassword,
     elements.authTotp]);

  // H1: the form is novalidate — a short/empty field used to get
  if (!/^[A-Za-z0-9_.-]{3,64}$/.test(username)) {
    showAuthError(elements.authError, [elements.authUsername],
      'Username needs 3–64 characters: letters, numbers, dots, '
      + 'hyphens or underscores — no spaces or @.');
    return;
  }
  if (!password) {
    showAuthError(elements.authError, [elements.authPassword],
      'Please enter your password.');
    return;
  }
  if (registering && passwordRuleError(password)) {
    showAuthError(elements.authError, [elements.authPassword],
      passwordRuleError(password));
    return;
  }
  if (registering && password !== elements.authConfirmPassword.value) {
    showAuthError(elements.authError,
      [elements.authConfirmPassword, elements.authPassword],
      'Passwords do not match.');
    return;
  }

  _authSubmitting = true;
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
    if (registering) setSetting('language', storedWelcomeLang());
    initDraftRecovery(data.username);
    initDocumentDraftRecovery(data.username);
    initFormDraftAccount(data.username);
    initTunePresetAccount(data.username);
    restoreWorkspaceSession(data.username);
    showToast({ type: 'success', title: registering ? 'Account created' : 'Signed in', message: `Welcome, ${data.username}.` });
    startApplication();
  } catch (err) {
    // Focus the field the person must change: a weak password is a
    const msg = err.message || '';
    // H1: told to sign in, the form stayed "Create account" with
    const duplicate = registering && /already exists/i.test(msg);
    if (duplicate) {
      elements.authForm.dataset.mode = 'login';
      elements.authConfirmWrap.classList.add('hidden');
      elements.authConfirmPassword.required = false;
      elements.authPasswordRules?.classList.add('hidden');
      elements.authUsernameRules?.classList.add('hidden');
      elements.authForgotLink.classList.remove('hidden');
      elements.authPassword.autocomplete = 'current-password';
      elements.authTitle.textContent = t('welcome_sign_in');
      elements.authDescription.textContent = t('sign_in_desc');
    }
    const fields = duplicate ? [elements.authPassword] : /authentication code|totp|recovery code/i.test(msg)
      && !elements.authTotpWrap?.classList.contains('hidden')
      ? [elements.authTotp]
      : /username or password/i.test(msg)
      // P51B120-H: both marked, but focus the password — the username
      ? [elements.authPassword, elements.authUsername]
      : /password/i.test(msg) ? [elements.authPassword]
      : /username/i.test(msg) ? [elements.authUsername]
      : [elements.authUsername, elements.authPassword];
    showAuthError(elements.authError, fields,
      plainAuthMessage(err, err.httpStatus, err.detail));
  } finally {
    _authSubmitting = false;
    elements.authSubmit.removeAttribute('aria-busy');
    elements.authSubmit.textContent = t(elements.authForm.dataset.mode === 'register' ? 'welcome_create' : 'welcome_signin_btn');
  }
}

// RAC-B: phone Back from forgot/reset was dead — the welcome
// step's Back closer swallowed it and the reset form stayed.
// Register the same return the on-screen button makes.
function backToSignin() {
  // RAO judge: Back carries the corrected forgot username
  // back to sign-in, so the fix is not typed twice.
  const corrected = cleanUsernamePaste(
    elements.authForgotUsername?.value);
  if (corrected) elements.authUsername.value = corrected;
  popOverlayHistory(backToSignin);
  showLoginForm();
}

/**
 * Show login form (from forgot/reset forms).
 */
function showLoginForm() {
  popOverlayHistory(backToSignin);
  elements.authForm.classList.remove('hidden');
  _welcomeFlow?.showSignin();
  // P51B117-C: Back landed on the already-filled username; the next
  if (!_resetDone && elements.authUsername.value.trim()) {
    elements.authPassword.focus();
    // RJ
    try { elements.authPassword.select(); } catch { /* ok */ }
  }
  clearAuthError(elements.authResetError,
    [elements.authResetToken, elements.authResetPassword,
     elements.authResetConfirm]);
  if (_resetDone) {
    // P51B108-C: the old (wrong) password sat in the sign-in field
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
  // RAC-B/RAF-B: a beginner typed a 10+ character password
  // (twice, to confirm) completely blind, and Caps Lock made
  // it silently differ. RAU-B: the shared Show/Hide + Caps
  // Lock helper every other secret box uses, instead of the
  // private copy that could drift from it.
  for (const id of ['authPassword', 'authConfirmPassword',
      'authResetPassword', 'authResetConfirm']) {
    addPasswordShowHide(document.getElementById(id), 'password');
  }

  // The overlay claims aria-modal="true" and the shell behind it is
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
    pushOverlayHistory(backToSignin); // RAC-B: Back = Back to sign in
    elements.authForm.classList.add('hidden');
    elements.authForgotForm.classList.remove('hidden');
    elements.authOverlay.setAttribute('aria-labelledby', 'authForgotTitle');
    // P51B108-C: the username just typed on sign-in is the one to
    // RAO-B: a username typed/corrected on the forgot form
    // survives Back + Forgot again; the sign-in words only
    // carry over into an empty forgot box.
    if (!elements.authForgotUsername.value.trim()) {
      elements.authForgotUsername.value = elements.authUsername.value.trim();
    }
    elements.authForgotUsername.disabled = false;
    clearAuthError(elements.authForgotError, [elements.authForgotUsername]);
    elements.authTokenBox.classList.add('hidden');
    elements.authTokenText.textContent = '';
    elements.authForgotSubmit.classList.remove('hidden');
    elements.authForgotSubmit.textContent = t('show_reset_code');
    elements.authForgotSubmit.disabled = false;
    elements.authForgotUsername.focus();
  });

  // Back to sign in from forgot form
  elements.authForgotBack?.addEventListener('click', backToSignin);

  // Back to sign in from reset form
  elements.authResetBack?.addEventListener('click', backToSignin);

  // Submit forgot password
  elements.authForgotSubmit?.addEventListener('click', async () => {
    // RAN-B: clean a pasted label/@/quotes like sign-in does,
    // instead of blocking the exact username as an email shape.
    const username = cleanUsernamePaste(
      elements.authForgotUsername.value);
    if (!username) {
      showAuthError(elements.authForgotError,
        [elements.authForgotUsername], 'Please enter your username.');
      return;
    }
    // RAH-B: an email address here only earned a vague "no code
    // was made". Name the real problem before asking the server.
    if (username.includes('@') || /\s/.test(username)) {
      showAuthError(elements.authForgotError,
        [elements.authForgotUsername],
        'Sangam uses a username, not an email address — and it '
        + 'has no spaces. Enter the username you chose when you '
        + 'created your account.');
      return;
    }
    elements.authForgotError.classList.add('hidden');
    elements.authForgotSubmit.disabled = true;
    elements.authForgotSubmit.textContent = t('loading');

    try {
      const res = await apiFetch('/auth/forgot-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username }),
      });
      const data = await res.json();
      if (data.reset_token) {
        // P51B124-C: a corrected username (the sign-in one was
        if (elements.authUsername.value.trim() !== username) {
          elements.authUsername.value = username;
          clearAuthError(elements.authError,
            [elements.authUsername, elements.authPassword]);
        }
        elements.authTokenText.textContent = data.reset_token;
        elements.authTokenBox.classList.remove('hidden');
        elements.authForgotSubmit.classList.add('hidden');
        // P51B108-C: the code belongs to this username. Lock the
        elements.authForgotUsername.disabled = true;
        clearAuthError(elements.authForgotError,
          [elements.authForgotUsername]);
        elements.authContinueReset?.focus();
      } else {
        // Username didn't exist — stay vague (no enumeration), but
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
      elements.authForgotSubmit.textContent = t('show_reset_code');
    }
  });

  // Copy reset token. P51B117-C: a second click captured the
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
      flashCopy(window.matchMedia?.('(pointer: coarse)').matches
        ? 'Selected — long-press to copy' : 'Selected — press Ctrl+C', 2500);
    }
  });

  // Continue to reset form
  elements.authContinueReset?.addEventListener('click', () => {
    pushOverlayHistory(backToSignin); // RAC-B: Back = Back to sign in
    elements.authForgotForm.classList.add('hidden');
    elements.authResetForm.classList.remove('hidden');
    elements.authOverlay.setAttribute('aria-labelledby', 'authResetTitle');
    elements.authResetToken.value = elements.authTokenText.textContent;
    elements.authResetPassword.value = '';
    elements.authResetConfirm.value = '';
    // P51B117-C: a finished reset disabled every field and hid the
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
    const token = cleanResetCode(elements.authResetToken.value);
    const password = elements.authResetPassword.value;
    const confirm = elements.authResetConfirm.value;

    elements.authResetError.classList.add('hidden');
    elements.authResetSuccess.classList.add('hidden');

    if (!token) {
      showAuthError(elements.authResetError,
        [elements.authResetToken], 'Please enter the reset code.');
      return;
    }
    if (passwordRuleError(password)) {
      showAuthError(elements.authResetError,
        [elements.authResetPassword],
        passwordRuleError(password));
      return;
    }
    if (password !== confirm) {
      showAuthError(elements.authResetError,
        [elements.authResetConfirm, elements.authResetPassword],
        'Passwords do not match.');
      return;
    }

    elements.authResetSubmit.disabled = true;
    elements.authResetSubmit.textContent = t('loading');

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
      const field = /password/i.test(err.message || '')
        ? elements.authResetPassword : elements.authResetToken;
      showAuthError(elements.authResetError, [field],
        plainAuthMessage(err, err.status, err.detail));
    } finally {
      elements.authResetSubmit.disabled = false;
      elements.authResetSubmit.textContent = t('reset_password');
    }
  });

  // FIX18-CONTENT: forgot/reset are not <form>s, so Enter in a
  for (const [form, submit] of [[elements.authForgotForm, elements.authForgotSubmit],
      [elements.authResetForm, elements.authResetSubmit]]) {
    form?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && e.target.matches('input')) {
        e.preventDefault();
        // P51B108-C: a hidden submit (code already issued, reset
        if (submit && !submit.disabled
            && !submit.classList.contains('hidden')) submit.click();
      }
    });
  }

  // Retry auth connection
  elements.authRetryBtn?.addEventListener('click', () => { initializeAuth(); });
}
