// browser_driver.mjs — Batch 2 browser driver (Node + playwright-core).
//
// Reads ONE JSON object on stdin: { actions: [...], profileDir: "..." }
//   navigate  { url }                    -> { url, title, status }
//   click     { selector }
//   type      { selector, text }
//   submit    { selector, purpose? }     -> form submit / purchase / message
//   extract   { selector? }              -> page text (or element text)
//   extract   { fields: { name: selector, ... } } -> structured records
//   screenshot { name? }                 -> PNG under profileDir/screenshots/
//
// Uses an ISOLATED profile dir (a caller-supplied workspace dir), never
// the user's daily browser profile. Prints ONE JSON object on stdout:
//   { results: [{ action, ok, ... }] }
// and exits non-zero with { error } on stdout when the engine is
// unavailable, so the Python wrapper can return 503 instead of faking
// results. Chromium comes from the repo's node_modules (playwright-core)
// with the browser binary under ~/.cache/ms-playwright.
//
// SG-0654: after each action the driver writes browser.progress.json
// into the profile dir (current action/URL + completed/total — never
// typed text, extracted text, or field values) so the live endpoint
// can show per-action progress without a progress channel.
// SG-0656: after each navigate/click the driver checks the live URL
// and title for barrier signals and stops early with a `barrier`
// marker result (the end-of-run Python detector still covers text
// markers). Navigate results carry the HTTP status.
// SG-0655 (D-BR2-4): the driver also polls a pause marker at the top
// of each action iteration (after the cancel marker) and stops with a
// `paused` marker result carrying the first unexecuted action index,
// so the route can store the remainder for resume.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

function fail(message) {
  console.log(JSON.stringify({ error: message }));
  process.exit(3);
}

function readStdin() {
  return new Promise((resolve, reject) => {
    let data = '';
    process.stdin.setEncoding('utf8');
    process.stdin.on('data', (c) => { data += c; });
    process.stdin.on('end', () => resolve(data));
    process.stdin.on('error', reject);
  });
}

// SG-0659: continuous scope enforcement. Mirrors Python
// `security_guardrails.check_scope` exactly: patterns are exact hosts
// (`example.com`) or wildcards (`*.example.com` — subdomains only, not
// the apex). An empty allowlist denies everything. Scheme/credentials
// were already validated by the route + Python wrapper before the run;
// this function answers only "is this live URL's host in scope?".
// SG-0652 (D-BR-7): patterns may pin a port (`example.com:8443`,
// `*.example.com:8443`). A bare host pattern matches only the scheme's
// default port (443 https / 80 http); a pinned pattern matches only
// its port. Kept as a pure top-level function so it can be exercised
// without a browser (see tests/test_sg0652_browser_port_scope.py,
// which extracts this exact source text and runs it under node).
function isUrlInScope(url, patterns) {
  if (!Array.isArray(patterns) || patterns.length === 0) return false;
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  const host = parsed.hostname.toLowerCase();
  if (!host) return false;
  const scheme = parsed.protocol.toLowerCase();
  const defaultPort = scheme === 'https:' ? 443 : scheme === 'http:' ? 80 : null;
  const port = parsed.port ? Number(parsed.port) : defaultPort;
  for (const raw of patterns) {
    const pat = String(raw || '').trim().toLowerCase();
    if (!pat) continue;
    // Split an optional :port pin off the pattern (a non-numeric tail
    // is not a pin — the whole pattern then matches nothing).
    let hostPat = pat;
    let portPin = null;
    const colon = pat.lastIndexOf(':');
    if (colon !== -1 && /^\d+$/.test(pat.slice(colon + 1))) {
      hostPat = pat.slice(0, colon);
      portPin = Number(pat.slice(colon + 1));
    }
    if (portPin === null) {
      if (port === null || port !== defaultPort) continue;
    } else if (port !== portPin) {
      continue;
    }
    if (hostPat.startsWith('*.')) {
      const suffix = hostPat.slice(1); // ".example.com"
      if (host.endsWith(suffix) && host !== hostPat.slice(2)) return true;
    } else if (host === hostPat) {
      return true;
    }
  }
  return false;
}

