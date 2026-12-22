/**
 * P7-2b phone pair page — pre-auth route /pair.
 * QR carries the 128-bit secret in the URL fragment (never sent to
 * the server as part of the URL); we POST it once to request pairing,
 * then poll claim until the laptop approves. The device token comes
 * back as an HttpOnly cookie — this page never sees it.
 */

function guessDeviceName() {
  const ua = navigator.userAgent || '';
  if (/iPhone/i.test(ua)) return 'iPhone';
  if (/iPad/i.test(ua)) return 'iPad';
  if (/Android/i.test(ua)) return 'Android phone';
  return 'Phone';
}

async function postJson(path, body) {
  const csrf = document.cookie.split('; ')
    .find((row) => row.startsWith('sangam_csrf='))?.split('=')[1];
  const resp = await fetch(`/api${path}`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...(csrf ? { 'X-CSRF-Token': csrf } : {}),
    },
    body: JSON.stringify(body),
  });
  let data = null;
  try { data = await resp.json(); } catch { data = null; }
  return { status: resp.status, ok: resp.ok, data };
}

export function renderPairPage() {
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ''));
  const secret = params.get('s') || '';
  const fingerprint = params.get('fp') || '';
  const isHttp = window.location.protocol === 'http:'
    && !['localhost', '127.0.0.1', '::1'].includes(window.location.hostname);

  let installPrompt = null;
  window.addEventListener('beforeinstallprompt', (e) => {
    e.preventDefault();
    installPrompt = e;
  });

  const overlay = document.createElement('div');
  overlay.className = 'auth-overlay pair-overlay';
  overlay.innerHTML = `
    <div class="auth-card pair-card-page" role="dialog" aria-labelledby="pairTitle">
      <span class="logo-mark auth-logo-mark" aria-hidden="true">
        <img src="/assets/logo.png" alt="" class="auth-logo app-logo">
      </span>
      <p class="auth-kicker">PAIR THIS DEVICE</p>
      <h1 id="pairTitle">Connect to your Sangam</h1>
      ${isHttp ? `<div class="lan-banner" data-pair-http-banner>Not encrypted — anyone on
        this Wi-Fi can read traffic between this phone and your laptop.</div>` : ''}
      <div data-pair-body>
        <p>${secret
          ? 'You scanned the pairing code. Give this device a name, then approve it on your laptop — no password needed.'
          : 'On your laptop open Settings → Devices and start a pairing, then type the 6-digit code here.'}</p>
        <div class="auth-field">
          <label for="pairDeviceName">Device name</label>
          <input id="pairDeviceName" type="text" autocomplete="off" maxlength="200">
        </div>
        ${secret ? '' : `<div class="auth-field">
          <label for="pairCode">6-digit code</label>
          <input id="pairCode" type="text" inputmode="numeric" autocomplete="one-time-code"
                 pattern="[0-9]{6}" maxlength="6" placeholder="123456">
        </div>`}
        ${fingerprint ? `<p class="auth-note">Laptop certificate fingerprint ends
          <code>…${fingerprint.replace(/[^a-z0-9]/gi, '')}</code> — if your browser warned
          about the certificate, check it matches before continuing.</p>` : ''}
        <p class="auth-error hidden" data-pair-error role="alert"></p>
        <button class="auth-submit" type="button" data-pair-connect>Request pairing</button>
        <p class="auth-note">The code expires in 5 minutes and works once.
          Approval on the laptop is always required.</p>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const body = overlay.querySelector('[data-pair-body]');
  const nameInput = overlay.querySelector('#pairDeviceName');
  nameInput.value = guessDeviceName();
  const errorEl = overlay.querySelector('[data-pair-error]');
  const connectBtn = overlay.querySelector('[data-pair-connect]');
  let polling = false;

  function showError(message) {
    errorEl.textContent = message;
    errorEl.classList.remove('hidden');
  }

  function showUnreachable(resume = null) {
    polling = false;
    // P51B102-D: the fallback address must carry THIS page's port —
    // the desktop app may run on another port when 8001 was busy,
    // and the old fixed-port name then opens nothing (or a stranger).
    const localAddr = `sangam.local${window.location.port ? `:${window.location.port}` : ''}`;
    body.innerHTML = `
      <p><strong>Can't reach your laptop.</strong></p>
      <ul class="pair-ladder">
        <li>Is this phone on the same Wi-Fi as the laptop — not guest
            Wi-Fi, mobile data, or a VPN?</li>
        <li>Is the laptop awake, with Sangam running and phone linking on?
            If you just turned phone linking on, close Sangam on the
            laptop and open it again.</li>
        <li>On Windows, did the firewall allow Sangam on Private networks?</li>
        <li>Try <code></code> in the address bar.</li>
        <li>Still stuck? Scan a fresh QR code from Settings → Devices.</li>
      </ul>
      <button class="auth-submit" type="button" data-pair-retry>Retry</button>`;
    body.querySelector('code').textContent = localAddr;
    body.querySelector('[data-pair-retry]').addEventListener('click', () => {
      // Mid-pairing, Retry resumes the same pairing (a reload loses
      // a hand-typed code and the waiting state with it).
      if (resume) resume();
      else window.location.reload();
    });
  }

  function showWaiting(deviceName, note = '') {
    // FIX20-SEC: the device name is typed by hand on this pre-auth
    // page — it must land as text, never as markup.
    body.innerHTML = `
      <p><strong>Waiting for approval on your laptop…</strong></p>
      <p class="auth-note">Open Settings → Devices on the laptop and approve
        “<span data-pair-device-name></span>”. This page continues by itself.</p>
      <p class="auth-note" data-pair-wait-note role="status"></p>
      <div class="auth-loading-spinner" aria-hidden="true">
        <div class="spinner-ring"></div><div class="spinner-dot"></div>
      </div>`;
    body.querySelector('[data-pair-device-name]').textContent = deviceName;
    body.querySelector('[data-pair-wait-note]').textContent = note;
  }

  function showPairingFinished(title, text) {
    // P51B102-D: the waiting screen replaced the form, so the old
    // error element/button were detached — an expired/used code
    // left this page spinning "Waiting for approval" forever.
    // Terminal states now replace the waiting screen itself.
    polling = false;
    body.innerHTML = `
      <p><strong></strong></p>
      <p class="auth-note" data-pair-finished-text></p>`;
    body.querySelector('strong').textContent = title;
    body.querySelector('[data-pair-finished-text]').textContent = text;
  }

  function showPaired() {
    // Strip the secret from history before anything else.
    history.replaceState(null, '', '/pair');
    const secure = window.isSecureContext;
    const ios = /iPhone|iPad/i.test(navigator.userAgent || '');
    body.innerHTML = `
      <p><strong>Paired.</strong> This device is now signed in to your Sangam.</p>
      ${secure
        ? `<p class="auth-note">Tip: add Sangam to your home screen for an app-like launch${
            ios ? ' — Share → Add to Home Screen' : ''}.</p>`
        : `<p class="auth-note">Installing to the home screen needs HTTPS; over plain
            HTTP, bookmark this address instead.</p>`}
      ${installPrompt ? '<button class="btn-secondary" type="button" data-pair-install>Install Sangam</button>' : ''}
      <button class="auth-submit" type="button" data-pair-open>Open Sangam</button>`;
    body.querySelector('[data-pair-open]').addEventListener('click', () => {
      window.location.replace('/');
    });
    body.querySelector('[data-pair-install]')?.addEventListener('click', async (event) => {
      const btn = event.currentTarget;
      btn.disabled = true;
      try {
        await installPrompt.prompt();
        const choice = await installPrompt.userChoice;
        if (choice?.outcome !== 'accepted') btn.textContent = 'Install was not started — use your browser menu to install';
      } catch {
        btn.textContent = 'Install was not started — use your browser menu to install';
      }
    });
  }

  async function pollClaim(pairingId, credential, delayMs, deviceName, failures = 0) {
    if (!polling) return;
    let result;
    try {
      result = await postJson('/devices/pairing/claim', { pairing_id: pairingId, ...credential });
    } catch {
      // A Wi-Fi blip is not the end of the pairing: keep waiting a
      // few rounds in plain sight, then offer the ladder with a
      // Retry that resumes this same pairing.
      if (failures < 4) {
        const note = body.querySelector('[data-pair-wait-note]');
        if (note) note.textContent = 'Connection to the laptop dropped — retrying…';
        setTimeout(() => pollClaim(pairingId, credential, delayMs, deviceName, failures + 1), 3000);
      } else {
        showUnreachable(() => {
          showWaiting(deviceName, 'Checking again…');
          polling = true;
          pollClaim(pairingId, credential, 2000, deviceName);
        });
      }
      return;
    }
    if (result.status === 202) {
      const note = body.querySelector('[data-pair-wait-note]');
      if (note && failures) note.textContent = '';
      setTimeout(() => pollClaim(pairingId, credential, Math.min(delayMs * 1.5, 5000), deviceName), delayMs);
      return;
    }
    if (result.ok) { polling = false; showPaired(); return; }
    if (result.data?.detail === 'pairing_denied') {
      showPairingFinished('Pairing was denied on the laptop.',
        'Start a new pairing in Settings → Devices and scan the fresh code.');
      return;
    }
    if (result.status === 429) {
      showPairingFinished('Too many incorrect codes.',
        'Wait a few minutes, then start a new pairing on the laptop and scan the fresh code.');
      return;
    }
    showPairingFinished('This pairing code is no longer valid.',
      'It expired (codes last 5 minutes) or was already used. '
      + 'Start a new pairing on the laptop and scan the fresh code.');
  }

  connectBtn.addEventListener('click', async () => {
    errorEl.classList.add('hidden');
    const code = overlay.querySelector('#pairCode')?.value.trim() || '';
    if (!secret && !/^\d{6}$/.test(code)) {
      showError('Type the 6-digit code shown on your laptop.');
      return;
    }
    const credential = secret ? { secret } : { code };
    connectBtn.disabled = true;
    connectBtn.textContent = 'Requesting…';
    let result;
    try {
      result = await postJson('/devices/pairing/request', {
        ...credential,
        device_name: nameInput.value.trim() || guessDeviceName(),
      });
    } catch {
      showUnreachable();
      return;
    }
    if (!result.ok) {
      connectBtn.disabled = false;
      connectBtn.textContent = 'Request pairing';
      if (result.status === 429) {
        showError('Too many incorrect codes. Wait a few minutes, then try a fresh code.');
      } else if (result.data?.detail === 'pairing_denied') {
        showError('Pairing was denied on the laptop. Start a new pairing there.');
      } else {
        showError('That code is not valid or has expired. Check the laptop for a fresh code.');
      }
      return;
    }
    const deviceName = nameInput.value.trim() || guessDeviceName();
    showWaiting(deviceName);
    polling = true;
    pollClaim(result.data.pairing_id, credential, 2000, deviceName);
  });
}
