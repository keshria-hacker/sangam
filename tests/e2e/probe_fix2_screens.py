"""Standalone black-box probe for FIX2-SCREENS (desktop + mobile).
Every destination + 30 feature sections fresh: overflow, page
errors, 44px coarse floor, sliver fields, CLS on the worst
screens, autofocus, typed-word survival, double-submit, error
honesty, slow state.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix2_screens.py
"""

from __future__ import annotations

import functools
import json
import os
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
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]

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

FEATURES = [
    "home",
    "work",
    "create",
    "knowledge",
    "library",
    "settings",
    "work.agents",
    "work.code",
    "work.workflows",
    "work.activity",
    "work.artifacts",
    "work.security",
    "work.engineering",
    "work.calendar",
    "work.email",
    "work.automations",
    "work.night",
    "work.devqa",
    "create.documents",
    "create.diagrams",
    "create.image",
    "create.voice",
    "create.design",
    "create.poster",
    "create.media",
    "create.studio",
    "create.data",
    "knowledge.files",
    "knowledge.research",
    "knowledge.projects",
    "settings.models",
    "library.skills",
    "library.mcp",
    "library.extensions",
    "library.templates",
    "library.reference",
]


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def copyfile(self, s, o):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(s, o)


def api(base, path, data=None, token=None, method=None):
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={
            "Content-Type": "application/json",
            **({"Authorization": f"Bearer {token}"} if token else {}),
        },
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


METRICS = r"""() => {
  const vis = el => { const r=el.getBoundingClientRect(), s=getComputedStyle(el);
    return r.width>0 && r.height>0 && s.display!=='none' && s.visibility!=='hidden' && !el.closest('[hidden]'); };
  const bodies=[...document.querySelectorAll('[id^="tabbody-"], #chatView')].filter(vis);
  const body=bodies[bodies.length-1]||document.body;
  const name=el=>(el.getAttribute('aria-label')||el.getAttribute('title')||el.innerText||el.value||'').trim().replace(/\s+/g,' ').slice(0,60);
  const ctrls=[...body.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')].filter(vis);
  const small=ctrls.filter(el=>{const r=el.getBoundingClientRect();
      return (r.height<44||r.width<24) && el.type!=='checkbox' && el.type!=='radio' && el.type!=='range' && el.type!=='color' && el.type!=='file';})
    .map(el=>({n:name(el)||el.tagName+'.'+(el.className||'').toString().slice(0,40),h:Math.round(el.getBoundingClientRect().height),w:Math.round(el.getBoundingClientRect().width)}));
  const unnamed=ctrls.filter(el=>!name(el)&&!el.placeholder).map(el=>el.tagName+'.'+(el.className||'').toString().slice(0,50));
  const inputs=[...body.querySelectorAll('input,select,textarea')].filter(vis);
  const unlabeled=inputs.filter(el=>!el.getAttribute('aria-label')&&!el.getAttribute('aria-labelledby')&&!el.placeholder&&!(el.id&&body.querySelector(`label[for="${CSS.escape(el.id)}"]`))&&!el.closest('label'))
    .map(el=>el.tagName+'#'+el.id+'.'+(el.className||'').toString().slice(0,40));
  const smallFont=inputs.filter(el=>parseFloat(getComputedStyle(el).fontSize)<16)
    .map(el=>({n:name(el)||el.placeholder||el.id,f:getComputedStyle(el).fontSize}));
  const overflowEls=[...body.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;const r=el.getBoundingClientRect();
      return r.right>innerWidth+2||r.left<-2;}).slice(0,12)
    .map(el=>({n:(el.className||el.tagName).toString().slice(0,50),r:Math.round(el.getBoundingClientRect().right),l:Math.round(el.getBoundingClientRect().left)}));
  const text=(body.innerText||'').replace(/\s+/g,' ').trim();
  const ids={}; [...body.querySelectorAll('[id]')].forEach(el=>{if(vis(el))ids[el.id]=(ids[el.id]||0)+1;});
  const dupIds=Object.entries(ids).filter(([,c])=>c>1).map(([i,c])=>i+'x'+c);
  const disabledNoReason=[...body.querySelectorAll('button[disabled]')].filter(vis).length;
  return {
    textLen:text.length, textHead:text.slice(0,300),
    headings:[...body.querySelectorAll('h1,h2,h3')].filter(vis).map(h=>h.innerText.trim().slice(0,60)).slice(0,6),
    docOverflow:document.documentElement.scrollWidth-innerWidth,
    overflowEls, small:small.slice(0,20), smallCount:small.length,
    unnamed:unnamed.slice(0,12), unlabeled:unlabeled.slice(0,12), smallFont:smallFont.slice(0,8),
    dupIds:dupIds.slice(0,10), disabled:disabledNoReason,
    loading:/loading|please wait/i.test(text), spinner:!!body.querySelector('.spinner,.loading-spinner,[aria-busy="true"]'),
    rawHits:(text.match(/\[object|undefined|NaN|TypeError|Failed to fetch|Internal Server Error|Traceback|\b500\b|\bnull\b/g)||[]).slice(0,8),
    emptyWords:(text.match(/no [a-z ]{0,30}yet|nothing (here|yet)|empty/gi)||[]).slice(0,6),
    errorWords:(text.match(/could ?n.t|could not|failed|error|try again|unavailable|offline/gi)||[]).slice(0,8),
    focus:(document.activeElement?.id||document.activeElement?.tagName||''),
    scrollH:body.scrollHeight, clientH:body.clientHeight,
    cls:window.__cls||0,
  };
}"""


