/* Round X lane B: phone Back is an opened inline editor's
   Cancel/close — the agent/prompt/Work pattern (RW-E/RV-E),
   shared by the research/documents/design/media editors that
   were never Back-registered. Back used to switch tab
   underneath and leave the editor open unseen (measured in
   real Chromium, desktop 1280 + phone 390: document editor,
   research plan card, studio Diagram/Subtitles, design
   guide, poster groups).

   One closer per editor element, re-armed in place when the
   editor re-renders, so nested editors (menu/dialog/details/
   cell edit inside the document editor) close top-first via
   the overlay stack. An editor the person already navigated
   away from does not swallow Back: the press continues to
   the previous tab. A close that refuses (dirty words kept,
   a save/decision in flight) re-arms with the closer it is
   handed. Manual closes disarm, so no dead Back remains.
   This module is imported only by lazy feature modules, so
   it costs no first load. */
import { popOverlayHistory, pushOverlayHistory } from './focus_trap.js';
import { getApiBaseUrl } from './http.js';
import { showToast } from './toast.js';

const records = new WeakMap();

export function armInlineEditorBack(element, { visible, close }) {
  let rec = records.get(element);
  if (!rec) {
    rec = {};
    rec.closer = async () => {
      if (!rec.visible()) { history.back(); return; }
      await rec.close(rec.closer);
    };
    records.set(element, rec);
  }
  rec.visible = visible;
  rec.close = close;
  pushOverlayHistory(rec.closer);
  return () => popOverlayHistory(rec.closer);
}

export function disarmInlineEditorBack(element) {
  const rec = records.get(element);
  if (rec) popOverlayHistory(rec.closer);
}

export const editorVisible = (element) => Boolean(
  element?.isConnected && element.getClientRects().length);

/* A <details> editor (diagram check, subtitles, design
   guide, poster groups): Back closes only the opened
   section and returns focus to its summary; the typed words
   stay inside for reopening. Manual close disarms. */
export function wireDetailsBack(details) {
  if (!details || details.dataset.backWired) return;
  details.dataset.backWired = '1';
  const sync = () => {
    if (details.open) {
      armInlineEditorBack(details, {
        visible: () => editorVisible(details),
        close: () => {
          details.open = false;
          details.querySelector(':scope > summary')
            ?.focus({ preventScroll: true });
        },
      });
    } else {
      disarmInlineEditorBack(details);
    }
  };
  details.addEventListener('toggle', sync);
  sync();
}

export function wireAllDetailsBack(root) {
  root?.querySelectorAll('details').forEach(wireDetailsBack);
}

/* Round Y lane C: always-visible forms keep their words.
   Opened editors above ask on Back; a form that is simply
   always on the page (life add/search, calendar search and
   subscribe, email search) had no such guard: Back + return
   kept the words only because the tab DOM survives, but a
   phone refresh, leaving Sangam and coming back, or closing
   and reopening the tab re-rendered the form empty and the
   typed words were gone (measured in real Chromium, 390px:
   life title/note, calendar search, life search and the
   calculator all came back empty after reload).
   wireFormDraft keeps those words in this device's storage,
   scoped to the signed-in account exactly like chat drafts,
   and puts them back when the form next renders. It never
   stores a password or a file, never restores a switch that
   must be born off (callers mark such fields
   data-no-form-draft), and forgets the words when the form
   is reset after a successful submit or emptied by hand.
   Everyday-tools text is deliberately not wired: that page
   promises text is handled on the device and not stored. */
let formDraftScope = null;
const formDraftRoots = new Set();
const extraDraftRoots = new Map();
const FORM_DRAFT_MAX = 20000;

export function initFormDraftAccount(username) {
  formDraftScope = username
    ? `sangam:form-drafts:${encodeURIComponent(getApiBaseUrl())}`
      + `:${encodeURIComponent(username)}:`
    : null;
  if (formDraftScope) {
    for (const rec of [...formDraftRoots]) {
      if (rec.root.isConnected) restoreFormDraft(rec);
      else formDraftRoots.delete(rec);
    }
    for (const [root, keys] of [...extraDraftRoots]) {
      if (!root.isConnected) { extraDraftRoots.delete(root); continue; }
      for (const [key, onRestore] of keys) {
        onRestore?.(readExtraDraft(key));
      }
    }
  }
}

