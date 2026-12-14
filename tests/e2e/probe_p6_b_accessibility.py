"""Standalone browser probe for Phase 6 P6-B (accessibility + UX micro-polish).

Real Chromium, fresh scratch DB, mock provider, seeded data. Proves:
auth error association + focus, sidebar hint / tab-close / graph-node
hit areas, keyboard trail (named stops, visible focus, no trap),
profile dialog arrows + Esc return, mode popover arrows, specific
loading live region, message-time focus reveal, automation control
names + undimmed disabled card, graph keyboard journey, contrast
across light/dark/high-contrast x amber/blue/teal accents, extreme
accent warning, settings reset opacity, toast alert role, reduced
motion, and 200% zoom / 320px reflow. 0 page errors.

Run: .venv-linux/bin/python -u tests/e2e/probe_p6_b_accessibility.py
Artifacts in test-results/p6-b-probe/ (internal only).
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
ARTIFACTS = ROOT / "test-results" / "p6-b-probe"

BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as local_provider
local_provider.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import asyncio
from backend import llm
_stream = llm.stream_response_events
async def controlled_stream(**kwargs):
    prompt = kwargs["messages"][-1]["content"]
    first_line = prompt.partition("\\n")[0].strip()
    if first_line == "Simulate provider rate limit":
        import httpx
        from backend.response_events import ResponseEventBuilder, normalize_error
        request = httpx.Request("POST", "https://provider.example.test/chat")
        response = httpx.Response(429, request=request, headers={{"Retry-After": "17"}},
                                  json={{"error": {{"code": "fixture", "message": "fixture"}}}})
        error = httpx.HTTPStatusError("fixture", request=request, response=response)
        builder = ResponseEventBuilder("mock", kwargs["model_id"], kwargs["message_id"])
        yield builder.message_start()
        yield builder.error(normalize_error(error, provider="mock"))
        return
    async for event in _stream(**kwargs):
        yield event
        if (event.type == "text_delta" and "Interrupt this smoke reply" in prompt
                and not kwargs.get("resume_prefix")):
            await asyncio.sleep(30)
llm.stream_response_events = controlled_stream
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


def _api(backend_url, path, data=None, *, token=None, csrf=None, method=None):
    req = urllib.request.Request(
        backend_url + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
            **({"X-CSRF-Token": csrf} if csrf else {}),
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
    with tempfile.TemporaryDirectory(prefix="sangam-p4g6-") as temporary:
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
            return _probe(frontend_url, backend_url, snapshot)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log_handle.close()
            frontend.shutdown()
            frontend.server_close()


SEED_JS = r"""
async () => {
  const base = localStorage.getItem('sangam-api-base');
  const tok = localStorage.getItem('sangam-access-token');
  const csrf = document.cookie.split('; ').find(r=>r.startsWith('sangam_csrf='))?.split('=')[1];
  const H = {'Content-Type':'application/json', Authorization:`Bearer ${tok}`, ...(csrf?{'X-CSRF-Token':csrf}:{})};
  const models = await (await fetch(base+'/models',{headers:H})).json();
  const model = (Array.isArray(models)?models:[])[0]?.id;
  const post = (p,b)=>fetch(base+p,{method:'POST',headers:H,body:JSON.stringify(b)});
  await post('/chats',{title:'Long thread about retrieval quality',model});
  await post('/agents',{name:'Quarterly planning follow-ups and the extraordinarily long research agent name 0123456789',
    description:'Does research '.repeat(8), system_prompt:'You research.', model});
  const fd=new FormData();
  fd.append('file', new Blob(['# Doc\n'+'content '.repeat(50)],{type:'text/markdown'}),
    'An_extraordinarily_long_filename_that_keeps_going_well_past_any_reasonable_column_width_to_test_truncation.md');
  await fetch(base+'/files',{method:'POST',headers:{Authorization:`Bearer ${tok}`,...(csrf?{'X-CSRF-Token':csrf}:{})},body:fd});
  return model;
}
"""

AUDIT_JS = r"""
() => {
  const vis = e => { const r=e.getBoundingClientRect(); const s=getComputedStyle(e);
    return r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none'
      && e.checkVisibility?.({checkOpacity:true, checkVisibilityCSS:true}) !== false; };
  const name = e => {
    if (e.getAttribute('aria-label')) return e.getAttribute('aria-label').trim();
    const lb = e.getAttribute('aria-labelledby');
    if (lb) return lb.split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ').trim();
    if (e.labels?.length) return [...e.labels].map(l=>l.innerText).join(' ').trim();
    return (e.innerText||e.value||e.getAttribute('alt')||e.title||e.placeholder||'').trim();
  };
  const inter = [...document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],[tabindex]')]
    .filter(e => vis(e) && !e.disabled && e.getAttribute('tabindex') !== '-1' && e.type !== 'hidden');
  const unnamed = inter.filter(e=>!name(e)).map(e=>e.tagName+'#'+e.id+'.'+e.className);
  const parse = c => { const m=c.match(/rgba?\(([^)]+)\)/); if(!m) return null;
    const p=m[1].split(',').map(Number); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
  const lum = ({r,g,b}) => { const f=v=>{v/=255; return v<=0.03928?v/12.92:((v+0.055)/1.055)**2.4;};
    return .2126*f(r)+.7152*f(g)+.0722*f(b); };
  const effBg = e => { let cur=e, layers=[];
    while(cur){ const bg=parse(getComputedStyle(cur).backgroundColor);
      if(bg && bg.a>0){ layers.push(bg); if(bg.a>=1) break; } cur=cur.parentElement; }
    let base={r:255,g:255,b:255};
    for(const l of layers.reverse()) base={r:l.r*l.a+base.r*(1-l.a), g:l.g*l.a+base.g*(1-l.a), b:l.b*l.a+base.b*(1-l.a)};
    return base; };
  const low=[];
  for(const e of document.querySelectorAll('body *')){
    if(!vis(e)) continue;
    if(![...e.childNodes].some(n=>n.nodeType===3 && n.textContent.trim())) continue;
    const s=getComputedStyle(e); const fg=parse(s.color); if(!fg) continue;
    const bg=effBg(e);
    const fgc={r:fg.r*fg.a+bg.r*(1-fg.a),g:fg.g*fg.a+bg.g*(1-fg.a),b:fg.b*fg.a+bg.b*(1-fg.a)};
    const L1=lum(fgc),L2=lum(bg); const ratio=(Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05);
    const size=parseFloat(s.fontSize), bold=parseInt(s.fontWeight)>=700;
    const need=(size>=24||(size>=18.66&&bold))?3:4.5;
    if(ratio<need) low.push(e.tagName+'.'+e.className+' '+ratio.toFixed(2)+' "'+e.innerText.trim().slice(0,30)+'"');
  }
  return {unnamed, low:low.slice(0,10),
          overflow: document.documentElement.scrollWidth - innerWidth};
}
"""

def _probe(frontend_url, backend_url, snapshot) -> int:
    page_errors: list[str] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        context = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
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
             {"username": "p6bprobe", "password": "Probe-Test-Password-123"})
        page.goto(frontend_url, wait_until="domcontentloaded", timeout=60000)

        # Auth error: associated with fields, focus lands on first field.
        page.locator("#authUsername").fill("p6bprobe")
        page.locator("#authPassword").fill("wrong-password")
        page.locator("#authSubmit").click()
        page.wait_for_timeout(1500)
        auth = page.evaluate("""() => { const u=document.querySelector('#authUsername'),
            p=document.querySelector('#authPassword');
          return {text:document.querySelector('#authError').textContent,
            uInvalid:u.getAttribute('aria-invalid'), pInvalid:p.getAttribute('aria-invalid'),
            uDesc:u.getAttribute('aria-describedby'), active:document.activeElement.id}; }""")
        check("auth error tied to fields + focus on username",
              auth["uInvalid"] == "true" and auth["pInvalid"] == "true"
              and auth["uDesc"] == "authError" and auth["active"] == "authUsername", str(auth))
        page.locator("#authPassword").fill("Probe-Test-Password-123")
        cleared = page.evaluate(
            "() => document.querySelector('#authPassword').getAttribute('aria-invalid')")
        check("typing clears the invalid mark", cleared is None, str(cleared))
        page.locator("#authSubmit").click()
        expect(page.locator("#authOverlay")).to_have_class(re.compile("hidden"), timeout=30000)
        page.wait_for_timeout(1500)

        # Fresh-account hint link hit height (was 15px).
        hint = page.evaluate("""() => { const l=document.querySelector('.sidebar-empty-hint-link');
          const p=document.querySelector('.sidebar-empty-hint');
          if(!l) return null; const r=l.getBoundingClientRect();
          return {h:r.height, paraH:p.getBoundingClientRect().height}; }""")
        check("sidebar hint link hit height >= 24px, line not inflated",
              bool(hint) and hint["h"] >= 24 and hint["paraH"] < 42, str(hint))

        # Keyboard trail: named stops, visible focus, no trap.
        page.reload()
        page.wait_for_timeout(2000)
        stops = []
        for _ in range(28):
            page.keyboard.press("Tab")
            page.wait_for_timeout(50)
            stops.append(page.evaluate("""() => { const e=document.activeElement;
              if(!e || e===document.body) return {name:'(body)', indicator:true};
              const s=getComputedStyle(e);
              const indicator = (s.outlineStyle!=='none' && parseFloat(s.outlineWidth)>0)
                || s.boxShadow!=='none'
                || e.closest('.composer,.sidebar-search') !== null;
              return {name:(e.getAttribute('aria-label')||e.innerText||e.placeholder||'').trim().slice(0,30),
                      indicator}; }"""))
        check("keyboard trail: every stop named",
              all(s["name"] for s in stops), str([s for s in stops if not s["name"]]))
        check("keyboard trail: focus indicator on every stop",
              all(s["indicator"] for s in stops),
              str([s for s in stops if not s["indicator"]]))
        check("keyboard trail: reaches skip link and composer (no trap)",
              any("Skip" in s["name"] for s in stops)
              and any("Message" in s["name"] for s in stops), str([s["name"] for s in stops]))

        # Profile popup: labelled dialog, arrows, Esc focus return.
        page.locator("#profileSection").focus()
        page.keyboard.press("Enter")
        page.wait_for_timeout(600)
        prof = page.evaluate("""() => { const p=document.querySelector('#profilePopup');
          return {role:p.getAttribute('role'), label:p.getAttribute('aria-label'),
                  active:document.activeElement.id}; }""")
        check("profile popup is a labelled dialog, focus inside",
              prof["role"] == "dialog" and prof["label"] == "Account"
              and prof["active"] == "accountSettingsBtn", str(prof))
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(250)
        check("profile ArrowDown moves to next action",
              page.evaluate("() => document.activeElement.id") == "preferencesBtn")
        page.keyboard.press("Escape")
        page.wait_for_timeout(350)
        check("profile Esc returns focus to profile button",
              page.evaluate("() => document.activeElement.id") == "profileSection")

        # Mode popover arrows + Esc return.
        page.locator("#modeBtn").focus()
        page.keyboard.press("Enter")
        page.wait_for_timeout(600)
        first = page.evaluate("() => document.activeElement.dataset.mode")
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(250)
        second = page.evaluate("() => document.activeElement.dataset.mode")
        check("mode popover ArrowDown moves between options",
              bool(first) and bool(second) and first != second, f"{first}->{second}")
        page.keyboard.press("Escape")
        page.wait_for_timeout(350)
        check("mode Esc returns focus to Mode button",
              page.evaluate("() => document.activeElement.id") == "modeBtn")

        # Loading live region: delay the agents list on first visit.
        def delay_agents(route):
            if "/api/agents" in route.request.url and route.request.method == "GET":
                page.wait_for_timeout(2200)
            route.continue_()
        page.route("**/api/agents*", delay_agents)
        page.evaluate("async () => (await import('/js/features/tabs/tabs.js')).showToolSection('work','agents')")
        page.wait_for_timeout(800)
        loading = page.evaluate("""() => { const e=document.querySelector('#hubMine [role="status"]');
          return e ? e.textContent.trim() : null; }""")
        check("agents loading state is a specific live region",
              loading == "Loading agents…", str(loading))
        page.wait_for_timeout(2600)
        page.unroute("**/api/agents*", delay_agents)

        # Seed data + automation, then chat round-trip.
        page.evaluate(SEED_JS)
        page.evaluate("""async () => {
          const base=localStorage.getItem('sangam-api-base'); const tok=localStorage.getItem('sangam-access-token');
          const csrf=document.cookie.split('; ').find(r=>r.startsWith('sangam_csrf='))?.split('=')[1];
          const H={'Content-Type':'application/json',Authorization:`Bearer ${tok}`,...(csrf?{'X-CSRF-Token':csrf}:{})};
          for(let i=0;i<8;i++) await fetch(base+'/memories',{method:'POST',headers:H,
            body:JSON.stringify({content:'Probe memory '+i+' about retrieval and graphs',category:'fact'})});
          await fetch(base+'/automations',{method:'POST',headers:H,
            body:JSON.stringify({name:'Morning brief probe',trigger:'daily',action:'chat',config:{},enabled:false})});
        }""")
        page.reload()
        page.wait_for_timeout(2000)
        page.locator("#chatHistory [data-chat-id]").first.click()
        page.wait_for_timeout(800)
        page.locator("#messageInput").fill("Hello from the P6-B probe")
        page.locator("#sendBtn").click()
        expect(page.locator('#messages [data-test-id="assistant-response"]').first).to_contain_text("Smoke", timeout=30000)
        check("chat sends and replies", True)
        page.wait_for_timeout(600)
        time_op = page.evaluate("""async () => { const t=document.querySelector('.msg-time');
          const before=t?getComputedStyle(t).opacity:null;
          t?.closest('.msg')?.querySelector('.msg-action-btn')?.focus();
          await new Promise(r=>setTimeout(r,300));
          return {before, after:t?getComputedStyle(t).opacity:null}; }""")
        check("message time reveals on keyboard focus at full opacity",
              time_op["before"] == "0" and time_op["after"] == "1", str(time_op))

        def show(dest, sec=None):
            if sec:
                page.evaluate("async ([d,s]) => (await import('/js/features/tabs/tabs.js')).showToolSection(d,s)", [dest, sec])
            else:
                page.evaluate(f"async () => (await import('/js/features/tabs/tabs.js')).showTool('{dest}')")
            page.wait_for_timeout(1000)

        # Tab close desktop hit area (was 20px, now 24px).
        show("work", "agents")
        tab = page.evaluate("""() => { const c=document.querySelector('.tab .tab-close'); if(!c) return null;
          const r=c.getBoundingClientRect(), cx=r.left+r.width/2, cy=r.top+r.height/2;
          const el=document.elementFromPoint(cx+11, cy);
          return {hit: el===c || c.contains(el), w:r.width}; }""")
        check("tab close 24px hit area on desktop", bool(tab) and tab["hit"], str(tab))

        # Automation card control names include the item.
        page.evaluate("""async () => {
          const host=document.createElement('div'); host.id='p6b-auto-host';
          document.body.appendChild(host);
          const m=await import('/js/features/automations/ui.js');
          await m.renderAutomations(host);
        }""")
        page.wait_for_timeout(1500)
        auto = page.evaluate("""() => { const h=document.querySelector('#p6b-auto-host');
          const card=h.querySelector('.hub-card');
          return {toggle:card?.querySelector('[data-act="toggle"]')?.getAttribute('aria-label'),
                  del:card?.querySelector('[data-act="del"]')?.getAttribute('aria-label'),
                  opacity:card?getComputedStyle(card).opacity:null,
                  border:card?getComputedStyle(card).borderTopStyle:null}; }""")
        check("automation controls named with the item",
              auto["toggle"] == "Enable automation Morning brief probe"
              and auto["del"] == "Delete automation Morning brief probe", str(auto))
        check("disabled automation card not dimmed (dashed border cue)",
              auto["opacity"] == "1" and auto["border"] == "dashed", str(auto))
        page.evaluate("() => document.querySelector('#p6b-auto-host')?.remove()")

        # Knowledge graph: hit area, checkbox size, keyboard journey.
        show("knowledge")
        page.wait_for_timeout(1800)
        # Graph is a section tab inside Knowledge; activate it if needed.
        page.evaluate("""() => { const t=[...document.querySelectorAll('[role="tab"]')]
          .find(e=>e.innerText.trim()==='Graph'); t?.click(); }""")
        page.wait_for_timeout(1500)
        graph = page.evaluate("""() => { const ns=[...document.querySelectorAll('.kn-node')]
            .filter(n=>n.getBoundingClientRect().width>0);
          if(!ns.length) return {count:0};
          const n=ns[0], r=n.getBoundingClientRect(), cx=r.left+r.width/2, cy=r.top+r.height/2;
          const el=document.elementFromPoint(cx+12, cy);
          const cb=document.querySelector('#knIncludeCode');
          return {count:ns.length, nodeW:r.width,
                  hitClass:el?.getAttribute('class')||'',
                  cbW:cb?cb.getBoundingClientRect().width:null}; }""")
        check("graph nodes present with 26px hit area",
              graph.get("count", 0) > 0 and "kn-node" in graph.get("hitClass", ""), str(graph))
        check("checkbox target is 16px", graph.get("cbW") == 16, str(graph))
        page.evaluate("() => document.querySelector('.kn-node[tabindex=\"0\"]')?.focus()")
        page.wait_for_timeout(300)
        before = page.evaluate("() => document.activeElement.getAttribute('aria-label')")
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(300)
        after = page.evaluate("() => document.activeElement.getAttribute('aria-label')")
        check("graph ArrowDown moves node focus", bool(before) and before != after,
              f"{before} -> {after}")
        page.keyboard.press("Enter")
        page.wait_for_timeout(800)
        detail = page.evaluate("""() => { const d=document.querySelector('.kn-detail');
          return d && !d.classList.contains('hidden') ? d.innerText.trim().slice(0,60) : null; }""")
        check("graph Enter selects node, detail opens", bool(detail), str(detail))

        # Contrast: themes x accent presets + high contrast, on Home.
        for theme in ("light", "dark"):
            for accent in ("amber", "blue", "teal"):
                page.evaluate(f"""() => {{ const r=document.documentElement;
                  r.setAttribute('data-theme','{theme}'); r.dataset.accent='{accent}';
                  r.removeAttribute('data-high-contrast'); }}""")
                show("home")
                page.wait_for_timeout(350)
                a = page.evaluate(AUDIT_JS)
                check(f"contrast {theme}/{accent}: no low-contrast text, no unnamed controls",
                      not a["low"] and not a["unnamed"], str(a))
        page.evaluate("""() => { const r=document.documentElement;
          r.setAttribute('data-theme','dark'); r.setAttribute('data-high-contrast',''); }""")
        show("home")
        page.wait_for_timeout(350)
        hc = page.evaluate("""() => ({bodyBg:getComputedStyle(document.body).backgroundColor,
          audit:null})""")
        a = page.evaluate(AUDIT_JS)
        check("high contrast: black page ground, no low-contrast text",
              hc["bodyBg"] == "rgb(0, 0, 0)" and not a["low"], f"{hc} {a['low']}")
        page.evaluate("() => document.documentElement.removeAttribute('data-high-contrast')")

        # Extreme accent: Theme Studio warns about accent-as-text.
        show("settings", "theme-tokens")
        page.wait_for_timeout(1500)
        page.evaluate("""async () => {
          const m=await import('/js/shared/settings_store.js');
          m.setSetting('theme','light'); }""")
        page.wait_for_timeout(600)
        accent_input = page.locator("[data-accent-input]")
        if accent_input.count():
            accent_input.first.fill("#FFFF00")
            accent_input.first.dispatch_event("change")
            page.wait_for_timeout(1000)
            warn = page.evaluate("""() => { const e=document.querySelector('[data-contrast-warnings]');
              const cs=getComputedStyle(document.documentElement);
              return {text:e && !e.hidden ? e.textContent : null,
                      accent:cs.getPropertyValue('--accent'), bg:cs.getPropertyValue('--bg-base'),
                      inputs:document.querySelectorAll('[data-accent-input]').length,
                      err:document.querySelector('[data-tokens-error]')?.textContent}; }""")
            warn_text = warn["text"] if isinstance(warn, dict) else warn
            check("extreme accent warns about accent-as-text contrast",
                  bool(warn_text) and "accent colour as text" in warn_text, str(warn))
            accent_input.first.fill("")
            accent_input.first.dispatch_event("change")
            page.wait_for_timeout(600)
        else:
            check("extreme accent warns about accent-as-text contrast", False, "no accent input")

        # Settings reset button full opacity on focus.
        show("settings")
        page.wait_for_timeout(1200)
        reset = page.evaluate("""() => { const b=document.querySelector('.sp-reset-btn');
          if(!b) return null; b.focus(); return getComputedStyle(b).opacity; }""")
        check("settings reset button full opacity on focus", reset == "1", str(reset))

        # Toast live regions.
        page.evaluate("""async () => { const m=await import('/js/shared/toast.js');
          m.showToast({type:'error',title:'Probe error',message:'Something failed.'}); }""")
        page.wait_for_timeout(500)
        toast = page.evaluate(
            "() => document.querySelector('#toastContainer .toast.error')?.getAttribute('role')")
        check("error toast announces assertively", toast == "alert", str(toast))

        # Reduced motion.
        page.emulate_media(reduced_motion="reduce")
        page.wait_for_timeout(300)
        motion = page.evaluate("""() => { const e=document.querySelector('.tab')||document.body;
          return getComputedStyle(e).transitionDuration; }""")
        check("reduced motion collapses transitions", motion in ("1e-06s", "0s"), motion)
        page.emulate_media(reduced_motion="no-preference")

        # 200% zoom reflow (640 CSS px) + 320px.
        page.set_viewport_size({"width": 640, "height": 450})
        for dest, sec in [("home", None), ("knowledge", None), ("settings", None)]:
            show(dest, sec)
            page.wait_for_timeout(500)
            a = page.evaluate(AUDIT_JS)
            check(f"200% zoom reflow {dest}: no horizontal overflow",
                  a["overflow"] <= 0, str(a["overflow"]))
        page.set_viewport_size({"width": 320, "height": 450})
        show("home")
        page.wait_for_timeout(500)
        a = page.evaluate(AUDIT_JS)
        check("320px reflow: no horizontal overflow", a["overflow"] <= 0, str(a["overflow"]))

        check("0 page errors", not page_errors, "; ".join(page_errors[:3]))
        browser.close()
    failed = [name for name, ok, _ in CHECKS if not ok]
    print(f"{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    raise SystemExit(main())
