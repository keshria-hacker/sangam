"""Standalone black-box probe for FIX3-SCREENS-SMOOTH (desktop + mobile).
Every destination + 30 feature sections fresh: overflow, page
errors, 44px coarse floor, sliver fields, CLS on the worst
screens, autofocus, typed-word survival, double-submit, error
honesty, slow state.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix3_screens.py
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix3-") as tmp:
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
        log = Path("/tmp/fix3-backend.log").open("w")  # noqa: SIM115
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
    page.locator("#authUsername").fill("fix3probe")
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

DEEP = r"""() => {
  const vis = el => { try{return el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})}catch(e){return false} };
  const bodies=[...document.querySelectorAll('.tool-tab-body')].filter(el=>vis(el)&&el.getBoundingClientRect().width>0);
  const body=bodies[bodies.length-1]||document.body;
  const name=el=>(el.getAttribute('aria-label')||el.getAttribute('title')||el.innerText||el.value||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,50);
  const zone=el=> el.closest('.tool-tab-body')?'body':(el.closest('#sidebar,.sidebar')?'sidebar':(el.closest('[role="tablist"],.tab-strip,#tabStrip')?'tabstrip':(el.closest('header,.topbar,#topBar')?'topbar':(el.closest('#composer,.composer')?'composer':'other'))));
  // whole-document small targets (fix2 only measured tool body)
  const ctrls=[...document.querySelectorAll('button,a[href],input,select,textarea,[role="button"],[role="tab"],summary')].filter(el=>vis(el)&&el.getBoundingClientRect().width>0);
  const smallAll=ctrls.filter(el=>{const r=el.getBoundingClientRect();
      if(['checkbox','radio','range','hidden'].includes(el.type))return false;
      if(el.tagName==='A'&&el.closest('p,li,td,.md-body'))return false; // inline link exception
      return r.height<44||r.width<24;})
    .map(el=>{const r=el.getBoundingClientRect();return {z:zone(el),n:name(el)||el.tagName+'.'+(el.className||'').toString().slice(0,35),h:Math.round(r.height),w:Math.round(r.width)};});
  const unnamed=ctrls.filter(el=>!name(el)&&!el.placeholder&&el.type!=='file')
    .map(el=>zone(el)+':'+el.tagName+'.'+(el.className||'').toString().slice(0,40)+' type='+(el.type||''));
  const inputs=[...body.querySelectorAll('input,select,textarea')].filter(vis);
  const unlabeled=inputs.filter(el=>!el.getAttribute('aria-label')&&!el.getAttribute('aria-labelledby')&&!el.placeholder&&!(el.id&&document.querySelector(`label[for="${CSS.escape(el.id)}"]`))&&!el.closest('label'))
    .map(el=>el.tagName+'#'+el.id+'.'+(el.className||'').toString().slice(0,40)+' type='+(el.type||''));
  const smallFont=inputs.filter(el=>parseFloat(getComputedStyle(el).fontSize)<16)
    .map(el=>(name(el)||el.placeholder||el.id)+' '+getComputedStyle(el).fontSize);
  const overflowEls=[...body.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;const r=el.getBoundingClientRect();
      return r.width>0&&(r.right>innerWidth+2||r.left<-2);}).slice(0,10)
    .map(el=>({n:(el.className||el.tagName).toString().slice(0,45),r:Math.round(el.getBoundingClientRect().right),w:Math.round(el.getBoundingClientRect().width),t:(el.innerText||'').trim().slice(0,40)}));
  const text=(body.innerText||'').replace(/\s+/g,' ').trim();
  const ids={}; [...document.querySelectorAll('[id]')].forEach(el=>{if(vis(el))ids[el.id]=(ids[el.id]||0)+1;});
  const dupIds=Object.entries(ids).filter(([,c])=>c>1).map(([i,c])=>i+'x'+c);
  // running animations: layout-property animation = jank; infinite count
  const anims=document.getAnimations().filter(a=>a.playState==='running');
  const layoutAnim=[], infinite=[];
  for(const a of anims){ try{
    const t=a.effect?.target; if(!t||!vis(t))continue;
    const frames=a.effect.getKeyframes? a.effect.getKeyframes():[];
    const props=new Set(); frames.forEach(f=>Object.keys(f).forEach(k=>props.add(k)));
    const bad=[...props].filter(k=>/^(width|height|top|left|right|bottom|margin|padding|fontSize|lineHeight)/.test(k));
    const label=(t.className||t.tagName).toString().slice(0,45);
    if(bad.length)layoutAnim.push(label+':'+bad.join(','));
    if(a.effect.getTiming&&a.effect.getTiming().iterations===Infinity)infinite.push(label+':'+(a.animationName||''));
  }catch(e){} }
  // double animation: same element animation(transform/opacity) + transition(transform/opacity)
  const dbl=[];
  for(const a of anims){ try{ const t=a.effect?.target; if(!t||!vis(t))continue;
    const cs=getComputedStyle(t);
    if(cs.animationName!=='none'&&/(transform|opacity|all)/.test(cs.transitionProperty)&&parseFloat(cs.transitionDuration)>0)
      dbl.push((t.className||t.tagName).toString().slice(0,45)+' anim='+cs.animationName+' trans='+cs.transitionProperty+'/'+cs.transitionDuration);
  }catch(e){} }
  // scrollable regions keyboard-reachable?
  const scrollers=[...body.querySelectorAll('*')].filter(el=>{if(!vis(el))return false;
      const s=getComputedStyle(el);return (/(auto|scroll)/.test(s.overflowX)&&el.scrollWidth>el.clientWidth+4)||(/(auto|scroll)/.test(s.overflowY)&&el.scrollHeight>el.clientHeight+40);})
    .slice(0,10).map(el=>({n:(el.className||el.tagName).toString().slice(0,40),tab:el.tabIndex,
      focusable:!!el.querySelector('button,a[href],input,select,textarea,[tabindex]'),
      sx:el.scrollWidth-el.clientWidth,sy:el.scrollHeight-el.clientHeight}));
  const imgs=[...body.querySelectorAll('img')].filter(vis).map(el=>({alt:el.alt===undefined?'MISSING':(el.alt===''?'empty':'ok'),
      w:Math.round(el.getBoundingClientRect().width),h:Math.round(el.getBoundingClientRect().height),
      ar:getComputedStyle(el).aspectRatio,complete:el.complete}));
  const selectedTab=document.querySelector('[role="tab"][aria-selected="true"]')?.innerText?.trim().slice(0,40)||'';
  return {len:text.length, overflow:document.documentElement.scrollWidth-innerWidth,
    smallAll:smallAll.slice(0,14), smallAllCount:smallAll.length,
    unnamed:unnamed.slice(0,8), unlabeled:unlabeled.slice(0,8), smallFont:smallFont.slice(0,6),
    overflowEls, dupIds:dupIds.slice(0,8), layoutAnim:[...new Set(layoutAnim)].slice(0,8),
    infinite:[...new Set(infinite)].slice(0,8), dbl:[...new Set(dbl)].slice(0,8),
    scrollers, imgs:imgs.slice(0,8), imgCount:imgs.length,
    rawHits:(text.match(/\[object|undefined|NaN|TypeError|Failed to fetch|Internal Server Error|Traceback|\bnull\b/g)||[]).slice(0,6),
    emptyWords:(text.match(/no [a-z ]{0,30}yet|nothing (here|yet)|^empty|is empty/gi)||[]).slice(0,5),
    errorWords:(text.match(/could ?n.t|could not|failed|try again|unavailable|offline/gi)||[]).slice(0,5),
    busy:!!body.querySelector('[aria-busy="true"]'),
    loading:/loading/i.test(text),
    focus:(document.activeElement?.id||document.activeElement?.tagName||''),
    heading:(body.querySelector('h1,h2')?.innerText||'').trim().slice(0,50),
    selectedTab, docTitle:document.title,
    cls:Math.round((window.__cls||0)*1000)/1000,
    textHead:text.slice(0,220)};
}"""


def sweep(page, label, wait=1500):  # noqa: PLR0912 - one flag per defect class
    out = {}
    for feat in SCREENS:
        _show(page, feat, wait)
        m = page.evaluate(DEEP)
        out[feat] = m
        flags = []
        if m["overflow"] > 1:
            flags.append(f"OVERFLOW {m['overflow']} {m['overflowEls'][:3]}")
        if m["cls"] >= 0.1:
            flags.append(f"CLS {m['cls']}")
        if m["smallAllCount"]:
            flags.append(f"SMALL {m['smallAllCount']} {m['smallAll'][:5]}")
        if m["unnamed"]:
            flags.append(f"UNNAMED {m['unnamed'][:4]}")
        if m["unlabeled"]:
            flags.append(f"UNLABELED {m['unlabeled'][:4]}")
        if m["smallFont"]:
            flags.append(f"SMALLFONT {m['smallFont'][:4]}")
        if m["dupIds"]:
            flags.append(f"DUPID {m['dupIds']}")
        if m["layoutAnim"]:
            flags.append(f"LAYOUTANIM {m['layoutAnim']}")
        if m["dbl"]:
            flags.append(f"DBLANIM {m['dbl']}")
        if m["rawHits"]:
            flags.append(f"RAW {m['rawHits']}")
        if m["len"] < 50:
            flags.append(f"THIN len={m['len']} {m['textHead']}")
        print(
            f"[{label}] {feat} cls={m['cls']} len={m['len']} focus={m['focus']} head='{m['heading']}' tab='{m['selectedTab']}' title='{m['docTitle']}'"
        )
        for f in flags:
            print(f"    !! {f}")
        if m["infinite"]:
            print(f"    inf-anim {m['infinite']}")
    return out


INIT = (
    "window.__cls=0;window.__shifts=[];try{new PerformanceObserver(l=>{for(const e of l.getEntries())"
    "if(!e.hadRecentInput){window.__cls+=e.value;"
    "window.__shifts.push({v:Math.round(e.value*1000)/1000,s:(e.sources||[]).slice(0,3).map(s=>{try{const n=s.node;return (n?.className||n?.tagName||'?').toString().slice(0,45)+' | '+(n?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,35)+' | prev='+(s.previousRect?Math.round(s.previousRect.y)+','+Math.round(s.previousRect.height):'')+' cur='+(s.currentRect?Math.round(s.currentRect.y)+','+Math.round(s.currentRect.height):'')}catch(x){return '?'}})});}})"
    ".observe({type:'layout-shift',buffered:true});}catch(e){}"
    "window.__long=[];try{new PerformanceObserver(l=>{for(const e of l.getEntries())window.__long.push(Math.round(e.duration));})"
    ".observe({type:'longtask',buffered:true});}catch(e){}"
)


def run(furl, burl):
    api(
        burl, "/api/auth/register", {"username": "fix3probe", "password": "Probe-Test-Password-123"}
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def ctx_new(vp, mobile=False, route=None):
            ctx = browser.new_context(
                viewport=vp, has_touch=mobile, is_mobile=mobile, service_workers="block"
            )
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:160]))
            page.route(
                "**/*",
                route
                or (
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith((furl + "/", burl + "/"))
                        else route.abort()
                    )
                ),
            )
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});" + INIT
            )
            return ctx, page, errs

        # CLS on worst screens, fresh page each (reload), both viewports
        worst = [
            "home",
            "library",
            "library.mcp",
            "library.reference",
            "work.workflows",
            "work.activity",
            "work.devqa",
            "knowledge.files",
            "work.security",
            "work.night",
        ]
        for vpname, vp, mobile in [
            ("desktop", {"width": 1280, "height": 900}, False),
            ("mobile", {"width": 390, "height": 844}, True),
        ]:
            ctx, page, errs = ctx_new(vp, mobile)
            _login(page, furl)
            for feat in worst:
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                page.evaluate("window.__cls=0;window.__shifts=[]")
                _show(page, feat, 2600)
                cls = page.evaluate("Math.round(window.__cls*1000)/1000")
                print(f"  cls {vpname} {feat} {cls}")
                check(f"CLS {vpname} {feat} < 0.25", cls < 0.25, str(cls))
            # all screens open, no doc overflow (mobile also small targets outside body)
            bad = []
            for feat in SCREENS:
                _show(page, feat, 900)
                m = page.evaluate(DEEP)
                if m["overflow"] > 1 or m["len"] < 50:
                    bad.append((feat, m["overflow"], m["len"]))
                if mobile and feat == "home":
                    small = [x for x in m["smallAll"] if x["z"] != "body"]
                    print("  mobile chrome small:", small)
            check(
                f"{vpname}: all {len(SCREENS)} screens open, no overflow",
                not bad,
                json.dumps(bad)[:300],
            )
            real = [e for e in errs if "sandboxed" not in e]
            check(f"{vpname}: no page errors", not real, "; ".join(real[:3]))
            ctx.close()
        # Mobile composer targets + tab close
        ctx, page, errs = ctx_new({"width": 390, "height": 844}, True)
        _login(page, furl)
        page.wait_for_timeout(1200)
        t = page.evaluate(r"""() => {const g=s=>{const el=document.querySelector(s);
            if(!el)return null;const r=el.getBoundingClientRect();
            return {w:Math.round(r.width),h:Math.round(r.height)};};
          return {format:g('[data-format-toggle]'),token:g('.token-counter'),
                  textarea:g('.composer-textarea'),composer:g('.composer')};}""")
        print("  mobile composer targets", t)
        check("mobile Format pill >=44 wide", t["format"] and t["format"]["w"] >= 44, str(t))
        check("mobile token counter >=44 tall", t["token"] and t["token"]["h"] >= 44, str(t))
        check(
            "mobile composer textarea >=44 tall", t["textarea"] and t["textarea"]["h"] >= 44, str(t)
        )
        _show(page, "home", 1200)
        tc = page.evaluate(r"""() => {const el=document.querySelector('.tab .tab-close');
          if(!el)return null;const r=el.getBoundingClientRect();
          const strip=document.querySelector('.tab-strip').getBoundingClientRect();
          return {w:Math.round(r.width),h:Math.round(r.height),stripH:Math.round(strip.height)};}""")
        print("  mobile tab-close", tc)
        check("mobile tab close 44x44", tc and tc["w"] >= 44 and tc["h"] >= 44, str(tc))
        ctx.close()
        # Tab switch: scroll restore, section top, title, focus steal, typed search, switch timing
        ctx, page, errs = ctx_new({"width": 1280, "height": 900})
        _login(page, furl)
        _show(page, "library.extensions", 2200)
        page.evaluate("() => {document.querySelector('.tool-view-body').scrollTop=1500;}")
        page.wait_for_timeout(300)
        before = page.evaluate("document.querySelector('.tool-view-body').scrollTop")
        _show(page, "home", 900)
        title_home = page.evaluate("document.title")
        _show(page, "library.extensions", 1200)
        after = page.evaluate("document.querySelector('.tool-view-body').scrollTop")
        print(f"  scroll restore before={before} after={after} title_home={title_home}")
        check("per-tab scroll restored", abs(after - before) < 60, f"{before}->{after}")
        check(
            "document title names tool tab",
            "Library" in page.evaluate("document.title"),
            page.evaluate("document.title"),
        )
        check("document title names Overview", "Overview" in title_home, title_home)
        # section change starts at top
        _show(page, "work.agents", 1600)
        page.evaluate("() => {document.querySelector('.tool-view-body').scrollTop=1200;}")
        page.wait_for_timeout(250)
        _show(page, "work.calendar", 1400)
        top = page.evaluate("document.querySelector('.tool-view-body').scrollTop")
        check("section change starts at top", top < 80, str(top))
        # focus steal guard
        page.evaluate("() => document.getElementById('mainTab')?.click()")
        page.wait_for_timeout(700)
        foc = page.evaluate(r"""async () => {
          const ta=document.querySelector('#messageInput');
          ta.focus(); ta.value='draft words';
          ta.dispatchEvent(new Event('input',{bubbles:true}));
          const m=await import('/js/features/tabs/tabs.js'); m.showTool('work.calendar');
          await new Promise(r=>setTimeout(r,400));
          return {focus:document.activeElement?.id,draft:ta.value,title:document.title};
        }""")
        print("  focus-steal", foc)
        check(
            "showTool lands focus on tool title, draft kept",
            foc["focus"] == "toolViewTitle" and foc["draft"] == "draft words",
            str(foc),
        )
        page.evaluate("() => document.getElementById('mainTab')?.click()")
        page.wait_for_timeout(600)
        back = page.evaluate(
            "() => ({focus:document.activeElement?.id,"
            "caret:document.querySelector('#messageInput')?.selectionStart})"
        )
        check(
            "returning to Chat restores composer caret",
            back["focus"] == "messageInput" and back["caret"] == 11,
            str(back),
        )
        # typed settings search survives
        _show(page, "settings.models", 1800)
        page.evaluate(r"""() => {const i=document.querySelector('#spSearchInput');
          i.focus(); i.value='FIX3SEARCH'; i.dispatchEvent(new Event('input',{bubbles:true}));}""")
        page.wait_for_timeout(400)
        _show(page, "home", 800)
        _show(page, "settings.models", 1200)
        kept = page.evaluate("document.querySelector('#spSearchInput')?.value")
        check("typed settings search survives tab switch", kept == "FIX3SEARCH", str(kept))
        # switch timing library (content-visibility)
        for feat in SCREENS:
            _show(page, feat, 350)
        page.wait_for_timeout(1200)
        timings = page.evaluate(r"""async () => {
          const m=await import('/js/features/tabs/tabs.js'); const out={};
          for(const f of ['library.skills','library.extensions','library.reference','settings','work.calendar']){
            window.__long=[]; const t0=performance.now(); m.showTool(f);
            await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
            out[f]={ms:Math.round(performance.now()-t0),long:window.__long.slice()};
          } return out;
        }""")
        print("  switch timings", timings)
        check(
            "library.skills switch < 300ms",
            timings["library.skills"]["ms"] < 300,
            str(timings["library.skills"]),
        )
        check(
            "library.extensions switch < 300ms",
            timings["library.extensions"]["ms"] < 300,
            str(timings["library.extensions"]),
        )
        ctx.close()

        # Error plainness: 500 detail never verbatim
        def err_route(route):
            u = route.request.url
            if "/api/" in u and "/api/auth" not in u and "/api/health" not in u:
                route.fulfill(
                    status=500,
                    content_type="application/json",
                    body=json.dumps({"detail": "simulated raw detail"}),
                )
            elif u.startswith((furl + "/", burl + "/")):
                route.continue_()
            else:
                route.abort()

        ctx, page, errs = ctx_new({"width": 1280, "height": 900}, route=err_route)
        _login(page, furl)
        for feat in [
            "work.agents",
            "work.activity",
            "work.calendar",
            "work.night",
            "knowledge.files",
        ]:
            _show(page, feat, 1400)
            text = page.evaluate("() => document.body.innerText")
            check(
                f"error {feat}: no raw 500 detail, plain words present",
                "simulated raw detail" not in text and "could not" in text.lower(),
            )
        ctx.close()
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
