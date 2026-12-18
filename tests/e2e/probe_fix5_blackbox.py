"""FIX5 BLACKBOX probe: real server + Chromium, fresh & filled DB.

Desktop 1280 + mobile 360/390/430, every destination, journeys
(chat mock, notes/docs/sheets via Documents, automation, settings,
pairing page states), page errors, overflow, request count/latency.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix5_blackbox.py
Writes /tmp/fix5-blackbox.json. No new features; fix-only audit.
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
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BOOT = """
import faulthandler; faulthandler.enable()
from unittest.mock import AsyncMock
import backend.providers.ollama as lp
lp.OllamaProvider.list_models = AsyncMock(return_value=[])
from backend import providers
providers.fetch_ollama_models = AsyncMock(return_value=[])
from backend.providers import model_discovery
model_discovery._ollama_reachable = AsyncMock(return_value=False)
import uvicorn; uvicorn.run('backend.main:app', host='127.0.0.1', port={port})
"""
DESTS = [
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
RESULTS = {"sweeps": [], "journeys": [], "pairing": [], "seed": []}


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def copyfile(self, s, o):
        with suppress(BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            super().copyfile(s, o)


def api(base, path, data=None, token=None, method=None, csrf=None):  # noqa: PLR0917 — probe helper, call sites read plainly
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    if csrf:
        h["X-CSRF-Token"] = csrf
    req = urllib.request.Request(
        base + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=h,
        method=method or ("POST" if data is not None else "GET"),
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=30) as r:
            body = r.read()
            return r.status, json.loads(body or b"{}"), dict(r.headers)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}"), {}
        except Exception:
            return e.code, {}, {}


METRICS = r"""() => {
  const vis = el => { try{return el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})}catch(e){return false} };
  const bodies=[...document.querySelectorAll('.tool-tab-body,#chatView')].filter(el=>vis(el)&&el.getBoundingClientRect().width>0);
  const body=bodies[bodies.length-1]||document.body;
  const text=(body.innerText||'').replace(/\s+/g,' ').trim();
  const overflowEls=[...document.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;const r=el.getBoundingClientRect();
      return r.width>0&&(r.right>innerWidth+2||r.left<-2)&&!el.closest('[class*="tab-strip"],[class*="tabstrip"],[role="tablist"]');}).slice(0,8)
    .map(el=>({n:(el.className||el.tagName).toString().slice(0,55),r:Math.round(el.getBoundingClientRect().right),l:Math.round(el.getBoundingClientRect().left),t:(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,40)}));
  const ctrls=[...body.querySelectorAll('button,a[href],input,select,textarea')].filter(el=>vis(el)&&el.getBoundingClientRect().width>0);
  const small=ctrls.filter(el=>{const r=el.getBoundingClientRect();
      return !['checkbox','radio','range','hidden','file'].includes(el.type)&&(r.height<40||r.width<24);}).length;
  return {len:text.length, head:text.slice(0,160),
    overflow:document.documentElement.scrollWidth-innerWidth, overflowEls, small,
    raw:(text.match(/\[object|undefined|NaN|TypeError|Failed to fetch|Internal Server Error|Traceback/g)||[]).slice(0,5),
    busy:!!body.querySelector('[aria-busy="true"]'),
    heading:(body.querySelector('h1,h2')?.innerText||'').trim().slice(0,50)};
}"""


def sweep(page, label, width, wait=1100):
    for dest in DESTS:
        errs0 = len(page._errs)
        req0 = page._reqs[0]
        fail0 = len(page._failed)
        t0 = time.monotonic()
        try:
            page.evaluate(
                f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(dest)}); }}"
            )
        except Exception as e:
            RESULTS["sweeps"].append(
                {"label": label, "w": width, "dest": dest, "evalErr": str(e)[:200]}
            )
            continue
        page.wait_for_timeout(wait)
        try:
            m = page.evaluate(METRICS)
        except Exception as e:
            m = {"evalErr": str(e)[:200]}
        row = {
            "label": label,
            "w": width,
            "dest": dest,
            "ms": round((time.monotonic() - t0) * 1000),
            "reqs": page._reqs[0] - req0,
            "pageErrs": page._errs[errs0:][:4],
            "failed": page._failed[fail0:][:4],
            **m,
        }
        RESULTS["sweeps"].append(row)
        flags = []
        if row.get("overflow", 0) > 1:
            flags.append(f"OVERFLOW {row['overflow']} {row.get('overflowEls')}")
        if row["pageErrs"]:
            flags.append(f"PAGEERR {row['pageErrs']}")
        if row.get("raw"):
            flags.append(f"RAW {row['raw']}")
        if row.get("len", 999) < 40:
            flags.append(f"THIN len={row.get('len')} '{row.get('head')}'")
        if row["failed"]:
            flags.append(f"REQFAIL {row['failed']}")
        print(
            f"[{label} {width}] {dest} {row['ms']}ms reqs={row['reqs']} len={row.get('len')} small={row.get('small')}"
        )
        for f in flags:
            print(f"    !! {f}")


def login(page, furl, user="fix5probe", pw="Probe-Test-Password-123"):
    page.goto(furl, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1200)
    with suppress(Exception):
        page.get_by_role("button", name="Begin").click(timeout=3000)
    page.wait_for_timeout(600)
    if page.locator("#authUsername").count():
        page.locator("#authUsername").fill(user)
        page.locator("#authPassword").fill(pw)
        page.locator("#authSubmit").click()
    page.wait_for_timeout(3000)


def journey(name, fn):
    t0 = time.monotonic()
    try:
        detail = fn()
        ok = True
    except Exception as e:
        detail = f"{type(e).__name__}: {e}"[:300]
        ok = False
    RESULTS["journeys"].append(
        {
            "name": name,
            "ok": ok,
            "ms": round((time.monotonic() - t0) * 1000),
            "detail": str(detail)[:900],
        }
    )
    print(f"JOURNEY {'PASS' if ok else 'FAIL'} {name} {detail}")


def run(furl, burl):  # noqa: PLR0912 — linear probe journey, branches are the checks
    st, reg, hdrs = api(
        burl, "/api/auth/register", {"username": "fix5probe", "password": "Probe-Test-Password-123"}
    )
    token = reg.get("token") or reg.get("access_token") or ""
    csrf = reg.get("csrf_token") or ""
    print("register", st, "token?", bool(token))
    if not token:
        st, reg, hdrs = api(
            burl,
            "/api/auth/login",
            {"username": "fix5probe", "password": "Probe-Test-Password-123"},
        )
        token = reg.get("token") or ""
        csrf = reg.get("csrf_token") or ""
        print("login", st, bool(token))
    with sync_playwright() as pw:
        browser = pw.chromium.launch()

        def new_page(width, height=800, mobile=False):
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                is_mobile=mobile,
                has_touch=mobile,
                user_agent=(
                    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 Chrome/130 Mobile Safari/537.36"
                    if mobile
                    else None
                ),
            )
            ctx.add_init_script(
                f"try{{localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')})}}catch(e){{}}"
            )
            page = ctx.new_page()
            page._errs = []
            page._failed = []
            page._reqs = [0]
            page.on("pageerror", lambda e: page._errs.append(str(e)[:250]))
            page.on(
                "console",
                lambda m: (
                    page._errs.append("console:" + m.text[:200]) if m.type == "error" else None
                ),
            )
            page.on("request", lambda _r: page._reqs.__setitem__(0, page._reqs[0] + 1))
            page.on(
                "requestfailed",
                lambda r: page._failed.append(r.url[-90:] + " " + str(r.failure)[:80]),
            )
            page.on(
                "response",
                lambda r: (
                    page._failed.append(f"{r.status} {r.url[-90:]}") if r.status >= 500 else None
                ),
            )
            return ctx, page

        # ---- FRESH sweeps
        import os as _os

        if not _os.environ.get("FIX5_SKIP_FRESH"):
            ctx, page = new_page(1280, 850)
            login(page, furl)
            print("fresh desktop errs", page._errs[:5], "reqs", page._reqs[0])
            sweep(page, "fresh", 1280)
            ctx.close()
            for w in (360, 390, 430):
                ctx, page = new_page(w, 780, mobile=True)
                login(page, furl)
                sweep(page, "fresh", w, wait=900 if w != 360 else 1100)
                ctx.close()
        # ---- JOURNEYS (mobile 390)
        ctx, page = new_page(390, 844, mobile=True)
        login(page, furl)

        def chat_journey():
            page.get_by_role("tab", name="Chat").first.click(timeout=5000)
            page.wait_for_timeout(1200)
            box = page.locator("#messageInput")
            assert box.count(), "no composer"
            box.first.click()
            box.first.fill("hello sangam fix5")
            page.wait_for_timeout(800)
            state = page.evaluate(
                "({sendDisabled:document.querySelector('#sendBtn')?.disabled, model:document.querySelector('#modelSelector')?.innerText?.slice(0,80)})"
            )
            page.locator("#sendBtn").click()
            page.wait_for_timeout(8000)
            print("chat state", state)
            txt = page.evaluate("document.body.innerText.slice(0,4000)")
            assert "hello sangam fix5" in txt, "user msg missing"
            return "sent; tail=" + txt.replace("\n", " ")[-220:]

        journey("chat-mock-mobile", chat_journey)

        def docs_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('create.documents'); }"
            )
            page.wait_for_timeout(1800)
            txt = page.evaluate("document.body.innerText.slice(0,3000)")
            btns = page.evaluate(
                "[...document.querySelectorAll('button')].filter(b=>b.checkVisibility()).map(b=>b.innerText.trim().slice(0,40)).filter(Boolean).slice(0,30)"
            )
            return f"btns={btns} head={txt[:160]!r}"

        journey("documents-mobile", docs_journey)

        def automation_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('work.automations'); }"
            )
            page.wait_for_timeout(1800)
            btns = page.evaluate(
                "[...document.querySelectorAll('button')].filter(b=>b.checkVisibility()).map(b=>b.innerText.trim().slice(0,40)).filter(Boolean).slice(0,30)"
            )
            return f"btns={btns}"

        journey("automation-mobile", automation_journey)

        def settings_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('settings'); }"
            )
            page.wait_for_timeout(1800)
            m = page.evaluate(METRICS)
            assert m["len"] > 100, m
            return f"len={m['len']} overflow={m['overflow']}"

        journey("settings-mobile", settings_journey)

        def sheet_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('create.documents'); }"
            )
            page.wait_for_timeout(1500)
            page.get_by_role("button", name=re.compile("Monthly budget")).first.click(timeout=5000)
            page.wait_for_timeout(2500)
            m = page.evaluate(METRICS)
            txt = page.evaluate("document.body.innerText.slice(0,2500)")
            return f"overflow={m['overflow']} head={txt[:200]!r}"

        journey("sheet-starter-mobile", sheet_journey)

        def automation_create_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('work.automations'); }"
            )
            page.wait_for_timeout(1500)
            btn = page.get_by_role("button", name=re.compile("New automation")).first
            btn.scroll_into_view_if_needed(timeout=5000)
            box = btn.bounding_box()
            page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.wait_for_timeout(1500)
            m = page.evaluate(METRICS)
            return f"overflow={m['overflow']} len={m['len']} head={m['head'][:160]!r}"

        journey("automation-create-mobile", automation_create_journey)
        print("journey page errs", page._errs[:8])
        ctx.close()
        # ---- PAIRING states (fresh ctx, pre-auth)
        for name, url in [
            ("pair-no-secret", burl + "/pair"),
            ("pair-bad-secret", burl + "/pair#s=deadbeefdeadbeef"),
            ("pair-bad-code", burl + "/pair"),
        ]:
            ctx, page = new_page(390, 844, mobile=True)
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(1800)
                txt = page.evaluate("document.body.innerText.replace(/\\s+/g,' ').slice(0,500)")
                ov = page.evaluate("document.documentElement.scrollWidth-innerWidth")
                if name == "pair-bad-code" and page.locator("#pairCode").count():
                    page.locator("#pairCode").fill("000000")
                    page.locator("[data-pair-connect]").click()
                    page.wait_for_timeout(2500)
                    txt = page.evaluate("document.body.innerText.replace(/\\s+/g,' ').slice(0,600)")
                if name == "pair-bad-secret" and page.locator("[data-pair-connect]").count():
                    page.locator("[data-pair-connect]").click()
                    page.wait_for_timeout(2500)
                    txt = page.evaluate("document.body.innerText.replace(/\\s+/g,' ').slice(0,600)")
                RESULTS["pairing"].append(
                    {"name": name, "overflow": ov, "errs": page._errs[:4], "text": txt}
                )
                print("PAIR", name, "overflow", ov, "errs", page._errs[:3], txt[:260])
            except Exception as e:
                RESULTS["pairing"].append({"name": name, "error": str(e)[:250]})
                print("PAIR FAIL", name, e)
            ctx.close()
        st, reg2, _ = api(
            burl,
            "/api/auth/login",
            {"username": "fix5probe", "password": "Probe-Test-Password-123"},
        )
        token = reg2.get("access_token") or token
        csrf = reg2.get("csrf_token") or csrf
        print("relogin for seed", st, bool(token))
        # pairing start via API (LAN may be off -> honest state)
        for path, data in [
            ("/api/devices/pairing/start", {}),
            ("/api/devices/lan", None),
            ("/api/devices", None),
        ]:
            st, body, _ = api(burl, path, data, token=token, csrf=csrf)
            RESULTS["pairing"].append({"api": path, "status": st, "body": str(body)[:350]})
            print("PAIR-API", path, st, str(body)[:260])
        # ---- SEED filled DB
        long_t = "Very long title that keeps going and going to test wrapping on a narrow phone screen 1234567890"
        for i in range(25):
            st, b, _ = api(
                burl,
                "/api/chats",
                {"title": f"{long_t} #{i}", "model": "mock::smoke-test"},
                token=token,
                csrf=csrf,
            )
            if i == 0:
                RESULTS["seed"].append({"chats": st, "body": str(b)[:150]})
        for path, payload in [
            ("/api/notebooks", {"name": long_t[:190], "description": "nb"}),
            (
                "/api/artifacts",
                {"title": long_t, "type": "doc", "content": "# Doc\n" + "word " * 300},
            ),
            ("/api/automations", {"name": long_t, "trigger": "daily", "action": "briefing"}),
            (
                "/api/workflows",
                {
                    "name": long_t[:190],
                    "definition": {
                        "nodes": [{"id": "n1", "type": "note", "config": {"text": "hi"}}],
                        "edges": [],
                    },
                },
            ),
            ("/api/projects", {"name": long_t[:75], "instructions": "x " * 100}),
        ]:
            for i in range(8):
                p = dict(payload)
                for k in ("title", "name"):
                    if k in p:
                        p[k] = f"{p[k]} #{i}"
                st, b, _ = api(burl, path, p, token=token, csrf=csrf)
                if i == 0:
                    RESULTS["seed"].append({path: st, "body": str(b)[:180]})
                    if path == "/api/artifacts":
                        RESULTS["seed_artifact_id"] = b.get("id")
                    print("SEED", path, st, str(b)[:160])
        # ---- FILLED sweeps
        if _os.environ.get("FIX5_JOURNEYS_ONLY"):
            browser.close()
            Path("/tmp/fix5-blackbox.json").write_text(
                json.dumps(RESULTS, indent=1, default=str), encoding="utf-8"
            )
            print("JOURNEYS ONLY", RESULTS["journeys"])
            return
        ctx, page = new_page(360, 780, mobile=True)
        login(page, furl)
        sweep(page, "filled", 360)
        # sidebar / chat list with long titles
        m = page.evaluate(METRICS)
        print("filled home metrics", m)
        ctx.close()
        ctx, page = new_page(1280, 850)
        login(page, furl)
        sweep(page, "filled", 1280, wait=900)

        def artifacts_panel_journey():
            aid = RESULTS.get("seed_artifact_id")
            assert aid, "no seeded artifact id"
            page.get_by_role("tab", name="Chat").first.click(timeout=5000)
            page.wait_for_timeout(1000)
            opened = page.evaluate(
                f"async () => {{ const m=await import('/js/features/tabs/tabs.js');"
                f" const r=m.openArtifactBesideChat({json.dumps(aid)});"
                f" return r ? {{beside: !!r.beside, tabId: r.tabId || null}} : null; }}")
            page.wait_for_timeout(2500)
            m = page.evaluate(METRICS)
            txt = page.evaluate("document.body.innerText.slice(0,4000)")
            assert "Very long title" in txt, "artifact title not visible in panel"
            return f"opened={opened} overflow={m['overflow']} len={m['len']}"

        journey("artifacts-panel-desktop", artifacts_panel_journey)

        def settings_deep_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('settings.models'); }")
            page.wait_for_timeout(2000)
            m = page.evaluate(METRICS)
            assert m["len"] > 100 and m["overflow"] <= 1, m
            return f"len={m['len']} overflow={m['overflow']} head={m['head'][:120]!r}"

        journey("settings-models-desktop", settings_deep_journey)
        print("filled desktop errs", page._errs[:8])
        ctx.close()
        # artifacts on mobile: list open + tap first item
        ctx, page = new_page(390, 844, mobile=True)
        login(page, furl)

        def artifacts_mobile_journey():
            page.evaluate(
                "async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('work.artifacts'); }")
            page.wait_for_timeout(2000)
            m = page.evaluate(METRICS)
            assert m["overflow"] <= 1, m
            return f"len={m['len']} overflow={m['overflow']} head={m['head'][:140]!r}"

        journey("artifacts-list-mobile", artifacts_mobile_journey)
        print("artifacts mobile errs", page._errs[:8])
        ctx.close()
        browser.close()
    Path("/tmp/fix5-blackbox.json").write_text(
        json.dumps(RESULTS, indent=1, default=str), encoding="utf-8"
    )
    bad = [
        r
        for r in RESULTS["sweeps"]
        if r.get("overflow", 0) > 1 or r.get("pageErrs") or r.get("raw") or r.get("len", 999) < 40
    ]
    print(
        f"SUMMARY sweeps={len(RESULTS['sweeps'])} flagged={len(bad)} journeys={RESULTS['journeys']}"
    )


def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix5bb-") as tmp:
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
            DATABASE_URL=f"sqlite+aiosqlite:///{snap}/fix5bb.db",
            ALLOWED_ORIGINS=json.dumps([furl, falias]),
            FEATURE_MCP="false",
            OLLAMA_AUTO_START="false",
            VOICE_TTS_ENGINE="none",
            VOICE_STT_ENGINE="none",
            IMAGE_GEN_ENGINE="none",
        )
        # frontend must know backend origin: check how fix3 did it (same-origin proxy? config js)
        log = Path("/tmp/fix5bb-backend.log").open("w", encoding="utf-8")  # noqa: SIM115 — handle lives for the backend subprocess lifetime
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


if __name__ == "__main__":
    main()
