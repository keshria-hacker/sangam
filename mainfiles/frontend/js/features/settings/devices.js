/**
 * Devices & LAN access (Batch 6) — Settings custom section.
 *
 * Renders under the Settings "Devices" category (see settings_page.js):
 * LAN addresses + binding note, pairing start (QR + 6-digit code),
 * pending-pairing approve/deny, paired-device list + revoke, certificate
 * fingerprint + regenerate, HTTP-fallback banner, and the threat model
 * in plain language.
 *
 * Conventions (a previous batch broke these — do not repeat):
 * - apiGet/apiPost/apiDelete return the RAW Response: call .json() first.
 * - showToast takes an OBJECT: showToast({ message: '...' }).
 * - State-changing POSTs use apiPost so the CSRF header is attached.
 *
 * Honest limits, stated in the UI itself:
 * - The QR code is rendered client-side by js/vendor/qrcode.min.js
 *   (loaded on demand); if it fails to load, the code + payload text
 *   still work for manual entry.
 * - Browsers cannot pin a certificate automatically: the fingerprint
 *   next to the QR code is for MANUAL comparison on first connect.
 * - The HTTP banner appears when this section loads over plain http
 *   on a non-loopback host. (A fully global banner would need an
 *   app.js hook, which is out of this batch's scope.)
 */
import { apiDelete, apiFetch, apiGet, apiPost, plainApiMessage } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, prefersReducedMotion, setWorkspaceDraftStatus, plural } from '../../shared/utils.js';
import { getSetting, setSetting } from '../../shared/settings_store.js';


const THREAT_HTML = `
  <h4>What this protects — and what it doesn't</h4>
  <p class="settings-hint">Protected:</p>
  <ul class="threat-list">
    <li>Same-Wi-Fi strangers without the code + host approval — they get nothing.</li>
    <li>Code guessing or replay — codes are single-use, expire in 5 minutes, are rate-limited, and still need your approval.</li>
    <li>Passive eavesdropping on the Wi-Fi — defeated only when encrypted LAN (TLS) is actually serving with a valid certificate (see below); plain HTTP pairing is readable on the Wi-Fi.</li>
    <li>A stolen phone — revoke that one device here and it is signed out immediately.</li>
    <li>Token-database theft — sign-in secrets are stored only as one-way hashes, never usable as-is.</li>
    <li>Raw provider-key readout — keys are encrypted at rest and never sent to clients.</li>
  </ul>
  <p class="settings-hint">NOT protected:</p>
  <ul class="threat-list">
    <li>Physical access to the unlocked laptop — lock the laptop.</li>
    <li>A compromised laptop — if the host is owned, all bets are off.</li>
    <li>A malicious or compromised phone you approved — approval gives it full account access.</li>
    <li>The HTTP fallback mode — traffic is readable on the Wi-Fi.</li>
    <li>Internet exposure via port-forwarding — do not expose Sangam to the internet. This design assumes your Wi-Fi only.</li>
  </ul>`;

function fmtTime(iso) {
  if (!iso) return '—';
  try { return new Date(iso).toLocaleString(); } catch { return iso; }
}

function isLoopbackHost(hostname) {
  return hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '[::1]' || hostname === '::1';
}

function showHttpBanner() {
  // Persistent banner on this device when loaded over plain http off-loopback.
  if (window.location.protocol !== 'http:' || isLoopbackHost(window.location.hostname)) return;
  if (document.getElementById('sangam-lan-http-banner')) return;
  const banner = document.createElement('div');
  banner.id = 'sangam-lan-http-banner';
  banner.className = 'lan-banner';
  banner.textContent = 'LAN connection is not encrypted — anyone on this Wi-Fi can read your traffic.';
  document.body.prepend(banner);
}

let lastPairingQr = null;

let qrLoadPromise = null;
function ensureQrLibrary() {
  if (window.SangamQR) return Promise.resolve(true);
  if (qrLoadPromise) return qrLoadPromise;
  qrLoadPromise = new Promise((resolve) => {
    const script = document.createElement('script');
    script.src = 'js/vendor/qrcode.min.js';
    script.onload = () => resolve(!!window.SangamQR);
    script.onerror = () => { qrLoadPromise = null; resolve(false); };
    document.head.appendChild(script);
  });
  return qrLoadPromise;
}

let confirmOpen = false;
function showDevicesConfirm({ title, message, confirmLabel, onConfirm }) {
  // Double-clicking Revoke/Regenerate stacked two confirms;
  // confirming both ran the destructive action twice.
  if (confirmOpen) return;
  confirmOpen = true;
  const opener = document.activeElement;
  const dialog = document.createElement('dialog');
  dialog.className = 'confirm-dialog devices-confirm-dialog';
  dialog.setAttribute('aria-labelledby', 'devicesConfirmTitle');
  dialog.setAttribute('aria-describedby', 'devicesConfirmMessage');
  dialog.innerHTML = `<form method="dialog">
    <h3 id="devicesConfirmTitle">${escapeHtml(title)}</h3>
    <p id="devicesConfirmMessage">${escapeHtml(message)}</p>
    <div class="confirm-actions">
      <button type="submit" class="btn-secondary" value="cancel" autofocus>Cancel</button>
      <button type="submit" class="btn-danger" value="confirm">${escapeHtml(confirmLabel)}</button>
    </div>
  </form>`;
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener('close', () => {
    confirmOpen = false;
    dialog.remove();
    if (opener?.isConnected) opener.focus();
    if (dialog.returnValue === 'confirm') onConfirm();
  }, { once: true });
  document.body.append(dialog);
  dialog.showModal();
}