function formDraftFields(rec) {
  return [...rec.root.querySelectorAll('input, select, textarea')]
    .filter((el) => !['password', 'file', 'hidden'].includes(el.type)
      && !el.readOnly && !el.hasAttribute('data-no-form-draft')
      && (el.name || Object.keys(el.dataset).length)
      // RAAD: a prompt box often shares its panel with switches
      // that must be born at their default (code permission mode,
      // provider keys, approval gates). Callers name the exact
      // fields whose words may persist; everything else in the
      // panel is never read into storage.
      && (!rec.only || el.matches(rec.only)));
}
const formDraftId = (el) => el.name || Object.keys(el.dataset)[0];
// RAC-D: a <select> has no defaultValue, so every pick — even
// the untouched default — was stored as a draft forever. The
// default is the option marked selected, else the first one.
const formDraftDefault = (el) => (el.type === 'checkbox'
  ? el.defaultChecked
  : el.tagName === 'SELECT'
    ? (el.querySelector('option[selected]')?.value
      ?? el.options[0]?.value ?? '')
    : el.defaultValue);
// RAE-D: a radio group's default is the radio marked checked
// in the markup; the kept value is the checked radio's value.
const radioDefault = (rec, el) => formDraftFields(rec)
  .find((other) => other.type === 'radio'
    && formDraftId(other) === formDraftId(el)
    && other.defaultChecked)?.value ?? '';