def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix2-") as tmp:
        snap = Path(tmp)
        paths = (
            subprocess.check_output(["git", "ls-files", "-z", "mainfiles"], cwd=ROOT)
            .decode()
            .split("\0")
        )
        new = (
            subprocess.check_output(
                [
                    "git",
                    "ls-files",
                    "--others",
                    "--exclude-standard",
                    "-z",
                    "mainfiles/frontend/js",
                    "mainfiles/backend",
                ],
                cwd=ROOT,
            )
            .decode()
            .split("\0")
        )
        paths.extend(p for p in new if p.endswith((".py", ".js")))
        for rel in filter(None, dict.fromkeys(paths)):
            src = ROOT / rel
            if src.is_file():
                d = snap / rel
                d.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, d)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(Quiet, directory=str(snap / "mainfiles/frontend"))
        )
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        furl = f"http://127.0.0.1:{frontend.server_port}"
        falias = f"http://localhost:{frontend.server_port}"
        burl = f"http://127.0.0.1:{port}"
        bcwd = snap / "backend-cwd"
        bcwd.mkdir()
        env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "HOME", "TEMP", "TMP"}}
        env.update(
            TEST_MODE="1",
            SANGAM_MOCK_PROVIDER="1",
            PYTHONUNBUFFERED="1",
            PYTHONPATH=str(snap / "mainfiles"),
            MASTER_KEY=Fernet.generate_key().decode(),
            DATABASE_URL=f"sqlite+aiosqlite:///{snap}/test.db",
            ALLOWED_ORIGINS=json.dumps([furl, falias]),
            FEATURE_MCP="false",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
        )
        # Handle lives until the finally below closes it.
        log = Path("/tmp/fix2-backend.log").open("w")  # noqa: SIM115
        proc = subprocess.Popen(
            [sys.executable, "-u", "-c", BOOT.format(port=port)],
            cwd=bcwd,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise RuntimeError(f"backend exited {proc.returncode}")
                try:
                    with opener.open(burl + "/api/health", timeout=1) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.5)
            else:
                raise RuntimeError("startup timeout")
            return run(furl, burl)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=10)
            log.close()
            frontend.shutdown()


CHECKS = []


