/**
 * UX-refine wave spec (Wave-1 frontend worker — NOT run by the worker:
 * Playwright and ports 8001/5500 are shared, so the parent runs this).
 *
 * Journeys covered, each against a fresh backend:
 *  1. Guided setup is stepped: Step 1 shows one choice (three path
 *     buttons + skip), Step 2 shows only the chosen path's single action,
 *     Back returns to Step 1, Skip leaves the dismissible banner.
 *  2. Composer with no model: the input and send are disabled in place
 *     with the "Chat can't answer yet" explanation (REF-3, M-P01). The
 *     old journey 2 (slash menu typing) cannot run on a no-provider
 *     backend — typing into a disabled composer is the behaviour under
 *     test — so slash-menu typing is covered by the mock-provider specs
 *     instead; this spec asserts the disabled state that replaces it.
 *  3. Message actions: an assistant message seeded via the API carries
 *     Save / Workflow / Inspect buttons; Inspect opens the Inspector
 *     showing the message's tool-call evidence in place (no tab hop).
 *  4. Global HTTP-fallback banner module: on loopback it must NOT render
 *     (local dev is not a LAN exposure); the module exports the guard so
 *     the non-loopback path is unit-checkable without a LAN host.
 *
 * Precondition for journey 1: the backend has NO provider configured,
 * otherwise the setup panel correctly does not appear. Follows the
 * runs.spec.ts guard pattern (console.error / pageerror / HTTP >= 400
 * after login fail the run).
 */
import { test, expect, Page } from '@playwright/test';

test.use({
  launchOptions: {
    args: ['--disable-http-cache', '--disk-cache-size=1'],
  },
});

const FRONTEND_URL = process.env.E2E_FRONTEND_URL || 'http://127.0.0.1:5500';
const BACKEND_URL = process.env.E2E_BACKEND_URL || 'http://127.0.0.1:8001';
const PASS = 'Ux-Refine-Password-123';
const USER = 'uxrefineuser';

const ctx = { badResponses: [] as string[], consoleErrors: [] as string[], pageErrors: [] as string[], loggedIn: false };

function attachGuards(page: Page) {
  page.on('response', (r) => {
    const status = r.status();
    if (status >= 400) {
      if (status === 401 && !ctx.loggedIn) return;
      if (status === 403 && r.url().includes('/auth/register')) return;
      ctx.badResponses.push(`${r.request().method()} ${r.url()} -> ${status}`);
    }
  });
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      if (text.includes('Failed to load resource') || text.includes('net::ERR_')) return;
      ctx.consoleErrors.push(text.slice(0, 300));
    }
  });
  page.on('pageerror', (err) => ctx.pageErrors.push(String(err).slice(0, 300)));
}

async function register(page: Page) {
  const api = page.request;
  let resp = await api.post(`${BACKEND_URL}/api/auth/register`, {
    data: { username: USER, password: PASS },
  });
  if (resp.status() === 403) {
    resp = await api.post(`${BACKEND_URL}/api/auth/login`, {
      data: { username: USER, password: PASS },
    });
  }
  expect(resp.ok(), `API register/login failed: ${resp.status()}`).toBe(true);
  await page.goto(FRONTEND_URL);
  await page.waitForFunction(
    () => {
      const form = document.querySelector('#authForm');
      const overlay = document.querySelector('#authOverlay');
      return (form && !form.classList.contains('hidden')) ||
             (overlay && overlay.classList.contains('hidden'));
    },
    { timeout: 20000 },
  );
  if (await page.locator('#authOverlay.hidden').count()) {
    ctx.loggedIn = true;
    await page.waitForTimeout(1500);
    return;
  }
  await page.fill('#authUsername', USER);
  await page.fill('#authPassword', PASS);
  await page.click('#authSubmit');
  await expect(page.locator('#authOverlay')).toHaveClass(/hidden/, { timeout: 20000 });
  ctx.loggedIn = true;
  await page.waitForTimeout(1500);
}