// SG-0656 (D-BR-8): barrier signals in a live URL / page title, as a
// pure function so it can be exercised without a browser (same test
// file as isUrlInScope). Mirrors Python `browser_agent._url_barrier`
// plus the title half of `detect_access_barrier`: redirect tokens and
// CAPTCHA/login title markers. Text markers are deliberately NOT
// checked here — reading page text after every action would need an
// extra evaluate per action; the end-of-run Python detector covers
// them. Returns { kind, signal, evidence } or null.
const URL_BARRIER_TOKENS = {
  login: 'login', signin: 'login', 'sign-in': 'login',
  auth: 'login', captcha: 'captcha', challenge: 'captcha',
};
const CAPTCHA_TITLE_MARKERS = ['recaptcha', 'hcaptcha', 'captcha',
  'verify you are human', "verify you're human", "i'm not a robot"];
function detectBarrierSignal(url, title) {
  if (typeof url === 'string' && url) {
    const rest = url.toLowerCase().replace(/^[a-z][a-z0-9+.-]*:\/\/[^/?#]*/, '');
    const tokens = rest.split(/[/:?&#=._-]+/);
    for (const token of tokens) {
      const kind = URL_BARRIER_TOKENS[token];
      if (kind) {
        return { kind, signal: `redirect to ${token} URL`, evidence: url.slice(0, 200) };
      }
    }
  }
  if (typeof title === 'string' && title) {
    const lowered = title.toLowerCase();
    for (const marker of CAPTCHA_TITLE_MARKERS) {
      if (lowered.includes(marker)) {
        return { kind: 'captcha', signal: `challenge marker in title: ${marker}`, evidence: title.slice(0, 200) };
      }
    }
    if (lowered.includes('sign in') || lowered.includes('log in') || lowered.includes('login')) {
      return { kind: 'login', signal: 'login page title', evidence: title.slice(0, 200) };
    }
  }
  return null;
}

function findChromiumExecutable() {
  if (process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH) {
    return process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  }
  const cache = path.join(os.homedir(), '.cache', 'ms-playwright');
  if (!fs.existsSync(cache)) return null;
  for (const dir of fs.readdirSync(cache)) {
    if (!dir.startsWith('chromium')) continue;
    for (const candidate of [
      path.join(cache, dir, 'chrome-linux', 'chrome'),
      path.join(cache, dir, 'chrome-linux64', 'chrome'),
      path.join(cache, dir, 'chrome-mac', 'Chromium.app', 'Contents', 'MacOS', 'Chromium'),
    ]) {
      if (fs.existsSync(candidate)) return candidate;
    }
  }
  return null;
}

const main = async () => {
  let payload;
  try {
    payload = JSON.parse(await readStdin());
  } catch {
    fail('driver: stdin was not valid JSON');
    return;
  }
  const actions = payload.actions || [];
  const profileDir = payload.profileDir || path.join(os.tmpdir(), 'sangam-browser-profile');
  // SG-0659: the allowlist the Python wrapper passes for continuous
  // scope enforcement (see isUrlInScope above). Absent/empty means
  // "deny everything" — a run that reaches the driver without patterns
  // stops at its first navigation rather than browsing unscoped.
  const allowedPatterns = Array.isArray(payload.allowedPatterns) ? payload.allowedPatterns : [];
  // SG-0655: on-disk cancel marker, polled at the top of each action
  // iteration. The route creates it under the run's profile dir;
  // payload.cancelFile carries the exact path, defaulting to
  // <profileDir>/cancel.requested. No kill / signal handling: the
  // current action finishes (up to its timeout), then the loop
  // breaks, a cancelled marker result is appended, and the run falls
  // through the existing finally + single console.log, so partial
  // results and screenshots already on disk survive.
  const cancelFile = payload.cancelFile || path.join(profileDir, 'cancel.requested');
  // SG-0655 (D-BR2-4): on-disk pause marker, polled at the top of
  // each action iteration, after the cancel check (cancel wins when
  // both are set). The current action finishes, then the loop breaks,
  // a paused marker result is appended (with the index of the first
  // unexecuted action), and the run falls through the existing
  // finally + single console.log, so partial results and screenshots
  // already on disk survive — and, unlike cancel, the profile is NOT
  // cleaned up by the route, so resume continues in the same profile.
  const pauseFile = payload.pauseFile || path.join(profileDir, 'pause.requested');
  fs.mkdirSync(profileDir, { recursive: true });
  const shotDir = path.join(profileDir, 'screenshots');
  fs.mkdirSync(shotDir, { recursive: true });

  let chromium;
  try {
    const mod = await import('playwright-core');
    chromium = mod.chromium;
  } catch {
    fail('driver: playwright-core is not installed (repo node_modules missing)');
    return;
  }
  const executablePath = findChromiumExecutable();
  if (!executablePath) {
    fail('driver: no Chromium binary found under ~/.cache/ms-playwright');
    return;
  }

  let context;
  try {
    // SG-0648: --no-sandbox is a deployment-environment property,
    // not a driver toggle — the Chromium sandbox cannot be enabled in
    // this environment at all (probed 2026-12-05: refused as root,
    // SIGTRAP as a non-root user). On a host where the agent runs
    // non-root on a sandbox-capable kernel, drop the flag.
    context = await chromium.launchPersistentContext(profileDir, {
      headless: true, executablePath,
      args: ['--no-sandbox', '--disable-dev-shm-usage'],
    });
  } catch (err) {
    fail(`driver: failed to launch Chromium: ${err.message}`);
    return;
  }
  const page = context.pages()[0] || await context.newPage();
  const results = [];
  const outOfScopeUrls = [];
  // SG-0654: progress file, written after each action (best-effort —
  // a failed write never stops the run). Current action + live URL +
  // completed/total only; typed text, extracted text and field values
  // are never written here, so the live endpoint can surface the file
  // without leaking them.
  const progressFile = path.join(profileDir, 'browser.progress.json');
  const writeProgress = (index, action, selector) => {
    let liveUrl = '';
    try { liveUrl = page.url(); } catch { liveUrl = ''; }
    try {
      fs.writeFileSync(progressFile, JSON.stringify({
        action_index: index, action: action || '?',
        selector: selector || null, url: liveUrl || null,
        completed: index + 1, total: actions.length,
        updated_at: new Date().toISOString(),
      }));
    } catch { /* best-effort */ }
  };
  // SG-0659: after any step that can move the page (navigate, click,
  // submit), re-check the LIVE url against the allowlist and stop the
  // run on scope exit — a redirect or onward link the pre-run check
  // never saw. Returns true when the run must stop; records the
  // offending URL.
  const checkScopeOrStop = (index) => {
    let live = '';
    try { live = page.url(); } catch { live = ''; }
    if (!isUrlInScope(live, allowedPatterns)) {
      outOfScopeUrls.push(live);
      results.push({ action: 'scope', ok: false, out_of_scope: true,
                     url: live, error: 'navigation left the approved scope' });
      writeProgress(index, 'scope', null);
      return true;
    }
    return false;
  };
  // SG-0656 (D-BR-8): after a move, check the live URL + title for a
  // barrier and stop early with a `barrier` marker result (the
  // end-of-run Python detector fires on its url/title, so the route's
  // audit/response path is unchanged). Returns true when the run must
  // stop. Text markers are not checked here (see detectBarrierSignal).
  const checkBarrierOrStop = async (index) => {
    let liveUrl = '';
    let liveTitle = '';
    try { liveUrl = page.url(); } catch { liveUrl = ''; }
    try { liveTitle = await page.title(); } catch { liveTitle = ''; }
    const barrier = detectBarrierSignal(liveUrl, liveTitle);
    if (barrier) {
      results.push({ action: 'barrier', ok: false, barrier,
                     url: liveUrl, title: liveTitle });
      writeProgress(index, 'barrier', null);
      return true;
    }
    return false;
  };
  // After a move (navigate / click / submit): scope first, then the
  // barrier check. A click can navigate (link, submit, JS redirect).
  const afterMoveOrStop = async (index) => {
    if (checkScopeOrStop(index)) return true;
    return checkBarrierOrStop(index);
  };
  try {
    for (let i = 0; i < actions.length; i++) {
      const a = actions[i];
      // SG-0655: stop after the current action when cancel was
      // requested; the marker result records where the run stopped.
      if (fs.existsSync(cancelFile)) {
        results.push({ action: a.action || '?', ok: false, cancelled: true,
                       error: 'browser run cancelled' });
        writeProgress(i, a.action || '?', a.selector || null);
        break;
      }
      // SG-0655 (D-BR2-4): pause holds state — same boundary as
      // cancel, but the marker result carries paused + the index of
      // the first unexecuted action so the route can store the
      // remainder for resume.
      if (fs.existsSync(pauseFile)) {
        results.push({ action: 'paused', ok: false, paused: true,
                       action_index: i, error: 'browser run paused' });
        writeProgress(i, 'paused', null);
        break;
      }
      try {
        if (a.action === 'navigate') {
          // SG-0656: the goto response carries the HTTP status, so a
          // 401/403 is detected from the status, not the error string.
          const response = await page.goto(a.url, { waitUntil: 'domcontentloaded', timeout: 30000 });
          const status = response ? response.status() : null;
          results.push({ action: 'navigate', ok: true, url: page.url(), title: await page.title(), status });
          if (await afterMoveOrStop(i)) break;
        } else if (a.action === 'click') {
          await page.click(a.selector, { timeout: 15000 });
          results.push({ action: 'click', ok: true, selector: a.selector });
          if (await afterMoveOrStop(i)) break;
        } else if (a.action === 'submit') {
          // SG-0650/SG-0657: a submit is a click on the submit control
          // (form / purchase / message per `purpose`), plus the same
          // scope + barrier re-checks as a click. The route guarantees
          // a matching review exists before the driver ever runs.
          await page.click(a.selector, { timeout: 15000 });
          results.push({ action: 'submit', ok: true, selector: a.selector });
          if (await afterMoveOrStop(i)) break;
        } else if (a.action === 'type') {
          await page.fill(a.selector, a.text ?? '', { timeout: 15000 });
          results.push({ action: 'type', ok: true, selector: a.selector });
        } else if (a.action === 'extract') {
          if (a.fields && typeof a.fields === 'object' && !Array.isArray(a.fields)) {
            // SG-0651: structured extraction — one textContent per
            // named field; a selector matching nothing yields null
            // (listed in `missing`), never an error; each value is
            // capped at 2000 chars (Python truncates again, defence
            // in depth).
            const out = {};
            const missing = [];
            for (const [name, sel] of Object.entries(a.fields)) {
              let value = null;
              try { value = await page.textContent(sel, { timeout: 15000 }); } catch { value = null; }
              if (value == null) { missing.push(name); out[name] = null; }
              else out[name] = String(value).slice(0, 2000);
            }
            results.push({ action: 'extract', ok: true, selector: a.selector || null, fields: out, missing });
          } else {
            const text = a.selector
              ? await page.textContent(a.selector, { timeout: 15000 })
              : await page.evaluate(() => document.body ? document.body.innerText.slice(0, 8000) : '');
            results.push({ action: 'extract', ok: true, selector: a.selector || null, text: text || '' });
          }
        } else if (a.action === 'screenshot') {
          const name = `${(a.name || 'shot').replace(/[^A-Za-z0-9._-]/g, '_')}.png`;
          const file = path.join(shotDir, name);
          await page.screenshot({ path: file, fullPage: false });
          results.push({ action: 'screenshot', ok: true, screenshot: file });
        } else {
          results.push({ action: a.action || '?', ok: false, error: 'unknown action' });
        }
      } catch (err) {
        results.push({ action: a.action || '?', ok: false, error: String(err.message || err).slice(0, 500) });
      }
      writeProgress(i, a.action, a.selector || null);
    }
  } finally {
    await context.close();
  }
  console.log(JSON.stringify({
    results,
    out_of_scope: outOfScopeUrls.length > 0,
    out_of_scope_urls: outOfScopeUrls,
    // SG-0655: top-level flag so the Python wrapper need not infer
    // cancellation from the marker result alone.
    cancelled: results.some((r) => r.cancelled === true),
    // SG-0655 (D-BR2-4): top-level pause flag + the index of the
    // first unexecuted action (from the paused marker result).
    paused: results.some((r) => r.paused === true),
    paused_index: (() => {
      const marker = results.find((r) => r.paused === true);
      return marker && Number.isInteger(marker.action_index) ? marker.action_index : null;
    })(),
  }));
};

main();
