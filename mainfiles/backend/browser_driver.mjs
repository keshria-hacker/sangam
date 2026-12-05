// browser_driver.mjs — Batch 2 browser driver (Node + playwright-core).
//
// Reads ONE JSON object on stdin: { actions: [...], profileDir: "..." }
//   navigate  { url }
//   click     { selector }
//   type      { selector, text }
//   extract   { selector? }  -> page text (or element text)
//   screenshot { name? }     -> PNG under profileDir/screenshots/
//
// Uses an ISOLATED profile dir (a caller-supplied workspace dir), never
// the user's daily browser profile. Prints ONE JSON object on stdout:
//   { results: [{ action, ok, ... }] }
// and exits non-zero with { error } on stdout when the engine is
// unavailable, so the Python wrapper can return 503 instead of faking
// results. Chromium comes from the repo's node_modules (playwright-core)
// with the browser binary under ~/.cache/ms-playwright.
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
// Kept as a pure top-level function so it can be exercised without a
// browser (see tests/test_p1_security_browser.py, which extracts this
// exact source text and runs it under node).
function isUrlInScope(url, patterns) {
  if (!Array.isArray(patterns) || patterns.length === 0) return false;
  let host = '';
  try {
    host = new URL(url).hostname.toLowerCase();
  } catch {
    return false;
  }
  if (!host) return false;
  for (const raw of patterns) {
    const pat = String(raw || '').trim().toLowerCase();
    if (!pat) continue;
    if (pat.startsWith('*.')) {
      const suffix = pat.slice(1); // ".example.com"
      if (host.endsWith(suffix) && host !== pat.slice(2)) return true;
    } else if (host === pat) {
      return true;
    }
  }
  return false;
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
  // SG-0659: after any step that can move the page (navigate, click),
  // re-check the LIVE url against the allowlist and stop the run on
  // scope exit — a redirect or onward link the pre-run check never saw.
  // Returns true when the run must stop; records the offending URL.
  const checkScopeOrStop = () => {
    let live = '';
    try { live = page.url(); } catch { live = ''; }
    if (!isUrlInScope(live, allowedPatterns)) {
      outOfScopeUrls.push(live);
      results.push({ action: 'scope', ok: false, out_of_scope: true,
                     url: live, error: 'navigation left the approved scope' });
      return true;
    }
    return false;
  };
  try {
    for (const a of actions) {
      // SG-0655: stop after the current action when cancel was
      // requested; the marker result records where the run stopped.
      if (fs.existsSync(cancelFile)) {
        results.push({ action: a.action || '?', ok: false, cancelled: true,
                       error: 'browser run cancelled' });
        break;
      }
      try {
        if (a.action === 'navigate') {
          await page.goto(a.url, { waitUntil: 'domcontentloaded', timeout: 30000 });
          results.push({ action: 'navigate', ok: true, url: page.url(), title: await page.title() });
          if (checkScopeOrStop()) break;
        } else if (a.action === 'click') {
          await page.click(a.selector, { timeout: 15000 });
          results.push({ action: 'click', ok: true, selector: a.selector });
          // A click can navigate (link, submit, JS redirect) — re-check.
          if (checkScopeOrStop()) break;
        } else if (a.action === 'type') {
          await page.fill(a.selector, a.text ?? '', { timeout: 15000 });
          results.push({ action: 'type', ok: true, selector: a.selector });
        } else if (a.action === 'extract') {
          const text = a.selector
            ? await page.textContent(a.selector, { timeout: 15000 })
            : await page.evaluate(() => document.body ? document.body.innerText.slice(0, 8000) : '');
          results.push({ action: 'extract', ok: true, selector: a.selector || null, text: text || '' });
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
  }));
};

main();
