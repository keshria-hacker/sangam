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
                 maxlength="64" placeholder="123456">
        </div>`}
        ${fingerprint ? `<p class="auth-note">Laptop certificate fingerprint starts
          <code>${fingerprint.replace(/[^a-z0-9]/gi, '')}…</code> — if your browser warned
          about the certificate, check it matches before continuing.</p>` : ''}
        <p class="auth-error hidden" id="pairError" data-pair-error role="alert"></p>
        <button class="auth-submit" type="button" data-pair-connect>Request pairing</button>
        <p class="auth-note">Codes last 5 minutes from when they are shown on the
          laptop, and work once. Approval on the laptop is always required.</p>
      </div>
    </div>`;
  document.body.appendChild(overlay);
  const body = overlay.querySelector('[data-pair-body]');
  const nameInput = overlay.querySelector('#pairDeviceName');
  nameInput.value = guessDeviceName();
  const errorEl = overlay.querySelector('[data-pair-error]');
  const connectBtn = overlay.querySelector('[data-pair-connect]');
  let polling = false;
  // P51B127-H: keyboard users land on the first field they must
  // fill; a phone tap summons no keyboard unasked.
  if (window.matchMedia?.('(pointer: fine)').matches) {
    (overlay.querySelector('#pairCode') || nameInput).focus();
  }

  function showError(message, field = null) {
    errorEl.textContent = message;
    errorEl.classList.remove('hidden');
    // P51B127-H: an error must land focus on the field to fix (or
    // back on Request pairing, whose disabling dropped focus to
    // <body> — measured both widths), never strand the user.
    if (field) {
      field.setAttribute('aria-invalid', 'true');
      // H1: the error must be the field's description, not only
      // nearby text a screen reader may never join to it.
      field.setAttribute('aria-describedby', 'pairError');
      field.addEventListener('input', () => {
        field.removeAttribute('aria-invalid');
        field.removeAttribute('aria-describedby');
      }, { once: true });
      field.focus();
    } else if (document.activeElement === document.body
        && connectBtn.isConnected && !connectBtn.disabled) {
      connectBtn.focus();
    }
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

  let expiryTimer = null;
  function stripSecret() {
    // The secret is held in this page's memory for polling; it
    // does not need to stay in the address bar / history while
    // waiting, denied or expired (only success stripped it before).
    if (window.location.hash) history.replaceState(null, '', '/pair');
  }

  function showWaiting(deviceName, note = '', expiresAt = '', expiresInSeconds = null) {
    // FIX20-SEC: the device name is typed by hand on this pre-auth
    // page — it must land as text, never as markup.
    body.innerHTML = `
      <p><strong>Waiting for approval on your laptop…</strong></p>
      <p class="auth-note">Open Settings → Devices on the laptop and approve
        “<span data-pair-device-name></span>”. This page continues by itself.</p>
      <p class="auth-note" data-pair-wait-note role="status"></p>
      <p class="auth-note" data-pair-expiry role="status"></p>
      <div class="auth-loading-spinner" aria-hidden="true">
        <div class="spinner-ring"></div><div class="spinner-dot"></div>
      </div>`;
    body.querySelector('[data-pair-device-name]').textContent = deviceName;
    body.querySelector('[data-pair-wait-note]').textContent = note;
    stripSecret();
    clearInterval(expiryTimer);
    const expiryEl = body.querySelector('[data-pair-expiry]');
    // P51B123-D: count down a DURATION from the laptop, not the
    // laptop's timestamp on the phone's clock — a phone clock
    // minutes fast declared a live code expired (and a slow one
    // hid the real expiry). expires_at is the fallback only.
    const deadline = Number.isFinite(expiresInSeconds)
      ? Date.now() + Math.max(0, expiresInSeconds) * 1000
      : (expiresAt ? new Date(expiresAt).getTime() : NaN);
    showWaiting.deadline = Number.isFinite(deadline) ? deadline : null;
    if (expiryEl && Number.isFinite(deadline)) {
      const tick = () => {
        if (!expiryEl.isConnected) { clearInterval(expiryTimer); return; }
        const left = Math.round((deadline - Date.now()) / 1000);
        expiryEl.textContent = left > 0
          ? `Approve on the laptop within ${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} — then this code expires.`
          : 'This code has expired. Start a new pairing on the laptop and scan the fresh code.';
        if (left <= 0) clearInterval(expiryTimer);
      };
      tick();
      expiryTimer = setInterval(tick, 1000);
    }
  }

  function showPairingFinished(title, text) {
    stripSecret();
    clearInterval(expiryTimer);
    // P51B102-D: the waiting screen replaced the form, so the old
    // error element/button were detached — an expired/used code
    // left this page spinning "Waiting for approval" forever.
    // Terminal states now replace the waiting screen itself.
    polling = false;
    body.innerHTML = `
      <p><strong></strong></p>
      <p class="auth-note" data-pair-finished-text></p>
      <a class="auth-submit pair-again-link" href="/pair">Type a new code instead</a>`;
    body.querySelector('strong').textContent = title;
    body.querySelector('[data-pair-finished-text]').textContent = text;
  }

  function showPaired() {
    stripSecret();
    clearInterval(expiryTimer);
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

  async function pollClaim(pairingId, credential, delayMs, deviceName, failures = 0, deadlineMs = null) {
    if (!polling) return;
    // P51B123-D: once the code's time is up, a Wi-Fi drop or a
    // restarting laptop must not keep "retrying" a dead code or
    // offer a Retry that resumes it — say it expired, plainly.
    if (deadlineMs && Date.now() >= deadlineMs) {
      showPairingFinished('This pairing code is no longer valid.',
        'It expired (codes last 5 minutes) or was already used. '
        + 'Start a new pairing on the laptop and scan the fresh code.');
      return;
    }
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
        setTimeout(() => pollClaim(pairingId, credential, delayMs, deviceName, failures + 1, deadlineMs), 3000);
      } else {
        showUnreachable(() => {
          showWaiting(deviceName, 'Checking again…', '',
            deadlineMs ? Math.max(0, (deadlineMs - Date.now()) / 1000) : null);
          polling = true;
          pollClaim(pairingId, credential, 2000, deviceName, 0, deadlineMs);
        });
      }
      return;
    }
    // P51B117-D: a restarting laptop (5xx), phone linking turned
    // off, or encrypted LAN required are not an expired code.
    // 5xx retries like a Wi-Fi drop; the named LAN/TLS states say
    // what to fix on the laptop instead of blaming the code.
    if (result.status >= 500) {
      if (failures < 4) {
        const note = body.querySelector('[data-pair-wait-note]');
        if (note) note.textContent = 'The laptop is not answering properly yet — retrying…';
        setTimeout(() => pollClaim(pairingId, credential, delayMs, deviceName, failures + 1, deadlineMs), 3000);
      } else {
        showUnreachable(() => {
          showWaiting(deviceName, 'Checking again…', '',
            deadlineMs ? Math.max(0, (deadlineMs - Date.now()) / 1000) : null);
          polling = true;
          pollClaim(pairingId, credential, 2000, deviceName, 0, deadlineMs);
        });
      }
      return;
    }
    if (result.data?.detail === 'lan_disabled') {
      showPairingFinished('Phone linking was turned off on the laptop.',
        'Turn it on in Settings → Devices on the laptop, then start a new pairing and scan the fresh code.');
      return;
    }
    if (result.data?.detail === 'tls_required') {
      showPairingFinished('This Sangam requires an encrypted connection.',
        'Open the https:// address shown in Settings → Devices on the laptop and scan a fresh code from there.');
      return;
    }
    if (result.status === 202) {
      const note = body.querySelector('[data-pair-wait-note]');
      if (note && failures) note.textContent = '';
      const nextDeadline = Number.isFinite(result.data?.expires_in_seconds)
        ? Date.now() + Math.max(0, result.data.expires_in_seconds) * 1000
        : deadlineMs;
      setTimeout(() => pollClaim(pairingId, credential, Math.min(delayMs * 1.5, 5000), deviceName, 0, nextDeadline), delayMs);
      return;
    }
    if (result.ok) { polling = false; showPaired(); return; }
    if (result.data?.detail === 'pairing_denied') {
      showPairingFinished('Pairing was denied on the laptop.',
        'Start a new pairing in Settings → Devices and scan the fresh code.');
      return;
    }
    if (result.status === 429 && /polling too fast/i.test(result.data?.detail || '')) {
      // Checking too often is not a wrong code and does not end
      // the pairing — wait, then keep waiting for approval.
      const note = body.querySelector('[data-pair-wait-note]');
      if (note) note.textContent = 'Checking too often — waiting a few seconds, then continuing…';
      setTimeout(() => pollClaim(pairingId, credential, 5000, deviceName, failures, deadlineMs), 10000);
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

  // H1: Enter in either field means Request pairing — it used
  // to do nothing at all (no form on this page).
  overlay.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && e.target.matches('input')
        && !connectBtn.disabled) {
      e.preventDefault();
      connectBtn.click();
    }
  });

  connectBtn.addEventListener('click', async () => {
    errorEl.classList.add('hidden');
    // RAJ-B: grouped typing ("123-456" / "123 456") is the same
    // six digits people read aloud; the server cleans it too.
    // RAK-B: the box capped typing at 6 characters, so grouped
    // "123-456" lost its last digit before this cleaning ran;
    // a copied label ("Code: 123456") cleans here too.
    const code = (overlay.querySelector('#pairCode')?.value || '')
      .replace(/^\s*(?:your\s+)?(?:pair(?:ing)?\s+code|code)\s*(?:is\s+|[:=]\s*)?/i, '')
      .replace(/[\s.-]/g, '');
    if (!secret && !/^\d{6}$/.test(code)) {
      showError('Type the 6-digit code shown on your laptop.',
        overlay.querySelector('#pairCode'));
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
      // Keep the form (and a hand-typed code) so Retry is this
      // same button after the Wi-Fi is fixed — the old ladder
      // reloaded the page and lost the code.
      connectBtn.disabled = false;
      connectBtn.textContent = 'Request pairing';
      showError('Cannot reach the laptop. Check this phone is on the same Wi-Fi as the laptop (not guest Wi-Fi, mobile data, or a VPN), Sangam is running there, then tap Request pairing again.');
      return;
    }
    if (!result.ok) {
      connectBtn.disabled = false;
      connectBtn.textContent = 'Request pairing';
      if (result.status >= 500) {
        showError('The laptop is not answering properly yet — it may be restarting. Wait a few seconds, then tap Request pairing again.');
      } else if (result.data?.detail === 'lan_disabled') {
        showError('Phone linking is off on the laptop. Turn it on in Settings → Devices there, then try again — or scan a fresh code.');
      } else if (result.data?.detail === 'tls_required') {
        showError('This Sangam requires an encrypted connection. Open the https:// address shown in Settings → Devices on the laptop and scan a fresh code from there.');
      } else if (result.status === 429) {
        showError('Too many incorrect codes. Wait a few minutes, then try a fresh code.');
      } else if (result.data?.detail === 'pairing_denied') {
        showError('Pairing was denied on the laptop. Start a new pairing there.');
      } else {
        showError('That code is not valid or has expired. Check the laptop for a fresh code.',
          overlay.querySelector('#pairCode'));
      }
      return;
    }
    const deviceName = nameInput.value.trim() || guessDeviceName();
    showWaiting(deviceName, '', result.data.expires_at || '',
      Number.isFinite(result.data.expires_in_seconds) ? result.data.expires_in_seconds : null);
    polling = true;
    pollClaim(result.data.pairing_id, credential, 2000, deviceName, 0, showWaiting.deadline);
  });
}