def check(name, ok, detail=""):
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


SCREENS = FEATURES


def _login(page, furl):
    page.goto(furl, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Begin").click()
    page.wait_for_timeout(500)
    page.locator("#authUsername").fill("fix2probe")
    page.locator("#authPassword").fill("Probe-Test-Password-123")
    page.locator("#authSubmit").click()
    page.wait_for_timeout(2500)


def _show(page, feat, wait=1700):
    page.evaluate(
        f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); window.__cls=0; m.showTool({json.dumps(feat)}); }}"
    )
    page.wait_for_timeout(wait)


METRICS2 = r"""() => {
  const vis = el => el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})
    && el.getBoundingClientRect().width>0 && el.getBoundingClientRect().height>0;
  const bodies=[...document.querySelectorAll('.tool-tab-body')].filter(vis);
  const body=bodies[bodies.length-1]||document.body;
  const ctrls=[...body.querySelectorAll('button,input,select')].filter(vis)
    .filter(el=>!['checkbox','radio','range'].includes(el.type));
  const small=ctrls.filter(el=>el.getBoundingClientRect().height<44)
    .map(el=>(el.getAttribute('aria-label')||el.innerText||el.placeholder||el.tagName).trim().slice(0,40)
      +' h'+Math.round(el.getBoundingClientRect().height));
  const sliver=[...body.querySelectorAll('input,select')].filter(vis)
    .filter(el=>!['checkbox','radio'].includes(el.type)&&el.getBoundingClientRect().width<(el.type==='color'?44:70))
    .map(el=>(el.getAttribute('aria-label')||el.placeholder||el.tagName).slice(0,40)
      +' w'+Math.round(el.getBoundingClientRect().width));
  return {len:(body.innerText||'').length, overflow:document.documentElement.scrollWidth-innerWidth,
    small:small.slice(0,8), smallCount:small.length, sliver:sliver.slice(0,8),
    cls:Math.round((window.__cls||0)*1000)/1000,
    focus:document.activeElement?.id||document.activeElement?.tagName||''};
}"""