function saveFormDraft(rec) {
  if (!formDraftScope) return;
  const words = {};
  const radioSeen = new Set();
  for (const el of formDraftFields(rec)) {
    if (el.type === 'radio') {
      const id = formDraftId(el);
      if (radioSeen.has(id)) continue;
      radioSeen.add(id);
      const checked = formDraftFields(rec).find((other) =>
        other.type === 'radio' && formDraftId(other) === id
        && other.checked);
      const value = checked?.value ?? '';
      if (value !== radioDefault(rec, el)) words[id] = value;
      continue;
    }
    let value = el.type === 'checkbox' ? el.checked : el.value;
    // RAU-D: a kept link/service address stored its secret
    // part too (?api_key=, ?token=, user:pass@) — keys are
    // never stored, so strip that part before keeping and
    // say so plainly once.
    if (el.type === 'url' && typeof value === 'string' && value) {
      try {
        const url = new URL(value);
        let stripped = Boolean(url.username || url.password);
        url.username = '';
        url.password = '';
        // RAZ-D: a session id riding in the path
        // (;jsessionid=...) was kept whole beside the
        // query/fragment secrets.
        if (/;jsessionid=/i.test(url.pathname)) {
          url.pathname = url.pathname
            .replace(/;jsessionid=[^/;]*/ig, '');
          stripped = true;
        }
        // RAZ judge: ;phpsessid=/;sessionid=/;sid= path
        // parts were kept whole beside ;jsessionid=.
        // RBA-D: matrix parts generally (;token=, ;api_key=,
        // ;cfid=/;cftoken=, ;ASP.NET_SessionId=) were kept
        // whole too; benign ;lang=/;version= parts stay.
        if (/;(?:phpsessid|sessionid|sid|cfid|cftoken|asp\.net_sessionid|[a-z0-9_-]*(?:token|secret|password|session|auth|api[-_]?key|credential|otp|code|key)[a-z0-9_-]*)=/i
            .test(url.pathname)) {
          url.pathname = url.pathname.replace(
            /;(?:phpsessid|sessionid|sid|cfid|cftoken|asp\.net_sessionid|[a-z0-9_-]*(?:token|secret|password|session|auth|api[-_]?key|credential|otp|code|key)[a-z0-9_-]*)=[^/;]*/ig, '');
          stripped = true;
        }
        for (const name of [...url.searchParams.keys()]) {
          // RAV-D: client_secret / refresh_token / session
          // spellings were kept whole beside api_key.
          // RAW-D: compound spellings (secret_key,
          // auth_token, x-api-key, session_token) still
          // were. Judge a name by its parts, so a benign
          // author/monkey/country_code part stays whole;
          // code strips only as the whole name (OAuth).
          // RAZ-D: bracket array names (token[]) judged by
          // their name, not the brackets.
          const lower = name.toLowerCase()
            .replace(/\[.*\]$/, '');
          // RAW judge: camelCase names judged by parts too
          // (authToken / secretKey / otpCode strip; a benign
          // author / country_code part stays whole).
          // RAZ-D: acronym-joined names too (APIToken,
          // JWTToken, SAMLResponse had no lower-to-upper
          // boundary), dotted names (api.key), and plural
          // parts singularised (api_keys, access_tokens,
          // client_secrets, backup_codes kept whole).
          const singular = { keys: 'key', tokens: 'token',
            secrets: 'secret', passwords: 'password',
            credentials: 'credential', codes: 'code',
            links: 'link', sessions: 'session',
            cookies: 'cookie', seeds: 'seed',
            webhooks: 'webhook', passcodes: 'passcode',
            passphrases: 'passphrase',
            signatures: 'signature',
            assertions: 'assertion' };
          // RBA-D: bracket-inner names judged too
          // (user[password], data[api_key] kept whole when
          // only the outer name was judged), colon/slash/
          // pipe/space separators split like -/_/./, and
          // digit suffixes judged by their name (token2,
          // oauth2; a benign tokenizer part stays whole).
          const bracketParts = [...name
            .matchAll(/\[([^\]]*)\]/g)].map((m) => m[1]);
          const parts = [name.replace(/\[.*\]$/, ''),
            ...bracketParts].join('-')
            .replace(/([A-Z]+)([A-Z][a-z])/g, '$1-$2')
            .replace(/([a-z0-9])([A-Z])/g, '$1-$2')
            .toLowerCase().split(/[-_.:\/|\s]+/)
            .map((part) => singular[part]
              || singular[part.replace(/\d+$/, '')]
              || part.replace(/\d+$/, ''));
          const secretParts = ['key', 'token', 'secret',
            'password', 'passwd', 'pwd', 'auth', 'credential',
            'credentials', 'session', 'bearer', 'signature',
            'sig', 'jwt', 'otp', 'private',
            // RAX-D: passcode/passphrase kept whole beside
            // password.
            'passcode', 'passphrase',
            // RAX judge: csrf/xsrf/oauth/saml/cookie/
            // authorization/totp/mfa kept whole too (a
            // benign author/country_code/postal_code part
            // stays whole — parts, not substrings).
            'csrf', 'xsrf', 'oauth', 'saml', 'cookie',
            'authorization', 'totp', 'mfa',
            // RAY-D: seed/mnemonic phrase, client_assertion,
            // webhook and authenticator/2fa kept whole too.
            'seed', 'mnemonic', 'assertion', 'webhook',
            'authenticator', '2fa',
            // RAY judge: pat/sso/oidc parts kept whole too.
            'pat', 'sso', 'oidc',
            // RAZ-D: dsn/hmac parts kept whole too (a benign
            // author/monkey/keyboard part stays whole).
            'dsn', 'hmac',
            // RBA-D: passkey/salt parts kept whole too.
            'passkey', 'salt'];
          // RAX-D: one-time-code spellings (verification_code,
          // reset/login/magic/pin_code, one_time_code) kept
          // whole — code stripped only as the whole name.
          // A benign country_code neighbour stays whole.
          const oneTimeCode = parts.includes('code')
            && (parts.some((part) => ['verification', 'reset',
              'login', 'magic', 'pin', 'pass',
              // RAX judge: security/confirmation/approval/
              // entry/unlock/sms/email/whatsapp/recovery/
              // backup code spellings kept whole too.
              'security', 'confirmation', 'approval',
              'entry', 'unlock', 'sms', 'email', 'whatsapp',
              'recovery', 'backup',
              // RAY-D: device/user/access/invite/activation
              // code spellings kept whole too.
              'device', 'user', 'access', 'invite',
              'activation', 'authenticator',
              // RAY judge: verify/signin/pairing/pair/link/
              // connect/sync/delivery/pickup/gate/door/lock
              // code spellings kept whole too.
              'verify', 'signin', 'pairing', 'pair', 'link',
              'connect', 'sync', 'delivery', 'pickup',
              'gate', 'door', 'lock',
              // RAZ judge: join/screen/phone/mobile/app
              // code spellings kept whole too.
              'join', 'screen', 'phone', 'mobile',
              'app'].includes(part))
              || (parts.includes('one')
                && parts.includes('time')));
          // RAY judge: magic/invite/reset/verify/login/
          // signin link spellings kept whole too (a benign
          // author/postal part stays whole).
          const secretLink = parts.includes('link')
            && parts.some((part) => ['magic', 'invite',
              'reset', 'verify', 'login', 'signin',
              // RAZ judge: join/share/activation/
              // confirmation/approval/recovery/backup
              // link spellings kept whole too.
              'join', 'share', 'activation',
              'confirmation', 'approval', 'recovery',
              'backup'].includes(part));
          const pinPart = lower === 'pin'
            || (parts.includes('pin') && parts.some((part) =>
              ['login', 'auth', 'otp', 'verification', 'reset',
                'security'].includes(part)));
          const twoFactor = parts.includes('two')
            && parts.includes('factor');
          // RAZ-D: a credential nested inside a benign-named
          // value (?next=https://user:pass@host, a redirect
          // carrying ?token=) was kept whole.
          const connectionString = (parts.includes('connection')
              && (parts.includes('string')
                || parts.includes('uri')))
            || (['database', 'redis', 'mongodb', 'amqp']
              .some((part) => parts.includes(part))
              && (parts.includes('url')
                || parts.includes('uri')));
          const paramValue = url.searchParams.get(name) || '';
          // RBA-D: joined compounds judged by secret suffix
          // (sessiontoken, webhooksecret, masterpassword,
          // signingkey kept whole); prefixes never judge, so
          // benign tokenizer/secretary/author stay whole.
          const joinedName = lower.replace(/[^a-z0-9]/g, '')
            .replace(/\d+$/, '');
          const joinedSecret = ['token', 'secret',
            'password', 'passwd', 'passphrase', 'passcode',
            'apikey', 'accesskey', 'secretkey', 'privatekey',
            'sessionkey', 'authkey', 'signingkey',
            'encryptionkey', 'masterkey', 'licensekey',
            'credential', 'credentials', 'sessionid',
            'authcode', 'passkey', 'seedphrase', 'mnemonic',
            'webhook', 'cookie', 'assertion', 'dsn', 'hmac',
            'jwt', 'bearer', 'otp'].some((suffix) =>
            joinedName.length > suffix.length
            && joinedName.endsWith(suffix));
          // RBA-D: nested credential without a scheme or a
          // query mark (?next=//user:pass@host,
          // ?next=api_key=...) was kept whole too.
          const nestedCredential =
            /:\/\/[^/@\s]+:[^/@\s]+@/.test(paramValue)
            || /(?:^|[^:])\/\/[^/@\s]+:[^/@\s]+@/
              .test(paramValue)
            || /(?:^|[?&#;])(?:token|api[-_]?key|secret|password|session|otp|code|auth|credential)=/i
              .test(paramValue);
          if (parts.some((part) => secretParts.includes(part))
              || oneTimeCode || secretLink || pinPart || twoFactor
              || joinedSecret
              || nestedCredential || connectionString
              || ['apikey', 'accesstoken', 'refreshtoken',
                'idtoken', 'clientsecret', 'privatekey',
                'sessionid', 'code', 'passcode', 'passphrase',
                'verificationcode', 'resetcode', 'logincode',
                'magiccode', 'pincode',
                'onetimecode',
                // RAY-D: joined spellings of the same names.
                'seedphrase', 'mnemonicphrase', 'devicecode',
                'usercode', 'accesscode', 'invitecode',
                'activationcode', 'clientassertion',
                'twofactor',
                // RAY judge: joined link/code spellings.
                'magiclink', 'invitelink', 'resetlink',
                'verifylink', 'loginlink', 'signinlink',
                'pairingcode', 'paircode', 'linkcode',
                'connectcode', 'synccode', 'deliverycode',
                'pickupcode', 'gatecode', 'doorcode',
                'lockcode',
                // RAZ judge: joined code/link spellings.
                'joincode', 'screencode', 'phonecode',
                'mobilecode', 'appcode', 'joinlink',
                'sharelink', 'activationlink',
                'confirmationlink', 'approvallink',
                'recoverylink', 'backuplink',
                // RAZ-D: connection-string spellings carry
                // the password inside the value itself.
                'connectionstring', 'connectionuri',
                'databaseurl', 'sentrydsn', 'redisurl',
                'mongodburi', 'amqpurl'].includes(lower)
              || lower.startsWith('x-amz-')) {
            url.searchParams.delete(name);
            stripped = true;
          }
        }
        // RAX-D: #password= / #otp= / #bearer= / #jwt= /
        // #private= / #passcode= / #pin= fragments kept too.
        if (/token|key|secret|auth|session|credential|password|passwd|otp|bearer|jwt|private|passcode|passphrase|csrf|xsrf|oauth|saml|cookie|authorization|totp|mfa|seed|mnemonic|assertion|webhook|authenticator|2fa|pat|sso|oidc|dsn|hmac|connection[-_]?string|magic[-_]?link|invite[-_]?link|reset[-_]?link|verify[-_]?link|login[-_]?link|signin[-_]?link|pairing[-_]?code|pair[-_]?code|link[-_]?code|connect[-_]?code|sync[-_]?code|delivery[-_]?code|pickup[-_]?code|gate[-_]?code|door[-_]?code|lock[-_]?code|join[-_]?code|screen[-_]?code|phone[-_]?code|mobile[-_]?code|app[-_]?code|join[-_]?link|share[-_]?link|activation[-_]?link|confirmation[-_]?link|approval[-_]?link|recovery[-_]?link|backup[-_]?link|phpsessid|sessionid|passkey|salt|cfid|cftoken/i.test(url.hash)
            || /(?:^|[#&])(?:code|pin|verification[-_]?code|reset[-_]?code|login[-_]?code|one[-_]?time[-_]?code|security[-_]?code|confirmation[-_]?code|approval[-_]?code|entry[-_]?code|unlock[-_]?code|sms[-_]?code|email[-_]?code|whatsapp[-_]?code|recovery[-_]?code|backup[-_]?code|device[-_]?code|user[-_]?code|access[-_]?code|invite[-_]?code|activation[-_]?code|verify[-_]?code|signin[-_]?code|pairing[-_]?code|pair[-_]?code|link[-_]?code|connect[-_]?code|sync[-_]?code|delivery[-_]?code|pickup[-_]?code|gate[-_]?code|door[-_]?code|lock[-_]?code|magic[-_]?link|invite[-_]?link|reset[-_]?link|verify[-_]?link|login[-_]?link|signin[-_]?link|join[-_]?code|screen[-_]?code|phone[-_]?code|mobile[-_]?code|app[-_]?code|join[-_]?link|share[-_]?link|activation[-_]?link|confirmation[-_]?link|approval[-_]?link|recovery[-_]?link|backup[-_]?link|pat|sso|oidc)=/i.test(url.hash)) {
          url.hash = '';
          stripped = true;
        }
        if (stripped) {
          value = url.toString();
          if (!rec.secretWarned) {
            rec.secretWarned = true;
            showToast({
              type: 'info',
              title: 'The secret part of that link was not kept',
              message: 'The link is kept on this device without '
                + 'its key or token — paste the whole link again '
                + 'after a reload if it needs one.',
            });
          }
        }
      } catch {
        if (/api[-_]?key|token|secret|password|session|credential|private[-_]?key|passcode|passphrase|verification[-_]?code|reset[-_]?code|bearer|jwt|otp|seed|mnemonic|assertion|webhook|authenticator|device[-_]?code|access[-_]?code|invite[-_]?code|activation[-_]?code|magic[-_]?link|invite[-_]?link|reset[-_]?link|verify[-_]?link|login[-_]?link|signin[-_]?link|pairing[-_]?code|pair[-_]?code|link[-_]?code|connect[-_]?code|sync[-_]?code|delivery[-_]?code|pickup[-_]?code|gate[-_]?code|door[-_]?code|lock[-_]?code|dsn|hmac|connection[-_]?string|jsessionid|phpsessid|sessionid|join[-_]?code|screen[-_]?code|phone[-_]?code|mobile[-_]?code|app[-_]?code|join[-_]?link|share[-_]?link|activation[-_]?link|confirmation[-_]?link|approval[-_]?link|recovery[-_]?link|backup[-_]?link|passkey|cfid|cftoken|asp\.net_sessionid|\bpat\b|\bsso\b|\boidc\b/i.test(value)) value = '';
      }
    }
    // RAE-D: clearing a prefilled field is a kept change too —
    // skipping '' resurrected the default words on reload.
    if (value !== formDraftDefault(el)) {
      words[formDraftId(el)] = value;
    }
  }
  // RAE-D: a pick whose options have not loaded yet (data
  // columns, image style/model) stays in the kept draft until
  // retryFormDraft can apply it or the person picks anew.
  if (rec.pendingScope === formDraftScope) {
    for (const [id, value] of rec.pending) words[id] = value;
  }
  const warnTooLarge = () => {
    if (rec.keptState === 'too-large') return;
    rec.keptState = 'too-large';
    showToast({
      type: 'error',
      title: 'This draft is too large to keep on this device',
      message: 'It will not survive a reload — save or download '
        + 'it before you leave.',
    });
  };
  try {
    const raw = JSON.stringify(words);
    if (!Object.keys(words).length) {
      localStorage.removeItem(formDraftScope + rec.key);
      rec.keptState = 'empty';
    } else if (raw.length > (rec.max || FORM_DRAFT_MAX)) {
      // RAE-D: this used to delete the kept draft silently;
      // the words vanished on reload with no warning at all.
      localStorage.removeItem(formDraftScope + rec.key);
      warnTooLarge();
    } else {
      localStorage.setItem(formDraftScope + rec.key, raw);
      rec.keptState = 'kept';
    }
  } catch { warnTooLarge(); }
}

function restoreFormDraft(rec) {
  if (!formDraftScope || rec.restoredFor === formDraftScope) return;
  rec.restoredFor = formDraftScope;
  // Pending picks belong to one account scope; never carry
  // them into another account's draft.
  rec.pending.clear();
  rec.pendingScope = formDraftScope;
  let words = null;
  try {
    words = JSON.parse(
      localStorage.getItem(formDraftScope + rec.key) || 'null');
  } catch { words = null; }
  if (!words || typeof words !== 'object') return;
  let changed = false;
  for (const el of formDraftFields(rec)) {
    const value = words[formDraftId(el)];
    if (value === undefined) continue;
    if (el.type === 'checkbox') {
      if (typeof value === 'boolean' && el.checked !== value) {
        el.checked = value; changed = true;
      }
    } else if (el.type === 'radio') {
      if (typeof value === 'string'
          && el.checked !== (el.value === value)) {
        el.checked = el.value === value; changed = true;
      }
    } else if (typeof value === 'string' && el.value !== value) {
      if (el.tagName !== 'SELECT'
          || [...el.options].some((o) => o.value === value)) {
        el.value = value; changed = true;
      } else {
        // RAE-D: options load later (data columns after Load,
        // image styles/models after their fetch). Hold the
        // pick pending instead of dropping it; the surface
        // calls retryFormDraft once its options exist.
        rec.pending.set(formDraftId(el), value);
      }
    }
  }
  if (changed) rec.onRestore?.();
}

/* RAE-D: apply pending picks whose options have now loaded. */
export function retryFormDraft(root) {
  if (!formDraftScope) return;
  for (const rec of formDraftRoots) {
    if (rec.root !== root || rec.pendingScope !== formDraftScope) {
      continue;
    }
    let changed = false;
    for (const el of formDraftFields(rec)) {
      const value = rec.pending.get(formDraftId(el));
      if (value === undefined || el.tagName !== 'SELECT') continue;
      if ([...el.options].some((o) => o.value === value)) {
        if (el.value !== value) { el.value = value; changed = true; }
        rec.pending.delete(formDraftId(el));
      }
    }
    if (changed) rec.onRestore?.();
  }
}

/* RAA seam: a workspace whose unsaved draft the person confirmed
   discarding on tab close must forget its kept words too.
   Otherwise reopening resurrects the discarded prompt, marks the
   fresh workspace dirty again, and every close asks forever
   (measured: image prompt discarded, Write mode reopened Create
   dirty, Delete raised the confirm instead of closing, and the
   main Chat composer stayed unreachable behind it). Only drafts
   flagged data-workspace-draft are forgotten — always-visible
   search/filter words (Round Y) still survive close/reopen. */
export function discardWorkspaceFormDrafts(mount) {
  if (!mount || !formDraftScope) return;
  for (const rec of [...formDraftRoots]) {
    if (!mount.contains(rec.root)) continue;
    const flagged = rec.root.closest('[data-workspace-draft="true"]')
      || rec.root.querySelector('[data-workspace-draft="true"]');
    if (!flagged) continue;
    try { localStorage.removeItem(formDraftScope + rec.key); } catch {}
    formDraftRoots.delete(rec);
  }
  // RAC-D: extra drafts (poster page, motion steps) follow the
  // same confirmed-discard rule, or they resurrect on reopen.
  for (const [root, keys] of [...extraDraftRoots]) {
    if (!mount.contains(root)) continue;
    const flagged = root.closest('[data-workspace-draft="true"]')
      || root.querySelector('[data-workspace-draft="true"]');
    if (!flagged) continue;
    for (const key of keys.keys()) {
      try { localStorage.removeItem(formDraftScope + key); } catch {}
    }
    extraDraftRoots.delete(root);
  }
}

/* RAB-D: some surfaces replace their words without typing —
   a diagram template/open/import, a motion template, a save.
   The kept draft must follow what is on screen, or reload
   resurrects the replaced words the person already confirmed
   discarding. Callers sync after such a programmatic change;
   an emptied/default form forgets its draft (saveFormDraft). */
export function syncFormDraft(root) {
  for (const rec of formDraftRoots) {
    if (rec.root !== root) continue;
    // RAE judge: the words on screen were just replaced
    // (template/open/import) — a pending pick from the old
    // draft must not resurrect over them on this save.
    rec.pending.clear();
    saveFormDraft(rec);
  }
}

/* RAB-D: words that just became a saved record (a diagram
   saved/opened from Sangam) are no longer a draft — keeping
   them would resurrect them as unsaved work after reload. */
export function forgetFormDraft(root) {
  if (!formDraftScope) return;
  for (const rec of formDraftRoots) {
    if (rec.root !== root) continue;
    rec.pending.clear();
    try { localStorage.removeItem(formDraftScope + rec.key); } catch {}
  }
}

export function wireFormDraft(root, key, { onRestore, only, max } = {}) {
  if (!root || root.dataset.formDraftWired) return;
  root.dataset.formDraftWired = key;
  const rec = {
    root, key, onRestore, only, max, restoredFor: null,
    pending: new Map(), pendingScope: null, keptState: null,
  };
  formDraftRoots.add(rec);
  root.addEventListener('input', () => saveFormDraft(rec));
  root.addEventListener('change', (event) => {
    // Picking anew replaces a pending pick for that field.
    const el = event.target;
    if (el?.tagName === 'SELECT') rec.pending.delete(formDraftId(el));
    saveFormDraft(rec);
  });
  // A successful submit resets the form; the kept words have
  // become a record, so forget them instead of resurrecting
  // them on the next visit.
  root.addEventListener('reset', () => {
    rec.pending.clear();
    if (!formDraftScope) return;
    try { localStorage.removeItem(formDraftScope + key); } catch {}
  });
  restoreFormDraft(rec);
}

/* RAC-D: some kept work is not form fields — a poster page
   (design JSON + name) and motion storyboard steps (dynamic
   rows) vanished on reload while the words beside them were
   kept. Extra drafts share the account scope, the confirmed-
   discard forget above, and restore-on-account-init; callers
   validate the shape and only restore over a pristine page.
   saveExtraDraft returns false when nothing was kept (no
   account yet, too large, storage full) so the caller can
   keep warning on unload instead of promising a restore. */
export function readExtraDraft(key) {
  if (!formDraftScope) return null;
  try {
    return JSON.parse(localStorage.getItem(formDraftScope + key) || 'null');
  } catch { return null; }
}

export function saveExtraDraft(key, value, max = 2000000) {
  if (!formDraftScope) return false;
  try {
    if (value == null) {
      localStorage.removeItem(formDraftScope + key);
      return true;
    }
    const raw = JSON.stringify(value);
    if (raw.length > max) {
      localStorage.removeItem(formDraftScope + key);
      return false;
    }
    localStorage.setItem(formDraftScope + key, raw);
    return true;
  } catch { return false; }
}

export function wireExtraDraft(root, key, onRestore) {
  if (!root) return;
  if (!extraDraftRoots.has(root)) extraDraftRoots.set(root, new Map());
  extraDraftRoots.get(root).set(key, onRestore);
  if (formDraftScope) onRestore?.(readExtraDraft(key));
}