function assertClean() {
  expect(ctx.badResponses, `HTTP >= 400: ${JSON.stringify(ctx.badResponses)}`).toEqual([]);
  expect(ctx.consoleErrors, `console.error: ${JSON.stringify(ctx.consoleErrors)}`).toEqual([]);
  expect(ctx.pageErrors, `pageerror: ${JSON.stringify(ctx.pageErrors)}`).toEqual([]);
}

test('Setup is stepped: one choice, then one action, with Back and Skip', async ({ page }) => {
  test.setTimeout(180000);
  attachGuards(page);
  await register(page);

  const panel = page.locator('#firstRunSetup');
  await expect(panel).toBeVisible({ timeout: 20000 });
  // Step 1: visible progress + exactly one choice group, no form yet.
  await expect(page.locator('#setupStepLabel')).toContainText('Step 1 of 2');
  await expect(page.locator('#setupProgressBar')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Use an online provider' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Use a free model on this computer' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Look around first' })).toBeVisible();
  await expect(page.locator('#setupKey')).toHaveCount(0);

  // Cloud path: Step 2 shows only that path's single action + Back.
  // REF-3: the key is tested before it is saved, the step links to the
  // provider's keys page, and it explains what a key is.
  await page.getByRole('button', { name: 'Use an online provider' }).click();
  await expect(page.locator('#setupStepLabel')).toContainText('Step 2 of 2');
  await expect(page.locator('#setupKey')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Test key & save it' })).toBeVisible();
  await expect(page.getByRole('button', { name: '← Back' })).toBeVisible();
  await expect(page.locator('#setupStepBody')).toContainText('tests it before saving it');
  await expect(page.locator('#setupKeyLink a')).toBeVisible();

  // Ollama path: failure text names the in-app path (REF-3, M-P58).
  await page.getByRole('button', { name: '← Back' }).click();
  await page.getByRole('button', { name: 'Use a free model on this computer' }).click();
  await expect(page.locator('#setupStepLabel')).toContainText('Step 2 of 2');
  await expect(page.getByRole('button', { name: 'Download a model in Sangam' })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Check connection' })).toBeVisible();

  // Back returns to Step 1; Skip leaves the banner, not a dead chat.
  await page.getByRole('button', { name: '← Back' }).click();
  await expect(page.locator('#setupStepLabel')).toContainText('Step 1 of 2');
  await page.getByRole('button', { name: "I'll configure later" }).click();
  await expect(panel).toHaveCount(0);
  await expect(page.locator('#setupBanner')).toBeVisible();

  // REF-3: one persisted dismissal — the banner × ends setup and it
  // never returns, even after a reload.
  await page.locator('#setupBannerDismiss').click();
  await expect(page.locator('#setupBanner')).toHaveCount(0);
  await page.reload();
  await page.waitForFunction(
    () => {
      const overlay = document.querySelector('#authOverlay');
      return overlay && overlay.classList.contains('hidden');
    },
    { timeout: 20000 },
  );
  await expect(page.locator('#setupBanner')).toHaveCount(0);
  await expect(page.locator('#firstRunSetup')).toHaveCount(0);
  assertClean();
});

test('Composer is disabled in place with no model (REF-3, M-P01)', async ({ page }) => {
  test.setTimeout(180000);
  attachGuards(page);
  await register(page);

  // No provider is configured on this backend, so the catalogue settles
  // with zero models: the composer must be disabled in place with its
  // own explanation — typing "/" for the slash menu is not possible
  // here. (Slash-menu typing is covered by the mock-provider specs;
  // see the header note.)
  const input = page.locator('#messageInput');
  await expect(input).toBeDisabled({ timeout: 20000 });
  await expect(input).toHaveAttribute('placeholder', "Chat can't answer yet — connect a provider or start Ollama");
  await expect(page.locator('#sendBtn')).toBeDisabled();
  await expect(page.locator('#chatProviderNotice')).toContainText("Chat can't answer yet — connect a provider or start Ollama");
  await expect(page.locator('#messages .msg')).toHaveCount(0);
  assertClean();
});

test('Message actions: Save, Workflow, Inspect with evidence in place', async ({ page, playwright }) => {
  test.setTimeout(180000);
  attachGuards(page);
  await register(page);

  // Seed one chat with a user question + an assistant answer via the
  // existing chats API (no model needed). Seeding uses a SEPARATE,
  // cookie-free request context with the page's LIVE Bearer token
  // (read from localStorage after login). Why not page.request: it
  // shares the context's cookies, and auth is cookie-first with no
  // Bearer fallback — the API login inside register() leaves a
  // session cookie that the UI-login fallback rotates server-side
  // (_create_session deletes all prior sessions), so page.request
  // sends a dead cookie and gets 401 (or 403 without a CSRF header).
  // The page's own localStorage token is always the live session.
  // Button visibility is checked on the reloaded message, while the
  // Inspector evidence rendering is checked by selecting an
  // in-session message object carrying a tool call (the shape
  // chat.js builds live); the append endpoint now also persists
  // evidence lists server-side (merge batch).
  const liveToken = await page.evaluate(() =>
    localStorage.getItem('sangam-access-token'));
  expect(liveToken, 'no live Bearer token in localStorage after login').not.toBeNull();
  const api = await playwright.request.newContext({
    extraHTTPHeaders: { Authorization: `Bearer ${liveToken}` },
  });
  const chat = await api.post(`${BACKEND_URL}/api/chats`, {
    // model is required and must resolve; ollama:<name> resolves
    // without a server call, and this test never streams.
    data: { title: 'UX refine seed', model: 'ollama:mock' },
  });
  expect(chat.ok(), `create chat failed: ${chat.status()}`).toBe(true);
  const chatId = (await chat.json()).id;
  const appended = await api.post(`${BACKEND_URL}/api/chats/${chatId}/messages`, {
    data: {
      messages: [
        { role: 'user', content: 'What files changed in the last commit?' },
        { role: 'assistant', content: 'Two files changed.' },
      ],
    },
  });
  expect(appended.ok(), `append messages failed: ${appended.status()}`).toBe(true);

  await page.reload();
  await page.waitForTimeout(2000);
  // Open the seeded chat from the sidebar history.
  await page.locator('.chat-history-item, [data-chat-id]').first().click();
  await page.waitForTimeout(2000);

  const asst = page.locator('#messages [data-test-id="msg-assistant"]').last();
  await expect(asst).toBeVisible();
  await expect(asst.getByRole('button', { name: 'Save as Markdown file' })).toBeVisible();
  await expect(asst.getByRole('button', { name: 'Turn this chat into a workflow' })).toBeVisible();

  // Inspect opens the Inspector next to chat (no tab hop). Then select
  // an in-session message with a tool call and check the evidence
  // section renders it in place.
  await asst.getByRole('button', { name: "Inspect this message's evidence" }).click();
  await expect(page.locator('#inspectorPanel:not(.hidden)')).toBeVisible({ timeout: 10000 });
  await page.evaluate(async () => {
    const mod = await import('/js/features/inspector/inspector.js');
    mod.setSelectedMessage({
      role: 'assistant',
      content: 'Two files changed.',
      tool_calls: [{ name: 'code_map', arguments: '{}', result: 'src/a.py, src/b.py', status: 'completed' }],
      citations: [{ title: 'Repo map', url: 'https://example.invalid/map' }],
    });
  });
  await expect(page.locator('#inspectorBody')).toContainText('Tool calls (1)');
  await expect(page.locator('#inspectorBody')).toContainText('code_map');
  await expect(page.locator('#inspectorBody')).toContainText('Citations (1)');
  assertClean();
});

test('Global HTTP banner module suppresses loopback, exports its guard', async ({ page }) => {
  test.setTimeout(180000);
  attachGuards(page);
  await register(page);

  const result = await page.evaluate(async () => {
    const mod = await import('/js/features/settings/http-banner.js');
    return {
      shouldShow: mod.shouldShowHttpBanner(),
      shown: mod.showGlobalHttpBanner(),
      bannerInDom: !!document.getElementById('sangam-lan-http-banner'),
    };
  });
  // Served on 127.0.0.1 over http: loopback must never show the banner.
  expect(result.shouldShow).toBe(false);
  expect(result.shown).toBe(false);
  expect(result.bannerInDom).toBe(false);
  assertClean();
});