def run(furl, burl):
    api(
        burl, "/api/auth/register", {"username": "fix2probe", "password": "Probe-Test-Password-123"}
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for vpname, vp, mobile in [
            ("desktop", {"width": 1280, "height": 900}, False),
            ("mobile", {"width": 390, "height": 844}, True),
        ]:
            ctx = browser.new_context(
                viewport=vp, has_touch=mobile, is_mobile=mobile, service_workers="block"
            )
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e, _errs=errs: _errs.append(str(e)[:160]))
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith((furl + "/", burl + "/"))
                    else route.abort()
                ),
            )
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});"
                "window.__cls=0;try{new PerformanceObserver(l=>{for(const e of l.getEntries())"
                "if(!e.hadRecentInput)window.__cls+=e.value;}).observe({type:'layout-shift',buffered:true});}catch(e){}"
            )
            _login(page, furl)
            bad = []
            first_focus = {}
            for feat in SCREENS:
                _show(page, feat)
                m = page.evaluate(METRICS2)
                first_focus[feat] = page.evaluate("() => document.activeElement?.tagName")
                if m["overflow"] > 1 or m["len"] < 50:
                    bad.append((feat, m))
                if mobile and (m["smallCount"] or m["sliver"]):
                    bad.append((feat, {"small": m["small"], "sliver": m["sliver"]}))
                if feat in ("home", "library.skills", "work.night", "work.calendar"):
                    print(f"  cls {vpname} {feat} {m['cls']}")
                    limit = {
                        "home": 0.5,
                        "library.skills": 0.35,
                        "work.night": 0.2,
                        "work.calendar": 0.2,
                    }[feat]
                    check(f"CLS {vpname} {feat} < {limit}", m["cls"] < limit, str(m["cls"]))
            check(
                f"{vpname}: all {len(SCREENS)} screens open, no overflow"
                + (", 44px floor, no sliver fields" if mobile else ""),
                not bad,
                json.dumps(bad)[:600],
            )
            real = [e for e in errs if "sandboxed" not in e]
            check(
                f"{vpname}: no page errors (sandboxed-preview console excluded)",
                not real,
                "; ".join(real[:3]),
            )
            # Auto-focus: desktop lands in the prompt, phone must not.
            for feat in ("create.image", "work.code", "create.design"):
                focus = first_focus.get(feat)
                check(
                    f"{vpname} {feat} autofocus {'on' if not mobile else 'off (no keyboard pop)'}",
                    (focus == "TEXTAREA") != mobile,
                    str(focus),
                )
            ctx.close()

        # Typed words survive tab switches; double-submit fires once.
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        page = ctx.new_page()
        posts = {"projects": 0}

        def count_posts(req):
            if req.method == "POST" and req.url.rstrip("/").endswith("/api/projects"):
                posts["projects"] += 1

        page.on("request", count_posts)
        page.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith((furl + "/", burl + "/"))
                else route.abort()
            ),
        )
        ctx.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        _login(page, furl)
        _show(page, "knowledge.projects", 2500)
        page.evaluate("""() => { const i=document.querySelector('[data-project-editor] input[maxlength="80"]');
          i.value='Fix2 typed project'; i.dispatchEvent(new Event('input',{bubbles:true})); }""")
        _show(page, "work.workflows", 1500)
        _show(page, "knowledge.projects", 800)
        kept = page.evaluate(
            """() => document.querySelector('[data-project-editor] input[maxlength="80"]').value"""
        )
        check("typed project name survives tab switch", kept == "Fix2 typed project", kept)
        page.evaluate("""() => { const b=document.querySelector('[data-project-editor] button');
          b.click(); b.click(); }""")
        page.wait_for_timeout(2500)
        check("project save double-click posts once", posts["projects"] == 1, str(posts))
        ctx.close()

        # Error honesty: Library + Projects name the screen, plainly.
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        page = ctx.new_page()

        def err_route(route):
            u = route.request.url
            if "/api/extensions" in u or "/api/projects" in u:
                route.fulfill(
                    status=500,
                    content_type="application/json",
                    body=json.dumps({"detail": "simulated raw detail"}),
                )
            elif u.startswith((furl + "/", burl + "/")):
                route.continue_()
            else:
                route.abort()

        page.route("**/*", err_route)
        ctx.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        _login(page, furl)
        _show(page, "library.skills", 2500)
        text = page.evaluate("() => document.body.innerText")
        check(
            "Library Skills error names Skills, no raw detail",
            "Could not load Skills just now" in text and "simulated raw detail" not in text,
        )
        _show(page, "knowledge.projects", 2500)
        text = page.evaluate("() => document.body.innerText")
        check(
            "Projects error is plain-first, no raw detail",
            "Could not load projects just now" in text and "simulated raw detail" not in text,
        )
        ctx.close()

        # Slow state: Library says Loading and is aria-busy, not fake-empty.
        ctx = browser.new_context(viewport={"width": 1280, "height": 900}, service_workers="block")
        page = ctx.new_page()

        def slow_route(route):
            if "/api/extensions" in route.request.url:
                time.sleep(3)
            if route.request.url.startswith((furl + "/", burl + "/")):
                route.continue_()
            else:
                route.abort()

        page.route("**/*", slow_route)
        ctx.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        _login(page, furl)
        page.evaluate(
            "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('library.skills'); }"
        )
        page.wait_for_timeout(1200)
        slow = page.evaluate("""() => ({text:document.body.innerText.includes('Loading'),
          busy:document.querySelector('#libraryBody')?.getAttribute('aria-busy')})""")
        check(
            "slow Library shows Loading + aria-busy",
            slow["text"] and slow["busy"] == "true",
            str(slow),
        )
        ctx.close()
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
