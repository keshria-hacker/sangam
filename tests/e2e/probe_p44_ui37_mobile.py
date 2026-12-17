"""Standalone browser probe for P44-UI37-MOBILE.

Real Chromium, fresh scratch DB, mock provider, desktop + mobile.
Calendar/Email/Automations unseen-state honesty, calendar default
view, 44px targets at 360/390/430. Screenshots internal only; text-only reporting.

Run: .venv-linux/bin/python -u tests/e2e/probe_p44_ui37_mobile.py
"""
from __future__ import annotations

import functools
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import suppress
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.fernet import Fernet
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
ARTIFACTS = ROOT / "test-results" / "p44-ui37-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def copyfile(self, source, outputfile):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(source, outputfile)


def _api(backend_url, path, data=None, *, token=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def main() -> int:
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="sangam-p44ui-") as temporary:
        snapshot = Path(temporary)
        paths = (subprocess.check_output(
            ["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode().split("\0"))
        new_paths = (subprocess.check_output(
            ["git", "ls-files", "--others", "--exclude-standard", "-z",
             "mainfiles/frontend/js", "mainfiles/backend"], cwd=ROOT)
            .decode().split("\0"))
        paths.extend(p for p in new_paths if p.endswith((".py", ".js")))
        for relative in filter(None, dict.fromkeys(paths)):
            source = ROOT / relative
            if source.is_file():
                dest = snapshot / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, dest)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(QuietHandler,
                              directory=str(snapshot / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        frontend_url = f"http://127.0.0.1:{frontend.server_port}"
        frontend_alias = f"http://localhost:{frontend.server_port}"
        backend_url = f"http://127.0.0.1:{port}"
        backend_cwd = snapshot / "backend-cwd"
        backend_cwd.mkdir()
        env = {k: v for k, v in os.environ.items()
               if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(
            TEST_MODE="1", SANGAM_MOCK_PROVIDER="1", PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snapshot / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snapshot}/probe.db",
            ALLOWED_ORIGINS=json.dumps([frontend_url, frontend_alias]),
            FEATURE_MCP="false", OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none", VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
        )
        log_handle = (ARTIFACTS / "backend.log").open("w", encoding="utf-8")
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=port)],
            cwd=backend_cwd, env=env, stdout=log_handle,
            stderr=subprocess.STDOUT)
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"backend exited {proc.returncode}")
                try:
                    with opener.open(backend_url + "/api/health", timeout=1) as resp:
                        if resp.status == 200:
                            break
                except (OSError, urllib.error.URLError):
                    time.sleep(0.5)
            else:
                raise RuntimeError("backend startup timed out")
            return _probe(frontend_url, backend_url)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log_handle.close()
            frontend.shutdown()
            frontend.server_close()



def _open_feature(page, feature_id, search):
    page.locator("#tabAdd").click()
    page.wait_for_timeout(400)
    page.locator("[data-picker-search-input]").fill(search)
    page.wait_for_timeout(500)
    page.locator(f'[data-tab-tool="{feature_id}"]').first.click()
    page.wait_for_timeout(2000)