const fetchEtags = new Map();
const fetchDataCache = new Map();
async function fetchJson(path) {
  // Returns { ok, status, data } without throwing on HTTP errors.
  // Network failures still throw (caller maps them to the unreachable panel).
  // FIX50-D: conditional poll — an unchanged pairing/device list
  // answers 304/0 B; callers keep the render they already have.
  const etag = fetchEtags.get(path);
  const resp = await apiFetch(path, {
    method: 'GET',
    headers: etag ? { 'X-Sangam-If-None-Match': etag } : {},
  }, false);
  // P51B123-D: a 304 must hand back the data it validates. The
  // etag cache outlives one render of this section, so reopening
  // Devices answered 304 with data:null and the first render
  // said "No pairings waiting" / "No devices paired yet" — the
  // Approve button for a waiting phone never appeared until
  // something changed. Unchanged still lets pollers skip work.
  if (resp.status === 304) {
    return { ok: true, status: 304, data: fetchDataCache.get(path) ?? null, unchanged: true };
  }
  const nextEtag = resp.headers.get('etag');
  if (nextEtag) fetchEtags.set(path, nextEtag); else fetchEtags.delete(path);
  let data = null;
  try { data = await resp.json(); } catch { data = null; }
  if (resp.ok && data !== null) fetchDataCache.set(path, data);
  else if (!resp.ok) { fetchEtags.delete(path); fetchDataCache.delete(path); }
  return { ok: resp.ok, status: resp.status, data };
}

