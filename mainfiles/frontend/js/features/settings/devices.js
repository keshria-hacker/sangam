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
import { apiDelete, apiGet, apiPost } from '../../shared/http.js';
import { showToast } from '../../shared/toast.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { getSetting } from '../../shared/settings_store.js';

console.log('[Module] settings/devices.js loaded');

const THREAT_HTML = `
  <h4>What this protects — and what it doesn't</h4>
  <p class="settings-hint">Protected:</p>
  <ul class="threat-list">
    <li>Same-Wi-Fi strangers without the code + host approval — they get nothing.</li>
    <li>Code guessing or replay — codes are single-use, expire in 5 minutes, are rate-limited, and still need your approval.</li>
    <li>Passive eavesdropping on the Wi-Fi — defeated in TLS mode (see the certificate below).</li>
    <li>A stolen phone — revoke that one device here and its token stops working immediately.</li>
    <li>Token-database theft — only token hashes are stored, never raw tokens.</li>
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

async function fetchJson(path) {
  // Returns { ok, status, data } without throwing on HTTP errors.
  // Network failures still throw (caller maps them to the unreachable panel).
  const resp = await apiGet(path, false);
  let data = null;
  try { data = await resp.json(); } catch { data = null; }
  return { ok: resp.ok, status: resp.status, data };
}

export async function renderDevicesSection(container) {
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
      <button type="button" class="btn-secondary" data-devices-retry>Retry</button>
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
  const lanReachable = lanState === 'reachable' || lanState === 'unknown';

  body.innerHTML = `
    ${window.location.protocol === 'http:' && !isLoopbackHost(window.location.hostname)
      ? `<div class="lan-banner">LAN connection is not encrypted — anyone on this Wi-Fi can read your traffic.</div>` : ''}
    <p class="settings-hint">The same Sangam UI on another device over Wi-Fi — no new account.
      Your laptop stays the host; the phone just talks to it.</p>
    <h4>Your LAN addresses</h4>
    <ul class="lan-url-list">${urlList}</ul>
    ${lanState === 'off'
      ? `<p class="settings-hint devices-note">LAN mode is off — nothing on your Wi-Fi can reach Sangam.
         Turn it on above, then restart Sangam the usual way (start.bat or
         <code>python start.py</code>) so it also listens on your Wi-Fi.</p>`
      : lanState === 'loopback_only'
        ? `<div class="lan-banner"><strong>One restart needed.</strong> LAN mode is on, but Sangam
           is only listening on this laptop, so a phone page will not open. Close Sangam and start
           it again the usual way (start.bat or <code>python start.py</code>) — with LAN mode on it
           now also listens on your Wi-Fi. On Windows, if the firewall asks, allow Python on
           <strong>Private networks</strong>. Then come back here and scan a fresh QR.</div>`
        : lanState === 'no_lan_address'
          ? `<div class="lan-banner"><strong>No Wi-Fi address found on this laptop.</strong>
             Connect the laptop to your Wi-Fi (a VPN alone is not enough), keep the phone on the
             same Wi-Fi, then reopen this page.</div>`
          : lanState === 'tls_required_not_serving'
            ? `<div class="lan-banner"><strong>Encrypted LAN is required but not serving yet</strong> —
               the phone would be turned away. Generate a certificate below and restart Sangam,
               or turn off “Require encrypted LAN (TLS)” above.</div>`
            : `<p class="settings-hint devices-note">${lanState === 'unknown'
              ? 'Pair a device below — if the phone page does not open, work through the checklist under the QR.'
              : `Reachable on your Wi-Fi${lanData.tls ? ' over TLS' : ''} — scan the QR below with your phone camera.`}
               Phone and laptop must be on the same Wi-Fi (not guest Wi-Fi or mobile data).
               Do not port-forward Sangam to the internet.</p>`}
    ${requireTls
      ? `<p class="settings-hint devices-note">Encrypted LAN (TLS) is required: unencrypted phone
         connections are rejected. ${lanData.tls ? 'This server is serving TLS.' :
         'This server is NOT serving TLS yet — generate a certificate below and restart Sangam the usual way.'}</p>`
      : `<div class="lan-banner">Phones connect over plain HTTP — anyone on this Wi-Fi can read the
         traffic. For encryption, generate a certificate below, restart Sangam the usual way
         (TLS is then automatic), and turn on
         “Require encrypted LAN (TLS)” above.</div>`}
    ${window.__sangamSwError
      ? `<p class="settings-hint devices-note">Diagnostics: service worker unavailable here
         (${escapeHtml(window.__sangamSwError)}). Install/offline needs HTTPS or localhost;
         pairing and chat still work.</p>` : ''}
    <h4>Pair a new device</h4>
    <form class="devices-pair-form" ${lanEnabled ? '' : 'hidden'}>
      <input type="text" class="provider-key-input" data-pair-name placeholder="Device name (e.g. My phone)" aria-label="Device name">
      <button type="submit" class="btn-secondary" data-device-write>Pair a new device</button>
    </form>
    <p class="settings-hint devices-note" data-pair-disabled ${lanEnabled ? 'hidden' : ''}>
      Turn on “Allow devices on my Wi-Fi (LAN mode)” above to pair a device.
      Pairing still needs your approval here on the laptop — the code alone is never enough.
    </p>
    <p class="settings-hint" data-device-status role="status"></p>
    <div data-pair-card></div>
    <h4>Pairings waiting for you <button type="button" class="btn-secondary btn-sm" data-pairings-refresh>Refresh</button></h4>
    <div data-pairings-list></div>
    <h4>Paired devices</h4>
    <div data-paired-list></div>
    <h4>Certificate (TLS)</h4>
    <div data-cert-block></div>
    <h4>If the laptop's address changes</h4>
    <p class="settings-hint devices-note">Wi-Fi addresses change when the router reassigns them (DHCP).
      If your phone stops reaching Sangam, try <code>sangam.local:${port}</code> first
      (mDNS rediscovery), or just scan a fresh QR code here — the QR doubles as rediscovery.
      Some guest Wi-Fi networks block device-to-device traffic entirely; use your main network.</p>
    <p class="settings-hint devices-note">Resetting your password revokes every paired device.
      Use Revoke below to remove one phone immediately (for example a stolen phone).</p>
    ${THREAT_HTML}`;

  const pairCard = body.querySelector('[data-pair-card]');
  const pairingsList = body.querySelector('[data-pairings-list]');
  const pairedList = body.querySelector('[data-paired-list]');
  const certBlock = body.querySelector('[data-cert-block]');
  const pairForm = body.querySelector('.devices-pair-form');
  const nameInput = body.querySelector('[data-pair-name]');
  const disabledHint = body.querySelector('[data-pair-disabled]');
  const status = body.querySelector('[data-device-status]');
  const lifetime = new AbortController();
  let submittedName = '';
  let writing = false;
  let pairingsRequest = 0;
  let countdown;

  function syncPairAvailability() {
    const enabled = Boolean(getSetting('LAN_ENABLED'));
    // P23-LINK: also require reachability — a QR issued while the
    // server only listens on this laptop can never open on a phone.
    const canPair = enabled && lanReachable;
    pairForm.hidden = !canPair;
    pairCard.hidden = !canPair;
    disabledHint.hidden = canPair;
    if (!canPair) {
      disabledHint.textContent = !enabled
        ? 'Turn on “Allow devices on my Wi-Fi (LAN mode)” above to pair a device. '
          + 'Pairing still needs your approval here on the laptop — the code alone is never enough.'
        : 'Pairing is paused until the step above is done — a QR shown now would not open on the phone.';
    }
  }
  const syncDraft = () => setWorkspaceDraftStatus(wrap, nameInput.value.trim() !== submittedName);
  nameInput.addEventListener('input', syncDraft);
  document.addEventListener('sangam:settings-changed', syncPairAvailability, { signal: lifetime.signal });
  syncPairAvailability();
  syncDraft();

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
          if (!resp.ok) throw new Error(data.detail || `Approve failed (${resp.status})`);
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
          if (!resp.ok) throw new Error(data.detail || `Deny failed (${resp.status})`);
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
      if (r.ok) renderPairings(r.data?.pairings || []);
      // P7-2b: a just-claimed phone must appear (revocable) without
      // reopening Settings.
      if (d.ok) renderPaired(d.data?.devices || []);
      return r.ok && d.ok;
    } catch {
      // Polling keeps the last list and retries; a manual Refresh
      // (manual=true) is told, so a stale list never looks fresh.
      return false;
    }
  }

  function renderPaired(list) {
    const rows = list || [];
    if (!rows.length) {
      pairedList.innerHTML = '<p class="settings-hint">No devices paired yet.</p>';
      return;
    }
    pairedList.innerHTML = rows.map((d) => `
      <div class="device-row" data-device-row="${escapeHtml(d.id)}">
        <span><strong>${escapeHtml(d.device_name)}</strong>
          <span class="settings-hint">paired ${escapeHtml(fmtTime(d.created_at))} · expires ${escapeHtml(fmtTime(d.expires_at))}
          · last used ${d.last_used_at ? escapeHtml(fmtTime(d.last_used_at)) : 'never'}${d.revoked ? ' · revoked' : ''}</span></span>
        ${d.revoked ? '' : `<button type="button" class="btn-secondary btn-sm sp-danger" data-revoke-device="${escapeHtml(d.id)}" aria-label="Revoke device ${escapeHtml(d.device_name)}">Revoke</button>`}
      </div>`).join('')
      + `<p><button type="button" class="btn-secondary btn-sm sp-danger" data-revoke-all>Revoke all devices</button></p>`;
    pairedList.querySelectorAll('[data-revoke-device]').forEach((btn) => {
      bindWrite(btn, 'Revoking device…', async () => {
        try {
          const resp = await apiDelete(`/devices/${btn.dataset.revokeDevice}`, false);
          if (!resp.ok) throw new Error(`Revoke failed (${resp.status})`);
          if (!wrap.isConnected) return;
          showToast({ type: 'success', message: 'Device revoked. Its token stops working immediately.' });
          const r = await fetchJson('/devices');
          if (r.ok && wrap.isConnected) renderPaired(r.data?.devices || []);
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
          if (!resp.ok) throw new Error(data.detail || `Revoke all failed (${resp.status})`);
          if (!wrap.isConnected) return;
          showToast({ type: 'success', message: `Revoked ${data.revoked || 0} device(s).` });
          const r = await fetchJson('/devices');
          if (r.ok && wrap.isConnected) renderPaired(r.data?.devices || []);
        } catch (e) {
          if (wrap.isConnected) showToast({ type: 'error', message: `Could not revoke devices: ${e.message || e}` });
        }
      }, {
        title: 'Revoke all devices?', message: 'Every phone must pair again.', confirmLabel: 'Revoke all',
      });
    }
  }

  function renderCert(info) {
    if (info && info.exists && info.fingerprint_sha256) {
      certBlock.innerHTML = `<p>Certificate fingerprint (SHA-256):<br>
        <code class="cert-fingerprint">${escapeHtml(info.fingerprint_sha256)}</code></p>
        <p class="settings-hint">Created ${escapeHtml(fmtTime(info.created_at))}.
        On first connect, the phone browser will warn about the self-signed certificate — compare the fingerprint
        it shows with this one. Browsers do not let a web page pin a certificate automatically, so this manual
        comparison is the check. On the phone: tap Advanced / Show details, then Proceed/Continue,
        after comparing. Restart Sangam the usual way to serve TLS
        (automatic once a certificate exists; <code>--no-tls</code> overrides). If the laptop's
        Wi-Fi address changes, the certificate no longer matches it — regenerate here (revokes all devices).</p>`;
    } else {
      certBlock.innerHTML = `<p class="settings-hint">No certificate yet. Generate one to enable TLS mode.</p>`;
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'btn-secondary btn-sm';
    btn.textContent = info && info.exists ? 'Regenerate certificate' : 'Generate certificate';
    bindWrite(btn, 'Saving certificate…', async () => {
      try {
        const resp = await apiPost('/devices/cert/regenerate', {}, false);
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || `Regenerate failed (${resp.status})`);
        if (!wrap.isConnected) return;
        clearInterval(countdown);
        wrap.removeAttribute('data-settings-retain');
        pairCard.replaceChildren();
        showToast({ type: 'success', message: data.warning || 'Certificate regenerated.' });
        renderCert(data);
        const r = await fetchJson('/devices');
        if (r.ok && wrap.isConnected) renderPaired(r.data?.devices || []);
        await refreshPairings();
      } catch (e) {
        if (wrap.isConnected) showToast({ type: 'error', message: `Could not regenerate certificate: ${e.message || e}` });
      }
    }, {
      title: 'Regenerate certificate?', message: 'Every device must pair again.', confirmLabel: 'Regenerate',
    });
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

  pairForm.addEventListener('submit', (event) => {
    event.preventDefault();
    if (pairForm.hidden) return;
    const draft = nameInput.value.trim();
    void trackWrite('Starting pairing…', async () => {
      try {
        const resp = await apiPost('/devices/pairing/start', { device_name: draft || 'Phone' }, false);
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || `Pairing failed (${resp.status})`);
        if (!wrap.isConnected) return;
        submittedName = draft;
        syncDraft();
        const expiresAt = new Date(data.expires_at);
        const fingerprint = data.fingerprint || '';
        pairCard.innerHTML = `
          <div class="pair-card">
            <div class="qr-wrap"><canvas data-qr-canvas width="220" height="220" role="img" aria-label="Pairing QR code"></canvas></div>
            <p class="settings-hint">Scan this QR code with the phone camera — Sangam opens on the phone.
              Or open <code>${escapeHtml(data.lan_url)}/pair</code> on the phone and type the code:</p>
            <div class="pair-code" data-pair-code>${escapeHtml(data.code)}</div>
            <p class="settings-hint" data-pair-countdown>Code expires at ${escapeHtml(fmtTime(data.expires_at))}</p>
            <p class="settings-hint">LAN address: <code>${escapeHtml(data.lan_url)}</code></p>
            <p class="settings-hint">Exact address in the QR (type it on the phone if scanning
              fails):<br><code class="cert-fingerprint">${escapeHtml(data.pair_url || data.payload)}</code></p>
            <p class="settings-hint">Certificate fingerprint: <code>${fingerprint
              ? escapeHtml(fingerprint) : 'none yet — generate a certificate below'}</code></p>
            <p class="settings-hint">The phone will appear in “Pairings waiting for you” above with its
              name and address — approve it there. The code alone is never enough; it is single-use
              and expires in 5 minutes.</p>
            <h4>Phone page not opening?</h4>
            <ul class="threat-list">
              <li>Phone and laptop on the <strong>same Wi-Fi</strong> — not guest Wi-Fi,
                mobile data, or a VPN on either device.</li>
              <li>Windows firewall: if it asked about Python, allow it on
                <strong>Private networks</strong> (Windows Security → Firewall → Allow an app).</li>
              <li>Type the exact address above into the phone browser instead of scanning.</li>
              ${data.tls ? `<li>Certificate warning on the phone? Compare the fingerprint above,
                then tap Advanced / Show details → Proceed.</li>` : ''}
              <li>Still stuck? Restart Sangam the usual way, then scan a fresh QR —
                addresses change when the router reassigns them.</li>
            </ul>
          </div>`;
        const canvas = pairCard.querySelector('[data-qr-canvas]');
        const countdownEl = pairCard.querySelector('[data-pair-countdown]');
        clearInterval(countdown);
        wrap.setAttribute('data-settings-retain', '');
        countdown = setInterval(() => {
          if (!countdownEl.isConnected) {
            clearInterval(countdown);
            return;
          }
          const left = Math.max(0, Math.round((expiresAt - Date.now()) / 1000));
          if (left <= 0) {
            countdownEl.textContent = 'Code expired — start a new pairing.';
            wrap.removeAttribute('data-settings-retain');
            clearInterval(countdown);
          } else {
            countdownEl.textContent = `Code expires in ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')}`;
          }
        }, 1000);
        void ensureQrLibrary().then((ok) => {
          if (!canvas.isConnected) return;
          if (ok && window.SangamQR?.drawToCanvas(canvas, data.pair_url || data.payload, 4)) return;
          canvas.parentElement.innerHTML = `<p class="settings-hint">QR unavailable. Open this address on the phone:</p>
            <p><code>${escapeHtml(data.pair_url || data.payload)}</code></p>`;
        });
        await refreshPairings();
      } catch (e) {
        if (wrap.isConnected) showToast({ type: 'error', message: `Could not start pairing: ${e.message || e}` });
      }
    });
  });

  // Poll pairings while this section is on screen: 3 s while a
  // pairing is live (approval should feel instant), else 15 s.
  let pollTimer;
  const poll = () => {
    if (!wrap.isConnected) {
      clearInterval(countdown);
      lifetime.abort();
      return;
    }
    if (!writing && !wrap.closest('[hidden], .hidden')) void refreshPairings();
    const live = pairingsList.querySelector('[data-pairing-row]') !== null
      || pairCard.querySelector('[data-pair-code]') !== null;
    pollTimer = setTimeout(poll, live ? 3000 : 15000);
  };
  pollTimer = setTimeout(poll, 3000);
}
