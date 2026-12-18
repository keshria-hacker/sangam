"""Standalone black-box probe for FIX6-SCREENS (desktop + mobile).
CLS < 0.05 on the 13 worst screens (F6_ALL=1: all 36; F6_SLOW=1
delays the API 700 ms so loading states paint first; F6_FILLED=1
seeds a real filled account — 14 chats, 10 projects, 12 notes,
10 workflows, 8 automations; F6_WARM=1 opens each screen once
before measuring, the owner's daily second-open case), all 36 screens
fresh: overflow, page errors, mobile 44px targets, composer
height stability, plus per-section scroll restore, section
document title, tool-input/composer caret restore, plain empty
states, API-500 error states with no leaked detail, and malformed
rows on Workflows/Night/Security/Activity/Files.
Run: .venv-linux/bin/python -u tests/e2e/probe_fix6_screens.py
     F6_SLOW=1 F6_CLS_ONLY=1 ... (slow-API CLS only)
     F6_GEO=1 ... (geometry timelines for shift tracing)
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
    with tempfile.TemporaryDirectory(prefix="sangam-fix5-") as tmp:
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
        log = Path("/dev/shm/f6scr/backend.log").open("w")  # noqa: SIM115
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
SLOW = [False]
MODE = {"kind": None, "paths": {}}


def check(name, ok, detail=""):
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}")


SCREENS = FEATURES


def _login(page, furl):
    page.goto(furl, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(1000)
    page.get_by_role("button", name="Begin").click()
    page.wait_for_timeout(500)
    page.locator("#authUsername").fill("fix6probe")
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
  const unnamed=ctrls.filter(el=>!name(el)&&!el.placeholder&&el.type!=='file'&&!el.closest('label')&&!(el.id&&document.querySelector(`label[for="${CSS.escape(el.id)}"]`)))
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
    "const src=(e.sources||[]).map(s=>{try{const n=s.node;const pr=s.previousRect,cr=s.currentRect;"
    "return {d:Math.max(Math.abs((cr?.y||0)-(pr?.y||0)),Math.abs((cr?.x||0)-(pr?.x||0))),"
    "t:(n?.className||n?.tagName||'?').toString().slice(0,45)+' | '+(n?.innerText||'').trim().replace(/\\s+/g,' ').slice(0,40)"
    "+' | prev='+(pr?Math.round(pr.x)+','+Math.round(pr.y)+','+Math.round(pr.width)+'x'+Math.round(pr.height):'')"
    "+' cur='+(cr?Math.round(cr.x)+','+Math.round(cr.y)+','+Math.round(cr.width)+'x'+Math.round(cr.height):'')}}catch(x){return {d:0,t:'?'}}})"
    ".sort((a,b)=>b.d-a.d).slice(0,8).map(o=>o.t);"
    "window.__shifts.push({v:Math.round(e.value*1000)/1000,s:src});}})"
    ".observe({type:'layout-shift',buffered:true});}catch(e){}"
    "window.__long=[];try{new PerformanceObserver(l=>{for(const e of l.getEntries())window.__long.push(Math.round(e.duration));})"
    ".observe({type:'longtask',buffered:true});}catch(e){}"
)


GEO_JS = r"""() => {
  const sel='.hub-header,.email-toolbar,.email-layout,.lib-section,.kn-section,.sg-panel,[data-kn-mount],#wfList,#wfTemplates,#liveRuns,#needsYou,#opsStrip,[data-night-caps],[data-night-scheduler],[data-night-suggestions],.image-gallery,.advanced-section,#knStats,#knMcp,.kn-search-wrap,.kn-header,.library-tabs,#libMyPrompts,.diagrams-editor-row,.diagrams-builder,.work-subbody,.create-subbody,.email-nav,.settings-hint';
  const out=[];
  for(const el of document.querySelectorAll(sel)){
    const r=el.getBoundingClientRect(); if(r.width===0&&r.height===0) continue;
    if(el.closest('.hidden,[hidden]')) continue;
    const label=(el.id?'#'+el.id:(el.className||el.tagName).toString().slice(0,28))+'|'+(el.innerText||'').trim().replace(/\s+/g,' ').slice(0,28);
    out.push(label+' @'+Math.round(r.x)+','+Math.round(r.y)+' '+Math.round(r.width)+'x'+Math.round(r.height));
  }
  return out.slice(0,40);
}"""

def geo_run(page, vpname):
    import os as _os
    feats=_os.environ.get("F6_GEO_FEATS","work.email,work.night,knowledge.files,work.workflows,work.activity,create.image,knowledge,work.automations,library.templates,create.diagrams,work.security").split(",")
    for feat in feats:
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        page.evaluate(f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)}); }}")
        print(f"\n=== GEO {vpname} {feat}")
        prev=None
        for i in range(38):
            page.wait_for_timeout(90)
            cur=page.evaluate(GEO_JS)
            if cur!=prev:
                print(f"-- t={i*90}ms")
                for line in cur:
                    print("   "+line)
                prev=cur

def extra_checks(page, vpname, errs):
    """FIX5: scroll/title/caret restore, plain empty/error, malformed rows."""
    def show(feat, wait=2200):
        _show(page, feat, wait)
    def ev(js):
        return page.evaluate(js)
    # Title names the section, in-page section click renames it.
    show("knowledge.files", 2600)
    title = ev("document.title")
    check(f"{vpname}: title names Files section", title.startswith("Files"), title)
    ev("""() => document.querySelector('[data-knsection="memories"]')?.click()""")
    page.wait_for_timeout(700)
    title = ev("document.title")
    check(f"{vpname}: title follows in-page section click", title.startswith("Memories"), title)
    ev("""() => document.querySelector('[data-knsection="files"]')?.click()""")
    page.wait_for_timeout(700)
    # Per-section scroll: deep in Security, Workflows starts at top,
    # returning to each restores its own place.
    show("work.security", 2600)
    ev("() => {document.querySelector('#toolViewBody').scrollTop = 700;}")
    page.wait_for_timeout(250)
    sec = ev("document.querySelector('#toolViewBody').scrollTop")
    show("work.workflows", 2200)
    wf_top = ev("document.querySelector('#toolViewBody').scrollTop")
    ev("() => {document.querySelector('#toolViewBody').scrollTop = 300;}")
    page.wait_for_timeout(250)
    show("work.security", 1600)
    sec_back = ev("document.querySelector('#toolViewBody').scrollTop")
    show("work.workflows", 1600)
    wf_back = ev("document.querySelector('#toolViewBody').scrollTop")
    print(f"  scroll {vpname} security {sec}->{sec_back} workflows top={wf_top} back={wf_back}")
    check(f"{vpname}: section scroll saved/restored per section",
          sec > 400 and wf_top < 80 and abs(sec_back - sec) < 80 and abs(wf_back - 300) < 80,
          f"{sec}->{sec_back} top={wf_top} wf={wf_back}")
    # Caret in a tool search field survives a tab switch away/back.
    show("knowledge.files", 2200)
    ev("""() => { const i=document.querySelector('[data-file-search] input');
      i.focus(); i.value='hello world'; i.setSelectionRange(5,5); }""")
    ev("""async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('home'); }""")
    page.wait_for_timeout(900)
    ev("""async () => { const m=await import('/js/features/tabs/tabs.js'); m.switchTab('tool-knowledge'); }""")
    page.wait_for_timeout(500)
    caret = ev("""() => { const i=document.querySelector('[data-file-search] input');
      return {focus: document.activeElement===i, caret: i.selectionStart, value: i.value}; }""")
    print(f"  caret {vpname} {caret}")
    check(f"{vpname}: tool input caret restored on tab return",
          caret["focus"] and caret["caret"] == 5 and caret["value"] == "hello world", str(caret))
    # Composer caret survives assistant opening a surface.
    ev("""async () => { const m=await import('/js/features/tabs/tabs.js'); m.switchTab('main'); }""")
    page.wait_for_timeout(600)
    ev("""() => { const i=document.querySelector('#messageInput');
      if(i){ i.focus(); i.value='draft words here'; i.setSelectionRange(5,5);
        i.dispatchEvent(new Event('input',{bubbles:true})); } }""")
    ev("""async () => { const m=await import('/js/features/tabs/tabs.js'); m.showTool('home'); }""")
    page.wait_for_timeout(900)
    ev("""async () => { const m=await import('/js/features/tabs/tabs.js'); m.switchTab('main'); }""")
    page.wait_for_timeout(500)
    comp = ev("""() => { const i=document.querySelector('#messageInput');
      return {focus: document.activeElement===i, caret: i?.selectionStart, value: i?.value}; }""")
    print(f"  composer caret {vpname} {comp}")
    check(f"{vpname}: composer caret restored on return to Chat",
          comp["focus"] and comp["caret"] == 5, str(comp))
    # Plain empty states on a fresh account (target screens).
    for feat, words in [
        ("work.workflows", "No workflows|Start from a template"),
        ("work.night", "Nothing queued|Your caps"),
        ("work.security", "No allowlist|No security runs"),
        ("work.activity", "No live runs|Nothing needs"),
        ("knowledge.files", "All uploads|Search files"),
    ]:
        show(feat, 2400)
        txt = ev("() => document.body.innerText")
        import re as _re
        check(f"{vpname}: {feat} plain empty/settled state",
              bool(_re.search(words, txt)) and "undefined" not in txt and "[object" not in txt)
    # Error states: API 500 must read plainly, never leak detail.
    for feat, paths in [
        ("work.workflows", {"/workflows": None}),
        ("work.night", {"/night/settings": None, "/night/queue": None,
                        "/night/suggestions": None, "/night/report": None}),
        ("work.security", {"/security/allowlist": None, "/security/catalog": None,
                           "/security/runs": None}),
        ("work.activity", {"/runs/live": None, "/approvals/pending": None}),
    ]:
        MODE["kind"] = "error"
        MODE["paths"] = paths
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        try:
            show(feat, 3000)
        finally:
            MODE["kind"] = None
            MODE["paths"] = {}
        txt = ev("() => document.body.innerText")
        plain = any(w in txt for w in ("Could not", "could not", "Try again", "try again",
                                       "unavailable", "went wrong"))
        check(f"{vpname}: {feat} error state plain, no leaked detail",
              plain and "boom secret" not in txt and "undefined" not in txt,
              txt.replace("\n", " ")[:180])
    # Malformed rows: null/non-array/wrong-type payloads render plainly.
    malformed = [
        ("work.workflows", {"/workflows/templates": {"templates": [None, {}, {"name": 123}]},
                            "/workflows": {"workflows": [None, {"id": 1}, {"name": 123, "steps": "x"}]},
                            "/workflow-runs": {"runs": "nope"}}),
        ("work.night", {"/night/settings": {"caps": "x"},
                        "/night/suggestions": {"suggestions": [None, {}]},
                        "/night/queue": {"items": [None, {}]},
                        "/night/report": {"needs_you": [None], "done": "x"}}),
        ("work.security", {"/security/allowlist": {"targets": [None, {}]},
                           "/security/catalog": {"tools": [None, {}]},
                           "/security/runs": {"runs": [None, {}]}}),
        ("work.activity", {"/runs/live": {"runs": [None, {}]},
                           "/approvals/pending": {"approvals": [None, {}]}}),
        ("knowledge.files", {"/projects": {"projects": [None, {"id": None}, {}]}}),
    ]
    for feat, paths in malformed:
        before = len(errs)
        MODE["kind"] = "malformed"
        MODE["paths"] = paths
        page.reload(wait_until="domcontentloaded")
        page.wait_for_timeout(1200)
        try:
            show(feat, 3000)
        finally:
            MODE["kind"] = None
            MODE["paths"] = {}
        txt = ev("() => document.body.innerText")
        bad = [w for w in ("undefined", "[object", "NaN") if w in txt]
        check(f"{vpname}: {feat} malformed rows plain, no crash",
              not bad and len(errs) == before and len(txt) > 200,
              f"bad={bad} errs={errs[before:before+2]}")


def seed_filled(burl, token):
    """Real filled account: many chats/projects/notes/workflows/
    automations with long names, so lists settle far taller than
    the empty-state reserves (the owner-account case)."""
    made = {}
    def post(path, data):
        st, _ = api(burl, path, data, token=token)
        made[path] = made.get(path, 0) + (1 if st in (200, 201) else 0)
        return st
    for i in range(14):
        post("/api/chats", {"title": f"Planning conversation number {i} about the whole Sangam programme and its next steps",
                            "model": "ollama::test-model"})
    for i in range(10):
        post("/api/projects", {"name": f"Project {i} — a fairly long project name that wraps on a phone screen",
                               "instructions": "Keep answers plain and short."})
    for i in range(12):
        post("/api/quick-notes", {"title": f"Note {i} with a reasonably long title",
                                  "body": "Some note words that take a line or two on screen. " * 3,
                                  "pinned": i < 2})
    definition = {"nodes": [{"id": "greet", "type": "text", "config": {"template": "Hello"}}, {"id": "shout", "type": "transform", "config": {"op": "upper"}}], "edges": [{"from": "greet", "to": "shout"}]}
    for i in range(10):
        post("/api/workflows", {"name": f"Workflow {i} — morning summary of everything important",
                                "definition": definition, "trigger": "manual", "enabled": True})
    for i in range(8):
        post("/api/automations", {"name": f"Automation {i} — daily check with a long name",
                                  "trigger": "daily@09:00", "action": "chat",
                                  "config": {"task": "Summarise today"}, "enabled": True})
    print(f"  seeded filled account: {made}")
    return made


def run(furl, burl):  # noqa: PLR0912 - one flag per probe mode
    _, reg = api(
        burl, "/api/auth/register", {"username": "fix6probe", "password": "Probe-Test-Password-123"}
    )
    if os.environ.get("F6_FILLED"):
        seed_filled(burl, reg.get("token") or reg.get("access_token"))
    worst = os.environ.get("F6_FEATS", "").split(",") if os.environ.get("F6_FEATS") else [
        "home",
        "work.security",
        "work.email",
        "work.night",
        "work.workflows",
        "work.activity",
        "knowledge",
        "knowledge.files",
        "create.image",
        "settings",
        "work.automations",
        "library.templates",
        "create.diagrams",
    ]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])

        def ctx_new(vp, mobile=False, route=None):
            ctx = browser.new_context(
                viewport=vp, has_touch=mobile, is_mobile=mobile, service_workers="block"
            )
            page = ctx.new_page()
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)[:160]))
            def _route(route):
                url = route.request.url
                if not url.startswith((furl + "/", burl + "/")):
                    route.abort()
                    return
                if SLOW[0] and url.startswith(burl + "/api/") and "/api/auth/" not in url and "/api/health" not in url:
                    time.sleep(0.7)
                if MODE["kind"] and "/api/" in url:
                    path = "/" + url.split("/api/", 1)[1].split("?")[0]
                    for prefix, payload in MODE["paths"].items():
                        if path.startswith(prefix):
                            if MODE["kind"] == "error":
                                route.fulfill(status=500, content_type="application/json",
                                              body=json.dumps({"detail": "boom secret stack"}))
                            else:
                                route.fulfill(status=200, content_type="application/json",
                                              body=json.dumps(payload))
                            return
                route.continue_()
            page.route("**/*", route or _route)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});" + INIT
            )
            return ctx, page, errs

        for vpname, vp, mobile in [
            ("desktop", {"width": 1280, "height": 900}, False),
            ("mobile", {"width": 390, "height": 844}, True),
        ]:
            ctx, page, errs = ctx_new(vp, mobile)
            _login(page, furl)
            if os.environ.get("F6_GEO"):
                geo_run(page, vpname)
                ctx.close()
                continue
            if mobile:
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(300)
                h1 = page.evaluate(
                    "Math.round(document.querySelector('#composer').getBoundingClientRect().height)"
                )
                page.wait_for_timeout(2200)
                h2 = page.evaluate(
                    "Math.round(document.querySelector('#composer').getBoundingClientRect().height)"
                )
                print(f"  mobile composer height {h1} -> {h2}")
                check("mobile composer height stable on open", abs(h2 - h1) <= 2, f"{h1}->{h2}")
            if os.environ.get("F6_WARM"):
                # Owner's daily case: each screen opened once before
                # measuring, so remembered shapes are in place.
                for feat in (SCREENS if os.environ.get("F6_ALL") else worst):
                    _show(page, feat, 2000)
            for feat in (SCREENS if os.environ.get("F6_ALL") else worst):
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                page.evaluate("window.__cls=0;window.__shifts=[]")
                SLOW[0] = bool(os.environ.get("F6_SLOW"))
                _show(page, feat, 3600 if SLOW[0] else 2200)
                SLOW[0] = False
                cls = page.evaluate("Math.round(window.__cls*1000)/1000")
                shifts = page.evaluate("window.__shifts||[]")
                print(f"  cls {vpname} {feat} {cls}")
                for sh in sorted(shifts, key=lambda x:-x['v'])[:6]:
                    print(f"      shift {sh['v']} {sh['s']}")
                check(f"CLS {vpname} {feat} < 0.05", cls < 0.05, str(cls))
            bad = []
            for feat in ([] if os.environ.get("F6_CLS_ONLY") else SCREENS):
                _show(page, feat, 1300)
                m = page.evaluate(DEEP)
                if m["overflow"] > 1 or m["len"] < 50:
                    bad.append((feat, m["overflow"], m["len"]))
                if mobile and m["smallAllCount"]:
                    bad.append((feat, "small", m["smallAll"][:3]))
                for key in ("dbl", "layoutAnim", "unnamed", "unlabeled", "dupIds", "rawHits") + (("smallFont",) if mobile else ()):
                    if m[key]:
                        print(f"    deep {vpname} {feat} {key} {m[key][:4]}")
                        bad.append((feat, key, m[key][:2]))
            check(
                f"{vpname}: all {len(SCREENS)} screens open, no overflow"
                + (", 44px targets" if mobile else ""),
                not bad,
                json.dumps(bad)[:300],
            )
            real = [e for e in errs if "sandboxed" not in e]
            check(f"{vpname}: no page errors", not real, "; ".join(real[:3]))
            if not mobile and not os.environ.get("F6_FILLED"):
                _show(page, "home", 4200)
                txt = page.evaluate("() => document.body.innerText")
                check(
                    "home Needs attention plain empty state stays",
                    "Nothing needs your attention right now." in txt,
                )
            if not os.environ.get("F6_CLS_ONLY") and not os.environ.get("F6_FILLED"):
                extra_checks(page, vpname, errs)
            ctx.close()
        browser.close()
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