export async function renderDevicesSection(container, options = {}) {
  showHttpBanner();
  const wrap = document.createElement('div');
  wrap.className = 'sp-custom-section devices-section';
  wrap.setAttribute('data-devices-section', '');
  wrap.innerHTML = `<h3 class="sp-section-title"><i class="fa-solid fa-mobile-screen" aria-hidden="true"></i> Devices &amp; LAN access</h3>
    <div class="sp-section-body" data-devices-body><p class="settings-hint">Loading…</p></div>`;
  container.appendChild(wrap);
  const body = wrap.querySelector('[data-devices-body]');

  const renderUnreachable = () => {
    body.innerHTML = `<div class="devices-unreachable">
      <p>Can't reach your Sangam — connect to the same Wi-Fi as your laptop.</p>
      <button type="button" class="btn-secondary" data-devices-retry aria-label="Retry loading devices">Retry</button>
    </div>`;
    body.querySelector('[data-devices-retry]').addEventListener('click', (event) => {
      if (event.currentTarget.disabled) return;
      event.currentTarget.disabled = true;
      wrap.remove();
      void renderDevicesSection(container);
    });
  };

  let lan, devices, pairings, cert;
  try {
    const results = await Promise.all([
      fetchJson('/devices/lan'),
      fetchJson('/devices'),
      fetchJson('/devices/pairing'),
      fetchJson('/devices/cert'),
    ]);
    [lan, devices, pairings, cert] = results;
  } catch {
    if (wrap.isConnected) renderUnreachable();
    return;
  }
  if (!wrap.isConnected) return;

  // Token expired/revoked on this device: the API says so in plain terms.
  const unauth = [lan, devices, pairings, cert].find((r) => r.status === 401);
  if (unauth) {
    const detail = unauth.data && unauth.data.detail;
    if (detail === 'device_revoked') {
      body.innerHTML = `<div class="devices-unreachable">
        <p>This device was revoked — pair again.</p>
        <p class="settings-hint">Open Settings → Devices on your laptop and start a new pairing, then scan the fresh code from this device.</p>
      </div>`;
      return;
    }
    if (detail === 'device_expired') {
      body.innerHTML = `<div class="devices-unreachable">
        <p>This device's access expired — pair again.</p>
        <p class="settings-hint">Device access lasts 90 days. Open Settings → Devices on your laptop and start a new pairing.</p>
      </div>`;
      return;
    }
  }
  if (!lan.ok && !devices.ok) {
    renderUnreachable();
    return;
  }

  const lanData = lan.data || {};
  const ips = Array.isArray(lanData.ips) ? lanData.ips : [];
  const port = lanData.port || 8001;
  const lanEnabled = !!getSetting('LAN_ENABLED');
  const requireTls = !!getSetting('LAN_REQUIRE_TLS');

  const scheme = lanData.tls ? 'https' : 'http';
  const urlList = ips.length
    ? ips.map((ip) => `<li><code>${scheme}://${escapeHtml(ip)}:${port}</code></li>`).join('')
      + `<li><code>${scheme}://sangam.local:${port}</code> <span class="settings-hint">(if the address changes, this name usually still finds the laptop)</span></li>`
    : `<li class="settings-hint">No LAN address detected on this machine.</li>`;
  // Honest states (P7-2b, widened P23-LINK): off / a named problem
  // (loopback_only, no_lan_address, tls_required_not_serving) /
  // reachable / unknown bind. Pairing is offered only when a phone
  // can provably (or possibly, unknown) open the page — never when
  // the QR would be dead on arrival.
  const lanState = lanData.state || (lanEnabled ? 'unknown' : 'off');
  // P51B102-D: the desktop app always serves plain HTTP (loopback
  // window; no TLS listener), so certificate/restart guidance that
  // works for start.bat is a dead end here. The server says which
  // world this is; shell markers are the fallback.
  const desktopApp = lanData.desktop === true
    || document.documentElement.classList.contains('sangam-desktop')
    || Boolean(window.pywebview);
  const lanReachable = lanState === 'reachable' || lanState === 'unknown';

  body.innerHTML = `
    ${window.location.protocol === 'http:' && !isLoopbackHost(window.location.hostname)
      ? `<div class="lan-banner">LAN connection is not encrypted — anyone on this Wi-Fi can read your traffic.</div>` : ''}
    <p class="settings-hint">The same Sangam UI on another device over Wi-Fi — no new account.
      Your laptop stays the host; the phone just talks to it.</p>
    <h4>Link your phone</h4>
    <div data-link-card></div>
    <p class="settings-hint" data-device-status role="status"></p>
    <h4>Pairings waiting for you <button type="button" class="btn-secondary btn-sm" data-pairings-refresh aria-label="Refresh pairings waiting for you">Refresh</button></h4>
    <div data-pairings-list></div>
    <h4>Paired devices</h4>
    <div data-paired-list></div>
    <h4>Your LAN addresses</h4>
    <ul class="lan-url-list">${urlList}</ul>
    <p class="settings-hint devices-note">${lanState === 'reachable'
      ? `Reachable on your Wi-Fi${lanData.tls ? ' over TLS' : ''}. Phone and laptop must be on the same Wi-Fi (not guest Wi-Fi or mobile data). Do not port-forward Sangam to the internet.`
      : lanState === 'unknown'
        ? 'If the phone page does not open, work through the checklist under the QR. Do not port-forward Sangam to the internet.'
        : 'Phone linking is not ready yet — the step to fix it is in “Link your phone” at the top of this page.'}</p>
    ${requireTls
      ? `<p class="settings-hint devices-note">Encrypted LAN (TLS) is required: unencrypted phone
         connections are rejected. ${lanData.tls ? 'This server is serving TLS.'
         : desktopApp ? 'The desktop app does not serve encrypted LAN, so phones cannot pair '
           + 'until the requirement is turned off above.'
         : 'This server is NOT serving TLS yet — generate a certificate below and restart Sangam the usual way.'}</p>`
      : `<div class="lan-banner">Phones connect over plain HTTP — anyone on this Wi-Fi can read the
         traffic. ${desktopApp
           ? 'The desktop app does not serve encrypted LAN, so pairing from the app is '
             + 'unencrypted; your approval on this laptop is still always required.'
           : 'For encryption, generate a certificate below, restart Sangam the usual way '
             + '(TLS is then automatic), and turn on “Require encrypted LAN (TLS)” above.'}</div>`}
    ${window.__sangamSwError
      ? `<p class="settings-hint devices-note">Diagnostics: service worker unavailable here
         (${escapeHtml(window.__sangamSwError)}). Install/offline needs HTTPS or localhost;
         pairing and chat still work.</p>` : ''}
    <h4>Certificate (TLS)</h4>
    <div data-cert-block></div>
    <h4>If the laptop's address changes</h4>
    <p class="settings-hint devices-note">Wi-Fi addresses change when the router reassigns them (DHCP).
      If your phone stops reaching Sangam, try <code>sangam.local:${port}</code> first
      (mDNS rediscovery), or just scan a fresh QR code here — the QR doubles as rediscovery.
      Some guest Wi-Fi networks block device-to-device traffic entirely; use your main network.</p>
    <p class="settings-hint devices-note">Resetting your password revokes every paired device.
      Use Revoke above to remove one phone immediately (for example a stolen phone).</p>
    ${THREAT_HTML}`;

  const linkCard = body.querySelector('[data-link-card]');
  const pairingsList = body.querySelector('[data-pairings-list]');
  const pairedList = body.querySelector('[data-paired-list]');
  const certBlock = body.querySelector('[data-cert-block]');
  const status = body.querySelector('[data-device-status]');
  const lifetime = new AbortController();
  let pairCard = null;
  let pairForm = null;
  let nameInput = null;
  let submittedName = '';
  let writing = false;
  let pairingsRequest = 0;
  // FIX48-D: identical poll answers skip the rebuild (the 3 s/15 s
  // pairing poll re-created every row + listener and dropped focus
  // from Approve/Revoke buttons even when nothing changed).
  let lastPairingsRender = null;
  let lastPairingsList = [];
  let lastPairedRender = null;
  let countdown;
  let pollTimer;
  let currentPairingId = null;
  let ownSettingsChange = false;
  let settingsRerenderTimer;

  const syncDraft = () => setWorkspaceDraftStatus(
    wrap, Boolean(nameInput) && nameInput.value.trim() !== submittedName);

  function rerenderSection() {
    // Fresh server state, same place: used after enabling LAN, a
    // re-check, or a LAN settings toggle. The typed device name and
    // a still-valid QR (module cache) survive the re-render.
    clearInterval(countdown);
    clearTimeout(pollTimer);
    clearTimeout(settingsRerenderTimer);
    lifetime.abort();
    const deviceName = nameInput ? nameInput.value : (options.deviceName || '');
    wrap.remove();
    void renderDevicesSection(container, { ...options, deviceName });
  }

  function syncSchemaToggle(key, value) {
    const input = document.querySelector(
      `.sp-setting-row[data-key="${key}"] input[type="checkbox"]`);
    if (input) input.checked = value;
  }

  async function waitForServerLan(predicate) {
    // Settings save is debounced; poll /devices/lan until the server
    // itself reports the new state (or give up and re-render with
    // whatever the server honestly says).
    for (let attempt = 0; attempt < 16; attempt += 1) {
      try {
        const r = await fetchJson('/devices/lan');
        if (r.ok && predicate(r.data || {})) return true;
      } catch { /* server busy/restarting: keep waiting briefly */ }
      await new Promise((resolve) => { setTimeout(resolve, 400); });
      if (!wrap.isConnected) return false;
    }
    return false;
  }

  async function applyLanSetting(key, value, predicate, busyText) {
    ownSettingsChange = true;
    status.textContent = busyText;
    setSetting(key, value);
    syncSchemaToggle(key, value);
    await waitForServerLan(predicate);
    ownSettingsChange = false;
    if (wrap.isConnected) rerenderSection();
  }

  async function recheckLink(button) {
    button.disabled = true;
    status.textContent = 'Checking again…';
    try {
      const r = await fetchJson('/devices/lan');
      if (!wrap.isConnected) return;
      const nextState = r.ok ? (r.data?.state || 'unknown') : null;
      if (nextState && nextState !== lanState) {
        rerenderSection();
        return;
      }
      status.textContent = nextState
        ? 'Checked just now — still the same. Do the step above, then check again.'
        : 'Could not check just now. If Sangam is restarting, wait a few seconds and check again.';
    } catch {
      if (wrap.isConnected) {
        status.textContent = 'Cannot reach Sangam yet — if it is restarting, wait a few seconds and check again.';
      }
    } finally {
      if (button.isConnected) button.disabled = false;
    }
  }

  // P29-LINK: the card is ALWAYS here, in every state. When pairing
  // can work the QR shows (auto when provably reachable); when it
  // cannot, plain words + the one next step as a button right here —
  // never a blank area where a QR was expected (defect #2).
  function renderLinkCard() {
    const pairedCount = devices.ok
      ? (devices.data?.devices || []).filter((d) => !d.revoked
        && !(d.expires_at && new Date(d.expires_at) <= new Date())).length : 0;
    if (lanState === 'off') {
      linkCard.innerHTML = `<div class="pair-card">
        <p><strong>Phone linking is off.</strong></p>
        <p class="settings-hint">Turn it on and a QR code appears here for your phone
          camera. Phone and laptop stay on the same Wi-Fi, and pairing still needs
          your approval here on the laptop — the code alone is never enough.</p>
        <button type="button" class="btn-secondary" data-enable-lan>Turn on phone linking</button>
        <p class="settings-hint">If Sangam then asks for one restart, it will say so here.</p>
      </div>`;
      linkCard.querySelector('[data-enable-lan]').addEventListener('click', (event) => {
        event.currentTarget.disabled = true;
        void applyLanSetting('LAN_ENABLED', true,
          (d) => d.lan_enabled === true, 'Turning on phone linking…');
      });
      return;
    }
    if (lanState === 'loopback_only') {
      linkCard.innerHTML = `<div class="pair-card">
        <p><strong>One restart needed — then your QR appears here.</strong></p>
        <p class="settings-hint">Phone linking is on, but this run of Sangam is only
          listening on this laptop, so a phone page cannot open yet.</p>
        <ol class="threat-list">
          <li>${desktopApp ? 'Close the Sangam app completely.' : 'Close Sangam.'}</li>
          <li>${desktopApp
            ? 'Open the Sangam app again — with phone linking on, it now also listens on your Wi-Fi.'
            : 'Start it again the usual way (start.bat or <code>python start.py</code>) — '
              + 'with phone linking on, it now also listens on your Wi-Fi.'}</li>
          <li>Come back to this page — the QR code will be here.</li>
        </ol>
        <p class="settings-hint">On Windows, if the firewall asks, allow
          ${desktopApp ? 'Sangam' : 'Python'} on <strong>Private networks</strong>.</p>
        <button type="button" class="btn-secondary" data-link-recheck>Check again</button>
      </div>`;
    } else if (lanState === 'no_lan_address' || lanState === 'virtual_only') {
      linkCard.innerHTML = `<div class="pair-card">
        <p><strong>${lanState === 'virtual_only'
          ? 'Only virtual network adapters were found on this laptop.'
          : 'No Wi-Fi address found on this laptop.'}</strong></p>
        <p class="settings-hint">${lanState === 'virtual_only'
          ? 'Adapters like VirtualBox, WSL or a VPN cannot be reached by a phone on your Wi-Fi, so no QR is shown — it would not open.'
          : 'A VPN alone is not enough for the phone to reach Sangam.'}
          Connect the laptop to your Wi-Fi, keep the phone on the
          <strong>same Wi-Fi</strong> (not guest Wi-Fi or mobile data), then check again.</p>
        <button type="button" class="btn-secondary" data-link-recheck>Check again</button>
      </div>`;
    } else if (lanState === 'tls_required_not_serving') {
      linkCard.innerHTML = `<div class="pair-card">
        <p><strong>Encrypted LAN is required but not serving${desktopApp ? ' in the desktop app' : ' yet'}</strong> — the phone
          would be turned away, so no QR is shown.</p>
        <p class="settings-hint">${desktopApp
          ? 'The Sangam desktop app does not serve encrypted LAN, and generating a '
            + 'certificate or restarting will not change that. Turn the requirement off '
            + 'to pair over your Wi-Fi (that connection is not encrypted — anyone on '
            + 'the Wi-Fi can read it; approval here is still required), or leave it on '
            + 'and do not pair from the desktop app.'
          : 'Either turn the requirement off for now, or generate '
            + 'a certificate below and restart Sangam the usual way.'}</p>
        <button type="button" class="btn-secondary" data-disable-tls-requirement>Turn off encrypted-LAN requirement</button>
        ${desktopApp ? '' : '<button type="button" class="btn-secondary" data-goto-cert>Generate a certificate instead</button>'}
      </div>`;
      linkCard.querySelector('[data-disable-tls-requirement]')
        .addEventListener('click', (event) => {
          event.currentTarget.disabled = true;
          void applyLanSetting('LAN_REQUIRE_TLS', false,
            (d) => d.require_tls === false, 'Turning off the requirement…');
        });
      linkCard.querySelector('[data-goto-cert]')?.addEventListener('click', () => {
        certBlock.scrollIntoView({ block: 'center',
          behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
        certBlock.querySelector('button')?.focus({ preventScroll: true });
      });
      return;
    } else {
      // reachable / unknown bind: QR lives here.
      linkCard.innerHTML = `
        ${pairedCount ? `<p class="settings-hint">${pairedCount} device${pairedCount === 1 ? '' : 's'}
          already linked — scan to link another.</p>` : ''}
        <form class="devices-pair-form">
          <input type="text" class="provider-key-input" data-pair-name maxlength="200" placeholder="Device name (e.g. My phone)" aria-label="Device name">
          <button type="submit" class="btn-secondary" data-device-write data-show-qr>Pair a new device</button>
        </form>
        <p class="settings-hint devices-note">${lanState === 'reachable'
          ? 'Scan the QR code with your phone camera — Sangam opens on the phone. Then approve it here.'
          : 'Tap “Pair a new device” and the QR code appears here. Scan it with your phone camera, then approve it here.'}</p>
        <p class="settings-hint" data-link-error role="alert" hidden></p>
        <div data-pair-card></div>`;
      pairForm = linkCard.querySelector('.devices-pair-form');
      nameInput = linkCard.querySelector('[data-pair-name]');
      pairCard = linkCard.querySelector('[data-pair-card]');
      if (options.deviceName) nameInput.value = options.deviceName;
      nameInput.addEventListener('input', syncDraft);
      pairForm.addEventListener('submit', (event) => {
        event.preventDefault();
        void startPairing(true);
      });
      syncDraft();
      return;
    }
    const recheck = linkCard.querySelector('[data-link-recheck]');
    if (recheck) {
      recheck.addEventListener('click', () => { void recheckLink(recheck); });
    }
  }
  renderLinkCard();

  // P29-LINK: reachability is server state, not a render-time
  // snapshot. Toggling LAN settings above re-reads /devices/lan and
  // re-renders this section (the old code captured reachability once,
  // so turning LAN on in-page left pairing hidden forever).
  document.addEventListener('sangam:settings-changed', (event) => {
    const key = event.detail?.key;
    if (ownSettingsChange || (key !== 'LAN_ENABLED' && key !== 'LAN_REQUIRE_TLS')) return;
    clearTimeout(settingsRerenderTimer);
    settingsRerenderTimer = setTimeout(() => {
      if (wrap.isConnected && !writing) rerenderSection();
    }, 1400);
  }, { signal: lifetime.signal });

  function syncWriteControls() {
    for (const button of body.querySelectorAll('[data-device-write]')) button.disabled = writing;
  }

  async function trackWrite(action, request) {
    if (writing || !wrap.isConnected) return;
    writing = true;
    body.setAttribute('data-workspace-pending-action', '');
    status.textContent = action;
    syncWriteControls();
    try {
      await request();
    } finally {
      writing = false;
      status.textContent = '';
      body.removeAttribute('data-workspace-pending-action');
      syncWriteControls();
    }
  }

  function bindWrite(button, action, request, confirmation) {
    button.dataset.deviceWrite = '';
    button.disabled = writing;
    button.addEventListener('click', () => {
      const onConfirm = () => { void trackWrite(action, request); };
      if (confirmation) showDevicesConfirm({ ...confirmation, onConfirm });
      else onConfirm();
    });
  }

  function renderPairings(list) {
    const rows = (list || []).filter((p) => ['pending', 'requested', 'approved'].includes(p.status));
    const signature = JSON.stringify(rows.map((p) => [
      p.pairing_id, p.device_name, p.status, p.requested_ip,
      p.requested_ua, p.code, p.expires_at]));
    if (signature === lastPairingsRender) return;
    lastPairingsRender = signature;
    if (!rows.length) {
      pairingsList.innerHTML = '<p class="settings-hint">No pairings waiting.</p>';
      return;
    }
    pairingsList.innerHTML = rows.map((p) => `
      <div class="device-row" data-pairing-row="${escapeHtml(p.pairing_id)}">
        <span><strong>${escapeHtml(p.device_name)}</strong>
          <span class="settings-hint">${p.status === 'requested'
            ? `wants to pair${p.requested_ip ? ` from ${escapeHtml(p.requested_ip)}` : ''}${p.requested_ua ? ` · ${escapeHtml(p.requested_ua)}` : ''}`
            : p.status === 'pending'
              ? (p.code ? `waiting for the phone to scan the QR / type the code ${escapeHtml(p.code)}`
                : 'code unavailable after restart — approve by device name')
              : 'approved — waiting for the phone to finish'} · expires ${escapeHtml(fmtTime(p.expires_at))}</span></span>
        <span>
          ${p.status === 'requested'
            ? `<button type="button" class="btn-secondary btn-sm" data-approve-pairing="${escapeHtml(p.pairing_id)}" aria-label="Approve pairing for ${escapeHtml(p.device_name)}">Approve</button>
               <button type="button" class="btn-secondary btn-sm" data-deny-pairing="${escapeHtml(p.pairing_id)}" aria-label="Deny pairing for ${escapeHtml(p.device_name)}">Deny</button>`
            : p.status === 'pending'
              ? `<button type="button" class="btn-secondary btn-sm" data-deny-pairing="${escapeHtml(p.pairing_id)}" aria-label="Cancel pairing for ${escapeHtml(p.device_name)}">Cancel</button>`
              : ''}
        </span>
      </div>`).join('');
    pairingsList.querySelectorAll('[data-approve-pairing]').forEach((btn) => {
      bindWrite(btn, 'Approving pairing…', async () => {
        try {
          const resp = await apiPost(`/devices/pairing/${btn.dataset.approvePairing}/approve`, {}, false);
          const data = await resp.json();
          if (!resp.ok) throw new Error(plainApiMessage(resp.status, data.detail));
          if (!wrap.isConnected) return;
          showToast({ type: 'success', message: 'Pairing approved. The phone is signing in.' });
          await refreshPairings();
        } catch (e) {
          if (wrap.isConnected) showToast({ type: 'error', message: `Could not approve pairing: ${e.message || e}` });
        }
      });
    });
    pairingsList.querySelectorAll('[data-deny-pairing]').forEach((btn) => {
      bindWrite(btn, 'Denying pairing…', async () => {
        try {
          const resp = await apiPost(`/devices/pairing/${btn.dataset.denyPairing}/deny`, {}, false);
          const data = await resp.json();
          if (!resp.ok) throw new Error(plainApiMessage(resp.status, data.detail));
          if (!wrap.isConnected) return;
          showToast({ type: 'info', message: 'Pairing denied.' });
          await refreshPairings();
        } catch (e) {
          if (wrap.isConnected) showToast({ type: 'error', message: `Could not deny pairing: ${e.message || e}` });
        }
      });
    });
  }

  async function refreshPairings(manual = false) {
    const request = ++pairingsRequest;
    void manual;
    try {
      const [r, d] = await Promise.all([fetchJson('/devices/pairing'), fetchJson('/devices')]);
      if (!wrap.isConnected || request !== pairingsRequest) return true;
      if (r.ok && !r.unchanged) {
        lastPairingsList = r.data?.pairings || [];
        renderPairings(lastPairingsList);
        syncQrLiveState(lastPairingsList);
      } else if (r.ok && r.unchanged) {
        // A cached QR re-shown after the pairing already finished
        // must still come down: the list did not change, so sync
        // the QR from the last list we have.
        syncQrLiveState(lastPairingsList);
      }
      // P7-2b: a just-claimed phone must appear (revocable) without
      // reopening Settings.
      if (d.ok && !d.unchanged) renderPaired(d.data?.devices || []);
      return r.ok && d.ok;
    } catch {
      // Polling keeps the last list and retries; a manual Refresh
      // (manual=true) is told, so a stale list never looks fresh.
      return false;
    }
  }

  function renderPaired(list) {
    const rows = list || [];
    const signature = JSON.stringify(rows.map((d) => [
      d.id, d.device_name, d.created_at, d.expires_at,
      d.last_used_at, d.revoked]));
    if (signature === lastPairedRender) return;
    lastPairedRender = signature;
    if (!rows.length) {
      pairedList.innerHTML = '<p class="settings-hint">No devices paired yet.</p>';
      return;
    }
    pairedList.innerHTML = rows.map((d) => {
      const expired = !d.revoked && d.expires_at
        && new Date(d.expires_at) <= new Date();
      return `
      <div class="device-row" data-device-row="${escapeHtml(d.id)}">
        <span><strong>${escapeHtml(d.device_name)}</strong>
          <span class="settings-hint">paired ${escapeHtml(fmtTime(d.created_at))} · ${expired
            ? `access expired ${escapeHtml(fmtTime(d.expires_at))} — pair again to use this device`
            : `expires ${escapeHtml(fmtTime(d.expires_at))}`}
          · last used ${d.last_used_at ? escapeHtml(fmtTime(d.last_used_at)) : 'never'}${d.revoked ? ' · revoked — pair again to use this device' : ''}</span></span>
        ${d.revoked || expired ? '' : `<button type="button" class="btn-secondary btn-sm sp-danger" data-revoke-device="${escapeHtml(d.id)}" aria-label="Revoke device ${escapeHtml(d.device_name)}">Revoke</button>`}
      </div>`;
    }).join('')
      // No revoke-all when every device is already revoked:
      // clicking it revoked 0 and toasted success.
      + (rows.some((d) => !d.revoked
          && !(d.expires_at && new Date(d.expires_at) <= new Date()))
        ? `<p><button type="button" class="btn-secondary btn-sm sp-danger" data-revoke-all>Revoke all devices</button></p>`
        : '');
    pairedList.querySelectorAll('[data-revoke-device]').forEach((btn) => {
      bindWrite(btn, 'Revoking device…', async () => {
        try {
          const resp = await apiDelete(`/devices/${btn.dataset.revokeDevice}`, false);
          if (!resp.ok) throw new Error(plainApiMessage(resp.status));
          if (!wrap.isConnected) return;
          showToast({ type: 'success', message: 'Device revoked. It is signed out now and must pair again to come back.' });
          const r = await fetchJson('/devices');
          if (r.ok && !r.unchanged && wrap.isConnected) renderPaired(r.data?.devices || []);
        } catch (e) {
          if (wrap.isConnected) showToast({ type: 'error', message: `Could not revoke device: ${e.message || e}` });
        }
      }, {
        // SG-0384 (D-SN-2): a revoked device must pair again — the same
        // confirmation revoke-all already uses.
        title: 'Revoke this device?', message: 'The device must pair again.', confirmLabel: 'Revoke',
      });
    });
    const revokeAll = pairedList.querySelector('[data-revoke-all]');
    if (revokeAll) {
      bindWrite(revokeAll, 'Revoking devices…', async () => {
        try {
          const resp = await apiPost('/devices/revoke-all', {}, false);
          const data = await resp.json();
          if (!resp.ok) throw new Error(plainApiMessage(resp.status, data.detail));
          if (!wrap.isConnected) return;
          showToast({ type: 'success', message: `Revoked ${plural(data.revoked, 'device')}.` });
          const r = await fetchJson('/devices');
          if (r.ok && !r.unchanged && wrap.isConnected) renderPaired(r.data?.devices || []);
        } catch (e) {
          if (wrap.isConnected) showToast({ type: 'error', message: `Could not revoke devices: ${e.message || e}` });
        }
      }, {
        title: 'Revoke all devices?', message: 'Every phone must pair again.', confirmLabel: 'Revoke all',
      });
    }
  }

  function renderCert(info) {
    if (desktopApp) {
      // P51B102-D: generating here revoked every paired device and
      // encrypted nothing — the desktop app never serves this
      // certificate. Plain words, no trap button.
      certBlock.innerHTML = `<p class="settings-hint">The desktop app does not serve
        encrypted LAN, so a certificate here would not encrypt phone pairing from
        the app${info && info.exists ? ' (the certificate on disk is not used by the app)' : ''}.
        Pairing from the app is over plain HTTP on your Wi-Fi, with your approval
        on this laptop always required. Certificates apply only when Sangam is
        run with start.bat / <code>python start.py</code>.</p>`;
      return;
    }
    const certState = info?.state || (info?.exists ? 'valid' : 'missing');
    if (info && info.exists && info.fingerprint_sha256) {
      const addressMismatch = Array.isArray(info.addresses)
        && info.addresses.length && ips.length
        && !info.addresses.includes(ips[0]);
      const stateNote = certState === 'expired'
        ? `<strong>This certificate expired ${escapeHtml(fmtTime(info.expires_at))}.</strong>
           Restarting will not serve encrypted LAN with it — Sangam falls back to plain
           HTTP. Regenerate it below (every device must pair again), then restart Sangam.`
        : certState === 'not_yet_valid'
          ? `<strong>This certificate is not valid yet.</strong> Check the laptop date
             and time are correct; if they are, regenerate it below (every device must
             pair again), then restart Sangam.`
          : certState === 'key_missing' || certState === 'key_mismatch' || certState === 'key_damaged'
            ? `<strong>The certificate key on this laptop is ${certState === 'key_missing' ? 'missing' : 'damaged or does not match'},</strong>
               so encrypted LAN cannot start and Sangam falls back to plain HTTP.
               Regenerate below (every device must pair again), then restart Sangam.`
            : addressMismatch
              ? `<strong>The laptop Wi-Fi address changed since this certificate was made</strong>
                 (it names ${escapeHtml(info.addresses.join(', '))}, this laptop is now
                 ${escapeHtml(ips[0])}), so the phone will warn the name does not match.
                 Regenerate below (every device must pair again) and restart Sangam, or
                 compare the fingerprint on the phone before proceeding.`
              : `Valid until ${escapeHtml(fmtTime(info.expires_at))}. Restart Sangam the
                 usual way to serve TLS (automatic once a valid certificate exists;
                 <code>--no-tls</code> overrides).`;
      certBlock.innerHTML = `<p>Certificate fingerprint (SHA-256):<br>
        <code class="cert-fingerprint">${escapeHtml(info.fingerprint_sha256)}</code></p>
        <p class="settings-hint">Created ${escapeHtml(fmtTime(info.created_at))}. ${stateNote}
        On first connect, the phone browser will warn about the self-signed certificate — compare the fingerprint
        it shows with this one. Browsers do not let a web page pin a certificate automatically, so this manual
        comparison is the check. On the phone: tap Advanced / Show details, then Proceed/Continue,
        after comparing.</p>`;
    } else if (certState === 'damaged' || certState === 'unreadable') {
      certBlock.innerHTML = `<p class="settings-hint"><strong>The certificate on this laptop
        is damaged or cannot be read,</strong> so encrypted LAN cannot start and Sangam
        falls back to plain HTTP. Regenerate it below (every device must pair again),
        then restart Sangam.</p>`;
    } else {
      certBlock.innerHTML = `<p class="settings-hint">No certificate yet. Generate one to enable TLS mode.</p>`;
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn-secondary btn-sm';
    btn.textContent = certState !== 'missing' ? 'Regenerate certificate' : 'Generate certificate';
    bindWrite(btn, 'Saving certificate…', async () => {
      try {
        const resp = await apiPost('/devices/cert/regenerate', {}, false);
        const data = await resp.json();
        if (!resp.ok) throw new Error(plainApiMessage(resp.status, data.detail));
        if (!wrap.isConnected) return;
        clearInterval(countdown);
        wrap.removeAttribute('data-settings-retain');
        lastPairingQr = null;
        currentPairingId = null;
        if (pairCard) pairCard.replaceChildren();
        showToast({ type: 'success', message: data.warning || 'Certificate regenerated.' });
        renderCert(data);
        const r = await fetchJson('/devices');
        if (r.ok && !r.unchanged && wrap.isConnected) renderPaired(r.data?.devices || []);
        await refreshPairings();
      } catch (e) {
        if (wrap.isConnected) showToast({ type: 'error', message: `Could not regenerate certificate: ${e.message || e}` });
      }
    }, certState !== 'missing'
      ? { title: 'Regenerate certificate?', message: 'Every device must pair again.', confirmLabel: 'Regenerate' }
      : { title: 'Generate certificate?', message: 'Creating it revokes every paired device — each phone must pair again. Then restart Sangam to serve encrypted LAN.', confirmLabel: 'Generate' });
    certBlock.appendChild(btn);
  }

  // A panel that failed to load is not an empty panel: saying
  // "No devices paired yet" / "No certificate yet" when the fetch
  // failed could talk someone into re-pairing or regenerating
  // (which revokes every device).
  if (pairings.ok) renderPairings(pairings.data?.pairings || []);
  else pairingsList.innerHTML = '<p class="settings-hint" role="alert">Could not load pairings waiting — use Refresh above to try again.</p>';
  if (devices.ok) renderPaired(devices.data?.devices || []);
  else pairedList.innerHTML = '<p class="settings-hint" role="alert">Could not load paired devices — this does not mean none are paired. Use Refresh above to try again.</p>';
  if (cert.ok) renderCert(cert.data || null);
  else certBlock.innerHTML = '<p class="settings-hint" role="alert">Could not load the certificate — this does not mean none exists. Do not regenerate until this loads; reopen Settings to try again.</p>';

  body.querySelector('[data-pairings-refresh]').addEventListener('click', async (event) => {
    const btn = event.currentTarget;
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      const ok = await refreshPairings(true);
      if (!ok && wrap.isConnected) {
        showToast({ type: 'error', message: 'Could not refresh pairings — the list below may be out of date.' });
      }
    } finally { btn.disabled = false; }
  });

  function showLinkError(message) {
    const el = linkCard.querySelector('[data-link-error]');
    if (el) {
      el.textContent = message;
      el.hidden = !message;
    }
  }

  function renderQrFinished(title, text, buttonLabel) {
    // Expired / denied / linked: the QR comes down (a scannable-looking
    // dead code is a trap) and the next step is a button right here.
    clearInterval(countdown);
    wrap.removeAttribute('data-settings-retain');
    lastPairingQr = null;
    currentPairingId = null;
    if (!pairCard) return;
    pairCard.innerHTML = `<div class="pair-card">
      <p><strong>${escapeHtml(title)}</strong></p>
      <p class="settings-hint">${escapeHtml(text)}</p>
      <button type="button" class="btn-secondary" data-new-qr>${escapeHtml(buttonLabel)}</button>
    </div>`;
    pairCard.querySelector('[data-new-qr]').addEventListener('click', () => {
      void startPairing(true);
    });
  }

  function syncQrLiveState(list) {
    if (!currentPairingId || !pairCard) return;
    const mine = (list || []).find((row) => row.pairing_id === currentPairingId);
    if (!mine) return;
    const note = pairCard.querySelector('[data-pair-live-note]');
    if (mine.status === 'requested' && note) {
      note.textContent = 'Phone found — approve it under “Pairings waiting for you” below.';
    } else if (mine.status === 'approved' && note) {
      note.textContent = 'Approved — the phone is signing in…';
    } else if (mine.status === 'claimed') {
      renderQrFinished('Phone linked.',
        'The phone is signed in to this Sangam. It is listed under “Paired devices” below — revoke it there any time.',
        'Link another phone');
    } else if (mine.status === 'denied') {
      renderQrFinished('Pairing denied.',
        'That pairing was denied on this laptop. Show a fresh QR to try again.',
        'Show a new QR');
    } else if (mine.status === 'expired') {
      renderQrFinished('This QR expired.',
        'Codes last 5 minutes. Show a fresh QR and scan it with the phone camera.',
        'Show a new QR');
    }
  }

  function renderQr(data) {
    if (!pairCard) return;
    currentPairingId = data.pairing_id || null;
    showLinkError('');
    const expiresAt = new Date(data.expires_at);
    const fingerprint = data.fingerprint || '';
    pairCard.innerHTML = `
      <div class="pair-card">
        <div class="qr-wrap"><canvas data-qr-canvas width="220" height="220" role="img" aria-label="Pairing QR code"></canvas></div>
        <p class="settings-hint">Scan this QR code with the phone camera — Sangam opens on the phone.
          Or open <code>${escapeHtml(data.lan_url)}/pair</code> on the phone and type the code:</p>
        <div class="pair-code" data-pair-code>${escapeHtml(data.code)}</div>
        <p class="settings-hint" data-pair-countdown>Code expires at ${escapeHtml(fmtTime(data.expires_at))}</p>
        <p class="settings-hint" data-pair-live-note role="status"></p>
        <p class="settings-hint">Exact address in the QR (type it on the phone if scanning
          fails):<br><code class="cert-fingerprint">${escapeHtml(data.pair_url || data.payload)}</code></p>
        ${data.tls_warning ? `<p class="settings-hint" role="alert">${escapeHtml(data.tls_warning)}</p>` : ''}
        ${data.tls ? `<p class="settings-hint">Certificate fingerprint: ${fingerprint
          ? `<code>${escapeHtml(fingerprint)}</code>`
          : 'could not be read here — do not proceed on the phone until the certificate below loads cleanly'}</p>` : ''}
        <p class="settings-hint">The phone will appear in “Pairings waiting for you” below with its
          name and address — approve it there. The code alone is never enough; it is single-use
          and expires in 5 minutes.</p>
        <h4>Phone page not opening?</h4>
        <ul class="threat-list">
          <li>Phone and laptop on the <strong>same Wi-Fi</strong> — not guest Wi-Fi,
            mobile data, or a VPN on either device.</li>
          <li>Windows firewall: if it asked about ${desktopApp ? 'Sangam' : 'Python'}, allow it on
            <strong>Private networks</strong> (Windows Security → Firewall → Allow an app).</li>
          <li>Type the exact address above into the phone browser instead of scanning.</li>
          ${data.tls ? `<li>Certificate warning on the phone? Compare the fingerprint above,
            then tap Advanced / Show details → Proceed.</li>` : ''}
          <li>Still stuck? ${desktopApp ? 'Close and reopen the Sangam app' : 'Restart Sangam the usual way'}, then scan a fresh QR —
            addresses change when the router reassigns them.</li>
        </ul>
      </div>`;
    const canvas = pairCard.querySelector('[data-qr-canvas]');
    const countdownEl = pairCard.querySelector('[data-pair-countdown]');
    clearInterval(countdown);
    wrap.setAttribute('data-settings-retain', '');
    const tick = () => {
      if (!countdownEl.isConnected) {
        clearInterval(countdown);
        return;
      }
      const left = Math.max(0, Math.round((expiresAt - Date.now()) / 1000));
      if (left <= 0) {
        renderQrFinished('This QR expired.',
          'Codes last 5 minutes. Show a fresh QR and scan it with the phone camera.',
          'Show a new QR');
      } else {
        countdownEl.textContent = `Code expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
      }
    };
    tick();
    countdown = setInterval(tick, 1000);
    void ensureQrLibrary().then((ok) => {
      if (!canvas.isConnected) return;
      if (ok && window.SangamQR?.drawToCanvas(canvas, data.pair_url || data.payload, 4)) return;
      canvas.parentElement.innerHTML = `<p class="settings-hint">QR unavailable. Open this address on the phone:</p>
        <p><code>${escapeHtml(data.pair_url || data.payload)}</code></p>`;
    });
  }

  async function startPairing(forceNew = false) {
    if (!pairForm || !pairCard) return;
    // Reopening Devices inside the code's 5 minutes re-shows the same
    // QR (pairing starts are rate-limited); a manual click is a fresh
    // code. The cached QR is only reused for the same LAN address.
    if (!forceNew && lastPairingQr
        && new Date(lastPairingQr.expires_at) > new Date()
        && (!lanData.pair_url_base || lastPairingQr.lan_url === lanData.pair_url_base)) {
      renderQr(lastPairingQr);
      // It may already be claimed/denied/expired in another tab:
      // check now instead of leaving a dead QR up until the poll.
      void refreshPairings();
      return;
    }
    const draft = nameInput ? nameInput.value.trim() : '';
    await trackWrite('Starting pairing…', async () => {
      try {
        const resp = await apiPost('/devices/pairing/start', { device_name: draft || 'Phone' }, false);
        const data = await resp.json();
        if (!resp.ok) throw new Error(plainApiMessage(resp.status, data.detail));
        if (!wrap.isConnected) return;
        submittedName = draft;
        syncDraft();
        lastPairingQr = data;
        renderQr(data);
        await refreshPairings();
      } catch (e) {
        // In-card, not toast-only: a failed start must not leave a
        // blank QR area with no explanation or retry.
        if (wrap.isConnected) {
          showLinkError(`Could not show a QR code: ${e.message || e} Tap “Pair a new device” to try again.`);
        }
      }
    });
  }

  // P29-LINK defect #2: opening Devices on the laptop with phone
  // linking ready shows the QR immediately — no hunting for a button.
  // Only when provably reachable (known Wi-Fi bind) and loaded on the
  // laptop itself; an unknown bind keeps one explicit click, and a
  // paired phone opening Settings does not mint codes for itself.
  if (lanState === 'reachable' && isLoopbackHost(window.location.hostname)) {
    void startPairing(false);
  }

  // Poll pairings while this section is on screen: 3 s while a
  // pairing is live (approval should feel instant), else 15 s.
  const poll = () => {
    if (!wrap.isConnected) {
      clearInterval(countdown);
      lifetime.abort();
      return;
    }
    if (!writing && !wrap.closest('[hidden], .hidden')) void refreshPairings();
    const live = pairingsList.querySelector('[data-pairing-row]') !== null
      || (pairCard && pairCard.querySelector('[data-pair-code]') !== null);
    pollTimer = setTimeout(poll, live ? 3000 : 15000);
  };
  pollTimer = setTimeout(poll, 3000);
}