def _probe(frontend_url, backend_url) -> int:
    page_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(
            viewport={"width": 1280, "height": 900}, service_workers="block")
        page = context.new_page()
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.route("**/*", lambda route: (
            route.continue_()
            if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
            else route.abort()))
        context.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        _api(backend_url, "/api/auth/register",
             {"username": "p44uiprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1200)
        check("welcome screen still first",
              page.evaluate("() => !!document.querySelector('#authOverlay:not(.hidden)')"))
        page.get_by_role("button", name="Begin").click()
        page.wait_for_timeout(800)
        page.locator("#authUsername").fill("p44uiprobe")
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)
        laws = page.evaluate("""() => ({
          stripH: document.querySelector('#tabStrip').getBoundingClientRect().height,
          stripBg: getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
          composerH: document.querySelector('#composer')?.getBoundingClientRect().height,
        })""")
        check("tab strip 43px + see-through default",
              abs(laws["stripH"] - 43) <= 1 and laws["stripBg"] in ("rgba(0, 0, 0, 0)", "transparent"),
              str(laws))
        check("compact composer default <150px",
              laws["composerH"] is not None and laws["composerH"] < 150, str(laws["composerH"]))

        page.evaluate("""() => {
          const orig = window.fetch;
          window.__inject = {createAccount: 0, autoPut: 0, autoList: 0};
          const json = (obj, status = 200) => new Response(JSON.stringify(obj),
            {status, headers: {'Content-Type': 'application/json'}});
          const now = new Date(); const iso = (d) => d.toISOString();
          const ev = {event_id: 'e1', title: 'Probe event', all_day: false,
            occurrence_start: iso(now), occurrence_end: iso(new Date(now.getTime() + 3600000)),
            location: 'Here'};
          window.fetch = async (...args) => {
            const url = String(args[0]);
            const method = (args[1] && args[1].method) || 'GET';
            const inj = window.__inject;
            if (url.includes('/calendar/events')) {
              if (inj.failEvents) return json({detail: 'Injected failure'}, 500);
              return json({events: [ev, {title: 7}, null], total: 1});
            }
            if (url.includes('/calendar/subscriptions'))
              return json({subscriptions: [{id: 's1'}]});
            if (url.includes('/email/accounts') && method === 'POST'
                && !url.includes('/test') && !url.includes('/sync')
                && !url.includes('/search')) {
              inj.createAccount += 1;
              return json({id: 'a1', email_address: 'x@example.com'});
            }
            if (url.includes('/email/accounts/a1/test')) {
              if (!inj.testOk) return json({detail: 'Injected test failure'}, 500);
              return json({folders: ['INBOX']});
            }
            if (url.includes('/email/accounts'))
              return json({accounts: [{id: 'a1', label: 'Main',
                email_address: 'x@example.com', smtp_configured: true}],
                app_password_guidance: 'Use an app password.'});
            if (url.includes('/email/folders'))
              return json({folders: [{folder: 'INBOX', count: 1, unread: 1}]});
            if (url.includes('/email/messages'))
              return json({total: 1, messages: [{id: 'm1', sender: 'a@b.c',
                subject: 'Hello', snippet: 'hi', seen: false,
                date_at: iso(now), triage: {category: 123, priority: 'high',
                source: 'rules', summary: 's'}}]});
            if (url.includes('/email/drafts'))
              return json({total: 1, drafts: [{id: 'd1', subject: 'Draft one',
                to: 'not-a-list', status: null, source: null}]});
            if (/\\/automations\\/[^/]+\\/runs/.test(url)) {
              if (inj.failRuns) return json({detail: 'Injected failure'}, 500);
              return json({runs: [{status: null, model_invoked: false,
                detail: 'ran', diff: 42, created_at: iso(now)}]});
            }
            if (/\\/automations\\/[^/]+$/.test(url) && method === 'PUT') { inj.autoPut += 1;
              return json({id: 'au1'}); }
            if (/\\/automations\\/[^/]+$/.test(url) && method === 'GET')
              return json({id: 'au1', name: 'Morning', trigger: 'daily',
                action: 'briefing', config: {}, enabled: true});
            if (url.includes('/automations') && method === 'GET') {
              inj.autoList += 1;
              if (inj.failAutos) return json({detail: 'Injected failure'}, 500);
              return json({automations: [{id: 'au1', name: 'Morning',
                trigger: 'daily', action: 'briefing', enabled: true,
                config: {}, total_runs: 1, model_runs: 0}]});
            }
            if (url.includes('/run-triggers')) return json({triggers: []});
            if (url.includes('/attempts')) {
              if (!inj.attemptsOk) return json({detail: 'Injected failure'}, 500);
              return json({attempts: []});
            }
            if (url.includes('/automation-integrations'))
              return json({integrations: [{id: 'i1', name: 'Hook',
                type: 'webhook_out', target: 'https://example.com',
                enabled: true, secret_set: false}]});
            return orig(...args);
          };
        }""")

        # --- Calendar: malformed rows, failed navigation, retry ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeCal'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/calendar/calendar.js');
          await m.renderCalendarPage(host);
        }""")
        page.wait_for_timeout(1000)
        cal = page.evaluate("""() => ({
          text: document.querySelector('#probeCal').textContent,
          title: document.querySelector('#probeCal [data-cal-title]').textContent,
        })""")
        check("calendar renders good event, dropped rows named, no undefined",
              "Probe event" in cal["text"] and "could not be shown" in cal["text"]
              and "undefined" not in cal["text"] and "Invalid Date" not in cal["text"],
              cal["text"][:160])
        page.evaluate("() => { window.__inject.failEvents = true; }")
        page.locator("#probeCal [data-cal='next']").click()
        page.wait_for_timeout(800)
        cal2 = page.evaluate("""() => ({
          title: document.querySelector('#probeCal [data-cal-title]').textContent,
          status: document.querySelector('#probeCal [data-cal-status]').textContent,
          retry: !!document.querySelector('#probeCal [data-cal-retry]'),
        })""")
        check("failed next-month keeps shown period labelled, not fake-empty",
              cal2["title"] == cal["title"]
              and "showing the period below" in cal2["status"] and cal2["retry"],
              str(cal2)[:200])
        page.evaluate("() => { window.__inject.failEvents = false; }")
        page.locator("#probeCal [data-cal-retry]").click()
        page.wait_for_timeout(800)
        cal3 = page.evaluate(
            "() => document.querySelector('#probeCal [data-cal-title]').textContent")
        check("calendar retry asks for the requested period again",
              cal3 != cal["title"], f"{cal['title']} -> {cal3}")

        # --- Customization: calendar opens on Agenda ---
        page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('calendarDefaultView', 'agenda');
          const host = document.createElement('div');
          host.id = 'probeCalAgenda';
          document.body.appendChild(host);
          const m = await import('/js/features/calendar/calendar.js');
          await m.renderCalendarPage(host);
        }""")
        page.wait_for_timeout(1000)
        agenda = page.evaluate("""() => ({
          selected: document.querySelector(
            '#probeCalAgenda [data-cal-view="agenda"]')?.getAttribute('aria-selected'),
          text: document.querySelector('#probeCalAgenda [data-cal-body]').textContent,
        })""")
        check("calendar opens on chosen default view",
              agenda["selected"] == "true" and "Probe event" in agenda["text"],
              str(agenda)[:160])
        page.evaluate("""async () => {
          const store = await import('/js/shared/settings_store.js');
          store.setSetting('calendarDefaultView', 'month');
        }""")

        # --- Email: malformed rows + connect partial success ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeEmail'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/email/email.js');
          await m.renderEmailPage(host);
        }""")
        page.wait_for_timeout(1000)
        mail = page.evaluate(
            "() => document.querySelector('#probeEmail').textContent")
        check("email renders malformed triage/draft rows without crashing",
              "Hello" in mail and "Draft one" in mail and "undefined" not in mail,
              mail[:160])
        page.locator("#probeEmail [data-email='connect']").click()
        page.wait_for_timeout(400)
        page.locator("#probeEmail [name='email_address']").fill("x@example.com")
        page.locator("#probeEmail [name='password']").fill("app-pass")
        page.locator("#probeEmail [name='imap_host']").fill("imap.example.com")
        page.locator("#probeEmail [data-email-connect-form] [type='submit']").click()
        page.wait_for_timeout(800)
        conn = page.evaluate("""() => ({
          status: document.querySelector(
            '#probeEmail [data-email-connect-status]')?.textContent || '',
          creates: window.__inject.createAccount,
        })""")
        check("connect test failure names saved account, no silent duplicate",
              "will not create a second account" in conn["status"]
              and conn["creates"] == 1, str(conn)[:220])
        page.evaluate("() => { window.__inject.testOk = true; }")
        page.locator("#probeEmail [data-email-connect-form] [type='submit']").click()
        page.wait_for_timeout(1000)
        creates = page.evaluate("() => window.__inject.createAccount")
        check("connect retry retests saved account (still one create)",
              creates == 1, str(creates))

        # --- Automations: stale list, history, attempts retry ---
        page.evaluate("""async () => {
          const host = document.createElement('div');
          host.id = 'probeAuto'; host.style.width = '100%';
          document.body.appendChild(host);
          const m = await import('/js/features/automations/ui.js');
          await m.renderAutomations(host);
        }""")
        page.wait_for_timeout(1000)
        auto = page.evaluate("""() => ({
          text: document.querySelector('#probeAuto').textContent,
          attemptsRetry: !!document.querySelector('#probeAuto [data-attempts-retry]'),
        })""")
        check("automations render; attempts failure has retry in place",
              "Morning" in auto["text"] and auto["attemptsRetry"],
              auto["text"][:160])
        page.evaluate("() => { window.__inject.attemptsOk = true; }")
        page.locator("#probeAuto [data-attempts-retry]").click()
        page.wait_for_timeout(800)
        att = page.evaluate(
            "() => document.querySelector('#probeAuto [data-attempts]').textContent")
        check("attempts retry recovers", "No result posts yet" in att, att[:120])
        page.locator("#probeAuto [data-act='history']").click()
        page.wait_for_timeout(800)
        hist = page.evaluate(
            "() => document.querySelector('#probeAuto #autoDeliveries').textContent")
        check("run history renders malformed status as unknown",
              "unknown" in hist, hist[:160])
        page.evaluate("() => { window.__inject.failRuns = true; }")
        page.locator("#probeAuto [data-act='history']").click()
        page.wait_for_timeout(800)
        hist2 = page.evaluate(
            "() => document.querySelector('#probeAuto #autoDeliveries').textContent")
        check("failed history refresh keeps shown runs labelled",
              "unknown" in hist2 and "may be out of date" in hist2, hist2[:200])
        page.evaluate("""() => {
          window.__inject.failRuns = false;
          window.__inject.failAutos = true;
        }""")
        page.evaluate(
            "() => document.querySelector('#probeAuto #autoList [data-act=\"toggle\"]').click()")
        page.wait_for_timeout(1000)
        stale = page.evaluate("""() => ({
          cards: document.querySelectorAll('#probeAuto #autoList .hub-card').length,
          banner: document.querySelector(
            '#probeAuto #autoList [data-auto-stale]')?.textContent || '',
        })""")
        check("failed automations refresh keeps shown cards labelled",
              stale["cards"] == 1 and "may be out of date" in stale["banner"],
              str(stale)[:200])

        # --- Mobile 360/390/430 touch: 44px targets, 16px floors ---
        mctx = browser.new_context(
            viewport={"width": 390, "height": 844}, has_touch=True,
            is_mobile=True, device_scale_factor=2, service_workers="block")
        mpage = mctx.new_page()
        mpage.on("pageerror", lambda exc: page_errors.append(str(exc)))
        mpage.route("**/*", lambda route: (
            route.continue_()
            if route.request.url.startswith((frontend_url + "/", backend_url + "/"))
            else route.abort()))
        mctx.add_init_script(
            "if (window === window.top) localStorage.setItem("
            f"'sangam-api-base', {json.dumps(backend_url + '/api')});")
        mpage.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)
        mpage.wait_for_timeout(1000)
        mpage.get_by_role("button", name="Begin").click()
        mpage.wait_for_timeout(600)
        mpage.locator("#authUsername").fill("p44uiprobe")
        mpage.locator("#authPassword").fill("Probe-Test-Password-123")
        mpage.locator("#authSubmit").click()
        expect(mpage.locator("#authOverlay")).to_have_class(
            re.compile("hidden"), timeout=30000)
        mpage.wait_for_timeout(1500)
        mpage.evaluate("""async () => {
          const orig = window.fetch;
          const json = (obj) => new Response(JSON.stringify(obj),
            {status: 200, headers: {'Content-Type': 'application/json'}});
          const now = new Date();
          window.fetch = async (...args) => {
            const url = String(args[0]);
            if (url.includes('/calendar/events')) return json({events: [{
              event_id: 'e1', title: 'Probe event', all_day: false,
              occurrence_start: now.toISOString(),
              occurrence_end: new Date(now.getTime() + 3600000).toISOString()}],
              total: 1});
            if (url.includes('/calendar/subscriptions'))
              return json({subscriptions: []});
            if (url.includes('/email/accounts'))
              return json({accounts: [{id: 'a1', label: 'Main',
                email_address: 'x@example.com', smtp_configured: true}]});
            if (url.includes('/email/folders'))
              return json({folders: [{folder: 'INBOX', count: 1, unread: 0}]});
            if (url.includes('/email/messages'))
              return json({total: 1, messages: [{id: 'm1', sender: 'a@b.c',
                subject: 'Hello', seen: true, date_at: now.toISOString()}]});
            if (url.includes('/email/drafts')) return json({total: 0, drafts: []});
            if (url.includes('/automations')) return json({automations: [{
              id: 'au1', name: 'Morning', trigger: 'daily', action: 'briefing',
              enabled: true, config: {}}]});
            if (url.includes('/run-triggers')) return json({triggers: []});
            if (url.includes('/automation-integrations'))
              return json({integrations: []});
            return orig(...args);
          };
          const cal = document.createElement('div'); cal.id = 'mCal';
          document.body.appendChild(cal);
          await (await import('/js/features/calendar/calendar.js'))
            .renderCalendarPage(cal);
          const mail = document.createElement('div'); mail.id = 'mMail';
          document.body.appendChild(mail);
          await (await import('/js/features/email/email.js'))
            .renderEmailPage(mail);
          const auto = document.createElement('div'); auto.id = 'mAuto';
          document.body.appendChild(auto);
          await (await import('/js/features/automations/ui.js'))
            .renderAutomations(auto);
        }""")
        mpage.wait_for_timeout(1200)
        for width in (360, 390, 430):
            mpage.set_viewport_size({"width": width, "height": 844})
            mpage.wait_for_timeout(400)
            mob = mpage.evaluate("""() => {
              const h = (sel) => { const el = document.querySelector(sel);
                return el ? Math.round(el.getBoundingClientRect().height) : null; };
              const w = (sel) => { const el = document.querySelector(sel);
                return el ? Math.round(el.getBoundingClientRect().width) : null; };
              const fs = (sel) => { const el = document.querySelector(sel);
                return el ? parseFloat(getComputedStyle(el).fontSize) : null; };
              return {
                dayH: h('#mCal .calendar-daynum'), dayW: w('#mCal .calendar-daynum'),
                chipH: h('#mCal .calendar-chip'),
                searchH: h('#mCal [data-cal-search]'),
                searchFs: fs('#mCal [data-cal-search]'),
                checkH: h('#mMail .email-check'), checkW: w('#mMail .email-check'),
                folderH: h('#mMail [data-email-folder]'),
                toggleH: h('#mAuto .auto-toggle'), toggleW: w('#mAuto .auto-toggle'),
                overflow: document.documentElement.scrollWidth - innerWidth,
                coarse: matchMedia('(pointer: coarse)').matches,
              };
            }""")
            print(f"MEASURE mobile {width}: {mob}")
            check(f"mobile {width} calendar/email/automation targets 44px + 16px floor",
                  mob["coarse"] and mob["dayH"] >= 44 and mob["dayW"] >= 44
                  and mob["chipH"] >= 44 and mob["searchH"] >= 44
                  and mob["searchFs"] >= 16 and mob["checkH"] >= 44
                  and mob["checkW"] >= 44 and mob["folderH"] >= 44
                  and mob["toggleH"] >= 44 and mob["toggleW"] >= 44
                  and mob["overflow"] <= 1, str(mob))
        mctx.close()
        browser.close()
    check("no page errors desktop+mobile", not page_errors, "; ".join(page_errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"PROBE {len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
